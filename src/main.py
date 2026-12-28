"""

FastAPI application entry point.
Wires together:
  - Zoom webhook router
  - Manual upload API
  - Health / status endpoints
  - Background event consumer worker
  - Google Meet Drive poller
  - Lifespan: connect Redis / start workers on startup
"""

import asyncio 
import hashlib
import hmac
import html
import os
import re
import secrets
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlencode, urlparse

import aiofiles
import httpx
import razorpay
from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, RedirectResponse
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy import select

# Allow running this file directly: `python main.py` from inside `src`.
if __package__ in (None, ""):
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

from src.config import get_settings
from src.db.models import (
    AppUser,
    MeetingJob,
    TranscriptRecord,
    _normalize_database_url,
    build_asyncpg_ssl,
    get_session,
    init_db,
)
from src.agents.extraction_agent import (
    get_meeting_template,
    list_meeting_templates,
    normalize_template_id,
)
from src.api.streaming import router as streaming_router
from src.ingestion.meet_ingestion import GoogleMeetDrivePoller, ingest_manual_upload
from src.ingestion.zoom_ingestion import router as zoom_router
from src.app_queue.event_consumer import (
    dispatch_recording_locally,
    get_consumer_stats,
    start_event_consumer,
)
from src.app_queue.redis_manager import get_redis
from src.transcription.pipeline import (
    upload_audio_to_assemblyai,
    upload_audio_to_gemini_files,
)
from src.utils.logger import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)
settings = get_settings()

# Background tasks handle
_background_tasks: list[asyncio.Task] = []
_consumer_task: Optional[asyncio.Task] = None
_startup_status: dict[str, bool] = {
    "redis": False,
    "database": False,
    "consumer": False,
    "drive_poller": False,
}
_ASSEMBLYAI_PREUPLOAD_MAX_BYTES = 25 * 1024 * 1024


def _is_consumer_alive() -> bool:
    return _consumer_task is not None and not _consumer_task.done()


def _iso_utc(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        return f"{value.isoformat()}Z"
    return value.isoformat()
_startup_dependency_timeout_seconds = 20
_jwt_algorithm = "HS256"
_google_oauth_state_ttl_seconds = 600
_notion_oauth_state_ttl_seconds = 600
pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


def _is_env_var_set(name: str) -> bool:
    value = os.getenv(name)
    return value is not None and str(value).strip() != ""


async def _run_database_migrations():
    """Run any pending schema migrations."""
    import asyncpg
    from src.db.models import get_engine
    
    db_url = str(settings.database_url or "").strip()
    
    if not db_url:
        logger.warning("schema.migration_skipped", reason="DATABASE_URL not configured")
        return
    
    # Strip libpq-only query params (sslmode, channel_binding, etc.) that asyncpg rejects.
    connection_str = _normalize_database_url(db_url).replace(
        "postgresql+asyncpg://", "postgresql://", 1
    )
    ssl_mode = build_asyncpg_ssl(db_url)
    
    # Define migrations as (column_name, column_definition)
    migrations = [
        ("notion_access_token", "VARCHAR(500)"),
        ("notion_workspace_id", "VARCHAR(100)"),
        ("notion_workspace_name", "VARCHAR(255)"),
        ("notion_token_updated_at", "TIMESTAMP"),
        ("notion_meetings_db_id", "VARCHAR(100)"),
        ("notion_tasks_db_id", "VARCHAR(100)"),
    ]
    
    try:
        # Create a direct asyncpg connection (bypasses the ORM engine and its statement cache)
        conn = await asyncpg.connect(connection_str, ssl=ssl_mode)
        try:
            for column_name, column_def in migrations:
                try:
                    await conn.execute(
                        f"ALTER TABLE app_users ADD COLUMN {column_name} {column_def}"
                    )
                    logger.info("schema.migration_success", column=column_name)
                except asyncpg.exceptions.DuplicateColumnError:
                    # Column already exists, which is fine
                    logger.debug("schema.migration_column_exists", column=column_name)
                except Exception as col_err:
                    logger.error("schema.migration_failed", column=column_name, error=str(col_err))
        finally:
            await conn.close()
    except Exception as exc:
        logger.error("schema.migration_connection_failed", error=str(exc))


class AuthRequest(BaseModel):   
    email: str
    password: str
    full_name: Optional[str] = None


class SubscriptionRequest(BaseModel):
    plan: Literal["free", "weekly", "monthly", "yearly"]
    payment_method: Optional[str] = None


class BillingCheckoutRequest(BaseModel):
    plan: Literal["weekly", "monthly", "yearly"]
    redirect_to: str


class BillingCheckoutResponse(BaseModel):
    checkout_url: str
    session_id: str


class BillingConfirmRequest(BaseModel):
    session_id: str


class UserProfile(BaseModel):
    id: str
    email: str
    full_name: Optional[str] = None
    provider: str
    subscription_plan: str
    payment_method: Optional[str] = None
    notes_used_in_period: int
    notes_limit: Optional[int] = None
    notes_period_start_at: Optional[datetime] = None
    notes_period_end_at: Optional[datetime] = None


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfile


class NotionCredentials(BaseModel):
    notion_access_token: Optional[str] = None
    notion_workspace_id: Optional[str] = None
    notion_workspace_name: Optional[str] = None
    notion_token_updated_at: Optional[datetime] = None
    is_connected: bool = False


class NotionDatabase(BaseModel):
    id: str
    title: str
    url: Optional[str] = None
    icon: Optional[str] = None


class NotionDatabaseList(BaseModel):
    databases: list[NotionDatabase] = []
    workspace_name: Optional[str] = None


class NotionDatabaseSelection(BaseModel):
    notion_meetings_db_id: str
    notion_tasks_db_id: str


_PLAN_NOTE_LIMITS: dict[str, Optional[int]] = {
    "free": None,  # Temporarily set to unlimited (free for all)
    "weekly": 14,
    "monthly": 80,
    "yearly": None,
}

_PLAN_PERIOD_DAYS: dict[str, int] = {
    "free": 7,
    "weekly": 7,
    "monthly": 30,
    "yearly": 365,
}

_PLAN_TO_RAZORPAY_PLAN_ATTR: dict[str, str] = {
    "weekly": "razorpay_weekly_plan_id",
    "monthly": "razorpay_monthly_plan_id",
    "yearly": "razorpay_yearly_plan_id",
}


def _is_supported_upload_content_type(content_type: Optional[str]) -> bool:
    """Accept known media types and tolerate optional codec parameters."""
    if not content_type:
        return False

    base_type = content_type.lower().split(";", 1)[0].strip()
    allowed_types = {
        "audio/mpeg",
        "audio/mp4",
        "audio/wav",
        "video/mp4",
        "audio/webm",
        "video/webm",
        "audio/x-m4a",
    }
    return base_type in allowed_types


def _normalize_email(email: str) -> str:
    return str(email or "").strip().lower()


def _clean_optional_header(value: Optional[str]) -> Optional[str]:
    """Normalize optional headers so empty/null-like values are treated as absent."""
    if value is None:
        return None
    cleaned = str(value).strip()
    if cleaned == "" or cleaned.lower() in {"null", "undefined", "none"}:
        return None
    return cleaned


def _utc_now() -> datetime:
    return datetime.utcnow()


def _period_end_for_plan(plan: str, period_start: Optional[datetime]) -> Optional[datetime]:
    days = _PLAN_PERIOD_DAYS.get(plan, 7)
    if not period_start:
        return None
    return period_start + timedelta(days=days)


def _refresh_user_quota_window(user: AppUser, now: Optional[datetime] = None) -> None:
    current = now or _utc_now()
    plan = str(user.subscription_plan or "free")
    period_days = _PLAN_PERIOD_DAYS.get(plan, 7)

    if not user.notes_period_start_at:
        user.notes_period_start_at = current
        user.notes_used_in_period = int(user.notes_used_in_period or 0)
        return

    if user.notes_period_start_at + timedelta(days=period_days) <= current:
        user.notes_period_start_at = current
        user.notes_used_in_period = 0


def _quota_status(user: AppUser) -> tuple[bool, Optional[int], int, Optional[datetime]]:
    _refresh_user_quota_window(user)
    plan = str(user.subscription_plan or "free")
    limit = _PLAN_NOTE_LIMITS.get(plan, 3)
    used = int(user.notes_used_in_period or 0)
    period_end = _period_end_for_plan(plan, user.notes_period_start_at)

    if limit is None:
        return True, None, used, period_end

    remaining = max(limit - used, 0)
    allowed = used < limit
    return allowed, remaining, used, period_end


def _create_access_token(user: AppUser) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "provider": user.auth_provider,
        "iat": now,
        "exp": now + (settings.auth_jwt_expire_minutes * 60),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_jwt_algorithm)


def _decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[_jwt_algorithm])
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid auth token") from exc


def _user_to_profile(user: AppUser) -> UserProfile:
    _refresh_user_quota_window(user)
    plan = str(user.subscription_plan or "free")
    return UserProfile(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        provider=user.auth_provider,
        subscription_plan=plan,
        payment_method=user.payment_method,
        notes_used_in_period=int(user.notes_used_in_period or 0),
        notes_limit=_PLAN_NOTE_LIMITS.get(plan, 3),
        notes_period_start_at=user.notes_period_start_at,
        notes_period_end_at=_period_end_for_plan(plan, user.notes_period_start_at),
    )


