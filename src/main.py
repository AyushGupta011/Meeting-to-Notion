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
import os
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import aiofiles
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Allow running this file directly: `python main.py` from inside `src`.
if __package__ in (None, ""):
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

from src.config import get_settings
from src.ingestion.meet_ingestion import GoogleMeetDrivePoller, ingest_manual_upload
from src.ingestion.zoom_ingestion import router as zoom_router
from src.app_queue.event_consumer import start_event_consumer
from src.app_queue.redis_manager import get_redis
from src.utils.logger import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)
settings = get_settings()

# Background tasks handle
_background_tasks: list[asyncio.Task] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    #Startup
    logger.info("app.starting", env=settings.app_env)

    # Connect Redis
    redis = await get_redis()

    # Start event consumer worker
    consumer_task = asyncio.create_task(start_event_consumer())
    _background_tasks.append(consumer_task)
    logger.info("worker.consumer.started")

    # Start Google Meet Drive poller
    poller = GoogleMeetDrivePoller()
    poller_task = asyncio.create_task(poller.start())
    _background_tasks.append(poller_task)
    logger.info("worker.drive_poller.started")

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

    if redis._client:
        await redis.disconnect()
    logger.info("app.shutdown_complete")


#App

app = FastAPI(
    title="Meeting → Notion Agent",
    description="Hybrid AI pipeline: Zoom + Google Meet → LangGraph agents → Notion",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if not settings.is_production else [],
    allow_methods=["*"],
    allow_headers=["*"],
)

#Routers
app.include_router(zoom_router)


#Health check

@app.get("/health", tags=["ops"])
async def health_check():
    redis = await get_redis()
    try:
        await redis.client.ping()
        redis_ok = True
    except Exception:
        redis_ok = False

    return {
        "status": "ok" if redis_ok else "degraded",
        "redis": "connected" if redis_ok else "disconnected",
        "env": settings.app_env,
        "workers": len(_background_tasks),
    }


@app.get("/", tags=["ops"])
async def root():
    return {"service": "Meeting → Notion Agent", "status": "running"}


#Manual upload endpoint (for testing + Google Meet workaround)

@app.post("/api/upload", tags=["ingestion"])
async def upload_recording(
    file: UploadFile = File(...),
    title: str = Form(default="Uploaded recording"),
    meeting_id: Optional[str] = Form(default=None),
):
    """
    Upload an audio/video file to trigger the full processing pipeline.
    Accepts: .mp4, .m4a, .mp3, .wav, .webm
    """
    allowed_types = {
        "audio/mpeg", "audio/mp4", "audio/wav",
        "video/mp4", "audio/webm", "video/webm",
        "audio/x-m4a",
    }

    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}. Allowed: mp4, m4a, mp3, wav, webm",
        )

    Path("/tmp/meeting_recordings").mkdir(parents=True, exist_ok=True)

    # Save to temp directory
    suffix = Path(file.filename or "recording.mp4").suffix
    tmp = tempfile.NamedTemporaryFile(
        delete=False,
        dir="/tmp/meeting_recordings",
        suffix=suffix,
    )

    content = await file.read()
    async with aiofiles.open(tmp.name, "wb") as f:
        await f.write(content)

    # Push to queue
    mid = await ingest_manual_upload(
        file_path=tmp.name,
        title=title,
        meeting_id=meeting_id,
    )

    logger.info("api.upload", meeting_id=mid, filename=file.filename, bytes=len(content))
    return {
        "meeting_id": mid,
        "status": "queued",
        "message": "Recording uploaded. Processing will begin shortly.",
    }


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