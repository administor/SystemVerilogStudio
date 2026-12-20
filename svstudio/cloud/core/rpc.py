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
"""RpcClient: abstraction over a :class:`RefactoringCore`.

Two implementations are provided:

* :class:`LocalCoreClient` — calls a :class:`RefactoringCore` in the same
  process (the default for the single-process P0 deployment).
* :class:`HttpCoreClient` — talks to a remote core worker over HTTP (used when
  ``SV_CLOUD_CORE_RPC_MODE=http`` and the core is a separate Pod/container).

Both expose the same async surface so the gateway can swap them freely.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Protocol, runtime_checkable

import httpx

from svstudio.engine import RenameResult

from ..config import Settings
from .worker import RefactoringCore, rename_result_from_dict, rename_result_to_dict


@runtime_checkable
class RpcClient(Protocol):
    """Transport-agnostic refactoring core interface used by the gateway."""

    async def rename(
        self, project: Dict[str, str], cursor_file: str, row: int, col: int, new_name: str
    ) -> RenameResult: ...

    async def extract(
        self, project: Dict[str, str], file: str, start: int, end: int, new_name: Optional[str]
    ) -> RenameResult: ...

    async def metrics(self, project: Dict[str, str]) -> Dict[str, Any]: ...

    async def graph(self, project: Dict[str, str]) -> Dict[str, Any]: ...

    async def recommend(self, project: Dict[str, str]) -> Dict[str, Any]: ...


class LocalCoreClient:
    """In-process client: forwards directly to a :class:`RefactoringCore`."""

    def __init__(self, core: Optional[RefactoringCore] = None):
        self._core = core or RefactoringCore()

    async def rename(self, project, cursor_file, row, col, new_name) -> RenameResult:
        return self._core.rename(project, cursor_file, row, col, new_name)

    async def extract(self, project, file, start, end, new_name) -> RenameResult:
        return self._core.extract(project, file, start, end, new_name)

    async def metrics(self, project) -> Dict[str, Any]:
        return self._core.metrics(project)

    async def graph(self, project) -> Dict[str, Any]:
        return self._core.graph(project)

    async def recommend(self, project) -> Dict[str, Any]:
        return self._core.recommend(project)


class HttpCoreClient:
    """Remote client: calls a core worker over HTTP (``httpx``).

    ``base_url`` should point at the worker root that serves the core routes,
    e.g. ``http://core:8001`` (routes are ``/rename``, ``/extract``, ...).
    """

    def __init__(self, base_url: str, timeout: float = 30.0):
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    async def rename(self, project, cursor_file, row, col, new_name) -> RenameResult:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                self._base + "/rename",
                json={
                    "project": project,
                    "cursor_file": cursor_file,
                    "row": row,
                    "col": col,
                    "new_name": new_name,
                },
            )
            resp.raise_for_status()
            return rename_result_from_dict(resp.json()["data"])

    async def extract(self, project, file, start, end, new_name) -> RenameResult:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                self._base + "/extract",
                json={
                    "project": project,
                    "file": file,
                    "start": start,
                    "end": end,
                    "new_name": new_name,
                },
            )
            resp.raise_for_status()
            return rename_result_from_dict(resp.json()["data"])

    async def metrics(self, project) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(self._base + "/metrics", json={"project": project})
            resp.raise_for_status()
            return resp.json()["data"]

    async def graph(self, project) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(self._base + "/graph", json={"project": project})
            resp.raise_for_status()
            return resp.json()["data"]

    async def recommend(self, project) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(self._base + "/recommend", json={"project": project})
            resp.raise_for_status()
            return resp.json()["data"]


def create_rpc_client(settings: Settings) -> RpcClient:
    """Pick a client implementation from :class:`Settings`."""
    if settings.core_rpc_mode == "http":
        return HttpCoreClient(settings.core_worker_url)
    return LocalCoreClient()


__all__ = [
    "RpcClient",
    "LocalCoreClient",
    "HttpCoreClient",
    "create_rpc_client",
]
