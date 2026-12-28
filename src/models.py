"""
All shared Pydantic models and the LangGraph MeetingState TypedDict.
These flow through every agent unchanged — only new keys are added.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from typing_extensions import TypedDict

from pydantic import BaseModel, Field


#Enums

class MeetingSource(str, Enum):
    ZOOM = "zoom"
    GOOGLE_MEET = "google_meet"
    TEAMS = "teams"
    MANUAL = "manual"


class ProcessingMode(str, Enum):
    REALTIME = "realtime"      # live chunks during meeting
    BATCH = "batch"            # full recording post-meeting
    HYBRID = "hybrid"          # streaming preview + batch final


class MeetingStatus(str, Enum):
    INGESTING = "ingesting"
    TRANSCRIBING = "transcribing"
    PROCESSING = "processing"
    WRITING_NOTION = "writing_notion"
    COMPLETED = "completed"
    FAILED = "failed"


#Meeting event models (from webhooks / ingestion)

class Participant(BaseModel):
    id: str
    name: str
    email: Optional[str] = None
    role: Optional[str] = None   # host / attendee


class TranscriptChunk(BaseModel):
    chunk_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    speaker: Optional[str] = None
    text: str
    start_time: float   # seconds from meeting start
    end_time: float
    confidence: float = 1.0
    is_final: bool = True


class MeetingEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    meeting_id: str
    source: MeetingSource
    event_type: str            # started / ended / recording_ready / chunk
    payload: dict[str, Any]
    received_at: datetime = Field(default_factory=datetime.utcnow)


#Extraction results

class ActionItem(BaseModel):
    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    description: str
    owner: Optional[str] = None
    owner_email: Optional[str] = None
    deadline: Optional[str] = None   # ISO date string or natural language
    priority: str = "medium"          # high / medium / low
    context: Optional[str] = None     # sentence where it was mentioned


class Decision(BaseModel):
    decision_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    description: str
    made_by: Optional[str] = None
    rationale: Optional[str] = None
    impact: Optional[str] = None


class MeetingSummary(BaseModel):
    tldr: str                          # 1-2 sentences
    full_summary: str                  # 150-300 words
    key_topics: list[str]
    sentiment: str = "neutral"         # positive / neutral / negative
    follow_up_required: bool = False


#LangGraph State — this dict travels through all agents

class MeetingState(TypedDict, total=False):
    #Input / identity
    meeting_id: str
    source: MeetingSource
    processing_mode: ProcessingMode
    client_credentials: Optional[dict[str, str]]
    title: Optional[str]
    template: Optional[str]
    host: Optional[str]
    host_email: Optional[str]
    participants: list[Participant]
    start_time: Optional[datetime]
    end_time: Optional[datetime]
    duration_minutes: Optional[float]

    #Raw data
    recording_url: Optional[str]        # Zoom cloud / Drive URL
    audio_file_path: Optional[str]      # local path after download
    assemblyai_audio_url: Optional[str] # durable pre-uploaded AssemblyAI URL
    gemini_file_uri: Optional[str]      # durable pre-uploaded Gemini Files API URI
    gemini_file_mime_type: Optional[str]
    raw_transcript: Optional[str]       # full flat text
    transcript_language: Optional[str]  # detected language code (hi/en/auto)
    transcript_chunks: list[TranscriptChunk]
    live_chunks_buffer: list[TranscriptChunk]   # streaming partial

    #Extraction results
    summary: Optional[MeetingSummary]
    action_items: list[ActionItem]
    decisions: list[Decision]
    formatted_output: Optional[dict[str, Any]]

    #Memory / context
    past_meeting_context: Optional[str]    # from vector DB
    recurring_owners: dict[str, str]       # name → email mapping

    #Notion output
    notion_page_id: Optional[str]
    notion_task_ids: list[str]

    #Control flow
    status: MeetingStatus
    errors: list[str]
    retry_count: int
    is_partial: bool          # True when processing live chunks mid-meeting


#Notion output schema
class NotionMeetingPage(BaseModel):
    title: str
    date: str
    source: str
    host: str
    participants: list[str]
    duration_minutes: float
    tldr: str
    full_summary: str
    key_topics: list[str]
    decisions: list[Decision]
    action_items: list[ActionItem]
    notion_db_id: str