def _is_allowed_extension_redirect(redirect_to: str) -> bool:
    from urllib.parse import unquote
    
    # Try fully decoding the string in case it somehow arrived double-encoded
    decoded = unquote(str(redirect_to or ""))
    parsed = urlparse(decoded)
    
    # Allow Chrome, Edge/Chromium, and Firefox extensions
    if parsed.scheme in {"chrome-extension", "extension", "moz-extension"}:
        return True
        
    if parsed.scheme in {"http", "https"}:
        netloc = parsed.netloc.lower()
        # Allow localhost (development)
        if netloc in {
            "localhost",
            "127.0.0.1",
            "localhost:8000",
            "127.0.0.1:8000",
            "localhost:3000",
            "127.0.0.1:3000",
        }:
            return True
        # Allow production Render / Railway / Vercel / Amplify / custom domains
        if (
            netloc.endswith(".onrender.com")
            or netloc.endswith(".up.railway.app")
            or netloc.endswith(".vercel.app")
            or netloc.endswith(".amplifyapp.com")
            or netloc.endswith(".yukt.ai")
            or netloc == "yukt.ai"
        ):
            return True
    return False


def _append_query(url: str, values: dict[str, str]) -> str:
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode(values)}"


def _oauth_success_html(title: str, message: str, redirect_url: str) -> str:
        safe_title = html.escape(str(title or ""))
        safe_message = html.escape(str(message or ""))
        safe_redirect_url = html.escape(str(redirect_url or ""), quote=True)
        return f"""
        <!DOCTYPE html>
        <html>
            <head>
                <title>{safe_title}</title>
                <style>
                    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap');
                    body {{
                        font-family: 'Inter', sans-serif;
                        display: flex;
                        align-items: center;
                        justify-content: center;
                        height: 100vh;
                        margin: 0;
                        background-color: #f8fafc;
                        background-image: radial-gradient(circle at 50% 0%, #e0e7ff 0%, transparent 70%);
                        color: #1e293b;
                    }}
                    .card {{
                        text-align: center;
                        background: rgba(255, 255, 255, 0.9);
                        padding: 48px 40px;
                        border-radius: 24px;
                        box-shadow: 0 20px 40px rgba(0,0,0,0.04), 0 1px 3px rgba(0,0,0,0.05);
                        max-width: 480px;
                        border: 1px solid rgba(255, 255, 255, 0.5);
                        backdrop-filter: blur(10px);
                    }}
                    .icon {{
                        width: 64px;
                        height: 64px;
                        background-color: #dcfce7;
                        color: #22c55e;
                        border-radius: 50%;
                        display: flex;
                        align-items: center;
                        justify-content: center;
                        font-size: 32px;
                        margin: 0 auto 24px;
                    }}
                    h2 {{
                        margin: 0 0 16px;
                        color: #0f172a;
                        font-weight: 700;
                        font-size: 1.75rem;
                        letter-spacing: -0.02em;
                    }}
                    p {{
                        color: #64748b;
                        margin: 0 0 32px;
                        font-size: 1.05rem;
                        line-height: 1.6;
                    }}
                    a {{
                        display: inline-block;
                        padding: 14px 28px;
                        background-color: #2155ff;
                        color: white;
                        text-decoration: none;
                        border-radius: 12px;
                        font-weight: 600;
                        font-size: 1rem;
                        transition: background-color 0.2s, transform 0.1s;
                        box-shadow: 0 4px 12px rgba(33, 85, 255, 0.2);
                    }}
                    a:hover {{
                        background-color: #1a44cc;
                        transform: translateY(-1px);
                    }}
                </style>
            </head>
            <body>
                <div class="card">
                    <div class="icon">✓</div>
                    <h2>{safe_title}</h2>
                    <p>{safe_message}</p>
                    <a href="{safe_redirect_url}" data-yukt-extension-redirect="true">Return to Extension</a>
                </div>
            </body>
        </html>
        """


def _get_razorpay_client() -> razorpay.Client:
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(status_code=503, detail="Razorpay is not configured on server")
    return razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))


def _razorpay_plan_id_for_plan(plan: str) -> str:
    attr = _PLAN_TO_RAZORPAY_PLAN_ATTR.get(plan)
    if not attr:
        raise HTTPException(status_code=400, detail="Unsupported paid plan")
    plan_id = str(getattr(settings, attr, "") or "").strip()
    if not plan_id:
        raise HTTPException(status_code=503, detail=f"Razorpay plan is not configured for {plan} plan")
    return plan_id


def _plan_from_razorpay_plan_id(plan_id: str) -> Optional[str]:
    normalized = str(plan_id or "").strip()
    for plan, attr in _PLAN_TO_RAZORPAY_PLAN_ATTR.items():
        if normalized and normalized == str(getattr(settings, attr, "") or "").strip():
            return plan
    return None


def _format_price_label(amount_subunits: int, currency: str, period: str) -> str:
    currency_code = str(currency or "INR").upper()
    symbol = "₹" if currency_code == "INR" else f"{currency_code} "
    major = amount_subunits / 100
    if major.is_integer():
        amount_text = f"{int(major)}"
    else:
        amount_text = f"{major:.2f}"

    period_map = {
        "weekly": "week",
        "monthly": "month",
        "yearly": "year",
    }
    period_label = period_map.get(period, period)
    return f"{symbol}{amount_text}/{period_label}"


async def _get_current_user_from_bearer(authorization: Optional[str]) -> AppUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")

    token = authorization.split(" ", 1)[1].strip()
    claims = _decode_access_token(token)
    email = _normalize_email(claims.get("email", ""))
    if not email:
        raise HTTPException(status_code=401, detail="Invalid auth token")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == email))
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user


def _activate_paid_plan(
    user: AppUser,
    plan: str,
    now: datetime,
    billing_customer_id: Optional[str] = None,
    billing_subscription_id: Optional[str] = None,
    renewal_at: Optional[datetime] = None,
) -> None:
    user.subscription_plan = plan
    user.payment_method = "razorpay"
    user.subscription_start_at = now
    user.subscription_renewal_at = renewal_at or (now + timedelta(days=_PLAN_PERIOD_DAYS[plan]))
    user.notes_period_start_at = now
    user.notes_used_in_period = 0
    # Kept existing DB columns for backward compatibility with deployed schema.
    if billing_customer_id:
        user.stripe_customer_id = billing_customer_id
    if billing_subscription_id:
        user.stripe_subscription_id = billing_subscription_id


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    #Startup
    logger.info("app.starting", env=settings.app_env)

    # Connect Redis (non-fatal for API readiness)
    redis_url = str(settings.redis_url or "").strip()
    should_connect_redis = _is_env_var_set("REDIS_URL") or redis_url not in {
        "redis://localhost:6379",
        "redis://127.0.0.1:6379",
    }
    if should_connect_redis:
        try:
            await asyncio.wait_for(get_redis(), timeout=_startup_dependency_timeout_seconds)
            _startup_status["redis"] = True
        except Exception as exc:
            _startup_status["redis"] = False
            logger.warning("startup.redis_unavailable", error=str(exc), redis_url=redis_url)
    else:
        _startup_status["redis"] = False
        logger.warning("startup.redis_skipped", reason="REDIS_URL not configured")

    # Ensure relational tables are ready (non-fatal for API readiness)
    database_url = str(settings.database_url or "").strip()
    should_connect_database = _is_env_var_set("DATABASE_URL") or (
        "localhost" not in database_url and "127.0.0.1" not in database_url
    )
    if should_connect_database:
        try:
            await asyncio.wait_for(init_db(), timeout=_startup_dependency_timeout_seconds)
            # Run schema migrations
            await asyncio.wait_for(_run_database_migrations(), timeout=_startup_dependency_timeout_seconds)
            _startup_status["database"] = True
        except Exception as exc:
            _startup_status["database"] = False
            logger.warning("startup.database_unavailable", error=str(exc))
    else:
        _startup_status["database"] = False
        logger.warning("startup.database_skipped", reason="DATABASE_URL not configured")

    # Start event consumer worker only when Redis is ready
    global _consumer_task
    if _startup_status["redis"]:
        _consumer_task = asyncio.create_task(start_event_consumer())
        _background_tasks.append(_consumer_task)
        _startup_status["consumer"] = True
        logger.info("worker.consumer.started")
    else:
        _consumer_task = None
        _startup_status["consumer"] = False
        logger.warning("worker.consumer.skipped", reason="redis unavailable")

    # Start Google Meet Drive poller only when service account file is available.
    service_account_path = Path(str(settings.google_service_account_json or "")).expanduser()
    if service_account_path.exists():
        poller = GoogleMeetDrivePoller()
        poller_task = asyncio.create_task(poller.start())
        _background_tasks.append(poller_task)
        _startup_status["drive_poller"] = True
        logger.info("worker.drive_poller.started", path=str(service_account_path))
    else:
        _startup_status["drive_poller"] = False
        logger.warning(
            "worker.drive_poller.skipped",
            reason="service account file missing",
            path=str(service_account_path),
        )

    logger.info("app.ready", host=settings.app_host, port=settings.app_port)
    yield

    # ── Shutdown ─────────────────────────────────────────
    logger.info("app.shutting_down")
    for task in _background_tasks:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    try:
        redis_manager = await get_redis()
        if redis_manager._client:
            await redis_manager.disconnect()
    except Exception:
        pass
    logger.info("app.shutdown_complete")


#App

app = FastAPI(
    title="Meeting → Notion Agent",
    description="Hybrid AI pipeline: Zoom + Google Meet → LangGraph agents → Notion",
    version="1.0.0",
    lifespan=lifespan,
)

