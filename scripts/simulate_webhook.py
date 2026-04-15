
import argparse
import asyncio
import sys
from pathlib import Path

# Fix emoji printing on Windows (cp1252 → UTF-8)
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent))


SAMPLE_PRESETS = {
    "sprint_planning": {
        "title": "Q4 Sprint Planning — Engineering",
        "host_email": "alice@company.com",
        "participants": [
            {"name": "Alice Chen", "email": "alice@company.com"},
            {"name": "Bob Sharma", "email": "bob@company.com"},
            {"name": "Carol Okafor", "email": "carol@company.com"},
        ],
        "transcript": """
[Alice Chen]
Let's start the sprint planning. We need to finalize our Q4 commitments.

[Bob Sharma]
I've finished the auth service refactor. We decided last sprint to move to
JWT tokens, and that's now complete. Testing is done.

[Alice Chen]
Great. Bob, can you document the new auth flow by end of this week?

[Bob Sharma]
Sure, I'll have the docs ready by Friday.

[Alice Chen]
For this sprint, we need to build the analytics dashboard.
Carol, can you take the lead on that?

[Carol Okafor]
Yes, I'll own the analytics dashboard. I'm thinking a two-week build,
so target delivery is November 22nd.

[Alice Chen]
Perfect. We agreed: Carol owns analytics dashboard, delivers November 22nd.
One more thing — we need to decide on our monitoring tool.
We've been evaluating Datadog vs Grafana.

[Carol Okafor]
I prefer Datadog. Better alerting and we already have a contract.

[Bob Sharma]
Agreed. Datadog makes sense.

[Alice Chen]
Decision made: we're going with Datadog for monitoring.
Bob, can you set up the initial dashboards by next Monday?

[Bob Sharma]
Done, I'll have basic infra dashboards by Monday.

[Alice Chen]
Great session everyone. Summary: Bob docs by Friday, Carol's dashboard 
by Nov 22, Bob's Datadog setup by Monday. We go with Datadog.
""",
    },
    "product_review": {
        "title": "Product Review — Mobile App v2.0",
        "host_email": "pm@company.com",
        "participants": [
            {"name": "Sarah Lee", "email": "sarah@company.com"},
            {"name": "Mike Jones", "email": "mike@company.com"},
        ],
        "transcript": """
[Sarah Lee]
Let's review the mobile app v2.0 status. Mike, where are we?

[Mike Jones]
The core features are done. Push notifications are working.
We decided to drop the AR feature from v2.0 — too much scope.
I'll close those tickets today.

[Sarah Lee]
Agreed, AR is deferred to v3.0. Mike, please update the roadmap
to reflect this decision. Can you have that done by tomorrow?

[Mike Jones]
Yes, I'll update the roadmap by tomorrow noon.

[Sarah Lee]
We also need to schedule the beta release. I'm thinking November 10th.

[Mike Jones]
That works for engineering. QA needs 3 days, so we need to freeze 
code by November 7th.

[Sarah Lee]
Decided: code freeze November 7th, beta release November 10th.
Mike owns the code freeze process.
""",
    },
}


async def run_simulation(
    preset_name: str | None = None,
    transcript_file: str | None = None,
    dry_run: bool = False,
) -> None:
    from src.utils.logger import setup_logging
    setup_logging()

    from src.utils.logger import get_logger
    logger = get_logger("simulator")

    # Build the meeting data
    if preset_name:
        if preset_name not in SAMPLE_PRESETS:
            print(f"❌ Unknown preset '{preset_name}'. Available: {list(SAMPLE_PRESETS.keys())}")
            sys.exit(1)
        data = SAMPLE_PRESETS[preset_name]
        transcript = data["transcript"]
    elif transcript_file:
        transcript = Path(transcript_file).read_text()
        data = {
            "title": f"Meeting from {transcript_file}",
            "host_email": "host@company.com",
            "participants": [],
        }
    else:
        print("❌ Provide --preset or --transcript")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"🎯 Simulating meeting: {data['title']}")
    print(f"{'='*60}")

    if dry_run:
        print("🔍 DRY RUN — running agents directly without Redis")
        await _dry_run(data, transcript)
    else:
        print("🚀 FULL RUN — pushing to Redis queue")
        await _full_run(data, transcript)


