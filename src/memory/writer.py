"""

Notion Writer Agent.
Responsibilities:
   Create or update a Meeting Notes page in the Notion DB
   Create individual task pages in the Tasks DB (linked to meeting)
   Handle rate limits (3 req/s), retries, and idempotency
   Return page IDs for tracking
"""

import asyncio
from datetime import date
from typing import Any, Optional

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from src.config import get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"

# Priority → Notion select color
PRIORITY_COLORS = {"high": "red", "medium": "yellow", "low": "blue"}


def _is_retryable_notion_error(exc: BaseException) -> bool:
    """Retry only transient Notion failures (timeouts, rate limits, server errors)."""
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code if exc.response is not None else None
        return status == 429 or (status is not None and status >= 500)
    return False


class NotionRateLimiter:
    """Token bucket: Notion allows ~3 req/s."""

    def __init__(self, rate: int = 3) -> None:
        self._semaphore = asyncio.Semaphore(rate)
        self._rate = rate

    async def __aenter__(self):
        await self._semaphore.acquire()
        return self

    async def __aexit__(self, *args):
        # Release after 1 second to enforce rate
        asyncio.get_event_loop().call_later(1.0, self._semaphore.release)


class NotionWriterAgent:

    def __init__(self) -> None:
        self._rate_limiter = NotionRateLimiter(settings.notion_rate_limit_per_second)

    def _get_headers(self, access_token: str) -> dict:
        token = access_token.strip() if access_token else ""
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        }

    #Public entry point
    async def write_meeting(
        self,
        formatted_output: dict[str, Any],
        notion_access_token: str,
        meetings_db_id: str,
        tasks_db_id: str,
        existing_page_id: Optional[str] = None,
    ) -> tuple[str, list[str]]:
        """
        Write meeting notes to Notion.
        Returns (page_id, list_of_task_page_ids).
        If existing_page_id provided → UPDATE (hybrid partial update).
        """
        is_partial = formatted_output.get("is_partial", False)

        if existing_page_id:
            page_id = await self._update_meeting_page(existing_page_id, formatted_output, notion_access_token, meetings_db_id)
        else:
            page_id = await self._create_meeting_page(formatted_output, notion_access_token, meetings_db_id)

        # Create task pages (only for final, not partial)
        task_ids = []
        if not is_partial and tasks_db_id:
            for task in formatted_output.get("action_items", []):
                try:
                    task_id = await self._create_task_page(task, page_id, formatted_output, notion_access_token, tasks_db_id)
                    task_ids.append(task_id)
                except Exception as e:
                    logger.warning("notion.task_create_failed", error=str(e), task=task.get("description", ""))

        return page_id, task_ids

    #Meeting page create / update
    async def _create_meeting_page(self, data: dict, token: str, db_id: str) -> str:
        is_partial = data.get("is_partial", False)
        title = data.get("title", "Meeting Notes")
        if is_partial:
            title = f"🔴 LIVE: {title}"

        properties = self._build_meeting_properties(data, title)
        
        # Fetch the database schema and filter/adapt properties so any custom title
        # column name (e.g. "Title", "Meeting") or mismatched column types don't 400.
        try:
            db_info = await self._api_get(f"/databases/{db_id}", token)
            properties = _align_properties_to_schema(properties, db_info.get("properties", {}), title)
        except Exception as e:
            logger.warning("notion.schema_fetch_failed", error=str(e), db_id=db_id)
            properties = {"Name": properties.get("Name", {"title": [{"text": {"content": title[:2000]}}]})}

        children = self._build_meeting_body(data)

        payload = {
            "parent": {"database_id": db_id},
            "properties": properties,
            "children": children,
        }

        resp = await self._api_post("/pages", payload, token)
        page_id = resp["id"]
        logger.info("notion.page_created", page_id=page_id, title=title)
        return page_id

    async def _update_meeting_page(self, page_id: str, data: dict, token: str, db_id: str) -> str:
        """Update existing page properties and replace body blocks."""
        title = data.get("title", "Meeting Notes")
        properties = self._build_meeting_properties(data, title)

        # Update properties
        await self._api_patch(f"/pages/{page_id}", {"properties": properties}, token)

        # Replace all content blocks
        await self._clear_page_blocks(page_id, token)
        children = self._build_meeting_body(data)

        # Append in batches of 100 (Notion API limit)
        for i in range(0, len(children), 100):
            batch = children[i:i + 100]
            await self._api_patch(
                f"/blocks/{page_id}/children",
                {"children": batch},
                token
            )

        logger.info("notion.page_updated", page_id=page_id, title=title)
        return page_id

    async def _clear_page_blocks(self, page_id: str, token: str) -> None:
        """Delete all child blocks from a page."""
        blocks_resp = await self._api_get(f"/blocks/{page_id}/children", token)
        block_ids = [b["id"] for b in blocks_resp.get("results", [])]
        for bid in block_ids:
            try:
                await self._api_delete(f"/blocks/{bid}", token)
            except Exception:
                pass

    #Task page
    async def _create_task_page(
        self,
        task: dict,
        meeting_page_id: str,
        meeting_data: dict,
        token: str,
        db_id: str,
    ) -> str:
        properties: dict[str, Any] = {
            "Name": {
                "title": [{"text": {"content": task.get("description", "Untitled task")[:2000]}}]
            },
            "Status": {
                "select": {"name": "Not started"}
            },
            "Priority": {
                "select": {
                    "name": task.get("priority", "medium").capitalize(),
                    "color": PRIORITY_COLORS.get(task.get("priority", "medium"), "yellow"),
                }
            },
            "Meeting": {
                "relation": [{"id": meeting_page_id}]
            },
        }

        # Owner
        if task.get("owner"):
            properties["Owner"] = {
                "rich_text": [{"text": {"content": task["owner"]}}]
            }

        # Deadline — try to parse as date
        if task.get("deadline"):
            parsed_date = _try_parse_date(task["deadline"])
            if parsed_date:
                properties["Due date"] = {"date": {"start": parsed_date}}
            else:
                properties["Deadline (text)"] = {
                    "rich_text": [{"text": {"content": task["deadline"]}}]
                }

        children = []
        if task.get("context"):
            children = [
                _heading_block("Context"),
                _quote_block(task["context"]),
            ]

        # Align task properties (including custom title column name & types) against DB schema
        task_title = task.get("description", "Untitled task")[:2000]
        try:
            db_info = await self._api_get(f"/databases/{db_id}", token)
            properties = _align_properties_to_schema(properties, db_info.get("properties", {}), task_title)
        except Exception as e:
            logger.warning("notion.task_schema_fetch_failed", error=str(e))
            properties = {"Name": properties["Name"]}

        payload = {
            "parent": {"database_id": db_id},
            "properties": properties,
        }
        if children:
            payload["children"] = children

        resp = await self._api_post("/pages", payload, token)
        return resp["id"]

    #Notion block builders
    def _build_meeting_properties(self, data: dict, title: str) -> dict:
        props: dict[str, Any] = {
            "Name": {
                "title": [{"text": {"content": title[:2000]}}]
            },
        }

        date_value = data.get("date")
        if date_value:
            parsed_date = _try_parse_date(str(date_value))
            if parsed_date:
                props["Date"] = {"date": {"start": parsed_date}}

        source_name = _normalize_source_name(data.get("source"))
        if source_name:
            props["Source"] = {
                "select": {"name": source_name}
            }

        if data.get("host"):
            props["Host"] = {
                "rich_text": [{"text": {"content": data["host"]}}]
            }

        if data.get("duration_minutes"):
            props["Duration (min)"] = {
                "number": round(float(data.get("duration_minutes", 0)))
            }

        if data.get("key_topics"):
            props["Topics"] = {
                "multi_select": [{"name": t[:100]} for t in data["key_topics"][:5]]
            }

        if data.get("sentiment"):
            props["Sentiment"] = {
                "select": {"name": data["sentiment"].capitalize()}
            }

        props["Follow-up required"] = {
            "checkbox": bool(data.get("follow_up_required", False))
        }

        return props

    def _build_meeting_body(self, data: dict) -> list[dict]:
        blocks = []

        # TL;DR callout
        if data.get("tldr"):
            blocks.append({
                "object": "block",
                "type": "callout",
                "callout": {
                    "rich_text": [{"type": "text", "text": {"content": data["tldr"]}}],
                    "icon": {"emoji": "💡"},
                    "color": "blue_background",
                },
            })

        # Participants
        if data.get("participants"):
            blocks.append(_heading_block("Attendees"))
            participants_text = " · ".join(data["participants"])
            blocks.append(_paragraph_block(participants_text))

        if data.get("transcript_language"):
            blocks.append(_heading_block("Transcript Language"))
            blocks.append(_paragraph_block(str(data["transcript_language"])))

        # Summary
        if data.get("full_summary"):
            blocks.append(_heading_block("Summary"))
            # Split long summaries into multiple paragraphs
            for para in data["full_summary"].split("\n\n"):
                if para.strip():
                    blocks.append(_paragraph_block(para.strip()))

        # Decisions
        if data.get("decisions"):
            blocks.append(_heading_block("Key Decisions"))
            for dec in data["decisions"]:
                decision_text = dec.get("description", "")
                if dec.get("made_by"):
                    decision_text += f" *(by {dec['made_by']})*"
                blocks.append(_bullet_block(decision_text))
                if dec.get("rationale"):
                    blocks.append(_paragraph_block(f"  → {dec['rationale']}"))

        # Action items
        if data.get("action_items"):
            blocks.append(_heading_block("Action Items"))
            for task in data["action_items"]:
                desc = task.get("description", "")
                owner = f" — **{task['owner']}**" if task.get("owner") else ""
                deadline = f" (by {task['deadline']})" if task.get("deadline") else ""
                priority_emoji = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(
                    task.get("priority", "medium"), "⚪"
                )
                blocks.append({
                    "object": "block",
                    "type": "to_do",
                    "to_do": {
                        "rich_text": [
                            {"type": "text", "text": {"content": f"{priority_emoji} {desc}{owner}{deadline}"}}
                        ],
                        "checked": False,
                    },
                })

        transcript_text = (data.get("raw_transcript") or "").strip()
        if transcript_text:
            blocks.append(_heading_block("Transcript"))
            max_chars = 30000
            if len(transcript_text) > max_chars:
                transcript_text = transcript_text[:max_chars] + "\n\n[Transcript truncated for Notion size limits]"

            for chunk in _chunk_text_for_notion(transcript_text):
                blocks.append(_paragraph_block(chunk))

        # Draft watermark for partial pages
        if data.get("is_partial"):
            blocks.append({
                "object": "block",
                "type": "callout",
                "callout": {
                    "rich_text": [{"type": "text", "text": {"content": "🔴 This is a live draft — updating as the meeting progresses. Final version will replace this content."}}],
                    "icon": {"emoji": "⏳"},
                    "color": "red_background",
                },
            })

        # Meeting ID footer
        if data.get("meeting_id"):
            blocks.append({
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [
                        {
                            "type": "text",
                            "text": {"content": f"Meeting ID: {data['meeting_id']}"},
                            "annotations": {"color": "gray"},
                        }
                    ]
                },
            })

        return blocks

    #HTTP helpers with rate limiting + retry
    @retry(
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=2, min=2, max=60),
        retry=retry_if_exception(_is_retryable_notion_error),
    )
    async def _api_post(self, path: str, body: dict, token: str) -> dict:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                headers = self._get_headers(token)
                resp = await client.post(
                    f"{NOTION_API_BASE}{path}",
                    json=body,
                    headers=headers,
                )
                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", "5"))
                    logger.warning("notion.rate_limited", retry_after=retry_after)
                    await asyncio.sleep(retry_after)
                    resp.raise_for_status()
                if resp.status_code >= 400:
                    logger.error(
                        "notion.api_post_failed",
                        path=path,
                        status_code=resp.status_code,
                        response_text=resp.text[:2000],
                        using_custom_token=bool(token and token != settings.notion_api_key)
                    )
                resp.raise_for_status()
                return resp.json()

    @retry(
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=2, min=2, max=60),
        retry=retry_if_exception(_is_retryable_notion_error),
    )
    async def _api_patch(self, path: str, body: dict, token: str) -> dict:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.patch(
                    f"{NOTION_API_BASE}{path}",
                    json=body,
                    headers=self._get_headers(token),
                )
                if resp.status_code >= 400:
                    logger.error(
                        "notion.api_patch_failed",
                        path=path,
                        status_code=resp.status_code,
                        response_text=resp.text[:2000],
                    )
                resp.raise_for_status()
                return resp.json()

    async def _api_get(self, path: str, token: str) -> dict:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{NOTION_API_BASE}{path}",
                    headers=self._get_headers(token),
                )
                resp.raise_for_status()
                return resp.json()

    async def _api_delete(self, path: str, token: str) -> None:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.delete(
                    f"{NOTION_API_BASE}{path}",
                    headers=self._get_headers(token),
                )
                resp.raise_for_status()


