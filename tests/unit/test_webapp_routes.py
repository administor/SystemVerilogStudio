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
"""Lock test for the webapp route-table dispatch (ARCHITECTURE-CORE step 5).

The previous 35+ ``if route ==`` god-handler chain was replaced by a thin
dispatch layer over ``_GET_ROUTES`` / ``_POST_ROUTES`` / ``_PUT_ROUTES``. These
tests pin the contract so the refactor cannot silently drift:

* every route-table entry points at a real ``Handler._r_*`` method,
* unknown routes return 404,
* routes that require a project/root return 400 before one is opened,
* built-in routes are still reachable through the new dispatcher,
* extension-contributed routes win over built-in ones (pluggability).
"""

import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import svstudio.webapp as webapp
from svstudio.webapp import Handler, load_project


def _make_project():
    root = tempfile.mkdtemp(prefix="svroute_")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write("module top; endmodule\n")
    return root


def _start():
    root = _make_project()
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{port}"


def _get(base, p):
    return json.loads(urllib.request.urlopen(base + p).read())


def _post(base, p, body):
    req = urllib.request.Request(
        base + p, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    return json.loads(urllib.request.urlopen(req).read())


def test_route_table_handlers_all_exist():
    for name, routes in (
        ("GET", webapp._GET_ROUTES),
        ("POST", webapp._POST_ROUTES),
        ("PUT", webapp._PUT_ROUTES),
    ):
        for path, (require, handler) in routes.items():
            assert hasattr(Handler, handler), \
                f"{name} {path} -> {handler} does not exist on Handler"
            assert require in (None, "root", "project"), \
                f"{name} {path} has invalid require={require!r}"


def test_pick_folder_returns_null_dict():
    """GET /api/pick_folder is the pure-web fallback: it must answer 200 with
    root=null (no native picker in server mode) and must NEVER crash or invoke
    the broken cross-thread create_file_dialog path (2026-07-26 fix)."""
    server, base = _start()
    try:
        r = _get(base, "/api/pick_folder")
        assert r == {"root": None}, r
    finally:
        server.shutdown()


def test_unknown_route_returns_404():
    server, base = _start()
    try:
        for call in (_get,):
            try:
                call(base, "/api/__nope__")
                assert False, "expected HTTPError 404"
            except urllib.error.HTTPError as e:
                assert e.code == 404
        try:
            _post(base, "/api/__nope__", {})
            assert False, "expected HTTPError 404"
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        server.shutdown()


def test_project_guard_without_project():
    # No open project: the dispatcher's guard must reject project/root routes.
    webapp.STATE["root"] = None
    webapp.STATE["project"] = None
    webapp.STATE["db"] = None
    webapp.STATE["config"] = None
    webapp.STATE["index"] = None
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        try:
            _get(base, "/api/metrics")
            assert False, "expected HTTPError 400"
        except urllib.error.HTTPError as e:
            assert e.code == 400
            assert json.loads(e.read())["error"] == "project not opened"
        try:
            _post(base, "/api/rename", {"file": "x.sv"})
            assert False, "expected HTTPError 400"
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        server.shutdown()


def test_builtin_routes_reachable_through_dispatcher():
    server, base = _start()
    try:
        v = _get(base, "/api/version")
        assert v["version"] == "0.1.0" and v["name"] == "SystemVerilogStudio"
        s = _get(base, "/api/status")
        assert s["ok"] is True and bool(s["root"])
        ext = _get(base, "/api/extensions")
        assert "commands" in ext and "views" in ext
        tools = _get(base, "/api/tools")
        assert "iverilog" in tools["tools"]
    finally:
        server.shutdown()


def test_extension_route_priority():
    # An extension-contributed route must win over any built-in one.
    class _Route:
        def handler(self, ctx, payload):
            return {"ext": "yes", "payload": payload}

    class _Ctx:
        def get_route(self, method, path):
            if method == "POST" and path == "/api/chat":
                return _Route()
            return None

    prev = webapp._EXT_CTX
    webapp._EXT_CTX = _Ctx()
    server, base = _start()
    try:
        r = _post(base, "/api/chat", {"message": "hi"})
        assert r == {"ext": "yes", "payload": {"message": "hi"}}
    finally:
        server.shutdown()
        webapp._EXT_CTX = prev


def test_open_indexes_top_level_svstudio_project_files(tmp_path):
    """Open indexes only top-level *.svstudio files and marks them in the tree."""
    server, base = _start()
    try:
        (tmp_path / "demo.svstudio").write_text("{}", encoding="utf-8")
        (tmp_path / "top.sv").write_text("module top; endmodule\n", encoding="utf-8")
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "nested.svstudio").write_text("{}", encoding="utf-8")
        r = _post(base, "/api/open", {"root": str(tmp_path)})
        assert os.path.normcase(r.get("root")) == os.path.normcase(str(tmp_path))
        assert "demo.svstudio" in (r.get("project_files") or [])
        assert "nested.svstudio" not in (r.get("project_files") or [])
    finally:
        server.shutdown()
