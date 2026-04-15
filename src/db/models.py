"""
SQLAlchemy ORM models for persistent meeting job tracking.
Keeps audit trail even if Redis events are lost.
"""

from datetime import datetime
from typing import Optional
import uuid

from sqlalchemy import (
    Boolean, Column, DateTime, Float, Integer,
    String, Text, JSON, ForeignKey, Enum as SAEnum
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship

from src.config import get_settings

settings = get_settings()


class Base(DeclarativeBase):
    pass


class MeetingJob(Base):
    """
    Tracks every meeting processing job end-to-end.
    Created when recording.completed fires, updated as pipeline progresses.
    """
    __tablename__ = "meeting_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    meeting_id = Column(String(255), unique=True, nullable=False, index=True)
    source = Column(String(50), nullable=False)        # zoom / google_meet / manual
    title = Column(String(500))
    host_email = Column(String(255))
    start_time = Column(DateTime)
    end_time = Column(DateTime)
    duration_minutes = Column(Float)

    # Processing
    status = Column(String(50), default="ingesting")   # ingesting/transcribing/processing/completed/failed
    processing_mode = Column(String(20), default="hybrid")
    retry_count = Column(Integer, default=0)
    errors = Column(JSON, default=list)

    # Audio / transcript
    audio_file_path = Column(Text)
    transcript_length_chars = Column(Integer)

    # Notion output
    notion_page_id = Column(String(255))
    notion_task_count = Column(Integer, default=0)

    # Extraction results (stored for analytics)
    action_item_count = Column(Integer, default=0)
    decision_count = Column(Integer, default=0)
    key_topics = Column(JSON, default=list)
    sentiment = Column(String(20))

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TranscriptRecord(Base):
    """Stores full transcripts for reprocessing / search."""
    __tablename__ = "transcripts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    meeting_id = Column(String(255), nullable=False, index=True)
    raw_text = Column(Text, nullable=False)
    chunk_count = Column(Integer)
    transcription_method = Column(String(50))    # assemblyai / whisper / deepgram / zoom_native
    created_at = Column(DateTime, default=datetime.utcnow)


class WebhookLog(Base):
    """Audit log of every incoming webhook — for debugging missed events."""
    __tablename__ = "webhook_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(String(50))
    event_type = Column(String(100))
    meeting_id = Column(String(255))
    payload_hash = Column(String(64))    # SHA256 — for dedup detection
    processed = Column(Boolean, default=False)
    received_at = Column(DateTime, default=datetime.utcnow)


#Async engine
_engine = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            settings.database_url,
            echo=not settings.is_production,
            pool_size=10,
            max_overflow=20,
        )
    return _engine


async def init_db() -> None:
    """Create all tables on startup (idempotent)."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncSession:
    from sqlalchemy.ext.asyncio import async_sessionmaker
    Session = async_sessionmaker(get_engine(), expire_on_commit=False)
    return Session()
