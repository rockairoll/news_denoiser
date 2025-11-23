"""
Configuration module for News Denoiser.
Uses Pydantic for validation and python-dotenv for environment variables.
"""

import os
from typing import List, Literal
from pathlib import Path
from pydantic import BaseModel, Field, field_validator
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv(override=True)


class LLMConfig(BaseModel):
    """Configuration for LLM API settings."""

    base_url: str = Field(
        ...,
        description="Base URL for LLM API (OpenAI-compatible endpoint)"
    )
    model_name: str = Field(
        ...,
        description="Model name to use for requests"
    )
    api_key: str = Field(
        ...,
        description="API key for authentication"
    )


class CleanupConfig(BaseModel):
    """Configuration for automatic database cleanup."""

    enabled: bool = Field(
        default=False,
        description="Enable automatic cleanup of old records"
    )
    days: int = Field(
        default=30,
        ge=1,
        description="Number of days to keep records (deletes all older records)"
    )


class Config(BaseModel):
    """
    Main configuration class with validation.

    Loads settings from environment variables with sensible defaults.
    All sensitive data (API keys, tokens) must be in .env file.
    """

    # Execution mode
    mode: Literal["once", "schedule"] = Field(
        default="once",
        description="Run mode: 'once' for single run, 'schedule' for periodic execution"
    )

    # Database settings
    db_type: Literal["sqlite", "postgres"] = Field(
        default="sqlite",
        description="Database type to use"
    )
    database_url: str = Field(
        default="sqlite:///news_denoiser.db",
        description="Database connection URL"
    )

    # News collection settings
    topics: List[str] = Field(
        ...,
        min_length=1,
        description="List of topics to search for in news"
    )
    language: Literal["ru", "en", "es", "de"] = Field(
        default="ru",
        description="Language code for news search"
    )
    output_language: Literal["ru", "en", "es", "de"] = Field(
        default="ru",
        description="Language for summaries and output (can differ from news search language)"
    )
    time_period: str = Field(
        default="1d",
        description="Time period for news search (e.g., '1d', '7d', '30d')"
    )
    collection_interval_hours: int = Field(
        default=6,
        ge=1,
        description="Interval between news collection runs (hours, used in schedule mode)"
    )

    # Content parsing settings
    max_workers: int = Field(
        default=6,
        ge=1,
        le=10,
        description="Number of parallel workers for URL resolution and content extraction"
    )
    max_retries: int = Field(
        default=3,
        ge=1,
        description="Maximum retry attempts for failed tasks"
    )

    # LLM processing settings
    filter_char_limit: int = Field(
        default=1000,
        ge=100,
        description="Character limit for article preview sent to filter LLM"
    )
    top_news_count: int = Field(
        default=10,
        ge=1,
        description="Number of top news articles to select"
    )
    selection_criteria: str = Field(
        default="",
        description="Criteria for filtering and selecting news articles"
    )

    # LLM API configurations
    llm_filter: LLMConfig = Field(
        ...,
        description="LLM configuration for news filtering"
    )
    llm_summary: LLMConfig = Field(
        ...,
        description="LLM configuration for news summarization"
    )

    # Cleanup settings
    cleanup: CleanupConfig = Field(
        default_factory=CleanupConfig,
        description="Database cleanup configuration"
    )

    # Telegram settings
    telegram_bot_token: str = Field(
        ...,
        description="Telegram bot token for sending messages"
    )
    telegram_chat_id: str = Field(
        ...,
        description="Telegram chat ID to send digest to"
    )

    # Admin alerts settings
    alerts_enabled: bool = Field(
        default=False,
        description="Enable admin alerts (requires admin_telegram_chat_id)"
    )
    admin_telegram_chat_id: str = Field(
        default="",
        description="Admin Telegram chat ID for alerts (optional)"
    )

    # Schedule settings (for schedule mode)
    send_time: str = Field(
        default="09:00",
        description="Time of day to send digest (HH:MM format, used in schedule mode)"
    )

    # Prompt file paths
    filter_prompt_path: Path = Field(
        default=Path("prompts/filter.txt"),
        description="Path to filter prompt file"
    )
    summary_prompt_path: Path = Field(
        default=Path("prompts/summary.txt"),
        description="Path to summary prompt file"
    )

    @field_validator("send_time")
    @classmethod
    def validate_time_format(cls, v: str) -> str:
        """Validate that send_time is in HH:MM format."""
        try:
            hours, minutes = v.split(":")
            h, m = int(hours), int(minutes)
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError
            return v
        except (ValueError, AttributeError):
            raise ValueError("send_time must be in HH:MM format (e.g., '09:00')")

    @field_validator("database_url")
    @classmethod
    def construct_database_url(cls, v: str, info) -> str:
        """Construct database URL based on db_type if using defaults."""
        db_type = info.data.get("db_type", "sqlite")

        # If postgres is selected but URL is still default, require proper URL
        if db_type == "postgres" and v == "sqlite:///news_denoiser.db":
            # Try to get from environment
            env_url = os.getenv("DATABASE_URL")
            if env_url:
                return env_url
            raise ValueError(
                "PostgreSQL selected but DATABASE_URL not provided in environment"
            )

        return v

    def load_prompt(self, prompt_type: Literal["filter", "summary"]) -> str:
        """
        Load prompt from file.

        Args:
            prompt_type: Type of prompt to load ('filter' or 'summary')

        Returns:
            Prompt text as string

        Raises:
            FileNotFoundError: If prompt file doesn't exist
        """
        path = self.filter_prompt_path if prompt_type == "filter" else self.summary_prompt_path

        if not path.exists():
            raise FileNotFoundError(f"Prompt file not found: {path}")

        return path.read_text(encoding="utf-8")


