"""

Zoom webhook listener.
Handles: meeting.started, meeting.ended, recording.completed,
         meeting.participant_joined, meeting.participant_left

Zoom sends a CRC validation challenge first — we must handle that.
All other events are verified via HMAC-SHA256 and pushed to Redis.
"""

import hashlib
import hmac
import json
from typing import Any

import httpx
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import get_settings
from src.models import MeetingEvent, MeetingSource
from src.app_queue.redis_manager import get_redis
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()
router = APIRouter(prefix="/webhooks/zoom", tags=["zoom"])


#Signature validation
def verify_zoom_signature(
    request_body: bytes,
    timestamp: str,
    signature: str,
) -> bool:
    """
    Zoom HMAC-SHA256 verification.
    Message = "v0:{timestamp}:{body}"
    """
    message = f"v0:{timestamp}:{request_body.decode('utf-8')}"
    expected = "v0=" + hmac.new(
        settings.zoom_webhook_secret_token.encode(),
        message.encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


#Zoom OAuth token (for downloading recordings)
_zoom_token_cache: dict[str, Any] = {}


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=10))
async def get_zoom_access_token() -> str:
    """Get OAuth server-to-server token with caching."""
    import time

    if _zoom_token_cache.get("expires_at", 0) > time.time() + 60:
        return _zoom_token_cache["access_token"]

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://zoom.us/oauth/token",
            params={"grant_type": "account_credentials", "account_id": settings.zoom_account_id},
            auth=(settings.zoom_client_id, settings.zoom_client_secret),
        )
        resp.raise_for_status()
        data = resp.json()

    _zoom_token_cache["access_token"] = data["access_token"]
    _zoom_token_cache["expires_at"] = time.time() + data["expires_in"]
    logger.info("zoom.token_refreshed")
    return data["access_token"]


#Webhook endpoint
@router.post("")
async def zoom_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_zm_request_timestamp: str = Header(None),
    x_zm_signature: str = Header(None),
):
    body = await request.body()

    if not body:
        logger.warning("zoom.empty_payload")
        raise HTTPException(status_code=400, detail="Empty request body")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        logger.warning("zoom.invalid_json_payload")
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    if not isinstance(payload, dict):
        logger.warning("zoom.invalid_payload_type", payload_type=type(payload).__name__)
        raise HTTPException(status_code=400, detail="Invalid payload type")

    # ── 1. CRC validation (Zoom calls this when you register the webhook) ──
    if payload.get("event") == "endpoint.url_validation":
        plain_token = payload["payload"]["plainToken"]
        hash_val = hmac.new(
            settings.zoom_webhook_secret_token.encode(),
            plain_token.encode(),
            hashlib.sha256,
        ).hexdigest()
        logger.info("zoom.crc_validation")
        return {"plainToken": plain_token, "encryptedToken": hash_val}

    # ── 2. Verify every other event ──────────────────────────
    if not x_zm_request_timestamp or not x_zm_signature:
        raise HTTPException(status_code=401, detail="Missing Zoom signature headers")

    if not verify_zoom_signature(body, x_zm_request_timestamp, x_zm_signature):
        logger.warning("zoom.invalid_signature")
        raise HTTPException(status_code=401, detail="Invalid signature")

    # ── 3. Deduplicate ────────────────────────────────────────
    redis = await get_redis()
    event_id = payload.get("event_ts", "") + payload.get("event", "")
    if await redis.is_duplicate(event_id):
        logger.info("zoom.duplicate_event_skipped", event=payload.get("event"))
        return {"status": "duplicate_ignored"}

    # ── 4. Route to handler ───────────────────────────────────
    event_type = payload.get("event", "")
    meeting_payload = payload.get("payload", {})
    object_data = meeting_payload.get("object", {})
    meeting_id = str(object_data.get("id", "unknown"))

    logger.info("zoom.event_received", event_type=event_type, meeting_id=meeting_id)

    handler_map = {
        "meeting.started":                _handle_meeting_started,
        "meeting.ended":                  _handle_meeting_ended,
        "recording.completed":            _handle_recording_completed,
        "meeting.participant_joined":     _handle_participant_joined,
        "meeting.participant_left":       _handle_participant_left,
    }

    handler = handler_map.get(event_type)
    if handler:
        background_tasks.add_task(handler, meeting_id, object_data, redis)
    else:
        logger.debug("zoom.unhandled_event", event_type=event_type)

    return {"status": "accepted"}


#Event handlers
async def _handle_meeting_started(
    meeting_id: str,
    data: dict,
    redis,
) -> None:
    logger.info("zoom.meeting_started", meeting_id=meeting_id)
    await redis.publish_meeting_event(
        event_type="meeting.started",
        meeting_id=meeting_id,
        payload={
            "source": MeetingSource.ZOOM,
            "title": data.get("topic", "Untitled meeting"),
            "host_name": data.get("host_name", ""),
            "host_email": data.get("host_email", ""),
            "start_time": data.get("start_time", ""),
            "duration": data.get("duration", 0),
        },
    )


async def _handle_meeting_ended(
    meeting_id: str,
    data: dict,
    redis,
) -> None:
    logger.info("zoom.meeting_ended", meeting_id=meeting_id)
    await redis.publish_meeting_event(
        event_type="meeting.ended",
        meeting_id=meeting_id,
        payload={
            "source": MeetingSource.ZOOM,
            "end_time": data.get("end_time", ""),
            "duration": data.get("duration", 0),
        },
    )


async def _handle_recording_completed(
    meeting_id: str,
    data: dict,
    redis,
) -> None:
    """
    recording.completed fires when Zoom finishes processing the cloud recording.
    Contains download URLs for audio/video/transcript.
    """
    recording_files = data.get("recording_files", [])

    # Find the audio-only file (cheapest to download + transcribe)
    audio_url = None
    transcript_url = None
    for f in recording_files:
        file_type = f.get("file_type", "").upper()
        if file_type == "M4A":
            audio_url = f.get("download_url")
        elif file_type == "TRANSCRIPT":
            transcript_url = f.get("download_url")   # Zoom's own transcript (if enabled)

    if not audio_url:
        logger.warning("zoom.no_audio_file", meeting_id=meeting_id)
        return

    logger.info(
        "zoom.recording_completed",
        meeting_id=meeting_id,
        has_zoom_transcript=bool(transcript_url),
    )

    await redis.publish_meeting_event(
        event_type="recording.completed",
        meeting_id=meeting_id,
        payload={
            "source": MeetingSource.ZOOM,
            "audio_url": audio_url,
            "transcript_url": transcript_url,
            "title": data.get("topic", "Untitled"),
            "host_email": data.get("host_email", ""),
            "start_time": data.get("start_time", ""),
            "duration": data.get("duration", 0),
            "participants": data.get("participant_count", 0),
        },
    )


async def _handle_participant_joined(
    meeting_id: str,
    data: dict,
    redis,
) -> None:
    participant = data.get("participant", {})
    await redis.publish_meeting_event(
        event_type="participant.joined",
        meeting_id=meeting_id,
        payload={
            "name": participant.get("user_name", ""),
            "email": participant.get("email", ""),
            "join_time": participant.get("join_time", ""),
        },
    )


async def _handle_participant_left(
    meeting_id: str,
    data: dict,
    redis,
) -> None:
    participant = data.get("participant", {})
    await redis.publish_meeting_event(
        event_type="participant.left",
        meeting_id=meeting_id,
        payload={
            "name": participant.get("user_name", ""),
            "email": participant.get("email", ""),
            "leave_time": participant.get("leave_time", ""),
        },
    )