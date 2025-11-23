"""
LLM processing module for News Denoiser.
Handles news filtering and summarization using LLM with structured outputs.
"""

import logging
import time
from typing import List, Optional
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from pydantic import BaseModel, Field
from openai import OpenAI
from sqlalchemy.orm import Session

from app.database import NewsArticle, get_session
from app.config import Config, LLMConfig

# Configure logging
logger = logging.getLogger(__name__)


# Pydantic models for LLM responses
class FilterResponse(BaseModel):
    """Response model for news filtering."""
    selected_ids: List[int] = Field(
        description="List of selected article IDs in order of importance"
    )
    reasoning: str = Field(
        description="Brief explanation of selection logic and grouping"
    )


class SummaryResponse(BaseModel):
    """Response model for news summarization."""
    title: str = Field(
        description="Translated article title in output language"
    )
    summary: str = Field(
        description="Brief summary of the article (2-4 sentences, max 300 chars)"
    )
    key_points: List[str] = Field(
        description="List of 3-5 key points from the article"
    )


def call_llm_with_retry(
    client: OpenAI,
    model: str,
    messages: List[dict],
    response_format: type[BaseModel],
    max_retries: int = 3,
    initial_delay: float = 1.0
) -> Optional[BaseModel]:
    """
    Call LLM API with exponential backoff retry logic.

    Args:
        client: OpenAI client instance
        model: Model name to use
        messages: List of message dicts for the conversation
        response_format: Pydantic model class for structured output
        max_retries: Maximum number of retry attempts
        initial_delay: Initial delay in seconds before first retry

    Returns:
        Parsed response object or None if all retries failed
    """
    delay = initial_delay

    for attempt in range(max_retries):
        try:
            response = client.beta.chat.completions.parse(
                model=model,
                messages=messages,
                response_format=response_format,
            )

            # Extract parsed response
            parsed = response.choices[0].message.parsed
            return parsed

        except Exception as e:
            logger.warning(
                f"LLM API call failed (attempt {attempt + 1}/{max_retries}): {e}"
            )

            if attempt < max_retries - 1:
                logger.info(f"Retrying in {delay} seconds...")
                time.sleep(delay)
                delay *= 2  # Exponential backoff
            else:
                logger.error(f"All {max_retries} attempts failed")
                return None


def load_prompt(prompt_path: Path) -> str:
    """Load prompt template from file."""
    try:
        with open(prompt_path, 'r', encoding='utf-8') as f:
            return f.read()
    except FileNotFoundError:
        logger.error(f"Prompt file not found: {prompt_path}")
        raise
    except Exception as e:
        logger.error(f"Error loading prompt from {prompt_path}: {e}")
        raise


def filter_news(config: Config, db: Optional[Session] = None) -> dict:
    """
    Filter news articles using LLM to select top N most relevant ones.

    Process:
    1. Select articles with status='parsed' from database
    2. Take first N characters from each article (preview)
    3. Send to LLM with filter prompt
    4. Update status: selected articles -> 'filtered', others -> 'rejected'

    Args:
        config: Configuration object with LLM settings
        db: Database session (creates new if None)

    Returns:
        Statistics dict with counts of filtered/rejected articles
    """
    should_close_db = False
    if db is None:
        db = get_session()
        should_close_db = True

    try:
        # Load filter prompt
        filter_prompt = load_prompt(config.filter_prompt_path)

        # Get all parsed articles
        articles = db.query(NewsArticle).filter(
            NewsArticle.status == "parsed"
        ).all()

        if not articles:
            logger.info("No parsed articles to filter")
            return {"total": 0, "filtered": 0, "rejected": 0}

        logger.info(f"Filtering {len(articles)} articles using LLM")

        # Prepare article previews for LLM
        article_previews = []
        for article in articles:
            preview = article.content[:config.filter_char_limit] if article.content else ""
            article_previews.append({
                "id": article.id,
                "title": article.title,
                "source": article.source or "Unknown",
                "preview": preview
            })

        # Format articles for prompt
        articles_text = "\n\n".join([
            f"ID: {a['id']}\n"
            f"Заголовок: {a['title']}\n"
            f"Источник: {a['source']}\n"
            f"Превью: {a['preview']}\n"
            for a in article_previews
        ])

        # Fill in prompt template (use replace to avoid issues with JSON braces)
        filled_prompt = filter_prompt.replace("{top_count}", str(config.top_news_count))
        filled_prompt = filled_prompt.replace("{selection_criteria}", config.selection_criteria)
        filled_prompt = filled_prompt.replace("{articles}", articles_text)

        # Create LLM client
        client = OpenAI(
            base_url=config.llm_filter.base_url,
            api_key=config.llm_filter.api_key
        )

        # Call LLM
        messages = [{"role": "user", "content": filled_prompt}]
        response = call_llm_with_retry(
            client=client,
            model=config.llm_filter.model_name,
            messages=messages,
            response_format=FilterResponse,
            max_retries=config.max_retries
        )

        if response is None:
            logger.error("Failed to get response from filter LLM")

            # Send error alert to admin
            try:
                from datetime import datetime
                from app.telegram_sender import send_admin_alert

                alert_data = {
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "stage": "LLM Filter",
                    "topic": "N/A",
                    "error": f"LLM API unavailable after {config.max_retries} retries"
                }

                send_admin_alert(config, "error", alert_data)
            except Exception as alert_error:
                logger.error(f"Failed to send LLM error alert: {alert_error}")

            return {"total": len(articles), "filtered": 0, "rejected": 0, "error": "LLM call failed"}

        logger.info(f"LLM selected {len(response.selected_ids)} articles: {response.selected_ids}")
        logger.info(f"Reasoning: {response.reasoning}")

        # Validate response
        if len(response.selected_ids) != config.top_news_count:
            logger.warning(
                f"LLM returned {len(response.selected_ids)} articles instead of {config.top_news_count}. "
                "Check prompts/filter.txt for clarity."
            )

        # Update article statuses
        filtered_count = 0
        rejected_count = 0

        selected_ids_set = set(response.selected_ids)
        valid_article_ids = {article.id for article in articles}

        # Check for invalid IDs
        invalid_ids = selected_ids_set - valid_article_ids
        if invalid_ids:
            logger.warning(f"LLM selected {len(invalid_ids)} invalid article IDs (not in parsed list): {invalid_ids}")

        for article in articles:
            if article.id in selected_ids_set:
                article.status = "filtered"
                filtered_count += 1
            else:
                article.status = "rejected"
                rejected_count += 1

        db.commit()

        logger.info(f"Updated statuses: {filtered_count} filtered, {rejected_count} rejected")

        return {
            "total": len(articles),
            "filtered": filtered_count,
            "rejected": rejected_count,
            "reasoning": response.reasoning
        }

    finally:
        if should_close_db:
            db.close()


