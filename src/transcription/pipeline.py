"""

HYBRID transcription:
  Deepgram WebSocket streaming (during meeting)
   BATCH path - OpenAI Whisper or AssemblyAI (after recording ready)
   Merge - deduplicate + align chunks -single clean transcript

Priority: if batch transcript exists - use it (higher quality).
          if only live chunks exist - use those.
          if both exist → merge (batch wins for overlapping segments).
"""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from typing import AsyncIterator, Optional
from urllib.parse import urlencode

import httpx
from tenacity import RetryError, retry, retry_if_exception, stop_after_attempt, wait_exponential

from src.config import get_settings
from src.models import TranscriptChunk
from src.app_queue.redis_manager import get_redis
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()


def _is_retryable_transcription_error(exc: BaseException) -> bool:
    """Do not retry permanent input/missing-file errors."""
    msg = str(exc).lower()
    permanent_markers = (
        "does not exist",
        "file missing",
        "input file is empty",
        "no transcription backend",
        "missing id",
        "upload_url missing",
    )
    return not any(marker in msg for marker in permanent_markers)


async def upload_audio_to_assemblyai(
    audio_path: str,
    timeout_seconds: float = 30.0,
) -> str:
    """
    Upload a local audio file directly to AssemblyAI /v2/upload and return the
    durable private upload_url (retained by AssemblyAI for 24-72h).
    Used at HTTP upload time so Render ephemeral /tmp resets never lose audio.
    """
    if not settings.assemblyai_api_key:
        raise RuntimeError("ASSEMBLYAI_API_KEY is not configured")

    path = Path(audio_path)
    if not path.exists():
        raise RuntimeError(f"Audio file missing on server: {audio_path}")
    if path.stat().st_size <= 0:
        raise RuntimeError(f"AssemblyAI input file is empty: {audio_path}")

    async def read_file(path_obj: Path, chunk_size: int = 5 * 1024 * 1024):
        import aiofiles

        async with aiofiles.open(path_obj, "rb") as audio_file:
            while True:
                data = await audio_file.read(chunk_size)
                if not data:
                    break
                yield data

    headers = {"authorization": settings.assemblyai_api_key}
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        upload_resp = await client.post(
            "https://api.assemblyai.com/v2/upload",
            headers=headers,
            content=read_file(path),
        )
        if upload_resp.status_code != 200:
            raise RuntimeError(
                f"AssemblyAI upload failed ({upload_resp.status_code}): {upload_resp.text}"
            )
        audio_url = upload_resp.json().get("upload_url")
        if not audio_url:
            raise RuntimeError("AssemblyAI upload succeeded but upload_url missing")
        return str(audio_url)


#LIVE path — Deepgram WebSocket streaming
class DeepgramLiveTranscriber:
    """
    Connects to Deepgram's streaming API via WebSocket.
    Audio chunks are sent → interim/final transcripts received.
    Final results are pushed to Redis transcript stream.
    """

    DEEPGRAM_WS_URL = "wss://api.deepgram.com/v1/listen"

    def __init__(self, meeting_id: str) -> None:
        self.meeting_id = meeting_id
        self._ws = None
        self._running = False

    async def start(self, audio_stream: AsyncIterator[bytes]) -> None:
        """
        Start streaming transcription.
        audio_stream: async generator yielding raw PCM/mp3 chunks.
        """
        import websockets

        headers = {"Authorization": f"Token {settings.deepgram_api_key}"}
        language = settings.transcription_language.strip().lower()
        params = {
            "model": settings.deepgram_model,
            "smart_format": "true",
            "diarize": "true",       # speaker detection
            "punctuate": "true",
            "interim_results": "true",
            "endpointing": "300",
        }

        # Use multilingual recognition by default and avoid forcing English.
        if language in {"", "multi", "multilingual", "auto"}:
            params["language"] = "multi"
            params["detect_language"] = "true"
        else:
            params["language"] = language

        url = f"{self.DEEPGRAM_WS_URL}?{urlencode(params)}"

        redis = await get_redis()
        self._running = True

        async with websockets.connect(url, extra_headers=headers) as ws:
            self._ws = ws
            logger.info("deepgram.connected", meeting_id=self.meeting_id)

            # Task 1: send audio
            async def send_audio():
                async for chunk in audio_stream:
                    if not self._running:
                        break
                    await ws.send(chunk)
                await ws.send(json.dumps({"type": "CloseStream"}))

            # Task 2: receive transcripts
            async def receive_transcripts():
                async for raw in ws:
                    try:
                        data = json.loads(raw)
                        await self._handle_transcript(data, redis)
                    except Exception as e:
                        logger.error("deepgram.parse_error", error=str(e))

            await asyncio.gather(send_audio(), receive_transcripts())
            logger.info("deepgram.stream_ended", meeting_id=self.meeting_id)

    async def stop(self) -> None:
        self._running = False

    async def _handle_transcript(self, data: dict, redis) -> None:
        channel = data.get("channel", {})
        alternatives = channel.get("alternatives", [])
        if not alternatives:
            return

        transcript = alternatives[0].get("transcript", "").strip()
        if not transcript:
            return

        is_final = data.get("is_final", False)
        words = alternatives[0].get("words", [])
        speaker = words[0].get("speaker", 0) if words else 0

        chunk = TranscriptChunk(
            speaker=f"Speaker {speaker}",
            text=transcript,
            start_time=data.get("start", 0.0),
            end_time=data.get("start", 0.0) + data.get("duration", 0.0),
            confidence=alternatives[0].get("confidence", 1.0),
            is_final=is_final,
        )

        if is_final:
            await redis.publish_transcript_chunk(
                meeting_id=self.meeting_id,
                chunk_data=chunk.model_dump(mode="json"),
            )
            logger.debug(
                "deepgram.final_chunk",
                meeting_id=self.meeting_id,
                text_preview=transcript[:60],
            )