async def _dry_run(data: dict, transcript: str) -> None:
    """Run agents directly — no Redis, no Notion writes."""
    from datetime import datetime
    from src.models import (
        MeetingSource, MeetingState, MeetingStatus,
        Participant, ProcessingMode
    )
    from src.agents.extraction_agents import (
        summarization_agent, task_extraction_agent,
        decision_agent, formatter_agent
    )

    state: MeetingState = {
        "meeting_id": "sim_001",
        "source": MeetingSource.ZOOM,
        "processing_mode": ProcessingMode.HYBRID,
        "title": data["title"],
        "host": data.get("host_email", "").split("@")[0],
        "host_email": data.get("host_email", ""),
        "participants": [
            Participant(id=p["email"], name=p["name"], email=p["email"])
            for p in data.get("participants", [])
        ],
        "start_time": datetime.utcnow(),
        "duration_minutes": 45.0,
        "raw_transcript": transcript,
        "transcript_chunks": [],
        "live_chunks_buffer": [],
        "status": MeetingStatus.PROCESSING,
        "errors": [],
        "retry_count": 0,
        "is_partial": False,
        "action_items": [],
        "decisions": [],
        "notion_task_ids": [],
        "recurring_owners": {},
    }

    print("\n⚙️  Running agents...\n")

    # Run in parallel
    import asyncio
    summary_r, tasks_r, decisions_r = await asyncio.gather(
        summarization_agent(state),
        task_extraction_agent(state),
        decision_agent(state),
    )

    state.update(summary_r)
    state.update(tasks_r)
    state.update(decisions_r)
    fmt_r = await formatter_agent(state)
    state.update(fmt_r)

    output = state["formatted_output"]

    # Pretty print results
    print("=" * 60)
    print(f"📋 MEETING: {output['title']}")
    print(f"📅 Date: {output['date']}")
    print(f"👤 Host: {output['host']}")
    print(f"⏱  Duration: {output['duration_minutes']:.0f} min")
    print()
    print("💡 TL;DR:")
    print(f"   {output['tldr']}")
    print()
    print("📝 Key Topics:")
    for t in output["key_topics"]:
        print(f"   • {t}")
    print()
    print(f"✅ Key Decisions ({len(output['decisions'])}):")
    for d in output["decisions"]:
        by = f" — {d['made_by']}" if d.get("made_by") else ""
        print(f"   ✓ {d['description']}{by}")
    print()
    print(f"☐ Action Items ({len(output['action_items'])}):")
    priority_emoji = {"high": "🔴", "medium": "🟡", "low": "🟢"}
    for task in output["action_items"]:
        emoji = priority_emoji.get(task["priority"], "⚪")
        owner = f" → {task['owner']}" if task.get("owner") else ""
        deadline = f" [{task['deadline']}]" if task.get("deadline") else ""
        print(f"   {emoji} {task['description']}{owner}{deadline}")

    print()
    print("=" * 60)
    print("✅ Dry run complete. No data was written to Notion or Redis.")


async def _full_run(data: dict, transcript: str) -> None:
    """Save transcript to temp file and push event to Redis."""
    import tempfile
    from src.app_queue.redis_manager import get_redis
    from src.models import MeetingSource

    # Save transcript as fake audio path (pipeline will see it has no audio
    # but will use transcript from state if we pre-populate)
    tmp_dir = Path(tempfile.gettempdir()) / "meeting_recordings"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".txt",
        dir=str(tmp_dir),
        delete=False
    ) as f:
        f.write(transcript)
        transcript_path = f.name

    redis = await get_redis()
    meeting_id = f"sim_{__import__('uuid').uuid4().hex[:8]}"

    # Pre-populate transcript in a way the consumer can pick up
    # In real scenario, this comes from transcription of audio file
    await redis.publish_meeting_event(
        event_type="recording.completed",
        meeting_id=meeting_id,
        payload={
            "source": MeetingSource.ZOOM,
            "audio_file_path": None,   # no audio file
            "title": data["title"],
            "host_email": data.get("host_email", ""),
            "start_time": "2024-11-01T10:00:00Z",
            "duration": 2700,
            "_test_transcript": transcript,   # injected for testing
        },
    )

    print(f"\n✅ Event published to Redis")
    print(f"   Meeting ID: {meeting_id}")
    print(f"   Event: recording.completed")
    print(f"\n💡 Watch the app logs for pipeline progress.")
    print(f"   Check Notion in ~30 seconds for the output page.")


def main():
    parser = argparse.ArgumentParser(description="Simulate a meeting webhook event")
    parser.add_argument("--preset", choices=list(SAMPLE_PRESETS.keys()), help="Use a sample preset")
    parser.add_argument("--transcript", help="Path to a transcript text file")
    parser.add_argument("--dry-run", action="store_true", help="Run agents without Redis/Notion")
    args = parser.parse_args()

    asyncio.run(run_simulation(
        preset_name=args.preset,
        transcript_file=args.transcript,
        dry_run=args.dry_run,
    ))


if __name__ == "__main__":
    main()
