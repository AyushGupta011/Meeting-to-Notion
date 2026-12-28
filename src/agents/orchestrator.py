"""
LangGraph state machine — the brain of the system.
For HYBRID mode:
  Live chunks arrive mid-meeting → partial_summary_node runs
   After meeting ends → full pipeline runs with batch transcript
   Notion page UPDATED (not duplicated)
"""

import asyncio
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph

from src.agents.extraction_agent import (
    condense_transcript_if_long,
    decision_agent,
    formatter_agent,
    normalize_template_id,
    summarization_agent,
    task_extraction_agent,
)
from src.agents.memory_agent import (
    build_owner_map,
    memory_retrieval_agent,
    memory_storage_agent,
)
from src.config import get_settings
from src.models import MeetingState, MeetingStatus, ProcessingMode
from src.notion.writer import NotionWriterAgent
from src.transcription.pipeline import (
    BatchTranscriber,
    chunks_to_text,
    merge_transcripts,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)
notion_writer = NotionWriterAgent()
batch_transcriber = BatchTranscriber()
settings = get_settings()



async def _update_job_status(meeting_id: str, status_str: str) -> None:
    """Persist intermediate pipeline status updates so the dashboard stays live."""
    clean_id = str(meeting_id or "").strip()
    if not clean_id:
        return
    try:
        from datetime import datetime
        from sqlalchemy import select
        from src.db.models import MeetingJob, get_session

        session = await get_session()
        async with session:
            job = await session.scalar(
                select(MeetingJob).where(MeetingJob.meeting_id == clean_id)
            )
            if job is not None:
                job.status = status_str
                job.updated_at = datetime.utcnow()
                await session.commit()
    except Exception as exc:
        logger.debug("pipeline.status_update_failed", meeting_id=clean_id, status=status_str, error=str(exc))


# Node: Transcription

async def transcription_node(state: MeetingState) -> dict:
    """
    Decide which transcript to use:
    - If batch audio (or pre-uploaded AssemblyAI URL) available → run BatchTranscriber
    - Merge with any live chunks collected during meeting
    - Build raw_transcript string; mark FAILED if no transcript is produced
    """
    meeting_id = state.get("meeting_id", "")
    audio_path = state.get("audio_file_path")
    assemblyai_audio_url = state.get("assemblyai_audio_url")
    gemini_file_uri = state.get("gemini_file_uri")
    gemini_file_mime_type = state.get("gemini_file_mime_type")
    zoom_transcript_url = state.get("recording_url")  # repurposed field
    live_chunks = state.get("live_chunks_buffer") or []
    errors = list(state.get("errors") or [])

    await _update_job_status(meeting_id, MeetingStatus.TRANSCRIBING.value)
    logger.info(
        "node.transcription.start",
        meeting_id=meeting_id,
        has_audio=bool(audio_path),
        has_preuploaded_url=bool(assemblyai_audio_url),
        has_gemini_uri=bool(gemini_file_uri),
        live_chunks=len(live_chunks),
    )

    batch_chunks = []
    if audio_path or assemblyai_audio_url or gemini_file_uri or zoom_transcript_url:
        try:
            batch_chunks = await batch_transcriber.transcribe(
                audio_path=audio_path,
                zoom_transcript_url=zoom_transcript_url,
                assemblyai_audio_url=assemblyai_audio_url,
                gemini_file_uri=gemini_file_uri,
                gemini_file_mime_type=gemini_file_mime_type,
            )
        except Exception as e:
            err_msg = str(e)
            errors.append(f"Transcription failed: {err_msg}")
            logger.error("node.transcription.batch_failed", meeting_id=meeting_id, error=err_msg)

    # Merge live + batch
    merged = merge_transcripts(live_chunks, batch_chunks)
    raw_text = chunks_to_text(merged).strip()
    transcript_language = batch_transcriber.last_detected_language

    if not raw_text:
        if not any("Transcription failed:" in err for err in errors):
            errors.append("No speech detected in recording (empty transcript).")
        return {
            "transcript_chunks": merged,
            "raw_transcript": "",
            "transcript_language": transcript_language,
            "errors": errors,
            "status": MeetingStatus.FAILED,
        }

    return {
        "transcript_chunks": merged,
        "raw_transcript": raw_text,
        "transcript_language": transcript_language,
        "errors": errors,
        "status": MeetingStatus.PROCESSING,
    }