def summarize_article(
    article: NewsArticle,
    config: Config,
    summary_prompt: str
) -> Optional[SummaryResponse]:
    """
    Summarize a single article using LLM.

    Args:
        article: NewsArticle object to summarize
        config: Configuration object with LLM settings
        summary_prompt: Loaded summary prompt template

    Returns:
        SummaryResponse object or None if failed
    """
    # Fill in prompt template (use replace to avoid issues with JSON braces)
    filled_prompt = summary_prompt.replace("{output_language}", config.output_language)
    filled_prompt = filled_prompt.replace("{title}", article.title)
    filled_prompt = filled_prompt.replace("{source}", article.source or "Unknown")
    filled_prompt = filled_prompt.replace("{content}", article.content or "")

    # Create LLM client
    client = OpenAI(
        base_url=config.llm_summary.base_url,
        api_key=config.llm_summary.api_key
    )

    # Call LLM
    messages = [{"role": "user", "content": filled_prompt}]
    response = call_llm_with_retry(
        client=client,
        model=config.llm_summary.model_name,
        messages=messages,
        response_format=SummaryResponse,
        max_retries=config.max_retries
    )

    return response


def summarize_news(config: Config, db: Optional[Session] = None, max_workers: int = 3) -> dict:
    """
    Summarize filtered news articles using LLM.

    Process:
    1. Select articles with status='filtered' from database
    2. For EACH article separately, send full text to LLM with summary prompt
    3. Process articles in parallel using ThreadPoolExecutor
    4. Save summary and update status to 'summarized'

    Args:
        config: Configuration object with LLM settings
        db: Database session (creates new if None)
        max_workers: Number of parallel workers for summarization

    Returns:
        Statistics dict with counts of successful/failed summarizations
    """
    should_close_db = False
    if db is None:
        db = get_session()
        should_close_db = True

    try:
        # Load summary prompt
        summary_prompt = load_prompt(config.summary_prompt_path)

        # Get all filtered articles
        articles = db.query(NewsArticle).filter(
            NewsArticle.status == "filtered"
        ).all()

        if not articles:
            logger.info("No filtered articles to summarize")
            return {"total": 0, "success": 0, "failed": 0}

        logger.info(f"Summarizing {len(articles)} articles using {max_workers} parallel workers")

        success_count = 0
        failed_count = 0

        # Process articles in parallel
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks
            future_to_article = {
                executor.submit(summarize_article, article, config, summary_prompt): article
                for article in articles
            }

            # Process completed tasks
            for future in as_completed(future_to_article):
                article = future_to_article[future]

                try:
                    response = future.result()

                    if response:
                        # Create new session for this thread
                        thread_db = get_session()
                        try:
                            # Refresh article in this session
                            fresh_article = thread_db.query(NewsArticle).filter(
                                NewsArticle.id == article.id
                            ).first()

                            if fresh_article:
                                fresh_article.title = response.title
                                fresh_article.summary = response.summary
                                fresh_article.status = "summarized"
                                thread_db.commit()

                                logger.info(f"Article {article.id}: Summarized successfully")
                                success_count += 1
                            else:
                                logger.error(f"Article {article.id}: Not found in database")
                                failed_count += 1
                        finally:
                            thread_db.close()
                    else:
                        logger.error(f"Article {article.id}: Summarization failed")
                        failed_count += 1

                except Exception as e:
                    logger.error(f"Article {article.id}: Error during summarization - {e}")
                    failed_count += 1

        logger.info(f"Summarization complete: {success_count} success, {failed_count} failed")

        return {
            "total": len(articles),
            "success": success_count,
            "failed": failed_count
        }

    finally:
        if should_close_db:
            db.close()


def process_all(config: Config) -> dict:
    """
    Run complete LLM processing pipeline: filter + summarize.

    Args:
        config: Configuration object

    Returns:
        Combined statistics from both stages
    """
    logger.info("Starting complete LLM processing pipeline")

    # Step 1: Filter news
    filter_stats = filter_news(config)
    logger.info(f"Filtering complete: {filter_stats}")

    # Step 2: Summarize filtered news
    summary_stats = summarize_news(config)
    logger.info(f"Summarization complete: {summary_stats}")

    logger.info("LLM processing pipeline complete")

    return {
        "filter": filter_stats,
        "summary": summary_stats
    }
