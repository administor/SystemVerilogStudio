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
"""API gateway / BFF (P0).

Responsibilities
----------------
* Auth middleware (``AuthProvider``) — resolves the caller's :class:`Claim`.
* Project bootstrap & read APIs (upload, list, tree, file fetch).
* The **rename / extract closed loop**:

  1. ``auth.resolve(token)``                       -> :class:`Claim`
  2. read project files from the ``ObjectStore``   -> in-memory ``Dict[str,str]``
  3. ``core.rename(project, ...)``                 -> :class:`RenameResult`
     (the gateway converts 1-based line/col -> 0-based before calling core)
  4. write changed files back to the ``ObjectStore``
  5. ``meta.save_edit_session(...)``               -> audit row
  6. ``bus.publish("refactor.applied", event)``   -> audit event (P0 placeholder)

All responses use the unified envelope ``{code, data, message}``.  Errors raise
:class:`CloudError`, rendered into the same envelope by the registered handler.

Dependency note: the gateway is allowed to depend on ``core`` / ``storage`` /
``db`` / ``bus`` / ``auth``.  It MUST NOT be imported by ``core`` (leaf rule).
"""

from __future__ import annotations

import datetime as _dt
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from svstudio.util import norm_path

from ..bus.event_bus import EventBus, create_event_bus
from ..config import Settings, get_settings
from ..core.rpc import RpcClient, create_rpc_client
from ..db.metadata import MetadataDB, create_metadata_db
from ..schemas import (
    CloudError,
    CreateProjectRequest,
    ExtractRequest,
    RenameRequest,
    _envelope,
    ok,
)
from ..storage.object_store import ObjectStore, create_object_store
from .auth import AuthProvider, Claim, create_auth_provider

# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
PROJECTS_PREFIX = "projects"  # object-store key namespace


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def _files_prefix(pid: str) -> str:
    return f"{PROJECTS_PREFIX}/{pid}/files"


def _load_project(store: ObjectStore, bucket: str, pid: str) -> Dict[str, str]:
    """Read all project files from the object store into a ``{rel: text}`` dict."""
    prefix = _files_prefix(pid)
    project: Dict[str, str] = {}
    for key in store.list_objects(bucket, prefix):
        rel = key[len(prefix):].lstrip("/")
        if not rel:
            continue
        project[norm_path(rel)] = store.get_text(bucket, key)
    return project


def _build_tree(paths: List[str]) -> List[Dict[str, Any]]:
    """Turn a flat list of ``rel`` paths into a nested file tree."""
    root: Dict[str, Any] = {"children": {}}

    def node(path: str) -> Dict[str, Any]:
        return root["children"].setdefault(
            path,
            {"name": path, "type": "dir", "path": path, "children": {}},
        )

    for p in paths:
        parts = p.split("/")
        parent = root
        for i, part in enumerate(parts):
            is_file = i == len(parts) - 1
            child = parent["children"].get(part)
            if child is None:
                child = {
                    "name": part,
                    "type": "file" if is_file else "dir",
                    "path": "/".join(parts[: i + 1]),
                    "children": {},
                }
                parent["children"][part] = child
            parent = child

    def to_list(d: Dict[str, Any]) -> List[Dict[str, Any]]:
        children = sorted(
            d["children"].values(),
            key=lambda c: (c["type"] != "dir", c["name"]),
        )
        out: List[Dict[str, Any]] = []
        for c in children:
            item = {"name": c["name"], "type": c["type"], "path": c["path"]}
            if c["type"] == "dir":
                item["children"] = to_list(c)
            out.append(item)
        return out

    return to_list(root)


def _extract_bearer(request: Request) -> Optional[str]:
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        return header[len("Bearer "):].strip()
    return None


async def _resolve_claim(request: Request) -> Claim:
    auth: AuthProvider = request.app.state.auth
    token = _extract_bearer(request)
    return await auth.resolve(token)