#BATCH path — AssemblyAI or OpenAI Whisper API
class BatchTranscriber:
    """
    Transcribes a complete audio file after the meeting ends.
        Strategy:
            1. If Zoom provided their own transcript → parse it (fastest)
            2. Else if AssemblyAI key available → use it (best diarization)
            3. Else → OpenAI Whisper API
    """

    def __init__(self) -> None:
        self.last_detected_language: Optional[str] = None

    async def transcribe(
        self,
        audio_path: Optional[str] = None,
        zoom_transcript_url: Optional[str] = None,
        assemblyai_audio_url: Optional[str] = None,
    ) -> list[TranscriptChunk]:
        self.last_detected_language = None
        assemblyai_error: Optional[str] = None

        # Priority 1: Zoom's own transcript (free, already processed)
        if zoom_transcript_url:
            try:
                chunks = await self._fetch_zoom_transcript(zoom_transcript_url)
                if chunks:
                    self.last_detected_language = _infer_language_from_text(
                        " ".join(c.text for c in chunks[:50])
                    )
                    logger.info("batch.using_zoom_transcript", count=len(chunks))
                    return chunks
            except Exception as e:
                logger.warning("batch.zoom_transcript_failed", error=str(e))

        # Priority 2: AssemblyAI (best speaker diarization; supports durable pre-uploaded URL)
        if settings.assemblyai_api_key and (assemblyai_audio_url or audio_path):
            try:
                return await self._transcribe_assemblyai(
                    audio_path=audio_path,
                    preuploaded_audio_url=assemblyai_audio_url,
                )
            except Exception as e:
                assemblyai_error = _error_text(e)
                logger.warning("batch.assemblyai_failed", error=assemblyai_error)

        # Priority 3: OpenAI Whisper API (requires local file on disk)
        has_local_file = bool(audio_path and Path(audio_path).exists())
        if not settings.openai_api_key:
            detail = (
                f"AssemblyAI failed: {assemblyai_error}"
                if assemblyai_error
                else "No transcription backend available (set ASSEMBLYAI_API_KEY or OPENAI_API_KEY)."
            )
            raise RuntimeError(detail)
        if not has_local_file:
            detail = (
                f"AssemblyAI failed: {assemblyai_error}; local file missing for Whisper fallback: {audio_path}"
                if assemblyai_error
                else f"Audio file missing on server (ephemeral storage may have reset): {audio_path}"
            )
            raise RuntimeError(detail)
        return await self._transcribe_openai_whisper(audio_path)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=2, max=30),
        retry=retry_if_exception(_is_retryable_transcription_error),
    )
    async def _transcribe_assemblyai(
        self,
        audio_path: Optional[str] = None,
        preuploaded_audio_url: Optional[str] = None,
    ) -> list[TranscriptChunk]:
        """AssemblyAI via REST API to control request payload fields."""
        headers = {"authorization": settings.assemblyai_api_key}

        audio_url = str(preuploaded_audio_url or "").strip()
        if not audio_url:
            if not audio_path:
                raise RuntimeError("Audio file missing on server (no audio_path or pre-uploaded URL)")
            path = Path(audio_path)
            if not path.exists():
                raise RuntimeError(
                    f"Audio file missing on server (ephemeral storage may have reset): {audio_path}"
                )
            if path.stat().st_size <= 0:
                raise RuntimeError(f"AssemblyAI input file is empty: {audio_path}")
            audio_url = await upload_audio_to_assemblyai(audio_path, timeout_seconds=120.0)

        async with httpx.AsyncClient(timeout=120) as client:
            transcript_payload = {
                "audio_url": audio_url,
                "speech_models": ["universal-2"],
                "speaker_labels": True,
                "language_detection": True,
                "punctuate": True,
                "format_text": True,
            }
            create_resp = await client.post(
                "https://api.assemblyai.com/v2/transcript",
                headers=headers,
                json=transcript_payload,
            )
            if create_resp.status_code != 200:
                raise RuntimeError(
                    f"AssemblyAI transcript creation failed ({create_resp.status_code}): {create_resp.text}"
                )

            transcript_id = create_resp.json().get("id")
            if not transcript_id:
                raise RuntimeError("AssemblyAI transcript request missing id")

            status_url = f"https://api.assemblyai.com/v2/transcript/{transcript_id}"
            transcript_json: dict = {}
            for _ in range(120):
                poll_resp = await client.get(status_url, headers=headers)
                poll_resp.raise_for_status()
                transcript_json = poll_resp.json()
                status = transcript_json.get("status")
                if status == "completed":
                    break
                if status == "error":
                    raise RuntimeError(
                        f"AssemblyAI error: {transcript_json.get('error', 'unknown error')}"
                    )
                await asyncio.sleep(3)
            else:
                raise RuntimeError("AssemblyAI transcription timed out")

        chunks = []
        for utterance in (transcript_json.get("utterances") or []):
            chunks.append(TranscriptChunk(
                speaker=f"Speaker {utterance.get('speaker', 0)}",
                text=(utterance.get("text") or "").strip(),
                start_time=(utterance.get("start") or 0) / 1000.0,
                end_time=(utterance.get("end") or 0) / 1000.0,
                confidence=float(utterance.get("confidence") or 1.0),
                is_final=True,
            ))

        if not chunks and transcript_json.get("text"):
            chunks.append(TranscriptChunk(
                speaker=None,
                text=transcript_json["text"].strip(),
                start_time=0.0,
                end_time=0.0,
                confidence=1.0,
                is_final=True,
            ))

        self.last_detected_language = (
            transcript_json.get("language_code")
            or _infer_language_from_text(transcript_json.get("text") or "")
        )

        logger.info("batch.assemblyai_done", chunks=len(chunks))
        return chunks

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
    async def _transcribe_openai_whisper(self, audio_path: str) -> list[TranscriptChunk]:
        """OpenAI Whisper API — no GPU needed, pay-per-minute."""
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=settings.openai_api_key)

        with open(audio_path, "rb") as f:
            resp = await client.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )

        chunks = []
        for seg in (resp.segments or []):
            chunks.append(TranscriptChunk(
                speaker=None,
                text=seg.text.strip(),
                start_time=seg.start,
                end_time=seg.end,
                confidence=1.0,
                is_final=True,
            ))

        self.last_detected_language = getattr(resp, "language", None) or _infer_language_from_text(
            " ".join(seg.text for seg in (resp.segments or [])[:50] if getattr(seg, "text", None))
        )

        logger.info("batch.openai_whisper_done", chunks=len(chunks))
        return chunks

    async def _fetch_zoom_transcript(self, transcript_url: str) -> list[TranscriptChunk]:
        """
        Zoom provides a VTT transcript when cloud recording + transcription enabled.
        Parse VTT → TranscriptChunk list.
        """
        token = await _get_zoom_token_for_download()
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                transcript_url,
                headers={"Authorization": f"Bearer {token}"},
                follow_redirects=True,
            )
            resp.raise_for_status()
            vtt_content = resp.text

        return _parse_vtt(vtt_content)


