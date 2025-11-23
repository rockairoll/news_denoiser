"""
Monitoring and metrics collection module for News Denoiser.
Tracks pipeline execution metrics, timing, and statistics.
"""

import time
import logging
from typing import Dict, Any, Optional
from datetime import datetime
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.database import NewsArticle, get_session

logger = logging.getLogger(__name__)


@dataclass
class PipelineMetrics:
    """Container for pipeline execution metrics."""

    # Counters
    articles_fetched: int = 0
    articles_parsed: int = 0
    articles_filtered: int = 0
    articles_rejected: int = 0
    articles_summarized: int = 0
    articles_sent: int = 0
    articles_failed: int = 0

    # Timers (seconds)
    rss_fetch_time: float = 0.0
    url_resolution_time: float = 0.0
    content_extraction_time: float = 0.0
    llm_filter_time: float = 0.0
    llm_summary_time: float = 0.0
    telegram_send_time: float = 0.0
    total_pipeline_time: float = 0.0

    # LLM costs (if tracking)
    llm_filter_tokens: int = 0
    llm_summary_tokens: int = 0
    estimated_cost_usd: float = 0.0

    # Timestamps
    started_at: Optional[str] = None
    completed_at: Optional[str] = None

    # Additional data
    topics_processed: list = field(default_factory=list)
    errors: list = field(default_factory=list)


class Timer:
    """Context manager for timing code execution."""

    def __init__(self, name: str = "Operation"):
        self.name = name
        self.start_time = None
        self.elapsed = 0.0

    def __enter__(self):
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.elapsed = time.time() - self.start_time
        logger.debug(f"{self.name} completed in {self.elapsed:.2f}s")
        return False


def get_database_stats(db: Optional[Session] = None) -> Dict[str, int]:
    """
    Get current database statistics by article status.

    Args:
        db: Database session (creates new if None)

    Returns:
        Dictionary with counts for each status
    """
    should_close = False
    if db is None:
        db = get_session()
        should_close = True

    try:
        stats = {}

        # Count articles by status
        for status in ["pending", "parsing", "parsed", "filtered", "rejected",
                      "summarized", "sent", "failed"]:
            count = db.query(NewsArticle).filter(
                NewsArticle.status == status
            ).count()
            stats[status] = count

        # Total articles
        stats["total"] = db.query(NewsArticle).count()

        return stats

    finally:
        if should_close:
            db.close()


def estimate_llm_cost(
    filter_tokens: int = 0,
    summary_tokens: int = 0,
    model_name: str = "gpt-4o-mini"
) -> float:
    """
    Estimate LLM API costs based on token usage.

    Args:
        filter_tokens: Tokens used for filtering
        summary_tokens: Tokens used for summarization
        model_name: Model name for pricing

    Returns:
        Estimated cost in USD
    """
    # Pricing per 1M tokens (approximate, as of 2024)
    pricing = {
        "gpt-4": {"input": 30.0, "output": 60.0},
        "gpt-4-turbo": {"input": 10.0, "output": 30.0},
        "gpt-4o": {"input": 5.0, "output": 15.0},
        "gpt-4o-mini": {"input": 0.15, "output": 0.6},
        "gpt-3.5-turbo": {"input": 0.5, "output": 1.5},
    }

    # Default to gpt-4o-mini if model not found
    rates = pricing.get(model_name, pricing["gpt-4o-mini"])

    # Assume 70% input, 30% output tokens (rough estimate)
    filter_cost = (
        (filter_tokens * 0.7 * rates["input"] / 1_000_000) +
        (filter_tokens * 0.3 * rates["output"] / 1_000_000)
    )

    summary_cost = (
        (summary_tokens * 0.7 * rates["input"] / 1_000_000) +
        (summary_tokens * 0.3 * rates["output"] / 1_000_000)
    )

    return filter_cost + summary_cost


def print_metrics_summary(metrics: PipelineMetrics, verbose: bool = True):
    """
    Print formatted metrics summary to console.

    Args:
        metrics: PipelineMetrics object with collected data
        verbose: If True, print detailed timing breakdown
    """
    print("\n" + "=" * 80)
    print("PIPELINE EXECUTION SUMMARY")
    print("=" * 80)

    # Time information
    if metrics.started_at and metrics.completed_at:
        print(f"\nExecution Period:")
        print(f"  Started:   {metrics.started_at}")
        print(f"  Completed: {metrics.completed_at}")
        print(f"  Duration:  {metrics.total_pipeline_time:.2f}s ({metrics.total_pipeline_time/60:.2f}m)")

    # Topics processed
    if metrics.topics_processed:
        print(f"\nTopics Processed: {', '.join(metrics.topics_processed)}")

    # Article flow
    print(f"\nArticle Flow:")
    print(f"  📥 Fetched:     {metrics.articles_fetched:>4}")
    print(f"  📝 Parsed:      {metrics.articles_parsed:>4}")
    print(f"  ✅ Filtered:    {metrics.articles_filtered:>4}")
    print(f"  ❌ Rejected:    {metrics.articles_rejected:>4}")
    print(f"  📊 Summarized:  {metrics.articles_summarized:>4}")
    print(f"  📤 Sent:        {metrics.articles_sent:>4}")
    print(f"  ⚠️  Failed:      {metrics.articles_failed:>4}")

    # Timing breakdown
    if verbose and metrics.total_pipeline_time > 0:
        print(f"\nTiming Breakdown:")

        stages = [
            ("RSS Fetching", metrics.rss_fetch_time),
            ("URL Resolution", metrics.url_resolution_time),
            ("Content Extraction", metrics.content_extraction_time),
            ("LLM Filtering", metrics.llm_filter_time),
            ("LLM Summarization", metrics.llm_summary_time),
            ("Telegram Sending", metrics.telegram_send_time),
        ]

        for stage_name, stage_time in stages:
            if stage_time > 0:
                percentage = (stage_time / metrics.total_pipeline_time) * 100
                print(f"  {stage_name:<20} {stage_time:>6.2f}s  ({percentage:>5.1f}%)")

    # LLM costs
    if metrics.llm_filter_tokens > 0 or metrics.llm_summary_tokens > 0:
        total_tokens = metrics.llm_filter_tokens + metrics.llm_summary_tokens
        print(f"\nLLM Usage:")
        print(f"  Filter tokens:    {metrics.llm_filter_tokens:>8,}")
        print(f"  Summary tokens:   {metrics.llm_summary_tokens:>8,}")
        print(f"  Total tokens:     {total_tokens:>8,}")

        if metrics.estimated_cost_usd > 0:
            print(f"  Estimated cost:   ${metrics.estimated_cost_usd:.4f}")

    # Errors
    if metrics.errors:
        print(f"\nErrors ({len(metrics.errors)}):")
        for i, error in enumerate(metrics.errors[:5], 1):  # Show first 5
            print(f"  {i}. {error}")
        if len(metrics.errors) > 5:
            print(f"  ... and {len(metrics.errors) - 5} more")

    print("\n" + "=" * 80)


