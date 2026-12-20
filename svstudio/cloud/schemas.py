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
"""Pydantic request/response models and the unified API envelope.

Every gateway / core response uses the same envelope::

    {"code": int, "data": Any, "message": str}

``code == 0`` means success.  Non-2xx situations raise :class:`CloudError`,
which the gateway turns into the same envelope with the appropriate HTTP
status (see :mod:`svstudio.cloud.gateway.api`).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field


class CloudError(Exception):
    """Raised by gateway/core handlers; rendered as a uniform envelope.

    ``code`` is the application-level code (e.g. 404) and ``http_status`` the
    HTTP status line (e.g. 404).  They usually coincide but are kept separate
    so the envelope is stable even when several HTTP statuses map to one code.
    """

    def __init__(self, code: int, message: str, http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def _envelope(data: Any = None, message: str = "ok", code: int = 0) -> Dict[str, Any]:
    return {"code": code, "data": data, "message": message}


def ok(data: Any = None, message: str = "ok") -> Dict[str, Any]:
    """Build a success envelope."""
    return _envelope(data=data, message=message, code=0)


# --------------------------------------------------------------------------
# Gateway HTTP request models
# --------------------------------------------------------------------------
class CreateProjectRequest(BaseModel):
    """Upload a project's files (``rel_path`` -> ``content``) to the cloud."""

    name: str = "unnamed"
    owner: str = "anonymous"
    files: Dict[str, str] = Field(default_factory=dict)


class RenameRequest(BaseModel):
    """A rename request (line/col are 1-based, Monaco-style)."""

    pid: str
    file: str
    line: int
    col: int
    new_name: str


class ExtractRequest(BaseModel):
    """An extract-variable request (byte offsets, 0-based)."""

    pid: str
    file: str
    start: int
    end: int
    new_name: Optional[str] = None


# --------------------------------------------------------------------------
# Core HTTP request models (used by RpcClient <-> Core worker)
# --------------------------------------------------------------------------
class CoreProjectRequest(BaseModel):
    project: Dict[str, str]


class CoreRenameRequest(BaseModel):
    project: Dict[str, str]
    cursor_file: str
    row: int          # 0-based
    col: int          # 0-based
    new_name: str


class CoreExtractRequest(BaseModel):
    project: Dict[str, str]
    file: str
    start: int
    end: int
    new_name: Optional[str] = None


__all__ = [
    "CloudError",
    "ok",
    "CreateProjectRequest",
    "RenameRequest",
    "ExtractRequest",
    "CoreProjectRequest",
    "CoreRenameRequest",
    "CoreExtractRequest",
]
