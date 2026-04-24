# 🎙️ Live Meeting → Notion Agent

A production-grade AI agent system that captures live meeting data from **Zoom** and **Google Meet**, processes it through a **LangGraph multi-agent pipeline**, and automatically writes structured notes into **Notion**.

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     MEETING SOURCES                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │     ZOOM     │  │ GOOGLE MEET  │  │    MANUAL    │      │
│  │  Webhooks +  │  │ Drive poll + │  │   Upload     │      │
│  │  Cloud rec.  │  │  Transcript  │  │   API        │      │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘      │
└─────────┼─────────────────┼─────────────────┼───────────────┘
          │                 │                 │
          ▼                 ▼                 ▼
┌─────────────────────────────────────────────────────────────┐
│              FastAPI API Gateway (:8000)                     │
│    Webhook validation · Rate limiting · Event normalisation  │
└──────────────────────────┬──────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                 Redis Streams Queue                          │
│   meeting:events  ←──────────────────────────────────────   │
│   transcript:chunks ←────────────────────────────────────   │
└──────────────────────────┬──────────────────────────────────┘
                           │
          ┌────────────────┴────────────────┐
          │         HYBRID PIPELINE         │
          │                                 │
     LIVE PATH                        BATCH PATH
  (during meeting)               (after recording ready)
  Deepgram WebSocket             Whisper / AssemblyAI
  Partial summaries →            Full transcript →
  Draft Notion page              Final Notion page update
          │                                 │
          └────────────────┬────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│              LangGraph State Machine                         │
│                                                             │
│  memory_retrieval → owner_map → transcription               │
│                                      │                      │
│              ┌───────────────────────┤                      │
│              │       PARALLEL        │                      │
│        summarizer  task_extractor  decisions                 │
│              │                       │                      │
│              └───────────────────────┘                      │
│                           │                                 │
│                       formatter                              │
│                           │                                 │
│                     notion_writer                            │
│                           │                                 │
│                    memory_storage                            │
└──────────────────────────┬──────────────────────────────────┘
                           │
          ┌────────────────┴────────────────┐
          ▼                                 ▼
┌──────────────────┐             ┌──────────────────────┐
│  Notion          │             │  Storage              │
│  ┌────────────┐  │             │  ┌────────────────┐   │
│  │ Meeting DB │  │             │  │  PostgreSQL    │   │
│  │ Tasks DB   │  │             │  │  ChromaDB      │   │
│  └────────────┘  │             │  └────────────────┘   │
└──────────────────┘             └──────────────────────┘
```

---

## 📁 Project Structure

```
meeting-notion-agent/
├── src/
│   ├── main.py                    # FastAPI app + lifespan
│   ├── config.py                  # Settings from .env
│   ├── models.py                  # Pydantic models + MeetingState
│   ├── agents/
│   │   ├── orchestrator.py        # LangGraph state machine
│   │   ├── extraction_agents.py   # Summarizer, Tasks, Decisions, Formatter
│   │   └── memory_agent.py        # Cross-meeting memory (ChromaDB)
│   ├── ingestion/
│   │   ├── zoom_webhook.py        # Zoom webhook handler + HMAC validation
│   │   └── google_meet.py         # Drive poller + transcript extractor
│   ├── transcription/
│   │   └── pipeline.py            # Deepgram live + Whisper/AssemblyAI batch + merger
│   ├── queue/
│   │   ├── redis_manager.py       # Redis Streams wrapper
│   │   └── event_consumer.py      # Worker: reads queue → runs pipeline
│   ├── notion/
│   │   └── writer.py              # Notion API: create/update pages + tasks
│   ├── api/
│   │   └── streaming.py           # SSE real-time stream endpoint
│   └── db/
│       └── models.py              # PostgreSQL job tracking
├── tests/
│   └── test_pipeline.py           # Full test suite + sample transcript
├── scripts/
│   ├── simulate_webhook.py        # Local testing simulator
│   └── setup_notion.py            # One-time Notion DB setup
├── docker/
│   └── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

---

## 🚀 Quick Start

### 1. Clone and setup

```bash
git clone <repo>
cd meeting-notion-agent
cp .env.example .env
# Fill in your API keys in .env
```

### 2. Start infrastructure

```bash
docker-compose up -d redis postgres
```

### 3. Setup Notion databases (one-time)

```bash
python scripts/setup_notion.py
# Follow prompts → paste DB IDs back into .env
```

### 4. Run the app

```bash
# Development
uvicorn src.main:app --reload

# Or with Docker
docker-compose up app
```

### 5. Test locally (no real meeting needed)

```bash
# Dry run — agents only, no Redis/Notion
python scripts/simulate_webhook.py --preset sprint_planning --dry-run

# Full run — needs Redis running
python scripts/simulate_webhook.py --preset sprint_planning

# Or hit the test endpoint
curl -X POST "http://localhost:8000/api/test/simulate-zoom?event_type=recording.completed"
```

---

