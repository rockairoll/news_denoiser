"""
Content parser module for News Denoiser.
Resolves Google News redirect URLs using googlenewsdecoder and extracts article content.
"""

import logging
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

from bs4 import BeautifulSoup
import requests
from sqlalchemy.orm import Session
from googlenewsdecoder import gnewsdecoder

from app.database import NewsArticle, get_session
from app.config import Config

# Configure logging
logger = logging.getLogger(__name__)


def resolve_single_url(article_id: int, google_url: str) -> bool:
    """
    Resolve a single Google News redirect URL to real URL using googlenewsdecoder.

    Args:
        article_id: Database ID of the article
        google_url: Google News redirect URL

    Returns:
        True if successful, False otherwise

    Process:
        1. Use googlenewsdecoder to decode Google News URL
        2. Create thread-local DB session
        3. Update database with real_url and status='parsing'
        4. Handle errors with retry logic
    """
    logger.debug(f"Article {article_id}: Decoding Google News URL...")

    # Create thread-local database session
    db = get_session()

    try:
        # Decode URL using googlenewsdecoder (interval=1 to avoid rate limiting)
        result = gnewsdecoder(google_url, interval=1)

        if result.get("status"):
            real_url = result["decoded_url"]

            # Validate URL
            if not real_url or "news.google.com" in real_url:
                logger.warning(f"Article {article_id}: Decoded URL still contains Google News")
                return False

            # Update database
            article = db.query(NewsArticle).filter(NewsArticle.id == article_id).first()
            if article:
                article.real_url = real_url
                article.status = "parsing"
                db.commit()

                logger.info(f"Article {article_id}: Resolved URL successfully")
                return True
            else:
                logger.error(f"Article {article_id} not found in database")
                return False
        else:
            logger.warning(f"Article {article_id}: Failed to decode - {result.get('message', 'Unknown error')}")
            return False

    except Exception as e:
        logger.error(f"Article {article_id}: Error decoding URL - {e}", exc_info=True)
        return False
    finally:
        db.close()


def resolve_urls(config: Config, db: Optional[Session] = None) -> dict:
    """
    Resolve Google News redirect URLs to real URLs using googlenewsdecoder.

    Args:
        config: Configuration object with max_workers and max_retries
        db: Database session (optional, will create if not provided)

    Returns:
        Dictionary with statistics: {
            "total": int,
            "success": int,
            "failed": int,
            "skipped": int
        }

    Process:
        1. Query articles with status='pending' and retry_count < max_retries
        2. Skip articles where real_url is already set
        3. Use ThreadPoolExecutor to process URLs in parallel
        4. Update retry_count and error_message on failures
        5. Set status='failed' if retry_count >= max_retries
    """
    # Create database session if not provided
    if db is None:
        db = get_session()
        close_db = True
    else:
        close_db = False

    stats = {"total": 0, "success": 0, "failed": 0, "skipped": 0}

    try:
        # Query pending articles that need URL resolution
        articles = db.query(NewsArticle).filter(
            NewsArticle.status == "pending",
            NewsArticle.retry_count < config.max_retries,
            NewsArticle.real_url.is_(None)  # Skip articles with real_url already set
        ).all()

        stats["total"] = len(articles)

        if not articles:
            logger.info("No articles to resolve URLs for")
            return stats

        logger.info(f"Resolving URLs for {len(articles)} articles using {config.max_workers} threads")

        # Process URLs in parallel
        with ThreadPoolExecutor(max_workers=config.max_workers) as executor:
            # Submit tasks
            future_to_article = {
                executor.submit(resolve_single_url, article.id, article.link): article
                for article in articles
            }

            # Collect results
            for future in as_completed(future_to_article):
                article = future_to_article[future]
                try:
                    success = future.result()

                    if success:
                        stats["success"] += 1
                    else:
                        # Refresh article from DB and increment retry count
                        db.expire_all()  # Clear session cache
                        fresh_article = db.query(NewsArticle).filter(NewsArticle.id == article.id).first()
                        if fresh_article:
                            fresh_article.retry_count += 1
                            fresh_article.error_message = "Failed to decode Google News URL"

                            # Mark as failed if max retries reached
                            if fresh_article.retry_count >= config.max_retries:
                                fresh_article.status = "failed"
                                stats["failed"] += 1
                                logger.warning(f"Article {article.id}: Max retries reached, marking as failed")

                            db.commit()

                except Exception as e:
                    logger.error(f"Article {article.id}: Error in future - {e}")

                    # Refresh article from DB
                    db.expire_all()
                    fresh_article = db.query(NewsArticle).filter(NewsArticle.id == article.id).first()
                    if fresh_article:
                        fresh_article.retry_count += 1
                        fresh_article.error_message = str(e)

                        if fresh_article.retry_count >= config.max_retries:
                            fresh_article.status = "failed"
                            stats["failed"] += 1

                        db.commit()

        logger.info(f"URL resolution complete: {stats['success']} success, {stats['failed']} failed")
        return stats

    except Exception as e:
        logger.error(f"Error in resolve_urls: {e}", exc_info=True)
        raise
    finally:
        if close_db:
            db.close()