_extra_origins = [
    origin.strip().rstrip("/")
    for origin in str(settings.allowed_origins or "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:8000",
        "http://localhost:5173",
        *_extra_origins,
    ] if settings.is_production else ["*"],
    allow_origin_regex=(
        r"^(chrome-extension://.*|moz-extension://.*|https://.*\.vercel\.app|https://.*\.onrender\.com|https://.*\.amplifyapp\.com|https://(.*\.)?yukt\.ai)$"
        if settings.is_production
        else None
    ),
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

#Routers
app.include_router(zoom_router)
app.include_router(streaming_router)


#Health check

@app.get("/health", tags=["ops"])
async def health_check():
    # Keep healthcheck fast and non-blocking for platform probes.
    redis_ok = _startup_status.get("redis", False)
    db_ok = _startup_status.get("database", False)
    consumer_alive = _is_consumer_alive()
    last_poll_at = None
    if redis_ok:
        try:
            from src.app_queue.redis_manager import _redis_manager
            if _redis_manager is not None:
                last_poll_at = _redis_manager.last_poll_at
        except Exception:
            pass
    stats = get_consumer_stats(last_poll_at=last_poll_at)

    return {
        "status": "ok",
        "redis": "connected" if redis_ok else "disconnected",
        "database": "connected" if db_ok else "disconnected",
        "env": settings.app_env,
        "workers": len([t for t in _background_tasks if not t.done()]),
        "consumer_alive": consumer_alive,
        "consumer": stats,
        "startup": {
            **_startup_status,
            "consumer": consumer_alive,
        },
    }


@app.get("/", tags=["ops"])
async def root():
    return {"service": "Meeting → Notion Agent", "status": "running"}


@app.post("/api/auth/signup", response_model=AuthResponse, tags=["auth"])
async def auth_signup(payload: AuthRequest):
    email = _normalize_email(payload.email)
    password = str(payload.password or "")
    full_name = str(payload.full_name or "").strip() or None

    if "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email is required")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    session = await get_session()
    async with session:
        existing = await session.scalar(select(AppUser).where(AppUser.email == email))
        if existing:
            raise HTTPException(status_code=409, detail="Email already registered")

        user = AppUser(
            email=email,
            full_name=full_name,
            password_hash=pwd_context.hash(password),
            auth_provider="manual",
            subscription_plan="free",
            notes_used_in_period=0,
            notes_period_start_at=_utc_now(),
            subscription_start_at=_utc_now(),
            subscription_renewal_at=_utc_now() + timedelta(days=_PLAN_PERIOD_DAYS["free"]),
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    token = _create_access_token(user)
    return AuthResponse(access_token=token, user=_user_to_profile(user))


@app.post("/api/auth/login", response_model=AuthResponse, tags=["auth"])
async def auth_login(payload: AuthRequest):
    email = _normalize_email(payload.email)
    password = str(payload.password or "")

    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == email))
        if not user or not user.password_hash or not pwd_context.verify(password, user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid credentials")

    token = _create_access_token(user)
    return AuthResponse(access_token=token, user=_user_to_profile(user))


@app.get("/api/auth/google/start", tags=["auth"])
async def auth_google_start(redirect_to: str):
    if not settings.google_oauth_client_id or not settings.google_oauth_client_secret:
        raise HTTPException(status_code=500, detail="Google OAuth is not configured on server")

    if not _is_allowed_extension_redirect(redirect_to):
        raise HTTPException(status_code=400, detail="Invalid redirect target")

    now = int(time.time())
    state_token = jwt.encode(
        {
            "redirect_to": redirect_to,
            "scope": "google_oauth",
            "iat": now,
            "exp": now + _google_oauth_state_ttl_seconds,
        },
        settings.secret_key,
        algorithm=_jwt_algorithm,
    )

    params = urlencode(
        {
            "client_id": settings.google_oauth_client_id,
            "redirect_uri": settings.google_oauth_callback_url,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "consent",
            "state": state_token,
        }
    )
    auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{params}"
    return RedirectResponse(url=auth_url)


@app.get("/api/auth/google/callback", tags=["auth"])
async def auth_google_callback(code: str, state: str):
    try:
        state_data = jwt.decode(state, settings.secret_key, algorithms=[_jwt_algorithm])
    except JWTError as exc:
        raise HTTPException(status_code=400, detail="Invalid OAuth state") from exc

    redirect_to = str(state_data.get("redirect_to") or "")
    if state_data.get("scope") != "google_oauth" or not _is_allowed_extension_redirect(redirect_to):
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    token_payload = {
        "code": code,
        "client_id": settings.google_oauth_client_id,
        "client_secret": settings.google_oauth_client_secret,
        "redirect_uri": settings.google_oauth_callback_url,
        "grant_type": "authorization_code",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        token_response = await client.post("https://oauth2.googleapis.com/token", data=token_payload)
        if token_response.status_code >= 400:
            raise HTTPException(status_code=401, detail="Google token exchange failed")
        token_data = token_response.json()
        google_access_token = token_data.get("access_token")
        if not google_access_token:
            raise HTTPException(status_code=401, detail="Google token exchange failed")

        userinfo_response = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {google_access_token}"},
        )
        if userinfo_response.status_code >= 400:
            raise HTTPException(status_code=401, detail="Failed to fetch Google profile")
        userinfo = userinfo_response.json()

    email = _normalize_email(userinfo.get("email", ""))
    full_name = str(userinfo.get("name") or "").strip() or None
    if not email:
        raise HTTPException(status_code=400, detail="Google account email not found")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == email))
        if not user:
            user = AppUser(
                email=email,
                full_name=full_name,
                auth_provider="google",
                password_hash=None,
                subscription_plan="free",
                notes_used_in_period=0,
                notes_period_start_at=_utc_now(),
                subscription_start_at=_utc_now(),
                subscription_renewal_at=_utc_now() + timedelta(days=_PLAN_PERIOD_DAYS["free"]),
            )
            session.add(user)
        else:
            user.full_name = full_name or user.full_name
            user.auth_provider = "google"

        await session.commit()
        await session.refresh(user)

    app_token = _create_access_token(user)
    redirect_url = _append_query(
        redirect_to,
        {
            "auth_token": app_token,
            "user_email": user.email,
            "user_name": user.full_name or "",
            "provider": "google",
        },
    )
    if urlparse(redirect_to).scheme in {"http", "https"}:
        return RedirectResponse(url=redirect_url, status_code=302)

    from fastapi.responses import HTMLResponse
    return HTMLResponse(
        content=_oauth_success_html(
            "Login Successful!",
            "Your account has been securely authenticated.",
            redirect_url,
        )
    )


@app.get("/api/auth/notion/start", tags=["auth"])
async def auth_notion_start(
    redirect_to: str, 
    authorization: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None)
):
    if not settings.notion_oauth_client_id or not settings.notion_oauth_client_secret:
        raise HTTPException(status_code=500, detail="Notion OAuth is not configured on server")

    if not _is_allowed_extension_redirect(redirect_to):
        raise HTTPException(status_code=400, detail="Invalid redirect target")

    # Use token query parameter if authorization header is missing
    if not authorization and token:
        authorization = token

    # Extract user email from auth token if provided
    user_email = None
    if authorization:
        try:
            auth_token = authorization.replace("Bearer ", "") if authorization.startswith("Bearer ") else authorization
            payload = jwt.decode(auth_token, settings.secret_key, algorithms=[_jwt_algorithm])
            user_email = payload.get("email")
        except (JWTError, AttributeError):
            pass  # Continue without user email if token is invalid

    now = int(time.time())
    state_token = jwt.encode(
        {
            "redirect_to": redirect_to,
            "scope": "notion_oauth",
            "user_email": user_email,  # Include user email for multi-tenant
            "iat": now,
            "exp": now + _notion_oauth_state_ttl_seconds,
        },
        settings.secret_key,
        algorithm=_jwt_algorithm,
    )

    params = urlencode(
        {
            "client_id": settings.notion_oauth_client_id,
            "response_type": "code",
            "owner": "user",
            "redirect_uri": settings.notion_oauth_callback_url,
            "state": state_token,
        }
    )
    auth_url = f"https://api.notion.com/v1/oauth/authorize?{params}"
    return RedirectResponse(url=auth_url)


@app.get("/api/auth/notion/callback", tags=["auth"])
async def auth_notion_callback(code: str, state: str):
    try:
        state_data = jwt.decode(state, settings.secret_key, algorithms=[_jwt_algorithm])
    except JWTError as exc:
        raise HTTPException(status_code=400, detail="Invalid OAuth state") from exc

    redirect_to = str(state_data.get("redirect_to") or "")
    user_email = str(state_data.get("user_email") or "").strip()
    if state_data.get("scope") != "notion_oauth" or not _is_allowed_extension_redirect(redirect_to):
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    token_payload = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.notion_oauth_callback_url,
    }

    import base64
    auth_str = f"{settings.notion_oauth_client_id}:{settings.notion_oauth_client_secret}"
    b64_auth = base64.b64encode(auth_str.encode()).decode("ascii")

    async with httpx.AsyncClient(timeout=20.0) as client:
        token_response = await client.post(
            "https://api.notion.com/v1/oauth/token",
            json=token_payload,
            headers={
                "Authorization": f"Basic {b64_auth}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Notion-Version": "2022-06-28",
            },
        )
        if token_response.status_code >= 400:
            raise HTTPException(status_code=401, detail="Notion token exchange failed")

        token_data = token_response.json()
        notion_access_token = str(token_data.get("access_token") or "").strip()
        if not notion_access_token:
            raise HTTPException(status_code=401, detail="Notion token exchange failed")

        workspace_id = str(token_data.get("workspace_id") or "").strip()
        workspace_name = str(token_data.get("workspace_name") or "").strip()

    # Save Notion token to user's database record if user_email is available
    if user_email:
        session = await get_session()
        async with session:
            user = await session.scalar(select(AppUser).where(AppUser.email == user_email))
            if user:
                user.notion_access_token = notion_access_token
                user.notion_workspace_id = workspace_id
                user.notion_workspace_name = workspace_name or None
                user.notion_token_updated_at = _utc_now()
                await session.commit()

    redirect_url = _append_query(
        redirect_to,
        {
            "notion_access_token": notion_access_token,
            "notion_workspace_id": workspace_id,
            "notion_workspace_name": workspace_name,
            "provider": "notion",
        },
    )
    if urlparse(redirect_to).scheme in {"http", "https"}:
        return RedirectResponse(url=redirect_url, status_code=302)

    from fastapi.responses import HTMLResponse
    return HTMLResponse(
        content=_oauth_success_html(
            "Notion Connected!",
            f"Your Notion workspace '{workspace_name}' is now connected. You can now record meetings and they'll be saved to your Notion!",
            redirect_url,
        )
    )


