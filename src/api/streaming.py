
import asyncio
import json
from typing import AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from src.app_queue.event_consumer import _live_sessions
from src.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/stream", tags=["streaming"])


async def _meeting_event_generator(meeting_id: str) -> AsyncIterator[str]:
    """
    Yields SSE-formatted strings as meeting state updates.
    Polls _live_sessions every 5 seconds for changes.
    Stops when meeting is no longer in live session (completed).
    """
    last_chunk_count = 0
    last_status = None
    timeout_cycles = 0
    MAX_IDLE_CYCLES = 120   # 10 minutes idle → close stream

    yield _sse_event("connected", {"meeting_id": meeting_id, "status": "watching"})

    while True:
        session = _live_sessions.get(meeting_id)

        if not session:
            # Meeting completed or not found
            yield _sse_event("completed", {
                "meeting_id": meeting_id,
                "message": "Meeting processing finished. Check Notion for notes.",
            })
            break

        current_status = session.get("status", "unknown")
        current_chunks = len(session.get("live_chunks_buffer") or [])

        # Emit status change
        if current_status != last_status:
            yield _sse_event("status", {
                "meeting_id": meeting_id,
                "status": current_status,
            })
            last_status = current_status

        # Emit when new transcript chunks arrive (live transcription)
        if current_chunks > last_chunk_count:
            new_chunks = (session.get("live_chunks_buffer") or [])[last_chunk_count:]
            chunk_text = " ".join(c.text for c in new_chunks[-5:])  # last 5 chunks
            yield _sse_event("transcript_update", {
                "meeting_id": meeting_id,
                "new_text": chunk_text,
                "total_chunks": current_chunks,
            })
            last_chunk_count = current_chunks
            timeout_cycles = 0

        # Emit if partial summary exists
        partial_summary = session.get("summary")
        if partial_summary and session.get("is_partial"):
            yield _sse_event("partial_summary", {
                "meeting_id": meeting_id,
                "tldr": partial_summary.tldr,
                "key_topics": partial_summary.key_topics,
                "is_partial": True,
            })

        # Emit Notion page if it was just created
        notion_page_id = session.get("notion_page_id")
        if notion_page_id:
            yield _sse_event("notion_draft_ready", {
                "meeting_id": meeting_id,
                "notion_page_id": notion_page_id,
                "url": f"https://notion.so/{notion_page_id.replace('-', '')}",
            })

        # Heartbeat to keep connection alive
        yield _sse_event("heartbeat", {"ts": asyncio.get_event_loop().time()})

        timeout_cycles += 1
        if timeout_cycles >= MAX_IDLE_CYCLES:
            yield _sse_event("timeout", {"message": "Stream closed due to inactivity"})
            break

        await asyncio.sleep(5)


def _sse_event(event_type: str, data: dict) -> str:
    """Format a Server-Sent Event string."""
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n"


@router.get("/{meeting_id}")
async def stream_meeting(meeting_id: str):
    """
    SSE stream for live meeting updates.
    Connect from browser:
      const es = new EventSource('/api/stream/MEETING_ID');
      es.addEventListener('partial_summary', e => console.log(JSON.parse(e.data)));
    """
    return StreamingResponse(
        _meeting_event_generator(meeting_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # disable nginx buffering
            "Connection": "keep-alive",
        },
    )