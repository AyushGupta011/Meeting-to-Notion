"""
Full end-to-end test with a realistic sample meeting transcript.
Tests each agent independently, then tests the full LangGraph pipeline.

Run: pytest tests/test_pipeline.py -v
"""

import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

#Sample meeting transcript (realistic sprint planning)

SAMPLE_TRANSCRIPT = """
[Alice Chen]
Good morning everyone! Let's get started with our Q4 sprint planning. 
We have a lot to cover today. I see we have the full team here.

[Bob Sharma]
Morning Alice. Before we dive in, I want to flag that the payment service
has been having intermittent failures since yesterday's deploy. 
Should we address that first?

[Alice Chen]
Yes, let's address that immediately. Bob, can you own the investigation 
and have a root cause analysis ready by tomorrow EOD?

[Bob Sharma]
Sure, I'll handle that. I'll also roll back the deploy if I can't 
identify the issue within 2 hours.

[Carol Okafor]
I looked at the logs this morning. Looks like it's a race condition 
in the payment processor. I can pair with Bob on this if that helps.

[Alice Chen]
Great, Carol and Bob, please pair on the payment service fix. 
We need this resolved before the weekend — let's say Friday noon.

[Bob Sharma]
Agreed.

[Carol Okafor]
Works for me.

[Alice Chen]
OK, let's move to sprint planning. We have four major items this sprint.
First — the new user onboarding flow. David, you were leading this?

[David Park]
Yes. The design is finalized. I'll need frontend help for the 
implementation. Estimated at 8 story points. I'd like to have 
the first version demo-ready by November 15th.

[Alice Chen]
Let's lock that in. David owns user onboarding, demo by November 15th.

[David Park]
One thing — I'll need the marketing copy from Sarah's team. 
Sarah, can you have that ready by next Monday?

[Sarah Mills]
I'll check with my team but yes, I think we can do next Monday. 
I'll confirm by end of today.

[Alice Chen]
Perfect. Sarah to confirm copy timeline by EOD today.
Second item — API rate limiting. We decided in last quarter's review 
that we're moving to token bucket algorithm. 
Bob, is that still the plan?

[Bob Sharma]
Yes, we're going with token bucket. I started the implementation last week.
It should be done by end of this sprint — November 22nd.

[Alice Chen]
Approved. Bob owns API rate limiting, target November 22nd.
Third — we need to upgrade our PostgreSQL version from 13 to 16. 
This is a compliance requirement, not optional. 
Carol, can you take this?

[Carol Okafor]
Yes, I'll own the database upgrade. It's a bit risky so I want to 
do it in staging first, validate for a week, then production. 
Realistically November 30th for production.

[Alice Chen]
That timeline works. We decided: PostgreSQL upgrade is mandatory, 
Carol owns it, staging this week, production by November 30th.

[David Park]
Should we schedule a maintenance window for the production upgrade?

[Carol Okafor]
Good point. I'll coordinate with Alice on that. Let's tentatively 
block the first weekend of December.

[Alice Chen]
Agreed. I'll send a calendar invite for maintenance window after this call.
Last item — mobile app performance. We got user complaints about 
slow load times on Android. David, any initial thoughts?

[David Park]
I profiled it yesterday. The main culprit is the image loading — 
we're not lazy loading and we're sending unoptimized images.
I estimate two sprint to fix properly, but I can do a quick fix 
in this sprint — compress images on upload. Should reduce load 
time by about 40 percent.

[Alice Chen]
Let's approve the quick fix for this sprint. 
David, image compression by end of sprint. Full optimization in the next sprint.

[David Park]
Got it.

[Alice Chen]
Any blockers or anything else before we wrap up?

[Bob Sharma]
One question — are we doing a mid-sprint check-in on Wednesday?

[Alice Chen]
Yes, let's do a 30 minute sync on Wednesday at 2 PM. 
I'll send the invite now.

[Carol Okafor]
Also, can we get access to the new monitoring dashboard? 
I've been asking for two weeks and still don't have it.

[Alice Chen]
Sorry about that, Carol. I'll follow up with DevOps today and make sure 
you have access by tomorrow morning.

[Alice Chen]
OK team, great session. To summarize: Bob and Carol are handling the 
payment service issue by Friday. Sprint goals are clear. 
Everyone knows their deliverables. Let's ship a great Q4!
"""


