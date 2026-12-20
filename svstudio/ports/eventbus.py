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
"""EventBus — 事件总线端口（数据面 / 协同感知通道）。

审计事件、协同 presence、云端通知都经此 port 发布-订阅。
本地用 :class:`InProcessEventBus`；近云用 Redis Streams；真云用 Kafka——
三者同构，调用方零改动。``cloud.bus.EventBus`` 结构性满足本协议（runtime_checkable）。

注意：publish 为协程（与云端总线的异步语义一致）。本地同步处理由
``InProcessEventBus`` 在循环内直接派发；云端实现 await 即可。
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Dict, List, Protocol, runtime_checkable


@runtime_checkable
class EventBus(Protocol):
    """Publish/subscribe for refactor audit + collaboration awareness events."""

    async def publish(self, topic: str, event: dict) -> None: ...

    def subscribe(self, topic: str, handler: Callable) -> None: ...

    async def start(self) -> None:
        """Optional lifecycle hook (connect producers/consumers)."""

    async def stop(self) -> None:
        """Optional lifecycle hook (disconnect)."""


class InProcessEventBus:
    """Process-local event bus; also keeps an append-only event log.

    The default bus for local / single-process runs. Satisfies ``EventBus`` and
    is what ``LocalCollaborationSession`` / ``StudioKernel`` use out of the box.
    """

    def __init__(self) -> None:
        self._handlers: Dict[str, List[Callable]] = {}
        self._log: List[Dict[str, Any]] = []

    def subscribe(self, topic: str, handler: Callable) -> None:
        self._handlers.setdefault(topic, []).append(handler)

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