## 🔧 API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/webhooks/zoom` | Zoom webhook receiver |
| `POST` | `/api/upload` | Manual audio/video upload |
| `POST` | `/api/extension/upload` | Chrome extension upload (meeting tab recording) |
| `GET`  | `/api/status/{meeting_id}` | Check processing status |
| `GET`  | `/api/stream/{meeting_id}` | SSE live updates |
| `POST` | `/api/test/simulate-zoom` | Inject test event (dev only) |
| `GET`  | `/health` | Health check |

---

## 🧩 Chrome Extension (Google Meet / Zoom)

You can run this agent via the bundled Chrome extension in `chrome-extension/`.

High-level flow:

1. Extension captures tab stream in MV3 using `tabCapture.getMediaStreamId` + offscreen recording
2. Extension uploads recording to `POST /api/extension/upload`
3. Existing backend pipeline transcribes and writes notes/tasks to Notion

Quick setup:

1. Add optional auth key to `.env`:
   ```env
   EXTENSION_SHARED_SECRET=your_strong_random_secret
   ```
2. Run backend: `uvicorn src.main:app --reload`
3. Load unpacked extension from `chrome-extension/` in `chrome://extensions`
4. In extension settings, set API URL and shared key

Detailed steps: see `CHROME_EXTENSION.md`.

---

## 🔑 Zoom Setup

1. Go to Zoom App Marketplace → Create Server-to-Server OAuth app
2. Enable **Event Subscriptions** on your webhook URL: `https://yourdomain.com/webhooks/zoom`
3. Subscribe to events:
   - `meeting.started`
   - `meeting.ended`
   - `recording.completed`
   - `meeting.participant_joined`
4. Copy **Secret Token** → `ZOOM_WEBHOOK_SECRET_TOKEN` in `.env`
5. Enable **Cloud Recording** in Zoom account settings

---

## 🔑 Google Meet Setup

Google Meet has no official webhook API. Our workaround:

1. Create a **Google Cloud service account**
2. Share your "Meet Recordings" Google Drive folder with the service account email
3. Enable Google Drive API in Cloud Console
4. Download service account JSON → set `GOOGLE_SERVICE_ACCOUNT_JSON` path
5. The poller runs every 60 seconds checking for new `.mp4` files

For Workspace Enterprise: enable "Save captions to Drive" in Admin Console → transcripts appear as `.docx` files alongside recordings.

---

## 🧠 Agent Prompts

Each agent uses a specific system prompt optimized for its task:

- **Summarizer**: Extracts TL;DR + full summary + topics + sentiment
- **Task Extractor**: Finds commitments with owner + deadline detection
- **Decision Extractor**: Identifies explicit decisions and rationale
- **Formatter**: Pure data transformation — no LLM call, fast

---

## ⚡ Hybrid Mode Explained

```
Meeting starts (10:00 AM)
│
├─ Deepgram WebSocket connects → live transcript chunks flow in
│
├─ Every 2 min → partial_summary_node runs
│   → Draft Notion page created: "🔴 LIVE: Sprint Planning"
│   → Updates as meeting progresses
│
Meeting ends (11:00 AM)
│
├─ Zoom cloud recording processes (~5 min)
│
└─ recording.completed fires (11:05 AM)
    → Full batch transcription (AssemblyAI)
    → Merge: batch wins over live chunks
    → Full LangGraph pipeline: 3 agents parallel
    → Notion page UPDATED (not new page)
    → Tasks created in Tasks DB
    → Memory stored in ChromaDB
```

---

## 📈 Scaling to 10K meetings/day

- **Horizontal**: Run multiple `event_consumer` workers (each gets unique consumer name)
- **Redis Streams**: Built for fan-out — add workers without config change
- **LLM concurrency**: `LLM_MAX_CONCURRENT_CALLS` env var controls semaphore
- **Notion rate limit**: Token bucket (3 req/s) per worker — stay within API limits
- **Cost optimization**: 
  - Use Zoom's native transcript when available (free)
  - Local Whisper for self-hosted savings (~$0 vs $0.006/min for API)
  - Cache identical transcripts (SHA256 dedup in Redis)

---

## 🧪 Running Tests

```bash
# Install test deps
pip install pytest pytest-asyncio

# Run all tests (needs ANTHROPIC_API_KEY set)
pytest tests/ -v

# Run without LLM calls (mocked)
pytest tests/test_pipeline.py::test_vtt_parser tests/test_pipeline.py::test_date_parser -v
```

---

## 🛡️ Error Handling

| Failure | Strategy |
|---------|----------|
| Missed webhook | Redis Streams pending list — re-delivered on restart |
| Transcription API down | Fallback chain: AssemblyAI → Whisper API → local Whisper |
| LLM failure | Tenacity retry (3x) with exponential backoff |
| Notion API 429 | Token bucket rate limiter + retry with Retry-After header |
| Notion API down | Message stays unacked in Redis — reprocessed when Notion recovers |
| Worker crash | Consumer group pending messages reclaimed on restart |

---

## 📊 Monitoring

- **Logs**: Structured JSON via structlog (Datadog/CloudWatch compatible)
- **Health**: `GET /health` returns Redis + worker status
- **Metrics**: Add `prometheus_client` for custom counters (meetings processed, LLM cost, latency)
- **Redis UI**: `docker-compose --profile dev up redis-ui` → port 8081
