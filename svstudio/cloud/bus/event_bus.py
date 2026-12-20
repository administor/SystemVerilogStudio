# ============================================================================
# SystemVerilogStudio
# Copyright (c) 2026 Simon. All Rights Reserved By Simon.
# Author: Simon
# Version: 0.1.0
# Developed: 2026-12
# Contact: 1470240938@qq.com
# License: Non-commercial use only. Commercial use requires permission.
# Notice: Developed with the assistance of AI. Development is in progress.
# ============================================================================
"""Event-bus abstraction (data plane).

Every refactor operation (rename / extract) publishes an audit event through
the bus.  P0 keeps an in-memory log; the same boundary is satisfied by Redis
Streams (near-cloud) and Kafka (real cloud).  Consumers are intentionally
light in P0 (audit logging only) — this is the seam for P2 event-sourcing.

Implementations
---------------
* :class:`InMemoryEventBus` — asyncio in-process (P0 local default, zero deps).
* :class:`RedisStreamsBus` — ``redis.asyncio`` (lazy import).
* :class:`KafkaEventBus` — ``aiokafka`` (lazy import).

``redis`` / ``aiokafka`` are imported lazily, so a local run never touches them.
"""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Protocol, runtime_checkable

from ..config import Settings


@runtime_checkable
class EventBus(Protocol):
    """Publish/subscribe for refactor audit events."""

    async def publish(self, topic: str, event: dict) -> None: ...

    def subscribe(self, topic: str, handler: Callable) -> None: ...

    async def start(self) -> None:
        """Optional lifecycle hook (connect producers/consumers)."""  # noqa: D401

    async def stop(self) -> None:
        """Optional lifecycle hook (disconnect)."""


Handler = Callable[..., Any]


class InMemoryEventBus:
    """Process-local event bus; also keeps an append-only event log."""

    def __init__(self):
        self._handlers: Dict[str, List[Handler]] = defaultdict(list)
        self._log: List[Dict[str, Any]] = []

    def subscribe(self, topic: str, handler: Handler) -> None:
        self._handlers[topic].append(handler)

    async def publish(self, topic: str, event: dict) -> None:
        self._log.append({"topic": topic, "event": event})
        for handler in list(self._handlers.get(topic, [])):
            if asyncio.iscoroutinefunction(handler):
                await handler(topic, event)
            else:
                handler(topic, event)

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None


class RedisStreamsBus:
    """Redis Streams event bus (near-cloud local alternative).

    Publisher side is implemented; the consumer side is a P0 placeholder
    (subscribe raises NotImplementedError) — enough to record audit events.
    """

    def __init__(self, url: str, topic: str = "svstudio.refactor"):
        self._url = url
        self._topic = topic
        self._redis = None

    def _client(self):
        import redis.asyncio as aioredis  # lazy import

        if self._redis is None:
            self._redis = aioredis.from_url(self._url)
        return self._redis

    def subscribe(self, topic: str, handler: Handler) -> None:
        # Consumer wiring is out of scope for P0 (audit record is the goal).
        raise NotImplementedError("RedisStreamsBus consumer not wired in P0")

    async def publish(self, topic: str, event: dict) -> None:
        await self._client().xadd(self._topic, {"topic": topic, "event": json.dumps(event)})

    async def start(self) -> None:
        self._client()

    async def stop(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()


class KafkaEventBus:
    """Kafka event bus (real cloud).

    Publisher side is implemented; the consumer side is a P0 placeholder.
    """

    def __init__(self, brokers: str, topic: str = "svstudio.refactor"):
        self._brokers = brokers
        self._topic = topic
        self._producer = None

    def _make_producer(self):
        from aiokafka import AIOKafkaProducer  # lazy import

        return AIOKafkaProducer(bootstrap_servers=self._brokers)

    def subscribe(self, topic: str, handler: Handler) -> None:
        raise NotImplementedError("KafkaEventBus consumer not wired in P0")

    async def publish(self, topic: str, event: dict) -> None:
        producer = self._make_producer()
        await producer.start()
        try:
            await producer.send_and_wait(self._topic, json.dumps(event).encode("utf-8"))
        finally:
            await producer.stop()

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None


def create_event_bus(settings: Settings) -> EventBus:
    """Factory: pick an implementation from :class:`Settings`."""
    if settings.event_bus_backend == "redis":
        return RedisStreamsBus(
            url=settings.event_bus_redis_url, topic=settings.event_bus_kafka_topic
        )
    if settings.event_bus_backend == "kafka":
        return KafkaEventBus(
            brokers=settings.event_bus_kafka_brokers, topic=settings.event_bus_kafka_topic
        )
    return InMemoryEventBus()


__all__ = [
    "EventBus",
    "InMemoryEventBus",
    "RedisStreamsBus",
    "KafkaEventBus",
    "create_event_bus",
]
