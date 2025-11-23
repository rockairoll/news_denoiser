"""
RSS fetcher module for News Denoiser.
Fetches news from Google News RSS feed and saves to database.
"""

import logging
from datetime import datetime
from typing import List, Optional
from urllib.parse import quote_plus
import feedparser
from sqlalchemy.orm import Session

from app.database import NewsArticle, get_session
from app.config import Config

# Configure logging
logger = logging.getLogger(__name__)


def build_google_news_url(topic: str, language: str, time_period: str) -> str:
    """
    Build Google News RSS URL with search parameters.

    Args:
        topic: Search topic/query
        language: Language code (ru, en, es, de)
        time_period: Time period for news (1d, 7d, 30d)

    Returns:
        Complete Google News RSS URL

    Example:
        >>> build_google_news_url("AI", "ru", "1d")
        'https://news.google.com/rss/search?q=AI&hl=ru&gl=RU&ceid=RU:ru&when=1d'
    """
    # URL encode the topic
    encoded_topic = quote_plus(topic)

    # Map language to country code (simplified, using uppercase language as country)
    country_map = {
        "ru": "RU",
        "en": "US",
        "es": "ES",
        "de": "DE",
    }
    country = country_map.get(language.lower(), "US")

    # Build URL with all parameters
    url = (
        f"https://news.google.com/rss/search?"
        f"q={encoded_topic}&"
        f"hl={language}&"
        f"gl={country}&"
        f"ceid={country}:{language}"
    )

    # Add time period if specified
    if time_period:
        url += f"&when={time_period}"

    logger.info(f"Built Google News RSS URL for topic '{topic}': {url}")
    return url


def validate_article_data(entry: dict) -> Optional[dict]:
    """
    Validate RSS feed entry and extract required fields.

    Args:
        entry: Feedparser entry object

    Returns:
        Dictionary with validated data or None if validation fails

    Validation rules:
        - title must not be empty
        - link must be a valid URL (starts with http)
        - published_date must be parseable
    """
    try:
        # Extract title
        title = entry.get("title", "").strip()
        if not title:
            logger.warning("Skipping entry: empty title")
            return None

        # Extract and validate link
        link = entry.get("link", "").strip()
        if not link or not link.startswith("http"):
            logger.warning(f"Skipping entry '{title}': invalid link '{link}'")
            return None

        # Extract source (optional, from source tag or fallback to publisher)
        source = None
        if "source" in entry and "title" in entry["source"]:
            source = entry["source"]["title"]
        elif "publisher" in entry:
            source = entry["publisher"]

        # Extract and parse published date
        published_date = None
        if "published_parsed" in entry and entry["published_parsed"]:
            try:
                # Convert time.struct_time to datetime
                time_struct = entry["published_parsed"]
                published_date = datetime(*time_struct[:6])
            except (ValueError, TypeError) as e:
                logger.warning(f"Failed to parse date for '{title}': {e}")

        return {
            "title": title,
            "link": link,
            "source": source,
            "published_date": published_date,
        }

    except Exception as e:
        logger.error(f"Unexpected error validating entry: {e}")
        return None


def fetch_and_save(topic: str, config: Config, db: Optional[Session] = None) -> int:
    """
    Fetch news from Google News RSS and save to database.

    Args:
        topic: Topic to search for
        config: Configuration object with language and time_period
        db: Database session (optional, will create if not provided)

    Returns:
        Number of articles saved to database

    Process:
        1. Build Google News RSS URL
        2. Fetch and parse RSS feed
        3. Validate each entry
        4. Save valid entries to database with status='pending' and retry_count=0
    """
    # Create database session if not provided
    if db is None:
        db = get_session()
        close_db = True
    else:
        close_db = False

    try:
        # Build RSS URL
        rss_url = build_google_news_url(topic, config.language, config.time_period)

        # Fetch RSS feed
        logger.info(f"Fetching RSS feed from: {rss_url}")
        feed = feedparser.parse(rss_url)

        # Check for feed errors
        if hasattr(feed, "bozo") and feed.bozo:
            logger.error(f"RSS feed parse error: {feed.bozo_exception}")
            # Continue anyway, some entries might be valid

        # Get entries
        entries = feed.get("entries", [])
        logger.info(f"Found {len(entries)} entries in RSS feed")

        if not entries:
            logger.warning("No entries found in RSS feed")
            return 0

        # Process and save entries
        saved_count = 0
        for entry in entries:
            # Validate entry data
            validated_data = validate_article_data(entry)
            if not validated_data:
                continue

            # Check if article already exists (by link to avoid duplicates)
            existing = db.query(NewsArticle).filter(
                NewsArticle.link == validated_data["link"]
            ).first()

            if existing:
                logger.debug(f"Article already exists: {validated_data['title'][:50]}...")
                continue

            # Create new article record
            article = NewsArticle(
                title=validated_data["title"],
                source=validated_data["source"],
                link=validated_data["link"],
                published_date=validated_data["published_date"],
                status="pending",
                retry_count=0,  # IMPORTANT: explicitly set retry_count to 0
            )

            db.add(article)
            saved_count += 1
            logger.debug(f"Added article: {validated_data['title'][:50]}...")

        # Commit all changes
        db.commit()
        logger.info(f"Successfully saved {saved_count} new articles to database")

        return saved_count

    except Exception as e:
        logger.error(f"Error fetching and saving RSS feed: {e}", exc_info=True)
        db.rollback()
        raise

    finally:
        if close_db:
            db.close()


def fetch_all_topics(config: Config) -> dict:
    """
    Fetch news for all topics from configuration.

    Args:
        config: Configuration object with topics list

    Returns:
        Dictionary mapping topic to number of articles saved

    Example:
        >>> results = fetch_all_topics(config)
        >>> print(results)
        {'AI': 15, 'Machine Learning': 12}
    """
    results = {}
    db = get_session()

    try:
        for topic in config.topics:
            logger.info(f"Fetching news for topic: {topic}")
            count = fetch_and_save(topic, config, db)
            results[topic] = count

        return results

    finally:
        db.close()
