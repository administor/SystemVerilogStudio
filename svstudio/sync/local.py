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
"""Local loopback transport — no network, preserves the operation model.

Used today; swapping in WebSocketTransport later requires zero changes to the
document model or to any extension/adapter (ROADMAP §4.3 reuse guarantee).
"""
from __future__ import annotations

from typing import Callable, List

from .base import DocumentOperation, SyncTransport


class LocalTransport(SyncTransport):
    def __init__(self) -> None:
        self._subs: List[Callable[[DocumentOperation], None]] = []

    def send(self, op: DocumentOperation) -> None:
        # Loopback: immediately echo to local subscribers (e.g. undo stack,
        # indexer). No remote peers, no persistence — that's the cloud's job.
        for cb in self._subs:
            cb(op)

    def subscribe(self, callback: Callable[[DocumentOperation], None]) -> None:
        self._subs.append(callback)

    def close(self) -> None:
        self._subs.clear()