def _error_text(error: Exception) -> str:
    """Flatten common wrapped exceptions (e.g. tenacity RetryError)."""
    if isinstance(error, RetryError):
        try:
            last = error.last_attempt.exception()
            if last is not None:
                return str(last)
        except Exception:
            return str(error)
    return str(error)


def _parse_vtt(vtt: str) -> list[TranscriptChunk]:
    """Parse WebVTT format into TranscriptChunks."""
    import re

    chunks = []
    blocks = re.split(r"\n\n+", vtt.strip())

    for block in blocks:
        lines = block.strip().splitlines()
        if len(lines) < 2:
            continue
        # Find timestamp line
        ts_line = next((l for l in lines if "-->" in l), None)
        if not ts_line:
            continue

        times = ts_line.split("-->")
        start = _vtt_time_to_seconds(times[0].strip())
        end = _vtt_time_to_seconds(times[1].strip().split()[0])

        # Text is everything after the timestamp line
        ts_idx = lines.index(ts_line)
        text_lines = [l for l in lines[ts_idx + 1:] if l and not l.startswith("NOTE")]

        if text_lines:
            chunks.append(TranscriptChunk(
                text=" ".join(text_lines),
                start_time=start,
                end_time=end,
                is_final=True,
            ))

    return chunks


def _vtt_time_to_seconds(ts: str) -> float:
    """'00:05:23.400' → 323.4"""
    parts = ts.split(":")
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    elif len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    return float(parts[0])