SAMPLE_PARTICIPANTS = [
    {"id": "alice", "name": "Alice Chen", "email": "alice@company.com", "role": "host"},
    {"id": "bob", "name": "Bob Sharma", "email": "bob@company.com"},
    {"id": "carol", "name": "Carol Okafor", "email": "carol@company.com"},
    {"id": "david", "name": "David Park", "email": "david@company.com"},
    {"id": "sarah", "name": "Sarah Mills", "email": "sarah@company.com"},
]


#Fixtures

@pytest.fixture
def sample_state():
    from src.models import (
        MeetingSource, MeetingState, MeetingStatus,
        Participant, ProcessingMode
    )
    from datetime import datetime

    return MeetingState(
        meeting_id="test_sprint_001",
        source=MeetingSource.ZOOM,
        processing_mode=ProcessingMode.HYBRID,
        title="Q4 Sprint Planning",
        host="Alice Chen",
        host_email="alice@company.com",
        participants=[Participant(**p) for p in SAMPLE_PARTICIPANTS],
        start_time=datetime(2024, 11, 1, 10, 0, 0),
        end_time=datetime(2024, 11, 1, 11, 0, 0),
        duration_minutes=60.0,
        raw_transcript=SAMPLE_TRANSCRIPT,
        transcript_chunks=[],
        live_chunks_buffer=[],
        status=MeetingStatus.PROCESSING,
        errors=[],
        retry_count=0,
        is_partial=False,
        action_items=[],
        decisions=[],
        notion_task_ids=[],
        recurring_owners={},
    )


#Test: Summarization agent

@pytest.mark.asyncio
async def test_summarization_agent(sample_state):
    """Test that summarization agent returns valid MeetingSummary."""
    from src.agents.extraction_agents import summarization_agent

    result = await summarization_agent(sample_state)

    assert "summary" in result
    summary = result["summary"]
    assert summary is not None
    assert len(summary.tldr) > 20
    assert len(summary.full_summary) > 100
    assert len(summary.key_topics) >= 2
    assert summary.sentiment in ("positive", "neutral", "negative")

    print(f"\n✅ TL;DR: {summary.tldr}")
    print(f"📋 Topics: {summary.key_topics}")
    print(f"🎭 Sentiment: {summary.sentiment}")


#Test: Task extraction agent

@pytest.mark.asyncio
async def test_task_extraction_agent(sample_state):
    """Test task extraction finds key action items with owners."""
    from src.agents.extraction_agents import task_extraction_agent

    result = await task_extraction_agent(sample_state)

    assert "action_items" in result
    items = result["action_items"]
    assert len(items) >= 3, f"Expected at least 3 tasks, got {len(items)}"

    # Check owners are detected
    owners = [t.owner for t in items if t.owner]
    assert len(owners) >= 2, "Expected at least 2 tasks with identified owners"

    print(f"\n✅ Found {len(items)} action items:")
    for item in items:
        print(f"  → [{item.priority.upper()}] {item.description}")
        print(f"     Owner: {item.owner or 'Unknown'} | Deadline: {item.deadline or 'No deadline'}")


#Test: Decision extraction agent

@pytest.mark.asyncio
async def test_decision_agent(sample_state):
    """Test decision extraction finds key decisions."""
    from src.agents.extraction_agents import decision_agent

    result = await decision_agent(sample_state)

    assert "decisions" in result
    decisions = result["decisions"]
    assert len(decisions) >= 2, f"Expected at least 2 decisions, got {len(decisions)}"

    print(f"\n✅ Found {len(decisions)} decisions:")
    for dec in decisions:
        print(f"  ✓ {dec.description}")
        if dec.made_by:
            print(f"    By: {dec.made_by}")


#Test: Formatter agent