class FilterResponse(BaseModel):
    """
    Structured response from LLM for news filtering.

    LLM should return JSON matching this schema.
    """

    selected_ids: List[int] = Field(
        ...,
        description="List of article IDs selected as top news"
    )
    reasoning: str = Field(
        ...,
        description="Brief explanation of selection criteria and grouping logic"
    )


class SummaryResponse(BaseModel):
    """
    Structured response from LLM for news summarization.

    LLM should return JSON matching this schema.
    """

    summary: str = Field(
        ...,
        description="Concise summary of the news article"
    )
    key_points: List[str] = Field(
        default_factory=list,
        description="List of key points from the article"
    )


def load_config() -> Config:
    """
    Load and validate configuration from environment variables.

    Returns:
        Validated Config instance

    Raises:
        ValidationError: If configuration is invalid
    """
    config_data = {
        "mode": os.getenv("MODE", "once"),
        "db_type": os.getenv("DB_TYPE", "sqlite"),
        "database_url": os.getenv("DATABASE_URL", "sqlite:///news_denoiser.db"),
        "topics": [t.strip() for t in os.getenv("TOPICS", "").split(",") if t.strip()],
        "language": os.getenv("LANGUAGE", "ru"),
        "output_language": os.getenv("OUTPUT_LANGUAGE", "ru"),
        "time_period": os.getenv("TIME_PERIOD", "1d"),
        "collection_interval_hours": int(os.getenv("COLLECTION_INTERVAL_HOURS", "6")),
        "max_workers": int(os.getenv("MAX_WORKERS", "6")),
        "max_retries": int(os.getenv("MAX_RETRIES", "3")),
        "filter_char_limit": int(os.getenv("FILTER_CHAR_LIMIT", "1000")),
        "top_news_count": int(os.getenv("TOP_NEWS_COUNT", "10")),
        "selection_criteria": os.getenv("SELECTION_CRITERIA", ""),
        "llm_filter": {
            "base_url": os.getenv("LLM_FILTER_BASE_URL", ""),
            "model_name": os.getenv("LLM_FILTER_MODEL", ""),
            "api_key": os.getenv("LLM_API_KEY", ""),
        },
        "llm_summary": {
            "base_url": os.getenv("LLM_SUMMARY_BASE_URL", ""),
            "model_name": os.getenv("LLM_SUMMARY_MODEL", ""),
            "api_key": os.getenv("LLM_API_KEY", ""),
        },
        "cleanup": {
            "enabled": os.getenv("CLEANUP_ENABLED", "false").lower() == "true",
            "days": int(os.getenv("CLEANUP_DAYS", "30")),
        },
        "telegram_bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", ""),
        "alerts_enabled": os.getenv("ALERTS_ENABLED", "false").lower() == "true",
        "admin_telegram_chat_id": os.getenv("ADMIN_TELEGRAM_CHAT_ID", ""),
        "send_time": os.getenv("SEND_TIME", "09:00"),
    }

    return Config(**config_data)
