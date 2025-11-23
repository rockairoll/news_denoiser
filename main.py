#!/usr/bin/env python3
"""
News Denoiser - Main Entry Point.

Automated news aggregator that:
1. Fetches news from Google News RSS
2. Extracts full article content
3. Filters and summarizes with LLM
4. Sends digest to Telegram

Usage:
    python main.py              # Run once and exit
    MODE=schedule python main.py  # Run on schedule
"""

import sys
import logging
import signal
from datetime import datetime

import schedule
import time

from app.config import load_config
from app.database import init_db
from app.pipeline import run_pipeline_for_all_topics

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

# Global flag for graceful shutdown
shutdown_flag = False


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully."""
    global shutdown_flag
    logger.info(f"\nReceived signal {signum}, initiating graceful shutdown...")
    shutdown_flag = True


def run_once(config):
    """Run pipeline once and exit."""
    logger.info("=" * 80)
    logger.info("NEWS DENOISER - SINGLE RUN MODE")
    logger.info("=" * 80)

    try:
        stats = run_pipeline_for_all_topics(config)

        logger.info("\n" + "=" * 80)
        logger.info("FINAL STATISTICS")
        logger.info("=" * 80)
        logger.info(f"Topics processed: {stats['total_topics']}")
        logger.info(f"Successful: {stats['successful_topics']}")
        logger.info(f"Failed: {stats['failed_topics']}")

        # Exit with appropriate code
        if stats['failed_topics'] > 0:
            logger.warning(f"Some topics failed, exiting with code 1")
            sys.exit(1)
        else:
            logger.info("All topics processed successfully")
            sys.exit(0)

    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}", exc_info=True)
        sys.exit(1)


def schedule_job(config):
    """Job to be scheduled."""
    logger.info(f"\n{'=' * 80}")
    logger.info(f"Scheduled job triggered at {datetime.now()}")
    logger.info(f"{'=' * 80}")

    try:
        stats = run_pipeline_for_all_topics(config)
        logger.info(f"Scheduled job completed. Success: {stats['successful_topics']}/{stats['total_topics']}")
    except Exception as e:
        logger.error(f"Scheduled job failed: {e}", exc_info=True)


def run_scheduled(config):
    """Run pipeline on schedule."""
    logger.info("=" * 80)
    logger.info("NEWS DENOISER - SCHEDULED MODE")
    logger.info("=" * 80)
    logger.info(f"Schedule: Daily at {config.send_time}")
    logger.info(f"Collection interval: Every {config.collection_interval_hours} hours")
    logger.info("Press Ctrl+C to stop")
    logger.info("=" * 80)

    # Schedule daily digest at specific time
    schedule.every().day.at(config.send_time).do(schedule_job, config)

    # Optionally: schedule collection more frequently
    # schedule.every(config.collection_interval_hours).hours.do(schedule_job, config)

    logger.info(f"Next scheduled run: {schedule.next_run()}")

    # Run scheduler loop
    while not shutdown_flag:
        try:
            schedule.run_pending()
            time.sleep(60)  # Check every minute
        except KeyboardInterrupt:
            logger.info("\nKeyboard interrupt received, shutting down...")
            break
        except Exception as e:
            logger.error(f"Scheduler error: {e}", exc_info=True)
            time.sleep(60)  # Wait before retrying

    logger.info("Scheduler stopped")


def main():
    """Main entry point."""
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    logger.info("=" * 80)
    logger.info("NEWS DENOISER STARTING")
    logger.info("=" * 80)

    try:
        # Load configuration
        logger.info("Loading configuration...")
        config = load_config()
        logger.info(f"✓ Configuration loaded")
        logger.info(f"  - Mode: {config.mode}")
        logger.info(f"  - Topics: {', '.join(config.topics)}")
        logger.info(f"  - Language: {config.language}")
        logger.info(f"  - Output language: {config.output_language}")
        logger.info(f"  - Database: {config.db_type}")

        # Initialize database
        logger.info("\nInitializing database...")
        init_db(config.database_url)
        logger.info("✓ Database initialized")

        # Run based on mode
        logger.info("")
        if config.mode == "once":
            run_once(config)
        elif config.mode == "schedule":
            run_scheduled(config)
        else:
            logger.error(f"Unknown mode: {config.mode}")
            logger.error("Mode must be 'once' or 'schedule'")
            sys.exit(1)

    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