# --------------------------------------------------------------------------
# Router (handlers pull collaborators from app.state, so the router can be
# module-level while instances are injected by create_gateway_app).
# --------------------------------------------------------------------------
gw_router = APIRouter()


@gw_router.get("/healthz")
async def healthz() -> Dict[str, Any]:
    return {"status": "ok", "sv_cloud": "p0"}


@gw_router.get("/ws")
async def ws_placeholder() -> Any:
    # Reserved WebSocket endpoint (real-time collaboration is P2).  P0 returns
    # 426 to make the "not enabled" status explicit.
    raise CloudError(426, "websocket endpoint reserved, not enabled in P0", http_status=426)


@gw_router.post("/api/projects")
async def create_project(request: Request, req: CreateProjectRequest) -> Any:
    store: ObjectStore = request.app.state.store
    meta: MetadataDB = request.app.state.meta
    bucket: str = request.app.state.bucket
    claim: Claim = await _resolve_claim(request)

    row = await meta.create_project(req.name or "unnamed", req.owner or claim.user)
    for rel, content in (req.files or {}).items():
        store.put_text(bucket, f"{_files_prefix(row.id)}/{norm_path(rel)}", content)
    return ok(
        data={
            "pid": row.id,
            "name": row.name,
            "owner": row.owner,
            "files": len(req.files or {}),
        }
    )


@gw_router.get("/api/projects")
async def list_projects(request: Request) -> Any:
    meta: MetadataDB = request.app.state.meta
    await _resolve_claim(request)
    rows = await meta.list_projects()
    return ok(
        data=[
            {"pid": r.id, "name": r.name, "owner": r.owner, "created_at": r.created_at}
            for r in rows
        ]
    )


@gw_router.get("/api/projects/{pid}/tree")
async def project_tree(request: Request, pid: str) -> Any:
    store: ObjectStore = request.app.state.store
    bucket: str = request.app.state.bucket
    await _resolve_claim(request)

    keys = store.list_objects(bucket, _files_prefix(pid))
    paths = [k[len(_files_prefix(pid)):].lstrip("/") for k in keys if k.strip("/")]
    return ok(data={"pid": pid, "tree": _build_tree(paths)})


@gw_router.get("/api/projects/{pid}/file")
async def get_file(request: Request, pid: str, path: str) -> Any:
    store: ObjectStore = request.app.state.store
    bucket: str = request.app.state.bucket
    await _resolve_claim(request)

    key = f"{_files_prefix(pid)}/{norm_path(path)}"
    try:
        content = store.get_text(bucket, key)
    except FileNotFoundError:
        raise CloudError(404, f"file not found: {path}", http_status=404)
    return ok(data={"path": norm_path(path), "content": content})


@gw_router.post("/api/projects/{pid}/rename")
async def rename(request: Request, pid: str, req: RenameRequest) -> Any:
    store: ObjectStore = request.app.state.store
    meta: MetadataDB = request.app.state.meta
    bus: EventBus = request.app.state.bus
    core: RpcClient = request.app.state.core
    bucket: str = request.app.state.bucket
    claim: Claim = await _resolve_claim(request)

    if req.pid != pid:
        raise CloudError(400, "pid in path/body mismatch", http_status=400)

    project = _load_project(store, bucket, pid)
    if not project:
        raise CloudError(404, f"project {pid} has no files", http_status=404)

    # 1-based (Monaco) -> 0-based (engine) at the boundary.
    result = await core.rename(
        project, norm_path(req.file), req.line - 1, req.col - 1, req.new_name
    )

    if result.target is None:
        return ok(data={"changed": [], "edits": []},
                   message="nothing to rename at that location")

    # Write changed files back to the object store.
    for f, new_text in result.changed_files.items():
        store.put_text(bucket, f"{_files_prefix(pid)}/{norm_path(f)}", new_text)

    edits = [
        {"file": e.file, "old": e.old, "new": e.new, "line": e.line, "col": e.col}
        for e in result.edits
    ]
    await meta.save_edit_session(pid, claim.user, edits)

    event = {
        "pid": pid,
        "user": claim.user,
        "op": "rename",
        "old_name": result.target.old_name if result.target else None,
        "new_name": req.new_name,
        "changed": list(result.changed_files.keys()),
        "ts": _now_iso(),
    }
    await bus.publish("refactor.applied", event)

    return ok(data={"changed": list(result.changed_files.keys()), "edits": edits})