#Block factories

def _heading_block(text: str, level: int = 2) -> dict:
    block_type = f"heading_{level}"
    return {
        "object": "block",
        "type": block_type,
        block_type: {
            "rich_text": [{"type": "text", "text": {"content": text}}]
        },
    }


def _paragraph_block(text: str) -> dict:
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {
            "rich_text": [{"type": "text", "text": {"content": text[:2000]}}]
        },
    }


def _bullet_block(text: str) -> dict:
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {
            "rich_text": [{"type": "text", "text": {"content": text[:2000]}}]
        },
    }


def _quote_block(text: str) -> dict:
    return {
        "object": "block",
        "type": "quote",
        "quote": {
            "rich_text": [{"type": "text", "text": {"content": text[:2000]}}]
        },
    }


def _chunk_text_for_notion(text: str, max_len: int = 1800) -> list[str]:
    """Split large transcript text into paragraph-safe chunks for Notion limits."""
    normalized = text.replace("\r\n", "\n")
    parts: list[str] = []
    current = ""

    for line in normalized.split("\n"):
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) <= max_len:
            current = candidate
            continue

        if current:
            parts.append(current)
        while len(line) > max_len:
            parts.append(line[:max_len])
            line = line[max_len:]
        current = line

    if current:
        parts.append(current)

    return parts


