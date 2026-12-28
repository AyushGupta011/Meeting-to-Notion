"""
Cross-meeting memory using Pinecone Serverless with Integrated Inference.
Before processing a meeting -> retrieve relevant context from past meetings.
After processing -> upsert this meeting's summary for future retrieval.
On delete -> purge the record from Pinecone to keep it in sync with Postgres.

Uses a single shared namespace and filters strictly by `user_email` metadata
so the free Starter plan's 100-namespace limit is never hit.
"""

import asyncio
from datetime import datetime
from typing import Any, Optional

from src.config import get_settings
from src.models import MeetingState
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

_pinecone_client: Any = None
_pinecone_index: Any = None
_pinecone_unavailable_logged = False

_RECORD_FIELDS = [
    "text",
    "meeting_id",
    "title",
    "date",
    "source",
    "user_email",
    "participants",
    "topics",
    "sentiment",
]


def _max_doc_chars() -> int:
    model = str(settings.pinecone_embed_model or "").strip().lower()
    if "e5" in model:
        return 1800  # multilingual-e5-large has a 507-token input cap
    return 7500  # llama-text-embed-v2 supports up to 2,048 tokens


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _get_index(create_if_missing: bool = True) -> Any:
    """Return a cached Pinecone Index client, or None if unconfigured/missing."""
    global _pinecone_client, _pinecone_index, _pinecone_unavailable_logged

    if _pinecone_index is not None:
        return _pinecone_index

    api_key = str(settings.pinecone_api_key or "").strip()
    if not api_key:
        if not _pinecone_unavailable_logged:
            logger.info("memory.pinecone_disabled", reason="PINECONE_API_KEY not configured")
            _pinecone_unavailable_logged = True
        return None

    from pinecone import Pinecone

    if _pinecone_client is None:
        _pinecone_client = Pinecone(api_key=api_key)

    index_name = str(settings.pinecone_index_name or "yukt-meeting-memory").strip()
    if not _pinecone_client.has_index(index_name):
        if not create_if_missing:
            return None
        logger.info(
            "memory.pinecone_creating_index",
            index_name=index_name,
            model=settings.pinecone_embed_model,
            cloud=settings.pinecone_cloud,
            region=settings.pinecone_region,
        )
        _pinecone_client.create_index_for_model(
            name=index_name,
            cloud=settings.pinecone_cloud,
            region=settings.pinecone_region,
            embed={
                "model": settings.pinecone_embed_model,
                "field_map": {"text": "text"},
            },
        )

    _pinecone_index = _pinecone_client.Index(index_name)
    return _pinecone_index