async def _get_zoom_token_for_download() -> str:
    from src.ingestion.zoom_ingestion import get_zoom_access_token
    return await get_zoom_access_token()


#Merger — combine live + batch transcripts
def merge_transcripts(
    live_chunks: list[TranscriptChunk],
    batch_chunks: list[TranscriptChunk],
) -> list[TranscriptChunk]:
    """
    Merge live (streaming) and batch transcripts.
    Batch wins for any overlapping time range.
    Live chunks fill gaps not covered by batch.
    """
    if not live_chunks:
        return sorted(batch_chunks, key=lambda c: c.start_time)
    if not batch_chunks:
        return sorted(live_chunks, key=lambda c: c.start_time)

    # Build covered time ranges from batch
    batch_sorted = sorted(batch_chunks, key=lambda c: c.start_time)
    batch_ranges = [(c.start_time, c.end_time) for c in batch_sorted]

    def is_covered(chunk: TranscriptChunk) -> bool:
        for start, end in batch_ranges:
            if chunk.start_time >= start and chunk.end_time <= end:
                return True
        return False

    # Keep live chunks that batch doesn't cover
    live_gaps = [c for c in live_chunks if not is_covered(c)]

    merged = batch_sorted + live_gaps
    merged.sort(key=lambda c: c.start_time)
    logger.info(
        "transcription.merged",
        batch_count=len(batch_chunks),
        live_gap_count=len(live_gaps),
        total=len(merged),
    )
    return merged


def chunks_to_text(chunks: list[TranscriptChunk]) -> str:
    """Convert chunks to readable transcript string with speaker labels."""
    lines = []
    current_speaker = None
    for chunk in chunks:
        speaker = chunk.speaker or "Speaker"
        if speaker != current_speaker:
            lines.append(f"\n[{speaker}]")
            current_speaker = speaker
        lines.append(chunk.text)
    return "\n".join(lines).strip()


def _infer_language_from_text(text: str) -> Optional[str]:
    """
    Lightweight language inference for fallback scenarios.
    Returns short codes like 'hi', 'ar', 'ja', etc. or None if unsure.
    """
    if not text:
        return None

    sample = text[:4000]
    devanagari = sum(1 for ch in sample if "\u0900" <= ch <= "\u097F")
    arabic = sum(1 for ch in sample if "\u0600" <= ch <= "\u06FF")
    cjk = sum(1 for ch in sample if "\u4E00" <= ch <= "\u9FFF")
    hangul = sum(1 for ch in sample if "\uAC00" <= ch <= "\uD7AF")

    if devanagari > 20:
        return "hi"
    if arabic > 20:
        return "ar"
    if hangul > 20:
        return "ko"
    if cjk > 20:
        return "zh"
    return "en"