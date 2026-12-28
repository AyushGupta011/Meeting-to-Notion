"""
Redis Streams wrapper.
Producers push events; consumers in the agent orchestrator read them.
Consumer groups ensure each event is processed exactly once even with
multiple workers running.
"""

import asyncio
import json
from typing import Any, AsyncIterator, Optional

import redis.asyncio as aioredis
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()


class RedisStreamManager:
    """Thin async wrapper around Redis Streams."""

    def __init__(self) -> None:
        self._client: Optional[aioredis.Redis] = None

    async def connect(self) -> None:
        self._client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            max_connections=20,
        )
        await self._client.ping()
        from urllib.parse import urlparse

        parsed = urlparse(settings.redis_url)
        safe_target = f"{parsed.scheme}://{parsed.hostname or ''}:{parsed.port or ''}"
        logger.info("redis.connected", target=safe_target)
        await self._ensure_consumer_groups()

    async def disconnect(self) -> None:
        if self._client:
            await self._client.aclose()
            logger.info("redis.disconnected")

    @property
    def client(self) -> aioredis.Redis:
        if self._client is None:
            raise RuntimeError("RedisStreamManager not connected — call connect() first")
        return self._client

    #Consumer group bootstrap
    async def _ensure_consumer_groups(self) -> None:
        streams = [
            settings.redis_stream_meeting_events,
            settings.redis_stream_transcript_chunks,
        ]
        for stream in streams:
            try:
                await self.client.xgroup_create(
                    stream,
                    settings.redis_consumer_group,
                    id="0",
                    mkstream=True,
                )
                logger.info("redis.group_created", stream=stream)
            except aioredis.ResponseError as e:
                if "BUSYGROUP" in str(e):
                    pass   # group already exists, fine
                else:
                    raise

    #Publish
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=0.5, max=4))
    async def publish_meeting_event(
        self,
        event_type: str,
        meeting_id: str,
        payload: dict[str, Any],
    ) -> str:
        message = {
            "event_type": event_type,
            "meeting_id": meeting_id,
            "payload": json.dumps(payload),
        }
        msg_id = await self.client.xadd(
            settings.redis_stream_meeting_events,
            message,
            maxlen=50_000,   # ~3 days of events at 10K/day, then trimmed
            approximate=True,
        )
        logger.info(
            "redis.event_published",
            stream=settings.redis_stream_meeting_events,
            event_type=event_type,
            meeting_id=meeting_id,
            msg_id=msg_id,
        )
        return msg_id

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=0.5, max=4))
    async def publish_transcript_chunk(
        self,
        meeting_id: str,
        chunk_data: dict[str, Any],
    ) -> str:
        message = {
            "meeting_id": meeting_id,
            "chunk": json.dumps(chunk_data),
        }
        msg_id = await self.client.xadd(
            settings.redis_stream_transcript_chunks,
            message,
            maxlen=200_000,
            approximate=True,
        )
        return msg_id

    #Consume
    async def consume_meeting_events(
        self,
        consumer_name: str,
        batch_size: int = 10,
        block_ms: Optional[int] = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """
        Yields (msg_id, parsed_message) tuples.
        Caller must call ack_message() after successful processing.
        Starts from pending (unacked) messages first, then new ones.
        """
        effective_block_ms = (
            settings.redis_block_ms if block_ms is None else block_ms
        )
        # First: process any pending messages (recovered from crash)
        pending = await self.client.xpending_range(
            settings.redis_stream_meeting_events,
            settings.redis_consumer_group,
            min="-",
            max="+",
            count=100,
            consumername=consumer_name,
        )
        if pending:
            logger.info("redis.recovering_pending", count=len(pending), consumer=consumer_name)
            for p in pending:
                msgs = await self.client.xclaim(
                    settings.redis_stream_meeting_events,
                    settings.redis_consumer_group,
                    consumer_name,
                    min_idle_time=5000,
                    message_ids=[p["message_id"]],
                )
                for msg_id, data in msgs:
                    yield msg_id, self._parse_message(data)

        # Then: consume new messages
        while True:
            results = await self.client.xreadgroup(
                groupname=settings.redis_consumer_group,
                consumername=consumer_name,
                streams={settings.redis_stream_meeting_events: ">"},
                count=batch_size,
                block=effective_block_ms,
            )
            if not results:
                await asyncio.sleep(0.1)
                continue
            for _stream, messages in results:
                for msg_id, data in messages:
                    yield msg_id, self._parse_message(data)

    async def ack_message(self, stream: str, msg_id: str) -> None:
        await self.client.xack(stream, settings.redis_consumer_group, msg_id)
        logger.debug("redis.ack", stream=stream, msg_id=msg_id)

    #Cache helpers (for deduplication + caching)
    async def set_cache(self, key: str, value: str, ttl_seconds: int = 3600) -> None:
        await self.client.setex(key, ttl_seconds, value)

    async def get_cache(self, key: str) -> Optional[str]:
        return await self.client.get(key)

    async def is_duplicate(self, event_id: str) -> bool:
        """Idempotency check — returns True if event already processed."""
        key = f"processed:{event_id}"
        result = await self.client.set(key, "1", nx=True, ex=86400)
        return result is None   # None means key already existed

    #Internal
    def _parse_message(self, data: dict) -> dict[str, Any]:
        parsed = dict(data)
        for key in ("payload", "chunk"):
            if key in parsed and isinstance(parsed[key], str):
                try:
                    parsed[key] = json.loads(parsed[key])
                except json.JSONDecodeError:
                    pass
        return parsed


# Singleton
_redis_manager: Optional[RedisStreamManager] = None


async def get_redis() -> RedisStreamManager:
    global _redis_manager
    if _redis_manager is None:
        _redis_manager = RedisStreamManager()
        await _redis_manager.connect()
    return _redis_manager