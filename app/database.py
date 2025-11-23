"""
Database module for News Denoiser.
Handles SQLAlchemy models, database connection, and session management.
"""

from datetime import datetime
from typing import Generator
from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Text,
    DateTime,
    Index,
    JSON,
    Float,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

Base = declarative_base()


class NewsArticle(Base):
    """
    Model for storing news articles with their processing status.

    Tracks articles through the entire pipeline from fetching to delivery.
    """
    __tablename__ = "news_articles"

    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)

    # Article metadata
    title = Column(Text, nullable=False)
    source = Column(String(255), nullable=True)
    link = Column(Text, nullable=False)  # Original Google News URL
    real_url = Column(Text, nullable=True)  # Real URL after Selenium redirect
    published_date = Column(DateTime, nullable=True)

    # Article content
    content = Column(Text, nullable=True)
    content_length = Column(Integer, nullable=True)
    summary = Column(Text, nullable=True)  # LLM-generated summary

    # Processing status
    # Possible values: pending, parsing, parsed, filtered, rejected, summarized, sent, failed
    status = Column(String(50), nullable=False, default="pending")
    retry_count = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)

    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Indexes for faster queries
    __table_args__ = (
        Index("idx_status", "status"),
        Index("idx_created_at", "created_at"),
        Index("idx_link", "link"),
    )

    def __repr__(self) -> str:
        return f"<NewsArticle(id={self.id}, title='{self.title[:50]}...', status='{self.status}')>"


class SentSummary(Base):
    """
    Model for tracking sent news digests.

    Stores history of sent summaries with references to included articles.
    """
    __tablename__ = "sent_summaries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sent_date = Column(DateTime, nullable=False, default=datetime.utcnow)
    summary_text = Column(Text, nullable=False)
    article_ids = Column(JSON, nullable=False)  # List of article IDs included in this digest
    llm_cost = Column(Float, nullable=True)  # Cost of LLM requests if tracked

    def __repr__(self) -> str:
        return f"<SentSummary(id={self.id}, sent_date='{self.sent_date}', articles={len(self.article_ids)})>"


# Global engine and session factory
engine = None
SessionLocal = None


def init_db(database_url: str = "sqlite:///news_denoiser.db") -> None:
    """
    Initialize database connection and create tables if they don't exist.

    Args:
        database_url: Database connection URL.
                     Defaults to SQLite, can be PostgreSQL URL from settings.
    """
    global engine, SessionLocal

    # Create engine with appropriate settings
    if database_url.startswith("sqlite"):
        # SQLite-specific settings
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},  # Allow multithreading
            echo=False,  # Set to True for SQL query logging
        )
    else:
        # PostgreSQL or other databases
        engine = create_engine(
            database_url,
            pool_size=10,
            max_overflow=20,
            echo=False,
        )

    # Create session factory
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    # Create all tables
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """
    Get database session for dependency injection or context manager usage.

    Yields:
        SQLAlchemy Session object

    Example:
        with next(get_db()) as db:
            articles = db.query(NewsArticle).all()
    """
    if SessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session() -> Session:
    """
    Get a new database session.

    Returns:
        SQLAlchemy Session object

    Note:
        Caller is responsible for closing the session.
    """
    if SessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")

    return SessionLocal()
