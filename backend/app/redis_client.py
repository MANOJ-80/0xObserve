from __future__ import annotations

import json
import logging
from asyncio import sleep
from typing import AsyncIterator

from redis import asyncio as redis_async

from .config import settings
from .schemas import StreamEvent

logger = logging.getLogger(__name__)
redis_client = redis_async.from_url(settings.redis_url, decode_responses=True) if settings.redis_url else None


async def publish_event(event: StreamEvent) -> None:
    if redis_client is None:
        return
    try:
        await redis_client.publish(settings.stream_channel, json.dumps(event.model_dump(), default=str))
    except Exception:
        logger.exception("Failed to publish Redis event")


async def stream_events() -> AsyncIterator[str]:
    if redis_client is None:
        yield ": connected\n\n"
        while True:
            await sleep(15)
            yield ": heartbeat\n\n"

    pubsub = redis_client.pubsub()
    await pubsub.subscribe(settings.stream_channel)
    try:
        yield ": connected\n\n"
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            yield f"data: {message['data']}\n\n"
    finally:
        await pubsub.unsubscribe(settings.stream_channel)
        close_pubsub = getattr(pubsub, "aclose", None)
        if close_pubsub is not None:
            await close_pubsub()
        else:
            await pubsub.close()


async def close_redis() -> None:
    if redis_client is not None:
        await redis_client.aclose()


async def check_redis() -> bool:
    if redis_client is None:
        return False
    await redis_client.ping()
    return True