def _build_filter(
    exclude_meeting_id: str = "",
    user_email: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    conditions: list[dict[str, Any]] = []
    if exclude_meeting_id:
        conditions.append({"meeting_id": {"$ne": exclude_meeting_id}})
    if user_email:
        conditions.append({"user_email": {"$eq": str(user_email).strip().lower()}})

    if len(conditions) == 1:
        return conditions[0]
    if len(conditions) > 1:
        return {"$and": conditions}
    return None


# Retrieve context before processing

async def memory_retrieval_agent(state: MeetingState) -> dict:
    """
    Retrieve relevant past meeting context.
    Query: title + participants hint.
    """
    meeting_id = state.get("meeting_id", "")
    title = state.get("title", "")
    host_email = str(state.get("host_email") or "").strip().lower() or None
    participants = [p.name for p in (state.get("participants") or [])]

    query = f"{title} meeting with {', '.join(participants[:5])}".strip()
    if not query:
        return {"past_meeting_context": None}

    try:
        loop = asyncio.get_event_loop()
        results = await loop.run_in_executor(
            None, _retrieve_context, query, meeting_id, host_email
        )

        if results:
            context = _format_context(results)
            logger.info(
                "memory.retrieved",
                meeting_id=meeting_id,
                past_meetings_found=len(results["documents"][0]),
            )
            return {"past_meeting_context": context}
        return {"past_meeting_context": None}
    except Exception as e:
        logger.warning("memory.retrieval_failed", error=str(e))
        return {"past_meeting_context": None}


def _retrieve_context(
    query: str,
    exclude_meeting_id: str = "",
    user_email: Optional[str] = None,
    top_k: int = 5,
) -> Optional[dict]:
    try:
        index = _get_index(create_if_missing=False)
    except Exception as e:
        logger.warning("memory.pinecone_init_failed", error=str(e))
        return None
    if index is None:
        return None

    clean_query = str(query or "").strip()
    if not clean_query:
        return None

    query_payload: dict[str, Any] = {
        "inputs": {"text": clean_query[: _max_doc_chars()]},
        "top_k": top_k,
    }
    metadata_filter = _build_filter(
        exclude_meeting_id=exclude_meeting_id,
        user_email=user_email,
    )
    if metadata_filter:
        query_payload["filter"] = metadata_filter

    try:
        response = index.search(
            namespace=settings.pinecone_namespace,
            query=query_payload,
            fields=_RECORD_FIELDS,
        )
    except Exception as e:
        logger.warning("memory.pinecone_search_failed", error=str(e))
        return None

    result_obj = _get_field(response, "result")
    hits = _get_field(result_obj, "hits") if result_obj is not None else []
    if not hits:
        return None

    documents: list[str] = []
    metadatas: list[dict[str, Any]] = []
    for hit in hits:
        fields = _get_field(hit, "fields") or {}
        doc_text = str(_get_field(fields, "text", "") or "").strip()
        if not doc_text:
            continue
        hit_id = str(_get_field(hit, "_id", "") or "")
        documents.append(doc_text)
        metadatas.append(
            {
                "meeting_id": str(_get_field(fields, "meeting_id", "") or hit_id),
                "title": str(_get_field(fields, "title", "") or "Untitled meeting"),
                "date": str(_get_field(fields, "date", "") or ""),
                "source": str(_get_field(fields, "source", "") or ""),
                "user_email": str(_get_field(fields, "user_email", "") or ""),
                "participants": str(_get_field(fields, "participants", "") or ""),
                "topics": str(_get_field(fields, "topics", "") or ""),
                "sentiment": str(_get_field(fields, "sentiment", "") or ""),
            }
        )

    if not documents:
        return None

    # Keep normalized shape expected by _format_context, _extract_sources, and /api/chat.
    return {"documents": [documents], "metadatas": [metadatas]}


def _extract_sources(results: Optional[dict]) -> list[dict]:
    """Return deduplicated meeting source references for AI Chat citations."""
    if not results or not results.get("metadatas") or not results["metadatas"][0]:
        return []
    seen: set[str] = set()
    sources: list[dict] = []
    for meta in results["metadatas"][0]:
        mid = str(meta.get("meeting_id") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        sources.append(
            {
                "meeting_id": mid,
                "title": meta.get("title") or "Untitled meeting",
                "date": meta.get("date") or "",
            }
        )
    return sources


def _format_context(results: dict) -> str:
    """Format past meeting results into a readable context string."""
    lines = ["Past relevant meetings:"]
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        date = meta.get("date", "Unknown date")
        title = meta.get("title", "Untitled")
        lines.append(f"\n[{date}] {title}:\n{doc}")
    return "\n".join(lines)


# Store after processing

async def memory_storage_agent(state: MeetingState) -> dict:
    """
    Store this meeting's summary in Pinecone for future retrieval.
    Runs AFTER all extraction agents complete.
    """
    summary = state.get("summary")
    if not summary:
        return {}

    meeting_id = str(state.get("meeting_id") or "").strip()
    if not meeting_id:
        return {}

    title = str(state.get("title") or "Untitled meeting")
    date = str(state.get("start_time") or datetime.utcnow())[:10]
    source_val = state.get("source")
    source_str = source_val.value if hasattr(source_val, "value") else str(source_val or "")

    decisions = state.get("decisions") or []
    action_items = state.get("action_items") or []
    participants = state.get("participants") or []
    participant_labels = [
        f"{p.name} <{p.email}>" if p.email else p.name
        for p in participants
    ]

    document = f"""Summary: {summary.full_summary}
Topics: {', '.join(summary.key_topics)}
Decisions: {'; '.join(d.description for d in decisions)}
Action items: {'; '.join(a.description for a in action_items)}"""
    document = document[: _max_doc_chars()]

    record = {
        "_id": meeting_id,
        "text": document,
        "meeting_id": meeting_id,
        "title": title,
        "date": date,
        "source": source_str,
        "user_email": str(state.get("host_email") or "").strip().lower(),
        "participants": ", ".join(participant_labels),
        "topics": ", ".join(summary.key_topics),
        "sentiment": summary.sentiment,
    }

    try:
        loop = asyncio.get_event_loop()
        stored = await loop.run_in_executor(None, _store_memory, record)
        if stored:
            logger.info("memory.stored", meeting_id=meeting_id, title=title)
    except Exception as e:
        logger.error("memory.storage_failed", meeting_id=meeting_id, error=str(e))

    return {}


def _store_memory(record: dict[str, Any]) -> bool:
    index = _get_index(create_if_missing=True)
    if index is None:
        return False
    index.upsert_records(
        namespace=settings.pinecone_namespace,
        records=[record],
    )
    return True


# Delete when a meeting is deleted

async def delete_meeting_memory(meeting_id: str) -> None:
    """Remove a meeting's vector record from Pinecone (non-fatal)."""
    mid = str(meeting_id or "").strip()
    if not mid:
        return
    try:
        loop = asyncio.get_event_loop()
        deleted = await loop.run_in_executor(None, _delete_memory, mid)
        if deleted:
            logger.info("memory.deleted", meeting_id=mid)
    except Exception as e:
        logger.warning("memory.delete_failed", meeting_id=mid, error=str(e))


def _delete_memory(meeting_id: str) -> bool:
    index = _get_index(create_if_missing=False)
    if index is None:
        return False
    index.delete(ids=[meeting_id], namespace=settings.pinecone_namespace)
    return True


# Build recurring owner map (name -> email), strictly scoped per user

async def build_owner_map(state: MeetingState) -> dict:
    """
    Build a name -> email map from current participants and the same user's past meetings.
    Used by task extraction agent for smarter owner assignment.
    """
    owner_map: dict[str, str] = {}

    for p in (state.get("participants") or []):
        if p.email:
            owner_map[p.name] = p.email

    host_email = str(state.get("host_email") or "").strip().lower() or None
    if host_email:
        try:
            loop = asyncio.get_event_loop()
            past_maps = await loop.run_in_executor(None, _get_past_owner_emails, host_email)
            for name, email in past_maps.items():
                if name not in owner_map:
                    owner_map[name] = email
        except Exception:
            pass

    return {"recurring_owners": owner_map}


def _get_past_owner_emails(user_email: str) -> dict[str, str]:
    results = _retrieve_context(
        query="participants meeting attendees action items",
        user_email=user_email,
        top_k=10,
    )
    if not results or not results.get("metadatas"):
        return {}

    owner_map: dict[str, str] = {}
    for meta in results["metadatas"][0]:
        for part in (meta.get("participants") or "").split(","):
            part = part.strip()
            if "<" in part and ">" in part:
                name, email = part.split("<", 1)
                owner_map[name.strip()] = email.strip(" >")
    return owner_map
