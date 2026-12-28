"""

   Poll Google Drive for new .mp4 files in the "Meet Recordings" folder
   When a new file appears → download it → push recording.completed to queue
   Optionally: scrape Google Workspace transcript .docx if available

For LIVE captions: users must enable "Send captions to" (Google Workspace Admin)
and pipe them to a Cloud Pub/Sub topic — then we subscribe here.
"""

import asyncio
import io
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import aiofiles
import httpx
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import get_settings
from src.models import MeetingSource
from src.app_queue.redis_manager import get_redis
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
]

SUPPORTED_RECORDING_MIME_TYPES = {
    "video/mp4",
    "audio/mpeg",      # .mp3
    "audio/mp4",       # .m4a
    "audio/wav",
    "audio/x-wav",
    "audio/webm",
}

SUPPORTED_RECORDING_SUFFIXES = {
    ".mp4",
    ".m4a",
    ".mp3",
    ".wav",
    ".webm",
}

DOWNLOADS_DIR = Path("/tmp/meeting_recordings")
DOWNLOADS_DIR.mkdir(exist_ok=True)


#Google Drive client
def _get_drive_service():
    credentials = service_account.Credentials.from_service_account_file(
        settings.google_service_account_json,
        scopes=SCOPES,
    )
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


#Drive poller — runs as background asyncio task
class GoogleMeetDrivePoller:
    """
    Polls Google Drive every N seconds for new Meet recordings.
    Google Meet automatically saves recordings to "Meet Recordings" folder.
    We look for .mp4 files created in the last polling window.
    """

    def __init__(self) -> None:
        self._seen_file_ids: set[str] = set()
        self._last_poll: datetime = datetime.now(timezone.utc) - timedelta(hours=1)

    async def start(self) -> None:
        logger.info("google_meet.poller.started")
        while True:
            try:
                await self._poll_drive()
            except Exception as e:
                logger.error("google_meet.poller.error", error=str(e))
            await asyncio.sleep(settings.google_drive_polling_interval)

    async def _poll_drive(self) -> None:
        # Drive createdTime filter expects RFC3339; keep UTC explicit.
        since = self._last_poll.strftime("%Y-%m-%dT%H:%M:%SZ")
        self._last_poll = datetime.now(timezone.utc)

        # Run blocking Drive API call in thread pool
        loop = asyncio.get_event_loop()
        files = await loop.run_in_executor(None, self._list_meet_recordings, since)

        if not files:
            logger.debug("google_meet.no_new_recordings")
            return

        redis = await get_redis()
        for file_meta in files:
            file_id = file_meta["id"]
            if file_id in self._seen_file_ids:
                continue
            self._seen_file_ids.add(file_id)

            # dedupe check in Redis too (survives restarts)
            if await redis.is_duplicate(f"gmeet:{file_id}"):
                continue

            logger.info(
                "google_meet.new_recording",
                file_id=file_id,
                name=file_meta.get("name"),
            )

            # Parse meeting metadata from filename
            # Meet recordings: "Meet YYYY-MM-DD HH-MM-SS.mp4"
            meeting_meta = _parse_meet_filename(file_meta["name"])
            meeting_id = f"gmeet_{file_id}"

            # Kick off async download
            asyncio.create_task(
                self._process_recording(file_id, meeting_id, meeting_meta, file_meta, redis)
            )

    def _list_meet_recordings(self, since: str) -> list[dict]:
        """Synchronous Drive API call (wrapped in executor above)."""
        service = _get_drive_service()
        mime_query = " or ".join(
            [f"mimeType='{mime}'" for mime in sorted(SUPPORTED_RECORDING_MIME_TYPES)]
        )
        name_query = " or ".join(
            [f"name contains '{suffix}'" for suffix in sorted(SUPPORTED_RECORDING_SUFFIXES)]
        )
        query = (
            f"(({mime_query}) or ({name_query})) "
            f"and createdTime > '{since}' "
            f"and trashed = false"
        )
        results = service.files().list(
            q=query,
            fields="files(id,name,mimeType,createdTime,size,parents)",
            orderBy="createdTime desc",
            pageSize=50,
            includeItemsFromAllDrives=True,
            supportsAllDrives=True,
        ).execute()
        return results.get("files", [])

    async def _process_recording(
        self,
        file_id: str,
        meeting_id: str,
        meeting_meta: dict,
        file_meta: dict,
        redis,
    ) -> None:
        try:
            # Download the recording file locally
            local_path = await self._download_file(file_id, meeting_id, file_meta)

            # Check for companion transcript .docx (Google Workspace feature)
            transcript_path = await self._find_companion_transcript(file_id, meeting_id)

            await redis.publish_meeting_event(
                event_type="recording.completed",
                meeting_id=meeting_id,
                payload={
                    "source": MeetingSource.GOOGLE_MEET.value,
                    "audio_file_path": str(local_path),
                    "transcript_file_path": str(transcript_path) if transcript_path else None,
                    "title": meeting_meta.get("title", file_meta.get("name", "Meet recording")),
                    "start_time": meeting_meta.get("start_time", file_meta.get("createdTime", "")),
                    "duration": 0,  # unknown until transcribed
                    "drive_file_id": file_id,
                    "drive_file_name": file_meta.get("name", ""),
                },
            )
        except Exception as e:
            logger.error(
                "google_meet.process_recording_failed",
                file_id=file_id,
                error=str(e),
            )

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
    async def _download_file(self, file_id: str, meeting_id: str, file_meta: dict) -> Path:
        """Download Drive file with chunked streaming."""
        suffix = _recording_suffix(file_meta)
        local_path = DOWNLOADS_DIR / f"{meeting_id}{suffix}"
        if local_path.exists():
            return local_path

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._download_blocking, file_id, local_path)
        logger.info("google_meet.download_complete", meeting_id=meeting_id, path=str(local_path))
        return local_path

    def _download_blocking(self, file_id: str, local_path: Path) -> None:
        service = _get_drive_service()
        request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request, chunksize=10 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        with open(local_path, "wb") as f:
            f.write(buf.getvalue())

    async def _find_companion_transcript(
        self,
        video_file_id: str,
        meeting_id: str,
    ) -> Optional[Path]:
        """
        Google Workspace sometimes generates a .docx transcript alongside the video.
        We look for a file in the same folder with "transcript" in the name.
        """
        try:
            loop = asyncio.get_event_loop()
            files = await loop.run_in_executor(
                None,
                self._search_transcript_doc,
                video_file_id,
            )
            if not files:
                return None

            transcript_file = files[0]
            local_path = DOWNLOADS_DIR / f"{meeting_id}_transcript.docx"
            await loop.run_in_executor(
                None,
                self._download_blocking,
                transcript_file["id"],
                local_path,
            )
            logger.info(
                "google_meet.transcript_found",
                meeting_id=meeting_id,
                file=transcript_file["name"],
            )
            return local_path
        except Exception as e:
            logger.debug("google_meet.no_transcript_doc", error=str(e))
            return None

    def _search_transcript_doc(self, video_file_id: str) -> list[dict]:
        service = _get_drive_service()
        # Get the video's parent folder
        meta = service.files().get(
            fileId=video_file_id,
            fields="parents",
            supportsAllDrives=True,
        ).execute()
        if not meta.get("parents"):
            return []
        parent_id = meta["parents"][0]
        query = (
            f"'{parent_id}' in parents "
            f"and name contains 'transcript' "
            f"and mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document'"
        )
        result = service.files().list(
            q=query,
            fields="files(id,name)",
            includeItemsFromAllDrives=True,
            supportsAllDrives=True,
        ).execute()
        return result.get("files", [])


