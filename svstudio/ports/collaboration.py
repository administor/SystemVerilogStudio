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
"""CollaborationSessionPort — 云端协同开发的高层端口（坐在 SyncTransport 之上）。

``SyncTransport`` 只负责"操作字节流的收发"；本端口负责多人的**协同编排**：

* 进 / 退房间（join / leave）
* presence / awareness（他人光标、选区 —— 走独立通道，绝不混入文档模型）
* 本地操作的发布 + 远端操作的收敛回调（publish_local_op / on_remote_op）
* 权限 / 用户在线状态（presence / on_presence）

本地单用户用 :class:`LocalCollaborationSession`（pass-through）；云端用
:class:`WebSocketCollaborationSession`（注入 WebSocket ``SyncTransport`` + 云端
presence 总线）。两者同构，IDE 在本地与云端之间切换零改动。

设计铁律（呼应架构总纲）：
* 文档模型（``DocumentOperation``）与 presence 严格分离（见 ``sync/base.py``）。
* 收敛策略本地先做（hybrid-authority），云端加排序 / 持久化 / 权限（ROADMAP §4.2）。
* 会话只依赖端口（``SyncTransport`` + ``EventBus``），不依赖具体 IDE。
"""

from __future__ import annotations

import asyncio
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from ..sync.base import DocumentOperation, SyncTransport
from ..sync.local import LocalTransport
from .eventbus import EventBus, InProcessEventBus


@dataclass
class UserPresence:
    """Awareness state of one participant (never part of the document model)."""

    user: str
    color: str = "#888888"
    cursor_file: Optional[str] = None
    cursor_byte: int = 0
    selection_start: int = 0
    selection_end: int = 0
    last_seen: float = field(default_factory=time.time)


class CollaborationSessionPort(ABC):
    """Multi-user collaboration orchestration (cloud-co-dev seam)."""

    @abstractmethod
    def join(self, room: str, user: Optional[str] = None) -> None:
        ...

    @abstractmethod
    def leave(self) -> None:
        ...

    @abstractmethod
    def publish_local_op(self, op: DocumentOperation) -> None:
        """Push a local edit through the transport."""

    @abstractmethod
    def on_remote_op(self, cb: Callable[[DocumentOperation], None]) -> None:
        """Receive remote edits (decoupled from presence)."""

    @abstractmethod
    def update_presence(self, presence: UserPresence) -> None:
        """Broadcast / record our awareness state."""

    @abstractmethod
    def presence(self) -> List[UserPresence]:
        """Current known participants (including self)."""

    @abstractmethod
    def on_presence(self, cb: Callable[[List[UserPresence]], None]) -> None:
        """React to awareness changes."""

    @abstractmethod
    def close(self) -> None:
        ...


class LocalCollaborationSession(CollaborationSessionPort):
    """Single-user / local loopback collaboration session (default).

    Local ops echo back through ``LocalTransport`` to subscribers (undo stack,
    indexer, …); presence holds only the local user. The surface is identical to
    the cloud session, so the IDE switches local<->cloud with zero code change.
    """

    def __init__(
        self,
        transport: Optional[SyncTransport] = None,
        bus: Optional[EventBus] = None,
        user: str = "local",
    ) -> None:
        self._transport = transport or LocalTransport()
        self._bus = bus or InProcessEventBus()
        self._user = user
        self._room: Optional[str] = None
        self._remote_cbs: List[Callable[[DocumentOperation], None]] = []
        self._presence_cbs: List[Callable[[List[UserPresence]], None]] = []
        self._peers: Dict[str, UserPresence] = {}
        self._transport.subscribe(self._on_op)

    def join(self, room: str, user: Optional[str] = None) -> None:
        self._room = room
        if user:
            self._user = user

    def leave(self) -> None:
        self._room = None

    def _on_op(self, op: DocumentOperation) -> None:
        for cb in self._remote_cbs:
            cb(op)

    def publish_local_op(self, op: DocumentOperation) -> None:
        op.author = op.author or self._user
        self._transport.send(op)

    def on_remote_op(self, cb: Callable[[DocumentOperation], None]) -> None:
        self._remote_cbs.append(cb)

    def update_presence(self, presence: UserPresence) -> None:
        self._peers[presence.user] = presence
        for cb in self._presence_cbs:
            cb(list(self._peers.values()))

    def presence(self) -> List[UserPresence]:
        return list(self._peers.values())

    def on_presence(self, cb: Callable[[List[UserPresence]], None]) -> None:
        self._presence_cbs.append(cb)

    def close(self) -> None:
        self._transport.close()
        self._peers.clear()


class WebSocketCollaborationSession(CollaborationSessionPort):
    """Cloud collaboration session (P1+ seam).

    Inject a WebSocket ``SyncTransport`` (carrying ``DocumentOperation`` frames)
    and a cloud presence ``EventBus``. This class only *orchestrates*: local ops
    go out via the transport, remote ops come back through it, and presence
    crosses via the bus. Multi-peer convergence + permissions live on the cloud
    side (CRDT/OT service + auth) — deliberately left there; the local interface
    is frozen, so switching is zero-change.

    Even with a single peer it is functional locally: ``publish_local_op`` and
    ``on_remote_op`` work through the injected transport; ``update_presence``
    publishes to the bus (best-effort, non-blocking) and notifies local observers.
    """

    def __init__(
        self,
        transport: SyncTransport,
        bus: EventBus,
        user: str = "local",
        room: str = "",
    ) -> None:
        self._transport = transport
        self._bus = bus
        self._user = user
        self._room = room
        self._remote_cbs: List[Callable[[DocumentOperation], None]] = []
        self._presence_cbs: List[Callable[[List[UserPresence]], None]] = []
        self._peers: Dict[str, UserPresence] = {}
        self._transport.subscribe(self._on_op)
        self._bus.subscribe("presence", self._on_presence_event)

    def join(self, room: str, user: Optional[str] = None) -> None:
        self._room = room
        if user:
            self._user = user

    def leave(self) -> None:
        self._room = None

    def _on_op(self, op: DocumentOperation) -> None:
        for cb in self._remote_cbs:
            cb(op)

    def _on_presence_event(self, topic: str, event: dict) -> None:
        p = event.get("presence")
        if isinstance(p, UserPresence):
            self._peers[p.user] = p
            for cb in self._presence_cbs:
                cb(list(self._peers.values()))

    def publish_local_op(self, op: DocumentOperation) -> None:
        op.author = op.author or self._user
        self._transport.send(op)

    def on_remote_op(self, cb: Callable[[DocumentOperation], None]) -> None:
        self._remote_cbs.append(cb)

    def update_presence(self, presence: UserPresence) -> None:
        self._peers[presence.user] = presence
        # Best-effort, non-blocking publish to the cloud presence bus.
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.ensure_future(
                    self._bus.publish("presence", {"presence": presence})
                )
            else:
                loop.run_until_complete(
                    self._bus.publish("presence", {"presence": presence})
                )
        except RuntimeError:
            pass  # no event loop running; presence stays local-only
        for cb in self._presence_cbs:
            cb(list(self._peers.values()))

    def presence(self) -> List[UserPresence]:
        return list(self._peers.values())

    def on_presence(self, cb: Callable[[List[UserPresence]], None]) -> None:
        self._presence_cbs.append(cb)

    def close(self) -> None:
        self._transport.close()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.ensure_future(self._bus.stop())
            else:
                loop.run_until_complete(self._bus.stop())
        except RuntimeError:
            pass
        self._peers.clear()