@pytest.mark.asyncio
async def test_formatter_agent(sample_state):
    """Test formatter combines all extractions correctly."""
    from src.agents.extraction_agents import (
        decision_agent,
        formatter_agent,
        summarization_agent,
        task_extraction_agent,
    )
    from src.models import ActionItem, Decision, MeetingSummary

    # Run extractions first
    state = dict(sample_state)
    state.update(await summarization_agent(state))
    state.update(await task_extraction_agent(state))
    state.update(await decision_agent(state))

    result = await formatter_agent(state)

    assert "formatted_output" in result
    output = result["formatted_output"]

    assert output["title"] == "Q4 Sprint Planning"
    assert output["host"] == "Alice Chen"
    assert len(output["participants"]) == 5
    assert len(output["key_topics"]) > 0
    assert len(output["action_items"]) > 0
    assert len(output["decisions"]) > 0

    print(f"\n✅ Formatted output ready:")
    print(f"  Title: {output['title']}")
    print(f"  Topics: {output['key_topics']}")
    print(f"  Action items: {len(output['action_items'])}")
    print(f"  Decisions: {len(output['decisions'])}")

    return output


#Test: Notion output structure (mocked — no real API call)

@pytest.mark.asyncio
async def test_notion_output_structure(sample_state):
    """
    Test the Notion writer builds correct page structure.
    Mocks the actual HTTP call so no Notion API key needed.
    """
    from src.agents.extraction_agents import (
        decision_agent, formatter_agent,
        summarization_agent, task_extraction_agent
    )
    from src.notion.writer import NotionWriterAgent

    # Build state
    state = dict(sample_state)
    state.update(await summarization_agent(state))
    state.update(await task_extraction_agent(state))
    state.update(await decision_agent(state))
    state.update(await formatter_agent(state))

    formatted = state["formatted_output"]
    writer = NotionWriterAgent()

    # Test page property builder
    props = writer._build_meeting_properties(formatted, formatted["title"])
    assert "Name" in props
    assert "Date" in props

    # Test body block builder
    blocks = writer._build_meeting_body(formatted)
    assert len(blocks) > 3

    block_types = [b["type"] for b in blocks]
    print(f"\n✅ Notion page would have {len(blocks)} blocks: {set(block_types)}")

    # Show sample Notion structure
    print("\n📄 Sample Notion page structure:")
    print(f"  Title: {formatted['title']}")
    print(f"  Date: {formatted['date']}")
    print(f"  TL;DR: {formatted['tldr'][:80]}...")
    print(f"  Blocks: {len(blocks)} total")
    print("\n  Action items (→ Task DB):")
    for task in formatted["action_items"][:3]:
        print(f"    ☐ [{task['priority'].upper()}] {task['description']}")
        print(f"        Owner: {task.get('owner', 'TBD')} | Due: {task.get('deadline', 'TBD')}")


#Test: Full pipeline (mocked Redis + Notion)

@pytest.mark.asyncio
async def test_full_pipeline_mocked(sample_state):
    """Run full LangGraph pipeline with mocked Notion writes."""

    with patch("src.agents.memory_agent._get_index") as mock_index:
        # Mock Pinecone integrated-inference index
        mock_index.return_value = MagicMock(
            search=MagicMock(return_value={"result": {"hits": []}}),
            upsert_records=MagicMock(),
            delete=MagicMock(),
        )

        with patch("src.notion.writer.NotionWriterAgent._api_post") as mock_post, \
             patch("src.notion.writer.NotionWriterAgent._api_patch") as mock_patch:

            mock_post.return_value = {"id": "notion_page_mock_001"}
            mock_patch.return_value = {"id": "notion_page_mock_001"}

            from src.agents.orchestrator import run_meeting_pipeline

            final_state = await run_meeting_pipeline(sample_state)

            assert final_state.get("status") in ("completed", "failed")
            assert final_state.get("summary") is not None
            assert len(final_state.get("action_items") or []) > 0

            print(f"\n✅ Full pipeline complete!")
            print(f"  Status: {final_state.get('status')}")
            print(f"  Summary: {final_state['summary'].tldr[:80]}...")
            print(f"  Action items: {len(final_state.get('action_items', []))}")
            print(f"  Decisions: {len(final_state.get('decisions', []))}")
            print(f"  Notion page: {final_state.get('notion_page_id')}")
            if final_state.get("errors"):
                print(f"  ⚠️  Errors: {final_state['errors']}")


