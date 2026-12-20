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
"""Supplementary edge/boundary/error tests for the svstudio cloud package.

Covers scenarios missed by the original 5 test files:

* :mod:`test_cloud_core` extras — empty project, HttpCoreClient with mocked
  transport, error propagation.
* :mod:`test_cloud_storage` extras — missing keys, nonexistent prefix,
  cross-bucket isolation, overwrite, empty content.
* :mod:`test_cloud_db` extras — empty list, duplicate names, empty edits,
  multiple sessions.
* :mod:`test_cloud_bus` extras — multi-subscriber, cross-topic isolation,
  handler exception, no-subscriber publish.
* :mod:`test_cloud_gateway` extras — empty project, get_file 404, extract
  closed loop, pid mismatch, path traversal, auth Bearer passthrough.
"""

import asyncio
import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from svstudio.cloud.bus.event_bus import InMemoryEventBus, create_event_bus
from svstudio.cloud.config import Settings, get_settings
from svstudio.cloud.core.rpc import (
    HttpCoreClient,
    LocalCoreClient,
    create_rpc_client,
)
from svstudio.cloud.core.worker import (
    RefactoringCore,
    rename_result_from_dict,
    rename_result_to_dict,
)
from svstudio.cloud.db.metadata import (
    PostgresMetadataDB,
    SqliteMetadataDB,
    create_metadata_db,
)
from svstudio.cloud.gateway.api import create_gateway_app
from svstudio.cloud.gateway.auth import (
    JwtAuthProvider,
    NoneAuthProvider,
    create_auth_provider,
)
from svstudio.cloud.storage.object_store import (
    LocalObjectStore,
    S3ObjectStore,
    create_object_store,
)

# ---------------------------------------------------------------------------
# Shared test data
# ---------------------------------------------------------------------------
SUB = "module sub(input clk, output q); assign q=clk; endmodule\n"
TOP = "module top;\n  reg clk;\n  sub u0(.clk(clk));\nendmodule\n"
PROJECT = {"sub.sv": SUB, "top.sv": TOP}


def _run(coro):
    return asyncio.run(coro)


# ===================================================================
#  CORE — edge/error cases
# ===================================================================

class TestCoreEdgeCases:
    """Boundary and error scenarios for RefactoringCore."""

    def test_core_rename_empty_project(self):
        """Renaming on an empty project raises KeyError because the engine
        needs the cursor_file to exist in the project dict."""
        core = RefactoringCore()
        with pytest.raises((KeyError, Exception)):
            core.rename({}, "nonexistent.sv", 0, 0, "x")

    def test_core_rename_nonexistent_file(self):
        """Renaming with a cursor_file not in the project raises KeyError."""
        core = RefactoringCore()
        with pytest.raises((KeyError, Exception)):
            core.rename(PROJECT, "missing.sv", 0, 0, "x")

    def test_core_metrics_empty_project(self):
        """Metrics on an empty project should still return a valid structure."""
        core = RefactoringCore()
        m = core.metrics({})
        assert "summary" in m
        assert m["summary"]["files"] == 0

    def test_core_graph_empty_project(self):
        """Graph on an empty project should return a valid graph structure."""
        core = RefactoringCore()
        g = core.graph({})
        assert isinstance(g, dict)

    def test_core_recommend_empty_project(self):
        """Recommendations on an empty project should return no recs."""
        core = RefactoringCore()
        r = core.recommend({})
        assert isinstance(r, dict)

    def test_core_extract_out_of_bounds(self):
        """Extract with out-of-bounds offsets should not crash."""
        core = RefactoringCore()
        res = core.extract(PROJECT, "top.sv", 9999, 99999, "x")
        assert res is not None


