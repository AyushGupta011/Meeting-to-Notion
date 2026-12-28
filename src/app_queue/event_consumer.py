"""
The worker process.
Reads events from Redis Streams → builds MeetingState → runs LangGraph pipeline.

Handles:
  - meeting.started       → initialize state, start live transcription
  - recording.completed   → run full batch pipeline
  - participant.*         → update participant list in state
  - Crash recovery        → pending messages re-processed on restart
"""

import asyncio
import json
import uuid
from datetime import datetime
from typing import Any, AsyncIterator, Optional

from src.agents.orchestrator import run_meeting_pipeline, run_partial_pipeline
from src.config import get_settings
from src.models import (
    MeetingSource,
    MeetingState,
    MeetingStatus,
    Participant,
    ProcessingMode,
    TranscriptChunk,
)
from src.app_queue.redis_manager import RedisStreamManager, get_redis
from src.transcription.pipeline import DeepgramLiveTranscriber
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

# In-memory session store — live meeting states
# In production: replace with Redis HASH for multi-worker support
_live_sessions: dict[str, MeetingState] = {}
_live_transcribers: dict[str, DeepgramLiveTranscriber] = {}
_background_pipeline_tasks: set[asyncio.Task] = set()
_active_meeting_ids: set[str] = set()
_pipeline_semaphore = asyncio.Semaphore(3)

_consumer_restarts = 0
_last_consumer_error: Optional[str] = None
_last_event_at: Optional[str] = None
_consumer_running = False

CONSUMER_NAME = f"worker-{uuid.uuid4().hex[:8]}"


def get_consumer_stats(last_poll_at: Optional[str] = None) -> dict[str, Any]:
    """Expose runtime consumer health for /health diagnostics."""
    return {
        "consumer_running": _consumer_running,
        "consumer_name": CONSUMER_NAME,
        "active_pipelines": len(_active_meeting_ids),
        "restarts": _consumer_restarts,
        "last_error": _last_consumer_error,
        "last_event_at": _last_event_at,
        "last_poll_at": last_poll_at,
    }


def _track_task(task: asyncio.Task) -> None:
    _background_pipeline_tasks.add(task)
    task.add_done_callback(_background_pipeline_tasks.discard)


# Main consumer loop
async def start_event_consumer() -> None:
    """
    Main loop: read from Redis → dispatch to handlers.
    Automatically reconnects on transient Redis / TLS disconnects so the worker
    never silently dies while the API stays up.
    """
    global _consumer_restarts, _last_consumer_error, _last_event_at, _consumer_running
    backoff = 1.0
    redis: Optional[RedisStreamManager] = None
    _consumer_running = True

    try:
        while True:
            try:
                if redis is None:
                    redis = await get_redis()
                logger.info("consumer.started", consumer_name=CONSUMER_NAME)

                async for msg_id, message in redis.consume_meeting_events(
                    consumer_name=CONSUMER_NAME,
                    batch_size=5,
                ):
                    backoff = 1.0
                    _last_event_at = datetime.utcnow().isoformat() + "Z"
                    try:
                        event_type = message.get("event_type", "")
                        meeting_id = message.get("meeting_id", "")
                        payload = message.get("payload", {})

                        if isinstance(payload, str):
                            payload = json.loads(payload)

                        logger.info(
                            "consumer.event_received",
                            event_type=event_type,
                            meeting_id=meeting_id,
                            msg_id=msg_id,
                            consumer=CONSUMER_NAME,
                        )

                        # Defer ACK for recording.completed until the pipeline finishes
                        # so restarts/OOMs don't permanently drop queued jobs.
                        if event_type == "recording.completed":
                            await _on_recording_completed(
                                meeting_id,
                                payload,
                                redis=redis,
                                msg_id=msg_id,
                            )
                        else:
                            await dispatch_event(event_type, meeting_id, payload)
                            await redis.ack_message(settings.redis_stream_meeting_events, msg_id)

                    except Exception as e:
                        logger.error(
                            "consumer.event_failed",
                            msg_id=msg_id,
                            error=str(e),
                            exc_info=True,
                        )
                        # Don't ack — will be reclaimed after idle timeout

            except asyncio.CancelledError:
                logger.info("consumer.cancelled", consumer_name=CONSUMER_NAME)
                raise
            except Exception as exc:
                _consumer_restarts += 1
                _last_consumer_error = f"{type(exc).__name__}: {exc}"
                logger.error(
                    "consumer.loop_error_reconnecting",
                    error=_last_consumer_error,
                    restarts=_consumer_restarts,
                    backoff_seconds=backoff,
                    exc_info=True,
                )
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
                try:
                    if redis is None:
                        redis = await get_redis()
                    await redis.reconnect()
                except Exception as reconnect_exc:
                    _last_consumer_error = f"reconnect {type(reconnect_exc).__name__}: {reconnect_exc}"
                    logger.warning("consumer.reconnect_failed", error=_last_consumer_error)
    finally:
        _consumer_running = False