def print_database_stats():
    """Print current database statistics."""
    stats = get_database_stats()

    print("\n" + "=" * 80)
    print("DATABASE STATISTICS")
    print("=" * 80)
    print(f"\nArticles by Status:")
    print(f"  Pending:      {stats.get('pending', 0):>4}")
    print(f"  Parsing:      {stats.get('parsing', 0):>4}")
    print(f"  Parsed:       {stats.get('parsed', 0):>4}")
    print(f"  Filtered:     {stats.get('filtered', 0):>4}")
    print(f"  Rejected:     {stats.get('rejected', 0):>4}")
    print(f"  Summarized:   {stats.get('summarized', 0):>4}")
    print(f"  Sent:         {stats.get('sent', 0):>4}")
    print(f"  Failed:       {stats.get('failed', 0):>4}")
    print(f"  {'─' * 20}")
    print(f"  Total:        {stats.get('total', 0):>4}")
    print("=" * 80)


def export_metrics_prometheus(metrics: PipelineMetrics) -> str:
    """
    Export metrics in Prometheus format.

    Args:
        metrics: PipelineMetrics object

    Returns:
        Prometheus-formatted metrics string
    """
    lines = []

    # Counters
    lines.append("# HELP news_denoiser_articles_total Total articles processed")
    lines.append("# TYPE news_denoiser_articles_total counter")
    lines.append(f'news_denoiser_articles_total{{stage="fetched"}} {metrics.articles_fetched}')
    lines.append(f'news_denoiser_articles_total{{stage="parsed"}} {metrics.articles_parsed}')
    lines.append(f'news_denoiser_articles_total{{stage="filtered"}} {metrics.articles_filtered}')
    lines.append(f'news_denoiser_articles_total{{stage="rejected"}} {metrics.articles_rejected}')
    lines.append(f'news_denoiser_articles_total{{stage="summarized"}} {metrics.articles_summarized}')
    lines.append(f'news_denoiser_articles_total{{stage="sent"}} {metrics.articles_sent}')
    lines.append(f'news_denoiser_articles_total{{stage="failed"}} {metrics.articles_failed}')

    # Timing
    lines.append("\n# HELP news_denoiser_stage_duration_seconds Stage execution duration")
    lines.append("# TYPE news_denoiser_stage_duration_seconds gauge")
    lines.append(f'news_denoiser_stage_duration_seconds{{stage="rss_fetch"}} {metrics.rss_fetch_time}')
    lines.append(f'news_denoiser_stage_duration_seconds{{stage="url_resolution"}} {metrics.url_resolution_time}')
    lines.append(f'news_denoiser_stage_duration_seconds{{stage="content_extraction"}} {metrics.content_extraction_time}')
    lines.append(f'news_denoiser_stage_duration_seconds{{stage="llm_filter"}} {metrics.llm_filter_time}')
    lines.append(f'news_denoiser_stage_duration_seconds{{stage="llm_summary"}} {metrics.llm_summary_time}')
    lines.append(f'news_denoiser_stage_duration_seconds{{stage="telegram_send"}} {metrics.telegram_send_time}')

    # LLM tokens
    lines.append("\n# HELP news_denoiser_llm_tokens_total Total LLM tokens used")
    lines.append("# TYPE news_denoiser_llm_tokens_total counter")
    lines.append(f'news_denoiser_llm_tokens_total{{type="filter"}} {metrics.llm_filter_tokens}')
    lines.append(f'news_denoiser_llm_tokens_total{{type="summary"}} {metrics.llm_summary_tokens}')

    # Cost
    lines.append("\n# HELP news_denoiser_llm_cost_usd Estimated LLM cost in USD")
    lines.append("# TYPE news_denoiser_llm_cost_usd gauge")
    lines.append(f'news_denoiser_llm_cost_usd {metrics.estimated_cost_usd}')

    return "\n".join(lines)
