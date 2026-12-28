"""

Central settings — loaded once at startup via pydantic-settings.
All values come from environment variables / .env file.
"""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


_REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    #LLM
    llm_provider: str = Field("groq", alias="LLM_PROVIDER")
    groq_api_key: str = Field("", alias="GROQ_API_KEY")
    groq_base_url: str = Field("https://api.groq.com/openai/v1", alias="GROQ_BASE_URL")
    gemini_api_key: str = Field("", alias="GEMINI_API_KEY")
    gemini_base_url: str = Field("https://generativelanguage.googleapis.com/v1beta/openai", alias="GEMINI_BASE_URL")
    openai_api_key: str = Field("", alias="OPENAI_API_KEY")
    llm_model: str = Field("openai/gpt-oss-120b", alias="LLM_MODEL")
    llm_temperature: float = Field(0.2, alias="LLM_TEMPERATURE")
    llm_max_concurrent_calls: int = Field(5, alias="LLM_MAX_CONCURRENT_CALLS")

    #Zoom
    zoom_webhook_secret_token: str = Field("", alias="ZOOM_WEBHOOK_SECRET_TOKEN")
    zoom_account_id: str = Field("", alias="ZOOM_ACCOUNT_ID")
    zoom_client_id: str = Field("", alias="ZOOM_CLIENT_ID")
    zoom_client_secret: str = Field("", alias="ZOOM_CLIENT_SECRET")

    #Google
    google_service_account_json: str = Field("./credentials/google_service_account.json", alias="GOOGLE_SERVICE_ACCOUNT_JSON")
    google_drive_polling_interval: int = Field(60, alias="GOOGLE_DRIVE_POLLING_INTERVAL")

    #Transcription
    transcription_provider: str = Field("auto", alias="TRANSCRIPTION_PROVIDER")
    deepgram_api_key: str = Field("", alias="DEEPGRAM_API_KEY")
    deepgram_model: str = Field("nova-2", alias="DEEPGRAM_MODEL")
    transcription_language: str = Field("multi", alias="TRANSCRIPTION_LANGUAGE")
    assemblyai_api_key: str = Field("", alias="ASSEMBLYAI_API_KEY")
    gemini_transcribe_model: str = Field("gemini-transcribe-1", alias="GEMINI_TRANSCRIBE_MODEL")

    #Notion
    notion_api_key: str = Field("", alias="NOTION_API_KEY")
    notion_meetings_db_id: str = Field("", alias="NOTION_MEETINGS_DB_ID")
    notion_tasks_db_id: str = Field("", alias="NOTION_TASKS_DB_ID")
    notion_oauth_client_id: str = Field("", alias="NOTION_OAUTH_CLIENT_ID")
    notion_oauth_client_secret: str = Field("", alias="NOTION_OAUTH_CLIENT_SECRET")
    notion_oauth_callback_url: str = Field("http://localhost:8000/api/auth/notion/callback", alias="NOTION_OAUTH_CALLBACK_URL")
    notion_rate_limit_per_second: int = Field(3, alias="NOTION_RATE_LIMIT_PER_SECOND")

    # Chrome extension upload auth (optional)
    extension_shared_secret: str = Field("", alias="EXTENSION_SHARED_SECRET")

    # Auth (manual + Google OAuth)
    auth_jwt_expire_minutes: int = Field(10080, alias="AUTH_JWT_EXPIRE_MINUTES")
    google_oauth_client_id: str = Field("", alias="GOOGLE_OAUTH_CLIENT_ID")
    google_oauth_client_secret: str = Field("", alias="GOOGLE_OAUTH_CLIENT_SECRET")
    google_oauth_callback_url: str = Field("http://localhost:8000/api/auth/google/callback", alias="GOOGLE_OAUTH_CALLBACK_URL")

    # Razorpay billing
    razorpay_key_id: str = Field("", alias="RAZORPAY_KEY_ID")
    razorpay_key_secret: str = Field("", alias="RAZORPAY_KEY_SECRET")
    razorpay_webhook_secret: str = Field("", alias="RAZORPAY_WEBHOOK_SECRET")
    razorpay_weekly_plan_id: str = Field("", alias="RAZORPAY_WEEKLY_PLAN_ID")
    razorpay_monthly_plan_id: str = Field("", alias="RAZORPAY_MONTHLY_PLAN_ID")
    razorpay_yearly_plan_id: str = Field("", alias="RAZORPAY_YEARLY_PLAN_ID")

    #Redis
    redis_url: str = Field("redis://localhost:6379", alias="REDIS_URL")
    redis_stream_meeting_events: str = Field("meeting:events", alias="REDIS_STREAM_MEETING_EVENTS")
    redis_stream_transcript_chunks: str = Field("transcript:chunks", alias="REDIS_STREAM_TRANSCRIPT_CHUNKS")
    redis_consumer_group: str = Field("meeting-agents", alias="REDIS_CONSUMER_GROUP")
    redis_block_ms: int = Field(30000, alias="REDIS_BLOCK_MS")

    #Database
    database_url: str = Field("postgresql+asyncpg://user:password@localhost:5432/meeting_agent", alias="DATABASE_URL")

    #Vector Memory (Pinecone integrated inference)
    pinecone_api_key: str = Field("", alias="PINECONE_API_KEY")
    pinecone_index_name: str = Field("yukt-meeting-memory", alias="PINECONE_INDEX_NAME")
    pinecone_namespace: str = Field("meetings", alias="PINECONE_NAMESPACE")
    pinecone_cloud: str = Field("aws", alias="PINECONE_CLOUD")
    pinecone_region: str = Field("us-east-1", alias="PINECONE_REGION")
    pinecone_embed_model: str = Field("llama-text-embed-v2", alias="PINECONE_EMBED_MODEL")

    #App
    app_env: str = Field("development", alias="APP_ENV")
    app_host: str = Field("0.0.0.0", alias="APP_HOST")
    app_port: int = Field(8000, alias="APP_PORT")
    allowed_origins: str = Field("", alias="ALLOWED_ORIGINS")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    secret_key: str = Field("change-me-in-production", alias="SECRET_KEY")

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache()
def get_settings() -> Settings:
    return Settings()