def extract_article_content(article_id: int, url: str) -> Optional[dict]:
    """
    Extract article content from URL using newspaper3k and BeautifulSoup.

    Args:
        article_id: Database ID of the article
        url: Real URL of the article

    Returns:
        Dictionary with extracted data or None if failed:
        {
            "content": str,
            "content_length": int
        }

    Process:
        1. Try newspaper3k first (specialized for news, ~7 sec timeout)
        2. If fails, fallback to BeautifulSoup (simple and fast, 15 sec timeout)
        3. Validate content is not empty (minimum 100 chars)
        4. Return extracted content and length
    """
    logger.debug(f"Article {article_id}: Extracting content from {url[:80]}...")

    # Try newspaper3k first (timeout: 7 seconds default)
    try:
        from newspaper import Article

        article = Article(url)
        article.download()
        article.parse()

        content = article.text.strip()

        if content and len(content) >= 100:
            logger.info(f"Article {article_id}: Extracted {len(content)} chars with newspaper3k")
            return {
                "content": content,
                "content_length": len(content)
            }
        else:
            logger.warning(f"Article {article_id}: newspaper3k extracted too little content ({len(content)} chars)")

    except Exception as e:
        logger.warning(f"Article {article_id}: newspaper3k failed - {e}")

    # Try BeautifulSoup second (timeout: 15 seconds)
    try:
        logger.debug(f"Article {article_id}: Trying BeautifulSoup")

        response = requests.get(url, timeout=15, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        response.raise_for_status()

        soup = BeautifulSoup(response.content, 'lxml')

        # Remove script and style elements
        for script in soup(["script", "style", "nav", "footer", "header"]):
            script.decompose()

        # Get text from paragraphs
        paragraphs = soup.find_all('p')
        content = '\n\n'.join(p.get_text().strip() for p in paragraphs if p.get_text().strip())

        if content and len(content) >= 100:
            logger.info(f"Article {article_id}: Extracted {len(content)} chars with BeautifulSoup")
            return {
                "content": content,
                "content_length": len(content)
            }
        else:
            logger.warning(f"Article {article_id}: BeautifulSoup extracted too little content ({len(content)} chars)")

    except Exception as e:
        logger.warning(f"Article {article_id}: BeautifulSoup failed - {e}")

    return None


def extract_content(config: Config, db: Optional[Session] = None) -> dict:
    """
    Extract content from articles with status='parsing'.

    Args:
        config: Configuration object with max_retries
        db: Database session (optional, will create if not provided)

    Returns:
        Dictionary with statistics: {
            "total": int,
            "success": int,
            "failed": int
        }

    Process:
        1. Query articles with status='parsing'
        2. Extract content using newspaper3k -> BeautifulSoup fallback
        3. Validate content length (minimum 100 chars)
        4. Update database with content and status='parsed'
        5. Handle errors with retry logic
    """
    # Create database session if not provided
    if db is None:
        db = get_session()
        close_db = True
    else:
        close_db = False

    stats = {"total": 0, "success": 0, "failed": 0}

    try:
        # Query articles ready for content extraction
        articles = db.query(NewsArticle).filter(
            NewsArticle.status == "parsing",
            NewsArticle.retry_count < config.max_retries
        ).all()

        stats["total"] = len(articles)

        if not articles:
            logger.info("No articles to extract content from")
            return stats

        logger.info(f"Extracting content from {len(articles)} articles using {config.max_workers} threads")

        # Process content extraction in parallel
        with ThreadPoolExecutor(max_workers=config.max_workers) as executor:
            # Submit tasks
            future_to_article = {
                executor.submit(extract_article_content, article.id, article.real_url): article
                for article in articles
            }

            # Collect results
            for future in as_completed(future_to_article):
                article = future_to_article[future]
                try:
                    result = future.result()

                    # Refresh article from DB
                    db.expire_all()
                    fresh_article = db.query(NewsArticle).filter(NewsArticle.id == article.id).first()

                    if fresh_article and result:
                        # Update database with content
                        fresh_article.content = result["content"]
                        fresh_article.content_length = result["content_length"]
                        fresh_article.status = "parsed"
                        db.commit()

                        stats["success"] += 1
                        logger.info(f"Article {article.id}: Content extracted successfully")
                    elif fresh_article:
                        # Increment retry count
                        fresh_article.retry_count += 1
                        fresh_article.error_message = "Failed to extract content (too short or empty)"

                        # Mark as failed if max retries reached
                        if fresh_article.retry_count >= config.max_retries:
                            fresh_article.status = "failed"
                            stats["failed"] += 1
                            logger.warning(f"Article {article.id}: Max retries reached, marking as failed")
                        else:
                            # Return to pending status for retry
                            fresh_article.status = "pending"

                        db.commit()

                except Exception as e:
                    logger.error(f"Article {article.id}: Unexpected error - {e}", exc_info=True)

                    # Refresh article from DB
                    db.expire_all()
                    fresh_article = db.query(NewsArticle).filter(NewsArticle.id == article.id).first()

                    if fresh_article:
                        fresh_article.retry_count += 1
                        fresh_article.error_message = str(e)

                        if fresh_article.retry_count >= config.max_retries:
                            fresh_article.status = "failed"
                            stats["failed"] += 1
                        else:
                            fresh_article.status = "pending"

                        db.commit()

        logger.info(f"Content extraction complete: {stats['success']} success, {stats['failed']} failed")
        return stats

    except Exception as e:
        logger.error(f"Error in extract_content: {e}", exc_info=True)
        raise
    finally:
        if close_db:
            db.close()


def parse_all(config: Config) -> dict:
    """
    Run complete parsing pipeline: URL resolution + content extraction.

    Args:
        config: Configuration object

    Returns:
        Dictionary with combined statistics

    This is a convenience function that runs both steps sequentially.
    """
    logger.info("Starting complete parsing pipeline")

    # Step 1: Resolve URLs
    url_stats = resolve_urls(config)

    # Step 2: Extract content
    content_stats = extract_content(config)

    combined_stats = {
        "url_resolution": url_stats,
        "content_extraction": content_stats
    }

    logger.info("Parsing pipeline complete")
    return combined_stats
