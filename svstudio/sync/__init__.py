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
"""Sync (collaboration) seam package (ROADMAP §9).

The buffer is expressed as OPERATIONS (insert/delete/replace with byte offsets
and a version vector), not just full snapshots. This is the seam that lets the
IDE add cloud collaboration later WITHOUT a rewrite: swap LocalTransport for a
WebSocketTransport that carries the same DocumentOperation.

Presence (remote cursors/selection) travels on a SEPARATE channel and is NEVER
part of the document model. Hybrid-authority model (ROADMAP §4.2): local
operation convergence now; cloud adds ordering/persistence/permissions later.
"""
from .base import (
    DocumentOperation,
    OpType,
    SyncTransport,
)
from .local import LocalTransport

__all__ = [
    "DocumentOperation", "OpType", "SyncTransport", "LocalTransport",
]
