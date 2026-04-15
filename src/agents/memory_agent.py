"""
src/agents/memory_agent.py
Cross-meeting memory using ChromaDB vector store.
Before processing a meeting → retrieve context from past meetings.
After processing → store this meeting's summary for future retrieval.

This makes summaries context-aware:
  "As discussed in last week's sprint, the auth refactor was completed today."
"""

import asyncio
import json
from datetime import datetime
from typing import Optional

import chromadb
from chromadb.utils import embedding_functions

from src.config import get_settings
from src.models import MeetingState, MeetingStatus
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

# ChromaDB client (persistent — survives restarts)
_chroma_client: Optional[chromadb.PersistentClient] = None
_collection = None


def _get_collection():
    global _chroma_client, _collection
    if _collection is None:
        _chroma_client = chromadb.PersistentClient(path="/tmp/meeting_memory")
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )
        _collection = _chroma_client.get_or_create_collection(
            name="meeting_summaries",
            embedding_function=ef,
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


# ─────────────────────────────────────────────────────────────
# Retrieve context before processing
# ─────────────────────────────────────────────────────────────

async def memory_retrieval_agent(state: MeetingState) -> dict:
    """
    Retrieve relevant past meeting context.
    Query: title + participants + topics hint.
    """
    meeting_id = state.get("meeting_id", "")
    title = state.get("title", "")
    participants = [p.name for p in (state.get("participants") or [])]

    # Build search query from available metadata
    query = f"{title} meeting with {', '.join(participants[:5])}"

    try:
        loop = asyncio.get_event_loop()
        results = await loop.run_in_executor(None, _retrieve_context, query, meeting_id)

        if results:
            context = _format_context(results)
            logger.info(
                "memory.retrieved",
                meeting_id=meeting_id,
                past_meetings_found=len(results["documents"][0]),
            )
            return {"past_meeting_context": context}
        else:
            return {"past_meeting_context": None}
    except Exception as e:
        logger.warning("memory.retrieval_failed", error=str(e))
        return {"past_meeting_context": None}


def _retrieve_context(query: str, exclude_meeting_id: str) -> Optional[dict]:
    col = _get_collection()
    if col.count() == 0:
        return None

    results = col.query(
        query_texts=[query],
        n_results=min(3, col.count()),
        where={"meeting_id": {"$ne": exclude_meeting_id}} if col.count() > 1 else None,
    )
    return results if results["documents"][0] else None


def _format_context(results: dict) -> str:
    """Format past meeting results into a readable context string."""
    lines = ["Past relevant meetings:"]
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        date = meta.get("date", "Unknown date")
        title = meta.get("title", "Untitled")
        lines.append(f"\n[{date}] {title}:\n{doc}")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# Store after processing
# ─────────────────────────────────────────────────────────────

async def memory_storage_agent(state: MeetingState) -> dict:
    """
    Store this meeting's summary in the vector DB for future retrieval.
    Runs AFTER all extraction agents complete.
    """
    summary = state.get("summary")
    if not summary:
        return {}

    meeting_id = state.get("meeting_id", "")
    title = state.get("title", "")
    date = str(state.get("start_time", datetime.utcnow()))[:10]

    # Document to embed: summary + topics + decisions
    decisions = state.get("decisions") or []
    action_items = state.get("action_items") or []

    document = f"""Summary: {summary.full_summary}
Topics: {', '.join(summary.key_topics)}
Decisions: {'; '.join(d.description for d in decisions)}
Action items: {'; '.join(a.description for a in action_items)}"""

    metadata = {
        "meeting_id": meeting_id,
        "title": title,
        "date": date,
        "source": str(state.get("source", "")),
        "participants": ", ".join(p.name for p in (state.get("participants") or [])),
        "topics": ", ".join(summary.key_topics),
        "sentiment": summary.sentiment,
    }

    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None,
            _store_memory,
            meeting_id,
            document,
            metadata,
        )
        logger.info("memory.stored", meeting_id=meeting_id, title=title)
    except Exception as e:
        logger.error("memory.storage_failed", error=str(e))

    return {}


def _store_memory(meeting_id: str, document: str, metadata: dict) -> None:
    col = _get_collection()
    col.upsert(
        documents=[document],
        ids=[meeting_id],
        metadatas=[metadata],
    )


# ─────────────────────────────────────────────────────────────
# Build recurring owner map (name → email)
# ─────────────────────────────────────────────────────────────

async def build_owner_map(state: MeetingState) -> dict:
    """
    Build a name→email map from participants + past meeting metadata.
    Used by task extraction agent for smarter owner assignment.
    """
    owner_map: dict[str, str] = {}

    # From current meeting participants
    for p in (state.get("participants") or []):
        if p.email:
            owner_map[p.name] = p.email

    # From past meeting metadata in ChromaDB
    try:
        loop = asyncio.get_event_loop()
        past_maps = await loop.run_in_executor(None, _get_past_owner_emails)
        for name, email in past_maps.items():
            if name not in owner_map:
                owner_map[name] = email
    except Exception:
        pass

    return {"recurring_owners": owner_map}


def _get_past_owner_emails() -> dict[str, str]:
    col = _get_collection()
    if col.count() == 0:
        return {}

    all_meta = col.get(include=["metadatas"])["metadatas"]
    owner_map = {}
    for meta in all_meta:
        # participants field: "Alice <alice@co.com>, Bob <bob@co.com>"
        for part in (meta.get("participants") or "").split(","):
            part = part.strip()
            if "<" in part and ">" in part:
                name, email = part.split("<")
                owner_map[name.strip()] = email.strip(" >")
    return owner_map