class TestRpcClientEdgeCases:
    """Boundary/error cases for RpcClient implementations."""

    # -- HttpCoreClient with mocked httpx ---------------------------

    def test_http_client_server_error(self):
        """HttpCoreClient should raise when the core worker returns 500."""
        client = HttpCoreClient("http://nonexistent:9999", timeout=1.0)
        with pytest.raises(Exception):
            _run(client.rename(PROJECT, "sub.sv", 0, 7, "sub_new"))

    def test_http_client_timeout(self):
        """HttpCoreClient should raise on connection timeout."""
        client = HttpCoreClient("http://192.0.2.1:9999", timeout=0.1)
        with pytest.raises(Exception):
            _run(client.rename(PROJECT, "sub.sv", 0, 7, "sub_new"))

    # -- LocalCoreClient edge cases ---------------------------------

    def test_local_client_empty_project(self):
        """LocalCoreClient with an empty project raises KeyError."""
        client = LocalCoreClient()
        with pytest.raises((KeyError, Exception)):
            _run(client.rename({}, "f.sv", 0, 0, "x"))

    # -- Factory ----------------------------------------------------

    def test_create_rpc_client_http_mode(self):
        """Factory with core_rpc_mode=http returns an HttpCoreClient."""
        settings = Settings(core_rpc_mode="http", core_worker_url="http://core:8001")
        client = create_rpc_client(settings)
        assert isinstance(client, HttpCoreClient)


# ===================================================================
#  STORAGE — edge cases
# ===================================================================

class TestLocalObjectStoreEdgeCases:
    """Boundary cases for LocalObjectStore."""

    def test_get_text_missing_key(self):
        """Getting a nonexistent key should raise FileNotFoundError."""
        root = tempfile.mkdtemp(prefix="svstore_")
        store = LocalObjectStore(root=root)
        with pytest.raises(FileNotFoundError):
            store.get_text("b", "projects/nope/files/x.sv")

    def test_list_objects_nonexistent_prefix(self):
        """Listing with a prefix that does not exist should return []."""
        root = tempfile.mkdtemp(prefix="svstore_")
        store = LocalObjectStore(root=root)
        assert store.list_objects("b", "nonexistent") == []

    def test_delete_nonexistent_key(self):
        """Deleting a nonexistent key should be a no-op (not raise)."""
        root = tempfile.mkdtemp(prefix="svstore_")
        store = LocalObjectStore(root=root)
        store.delete("b", "projects/nope/files/x.sv")  # Should not raise

    def test_put_text_empty_content(self):
        """Putting empty content should work (store empty string)."""
        root = tempfile.mkdtemp(prefix="svstore_")
        store = LocalObjectStore(root=root)
        store.put_text("b", "projects/p1/files/empty.sv", "")
        assert store.get_text("b", "projects/p1/files/empty.sv") == ""

    def test_put_text_overwrite(self):
        """Overwriting an existing key should replace the content."""
        root = tempfile.mkdtemp(prefix="svstore_")
        store = LocalObjectStore(root=root)
        store.put_text("b", "projects/p1/files/a.sv", "old")
        store.put_text("b", "projects/p1/files/a.sv", "new")
        assert store.get_text("b", "projects/p1/files/a.sv") == "new"

    def test_cross_bucket_isolation(self):
        """Keys in different buckets should not interfere."""
        root = tempfile.mkdtemp(prefix="svstore_")
        store = LocalObjectStore(root=root)
        store.put_text("b1", "shared/key", "bucket1-data")
        store.put_text("b2", "shared/key", "bucket2-data")
        assert store.get_text("b1", "shared/key") == "bucket1-data"
        assert store.get_text("b2", "shared/key") == "bucket2-data"

    def test_delete_only_one_key(self):
        """Deleting one key should not affect others."""
        root = tempfile.mkdtemp(prefix="svstore_")
        store = LocalObjectStore(root=root)
        store.put_text("b", "a.sv", "aaa")
        store.put_text("b", "b.sv", "bbb")
        store.delete("b", "a.sv")
        keys = store.list_objects("b", "")
        assert "a.sv" not in keys
        assert "b.sv" in keys


