#!/usr/bin/env python3
"""
scripts/setup_notion.py
One-time setup: creates the Meetings and Tasks databases in Notion
with all required properties.

Run once before first use:
  python scripts/setup_notion.py
"""

import asyncio
import sys
from pathlib import Path

# Fix Unicode on Windows (cp1252 → UTF-8)
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent))


async def create_meetings_database(parent_page_id: str, headers: dict, client) -> str:
    """Create the Meetings database with all properties."""
    import httpx

    payload = {
        "parent": {"page_id": parent_page_id},
        "title": [{"type": "text", "text": {"content": "Meeting Notes"}}],
        "properties": {
            "Name": {"title": {}},
            "Date": {"date": {}},
            "Source": {
                "select": {
                    "options": [
                        {"name": "Zoom", "color": "blue"},
                        {"name": "Google Meet", "color": "green"},
                        {"name": "Teams", "color": "purple"},
                        {"name": "Manual", "color": "gray"},
                    ]
                }
            },
            "Host": {"rich_text": {}},
            "Duration (min)": {"number": {"format": "number"}},
            "Topics": {"multi_select": {"options": []}},
            "Sentiment": {
                "select": {
                    "options": [
                        {"name": "Positive", "color": "green"},
                        {"name": "Neutral", "color": "gray"},
                        {"name": "Negative", "color": "red"},
                    ]
                }
            },
            "Follow-up required": {"checkbox": {}},
            "Notion page": {"url": {}},
        },
    }

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://api.notion.com/v1/databases",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        db_id = resp.json()["id"]
        print(f"✅ Meetings DB created: {db_id}")
        print(f"   Add to .env: NOTION_MEETINGS_DB_ID={db_id}")
        return db_id


async def create_tasks_database(parent_page_id: str, meetings_db_id: str, headers: dict) -> str:
    """Create the Tasks database linked to Meetings."""
    import httpx

    payload = {
        "parent": {"page_id": parent_page_id},
        "title": [{"type": "text", "text": {"content": "Action Items"}}],
        "properties": {
            "Name": {"title": {}},
            "Status": {
                "select": {
                    "options": [
                        {"name": "Not started", "color": "gray"},
                        {"name": "In progress", "color": "yellow"},
                        {"name": "Done", "color": "green"},
                        {"name": "Blocked", "color": "red"},
                    ]
                }
            },
            "Priority": {
                "select": {
                    "options": [
                        {"name": "High", "color": "red"},
                        {"name": "Medium", "color": "yellow"},
                        {"name": "Low", "color": "blue"},
                    ]
                }
            },
            "Owner": {"rich_text": {}},
            "Due date": {"date": {}},
            "Deadline (text)": {"rich_text": {}},
            "Meeting": {
                "relation": {
                    "database_id": meetings_db_id,
                    "single_property": {},
                }
            },
        },
    }

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://api.notion.com/v1/databases",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        db_id = resp.json()["id"]
        print(f"✅ Tasks DB created: {db_id}")
        print(f"   Add to .env: NOTION_TASKS_DB_ID={db_id}")
        return db_id


async def main():
    from src.config import get_settings
    settings = get_settings()

    headers = {
        "Authorization": f"Bearer {settings.notion_api_key}",
        "Content-Type": "application/json",
        "Notion-Version": "2022-06-28",
    }

    parent_page_id = input(
        "\nEnter the Notion page ID where databases should be created\n"
        "(Open a Notion page → Copy link → last part of URL): "
    ).strip()

    if not parent_page_id:
        print("❌ Page ID required")
        sys.exit(1)

    # Normalize ID (remove hyphens if copied from URL)
    parent_page_id = parent_page_id.replace("-", "")
    if len(parent_page_id) == 32:
        # Insert hyphens in standard UUID format
        parent_page_id = f"{parent_page_id[:8]}-{parent_page_id[8:12]}-{parent_page_id[12:16]}-{parent_page_id[16:20]}-{parent_page_id[20:]}"

    print(f"\n🔧 Creating Notion databases under page: {parent_page_id}\n")

    import httpx
    meetings_id = await create_meetings_database(parent_page_id, headers, httpx)
    tasks_id = await create_tasks_database(parent_page_id, meetings_id, headers)

    print(f"\n{'='*50}")
    print("✅ Setup complete! Add these to your .env:\n")
    print(f"NOTION_MEETINGS_DB_ID={meetings_id}")
    print(f"NOTION_TASKS_DB_ID={tasks_id}")
    print(f"{'='*50}")


if __name__ == "__main__":
    asyncio.run(main())