#Test: VTT parser

def test_vtt_parser():
    """Test Zoom VTT transcript parsing."""
    from src.transcription.pipeline import _parse_vtt

    sample_vtt = """WEBVTT

1
00:00:05.000 --> 00:00:10.500
Hello everyone, welcome to the meeting.

2
00:00:10.500 --> 00:00:18.000
Thanks for joining. Let's get started.

3
00:00:18.000 --> 00:00:25.500
Today we'll discuss the Q4 roadmap."""

    chunks = _parse_vtt(sample_vtt)
    assert len(chunks) == 3
    assert chunks[0].start_time == 5.0
    assert chunks[0].end_time == 10.5
    assert "Hello everyone" in chunks[0].text
    print(f"\n✅ VTT parser: {len(chunks)} chunks parsed correctly")


#Test: Date parser

def test_date_parser():
    """Test natural language date parsing for task deadlines."""
    from src.notion.writer import _try_parse_date
    from datetime import date

    assert _try_parse_date("2024-11-15") == "2024-11-15"
    assert _try_parse_date("today") == date.today().isoformat()

    friday = _try_parse_date("Friday")
    assert friday is not None

    assert _try_parse_date("next week") is not None
    assert _try_parse_date("random text blah") is None

    print(f"\n✅ Date parser working correctly")
    print(f"  'Friday' → {friday}")
    print(f"  'today' → {_try_parse_date('today')}")
    print(f"  'next week' → {_try_parse_date('next week')}")


#Expected Notion output (printed for reference)

def print_expected_notion_output():
    """Reference: what the Notion page should look like."""
    expected = """
╔══════════════════════════════════════════════════════════╗
║  Q4 Sprint Planning                                      ║
║  📅 2024-11-01  |  ⏱ 60 min  |  🟢 Zoom               ║
╠══════════════════════════════════════════════════════════╣
║  💡 TL;DR                                               ║
║  The team held their Q4 sprint planning, assigning       ║
║  ownership for four major initiatives while also          ║
║  immediately addressing a critical payment service        ║
║  outage discovered before the meeting began.             ║
╠══════════════════════════════════════════════════════════╣
║  👥 Attendees                                            ║
║  Alice Chen · Bob Sharma · Carol Okafor                  ║
║  David Park · Sarah Mills                                ║
╠══════════════════════════════════════════════════════════╣
║  📋 Summary                                              ║
║  The sprint planning session covered four deliverables:  ║
║  (1) User onboarding flow — David, demo Nov 15           ║
║  (2) API rate limiting — Bob, target Nov 22             ║
║  (3) PostgreSQL 13→16 upgrade — Carol, prod Nov 30      ║
║  (4) Android image compression — David, end of sprint   ║
║  Additionally a critical payment service issue was       ║
║  escalated for immediate resolution by Friday noon.      ║
╠══════════════════════════════════════════════════════════╣
║  ✅ Key Decisions                                        ║
║  • Token bucket algorithm adopted for API rate limiting  ║
║  • PostgreSQL upgrade is mandatory (compliance req.)     ║
║  • Android quick fix: image compression this sprint      ║
║  • Full Android optimization deferred to next sprint     ║
╠══════════════════════════════════════════════════════════╣
║  ☐ Action Items (→ Tasks DB)                            ║
║  🔴 Bob: Root cause analysis — payment service  [EOD]   ║
║  🔴 Carol+Bob: Fix payment race condition  [Fri noon]   ║
║  🟡 David: User onboarding demo  [Nov 15]               ║
║  🟡 Sarah: Confirm marketing copy  [Mon EOD]            ║
║  🟡 Bob: API rate limiting complete  [Nov 22]           ║
║  🟡 Carol: PostgreSQL upgrade prod  [Nov 30]            ║
║  🟡 David: Android image compression  [Sprint end]      ║
║  🟢 Alice: Send maintenance window invite  [Today]      ║
║  🟢 Alice: Resolve Carol's monitoring dashboard access  ║
╚══════════════════════════════════════════════════════════╝
"""
    print(expected)


if __name__ == "__main__":
    print("═" * 60)
    print("EXPECTED NOTION OUTPUT:")
    print_expected_notion_output()
