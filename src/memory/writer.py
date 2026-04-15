"""

Notion Writer Agent.
Responsibilities:
  1. Create or update a Meeting Notes page in the Notion DB
  2. Create individual task pages in the Tasks DB (linked to meeting)
  3. Handle rate limits (3 req/s), retries, and idempotency
  4. Return page IDs for tracking
"""

import asyncio
from datetime import date
from typing import Any, Optional

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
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
        self._headers = {
            "Authorization": f"Bearer {settings.notion_api_key}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        }

    #Public entry point
    async def write_meeting(
        self,
        formatted_output: dict[str, Any],
        existing_page_id: Optional[str] = None,
    ) -> tuple[str, list[str]]:
        """
        Write meeting notes to Notion.
        Returns (page_id, list_of_task_page_ids).
        If existing_page_id provided → UPDATE (hybrid partial update).
        """
        is_partial = formatted_output.get("is_partial", False)

        if existing_page_id:
            page_id = await self._update_meeting_page(existing_page_id, formatted_output)
        else:
            page_id = await self._create_meeting_page(formatted_output)

        # Create task pages (only for final, not partial)
        task_ids = []
        if not is_partial:
            for task in formatted_output.get("action_items", []):
                try:
                    task_id = await self._create_task_page(task, page_id, formatted_output)
                    task_ids.append(task_id)
                except Exception as e:
                    logger.warning("notion.task_create_failed", error=str(e), task=task.get("description", ""))

        return page_id, task_ids

    #Meeting page create / update
    async def _create_meeting_page(self, data: dict) -> str:
        is_partial = data.get("is_partial", False)
        title = data.get("title", "Meeting Notes")
        if is_partial:
            title = f"🔴 LIVE: {title}"

        properties = self._build_meeting_properties(data, title)
        children = self._build_meeting_body(data)

        payload = {
            "parent": {"database_id": settings.notion_meetings_db_id},
            "properties": properties,
            "children": children,
        }

        resp = await self._api_post("/pages", payload)
        page_id = resp["id"]
        logger.info("notion.page_created", page_id=page_id, title=title)
        return page_id

    async def _update_meeting_page(self, page_id: str, data: dict) -> str:
        """Update existing page properties and replace body blocks."""
        title = data.get("title", "Meeting Notes")
        properties = self._build_meeting_properties(data, title)

        # Update properties
        await self._api_patch(f"/pages/{page_id}", {"properties": properties})

        # Replace all content blocks
        await self._clear_page_blocks(page_id)
        children = self._build_meeting_body(data)

        # Append in batches of 100 (Notion API limit)
        for i in range(0, len(children), 100):
            batch = children[i:i + 100]
            await self._api_patch(
                f"/blocks/{page_id}/children",
                {"children": batch},
            )

        logger.info("notion.page_updated", page_id=page_id, title=title)
        return page_id

    async def _clear_page_blocks(self, page_id: str) -> None:
        """Delete all child blocks from a page."""
        blocks_resp = await self._api_get(f"/blocks/{page_id}/children")
        block_ids = [b["id"] for b in blocks_resp.get("results", [])]
        for bid in block_ids:
            try:
                await self._api_delete(f"/blocks/{bid}")
            except Exception:
                pass

    #Task page
    async def _create_task_page(
        self,
        task: dict,
        meeting_page_id: str,
        meeting_data: dict,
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

        payload = {
            "parent": {"database_id": settings.notion_tasks_db_id},
            "properties": properties,
        }
        if children:
            payload["children"] = children

        resp = await self._api_post("/pages", payload)
        return resp["id"]

    #Notion block builders
    def _build_meeting_properties(self, data: dict, title: str) -> dict:
        props: dict[str, Any] = {
            "Name": {
                "title": [{"text": {"content": title[:2000]}}]
            },
        }

        if data.get("date"):
            props["Date"] = {"date": {"start": data["date"]}}

        if data.get("source"):
            props["Source"] = {
                "select": {"name": str(data["source"]).replace("_", " ").title()}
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
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TimeoutException)),
    )
    async def _api_post(self, path: str, body: dict) -> dict:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    f"{NOTION_API_BASE}{path}",
                    json=body,
                    headers=self._headers,
                )
                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", "5"))
                    logger.warning("notion.rate_limited", retry_after=retry_after)
                    await asyncio.sleep(retry_after)
                    resp.raise_for_status()
                resp.raise_for_status()
                return resp.json()

    @retry(
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=2, min=2, max=60),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TimeoutException)),
    )
    async def _api_patch(self, path: str, body: dict) -> dict:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.patch(
                    f"{NOTION_API_BASE}{path}",
                    json=body,
                    headers=self._headers,
                )
                resp.raise_for_status()
                return resp.json()

    async def _api_get(self, path: str) -> dict:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{NOTION_API_BASE}{path}",
                    headers=self._headers,
                )
                resp.raise_for_status()
                return resp.json()

    async def _api_delete(self, path: str) -> None:
        async with self._rate_limiter:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.delete(
                    f"{NOTION_API_BASE}{path}",
                    headers=self._headers,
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