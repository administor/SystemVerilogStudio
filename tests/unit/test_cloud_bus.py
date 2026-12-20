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
"""Tests for the event-bus abstraction (InMemory default; factory)."""

import asyncio

from svstudio.cloud.bus.event_bus import (
    InMemoryEventBus,
    create_event_bus,
)
from svstudio.cloud.config import Settings


def test_in_memory_bus_publish_subscribe():
    async def run():
        bus = InMemoryEventBus()
        received = []

        def handler(topic, event):
            received.append((topic, event))

        bus.subscribe("refactor.applied", handler)
        await bus.publish("refactor.applied", {"pid": "p1"})
        await bus.publish("refactor.applied", {"pid": "p2"})

        assert len(received) == 2
        assert received[0][1]["pid"] == "p1"
        assert received[1][1]["pid"] == "p2"
        # The audit log captured both events.
        assert len(bus._log) == 2

    asyncio.run(run())


def test_in_memory_bus_async_handler():
    async def run():
        bus = InMemoryEventBus()
        seen = []

        async def handler(topic, event):
            seen.append(event)

        bus.subscribe("t", handler)
        await bus.publish("t", {"a": 1})
        assert seen == [{"a": 1}]

    asyncio.run(run())


def test_factory_memory():
    bus = create_event_bus(Settings(event_bus_backend="memory"))
    assert isinstance(bus, InMemoryEventBus)