# Node: Parallel extraction (runs 3 agents concurrently)


async def parallel_extraction_node(state: MeetingState) -> dict:
    """
    Run summarization, task extraction, and decision extraction in parallel.
    asyncio.gather() → all three LLM calls fire simultaneously.
    ~3x faster than sequential.
    """
    meeting_id = state.get("meeting_id", "")
    await _update_job_status(meeting_id, MeetingStatus.PROCESSING.value)
    logger.info("node.parallel_extraction.start", meeting_id=meeting_id)

    # Condense long transcripts (>12k chars) once so all three extraction agents
    # see the full lecture/meeting instead of only the first ~15-20 minutes.
    extraction_state = state
    raw_transcript = str(state.get("raw_transcript") or "")
    if len(raw_transcript) > 12_000:
        try:
            condensed = await condense_transcript_if_long(state)
            if condensed:
                extraction_state = {**state, "raw_transcript": condensed}
        except Exception as exc:
            logger.warning("node.parallel_extraction.condense_failed", meeting_id=meeting_id, error=str(exc))

    results = await asyncio.gather(
        summarization_agent(extraction_state),
        task_extraction_agent(extraction_state),
        decision_agent(extraction_state),
        return_exceptions=True,
    )

    merged: dict = {}
    all_errors = list(state.get("errors") or [])

    for result in results:
        if isinstance(result, Exception):
            all_errors.append(str(result))
            logger.error("node.parallel_extraction.agent_error", error=str(result))
        elif isinstance(result, dict):
            # Collect errors from agents
            if "errors" in result:
                all_errors.extend(result.pop("errors", []))
            merged.update(result)

    merged["errors"] = all_errors
    logger.info(
        "node.parallel_extraction.done",
        meeting_id=meeting_id,
        has_summary=bool(merged.get("summary")),
        action_items=len(merged.get("action_items") or []),
        decisions=len(merged.get("decisions") or []),
    )
    return merged



# Node: Partial / live summary (hybrid mode mid-meeting)

async def partial_summary_node(state: MeetingState) -> dict:
    """
    During a live meeting, run a lightweight summary on buffered chunks.
    Writes a DRAFT Notion page that gets updated when meeting ends.
    """
    from src.transcription.pipeline import chunks_to_text

    live_chunks = state.get("live_chunks_buffer") or []
    if not live_chunks:
        return {}

    partial_text = chunks_to_text(live_chunks)
    partial_state: MeetingState = {
        **state,
        "raw_transcript": partial_text,
        "is_partial": True,
    }

    logger.info(
        "node.partial_summary.start",
        meeting_id=state.get("meeting_id"),
        chunks=len(live_chunks),
    )

    summary_result = await summarization_agent(partial_state)
    tasks_result = await task_extraction_agent(partial_state)

    # Merge and mark as partial
    merged = {**summary_result, **tasks_result, "is_partial": True}
    return merged



# Node: Notion writer