# Event dispatcher
async def dispatch_event(
    event_type: str,
    meeting_id: str,
    payload: dict[str, Any],
) -> None:
    handlers = {
        "meeting.started":     _on_meeting_started,
        "meeting.ended":       _on_meeting_ended,
        "recording.completed": _on_recording_completed,
        "participant.joined":  _on_participant_joined,
        "participant.left":    _on_participant_left,
    }
    handler = handlers.get(event_type)
    if handler:
        await handler(meeting_id, payload)
    else:
        logger.debug("consumer.no_handler", event_type=event_type)


# Event handlers
async def _on_meeting_started(meeting_id: str, payload: dict) -> None:
    """
    Initialize session state when meeting starts.
    For Zoom: also start live Deepgram streaming if enabled.
    """
    source_str = payload.get("source", MeetingSource.ZOOM)
    source = MeetingSource(source_str) if isinstance(source_str, str) else source_str

    state: MeetingState = {
        "meeting_id": meeting_id,
        "source": source,
        "processing_mode": ProcessingMode.HYBRID,
        "title": payload.get("title", "Untitled meeting"),
        "template": payload.get("template", "general"),
        "host": payload.get("host_name", ""),
        "host_email": payload.get("host_email", ""),
        "client_credentials": payload.get("client_credentials", {}),
        "participants": [],
        "start_time": _parse_dt(payload.get("start_time")),
        "status": MeetingStatus.INGESTING,
        "errors": [],
        "retry_count": 0,
        "is_partial": False,
        "live_chunks_buffer": [],
        "action_items": [],
        "decisions": [],
        "notion_task_ids": [],  
        "recurring_owners": {},
    }

    _live_sessions[meeting_id] = state
    logger.info("session.created", meeting_id=meeting_id, source=source)

    # Start live transcription for Zoom (requires Zoom live streaming setup)
    if source == MeetingSource.ZOOM and settings.deepgram_api_key:
        asyncio.create_task(_start_live_transcription(meeting_id))


async def _on_meeting_ended(meeting_id: str, payload: dict) -> None:
    """
    Meeting ended — stop live transcription.
    The full pipeline will run when recording.completed fires.
    """
    if meeting_id in _live_transcribers:
        await _live_transcribers[meeting_id].stop()
        del _live_transcribers[meeting_id]
        logger.info("live_transcription.stopped", meeting_id=meeting_id)

    if meeting_id in _live_sessions:
        _live_sessions[meeting_id]["end_time"] = _parse_dt(payload.get("end_time"))
        duration = payload.get("duration", 0)
        if duration:
            _live_sessions[meeting_id]["duration_minutes"] = duration / 60.0


async def dispatch_recording_locally(meeting_id: str, payload: dict[str, Any]) -> None:
    """Fallback entry point when Redis is unavailable or consumer is down."""
    await _on_recording_completed(meeting_id, payload, redis=None, msg_id=None)


async def _on_recording_completed(
    meeting_id: str,
    payload: dict,
    redis: Optional[RedisStreamManager] = None,
    msg_id: Optional[str] = None,
) -> None:
    """
    Recording is ready — run the full hybrid pipeline.
    Merge live chunks (if any) with batch transcript.
    """
    if meeting_id in _active_meeting_ids:
        logger.info("pipeline.duplicate_skipped", meeting_id=meeting_id, msg_id=msg_id)
        if redis is not None and msg_id is not None:
            try:
                await redis.ack_message(settings.redis_stream_meeting_events, msg_id)
            except Exception:
                pass
        return

    source_str = payload.get("source", MeetingSource.ZOOM)
    source = MeetingSource(source_str) if isinstance(source_str, str) else source_str
    host_email = str(payload.get("host_email") or "")

    # Get existing session or create fresh one
    existing_state = _live_sessions.get(meeting_id, {})
    live_chunks = existing_state.get("live_chunks_buffer", [])
    notion_page_id = existing_state.get("notion_page_id")   # partial page if exists

    state: MeetingState = {
        **existing_state,
        "meeting_id": meeting_id,
        "source": source,
        "processing_mode": ProcessingMode.HYBRID,
        "title": payload.get("title") or existing_state.get("title", "Meeting"),
        "template": payload.get("template") or existing_state.get("template") or "general",
        "host": host_email.split("@")[0] if host_email else existing_state.get("host", ""),
        "host_email": host_email or existing_state.get("host_email", ""),
        "client_credentials": payload.get("client_credentials", existing_state.get("client_credentials", {})),
        "audio_file_path": payload.get("audio_file_path"),
        "assemblyai_audio_url": payload.get("assemblyai_audio_url"),
        "gemini_file_uri": payload.get("gemini_file_uri"),
        "gemini_file_mime_type": payload.get("gemini_file_mime_type"),
        "recording_url": payload.get("transcript_url") or payload.get("audio_url"),
        "start_time": _parse_dt(payload.get("start_time")) or existing_state.get("start_time"),
        "duration_minutes": (payload.get("duration", 0) or 0) / 60.0 or existing_state.get("duration_minutes", 0),
        "live_chunks_buffer": live_chunks,
        "notion_page_id": notion_page_id,
        "status": MeetingStatus.TRANSCRIBING,
        "errors": list(existing_state.get("errors", [])),
        "retry_count": existing_state.get("retry_count", 0),
        "is_partial": False,
        "action_items": [],
        "decisions": [],
        "notion_task_ids": [],
    }

    if not state.get("participants"):
        state["participants"] = []

    # Support test/simulation: if payload includes a pre-baked transcript, use it
    if payload.get("_test_transcript"):
        state["raw_transcript"] = payload["_test_transcript"]

    _active_meeting_ids.add(meeting_id)
    _live_sessions[meeting_id] = state

    logger.info(
        "pipeline.triggered",
        meeting_id=meeting_id,
        live_chunks=len(live_chunks),
        has_audio=bool(state.get("audio_file_path")),
        has_preuploaded_url=bool(state.get("assemblyai_audio_url")),
        source=source,
    )

    # Run full pipeline asynchronously with strong task reference and deferred ACK
    task = asyncio.create_task(_run_and_cleanup(meeting_id, state, redis=redis, msg_id=msg_id))
    _track_task(task)