def _align_properties_to_schema(
    properties: dict[str, Any],
    schema: dict[str, Any],
    fallback_title: str,
) -> dict[str, Any]:
    """
    Match outgoing Notion page properties to the target database schema:
    - Always map the title payload to the DB's real title property name
      (not hardcoded "Name", since Notion DBs may name it "Title", "Meeting", etc.).
    - Drop optional properties that don't exist or whose Notion type differs.
    """
    if not schema:
        return {"Name": properties.get("Name", {"title": [{"text": {"content": fallback_title[:2000]}}]}) }

    title_prop_name = next(
        (name for name, meta in schema.items() if isinstance(meta, dict) and meta.get("type") == "title"),
        "Name",
    )
    title_value = properties.get("Name") or {
        "title": [{"text": {"content": fallback_title[:2000]}}]
    }

    aligned: dict[str, Any] = {title_prop_name: title_value}
    for prop_name, prop_val in properties.items():
        if prop_name == "Name" or prop_name == title_prop_name:
            continue
        meta = schema.get(prop_name)
        if not isinstance(meta, dict):
            continue
        expected_type = meta.get("type")
        if expected_type and expected_type in prop_val:
            aligned[prop_name] = prop_val

    return aligned


#Date parser
def _try_parse_date(text: str) -> Optional[str]:
    """Try to convert natural language or ISO date to YYYY-MM-DD."""
    import re
    from datetime import datetime, timedelta

    text_lower = text.lower().strip()

    # Already ISO format
    if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        return text

    today = date.today()

    if "today" in text_lower:
        return today.isoformat()
    if "tomorrow" in text_lower:
        return (today + timedelta(days=1)).isoformat()
    if "next week" in text_lower:
        return (today + timedelta(days=7)).isoformat()
    if "end of week" in text_lower or "friday" in text_lower:
        days_ahead = 4 - today.weekday()  # Friday
        if days_ahead < 0:
            days_ahead += 7
        return (today + timedelta(days=days_ahead)).isoformat()
    if "end of month" in text_lower:
        import calendar
        last_day = calendar.monthrange(today.year, today.month)[1]
        return date(today.year, today.month, last_day).isoformat()

    # Try common date formats
    for fmt in ("%B %d", "%b %d", "%m/%d", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            parsed = datetime.strptime(text, fmt)
            if parsed.year == 1900:
                parsed = parsed.replace(year=today.year)
            return parsed.date().isoformat()
        except ValueError:
            continue

    return None   # Can't parse — will be stored as text


def _normalize_source_name(source: Any) -> Optional[str]:
    """Map source enums/strings to known Notion select options."""
    if source is None:
        return None

    raw = source.value if hasattr(source, "value") else str(source)
    key = raw.strip().lower()
    mapping = {
        "zoom": "Zoom",
        "google_meet": "Google Meet",
        "google meet": "Google Meet",
        "teams": "Teams",
        "manual": "Manual",
    }
    if key in mapping:
        return mapping[key]

    # Handle enum string reprs like "MeetingSource.GOOGLE_MEET".
    if "." in key:
        suffix = key.split(".")[-1]
        if suffix in mapping:
            return mapping[suffix]

    normalized = raw.replace("_", " ").strip().title()
    return normalized[:100] if normalized else None