@app.get("/api/auth/me", response_model=UserProfile, tags=["auth"])
async def auth_me(authorization: Optional[str] = Header(default=None, alias="Authorization")):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")

    token = authorization.split(" ", 1)[1].strip()
    claims = _decode_access_token(token)
    email = _normalize_email(claims.get("email", ""))
    if not email:
        raise HTTPException(status_code=401, detail="Invalid auth token")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == email))
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return _user_to_profile(user)


@app.get("/api/auth/notion/credentials", response_model=NotionCredentials, tags=["auth"])
async def get_notion_credentials(authorization: Optional[str] = Header(default=None, alias="Authorization")):
    """Retrieve the authenticated user's stored Notion OAuth credentials."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")

    token = authorization.split(" ", 1)[1].strip()
    claims = _decode_access_token(token)
    email = _normalize_email(claims.get("email", ""))
    if not email:
        raise HTTPException(status_code=401, detail="Invalid auth token")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == email))
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        
        return NotionCredentials(
            notion_access_token=user.notion_access_token,
            notion_workspace_id=user.notion_workspace_id,
            notion_workspace_name=user.notion_workspace_name,
            notion_token_updated_at=user.notion_token_updated_at,
            is_connected=bool(user.notion_access_token),
        )


@app.get("/api/auth/notion/databases", response_model=NotionDatabaseList, tags=["auth"])
async def list_notion_databases(authorization: Optional[str] = Header(default=None, alias="Authorization")):
    """List all databases accessible to the user in their Notion workspace."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")

    token = authorization.split(" ", 1)[1].strip()
    claims = _decode_access_token(token)
    email = _normalize_email(claims.get("email", ""))
    if not email:
        raise HTTPException(status_code=401, detail="Invalid auth token")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == email))
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        
        if not user.notion_access_token:
            raise HTTPException(status_code=400, detail="User has not connected Notion")

    # Fetch user's databases from Notion API
    headers = {
        "Authorization": f"Bearer {user.notion_access_token}",
        "Notion-Version": "2022-06-28",
    }
    
    databases = []
    start_cursor = None
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            while True:
                params = {"filter": {"value": "database", "property": "object"}}
                if start_cursor:
                    params["start_cursor"] = start_cursor
                
                response = await client.post(
                    "https://api.notion.com/v1/search",
                    json=params,
                    headers=headers,
                )
                
                if response.status_code >= 400:
                    logger.error(
                        "notion.list_databases_failed",
                        status_code=response.status_code,
                        response_text=response.text,
                    )
                    raise HTTPException(
                        status_code=response.status_code,
                        detail="Failed to fetch Notion databases"
                    )
                
                data = response.json()
                
                for result in data.get("results", []):
                    db_id = result.get("id", "")
                    title = result.get("title", [])
                    if title and isinstance(title, list) and len(title) > 0:
                        title_text = title[0].get("plain_text", "Untitled")
                    else:
                        title_text = "Untitled"
                    
                    icon_data = result.get("icon")
                    icon_emoji = icon_data.get("emoji", "") if isinstance(icon_data, dict) else ""
                    
                    databases.append(NotionDatabase(
                        id=db_id,
                        title=title_text,
                        url=result.get("url", ""),
                        icon=icon_emoji,
                    ))
                
                # Check for pagination
                if data.get("has_more"):
                    start_cursor = data.get("next_cursor")
                else:
                    break
        
        return NotionDatabaseList(
            databases=databases,
            workspace_name=user.notion_workspace_name,
        )
    
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Notion API timeout")
    except Exception as exc:
        logger.error("notion.list_databases_exception", error=str(exc))
        raise HTTPException(status_code=500, detail="Failed to list Notion databases")


