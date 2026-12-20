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
"""End-to-end test of the API gateway closed loop (all-local backends).

Drives the gateway with ``TestClient`` using LocalObjectStore + SQLite +
InMemoryEventBus + NoneAuthProvider + LocalCoreClient — i.e. the default P0
single-process deployment with **no external services**.

Covers: project upload, tree, file fetch, the rename closed loop
(read -> core.rename -> write-back -> meta -> event), and the health endpoint.
"""

import os
import tempfile

from fastapi.testclient import TestClient

from svstudio.cloud.bus.event_bus import InMemoryEventBus
from svstudio.cloud.config import Settings
from svstudio.cloud.core.rpc import LocalCoreClient
from svstudio.cloud.db.metadata import SqliteMetadataDB
from svstudio.cloud.gateway.api import create_gateway_app
from svstudio.cloud.gateway.auth import NoneAuthProvider
from svstudio.cloud.storage.object_store import LocalObjectStore

# A 2-file project: renaming the ``sub`` module must propagate to ``top``.
SUB = "module sub(input clk, output q); assign q=clk; endmodule\n"
TOP = "module top;\n  reg clk;\n  sub u0(.clk(clk));\nendmodule\n"


def _make_app():
    root = tempfile.mkdtemp(prefix="svgw_store_")
    dbfile = os.path.join(tempfile.mkdtemp(prefix="svgw_db_"), "meta.db")
    store = LocalObjectStore(root=root, bucket="svstudio")
    meta = SqliteMetadataDB(f"sqlite+aiosqlite:///{dbfile}")
    bus = InMemoryEventBus()
    auth = NoneAuthProvider()
    core = LocalCoreClient()
    settings = Settings(
        cloud_env="local",
        object_store_backend="local",
        object_store_local_root=root,
        object_store_bucket="svstudio",
        metadata_db_url=f"sqlite+aiosqlite:///{dbfile}",
        event_bus_backend="memory",
        auth_mode="none",
        core_rpc_mode="local",
    )
    app = create_gateway_app(
        settings,
        core_client=core,
        object_store=store,
        metadata_db=meta,
        event_bus=bus,
        auth_provider=auth,
    )
    return app, bus


def test_healthz():
    app, _ = _make_app()
    with TestClient(app) as c:
        r = c.get("/healthz")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_rename_closed_loop():
    app, bus = _make_app()
    with TestClient(app) as c:
        # 1) upload a project
        r = c.post(
            "/api/projects",
            json={"name": "demo", "owner": "alice", "files": {"sub.sv": SUB, "top.sv": TOP}},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["code"] == 0
        pid = body["data"]["pid"]
        assert body["data"]["files"] == 2

        # 2) list + tree
        lst = c.get("/api/projects")
        assert lst.json()["data"][0]["pid"] == pid

        tree = c.get(f"/api/projects/{pid}/tree")
        names = [n["name"] for n in tree.json()["data"]["tree"]]
        assert "sub.sv" in names and "top.sv" in names

        # 3) fetch a file
        f = c.get(f"/api/projects/{pid}/file?path=top.sv")
        assert "sub u0" in f.json()["data"]["content"]

        # 4) rename (1-based Monaco coords: line 1, col 8 on "module sub")
        r = c.post(
            f"/api/projects/{pid}/rename",
            json={"pid": pid, "file": "sub.sv", "line": 1, "col": 8, "new_name": "sub_new"},
        )
        assert r.status_code == 200
        data = r.json()["data"]
        assert "sub.sv" in data["changed"]
        assert "top.sv" in data["changed"]

        # 5) the changed file was written back to the object store
        refreshed = c.get(f"/api/projects/{pid}/file?path=top.sv")
        assert "sub_new u0" in refreshed.json()["data"]["content"]
        refreshed_sub = c.get(f"/api/projects/{pid}/file?path=sub.sv")
        assert "module sub_new" in refreshed_sub.json()["data"]["content"]

        # 6) audit event published on the bus
        applied = [e for e in bus._log if e["topic"] == "refactor.applied"]
        assert applied, "expected a refactor.applied audit event"
        assert applied[0]["event"]["new_name"] == "sub_new"


def test_rename_nothing_at_location():
    app, _ = _make_app()
    with TestClient(app) as c:
        pid = c.post(
            "/api/projects",
            json={"name": "demo", "files": {"top.sv": TOP, "sub.sv": SUB}},
        ).json()["data"]["pid"]
        r = c.post(
            f"/api/projects/{pid}/rename",
            json={"pid": pid, "file": "top.sv", "line": 2, "col": 3, "new_name": "zzz"},
        )
        assert r.status_code == 200
        assert r.json()["data"]["changed"] == []


def test_rename_missing_project_404():
    app, _ = _make_app()
    with TestClient(app) as c:
        r = c.post(
            f"/api/projects/nope/rename",
            json={"pid": "nope", "file": "x.sv", "line": 1, "col": 1, "new_name": "y"},
        )
        assert r.status_code == 404
        assert r.json()["code"] == 404


def test_ws_reserved_426():
    app, _ = _make_app()
    with TestClient(app) as c:
        r = c.get("/ws")
        assert r.status_code == 426


def test_core_mounted_in_process():
    app, _ = _make_app()
    with TestClient(app) as c:
        r = c.post(
            "/core/rename",
            json={
                "project": {"sub.sv": SUB, "top.sv": TOP},
                "cursor_file": "sub.sv",
                "row": 0,
                "col": 7,
                "new_name": "sub_new",
            },
        )
        assert r.status_code == 200
        assert "sub_new" in r.json()["data"]["changed_files"]["top.sv"]
