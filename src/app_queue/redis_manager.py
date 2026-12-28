"""
Redis Streams wrapper.
Producers push events; consumers in the agent orchestrator read them.
Consumer groups ensure each event is processed exactly once even with
multiple workers running.
"""

import asyncio
import json
from datetime import datetime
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
        self.last_poll_at: Optional[str] = None

    async def connect(self) -> None:
        socket_timeout = max(45.0, (settings.redis_block_ms / 1000.0) + 15.0)
        self._client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            max_connections=20,
            socket_connect_timeout=10,
            socket_timeout=socket_timeout,
            socket_keepalive=True,
            health_check_interval=30,
            retry_on_timeout=True,
        )
        await self._client.ping()
        from urllib.parse import urlparse

        parsed = urlparse(settings.redis_url)
        safe_target = f"{parsed.scheme}://{parsed.hostname or ''}:{parsed.port or ''}"
        logger.info("redis.connected", target=safe_target, socket_timeout=socket_timeout)
        await self._ensure_consumer_groups()

    async def reconnect(self) -> None:
        """Close any stale connection pool and establish a fresh Redis connection."""
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:
                pass
            self._client = None
        await self.connect()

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
        stale_idle_ms: int = 120_000,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """
        Yields (msg_id, parsed_message) tuples.
        Caller must call ack_message() after successful processing.
        Recovers pending messages from this consumer immediately and claims stale
        unacked messages left behind by crashed/restarted workers.
        """
        effective_block_ms = (
            settings.redis_block_ms if block_ms is None else block_ms
        )
        # First: recover pending messages across ALL consumers in the group
        # so events abandoned by previous random-UUID workers are reclaimed.
        pending = await self.client.xpending_range(
            settings.redis_stream_meeting_events,
            settings.redis_consumer_group,
            min="-",
            max="+",
            count=100,
        )
        if pending:
            recovered = 0
            for p in pending:
                owner = p.get("consumer")
                idle_ms = int(p.get("time_since_delivered") or 0)
                min_idle = 5_000 if owner == consumer_name else stale_idle_ms
                if idle_ms < min_idle:
                    continue
                msgs = await self.client.xclaim(
                    settings.redis_stream_meeting_events,
                    settings.redis_consumer_group,
                    consumer_name,
                    min_idle_time=min_idle,
                    message_ids=[p["message_id"]],
                )
                for msg_id, data in msgs:
                    recovered += 1
                    yield msg_id, self._parse_message(data)
            if recovered:
                logger.info("redis.recovering_pending", count=recovered, consumer=consumer_name)

        # Then: consume new messages
        while True:
            try:
                results = await self.client.xreadgroup(
                    groupname=settings.redis_consumer_group,
                    consumername=consumer_name,
                    streams={settings.redis_stream_meeting_events: ">"},
                    count=batch_size,
                    block=effective_block_ms,
                )
            except aioredis.ResponseError as exc:
                if "NOGROUP" in str(exc):
                    logger.warning("redis.nogroup_recreating", stream=settings.redis_stream_meeting_events)
                    await self._ensure_consumer_groups()
                    continue
                raise
            self.last_poll_at = datetime.utcnow().isoformat() + "Z"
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