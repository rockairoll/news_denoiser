"""
Telegram sender module for News Denoiser.
Sends news digests to Telegram channel or chat using Bot API.
"""

import logging
import requests
from typing import Optional
from datetime import datetime

from sqlalchemy.orm import Session

from app.database import NewsArticle, SentSummary, get_session
from app.config import Config

# Configure logging
logger = logging.getLogger(__name__)


def send_telegram_message(
    bot_token: str,
    chat_id: str,
    text: str,
    parse_mode: str = "Markdown"
) -> bool:
    """
    Send message to Telegram using Bot API.

    Args:
        bot_token: Telegram bot token
        chat_id: Chat ID to send message to
        text: Message text
        parse_mode: Parse mode (Markdown or HTML)

    Returns:
        True if sent successfully, False otherwise
    """
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True
    }

    try:
        response = requests.post(url, json=payload, timeout=10)
        response.raise_for_status()

        logger.info(f"Message sent successfully to chat {chat_id}")
        return True

    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to send Telegram message: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text}")
        return False


def format_digest(articles: list[NewsArticle], topic: str) -> str:
    """
    Format news digest message for Telegram.

    Args:
        articles: List of NewsArticle objects with summaries
        topic: Topic name for the digest

    Returns:
        Formatted message text with Markdown
    """
    if not articles:
        return f"📰 Новостей по теме *{topic}* не найдено"

    # Build header
    count = len(articles)
    date_str = datetime.now().strftime("%d.%m.%Y")
    message = f"📰 *Топ {count} новостей: {topic}*\n_{date_str}_\n\n"

    # Add each article
    for idx, article in enumerate(articles, 1):
        # Title and summary
        title = article.title.replace('*', '').replace('_', '').replace('[', '').replace(']', '')
        summary = article.summary.replace('*', '').replace('_', '').replace('[', '').replace(']', '')

        message += f"*{idx}. {title}*\n"
        message += f"{summary}\n"

        # Add read more link
        if article.real_url:
            # Escape parentheses in URL for Markdown
            url = article.real_url.replace('(', '%28').replace(')', '%29')
            message += f"[Читать полностью]({url})\n"

        message += "\n"

    return message.strip()


def send_digest(config: Config, topic: str, db: Optional[Session] = None) -> dict:
    """
    Send news digest to Telegram.

    Process:
    1. Select articles with status='summarized' from database
    2. Format digest message with all news
    3. Send to Telegram via Bot API
    4. Save to sent_summaries table
    5. Update article status to 'sent'

    Args:
        config: Configuration object with Telegram settings
        topic: Topic name for the digest
        db: Database session (creates new if None)

    Returns:
        Statistics dict with send status and article count
    """
    should_close_db = False
    if db is None:
        db = get_session()
        should_close_db = True

    try:
        # Get all summarized articles
        articles = db.query(NewsArticle).filter(
            NewsArticle.status == "summarized"
        ).order_by(NewsArticle.id).all()

        logger.info(f"Found {len(articles)} summarized articles to send")

        # Format digest message
        message_text = format_digest(articles, topic)

        # Send to Telegram
        success = send_telegram_message(
            bot_token=config.telegram_bot_token,
            chat_id=config.telegram_chat_id,
            text=message_text
        )

        if not success:
            logger.error("Failed to send digest to Telegram")

            # Send error alert to admin (but avoid recursion - only if admin chat != digest chat)
            try:
                if (config.alerts_enabled and config.admin_telegram_chat_id and
                    config.admin_telegram_chat_id != config.telegram_chat_id):

                    alert_data = {
                        "timestamp": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                        "stage": "Telegram Delivery",
                        "topic": topic,
                        "error": "Failed to send digest to Telegram channel"
                    }

                    send_admin_alert(config, "error", alert_data)
            except Exception as alert_error:
                logger.error(f"Failed to send Telegram error alert: {alert_error}")

            return {
                "success": False,
                "articles_count": len(articles),
                "error": "Telegram API error"
            }

        # Save to sent_summaries
        article_ids = [article.id for article in articles]
        sent_summary = SentSummary(
            sent_date=datetime.utcnow(),
            summary_text=message_text,
            article_ids=article_ids
        )
        db.add(sent_summary)

        # Update article statuses to 'sent'
        for article in articles:
            article.status = "sent"

        db.commit()

        logger.info(f"Digest sent successfully: {len(articles)} articles marked as sent")

        return {
            "success": True,
            "articles_count": len(articles),
            "sent_summary_id": sent_summary.id
        }

    except Exception as e:
        logger.error(f"Error sending digest: {e}")
        db.rollback()
        return {
            "success": False,
            "articles_count": 0,
            "error": str(e)
        }

    finally:
        if should_close_db:
            db.close()


def send_admin_alert(
    config: Config,
    alert_type: str,
    data: dict
) -> bool:
    """
    Send alert to admin Telegram chat.

    Args:
        config: Configuration object with alert settings
        alert_type: Type of alert ('success' or 'error')
        data: Alert data dictionary with relevant fields

    Returns:
        True if sent successfully, False otherwise or if alerts disabled
    """
    # Check if alerts are enabled and chat ID is set
    if not config.alerts_enabled or not config.admin_telegram_chat_id:
        logger.debug("Admin alerts disabled or chat ID not set")
        return False

    try:
        if alert_type == "success":
            # Format success alert
            topics = data.get("topics", [])
            topics_str = ", ".join(topics) if isinstance(topics, list) else str(topics)

            duration = data.get("duration", 0)
            fetched = data.get("fetched", 0)
            filtered = data.get("filtered", 0)
            sent = data.get("sent", 0)
            next_run = data.get("next_run", "")

            message = (
                f"✅ *Pipeline Completed*\n"
                f"Time: {data.get('timestamp', 'N/A')}\n"
                f"Duration: {duration}s\n"
                f"Topics: {topics_str}\n"
                f"Stats: {fetched} fetched → {filtered} filtered → {sent} sent"
            )

            if next_run:
                message += f"\nNext run: {next_run}"

        elif alert_type == "error":
            # Format error alert
            stage = data.get("stage", "Unknown")
            error_msg = data.get("error", "No error message")
            topic = data.get("topic", "N/A")

            message = (
                f"🚨 *ERROR: {stage}*\n"
                f"Time: {data.get('timestamp', 'N/A')}\n"
                f"Topic: {topic}\n"
                f"Error: {error_msg}"
            )

        else:
            logger.warning(f"Unknown alert type: {alert_type}")
            return False

        # Send message
        return send_telegram_message(
            bot_token=config.telegram_bot_token,
            chat_id=config.admin_telegram_chat_id,
            text=message
        )

    except Exception as e:
        logger.error(f"Failed to send admin alert: {e}")
        return False
