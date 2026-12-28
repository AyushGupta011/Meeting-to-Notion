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


def _guess_audio_mime_type(audio_path: str) -> str:
    ext = Path(audio_path).suffix.lower()
    mapping = {
        ".webm": "audio/webm",
        ".mp3": "audio/mp3",
        ".mpeg": "audio/mpeg",
        ".mp4": "audio/m4a",
        ".m4a": "audio/m4a",
        ".wav": "audio/wav",
        ".ogg": "audio/ogg",
        ".opus": "audio/opus",
        ".flac": "audio/flac",
        ".aac": "audio/aac",
    }
    return mapping.get(ext, "audio/webm")


def _parse_offset_seconds(value: Optional[str]) -> float:
    if not value:
        return 0.0
    text = str(value).strip().lower()
    if text.endswith("s"):
        text = text[:-1]
    try:
        return max(0.0, float(text))
    except ValueError:
        return 0.0


async def upload_audio_to_gemini_files(
    audio_path: str,
    mime_type: Optional[str] = None,
    timeout_seconds: float = 30.0,
) -> tuple[str, str]:
    """
    Resumable upload to the Gemini Files API (/upload/v1beta/files).
    Files are retained for 48 hours and work with gemini-transcribe-1 on v1beta.
    Returns (file_uri, mime_type).
    """
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    path = Path(audio_path)
    if not path.exists():
        raise RuntimeError(f"Audio file missing on server: {audio_path}")
    file_size = path.stat().st_size
    if file_size <= 0:
        raise RuntimeError(f"Gemini audio input file is empty: {audio_path}")

    resolved_mime = mime_type or _guess_audio_mime_type(audio_path)

    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        start_resp = await client.post(
            "https://generativelanguage.googleapis.com/upload/v1beta/files",
            headers={
                "x-goog-api-key": settings.gemini_api_key,
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(file_size),
                "X-Goog-Upload-Header-Content-Type": resolved_mime,
                "Content-Type": "application/json",
            },
            json={"file": {"display_name": path.name}},
        )
        if start_resp.status_code >= 400:
            raise RuntimeError(
                f"Gemini file upload init failed ({start_resp.status_code}): {start_resp.text}"
            )
        upload_url = start_resp.headers.get("x-goog-upload-url")
        if not upload_url:
            raise RuntimeError("Gemini file upload init succeeded but x-goog-upload-url missing")

        async def read_file(path_obj: Path, chunk_size: int = 5 * 1024 * 1024):
            import aiofiles

            async with aiofiles.open(path_obj, "rb") as audio_file:
                while True:
                    data = await audio_file.read(chunk_size)
                    if not data:
                        break
                    yield data

        upload_resp = await client.post(
            upload_url,
            headers={
                "Content-Length": str(file_size),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            content=read_file(path),
        )
        if upload_resp.status_code >= 400:
            raise RuntimeError(
                f"Gemini file upload failed ({upload_resp.status_code}): {upload_resp.text}"
            )
        file_meta = upload_resp.json().get("file") or {}
        file_uri = str(file_meta.get("uri") or "").strip()
        final_mime = str(file_meta.get("mimeType") or resolved_mime).strip()
        if not file_uri:
            raise RuntimeError("Gemini file upload succeeded but file URI missing")
        return file_uri, final_mime


def _parse_gemini_transcription_response(
    response_json: dict,
) -> tuple[list[TranscriptChunk], Optional[str]]:
    """
    Convert a v1beta Interactions response from gemini-transcribe-1 into
    grouped TranscriptChunk entries (preserving word timestamps & speaker labels).
    """
    full_texts: list[str] = []
    word_annotations: list[dict] = []

    for step in (response_json.get("steps") or []):
        if step.get("type") not in (None, "model_output"):
            continue
        for content in (step.get("content") or []):
            if content.get("type") == "text" and content.get("text"):
                full_texts.append(str(content["text"]))
            for ann in (content.get("annotations") or []):
                if ann.get("type") == "word_info" and ann.get("text"):
                    word_annotations.append(ann)

    detected_lang: Optional[str] = None
    chunks: list[TranscriptChunk] = []

    if word_annotations:
        buf_words: list[str] = []
        buf_speaker: Optional[str] = None
        buf_start = 0.0
        buf_end = 0.0

        def flush():
            nonlocal buf_words, buf_speaker, buf_start, buf_end
            text = " ".join(buf_words).strip()
            if text:
                chunks.append(
                    TranscriptChunk(
                        speaker=buf_speaker,
                        text=text,
                        start_time=buf_start,
                        end_time=max(buf_end, buf_start),
                        confidence=1.0,
                        is_final=True,
                    )
                )
            buf_words = []

        for w in word_annotations:
            if not detected_lang and w.get("language_code"):
                detected_lang = str(w["language_code"])
            speaker_raw = w.get("speaker")
            speaker = str(speaker_raw).strip() if speaker_raw else None
            w_start = _parse_offset_seconds(w.get("start_offset"))
            w_end = _parse_offset_seconds(w.get("end_offset")) or w_start
            w_text = str(w.get("text") or "").strip()
            if not w_text:
                continue

            should_break = False
            if buf_words:
                if speaker != buf_speaker:
                    should_break = True
                elif (w_end - buf_start) >= 15.0:
                    should_break = True
                elif buf_words[-1].endswith((".", "?", "!", "।")) and (w_end - buf_start) >= 6.0:
                    should_break = True
            if should_break:
                flush()

            if not buf_words:
                buf_speaker = speaker
                buf_start = w_start
            buf_end = w_end
            buf_words.append(w_text)

        flush()

    if not chunks:
        joined = " ".join(t.strip() for t in full_texts if t.strip()).strip()
        if joined:
            chunks.append(
                TranscriptChunk(
                    speaker=None,
                    text=joined,
                    start_time=0.0,
                    end_time=0.0,
                    confidence=1.0,
                    is_final=True,
                )
            )

    if not detected_lang:
        detected_lang = _infer_language_from_text(" ".join(c.text for c in chunks[:50]))

    return chunks, detected_lang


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
        gemini_file_uri: Optional[str] = None,
        gemini_file_mime_type: Optional[str] = None,
    ) -> list[TranscriptChunk]:
        self.last_detected_language = None
        provider_errors: list[str] = []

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

        pref = str(settings.transcription_provider or "auto").strip().lower()
        if pref == "gemini":
            order = ["gemini", "assemblyai", "openai"]
        elif pref == "assemblyai":
            order = ["assemblyai", "gemini", "openai"]
        elif pref == "openai":
            order = ["openai", "assemblyai", "gemini"]
        else:
            # auto: prefer pre-uploaded durable provider if available, else AssemblyAI -> Gemini -> OpenAI
            if gemini_file_uri and not assemblyai_audio_url:
                order = ["gemini", "assemblyai", "openai"]
            else:
                order = ["assemblyai", "gemini", "openai"]

        has_local_file = bool(audio_path and Path(audio_path).exists())

        for backend in order:
            if backend == "assemblyai" and settings.assemblyai_api_key and (assemblyai_audio_url or has_local_file):
                try:
                    return await self._transcribe_assemblyai(
                        audio_path=audio_path,
                        preuploaded_audio_url=assemblyai_audio_url,
                    )
                except Exception as e:
                    err = _error_text(e)
                    provider_errors.append(f"AssemblyAI: {err}")
                    logger.warning("batch.assemblyai_failed", error=err)

            elif backend == "gemini" and settings.gemini_api_key and (gemini_file_uri or has_local_file):
                try:
                    return await self._transcribe_gemini(
                        audio_path=audio_path,
                        preuploaded_file_uri=gemini_file_uri,
                        preuploaded_mime_type=gemini_file_mime_type,
                    )
                except Exception as e:
                    err = _error_text(e)
                    provider_errors.append(f"Gemini: {err}")
                    logger.warning("batch.gemini_failed", error=err)

            elif backend == "openai" and settings.openai_api_key and has_local_file:
                try:
                    return await self._transcribe_openai_whisper(audio_path)
                except Exception as e:
                    err = _error_text(e)
                    provider_errors.append(f"OpenAI Whisper: {err}")
                    logger.warning("batch.openai_whisper_failed", error=err)

        if provider_errors:
            raise RuntimeError(" | ".join(provider_errors))
        if not has_local_file and not assemblyai_audio_url and not gemini_file_uri:
            raise RuntimeError(
                f"Audio file missing on server (ephemeral storage may have reset): {audio_path}"
            )
        raise RuntimeError(
            "No transcription backend available (set ASSEMBLYAI_API_KEY, GEMINI_API_KEY, or OPENAI_API_KEY)."
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=2, max=30),
        retry=retry_if_exception(_is_retryable_transcription_error),
    )
    async def _transcribe_gemini(
        self,
        audio_path: Optional[str] = None,
        preuploaded_file_uri: Optional[str] = None,
        preuploaded_mime_type: Optional[str] = None,
    ) -> list[TranscriptChunk]:
        """
        Transcribe pre-recorded audio using Gemini Transcribe 1 (v1beta Interactions API).
        Supports up to 8 hours per request and 93 languages with native Hindi/Hinglish
        code-switching and word-level timestamps.
        """
        file_uri = str(preuploaded_file_uri or "").strip()
        mime_type = str(preuploaded_mime_type or "").strip()
        use_background = False

        if not file_uri:
            if not audio_path:
                raise RuntimeError("Audio file missing on server (no audio_path or Gemini file URI)")
            path = Path(audio_path)
            if not path.exists():
                raise RuntimeError(
                    f"Audio file missing on server (ephemeral storage may have reset): {audio_path}"
                )
            file_size = path.stat().st_size
            if file_size <= 0:
                raise RuntimeError(f"Gemini audio input file is empty: {audio_path}")
            use_background = file_size > 10 * 1024 * 1024
            file_uri, mime_type = await upload_audio_to_gemini_files(
                audio_path,
                timeout_seconds=120.0,
            )
        else:
            mime_type = mime_type or (_guess_audio_mime_type(audio_path) if audio_path else "audio/webm")
            use_background = True

        model_name = str(settings.gemini_transcribe_model or "gemini-transcribe-1").strip()
        headers = {
            "x-goog-api-key": settings.gemini_api_key,
            "Content-Type": "application/json",
            "Api-Revision": "2026-05-20",
        }
        payload = {
            "model": model_name,
            "input": [{"type": "audio", "uri": file_uri, "mime_type": mime_type}],
            "generation_config": {
                "transcription_config": {
                    "mode": {
                        "type": "verbatim",
                        "timestamp_granularities": ["word"],
                    }
                }
            },
        }
        if use_background:
            payload["background"] = True

        async with httpx.AsyncClient(timeout=180.0) as client:
            create_resp = await client.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers=headers,
                json=payload,
            )
            if create_resp.status_code >= 400:
                raise RuntimeError(
                    f"Gemini Transcribe failed ({create_resp.status_code}): {create_resp.text}"
                )
            result_json = create_resp.json()

            if use_background and result_json.get("status") in {"queued", "in_progress"}:
                interaction_id = str(result_json.get("id") or "").strip()
                if not interaction_id:
                    raise RuntimeError("Gemini background transcription missing interaction id")
                poll_url = f"https://generativelanguage.googleapis.com/v1beta/interactions/{interaction_id}"
                for _ in range(120):
                    await asyncio.sleep(3)
                    poll_resp = await client.get(poll_url, headers=headers)
                    if poll_resp.status_code >= 400:
                        raise RuntimeError(
                            f"Gemini Transcribe poll failed ({poll_resp.status_code}): {poll_resp.text}"
                        )
                    result_json = poll_resp.json()
                    status = result_json.get("status")
                    if status == "completed":
                        break
                    if status in {"failed", "cancelled"}:
                        raise RuntimeError(
                            f"Gemini Transcribe {status}: {result_json.get('error', 'unknown error')}"
                        )
                else:
                    raise RuntimeError("Gemini Transcribe timed out")

        chunks, detected_lang = _parse_gemini_transcription_response(result_json)
        self.last_detected_language = detected_lang
        logger.info("batch.gemini_transcribe_done", model=model_name, chunks=len(chunks), language=detected_lang)
        return chunks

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
                "speech_models": ["assemblyai-stt-3-7", "universal-2"],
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
            # Fall back cleanly to universal-2 if the account/API rejects assemblyai-stt-3-7
            if create_resp.status_code == 400 and "speech_model" in create_resp.text.lower():
                logger.warning("batch.assemblyai_stt37_rejected_falling_back", detail=create_resp.text[:300])
                fallback_payload = {**transcript_payload, "speech_models": ["universal-2"]}
                create_resp = await client.post(
                    "https://api.assemblyai.com/v2/transcript",
                    headers=headers,
                    json=fallback_payload,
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