async def _on_participant_joined(meeting_id: str, payload: dict) -> None:
    if meeting_id not in _live_sessions:
        return
    participant = Participant(
        id=payload.get("email", payload.get("name", "unknown")),
        name=payload.get("name", "Unknown"),
        email=payload.get("email"),
    )
    participants = _live_sessions[meeting_id].get("participants") or []
    if not any(p.name == participant.name for p in participants):
        participants.append(participant)
        _live_sessions[meeting_id]["participants"] = participants


async def _on_participant_left(meeting_id: str, payload: dict) -> None:
    pass   # Could track attendance duration here


# Live transcription task
async def _start_live_transcription(meeting_id: str) -> None:
    """
    Start Deepgram live transcription.
    Audio source: Zoom Live Streaming → RTMP → FFmpeg → PCM chunks
    (requires Zoom Live Streaming feature to be configured separately)
    """
    redis = await get_redis()
    transcriber = DeepgramLiveTranscriber(meeting_id)
    _live_transcribers[meeting_id] = transcriber

    # Subscribe to transcript chunks from Redis stream
    async def audio_from_redis() -> AsyncIterator[bytes]:
        """Consume pre-chunked audio bytes published by audio capture service."""
        async with redis.client.pubsub() as pubsub:
            await pubsub.subscribe(f"audio:{meeting_id}")
            async for message in pubsub.listen():
                if message["type"] == "message":
                    yield message["data"]

    async def transcript_chunk_collector(chunk: TranscriptChunk) -> None:
        if meeting_id in _live_sessions:
            buffer = _live_sessions[meeting_id].get("live_chunks_buffer") or []
            buffer.append(chunk)
            _live_sessions[meeting_id]["live_chunks_buffer"] = buffer

            # Every 2 minutes of live chunks → run partial pipeline
            if len(buffer) % 60 == 0:
                asyncio.create_task(_run_partial_update(meeting_id))

    logger.info("live_transcription.starting", meeting_id=meeting_id)


async def _run_partial_update(meeting_id: str) -> None:
    """Run the lightweight partial pipeline and update Notion draft."""
    if meeting_id not in _live_sessions:
        return

    state = _live_sessions[meeting_id]
    try:
        updated = await run_partial_pipeline(state)
        # Store the Notion page ID so subsequent updates use UPDATE not CREATE
        if updated.get("notion_page_id"):
            _live_sessions[meeting_id]["notion_page_id"] = updated["notion_page_id"]
    except Exception as e:
        logger.error("partial_update.failed", meeting_id=meeting_id, error=str(e))


async def _run_and_cleanup(
    meeting_id: str,
    state: MeetingState,
    redis: Optional[RedisStreamManager] = None,
    msg_id: Optional[str] = None,
) -> None:
    """Run full pipeline (bounded concurrency), clean up session, then ACK Redis."""
    cancelled = False
    try:
        async with _pipeline_semaphore:
            await run_meeting_pipeline(state)
    except asyncio.CancelledError:
        cancelled = True
        raise
    except Exception as exc:
        logger.error("pipeline.task_failed", meeting_id=meeting_id, error=str(exc), exc_info=True)
    finally:
        _active_meeting_ids.discard(meeting_id)
        _live_sessions.pop(meeting_id, None)
        # Only ACK when processing actually ended; leave pending on cancellation
        # so the restarted worker can reclaim it.
        if not cancelled and redis is not None and msg_id is not None:
            try:
                await redis.ack_message(settings.redis_stream_meeting_events, msg_id)
            except Exception as ack_exc:
                logger.warning(
                    "consumer.deferred_ack_failed",
                    meeting_id=meeting_id,
                    msg_id=msg_id,
                    error=str(ack_exc),
                )
        logger.info("session.cleaned", meeting_id=meeting_id)


# Helper
def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        # Handle both "2024-11-01T10:30:00Z" and "2024-11-01T10:30:00"
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None