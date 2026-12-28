"""
Four specialist agents:
 SummarizationAgent   — TL;DR + full summary + topics
 TaskExtractionAgent  — action items with owners + deadlines
 DecisionAgent        — key decisions made
 FormatterAgent       — structure into Notion-ready dict

Each agent is a plain async function that receives MeetingState
and returns a dict of updated keys. LangGraph merges these back.
"""

import asyncio
import json
import re
from typing import Any

from openai import AsyncOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import get_settings
from src.models import (
    ActionItem,
    Decision,
    MeetingState,
    MeetingSummary,
    MeetingStatus,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

# Shared async OpenAI-compatible clients (one per process)
_groq_client: AsyncOpenAI | None = None
_gemini_client: AsyncOpenAI | None = None
_llm_semaphore: asyncio.Semaphore | None = None


def _get_client() -> AsyncOpenAI:
    provider = settings.llm_provider.strip().lower()

    if provider == "groq":
        global _groq_client
        if _groq_client is None:
            if not settings.groq_api_key:
                raise ValueError("GROQ_API_KEY is required when LLM_PROVIDER=groq")
            _groq_client = AsyncOpenAI(
                api_key=settings.groq_api_key,
                base_url=settings.groq_base_url,
            )
        return _groq_client

    if provider == "gemini":
        global _gemini_client
        if _gemini_client is None:
            if not settings.gemini_api_key:
                raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")
            _gemini_client = AsyncOpenAI(
                api_key=settings.gemini_api_key,
                base_url=settings.gemini_base_url,
            )
        return _gemini_client

    raise ValueError("LLM_PROVIDER must be one of: groq, gemini")


def _get_semaphore() -> asyncio.Semaphore:
    global _llm_semaphore
    if _llm_semaphore is None:
        _llm_semaphore = asyncio.Semaphore(settings.llm_max_concurrent_calls)
    return _llm_semaphore


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=30))
async def _llm_call(system: str, user: str, max_tokens: int = 2048) -> str:
    """Rate-limited, retried LLM call."""
    async with _get_semaphore():
        client = _get_client()
        msg = await client.chat.completions.create(
            model=settings.llm_model,
            max_tokens=max_tokens,
            temperature=settings.llm_temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        content = msg.choices[0].message.content if msg.choices else None
        if not content:
            raise ValueError("Empty LLM response")
        return content


def _extract_json(text: str) -> Any:
    """Extract JSON from LLM response, handling markdown fences."""
    # Try direct parse first
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
    # Extract from ```json ... ``` block
    match = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if match:
        return json.loads(match.group(1).strip())
    # Last resort: find first { } block
    match = re.search(r"\{[\s\S]+\}", text)
    if match:
        return json.loads(match.group(0))
    raise ValueError(f"No valid JSON found in LLM response:\n{text[:300]}")



# Meeting Templates (selectable per upload or regeneration)

DEFAULT_TEMPLATE_ID = "general"

MEETING_TEMPLATES: dict[str, dict[str, str]] = {
    "general": {
        "id": "general",
        "label": "Executive Brief",
        "description": "Balanced TL;DR, outcomes, owners, and key decisions.",
        "summary_focus": (
            "Write a balanced executive summary covering main discussion points, "
            "concrete outcomes, risks, and clear next steps."
        ),
        "task_focus": "Extract clear action items with explicit owners and deadlines.",
        "decision_focus": "Capture strategic, operational, and project decisions agreed upon.",
    },
    "sales": {
        "id": "sales",
        "label": "Sales (BANT/MEDDIC)",
        "description": "Discovery signals, budget, authority, timeline, objections, and next steps.",
        "summary_focus": (
            "Structure full_summary around BANT/MEDDIC sales qualification: "
            "Pain Points & Metrics, Budget, Decision Maker/Authority, Buying Timeline, "
            "Objections/Competitors mentioned, and agreed Next Steps."
        ),
        "task_focus": (
            "Prioritize follow-up emails, proposals, pricing quotes, demos, security reviews, "
            "and champion/stakeholder introductions with firm dates."
        ),
        "decision_focus": (
            "Focus on go/no-go signals, pricing/tier agreements, pilot scope, "
            "stakeholder approvals, and timeline commitments."
        ),
    },
    "standup": {
        "id": "standup",
        "label": "Sprint Standup",
        "description": "Progress updates, blockers, dependencies, and today's commitments.",
        "summary_focus": (
            "Structure full_summary concisely by: Completed Work, In-Progress/Today's Plan, "
            "Blockers & Risks, and Cross-team Dependencies."
        ),
        "task_focus": (
            "Focus on unblocking tickets, code reviews, PR merges, bug fixes, and handoffs "
            "committed for the current sprint/day."
        ),
        "decision_focus": (
            "Capture scope cuts, ticket reprioritizations, release gating calls, "
            "and technical approach agreements."
        ),
    },
    "interview": {
        "id": "interview",
        "label": "User Interview",
        "description": "User pain points, verbatim insights, feature requests, and themes.",
        "summary_focus": (
            "Structure full_summary around: User Context/Workflow, Top Pain Points, "
            "Notable Quotes or Reactions, Feature Requests, and Opportunity Areas."
        ),
        "task_focus": (
            "Focus on product follow-ups, usability fixes, research synthesis tasks, "
            "beta invites, and scheduling additional interviews."
        ),
        "decision_focus": (
            "Capture validated/invalidated hypotheses, prioritized UX insights, "
            "and roadmap/prototype decisions triggered by feedback."
        ),
    },
    "lecture": {
        "id": "lecture",
        "label": "Lecture Outline",
        "description": "Core concepts, structured outline, definitions, and study takeaways.",
        "summary_focus": (
            "Structure full_summary as a clean study guide: Core Thesis, Key Concepts & "
            "Definitions, Examples/Case Studies Covered, and Main Takeaways."
        ),
        "task_focus": (
            "Focus on assignments, readings, exercises, review items, exam topics, "
            "and follow-up research questions mentioned."
        ),
        "decision_focus": (
            "Capture announced schedule changes, grading rules, topic scope, "
            "or key conceptual conclusions."
        ),
    },
}


def normalize_template_id(template_id: str | None) -> str:
    """Return a validated template ID, defaulting to 'general'."""
    key = str(template_id or "").strip().lower()
    return key if key in MEETING_TEMPLATES else DEFAULT_TEMPLATE_ID


def get_meeting_template(template_id: str | None) -> tuple[str, dict[str, str]]:
    """Return (template_id, template_config) for any input string."""
    tid = normalize_template_id(template_id)
    return tid, MEETING_TEMPLATES[tid]


def list_meeting_templates() -> list[dict[str, str]]:
    """Return public template metadata for UI dropdowns."""
    return [
        {
            "id": cfg["id"],
            "label": cfg["label"],
            "description": cfg["description"],
        }
        for cfg in MEETING_TEMPLATES.values()
    ]


_TRANSCRIPT_DIRECT_LIMIT = 12_000
_TRANSCRIPT_CHUNK_SIZE = 10_000
_TRANSCRIPT_MAX_CHUNKS = 12

_CHUNK_DIGEST_SYSTEM = """You condense one segment of a longer meeting or lecture transcript.
Preserve concrete facts, definitions, formulas, key concepts, decisions, and action items
(with owners/deadlines if mentioned). Keep the same dominant language as the input.
Return concise bullet points only — no preamble."""


def _split_transcript_chunks(text: str, chunk_size: int = _TRANSCRIPT_CHUNK_SIZE) -> list[str]:
    cleaned = str(text or "").strip()
    if len(cleaned) <= chunk_size:
        return [cleaned] if cleaned else []

    chunks: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length and len(chunks) < _TRANSCRIPT_MAX_CHUNKS:
        end = min(start + chunk_size, length)
        if end < length:
            split_at = cleaned.rfind("\n", start + chunk_size // 2, end)
            if split_at == -1:
                split_at = cleaned.rfind(" ", start + chunk_size // 2, end)
            if split_at != -1:
                end = split_at
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        start = end
    return chunks


async def condense_transcript_if_long(state: MeetingState) -> str:
    """
    If a transcript fits within the single-pass budget (<=12k chars), return it as-is.
    For long lectures/meetings (e.g. 1-3h One Shot videos), run a parallel map pass
    so topics, definitions, and tasks from later sections are not silently truncated.
    """
    transcript = str(state.get("raw_transcript") or "").strip()
    if len(transcript) <= _TRANSCRIPT_DIRECT_LIMIT:
        return transcript

    chunks = _split_transcript_chunks(transcript)
    if len(chunks) <= 1:
        return transcript

    template_id, template_cfg = get_meeting_template(state.get("template"))
    title = state.get("title", "Unknown")
    language_hint = state.get("transcript_language", "auto")

    logger.info(
        "agent.condense_transcript.start",
        meeting_id=state.get("meeting_id"),
        chars=len(transcript),
        chunks=len(chunks),
    )

    async def summarize_part(idx: int, chunk: str) -> str:
        user_prompt = (
            f"Title: {title}\n"
            f"Template: {template_cfg['label']} ({template_id})\n"
            f"Language hint: {language_hint}\n"
            f"Segment {idx + 1} of {len(chunks)}:\n\n{chunk}"
        )
        return await _llm_call(_CHUNK_DIGEST_SYSTEM, user_prompt, max_tokens=500)

    results = await asyncio.gather(
        *(summarize_part(i, c) for i, c in enumerate(chunks)),
        return_exceptions=True,
    )

    digests: list[str] = []
    for i, res in enumerate(results):
        if isinstance(res, Exception):
            logger.warning("agent.condense_transcript.chunk_failed", chunk=i + 1, error=str(res))
            digests.append(f"[Part {i + 1}]\n{chunks[i][:800]}")
        else:
            digests.append(f"[Part {i + 1}]\n{res.strip()}")

    combined = "\n\n".join(digests)
    logger.info(
        "agent.condense_transcript.done",
        meeting_id=state.get("meeting_id"),
        original_chars=len(transcript),
        condensed_chars=len(combined),
    )
    return combined


# 1. Summarization Agent


SUMMARIZATION_SYSTEM = """You are an expert meeting analyst. Your job is to create
clear, structured summaries from meeting transcripts.

Return ONLY valid JSON in this exact format:
{
  "tldr": "1-2 sentence executive summary",
  "full_summary": "150-300 word detailed summary covering what was discussed, outcomes, and next steps",
  "key_topics": ["topic1", "topic2", "topic3"],
  "sentiment": "positive|neutral|negative",
  "follow_up_required": true|false
}

Rules:
- Be specific and concrete — no vague statements
- tldr should be useful to someone who skipped the meeting
- key_topics should be 3-7 concise phrases
- sentiment reflects the overall meeting tone
- The transcript can be in any language (Hindi, English, mixed, etc.)
- Keep summary fields in the same dominant language as the transcript
"""


async def summarization_agent(state: MeetingState) -> dict:
    """Summarize the full meeting transcript."""
    transcript = state.get("raw_transcript", "")
    if not transcript:
        return {"errors": state.get("errors", []) + ["No transcript for summarization"]}

    past_context = state.get("past_meeting_context", "")
    context_section = (
        f"\n\nCONTEXT FROM PREVIOUS MEETINGS:\n{past_context}"
        if past_context else ""
    )

    template_id, template_cfg = get_meeting_template(state.get("template"))
    user_prompt = f"""Meeting title: {state.get('title', 'Unknown')}
Template: {template_cfg['label']} ({template_id})
Template instructions: {template_cfg['summary_focus']}
Host: {state.get('host', 'Unknown')}
Participants: {', '.join(p.name for p in (state.get('participants') or []))}
Duration: {state.get('duration_minutes', 0):.0f} minutes
Transcript language hint: {state.get('transcript_language', 'auto')}
{context_section}

TRANSCRIPT:
{transcript[:12000]}"""   # ~3K tokens budget for transcript

    logger.info("agent.summarization.start", meeting_id=state.get("meeting_id"))

    try:
        raw = await _llm_call(SUMMARIZATION_SYSTEM, user_prompt, max_tokens=1500)
        data = _extract_json(raw)
        summary = MeetingSummary(**data)
        logger.info(
            "agent.summarization.done",
            meeting_id=state.get("meeting_id"),
            topics=summary.key_topics,
        )
        return {"summary": summary}
    except Exception as e:
        logger.error("agent.summarization.failed", error=str(e))
        return {"errors": state.get("errors", []) + [f"Summarization failed: {e}"]}


# 2. Task Extraction Agent


TASK_EXTRACTION_SYSTEM = """You are an expert at extracting action items from meeting transcripts.
Identify every commitment, task, or follow-up that was assigned or volunteered.

Return ONLY valid JSON:
{
  "action_items": [
    {
      "description": "Clear, specific task description",
      "owner": "Person's full name or null if unclear",
      "owner_email": "email if mentioned or null",
      "deadline": "ISO date (YYYY-MM-DD) or natural language or null",
      "priority": "high|medium|low",
      "context": "The exact sentence or context where this was assigned"
    }
  ]
}

Rules:
- Only extract REAL commitments — not suggestions or hypotheticals
- Owner detection: look for "I will", "X will", "X can you", "assigned to X"
- Also detect non-English commitments (e.g., Hindi commitments like "main karunga", "kar denge", "aap kar lo")
- Deadline detection: look for "by Friday", "next week", "end of month", "EOD"
- Also detect non-English deadlines (e.g., Hindi: "kal", "agle hafte", "mahine ke end tak")
- Priority: "high" if urgent/blocking, "medium" default, "low" if nice-to-have
- Context: quote the relevant sentence from transcript for traceability
- If no action items, return {"action_items": []}
- Preserve the transcript language for description/context/owner fields where possible
"""


async def task_extraction_agent(state: MeetingState) -> dict:
    """Extract action items with owners and deadlines."""
    transcript = state.get("raw_transcript", "")
    if not transcript:
        return {"action_items": []}

    # Provide known owner → email mapping for smarter extraction
    recurring_owners = state.get("recurring_owners", {})
    owner_hint = (
        f"\nKnown participants and emails: {json.dumps(recurring_owners)}"
        if recurring_owners else ""
    )

    template_id, template_cfg = get_meeting_template(state.get("template"))
    user_prompt = f"""Meeting: {state.get('title', 'Unknown')}
Template: {template_cfg['label']} ({template_id})
Task focus: {template_cfg['task_focus']}
Date: {state.get('start_time', 'Unknown')}
Transcript language hint: {state.get('transcript_language', 'auto')}
{owner_hint}

TRANSCRIPT:
{transcript[:12000]}"""

    logger.info("agent.task_extraction.start", meeting_id=state.get("meeting_id"))

    try:
        raw = await _llm_call(TASK_EXTRACTION_SYSTEM, user_prompt, max_tokens=2000)
        data = _extract_json(raw)
        items = [ActionItem(**item) for item in data.get("action_items", [])]
        logger.info(
            "agent.task_extraction.done",
            meeting_id=state.get("meeting_id"),
            count=len(items),
        )
        return {"action_items": items}
    except Exception as e:
        logger.error("agent.task_extraction.failed", error=str(e))
        return {
            "action_items": [],
            "errors": state.get("errors", []) + [f"Task extraction failed: {e}"],
        }



# 3. Decision Extraction Agent

DECISION_SYSTEM = """You are an expert at identifying decisions made in meetings.
Extract every explicit or implicit decision: choices made, directions approved, approaches agreed upon.

Return ONLY valid JSON:
{
  "decisions": [
    {
      "description": "Clear statement of what was decided",
      "made_by": "Decision maker name or 'Group consensus' or null",
      "rationale": "Why this decision was made (if discussed)",
      "impact": "What this affects or enables"
    }
  ]
}

Rules:
- Only extract ACTUAL decisions — not discussions, debates, or hypotheticals
- Decisions markers: "we decided", "we'll go with", "agreed", "approved", "we're moving forward with"
- Also detect non-English decision markers (e.g., Hindi: "ye decide hua", "ispe agree hain", "final karte hain")
- made_by: who had final say or "Group consensus"
- If no decisions, return {"decisions": []}
- Preserve the dominant transcript language in decision text when possible
"""


async def decision_agent(state: MeetingState) -> dict:
    """Extract key decisions made during the meeting."""
    transcript = state.get("raw_transcript", "")
    if not transcript:
        return {"decisions": []}

    template_id, template_cfg = get_meeting_template(state.get("template"))
    user_prompt = f"""Meeting: {state.get('title', 'Unknown')}
Template: {template_cfg['label']} ({template_id})
Decision focus: {template_cfg['decision_focus']}
Transcript language hint: {state.get('transcript_language', 'auto')}
TRANSCRIPT:
{transcript[:12000]}"""

    logger.info("agent.decision.start", meeting_id=state.get("meeting_id"))

    try:
        raw = await _llm_call(DECISION_SYSTEM, user_prompt, max_tokens=1500)
        data = _extract_json(raw)
        decisions = [Decision(**d) for d in data.get("decisions", [])]
        logger.info(
            "agent.decision.done",
            meeting_id=state.get("meeting_id"),
            count=len(decisions),
        )
        return {"decisions": decisions}
    except Exception as e:
        logger.error("agent.decision.failed", error=str(e))
        return {
            "decisions": [],
            "errors": state.get("errors", []) + [f"Decision extraction failed: {e}"],
        }



# 4. Formatter Agent


async def formatter_agent(state: MeetingState) -> dict:
    """
    Combine all extractions into a final Notion-ready dict.
    No LLM call — pure data transformation.
    """
    summary: MeetingSummary | None = state.get("summary")
    action_items: list[ActionItem] = state.get("action_items") or []
    decisions: list[Decision] = state.get("decisions") or []
    participants = state.get("participants") or []

    start_time = state.get("start_time")
    if hasattr(start_time, "date"):
        date_value = start_time.date().isoformat()
    else:
        date_value = None

    source_value = state.get("source")
    if hasattr(source_value, "value"):
        source_value = source_value.value

    formatted = {
        "title": state.get("title") or "Meeting Notes",
        "date": date_value,
        "source": (source_value or "unknown"),
        "host": state.get("host", ""),
        "host_email": state.get("host_email", ""),
        "participants": [p.name for p in participants],
        "participant_emails": [p.email for p in participants if p.email],
        "duration_minutes": state.get("duration_minutes", 0),
        "tldr": summary.tldr if summary else "No summary available",
        "full_summary": summary.full_summary if summary else "",
        "key_topics": summary.key_topics if summary else [],
        "sentiment": summary.sentiment if summary else "neutral",
        "follow_up_required": summary.follow_up_required if summary else False,
        "decisions": [
            {
                "description": d.description,
                "made_by": d.made_by,
                "rationale": d.rationale,
                "impact": d.impact,
            }
            for d in decisions
        ],
        "action_items": [
            {
                "description": a.description,
                "owner": a.owner,
                "owner_email": a.owner_email,
                "deadline": a.deadline,
                "priority": a.priority,
                "context": a.context,
            }
            for a in action_items
        ],
        "meeting_id": state.get("meeting_id"),
        "template": normalize_template_id(state.get("template")),
        "transcript_language": state.get("transcript_language") or "unknown",
        "raw_transcript": state.get("raw_transcript") or "",
        "is_partial": state.get("is_partial", False),
    }

    logger.info(
        "agent.formatter.done",
        meeting_id=state.get("meeting_id"),
        action_items=len(action_items),
        decisions=len(decisions),
        topics=len(formatted["key_topics"]),
    )
    return {"formatted_output": formatted, "status": MeetingStatus.WRITING_NOTION}