async def notion_write_node(state: MeetingState) -> dict:
    """Write formatted output to Notion. Updates existing page if partial exists."""
    await _update_job_status(state.get("meeting_id", ""), MeetingStatus.WRITING_NOTION.value)
    formatted = state.get("formatted_output")
    if not formatted:
        return {"errors": (state.get("errors") or []) + ["No formatted output to write"]}

    existing_page_id = state.get("notion_page_id")  # set if partial page exists
    
    # Extract client specific notion credentials if passed down in state
    client_credentials = state.get("client_credentials", {})
    
    # Prioritize client-provided credentials from the extension over stored values
    notion_access_token = client_credentials.get("notion_access_token")
    meetings_db_id = client_credentials.get("notion_meetings_db_id")
    tasks_db_id = client_credentials.get("notion_tasks_db_id")

    # If credentials not provided in request, try to fetch from database for this user
    host_email = state.get("host_email")
    if host_email and (not notion_access_token or not meetings_db_id or not tasks_db_id):
        from sqlalchemy import select
        from src.db.models import AppUser, get_session
        
        session = await get_session()
        async with session:
            user = await session.scalar(select(AppUser).where(AppUser.email == host_email))
            if user:
                if not notion_access_token:
                    notion_access_token = user.notion_access_token
                if not meetings_db_id:
                    meetings_db_id = user.notion_meetings_db_id
                if not tasks_db_id:
                    tasks_db_id = user.notion_tasks_db_id

    logger.info(
        "node.notion.credentials_check",
        has_custom_token=bool(notion_access_token),
        has_custom_meetings_db=bool(meetings_db_id),
        has_custom_tasks_db=bool(tasks_db_id),
        token_preview=f"{notion_access_token[:7]}..." if notion_access_token else "none"
    )

    # Extension-only mode: require the caller to provide Notion credentials.
    # No fallback to server env values is allowed.
    notion_access_token = str(notion_access_token or "").strip()
    meetings_db_id = str(meetings_db_id or "").strip()
    tasks_db_id = str(tasks_db_id or "").strip()
    if not notion_access_token:
        return {
            "errors": (state.get("errors") or []) + [
                "Notion token missing. Set it in the extension Notion API token field."
            ],
            "status": MeetingStatus.FAILED,
        }
    if not meetings_db_id:
        return {
            "errors": (state.get("errors") or []) + [
                "Notion meetings DB missing. Set it in the extension Notion meetings DB field."
            ],
            "status": MeetingStatus.FAILED,
        }
    if not tasks_db_id:
        return {
            "errors": (state.get("errors") or []) + [
                "Notion tasks DB missing. Set it in the extension Notion tasks DB field."
            ],
            "status": MeetingStatus.FAILED,
        }

    try:
        page_id, task_ids = await notion_writer.write_meeting(
            formatted_output=formatted,
            notion_access_token=notion_access_token,
            meetings_db_id=meetings_db_id,
            tasks_db_id=tasks_db_id,
            existing_page_id=existing_page_id,
        )
        logger.info(
            "node.notion.done",
            meeting_id=state.get("meeting_id"),
            page_id=page_id,
            tasks_created=len(task_ids),
        )
        return {
            "notion_page_id": page_id,
            "notion_task_ids": task_ids,
            "status": MeetingStatus.COMPLETED,
        }
    except Exception as e:
        logger.error("node.notion.failed", error=str(e))
        return {
            "errors": (state.get("errors") or []) + [f"Notion write failed: {e}"],
            "status": MeetingStatus.FAILED,
        }


# Conditional edge: should we transcribe?


def route_after_retrieval(state: MeetingState) -> Literal["transcribe", "extract"]:
    """
    If we already have a raw_transcript (e.g., from a previous partial run),
    skip transcription. Otherwise, transcribe.
    """
    if state.get("raw_transcript"):
        return "extract"
    return "transcribe"


def route_after_transcription(state: MeetingState) -> Literal["extract", "fail"]:
    """Stop the pipeline before LLM/Notion if transcription produced no text."""
    if str(state.get("raw_transcript") or "").strip():
        return "extract"
    return "fail"


# Build the LangGraph graph


