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
"""RefactoringCore: a thin, algorithm-agnostic wrapper around the existing
svstudio engine / analysis / graph / recommend modules.

This module is **intentionally a leaf** in the cloud dependency graph: it
imports only the existing engine code and :mod:`svstudio.cloud.schemas`.
It MUST NOT import ``storage`` / ``db`` / ``bus`` / ``gateway`` so it can be
unit-tested and deployed identically on a developer laptop and in the cloud.

Design rule (ADR-001 "wrap, do not rewrite"): the core only *forwards* to the
existing algorithms.  ``rename`` calls :meth:`SVEngine.rename` (pure in-memory
computation, never touches disk); ``extract`` calls
:meth:`SVEngine.extract_variable` (also pure); ``metrics`` / ``graph`` /
``recommend`` forward to the existing analysis / graph / recommend modules.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, FastAPI

from svstudio.analysis import analyze_project, summarize
from svstudio.engine import Edit, RenameKind, RenameResult, SVEngine, Target
from svstudio.graph import build_graph
from svstudio.recommend import recommend_project, recommend_to_json

from ..schemas import CoreExtractRequest, CoreProjectRequest, CoreRenameRequest, ok


# --------------------------------------------------------------------------
# RenameResult (de)serialization — shared with RpcClient (httpx transport)
# --------------------------------------------------------------------------
def _target_to_dict(t: Optional[Target]) -> Optional[dict]:
    if t is None:
        return None
    return {
        "kind": t.kind.value,
        "old_name": t.old_name,
        "scope_file": t.scope_file,
        "scope_start": t.scope_start,
        "scope_end": t.scope_end,
        "project_wide": t.project_wide,
        "enclosing_kind": t.enclosing_kind,
    }


def _target_from_dict(d: Optional[dict]) -> Optional[Target]:
    if not d:
        return None
    return Target(
        kind=RenameKind(d["kind"]),
        old_name=d["old_name"],
        scope_file=d.get("scope_file", ""),
        scope_start=d.get("scope_start", 0),
        scope_end=d.get("scope_end", 0),
        project_wide=d.get("project_wide", False),
        enclosing_kind=d.get("enclosing_kind"),
    )


def rename_result_to_dict(r: RenameResult) -> dict:
    """Serialize a :class:`RenameResult` to a JSON-friendly dict."""
    return {
        "changed_files": r.changed_files,
        "edits": [
            {
                "file": e.file,
                "start": e.start,
                "end": e.end,
                "old": e.old,
                "new": e.new,
                "line": e.line,
                "col": e.col,
            }
            for e in r.edits
        ],
        "target": _target_to_dict(r.target),
    }


def rename_result_from_dict(d: dict) -> RenameResult:
    """Reconstruct a :class:`RenameResult` from a dict produced by
    :func:`rename_result_to_dict`."""
    edits = [
        Edit(
            file=e["file"],
            start=e["start"],
            end=e["end"],
            old=e["old"],
            new=e["new"],
            line=e["line"],
            col=e["col"],
        )
        for e in d.get("edits", [])
    ]
    return RenameResult(
        edits=edits,
        changed_files=d.get("changed_files", {}) or {},
        target=_target_from_dict(d.get("target")),
    )


# --------------------------------------------------------------------------
# The core
# --------------------------------------------------------------------------
class RefactoringCore:
    """Wraps the existing svstudio engine and feature modules.

    The engine instance is created once and reused across calls (its init
    loads the tree-sitter grammar, which is the only mildly expensive step).
    """

    def __init__(self, backend: str = "auto"):
        self.backend = backend
        self.engine = SVEngine(backend=backend)

    # -- rename / extract (pure computation, never writes to disk) ---------
    def rename(
        self,
        project: Dict[str, str],
        cursor_file: str,
        row: int,
        col: int,
        new_name: str,
    ) -> RenameResult:
        """Pure cross-file rename. Delegates straight to ``SVEngine.rename``."""
        return self.engine.rename(project, cursor_file, row, col, new_name)

    def extract(
        self,
        project: Dict[str, str],
        file: str,
        start: int,
        end: int,
        new_name: Optional[str] = None,
    ) -> RenameResult:
        """Pure extract-variable. Delegates to ``SVEngine.extract_variable``."""
        return self.engine.extract_variable(project, file, start, end, new_name)

    # -- read-only analytics ----------------------------------------------
    def metrics(self, project: Dict[str, str]) -> dict:
        """Per-scope complexity report (webapp-compatible JSON shape)."""
        m = analyze_project(project)
        files = {
            f: {
                "scopes": [s.__dict__ for s in fm.scopes],
                "file_cc": fm.file_cc,
                "file_nloc": fm.file_nloc,
            }
            for f, fm in m.items()
        }
        return {"files": files, "summary": summarize(m)}

    def graph(self, project: Dict[str, str]) -> dict:
        """Design graph (module / interface / class / package)."""
        return build_graph(project).to_json()

    def recommend(self, project: Dict[str, str]) -> dict:
        """Refactoring recommendations (rule-based)."""
        return recommend_to_json(recommend_project(project))


# A module-level singleton used by the in-process core HTTP app.
default_core = RefactoringCore()


# --------------------------------------------------------------------------
# Core HTTP API (the worker surface).  Routes are mounted under ``/core`` by
# the gateway / standalone core server, so the full paths are ``/core/rename``
# etc.  Responses use the unified envelope; ``data`` carries the payload.
# --------------------------------------------------------------------------
core_router = APIRouter()


@core_router.post("/rename")
async def api_rename(req: CoreRenameRequest):
    result = default_core.rename(
        req.project, req.cursor_file, req.row, req.col, req.new_name
    )
    return ok(data=rename_result_to_dict(result))


@core_router.post("/extract")
async def api_extract(req: CoreExtractRequest):
    result = default_core.extract(
        req.project, req.file, req.start, req.end, req.new_name
    )
    return ok(data=rename_result_to_dict(result))


@core_router.post("/metrics")
async def api_metrics(req: CoreProjectRequest):
    return ok(data=default_core.metrics(req.project))


@core_router.post("/graph")
async def api_graph(req: CoreProjectRequest):
    return ok(data=default_core.graph(req.project))


@core_router.post("/recommend")
async def api_recommend(req: CoreProjectRequest):
    return ok(data=default_core.recommend(req.project))


def create_core_app(settings=None) -> FastAPI:
    """Build the standalone Refactoring Core worker ASGI app.

    ``settings`` is accepted for signature symmetry (the worker itself is
    stateless w.r.t. config) and ignored.
    """
    app = FastAPI(title="svstudio Refactoring Core", version="0.1.0")
    app.include_router(core_router)

    @app.get("/healthz")
    async def _healthz():
        return {"status": "ok", "role": "core"}

    return app


__all__ = [
    "RefactoringCore",
    "rename_result_to_dict",
    "rename_result_from_dict",
    "core_router",
    "create_core_app",
    "default_core",
]
