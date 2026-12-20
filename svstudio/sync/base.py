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
"""Document Operation model + SyncTransport port (ROADMAP §9).

See docs/INTERFACES.md §5 / §6.
"""
from __future__ import annotations

import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional


class OpType(str, Enum):
    INSERT = "insert"
    DELETE = "delete"
    REPLACE = "replace"


@dataclass
class DocumentOperation:
    file: str
    type: OpType
    start_byte: int  # 0-based
    end_byte: int  # 0-based; == start for pure insert
    text: str = ""  # new text (empty for delete)
    version: int = 0  # per-file monotonic version vector
    author: str = "local"  # local | user-id (collaboration)
    op_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.file,
            "type": self.type.value,
            "start_byte": self.start_byte,
            "end_byte": self.end_byte,
            "text": self.text,
            "version": self.version,
            "author": self.author,
            "op_id": self.op_id,
            "ts": self.ts,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DocumentOperation":
        return cls(
            file=str(d["file"]),
            type=OpType(str(d["type"])),
            start_byte=int(d["start_byte"]),
            end_byte=int(d["end_byte"]),
            text=str(d.get("text", "")),
            version=int(d.get("version", 0)),
            author=str(d.get("author", "local")),
            op_id=str(d.get("op_id", "")),
            ts=float(d.get("ts", 0.0)),
        )


class SyncTransport(ABC):
    """Port for document-sync transport (another adapter dimension).

    Implementations: LocalTransport (loopback, no network),
    WebSocketTransport (cloud collaboration — future)."""

    @abstractmethod
    def send(self, op: DocumentOperation) -> None:
        """Push a local operation to peers / persistence."""

    @abstractmethod
    def subscribe(self, callback: Callable[[DocumentOperation], None]) -> None:
        """Receive remote operations (decoupled from presence)."""

    @abstractmethod
    def close(self) -> None:
        ...