def build_meeting_graph() -> StateGraph:
    graph = StateGraph(MeetingState)

    # Add all nodes
    graph.add_node("memory_retrieval", memory_retrieval_agent)
    graph.add_node("owner_map", build_owner_map)
    graph.add_node("transcription", transcription_node)
    graph.add_node("parallel_extraction", parallel_extraction_node)
    graph.add_node("formatter", formatter_agent)
    graph.add_node("notion_writer", notion_write_node)
    graph.add_node("memory_storage", memory_storage_agent)

    # Entry
    graph.add_edge(START, "memory_retrieval")
    graph.add_edge("memory_retrieval", "owner_map")

    # Conditional: skip transcription if transcript already present
    graph.add_conditional_edges(
        "owner_map",
        route_after_retrieval,
        {"transcribe": "transcription", "extract": "parallel_extraction"},
    )

    # Conditional: abort with FAILED status instead of creating empty Notion pages
    graph.add_conditional_edges(
        "transcription",
        route_after_transcription,
        {"extract": "parallel_extraction", "fail": END},
    )

    graph.add_edge("parallel_extraction", "formatter")
    graph.add_edge("formatter", "notion_writer")
    graph.add_edge("notion_writer", "memory_storage")
    graph.add_edge("memory_storage", END)

    return graph.compile()



# Runner — called by the event consumer


# Compiled graph (module-level singleton)
_graph = build_meeting_graph()


async def _persist_meeting_result(state: MeetingState) -> None:
    """Persist completed/failed meeting metadata & transcript to Postgres (non-fatal)."""
    meeting_id = str(state.get("meeting_id") or "").strip()
    if not meeting_id:
        return

    try:
        from datetime import datetime
        from sqlalchemy import select
        from src.db.models import MeetingJob, TranscriptRecord, get_session

        summary = state.get("summary")
        action_items = state.get("action_items") or []
        decisions = state.get("decisions") or []
        raw_transcript = state.get("raw_transcript") or ""
        source_val = state.get("source")
        source_str = source_val.value if hasattr(source_val, "value") else str(source_val or "manual")
        status_val = state.get("status")
        status_str = status_val.value if hasattr(status_val, "value") else str(status_val or "completed")
        start_time = state.get("start_time")
        if start_time is not None and getattr(start_time, "tzinfo", None) is not None:
            start_time = start_time.replace(tzinfo=None)

        serialized_actions = [
            item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
            for item in action_items
        ]
        serialized_decisions = [
            item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
            for item in decisions
        ]

        session = await get_session()
        async with session:
            job = await session.scalar(
                select(MeetingJob).where(MeetingJob.meeting_id == meeting_id)
            )
            if job is None:
                job = MeetingJob(
                    meeting_id=meeting_id,
                    source=source_str,
                    title=state.get("title") or "Untitled meeting",
                    host_email=str(state.get("host_email") or "").strip().lower() or None,
                    start_time=start_time or datetime.utcnow(),
                )
                session.add(job)

            job.title = state.get("title") or job.title
            job.template = normalize_template_id(state.get("template") or job.template)
            if state.get("host_email"):
                job.host_email = str(state.get("host_email")).strip().lower()
            job.status = status_str
            job.errors = list(state.get("errors") or [])
            job.audio_file_path = state.get("audio_file_path") or job.audio_file_path
            job.duration_minutes = state.get("duration_minutes") or job.duration_minutes
            job.transcript_length_chars = len(raw_transcript)
            job.notion_page_id = state.get("notion_page_id") or job.notion_page_id
            job.notion_task_count = len(state.get("notion_task_ids") or [])
            job.action_item_count = len(serialized_actions)
            job.decision_count = len(serialized_decisions)
            job.action_items_json = serialized_actions
            job.decisions_json = serialized_decisions

            if summary is not None:
                job.key_topics = list(summary.key_topics or [])
                job.sentiment = str(summary.sentiment)[:20] if summary.sentiment else None
                job.tldr = summary.tldr
                job.full_summary = summary.full_summary

            if status_str in {"completed", "failed"}:
                job.completed_at = datetime.utcnow()

            if raw_transcript:
                existing_tx = await session.scalar(
                    select(TranscriptRecord).where(TranscriptRecord.meeting_id == meeting_id)
                )
                raw_chunks = state.get("transcript_chunks") or []
                serialized_chunks = [
                    {
                        "speaker": c.speaker if hasattr(c, "speaker") else c.get("speaker"),
                        "text": c.text if hasattr(c, "text") else c.get("text", ""),
                        "start_time": float(c.start_time if hasattr(c, "start_time") else c.get("start_time", 0.0)),
                        "end_time": float(c.end_time if hasattr(c, "end_time") else c.get("end_time", 0.0)),
                    }
                    for c in raw_chunks
                    if (c.text if hasattr(c, "text") else c.get("text", "")).strip()
                ]
                chunks_count = len(serialized_chunks)
                if existing_tx is None:
                    session.add(
                        TranscriptRecord(
                            meeting_id=meeting_id,
                            raw_text=raw_transcript,
                            chunk_count=chunks_count,
                            chunks_json=serialized_chunks or None,
                            transcription_method="batch",
                        )
                    )
                else:
                    existing_tx.raw_text = raw_transcript
                    existing_tx.chunk_count = chunks_count
                    if serialized_chunks:
                        existing_tx.chunks_json = serialized_chunks

            await session.commit()
    except Exception as exc:
        logger.warning("pipeline.db_persist_failed", meeting_id=meeting_id, error=str(exc))

    # Clean up ephemeral temp recording files once the job reaches a terminal state
    audio_file_path = state.get("audio_file_path")
    status_val = state.get("status")
    status_str = status_val.value if hasattr(status_val, "value") else str(status_val or "")
    if audio_file_path and status_str in {"completed", "failed"}:
        try:
            from pathlib import Path

            p = Path(str(audio_file_path))
            if p.parent == Path("/tmp/meeting_recordings") and p.exists():
                p.unlink()
        except OSError:
            pass