@gw_router.post("/api/projects/{pid}/extract")
async def extract(request: Request, pid: str, req: ExtractRequest) -> Any:
    store: ObjectStore = request.app.state.store
    meta: MetadataDB = request.app.state.meta
    bus: EventBus = request.app.state.bus
    core: RpcClient = request.app.state.core
    bucket: str = request.app.state.bucket
    claim: Claim = await _resolve_claim(request)

    if req.pid != pid:
        raise CloudError(400, "pid in path/body mismatch", http_status=400)

    project = _load_project(store, bucket, pid)
    if not project:
        raise CloudError(404, f"project {pid} has no files", http_status=404)

    result = await core.extract(
        project, norm_path(req.file), req.start, req.end, req.new_name
    )
    if not result.changed_files:
        return ok(data={"changed": []}, message="extract produced no changes")

    for f, new_text in result.changed_files.items():
        store.put_text(bucket, f"{_files_prefix(pid)}/{norm_path(f)}", new_text)

    edits = [{"file": e.file, "old": e.old, "new": e.new} for e in result.edits]
    await meta.save_edit_session(pid, claim.user, edits)
    await bus.publish(
        "refactor.applied",
        {
            "pid": pid,
            "user": claim.user,
            "op": "extract",
            "changed": list(result.changed_files.keys()),
            "ts": _now_iso(),
        },
    )
    return ok(data={"changed": list(result.changed_files.keys())})


# --------------------------------------------------------------------------
# App factory
# --------------------------------------------------------------------------
def create_gateway_app(
    settings: Optional[Settings] = None,
    *,
    core_client: Optional[RpcClient] = None,
    object_store: Optional[ObjectStore] = None,
    metadata_db: Optional[MetadataDB] = None,
    event_bus: Optional[EventBus] = None,
    auth_provider: Optional[AuthProvider] = None,
) -> FastAPI:
    """Build the gateway ASGI app.

    Collaborators are built from ``settings`` unless explicitly injected
    (which is what the end-to-end tests do, to pin everything to local
    in-memory / temp backends).
    """
    settings = settings or get_settings()
    auth = auth_provider or create_auth_provider(settings)
    store = object_store or create_object_store(settings)
    meta = metadata_db or create_metadata_db(settings)
    bus = event_bus or create_event_bus(settings)
    core = core_client or create_rpc_client(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Bring up data-plane collaborators that need a connection.
        try:
            if hasattr(meta, "init"):
                await meta.init()
        except Exception:
            pass
        try:
            if hasattr(bus, "start"):
                await bus.start()
        except Exception:
            pass
        yield
        try:
            if hasattr(bus, "stop"):
                await bus.stop()
        except Exception:
            pass

    app = FastAPI(title="svstudio Cloud Gateway (P0)", version="0.1.0", lifespan=lifespan)

    # Inject collaborators + settings onto app.state for the handlers.
    app.state.auth = auth
    app.state.store = store
    app.state.meta = meta
    app.state.bus = bus
    app.state.core = core
    app.state.bucket = settings.object_store_bucket
    app.state.settings = settings

    # Uniform envelope for errors.
    @app.exception_handler(CloudError)
    async def _handle_cloud_error(request: Request, exc: CloudError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=_envelope(code=exc.code, message=exc.message),
        )

    app.include_router(gw_router)

    # Mount the Refactoring Core worker in-process (dev convenience; in
    # ``http`` RPC mode the gateway would call a remote worker instead, but
    # the in-process mount remains available).
    from ..core.worker import create_core_app

    app.mount("/core", create_core_app(settings))

    return app


__all__ = ["create_gateway_app"]