@app.post("/api/auth/notion/set-databases", tags=["auth"])
async def set_notion_databases(
    selection: NotionDatabaseSelection,
    authorization: Optional[str] = Header(default=None, alias="Authorization")
):
    """Save the user's selected Notion database IDs."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")

    token = authorization.split(" ", 1)[1].strip()
    claims = _decode_access_token(token)
    email = _normalize_email(claims.get("email", ""))
    if not email:
        raise HTTPException(status_code=401, detail="Invalid auth token")

    if not selection.notion_meetings_db_id or not selection.notion_tasks_db_id:
        raise HTTPException(status_code=400, detail="Both database IDs are required")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == email))
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        
        user.notion_meetings_db_id = selection.notion_meetings_db_id
        user.notion_tasks_db_id = selection.notion_tasks_db_id
        await session.commit()
        
        logger.info(
            "notion.databases_saved",
            user_email=email,
            meetings_db_id=selection.notion_meetings_db_id,
            tasks_db_id=selection.notion_tasks_db_id,
        )
        
        return {"status": "saved"}


@app.get("/api/billing/plans", tags=["billing"])
async def billing_plans():
    plans: dict[str, dict[str, Optional[str]]] = {
        "free": {
            "plan": "free",
            "price_label": "₹0",
            "notes_label": "3 notes/week",
        },
        "weekly": {
            "plan": "weekly",
            "price_label": "Shown at checkout",
            "notes_label": "14 notes/week",
        },
        "monthly": {
            "plan": "monthly",
            "price_label": "Shown at checkout",
            "notes_label": "80 notes/month",
        },
        "yearly": {
            "plan": "yearly",
            "price_label": "Shown at checkout",
            "notes_label": "Unlimited/year",
        },
    }

    try:
        client = _get_razorpay_client()
    except HTTPException:
        return {"plans": plans}

    for paid_plan in ("weekly", "monthly", "yearly"):
        try:
            plan_id = _razorpay_plan_id_for_plan(paid_plan)
            razorpay_plan = client.plan.fetch(plan_id)
            item = razorpay_plan.get("item") or {}
            amount = int(item.get("amount") or 0)
            currency = str(item.get("currency") or "INR")
            if amount > 0:
                plans[paid_plan]["price_label"] = _format_price_label(amount, currency, paid_plan)
        except Exception:
            continue

    return {"plans": plans}


@app.post("/api/billing/checkout-session", response_model=BillingCheckoutResponse, tags=["billing"])
async def billing_checkout_session(
    payload: BillingCheckoutRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    client = _get_razorpay_client()
    if not _is_allowed_extension_redirect(payload.redirect_to):
        raise HTTPException(status_code=400, detail="Invalid redirect target")

    user = await _get_current_user_from_bearer(authorization)
    now = _utc_now()
    plan = payload.plan
    razorpay_plan_id = _razorpay_plan_id_for_plan(plan)

    try:
        subscription = client.subscription.create(
            {
                "plan_id": razorpay_plan_id,
                "customer_notify": 1,
                "total_count": 1,
                "quantity": 1,
                "expire_by": int((now + timedelta(hours=1)).timestamp()),
            }
        )

        subscription_id = str(subscription.get("id") or "")
        if not subscription_id:
            raise HTTPException(status_code=502, detail="Failed to create Razorpay subscription")

        callback_url = _append_query(
            payload.redirect_to,
            {
                "billing_status": "success",
                "billing_session_id": subscription_id,
            },
        )

        try:
            client.subscription.edit(
                subscription_id,
                {
                    "notes": {
                        "app_user_id": str(user.id),
                        "app_user_email": user.email,
                        "plan": plan,
                        "callback_url": callback_url,
                        "created_at": now.isoformat(),
                    },
                },
            )
        except Exception as edit_exc:
            # If edit fails, we can still proceed since the subscription was created
            print(f"Warning: Failed to add notes to Razorpay subscription: {edit_exc}")

        short_url = str(subscription.get("short_url") or "").strip()
        checkout_url = short_url or callback_url
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create Razorpay checkout: {exc}") from exc

    return BillingCheckoutResponse(checkout_url=checkout_url, session_id=subscription_id)


@app.post("/api/billing/confirm", response_model=UserProfile, tags=["billing"])
async def billing_confirm(
    payload: BillingConfirmRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    client = _get_razorpay_client()
    user = await _get_current_user_from_bearer(authorization)

    try:
        subscription = client.subscription.fetch(payload.session_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid Razorpay subscription: {exc}") from exc

    subscription_status = str(subscription.get("status") or "").strip().lower()
    if subscription_status not in {"authenticated", "active", "completed", "charged"}:
        raise HTTPException(status_code=400, detail="Razorpay subscription payment is not completed yet")

    notes = subscription.get("notes") or {}
    session_user_email = _normalize_email(notes.get("app_user_email", ""))
    plan = str(notes.get("plan") or "").strip()

    if not plan:
        plan_id = str(subscription.get("plan_id") or "").strip()
        plan = _plan_from_razorpay_plan_id(plan_id) or ""

    if session_user_email and session_user_email != user.email:
        raise HTTPException(status_code=403, detail="Checkout session does not belong to authenticated user")
    if plan not in {"weekly", "monthly", "yearly"}:
        raise HTTPException(status_code=400, detail="Plan metadata missing from Razorpay subscription")

    billing_subscription_id = str(subscription.get("id") or "")
    billing_customer_id = str(subscription.get("customer_id") or "")

    renewal_at = None
    period_end = subscription.get("current_end")
    if period_end:
        renewal_at = datetime.fromtimestamp(int(period_end), tz=timezone.utc)

    now = _utc_now()
    session = await get_session()
    async with session:
        db_user = await session.scalar(select(AppUser).where(AppUser.id == user.id))
        if not db_user:
            raise HTTPException(status_code=401, detail="User not found")

        _activate_paid_plan(
            db_user,
            plan=plan,
            now=now,
            billing_customer_id=billing_customer_id or None,
            billing_subscription_id=billing_subscription_id or None,
            renewal_at=renewal_at,
        )

        await session.commit()
        await session.refresh(db_user)
        return _user_to_profile(db_user)


@app.post("/api/webhooks/razorpay", tags=["billing"])
async def razorpay_webhook(
    request: Request,
    razorpay_signature: Optional[str] = Header(default=None, alias="X-Razorpay-Signature"),
):
    payload = await request.body()

    if settings.razorpay_webhook_secret:
        computed = hmac.new(
            key=settings.razorpay_webhook_secret.encode("utf-8"),
            msg=payload,
            digestmod=hashlib.sha256,
        ).hexdigest()
        if not razorpay_signature or not hmac.compare_digest(computed, razorpay_signature):
            raise HTTPException(status_code=400, detail="Invalid Razorpay webhook signature")

    try:
        event = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid Razorpay webhook payload: {exc}") from exc

    event_type = str(event.get("event") or "")
    payload_entity = event.get("payload") or {}
    subscription_entity = (payload_entity.get("subscription") or {}).get("entity") or {}

    if event_type in {"subscription.activated", "subscription.charged", "subscription.authenticated", "subscription.completed"}:
        billing_customer_id = str(subscription_entity.get("customer_id") or "")
        billing_subscription_id = str(subscription_entity.get("id") or "")
        renewal_at = None
        current_end = subscription_entity.get("current_end")
        if current_end:
            renewal_at = datetime.fromtimestamp(int(current_end), tz=timezone.utc)

        notes = subscription_entity.get("notes") or {}
        plan = str(notes.get("plan") or "").strip() or None
        if not plan:
            plan = _plan_from_razorpay_plan_id(str(subscription_entity.get("plan_id") or "").strip())

        session = await get_session()
        async with session:
            db_user = None
            if billing_customer_id:
                db_user = await session.scalar(select(AppUser).where(AppUser.stripe_customer_id == billing_customer_id))

            if db_user and plan in {"weekly", "monthly", "yearly"}:
                _activate_paid_plan(
                    db_user,
                    plan=plan,
                    now=_utc_now(),
                    billing_customer_id=billing_customer_id,
                    billing_subscription_id=billing_subscription_id or None,
                    renewal_at=renewal_at,
                )
                await session.commit()

    if event_type in {"subscription.cancelled", "subscription.halted"}:
        billing_customer_id = str(subscription_entity.get("customer_id") or "")
        if billing_customer_id:
            session = await get_session()
            async with session:
                db_user = await session.scalar(select(AppUser).where(AppUser.stripe_customer_id == billing_customer_id))
                if db_user:
                    now = _utc_now()
                    db_user.subscription_plan = "free"
                    db_user.payment_method = None
                    db_user.subscription_start_at = now
                    db_user.subscription_renewal_at = now + timedelta(days=_PLAN_PERIOD_DAYS["free"])
                    db_user.notes_period_start_at = now
                    db_user.notes_used_in_period = 0
                    db_user.stripe_subscription_id = None
                    await session.commit()

    return {"received": True}


@app.post("/api/auth/subscribe", response_model=UserProfile, tags=["auth"])
async def auth_subscribe(
    payload: SubscriptionRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    user = await _get_current_user_from_bearer(authorization)

    plan = payload.plan
    if plan != "free":
        raise HTTPException(status_code=400, detail="Paid plans must be activated via Razorpay checkout")

    now = _utc_now()
    session = await get_session()
    async with session:
        db_user = await session.scalar(select(AppUser).where(AppUser.id == user.id))
        if not db_user:
            raise HTTPException(status_code=401, detail="User not found")

        db_user.subscription_plan = plan
        db_user.payment_method = None
        db_user.subscription_start_at = now
        db_user.subscription_renewal_at = now + timedelta(days=_PLAN_PERIOD_DAYS[plan])
        db_user.notes_period_start_at = now
        db_user.notes_used_in_period = 0
        db_user.stripe_subscription_id = None

        await session.commit()
        await session.refresh(db_user)
        return _user_to_profile(db_user)


async def _persist_initial_meeting_job(
    meeting_id: str,
    title: str,
    source: str,
    host_email: Optional[str],
    audio_file_path: str,
    template: str = "general",
) -> None:
    """Create initial MeetingJob row so uploads appear immediately in /api/meetings."""
    try:
        session = await get_session()
        async with session:
            existing = await session.scalar(
                select(MeetingJob).where(MeetingJob.meeting_id == meeting_id)
            )
            if existing is None:
                session.add(
                    MeetingJob(
                        meeting_id=meeting_id,
                        source=source,
                        title=title or "Uploaded recording",
                        template=normalize_template_id(template),
                        host_email=_normalize_email(host_email) if host_email else None,
                        start_time=_utc_now(),
                        status="queued",
                        audio_file_path=audio_file_path,
                    )
                )
                await session.commit()
    except Exception as exc:
        logger.warning("meetings.initial_persist_failed", meeting_id=meeting_id, error=str(exc))


def _serialize_meeting_job(job: MeetingJob, is_live: bool = False) -> dict:
    notion_url = (
        f"https://notion.so/{str(job.notion_page_id).replace('-', '')}"
        if job.notion_page_id
        else None
    )
    template_id, template_cfg = get_meeting_template(getattr(job, "template", "general"))
    share_slug = getattr(job, "share_slug", None)
    is_public = bool(getattr(job, "is_public", False))
    return {
        "meeting_id": job.meeting_id,
        "title": job.title or "Untitled meeting",
        "source": job.source or "manual",
        "template": template_id,
        "template_label": template_cfg["label"],
        "status": job.status or "unknown",
        "is_live": is_live,
        "start_time": _iso_utc(job.start_time),
        "completed_at": _iso_utc(job.completed_at),
        "duration_minutes": job.duration_minutes,
        "tldr": job.tldr,
        "sentiment": job.sentiment,
        "key_topics": list(job.key_topics or []),
        "action_item_count": int(job.action_item_count or 0),
        "decision_count": int(job.decision_count or 0),
        "notion_page_id": job.notion_page_id,
        "notion_url": notion_url,
        "share_slug": share_slug,
        "is_public": is_public,
        "share_include_transcript": bool(getattr(job, "share_include_transcript", False)),
        "share_include_tasks": bool(getattr(job, "share_include_tasks", True)),
        "share_url": f"/share/{share_slug}" if is_public and share_slug else None,
        "errors": list(job.errors or []),
    }


def _safe_export_filename(title: Optional[str], ext: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", str(title or "meeting")).strip("-").lower()
    return f"{slug or 'meeting'}.{ext}"


def _format_srt_timestamp(seconds: float) -> str:
    safe_ms = max(0, int(round(float(seconds) * 1000)))
    hours, rem = divmod(safe_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _build_meeting_markdown(job: MeetingJob, tx: Optional[TranscriptRecord]) -> str:
    _, template_cfg = get_meeting_template(getattr(job, "template", "general"))
    lines = [
        f"# {job.title or 'Untitled meeting'}",
        "",
        f"- **Template:** {template_cfg['label']}",
        f"- **Source:** {job.source or 'manual'}",
        f"- **Status:** {job.status or 'unknown'}",
    ]
    if job.start_time:
        lines.append(f"- **Date:** {job.start_time.isoformat()}")
    if job.sentiment:
        lines.append(f"- **Sentiment:** {job.sentiment}")
    if job.key_topics:
        lines.append(f"- **Topics:** {', '.join(job.key_topics)}")
    if job.notion_page_id:
        lines.append(f"- **Notion:** https://notion.so/{str(job.notion_page_id).replace('-', '')}")
    lines.append("")

    if job.tldr:
        lines.extend(["## TL;DR", "", job.tldr, ""])
    if job.full_summary:
        lines.extend(["## Summary", "", job.full_summary, ""])
    action_items = list(job.action_items_json or [])
    if action_items:
        lines.extend(["## Action Items", ""])
        for item in action_items:
            meta = " | ".join(
                str(v)
                for v in (item.get("owner"), item.get("deadline"), item.get("priority"))
                if v
            )
            desc = item.get("description", "")
            lines.append(f"- [ ] {desc}" + (f" ({meta})" if meta else ""))
        lines.append("")
    decisions = list(job.decisions_json or [])
    if decisions:
        lines.extend(["## Decisions", ""])
        for dec in decisions:
            rationale = f" — {dec.get('rationale')}" if dec.get("rationale") else ""
            lines.append(f"- **{dec.get('description', '')}**{rationale}")
        lines.append("")
    if tx and tx.raw_text:
        lines.extend(["## Transcript", "", tx.raw_text, ""])
    return "\n".join(lines).strip() + "\n"


def _build_meeting_txt(job: MeetingJob, tx: Optional[TranscriptRecord]) -> str:
    _, template_cfg = get_meeting_template(getattr(job, "template", "general"))
    lines = [
        job.title or "Untitled meeting",
        "=" * min(len(job.title or "Untitled meeting"), 60),
        f"Template: {template_cfg['label']}",
        f"Source: {job.source or 'manual'}",
        f"Status: {job.status or 'unknown'}",
    ]
    if job.start_time:
        lines.append(f"Date: {job.start_time.isoformat()}")
    if job.key_topics:
        lines.append(f"Topics: {', '.join(job.key_topics)}")
    lines.append("")

    if job.tldr:
        lines.extend(["TL;DR", "-----", job.tldr, ""])
    if job.full_summary:
        lines.extend(["SUMMARY", "-------", job.full_summary, ""])
    action_items = list(job.action_items_json or [])
    if action_items:
        lines.extend(["ACTION ITEMS", "------------"])
        for item in action_items:
            meta = " | ".join(
                str(v)
                for v in (item.get("owner"), item.get("deadline"), item.get("priority"))
                if v
            )
            lines.append(f"- {item.get('description', '')}" + (f" [{meta}]" if meta else ""))
        lines.append("")
    decisions = list(job.decisions_json or [])
    if decisions:
        lines.extend(["DECISIONS", "---------"])
        for dec in decisions:
            rationale = f" ({dec.get('rationale')})" if dec.get("rationale") else ""
            lines.append(f"- {dec.get('description', '')}{rationale}")
        lines.append("")
    if tx and tx.raw_text:
        lines.extend(["TRANSCRIPT", "----------", tx.raw_text, ""])
    return "\n".join(lines).strip() + "\n"


def _build_meeting_srt(job: MeetingJob, tx: Optional[TranscriptRecord]) -> str:
    """Export real timestamped transcript chunks as SRT, or synthesize clean cues from raw text."""
    entries: list[str] = []
    chunks = list(getattr(tx, "chunks_json", None) or []) if tx else []

    if chunks:
        idx = 1
        for chunk in chunks:
            text_val = str(chunk.get("text") or "").strip()
            if not text_val:
                continue
            start_s = float(chunk.get("start_time") or 0.0)
            end_s = float(chunk.get("end_time") or (start_s + 3.0))
            if end_s <= start_s:
                end_s = start_s + 2.0
            speaker = str(chunk.get("speaker") or "").strip()
            cue_text = f"{speaker}: {text_val}" if speaker else text_val
            entries.append(
                f"{idx}\n{_format_srt_timestamp(start_s)} --> {_format_srt_timestamp(end_s)}\n{cue_text}"
            )
            idx += 1
        if entries:
            return "\n\n".join(entries) + "\n"

    # Fallback when no per-chunk timestamps were stored (e.g., older rows or Whisper flat output)
    source_text = (tx.raw_text if tx and tx.raw_text else "") or job.full_summary or job.tldr or ""
    raw_lines = [line.strip() for line in source_text.splitlines() if line.strip()]
    if not raw_lines:
        return ""

    # Split overly long single-line paragraphs into readable ~16-word subtitle cues
    cues: list[str] = []
    for line in raw_lines:
        words = line.split()
        if len(words) <= 18:
            cues.append(line)
        else:
            for i in range(0, len(words), 16):
                cues.append(" ".join(words[i : i + 16]))

    cursor = 0.0
    for idx, cue_text in enumerate(cues, start=1):
        word_count = len(cue_text.split())
        duration = max(2.5, min(8.0, word_count * 0.4))
        end_s = cursor + duration
        entries.append(
            f"{idx}\n{_format_srt_timestamp(cursor)} --> {_format_srt_timestamp(end_s)}\n{cue_text}"
        )
        cursor = end_s

    return "\n\n".join(entries) + "\n"


class RegenerateMeetingRequest(BaseModel):
    template: str = "general"


class ShareSettingsRequest(BaseModel):
    is_public: bool
    include_transcript: bool = False
    include_tasks: bool = True
    rotate_slug: bool = False


@app.get("/api/templates", tags=["meetings"])
async def get_templates():
    """List available meeting summarization templates."""
    return {"templates": list_meeting_templates()}


@app.get("/api/meetings", tags=["meetings"])
async def list_meetings(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    limit: int = Query(default=50, ge=1, le=200),
):
    """List meetings belonging to the authenticated user, newest first."""
    user = await _get_current_user_from_bearer(authorization)
    from src.app_queue.event_consumer import _live_sessions

    session = await get_session()
    async with session:
        rows = (
            await session.scalars(
                select(MeetingJob)
                .where(MeetingJob.host_email == user.email)
                .order_by(MeetingJob.created_at.desc())
                .limit(limit)
            )
        ).all()

    items = [
        _serialize_meeting_job(row, is_live=row.meeting_id in _live_sessions)
        for row in rows
    ]
    return {"meetings": items}


@app.get("/api/meetings/{meeting_id}", tags=["meetings"])
async def get_meeting_detail(
    meeting_id: str,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    """Return full summary, action items, decisions, and transcript for a meeting."""
    user = await _get_current_user_from_bearer(authorization)
    from src.app_queue.event_consumer import _live_sessions

    session = await get_session()
    async with session:
        job = await session.scalar(
            select(MeetingJob).where(MeetingJob.meeting_id == meeting_id)
        )
        if not job:
            raise HTTPException(status_code=404, detail="Meeting not found")
        if job.host_email and _normalize_email(job.host_email) != user.email:
            raise HTTPException(status_code=403, detail="Not authorized to view this meeting")

        tx = await session.scalar(
            select(TranscriptRecord)
            .where(TranscriptRecord.meeting_id == meeting_id)
            .order_by(TranscriptRecord.created_at.desc())
        )

    payload = _serialize_meeting_job(job, is_live=meeting_id in _live_sessions)
    payload.update(
        {
            "full_summary": job.full_summary,
            "action_items": list(job.action_items_json or []),
            "decisions": list(job.decisions_json or []),
            "transcript": tx.raw_text if tx else "",
            "transcript_length_chars": int(job.transcript_length_chars or 0),
            "has_timestamps": bool(tx and getattr(tx, "chunks_json", None)),
        }
    )
    return payload


@app.post("/api/meetings/{meeting_id}/regenerate", tags=["meetings"])
async def regenerate_meeting_summary(
    meeting_id: str,
    payload: RegenerateMeetingRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    """Re-run summarization/tasks/decisions on the stored transcript with a new template."""
    user = await _get_current_user_from_bearer(authorization)
    from src.agents.memory_agent import memory_storage_agent
    from src.agents.orchestrator import parallel_extraction_node
    from src.app_queue.event_consumer import _live_sessions

    template_id = normalize_template_id(payload.template)

    session = await get_session()
    async with session:
        job = await session.scalar(
            select(MeetingJob).where(MeetingJob.meeting_id == meeting_id)
        )
        if not job:
            raise HTTPException(status_code=404, detail="Meeting not found")
        if job.host_email and _normalize_email(job.host_email) != user.email:
            raise HTTPException(status_code=403, detail="Not authorized to modify this meeting")

        tx = await session.scalar(
            select(TranscriptRecord)
            .where(TranscriptRecord.meeting_id == meeting_id)
            .order_by(TranscriptRecord.created_at.desc())
        )
        if not tx or not str(tx.raw_text or "").strip():
            raise HTTPException(
                status_code=400,
                detail="No stored transcript available yet to regenerate summary.",
            )

        state = {
            "meeting_id": job.meeting_id,
            "title": job.title or "Untitled meeting",
            "template": template_id,
            "source": job.source or "manual",
            "host_email": job.host_email or user.email,
            "start_time": job.start_time,
            "duration_minutes": job.duration_minutes or 0,
            "raw_transcript": tx.raw_text,
            "transcript_language": "auto",
            "participants": [],
            "errors": [],
        }

        extracted = await parallel_extraction_node(state)
        summary = extracted.get("summary")
        action_items = extracted.get("action_items") or []
        decisions = extracted.get("decisions") or []

        if summary is None:
            errs = extracted.get("errors") or ["Regeneration failed"]
            raise HTTPException(status_code=502, detail=errs[0])

        serialized_actions = [
            item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
            for item in action_items
        ]
        serialized_decisions = [
            item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
            for item in decisions
        ]

        job.template = template_id
        job.tldr = summary.tldr
        job.full_summary = summary.full_summary
        job.key_topics = list(summary.key_topics or [])
        job.sentiment = summary.sentiment
        job.action_items_json = serialized_actions
        job.decisions_json = serialized_decisions
        job.action_item_count = len(serialized_actions)
        job.decision_count = len(serialized_decisions)
        job.updated_at = _utc_now()
        await session.commit()
        await session.refresh(job)

        # Best-effort update in ChromaDB so AI Chat reflects the regenerated template output
        try:
            await memory_storage_agent({**state, **extracted})
        except Exception:
            pass

        result = _serialize_meeting_job(job, is_live=meeting_id in _live_sessions)
        result.update(
            {
                "full_summary": job.full_summary,
                "action_items": list(job.action_items_json or []),
                "decisions": list(job.decisions_json or []),
                "transcript": tx.raw_text,
                "transcript_length_chars": int(job.transcript_length_chars or len(tx.raw_text)),
                "has_timestamps": bool(getattr(tx, "chunks_json", None)),
            }
        )
        return result


@app.get("/api/meetings/{meeting_id}/export", tags=["meetings"])
async def export_meeting(
    meeting_id: str,
    format: Literal["md", "txt", "srt"] = Query(default="md"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    """Export meeting notes or transcript as Markdown (.md), plain text (.txt), or subtitles (.srt)."""
    user = await _get_current_user_from_bearer(authorization)

    session = await get_session()
    async with session:
        job = await session.scalar(
            select(MeetingJob).where(MeetingJob.meeting_id == meeting_id)
        )
        if not job:
            raise HTTPException(status_code=404, detail="Meeting not found")
        if job.host_email and _normalize_email(job.host_email) != user.email:
            raise HTTPException(status_code=403, detail="Not authorized to export this meeting")

        tx = await session.scalar(
            select(TranscriptRecord)
            .where(TranscriptRecord.meeting_id == meeting_id)
            .order_by(TranscriptRecord.created_at.desc())
        )

    if format == "txt":
        body = _build_meeting_txt(job, tx)
        media_type = "text/plain; charset=utf-8"
    elif format == "srt":
        body = _build_meeting_srt(job, tx)
        if not body:
            raise HTTPException(status_code=400, detail="No transcript content available for SRT export")
        media_type = "application/x-subrip; charset=utf-8"
    else:
        body = _build_meeting_markdown(job, tx)
        media_type = "text/markdown; charset=utf-8"

    filename = _safe_export_filename(job.title, format)
    return PlainTextResponse(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/meetings/{meeting_id}/share", tags=["meetings"])
async def update_meeting_share(
    meeting_id: str,
    payload: ShareSettingsRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    """Enable, update, rotate, or revoke a public read-only recap link."""
    user = await _get_current_user_from_bearer(authorization)

    session = await get_session()
    async with session:
        job = await session.scalar(
            select(MeetingJob).where(MeetingJob.meeting_id == meeting_id)
        )
        if not job:
            raise HTTPException(status_code=404, detail="Meeting not found")
        if job.host_email and _normalize_email(job.host_email) != user.email:
            raise HTTPException(status_code=403, detail="Not authorized to share this meeting")

        if payload.rotate_slug or (payload.is_public and not job.share_slug):
            candidate = secrets.token_urlsafe(8)
            while await session.scalar(select(MeetingJob).where(MeetingJob.share_slug == candidate)):
                candidate = secrets.token_urlsafe(8)
            job.share_slug = candidate

        job.is_public = bool(payload.is_public)
        job.share_include_transcript = bool(payload.include_transcript)
        job.share_include_tasks = bool(payload.include_tasks)
        job.updated_at = _utc_now()
        await session.commit()
        await session.refresh(job)

        return {
            "meeting_id": job.meeting_id,
            "share_slug": job.share_slug,
            "is_public": bool(job.is_public),
            "share_include_transcript": bool(job.share_include_transcript),
            "share_include_tasks": bool(job.share_include_tasks),
            "share_url": f"/share/{job.share_slug}" if job.is_public and job.share_slug else None,
        }


@app.get("/api/share/{slug}", tags=["share"])
async def get_shared_meeting(slug: str):
    """Public read-only recap endpoint (no auth required)."""
    clean_slug = str(slug or "").strip()
    if not clean_slug:
        raise HTTPException(status_code=404, detail="Shared recap not found")

    session = await get_session()
    async with session:
        job = await session.scalar(
            select(MeetingJob).where(
                MeetingJob.share_slug == clean_slug,
                MeetingJob.is_public.is_(True),
            )
        )
        if not job:
            raise HTTPException(status_code=404, detail="Shared recap not found or disabled")

        transcript_text: Optional[str] = None
        if job.share_include_transcript:
            tx = await session.scalar(
                select(TranscriptRecord)
                .where(TranscriptRecord.meeting_id == job.meeting_id)
                .order_by(TranscriptRecord.created_at.desc())
            )
            transcript_text = tx.raw_text if tx else ""

    template_id, template_cfg = get_meeting_template(getattr(job, "template", "general"))
    return {
        "title": job.title or "Untitled meeting",
        "source": job.source or "manual",
        "template": template_id,
        "template_label": template_cfg["label"],
        "start_time": job.start_time.isoformat() if job.start_time else None,
        "duration_minutes": job.duration_minutes,
        "sentiment": job.sentiment,
        "key_topics": list(job.key_topics or []),
        "tldr": job.tldr,
        "full_summary": job.full_summary,
        "decisions": list(job.decisions_json or []),
        "action_items": list(job.action_items_json or []) if job.share_include_tasks else [],
        "includes_tasks": bool(job.share_include_tasks),
        "includes_transcript": bool(job.share_include_transcript),
        "transcript": transcript_text,
    }


@app.delete("/api/meetings/{meeting_id}", tags=["meetings"])
async def delete_meeting(
    meeting_id: str,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    """Delete a meeting job and its stored transcript."""
    user = await _get_current_user_from_bearer(authorization)
    from sqlalchemy import delete

    session = await get_session()
    async with session:
        job = await session.scalar(
            select(MeetingJob).where(MeetingJob.meeting_id == meeting_id)
        )
        if not job:
            raise HTTPException(status_code=404, detail="Meeting not found")
        if job.host_email and _normalize_email(job.host_email) != user.email:
            raise HTTPException(status_code=403, detail="Not authorized to delete this meeting")

        await session.execute(
            delete(TranscriptRecord).where(TranscriptRecord.meeting_id == meeting_id)
        )
        await session.delete(job)
        await session.commit()

    from src.agents.memory_agent import delete_meeting_memory

    await delete_meeting_memory(meeting_id)
    return {"deleted": True, "meeting_id": meeting_id}


async def _save_upload_to_temp(file: UploadFile, default_filename: str) -> tuple[str, int]:
    """Stream an upload to /tmp/meeting_recordings in 1 MB chunks to avoid OOM."""
    Path("/tmp/meeting_recordings").mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or default_filename).suffix
    fd, tmp_name = tempfile.mkstemp(dir="/tmp/meeting_recordings", suffix=suffix)
    os.close(fd)

    total_bytes = 0
    try:
        async with aiofiles.open(tmp_name, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                await f.write(chunk)
    except Exception:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise

    if total_bytes <= 0:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise HTTPException(status_code=400, detail="Uploaded recording is empty.")

    return tmp_name, total_bytes


async def _enqueue_uploaded_recording(
    *,
    file_path: str,
    total_bytes: int,
    title: str,
    meeting_id: Optional[str],
    host_email: Optional[str],
    template: str,
    client_credentials: Optional[dict] = None,
) -> str:
    """
    Pre-upload small/medium recordings to AssemblyAI for restart durability,
    persist MeetingJob(status='queued') first, then dispatch via Redis (with
    direct in-process fallback if the consumer isn't alive or Redis fails).
    """
    import uuid
    from src.models import MeetingSource

    mid = meeting_id or f"manual_{uuid.uuid4().hex[:8]}"
    normalized_template = normalize_template_id(template)

    assemblyai_audio_url: Optional[str] = None
    gemini_file_uri: Optional[str] = None
    gemini_file_mime_type: Optional[str] = None
    provider_pref = str(settings.transcription_provider or "auto").strip().lower()

    if total_bytes <= _ASSEMBLYAI_PREUPLOAD_MAX_BYTES:
        if provider_pref == "gemini" and settings.gemini_api_key:
            try:
                gemini_file_uri, gemini_file_mime_type = await upload_audio_to_gemini_files(
                    file_path,
                    timeout_seconds=25.0,
                )
                logger.info("ingestion.gemini_preupload_ok", meeting_id=mid, bytes=total_bytes)
            except Exception as exc:
                logger.warning("ingestion.gemini_preupload_failed", meeting_id=mid, error=str(exc))

        if not gemini_file_uri and settings.assemblyai_api_key:
            try:
                assemblyai_audio_url = await upload_audio_to_assemblyai(
                    file_path,
                    timeout_seconds=25.0,
                )
                logger.info("ingestion.assemblyai_preupload_ok", meeting_id=mid, bytes=total_bytes)
            except Exception as exc:
                logger.warning(
                    "ingestion.assemblyai_preupload_failed",
                    meeting_id=mid,
                    error=str(exc),
                )

        if not assemblyai_audio_url and not gemini_file_uri and settings.gemini_api_key:
            try:
                gemini_file_uri, gemini_file_mime_type = await upload_audio_to_gemini_files(
                    file_path,
                    timeout_seconds=25.0,
                )
                logger.info("ingestion.gemini_preupload_ok", meeting_id=mid, bytes=total_bytes)
            except Exception as exc:
                logger.warning("ingestion.gemini_preupload_failed", meeting_id=mid, error=str(exc))

    # Persist initial row BEFORE publishing so worker status updates always find it.
    await _persist_initial_meeting_job(
        meeting_id=mid,
        title=title,
        source="manual",
        host_email=host_email,
        audio_file_path=file_path,
        template=normalized_template,
    )

    fallback_payload: dict = {
        "source": MeetingSource.MANUAL.value,
        "audio_file_path": file_path,
        "title": title,
        "template": normalized_template,
        "start_time": _utc_now().isoformat(),
    }
    if assemblyai_audio_url:
        fallback_payload["assemblyai_audio_url"] = assemblyai_audio_url
    if gemini_file_uri:
        fallback_payload["gemini_file_uri"] = gemini_file_uri
    if gemini_file_mime_type:
        fallback_payload["gemini_file_mime_type"] = gemini_file_mime_type
    if host_email:
        fallback_payload["host_email"] = host_email
    if client_credentials:
        fallback_payload["client_credentials"] = client_credentials

    if _is_consumer_alive():
        try:
            await ingest_manual_upload(
                file_path=file_path,
                title=title,
                meeting_id=mid,
                client_credentials=client_credentials,
                host_email=host_email,
                template=normalized_template,
                assemblyai_audio_url=assemblyai_audio_url,
                gemini_file_uri=gemini_file_uri,
                gemini_file_mime_type=gemini_file_mime_type,
            )
            return mid
        except Exception as exc:
            logger.warning(
                "ingestion.redis_publish_failed_using_local_fallback",
                meeting_id=mid,
                error=str(exc),
            )
    else:
        logger.warning(
            "ingestion.consumer_not_alive_using_local_fallback",
            meeting_id=mid,
        )

    await dispatch_recording_locally(mid, fallback_payload)
    return mid


#Manual upload endpoint (for testing + Google Meet workaround)

@app.post("/api/upload", tags=["ingestion"])
async def upload_recording(
    file: UploadFile = File(...),
    title: str = Form(default="Uploaded recording"),
    template: str = Form(default="general"),
    meeting_id: Optional[str] = Form(default=None),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
):
    """
    Upload an audio/video file to trigger the full processing pipeline.
    Accepts: .mp4, .m4a, .mp3, .wav, .webm
    """
    user_email: Optional[str] = None
    if authorization and authorization.lower().startswith("bearer "):
        try:
            token = authorization.split(" ", 1)[1].strip()
            claims = _decode_access_token(token)
            user_email = _normalize_email(claims.get("email", "")) or None
        except HTTPException:
            user_email = None

    if not _is_supported_upload_content_type(file.content_type):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}. Allowed: mp4, m4a, mp3, wav, webm",
        )

    tmp_name, total_bytes = await _save_upload_to_temp(file, "recording.mp4")

    mid = await _enqueue_uploaded_recording(
        file_path=tmp_name,
        total_bytes=total_bytes,
        title=title,
        meeting_id=meeting_id,
        host_email=user_email,
        template=template,
    )

    logger.info("api.upload", meeting_id=mid, filename=file.filename, bytes=total_bytes, user_email=user_email)
    return {
        "meeting_id": mid,
        "status": "queued",
        "message": "Recording uploaded. Processing will begin shortly.",
    }


@app.post("/api/extension/upload", tags=["ingestion"])
async def upload_recording_from_extension(
    file: UploadFile = File(...),
    title: str = Form(default="Chrome meeting recording"),
    template: str = Form(default="general"),
    meeting_id: Optional[str] = Form(default=None),
    source_url: Optional[str] = Form(default=None),
    extension_key: Optional[str] = Header(default=None, alias="X-Extension-Key"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    notion_access_token: Optional[str] = Header(default=None, alias="X-Notion-Access-Token"),
    notion_meetings_db_id: Optional[str] = Header(default=None, alias="X-Notion-Meetings-Db-Id"),
    notion_tasks_db_id: Optional[str] = Header(default=None, alias="X-Notion-Tasks-Db-Id"),
):
    """
    Upload endpoint intended for Chrome extension clients.
    Uses shared secret and/or bearer token auth depending on server config.
    """
    user: Optional[AppUser] = None
    user_email = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        claims = _decode_access_token(token)
        user_email = _normalize_email(claims.get("email", ""))

    required_secret = settings.extension_shared_secret.strip()
    if required_secret:
        has_valid_key = bool(extension_key and extension_key == required_secret)
        has_valid_bearer = bool(user_email)

        if not has_valid_key and not has_valid_bearer:
            raise HTTPException(status_code=401, detail="Invalid extension credentials")

    if not user_email:
        raise HTTPException(status_code=401, detail="Bearer token is required for note quota enforcement")

    session = await get_session()
    async with session:
        user = await session.scalar(select(AppUser).where(AppUser.email == user_email))
        if not user:
            raise HTTPException(status_code=401, detail="User not found")

        allowed, remaining, used, period_end = _quota_status(user)
        if not allowed:
            limit = _PLAN_NOTE_LIMITS.get(str(user.subscription_plan or "free"), 3)
            raise HTTPException(
                status_code=403,
                detail={
                    "message": "Note quota exceeded for current plan",
                    "subscription_plan": user.subscription_plan,
                    "notes_limit": limit,
                    "notes_used_in_period": used,
                    "notes_remaining": remaining,
                    "notes_period_end_at": period_end.isoformat() if period_end else None,
                },
            )

    if not _is_supported_upload_content_type(file.content_type):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}. Allowed: mp4, m4a, mp3, wav, webm",
        )

    tmp_name, total_bytes = await _save_upload_to_temp(file, "meeting_capture.webm")

    notion_access_token = _clean_optional_header(notion_access_token)
    notion_meetings_db_id = _clean_optional_header(notion_meetings_db_id)
    notion_tasks_db_id = _clean_optional_header(notion_tasks_db_id)

    client_credentials = {}
    if notion_access_token:
        client_credentials["notion_access_token"] = notion_access_token
    if notion_meetings_db_id:
        client_credentials["notion_meetings_db_id"] = notion_meetings_db_id
    if notion_tasks_db_id:
        client_credentials["notion_tasks_db_id"] = notion_tasks_db_id

    mid = await _enqueue_uploaded_recording(
        file_path=tmp_name,
        total_bytes=total_bytes,
        title=title,
        meeting_id=meeting_id,
        host_email=user_email,
        template=template,
        client_credentials=client_credentials or None,
    )

    if user is not None:
        session = await get_session()
        async with session:
            db_user = await session.scalar(select(AppUser).where(AppUser.id == user.id))
            if db_user:
                _refresh_user_quota_window(db_user)
                db_user.notes_used_in_period = int(db_user.notes_used_in_period or 0) + 1
                await session.commit()

    logger.info(
        "api.extension_upload",
        meeting_id=mid,
        filename=file.filename,
        bytes=total_bytes,
        source_url=source_url,
        user_email=user_email,
        subscription_plan=user.subscription_plan if user else "unknown",
        has_custom_notion_token=bool(notion_access_token),
        has_custom_meetings_db=bool(notion_meetings_db_id),
        has_custom_tasks_db=bool(notion_tasks_db_id),
        token_preview=f"{notion_access_token[:7]}..." if notion_access_token else "none",
    )
    return {
        "meeting_id": mid,
        "status": "queued",
        "message": "Extension recording uploaded. Processing started.",
    }


# AI Chat Endpoint

class ChatRequestPayload(BaseModel):
    message: str
    history: list = []

@app.post("/api/chat", tags=["ai"])
async def ai_chat(payload: ChatRequestPayload, authorization: Optional[str] = Header(default=None, alias="Authorization")):
    """Chat with the AI about past meetings."""
    user = await _get_current_user_from_bearer(authorization)
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is required")
    
    from src.agents.memory_agent import _extract_sources, _format_context, _retrieve_context
    from src.agents.extraction_agent import _llm_call
    import asyncio
    
    # Retrieve context scoped strictly to the authenticated user (non-fatal if memory DB is unavailable)
    loop = asyncio.get_event_loop()
    results = None
    try:
        results = await loop.run_in_executor(None, _retrieve_context, message, "", user.email)
    except Exception as exc:
        logger.warning("api.chat_memory_unavailable", error=str(exc))

    context = ""
    sources = []
    if results:
        context = _format_context(results)
        sources = _extract_sources(results)
        
    history = payload.history
    history_str = "\n".join([f"{m.get('role', 'user')}: {m.get('content', '')}" for m in history[-5:]])
    
    system_prompt = f"""You are Yukt AI, a helpful meeting assistant. 
You answer questions about the user's past meetings based on the provided context.
If the answer is not in the context, answer to the best of your ability but mention it's not in the meeting notes.
Keep your answers concise, structured, and helpful. Do not use overly complex formatting unless necessary.

CONTEXT FROM PAST MEETINGS:
{context}
"""
    
    user_prompt = f"""Chat History:
{history_str}

User: {message}"""
    
    try:
        reply = await _llm_call(system_prompt, user_prompt, max_tokens=1000)
        return {"reply": reply, "context_used": bool(context), "sources": sources}
    except ValueError as e:
        logger.error("api.chat_config_error", error=str(e))
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        logger.error("api.chat_failed", error=str(e), exc_type=type(e).__name__)
        raise HTTPException(status_code=500, detail="Failed to generate AI response. Check LLM API key and model in Render logs.")


#Simulate Zoom webhook (for testing)

@app.post("/api/test/simulate-zoom", tags=["testing"])
async def simulate_zoom_webhook(
    event_type: str = "recording.completed",
    meeting_id: str = "test_meeting_001",
):
    """Inject a fake Zoom event for local testing (dev only)."""
    if settings.is_production:
        raise HTTPException(status_code=403, detail="Not available in production")

    from src.app_queue.redis_manager import get_redis
    from src.models import MeetingSource

    redis = await get_redis()

    if event_type == "recording.completed":
        payload = {
            "source": MeetingSource.ZOOM,
            "audio_file_path": "/tmp/meeting_recordings/test_audio.mp3",
            "title": "Test Sprint Planning — Q4",
            "host_email": "alice@company.com",
            "start_time": "2024-11-01T10:00:00Z",
            "duration": 3600,
        }
    elif event_type == "meeting.started":
        payload = {
            "source": MeetingSource.ZOOM,
            "title": "Test Meeting",
            "host_name": "Alice",
            "host_email": "alice@company.com",
            "start_time": "2024-11-01T10:00:00Z",
        }
    else:
        payload = {}

    await redis.publish_meeting_event(
        event_type=event_type,
        meeting_id=meeting_id,
        payload=payload,
    )

    return {"status": "event_injected", "event_type": event_type, "meeting_id": meeting_id}


#Status endpoint

@app.get("/api/status/{meeting_id}", tags=["ops"])
async def get_meeting_status(meeting_id: str):
    """Check processing status of a meeting."""
    from src.app_queue.event_consumer import _live_sessions

    session = _live_sessions.get(meeting_id)
    if session:
        return {
            "meeting_id": meeting_id,
            "status": session.get("status", "unknown"),
            "is_live": True,
            "live_chunks": len(session.get("live_chunks_buffer") or []),
            "notion_page_id": session.get("notion_page_id"),
            "errors": session.get("errors", []),
        }

    return {
        "meeting_id": meeting_id,
        "status": "not_found_or_completed",
        "is_live": False,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "src.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=not settings.is_production,
    )