async def run_meeting_pipeline(initial_state: MeetingState) -> MeetingState:
    """
    Execute the full LangGraph pipeline for a meeting.
    Returns final state after all agents complete.
    """
    meeting_id = initial_state.get("meeting_id", "unknown")
    logger.info("pipeline.start", meeting_id=meeting_id)

    try:
        final_state = await _graph.ainvoke(initial_state)
        await _persist_meeting_result(final_state)
        logger.info(
            "pipeline.complete",
            meeting_id=meeting_id,
            status=final_state.get("status"),
            notion_page=final_state.get("notion_page_id"),
        )
        return final_state
    except Exception as e:
        logger.error("pipeline.crashed", meeting_id=meeting_id, error=str(e))
        failed_state: MeetingState = {
            **initial_state,
            "status": MeetingStatus.FAILED,
            "errors": (initial_state.get("errors") or []) + [str(e)],
        }
        await _persist_meeting_result(failed_state)
        return failed_state


async def run_partial_pipeline(initial_state: MeetingState) -> MeetingState:
    """
    Lightweight pipeline for mid-meeting live updates.
    Only runs partial_summary → formatter → notion_writer (creates/updates draft).
    """
    meeting_id = initial_state.get("meeting_id", "unknown")
    logger.info("pipeline.partial.start", meeting_id=meeting_id)

    partial_graph = StateGraph(MeetingState)
    partial_graph.add_node("partial_summary", partial_summary_node)
    partial_graph.add_node("formatter", formatter_agent)
    partial_graph.add_node("notion_writer", notion_write_node)

    partial_graph.add_edge(START, "partial_summary")
    partial_graph.add_edge("partial_summary", "formatter")
    partial_graph.add_edge("formatter", "notion_writer")
    partial_graph.add_edge("notion_writer", END)

    compiled = partial_graph.compile()
    return await compiled.ainvoke(initial_state)