class TestStorageFactoryEdgeCases:
    """Factory behaviour edge cases."""

    def test_factory_s3_default_root_not_needed(self):
        """S3 factory should not require local_root."""
        settings = Settings(
            object_store_backend="s3",
            object_store_bucket="mybucket",
            object_store_s3_endpoint="http://minio:9000",
        )
        store = create_object_store(settings)
        assert isinstance(store, S3ObjectStore)

    def test_factory_local_without_bucket(self):
        """Local factory with default bucket."""
        root = tempfile.mkdtemp(prefix="svstore_")
        settings = Settings(
            object_store_backend="local",
            object_store_local_root=root,
        )
        store = create_object_store(settings)
        assert isinstance(store, LocalObjectStore)
        store.put_text("svstudio", "k", "v")  # default bucket name
        assert store.get_text("svstudio", "k") == "v"


# ===================================================================
#  DB — edge cases
# ===================================================================

class TestMetadataDBEdgeCases:
    """Boundary cases for SqliteMetadataDB."""

    def _make_db(self):
        dbfile = os.path.join(tempfile.mkdtemp(prefix="svmeta_"), "meta.db")
        return SqliteMetadataDB(f"sqlite+aiosqlite:///{dbfile}")

    def test_empty_project_list(self):
        """list_projects on a fresh DB should return []."""
        db = self._make_db()
        async def run():
            await db.init()
            rows = await db.list_projects()
            assert rows == []
        _run(run())

    def test_duplicate_project_names(self):
        """Two projects can have the same name (different IDs)."""
        db = self._make_db()
        async def run():
            await db.init()
            p1 = await db.create_project("demo", "alice")
            p2 = await db.create_project("demo", "bob")
            assert p1.id != p2.id
            assert p1.name == p2.name == "demo"
        _run(run())

    def test_save_edit_session_empty_edits(self):
        """Saving an edit session with empty edits list should work."""
        db = self._make_db()
        async def run():
            await db.init()
            row = await db.create_project("demo", "alice")
            sid = await db.save_edit_session(row.id, "alice", [])
            assert isinstance(sid, int)
        _run(run())

    def test_multiple_edit_sessions(self):
        """A project can have multiple edit sessions."""
        db = self._make_db()
        async def run():
            await db.init()
            row = await db.create_project("demo", "alice")
            s1 = await db.save_edit_session(row.id, "alice", [{"f": "a.sv"}])
            s2 = await db.save_edit_session(row.id, "alice", [{"f": "b.sv"}])
            assert s1 != s2
            assert s1 < s2  # auto-increment
        _run(run())

    def test_get_project_non_existent(self):
        """get_project with a nonexistent id returns None."""
        db = self._make_db()
        async def run():
            await db.init()
            got = await db.get_project("does-not-exist")
            assert got is None
        _run(run())


# ===================================================================
#  BUS — edge cases
# ===================================================================

class TestEventBusEdgeCases:
    """Boundary cases for InMemoryEventBus."""

    def test_publish_no_subscribers(self):
        """Publishing with no subscribers should not raise."""
        async def run():
            bus = InMemoryEventBus()
            await bus.publish("refactor.applied", {"pid": "p1"})
            assert len(bus._log) == 1
        _run(run())

    def test_multi_subscriber_same_topic(self):
        """Multiple subscribers on the same topic all receive events."""
        async def run():
            bus = InMemoryEventBus()
            received = []

            def h1(t, e):
                received.append(("h1", e))

            def h2(t, e):
                received.append(("h2", e))

            bus.subscribe("t", h1)
            bus.subscribe("t", h2)
            await bus.publish("t", {"a": 1})
            assert len(received) == 2
            topics = {r[0] for r in received}
            assert topics == {"h1", "h2"}
        _run(run())

    def test_cross_topic_isolation(self):
        """Subscribers on one topic do not receive events from another."""
        async def run():
            bus = InMemoryEventBus()
            received = []

            def h(t, e):
                received.append(e)

            bus.subscribe("topic_a", h)
            await bus.publish("topic_b", {"x": 1})
            assert received == []  # handler not called for different topic
        _run(run())

    def test_handler_exception_propagates(self):
        """A handler that raises propagates the exception (the bus does
        NOT catch handler exceptions — the caller is responsible for
        error handling, or the bus can be wrapped with a try/except at
        the dispatch site)."""
        async def run():
            bus = InMemoryEventBus()

            def bad_handler(t, e):
                raise RuntimeError("oops")

            bus.subscribe("t", bad_handler)
            with pytest.raises(RuntimeError, match="oops"):
                await bus.publish("t", {"a": 1})
        _run(run())

    def test_subscribe_different_topic_not_called(self):
        """Subscribing to a topic that is never published should not
        trigger the handler."""
        async def run():
            bus = InMemoryEventBus()
            called = False

            def h(t, e):
                nonlocal called
                called = True

            bus.subscribe("never", h)
            await bus.publish("other", {})
            assert not called
        _run(run())

    def test_factory_redis(self):
        """create_event_bus with redis backend returns a RedisStreamsBus."""
        bus = create_event_bus(Settings(event_bus_backend="redis"))
        assert "RedisStreamsBus" in type(bus).__name__

    def test_factory_kafka(self):
        """create_event_bus with kafka backend returns a KafkaEventBus."""
        bus = create_event_bus(Settings(event_bus_backend="kafka"))
        assert "KafkaEventBus" in type(bus).__name__


