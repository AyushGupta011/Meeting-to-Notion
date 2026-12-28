"""
SQLAlchemy ORM models for persistent meeting job tracking.
Keeps audit trail even if Redis events are lost.
"""

from datetime import datetime
from typing import Optional
import uuid
import ssl

from sqlalchemy import (
    Boolean, Column, DateTime, Float, Integer,
    String, Text, JSON, ForeignKey, Enum as SAEnum, text
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.pool import NullPool

from src.config import get_settings

settings = get_settings()


def _normalize_database_url(database_url: str) -> str:
    """
    Ensure SQLAlchemy async engine always uses asyncpg for PostgreSQL.

    Railway and other providers often expose DATABASE_URL as postgres:// or
    postgresql://, which defaults to psycopg2 if no driver is specified.
    Also strips sslmode from URL since asyncpg handles SSL via connect_args.
    """
    from urllib.parse import urlparse, urlunparse, parse_qs, urlencode

    normalized = str(database_url or "").strip()
    if not normalized:
        return normalized

    # Parse URL
    parsed = urlparse(normalized)

    # Ensure asyncpg driver
    scheme = parsed.scheme
    if scheme == "postgres":
        scheme = "postgresql+asyncpg"
    elif scheme == "postgresql" and "+asyncpg" not in scheme:
        scheme = "postgresql+asyncpg"

    # Remove libpq-only params that asyncpg does not accept as kwargs.
    # Railway/Postgres providers may inject these in DATABASE_URL.
    if parsed.query:
        params = parse_qs(parsed.query)
        for key in [
            "sslmode",
            "channel_binding",
            "target_session_attrs",
            "gssencmode",
            "krbsrvname",
        ]:
            params.pop(key, None)
        query = urlencode(params, doseq=True) if params else ""
    else:
        query = ""

    # Rebuild URL
    result = urlunparse((
        scheme,
        parsed.netloc,
        parsed.path,
        parsed.params,
        query,
        parsed.fragment
    ))
    return result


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
    template = Column(String(50), nullable=False, default="general")
    retry_count = Column(Integer, default=0)
    errors = Column(JSON, default=list)

    # Public share settings
    share_slug = Column(String(64), unique=True, index=True, nullable=True)
    is_public = Column(Boolean, nullable=False, default=False)
    share_include_transcript = Column(Boolean, nullable=False, default=False)
    share_include_tasks = Column(Boolean, nullable=False, default=True)

    # Audio / transcript
    audio_file_path = Column(Text)
    transcript_length_chars = Column(Integer)

    # Notion output
    notion_page_id = Column(String(255))
    notion_task_count = Column(Integer, default=0)

    # Extraction results (stored for analytics + dashboard detail view)
    action_item_count = Column(Integer, default=0)
    decision_count = Column(Integer, default=0)
    key_topics = Column(JSON, default=list)
    sentiment = Column(String(20))
    tldr = Column(Text)
    full_summary = Column(Text)
    action_items_json = Column(JSON, default=list)
    decisions_json = Column(JSON, default=list)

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
    chunks_json = Column(JSON, nullable=True)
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


class AppUser(Base):
    """User account for extension auth (manual + Google OAuth)."""
    __tablename__ = "app_users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(255))
    password_hash = Column(String(255), nullable=True)
    auth_provider = Column(String(30), nullable=False, default="manual")
    subscription_plan = Column(String(20), nullable=False, default="free")
    payment_method = Column(String(50), nullable=True)
    stripe_customer_id = Column(String(100), nullable=True)
    stripe_subscription_id = Column(String(100), nullable=True)
    notes_used_in_period = Column(Integer, nullable=False, default=0)
    notes_period_start_at = Column(DateTime, nullable=True)
    subscription_start_at = Column(DateTime, nullable=True)
    subscription_renewal_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    
    # Notion OAuth multi-tenant support
    notion_access_token = Column(String(500), nullable=True)
    notion_workspace_id = Column(String(100), nullable=True)
    notion_workspace_name = Column(String(255), nullable=True)
    notion_token_updated_at = Column(DateTime, nullable=True)
    notion_meetings_db_id = Column(String(100), nullable=True)
    notion_tasks_db_id = Column(String(100), nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


#Async engine
_engine = None


def build_asyncpg_ssl(database_url: str):
    """
    Choose asyncpg SSL mode automatically across cloud and local Postgres providers.
    - Disables SSL for explicit sslmode=disable, localhost, or single-label internal
      hostnames (e.g. docker-compose `postgres`, Render internal `dpg-xxxx-a`).
    - Enables verified TLS for external hosts (Neon, Supabase, Render external, Railway).
    """
    from urllib.parse import urlparse, parse_qs

    raw = str(database_url or "").strip()
    if not raw:
        return False

    parsed = urlparse(raw)
    params = parse_qs(parsed.query)
    sslmode_vals = [v.lower() for v in params.get("sslmode", [])]
    if "disable" in sslmode_vals:
        return False

    host = (parsed.hostname or "").lower()
    if host in {"", "localhost", "127.0.0.1", "postgres", "db"} or "." not in host:
        return False

    return ssl.create_default_context()


def get_engine():
    global _engine
    if _engine is None:
        normalized_database_url = _normalize_database_url(settings.database_url)

        connect_args = {
            "ssl": build_asyncpg_ssl(settings.database_url),
            "server_settings": {"application_name": "meeting-agent"},
        }

        # Use NullPool to avoid stale pooled connections across serverless/scale-to-zero DBs (e.g. Neon).
        _engine = create_async_engine(
            normalized_database_url,
            echo=not settings.is_production,
            poolclass=NullPool,
            connect_args=connect_args,
        )
    return _engine


async def init_db() -> None:
    """Create all tables on startup (idempotent)."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Keep startup resilient for existing databases that predate subscription fields.
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS subscription_plan VARCHAR(20) NOT NULL DEFAULT 'free'"))
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS payment_method VARCHAR(50)"))
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS stripe_customer_id VARCHAR(100)"))
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS stripe_subscription_id VARCHAR(100)"))
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS notes_used_in_period INTEGER NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS notes_period_start_at TIMESTAMP"))
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS subscription_start_at TIMESTAMP"))
        await conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS subscription_renewal_at TIMESTAMP"))
        # Persist rich summary/task/decision payloads for the meetings dashboard.
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS tldr TEXT"))
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS full_summary TEXT"))
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS action_items_json JSON"))
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS decisions_json JSON"))
        # Meeting templates, public share links, and timestamped chunks for SRT export.
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS template VARCHAR(50) NOT NULL DEFAULT 'general'"))
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS share_slug VARCHAR(64)"))
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS is_public BOOLEAN NOT NULL DEFAULT FALSE"))
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS share_include_transcript BOOLEAN NOT NULL DEFAULT FALSE"))
        await conn.execute(text("ALTER TABLE meeting_jobs ADD COLUMN IF NOT EXISTS share_include_tasks BOOLEAN NOT NULL DEFAULT TRUE"))
        await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_meeting_jobs_share_slug ON meeting_jobs (share_slug)"))
        await conn.execute(text("ALTER TABLE transcripts ADD COLUMN IF NOT EXISTS chunks_json JSON"))


async def get_session() -> AsyncSession:
    from sqlalchemy.ext.asyncio import async_sessionmaker
    Session = async_sessionmaker(get_engine(), expire_on_commit=False)
    return Session()