#Helpers
def _parse_meet_filename(filename: str) -> dict:
    """
    Parse 'Meet 2024-11-01 10-30-00.mp4' → title + start_time.
    Falls back gracefully if format doesn't match.
    """
    pattern = r"Meet (\d{4}-\d{2}-\d{2}) (\d{2}-\d{2}-\d{2})"
    match = re.search(pattern, filename)
    if match:
        date_str = match.group(1)
        time_str = match.group(2).replace("-", ":")
        start_time = f"{date_str}T{time_str}Z"
        return {"title": f"Google Meet — {date_str}", "start_time": start_time}
    return {"title": filename.replace(".mp4", ""), "start_time": ""}


def _recording_suffix(file_meta: dict) -> str:
    """Best-effort file suffix from Drive metadata, defaults to .mp4."""
    name = (file_meta.get("name") or "").strip()
    suffix = Path(name).suffix.lower()
    if suffix:
        return suffix

    mime_type = (file_meta.get("mimeType") or "").lower()
    mime_to_suffix = {
        "video/mp4": ".mp4",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/webm": ".webm",
    }
    return mime_to_suffix.get(mime_type, ".mp4")


#Manual upload endpoint (for testing / ad-hoc meetings)
async def ingest_manual_upload(
    file_path: str,
    title: str = "Manual upload",
    meeting_id: Optional[str] = None,
    client_credentials: Optional[dict] = None,
    host_email: Optional[str] = None,
    template: str = "general",
    assemblyai_audio_url: Optional[str] = None,
    gemini_file_uri: Optional[str] = None,
    gemini_file_mime_type: Optional[str] = None,
) -> tuple[str, dict]:
    import uuid
    mid = meeting_id or f"manual_{uuid.uuid4().hex[:8]}"
    payload = {
        "source": MeetingSource.MANUAL.value,
        "audio_file_path": file_path,
        "title": title,
        "template": template or "general",
        "start_time": datetime.utcnow().isoformat(),
    }
    if assemblyai_audio_url:
        payload["assemblyai_audio_url"] = assemblyai_audio_url
    if gemini_file_uri:
        payload["gemini_file_uri"] = gemini_file_uri
    if gemini_file_mime_type:
        payload["gemini_file_mime_type"] = gemini_file_mime_type
    if host_email:
        payload["host_email"] = host_email
    if client_credentials:
        payload["client_credentials"] = client_credentials

    redis = await get_redis()
    await redis.publish_meeting_event(
        event_type="recording.completed",
        meeting_id=mid,
        payload=payload,
    )
    logger.info(
        "ingestion.manual_upload",
        meeting_id=mid,
        file=file_path,
        has_preuploaded_url=bool(assemblyai_audio_url),
        has_gemini_uri=bool(gemini_file_uri),
    )
    return mid, payload