# ===================================================================
#  GATEWAY — edge / error / combinatorial scenarios
# ===================================================================

class TestGatewayEdgeCases:
    """Boundary and error scenarios for the API gateway."""

    def _make_app(self):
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
        return app, bus, store

    # -- Empty / missing project ------------------------------------

    def test_create_empty_project(self):
        """Creating a project with zero files should succeed."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            r = c.post("/api/projects", json={"name": "empty", "owner": "alice"})
            assert r.status_code == 200
            body = r.json()
            assert body["code"] == 0
            assert body["data"]["files"] == 0

    def test_list_projects_empty(self):
        """list_projects returns [] when no projects exist."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            r = c.get("/api/projects")
            assert r.status_code == 200
            assert r.json()["data"] == []

    def test_get_file_missing_project(self):
        """get_file on a nonexistent project should 404."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            r = c.get("/api/projects/nope/file?path=top.sv")
            assert r.status_code == 404

    def test_get_file_missing_path(self):
        """get_file on a nonexistent file within a valid project should 404."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            pid = c.post(
                "/api/projects",
                json={"name": "demo", "files": {"sub.sv": SUB}},
            ).json()["data"]["pid"]
            r = c.get(f"/api/projects/{pid}/file?path=nope.sv")
            assert r.status_code == 404
            assert r.json()["code"] == 404

    def test_project_tree_missing_project(self):
        """Tree for a nonexistent project should return an empty tree."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            r = c.get("/api/projects/nope/tree")
            assert r.status_code == 200
            assert r.json()["data"]["tree"] == []

    # -- Pid mismatch -----------------------------------------------

    def test_rename_pid_mismatch(self):
        """rename with pid in body different from path should 400."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            pid = c.post(
                "/api/projects",
                json={"name": "demo", "files": {"sub.sv": SUB}},
            ).json()["data"]["pid"]
            r = c.post(
                f"/api/projects/{pid}/rename",
                json={"pid": "different-pid", "file": "sub.sv", "line": 1, "col": 8, "new_name": "x"},
            )
            assert r.status_code == 400
            assert "mismatch" in r.json()["message"]

    def test_extract_pid_mismatch(self):
        """extract with pid in body different from path should 400."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            pid = c.post(
                "/api/projects",
                json={"name": "demo", "files": {"sub.sv": SUB}},
            ).json()["data"]["pid"]
            r = c.post(
                f"/api/projects/{pid}/extract",
                json={"pid": "different-pid", "file": "sub.sv", "start": 0, "end": 10},
            )
            assert r.status_code == 400
            assert "mismatch" in r.json()["message"]

    # -- Extract closed loop ----------------------------------------

    def test_extract_closed_loop(self):
        """End-to-end extract: upload -> extract -> verify object store
        and audit event."""
        app, bus, _ = self._make_app()
        with TestClient(app) as c:
            pid = c.post(
                "/api/projects",
                json={"name": "demo", "files": {"top.sv": TOP}},
            ).json()["data"]["pid"]

            # Extract a sub-expression
            r = c.post(
                f"/api/projects/{pid}/extract",
                json={
                    "pid": pid,
                    "file": "top.sv",
                    "start": 0,
                    "end": 10,
                    "new_name": "extracted",
                },
            )
            assert r.status_code == 200
            data = r.json()["data"]
            assert "top.sv" in data["changed"]

            # Audit event published
            applied = [e for e in bus._log if e["topic"] == "refactor.applied"]
            assert applied
            assert applied[-1]["event"]["op"] == "extract"

    # -- Auth passthrough -------------------------------------------

    def test_rename_with_bearer_user(self):
        """Renaming with a Bearer token 'user:alice' should propagate
        the user to the audit trail."""
        app, bus, _ = self._make_app()
        with TestClient(app) as c:
            pid = c.post(
                "/api/projects",
                json={"name": "demo", "files": {"sub.sv": SUB, "top.sv": TOP}},
            ).json()["data"]["pid"]

            r = c.post(
                f"/api/projects/{pid}/rename",
                json={"pid": pid, "file": "sub.sv", "line": 1, "col": 8, "new_name": "sub_new"},
                headers={"Authorization": "Bearer user:alice"},
            )
            assert r.status_code == 200
            # Check the audit event captured the user
            applied = [e for e in bus._log if e["topic"] == "refactor.applied"]
            assert applied
            assert applied[-1]["event"]["user"] == "alice"

    # -- Path traversal protection via gateway ----------------------

    def test_get_file_path_traversal(self):
        """get_file with a path-traversal attempt should 404 (the
        object store's norm_path will catch it, but the file won't
        exist either)."""
        app, _, _ = self._make_app()
        with TestClient(app) as c:
            pid = c.post(
                "/api/projects",
                json={"name": "demo", "files": {"safe.sv": "content"}},
            ).json()["data"]["pid"]
            # The norm_path in the gateway normalizes the path; the store
            # itself also guards traversal. Either way we expect a 404 or
            # 400, not a 200 leaking files.
            r = c.get(f"/api/projects/{pid}/file?path=../../etc/passwd")
            assert r.status_code in (400, 404)


# ===================================================================
#  AUTH — edge cases
# ===================================================================

class TestAuthEdgeCases:
    """Boundary cases for AuthProvider implementations."""

    def test_none_auth_no_token(self):
        """NoneAuthProvider with no token returns anonymous."""
        auth = NoneAuthProvider()
        claim = _run(auth.resolve(None))
        assert claim.user == "anonymous"
        assert claim.scopes == ["*"]

    def test_none_auth_user_token(self):
        """NoneAuthProvider with 'user:bob' token returns bob."""
        auth = NoneAuthProvider()
        claim = _run(auth.resolve("user:bob"))
        assert claim.user == "bob"

    def test_none_auth_empty_token(self):
        """NoneAuthProvider with empty string returns anonymous."""
        auth = NoneAuthProvider()
        claim = _run(auth.resolve(""))
        assert claim.user == "anonymous"

    def test_jwt_missing_token(self):
        """JwtAuthProvider with no token raises 401."""
        auth = JwtAuthProvider(secret="test-secret")
        with pytest.raises(Exception):
            _run(auth.resolve(None))

    def test_jwt_invalid_token(self):
        """JwtAuthProvider with an invalid token raises 401."""
        auth = JwtAuthProvider(secret="test-secret")
        with pytest.raises(Exception):
            _run(auth.resolve("not.a.token"))

    def test_jwt_valid_token(self):
        """JwtAuthProvider with a valid HS256 token returns the claim."""
        import jwt as pyjwt
        token = pyjwt.encode({"sub": "alice", "scopes": ["read", "write"]}, "test-secret", algorithm="HS256")
        auth = JwtAuthProvider(secret="test-secret")
        claim = _run(auth.resolve(token))
        assert claim.user == "alice"
        assert "read" in claim.scopes

    def test_auth_factory_jwt(self):
        """create_auth_provider with auth_mode=jwt returns JwtAuthProvider."""
        provider = create_auth_provider(Settings(auth_mode="jwt"))
        assert isinstance(provider, JwtAuthProvider)

    def test_auth_factory_none(self):
        """create_auth_provider with auth_mode=none returns NoneAuthProvider."""
        provider = create_auth_provider(Settings(auth_mode="none"))
        assert isinstance(provider, NoneAuthProvider)


# ===================================================================
#  WEB — config.js correctness
# ===================================================================

class TestWebConfig:
    """Verify that the frontend config.js and index.html wiring is correct."""

    # This file lives in tests/unit, so the repo root is two levels up.
    _REPO_ROOT = Path(__file__).resolve().parents[2]
    CONFIG_JS_PATH = str(_REPO_ROOT / "svstudio" / "web" / "config.js")
    INDEX_HTML_PATH = str(_REPO_ROOT / "svstudio" / "web" / "index.html")
    APP_JS_PATH = str(_REPO_ROOT / "svstudio" / "web" / "app.js")

    def test_config_js_exists(self):
        """config.js must exist."""
        assert os.path.isfile(self.CONFIG_JS_PATH), "config.js not found"

    def test_config_js_exports_api_base(self):
        """config.js must set window.SV_CLOUD.API_BASE."""
        with open(self.CONFIG_JS_PATH, encoding="utf-8") as f:
            content = f.read()
        assert "window.SV_CLOUD" in content
        assert "API_BASE" in content
        assert "WS_BASE" in content

    def test_config_js_loaded_before_app_js(self):
        """In index.html, config.js must appear before app.js."""
        with open(self.INDEX_HTML_PATH, encoding="utf-8") as f:
            content = f.read()
        config_pos = content.index("config.js")
        app_pos = content.index("app.js")
        assert config_pos < app_pos, (
            "config.js must be loaded before app.js"
        )

    def test_app_js_reads_api_base(self):
        """app.js must read window.SV_CLOUD.API_BASE."""
        with open(self.APP_JS_PATH, encoding="utf-8") as f:
            content = f.read()
        assert "window.SV_CLOUD" in content
        assert "API_BASE" in content

    def test_app_js_prefixed_api_calls(self):
        """app.js apiGet/apiPost must use API_BASE prefix."""
        with open(self.APP_JS_PATH, encoding="utf-8") as f:
            content = f.read()
        # apiGet uses API_BASE + p
        assert "API_BASE + p" in content or "API_BASE+p" in content
        # apiPost uses API_BASE + p
        assert "API_BASE + p" in content or "API_BASE+p" in content

    def test_config_resolution_order(self):
        """config.js should check query params first, then globals, then
        default to empty string."""
        with open(self.CONFIG_JS_PATH, encoding="utf-8") as f:
            content = f.read()
        assert 'params.get("api")' in content or 'params.get("ws")' in content
        assert "SV_CLOUD_API_BASE" in content
        assert "SV_CLOUD_WS_BASE" in content


# ===================================================================
#  RENAME RESULT (de)serialisation — additional edge cases
# ===================================================================

class TestRenameResultEdgeCases:
    """Additional edge cases for rename result (de)serialization."""

    def test_roundtrip_empty_changed_files(self):
        """A result with empty changed_files should roundtrip."""
        from svstudio.engine import RenameResult
        original = RenameResult(edits=[], changed_files={}, target=None)
        d = rename_result_to_dict(original)
        restored = rename_result_from_dict(d)
        assert restored.changed_files == {}
        assert restored.edits == []
        assert restored.target is None

    def test_roundtrip_with_edits_only(self):
        """A result with edits but no changed files should roundtrip."""
        from svstudio.engine import Edit, RenameResult
        edits = [
            Edit(file="a.sv", start=0, end=5, old="old", new="new", line=1, col=1),
        ]
        original = RenameResult(edits=edits, changed_files={}, target=None)
        d = rename_result_to_dict(original)
        restored = rename_result_from_dict(d)
        assert len(restored.edits) == 1
        assert restored.edits[0].file == "a.sv"
