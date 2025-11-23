"""
News Denoiser Pipeline Module.
Orchestrates the complete workflow from RSS fetching to Telegram delivery.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, Any

from sqlalchemy.orm import Session

from app.config import Config
from app.database import get_session, NewsArticle
from app import rss_fetcher, content_parser, llm_processor, telegram_sender

# Configure logging
logger = logging.getLogger(__name__)


def cleanup_old_records(config: Config, db: Session) -> int:
    """
    Delete old records from database if cleanup is enabled.

    Args:
        config: Configuration object with cleanup settings
        db: Database session

    Returns:
        Number of deleted records
    """
    if not config.cleanup.enabled:
        logger.info("Database cleanup is disabled")
        return 0

    cutoff_date = datetime.now() - timedelta(days=config.cleanup.days)
    logger.info(f"Cleaning up records older than {config.cleanup.days} days (before {cutoff_date})")

    # Delete old records
    deleted_count = db.query(NewsArticle).filter(
        NewsArticle.created_at < cutoff_date
    ).delete()

    db.commit()
    logger.info(f"Deleted {deleted_count} old records")

    return deleted_count


def run_pipeline(config: Config, topic: str) -> Dict[str, Any]:
    """
    Run the complete news processing pipeline for a given topic.

    Pipeline stages:
    1. RSS Fetching: Collect news articles from Google News RSS
    2. Content Parsing: Resolve URLs and extract full article content
    3. LLM Processing: Filter and summarize selected articles
    4. Telegram Delivery: Send digest to Telegram
    5. Cleanup: Remove old records (if enabled)

    Args:
        config: Configuration object with all settings
        topic: News topic to search for

    Returns:
        Dictionary with statistics from all pipeline stages
    """
    logger.info("=" * 80)
    logger.info(f"Starting news pipeline for topic: {topic}")
    logger.info("=" * 80)

    pipeline_stats = {
        "topic": topic,
        "started_at": datetime.now().isoformat(),
        "rss": {},
        "parsing": {},
        "llm": {},
        "telegram": {},
        "cleanup": {},
        "success": False,
        "error": None
    }

    db = None

    try:
        db = get_session()

        # Stage 1: RSS Fetching
        logger.info("\n" + "=" * 80)
        logger.info("STAGE 1: RSS Fetching")
        logger.info("=" * 80)
        try:
            articles_count = rss_fetcher.fetch_and_save(topic, config, db)
            pipeline_stats["rss"] = {
                "articles_fetched": articles_count,
                "success": True
            }
            logger.info(f"✓ RSS fetching complete: {articles_count} articles fetched")
        except Exception as e:
            logger.error(f"✗ RSS fetching failed: {e}")
            pipeline_stats["rss"] = {"success": False, "error": str(e)}
            raise

        # Stage 2: Content Parsing
        logger.info("\n" + "=" * 80)
        logger.info("STAGE 2: Content Parsing")
        logger.info("=" * 80)
        try:
            parsing_stats = content_parser.parse_all(config)
            pipeline_stats["parsing"] = parsing_stats
            logger.info(f"✓ Content parsing complete: {parsing_stats.get('total_parsed', 0)} articles parsed")
        except Exception as e:
            logger.error(f"✗ Content parsing failed: {e}")
            pipeline_stats["parsing"] = {"success": False, "error": str(e)}
            raise

        # Stage 3: LLM Processing
        logger.info("\n" + "=" * 80)
        logger.info("STAGE 3: LLM Processing")
        logger.info("=" * 80)
        try:
            llm_stats = llm_processor.process_all(config)
            pipeline_stats["llm"] = llm_stats
            logger.info(f"✓ LLM processing complete")
            logger.info(f"  - Filtered: {llm_stats.get('filter', {}).get('filtered', 0)} articles")
            logger.info(f"  - Summarized: {llm_stats.get('summary', {}).get('success', 0)} articles")
        except Exception as e:
            logger.error(f"✗ LLM processing failed: {e}")
            pipeline_stats["llm"] = {"success": False, "error": str(e)}
            raise

        # Stage 4: Telegram Delivery
        logger.info("\n" + "=" * 80)
        logger.info("STAGE 4: Telegram Delivery")
        logger.info("=" * 80)
        try:
            telegram_stats = telegram_sender.send_digest(config, topic, db)
            pipeline_stats["telegram"] = telegram_stats
            if telegram_stats.get("success"):
                logger.info(f"✓ Telegram delivery complete: {telegram_stats.get('articles_count', 0)} articles sent")
            else:
                logger.warning(f"⚠ Telegram delivery issue: {telegram_stats.get('error', 'Unknown')}")
        except Exception as e:
            logger.error(f"✗ Telegram delivery failed: {e}")
            pipeline_stats["telegram"] = {"success": False, "error": str(e)}
            # Don't raise - telegram failure shouldn't stop cleanup

        # Stage 5: Cleanup
        logger.info("\n" + "=" * 80)
        logger.info("STAGE 5: Database Cleanup")
        logger.info("=" * 80)
        try:
            deleted_count = cleanup_old_records(config, db)
            pipeline_stats["cleanup"] = {
                "deleted_records": deleted_count,
                "success": True
            }
            if deleted_count > 0:
                logger.info(f"✓ Cleanup complete: {deleted_count} old records deleted")
            else:
                logger.info("✓ No old records to clean up")
        except Exception as e:
            logger.error(f"✗ Cleanup failed: {e}")
            pipeline_stats["cleanup"] = {"success": False, "error": str(e)}
            # Don't raise - cleanup failure shouldn't fail the entire pipeline

        # Pipeline success
        pipeline_stats["success"] = True
        pipeline_stats["completed_at"] = datetime.now().isoformat()

        logger.info("\n" + "=" * 80)
        logger.info("✓ PIPELINE COMPLETED SUCCESSFULLY")
        logger.info("=" * 80)

        # Send success alert to admin
        try:
            from app.telegram_sender import send_admin_alert

            started_at = datetime.fromisoformat(pipeline_stats["started_at"])
            duration = (datetime.now() - started_at).total_seconds()

            alert_data = {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "duration": int(duration),
                "topics": [topic],
                "fetched": pipeline_stats["rss"].get("articles_fetched", 0),
                "filtered": pipeline_stats["llm"].get("filter", {}).get("filtered", 0),
                "sent": pipeline_stats["telegram"].get("articles_count", 0),
            }

            send_admin_alert(config, "success", alert_data)
        except Exception as e:
            logger.error(f"Failed to send success alert: {e}")

    except Exception as e:
        pipeline_stats["error"] = str(e)
        pipeline_stats["completed_at"] = datetime.now().isoformat()
        logger.error("\n" + "=" * 80)
        logger.error(f"✗ PIPELINE FAILED: {e}")
        logger.error("=" * 80)

        # Send error alert to admin
        try:
            from app.telegram_sender import send_admin_alert

            alert_data = {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "stage": "Pipeline",
                "topic": topic,
                "error": str(e)
            }

            send_admin_alert(config, "error", alert_data)
        except Exception as alert_error:
            logger.error(f"Failed to send error alert: {alert_error}")

    finally:
        if db:
            db.close()

    return pipeline_stats


def run_pipeline_for_all_topics(config: Config) -> Dict[str, Any]:
    """
    Run pipeline for all topics configured in settings.

    Args:
        config: Configuration object with topics list

    Returns:
        Dictionary with statistics for each topic
    """
    logger.info("=" * 80)
    logger.info(f"Running pipeline for {len(config.topics)} topics")
    logger.info("=" * 80)

    all_stats = {
        "started_at": datetime.now().isoformat(),
        "topics": {},
        "total_topics": len(config.topics),
        "successful_topics": 0,
        "failed_topics": 0
    }

    for topic in config.topics:
        logger.info(f"\n\nProcessing topic: {topic}")
        topic_stats = run_pipeline(config, topic)
        all_stats["topics"][topic] = topic_stats

        if topic_stats.get("success"):
            all_stats["successful_topics"] += 1
        else:
            all_stats["failed_topics"] += 1

    all_stats["completed_at"] = datetime.now().isoformat()

    logger.info("\n" + "=" * 80)
    logger.info("ALL TOPICS PROCESSED")
    logger.info(f"Successful: {all_stats['successful_topics']}/{all_stats['total_topics']}")
    logger.info(f"Failed: {all_stats['failed_topics']}/{all_stats['total_topics']}")
    logger.info("=" * 80)

    return all_stats
