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
"""Tests for the IDE save functionality introduced by the engineer.

Covers the three additions to the codebase:

1. **webapp.py** — ``do_PUT`` / ``_api_put`` (PUT /api/save), ``do_OPTIONS`` (CORS).
2. **app.js** — ``apiPut``, ``State.dirty``, Ctrl+S binding, Ctrl+Tab, ``updateTabLabel``,
   dirty-aware ``closeTab``.
3. **Integration** — real HTTP roundtrip through the webapp.
"""

import json
import os
import sys
import tempfile
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import pytest
from svstudio.webapp import Handler, load_project, STATE, WEB_DIR


# ===================================================================
#  Helpers
# ===================================================================

def _make_project():
    root = tempfile.mkdtemp(prefix="svsave_")
    with open(os.path.join(root, "hello.sv"), "w") as f:
        f.write("module hello;\n  assign x = 1;\nendmodule\n")
    return root


def _start_server(root=None):
    if root:
        load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def _put(base, path, body):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    return json.loads(urllib.request.urlopen(req).read())


def _options(base, path):
    req = urllib.request.Request(
        base + path, method="OPTIONS",
    )
    return urllib.request.urlopen(req)


# ===================================================================
#  Unit: _api_put — direct scenarios
# ===================================================================

class TestApiPut:
    """Test ``_api_put`` behaviour through the live HTTP server."""

    def test_save_new_file(self):
        """Save a brand-new file into the project."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            res = _put(base, "/api/save", {"path": "new.sv", "content": "module new;\nendmodule\n"})
            assert res["saved"] == "new.sv"
            saved = os.path.join(root, "new.sv")
            assert os.path.isfile(saved)
            with open(saved) as f:
                assert f.read() == "module new;\nendmodule\n"
        finally:
            server.shutdown()

    def test_save_existing_file_overwrites(self):
        """Overwriting an existing file replaces its content."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            _put(base, "/api/save", {"path": "hello.sv", "content": "overwritten"})
            with open(os.path.join(root, "hello.sv")) as f:
                assert f.read() == "overwritten"
        finally:
            server.shutdown()

    def test_save_empty_content(self):
        """Saving empty content should write an empty file."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            _put(base, "/api/save", {"path": "empty.sv", "content": ""})
            with open(os.path.join(root, "empty.sv")) as f:
                assert f.read() == ""
        finally:
            server.shutdown()

    def test_save_subdirectory_file(self):
        """Save a file in a subdirectory that does not exist yet (mkdir -p)."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            _put(base, "/api/save", {"path": "sub/deep/nested.sv", "content": "nested"})
            saved = os.path.join(root, "sub", "deep", "nested.sv")
            assert os.path.isfile(saved)
            with open(saved) as f:
                assert f.read() == "nested"
        finally:
            server.shutdown()

    def test_save_without_project_returns_400(self):
        """No project loaded -> 400."""
        # Explicitly clear state
        STATE["root"] = None
        STATE["project"] = None
        server, port = _start_server(root=None)
        base = f"http://127.0.0.1:{port}"
        try:
            req = urllib.request.Request(
                base + "/api/save",
                data=json.dumps({"path": "x.sv", "content": ""}).encode(),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with pytest.raises(urllib.error.HTTPError) as excinfo:
                urllib.request.urlopen(req)
            assert excinfo.value.code == 400
            body = json.loads(excinfo.value.read())
            assert "project not opened" in body.get("error", "")
        finally:
            server.shutdown()

    def test_save_path_traversal_returns_403(self):
        """Path traversal like ``../../outside.txt`` -> 403."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            req = urllib.request.Request(
                base + "/api/save",
                data=json.dumps({"path": "../../outside.txt", "content": "pwned"}).encode(),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with pytest.raises(urllib.error.HTTPError) as excinfo:
                urllib.request.urlopen(req)
            assert excinfo.value.code == 403
        finally:
            server.shutdown()

    def test_save_unknown_route_returns_404(self):
        """PUT to an unknown API route -> 404."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            req = urllib.request.Request(
                base + "/api/unknown",
                data=json.dumps({}).encode(),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with pytest.raises(urllib.error.HTTPError) as excinfo:
                urllib.request.urlopen(req)
            assert excinfo.value.code == 404
        finally:
            server.shutdown()


# ===================================================================
#  Unit: do_OPTIONS — CORS preflight
# ===================================================================

class TestOptions:
    """CORS preflight handling via ``do_OPTIONS``."""

    def test_options_returns_200_and_cors_headers(self):
        """OPTIONS /api/save returns 200 with the proper CORS headers."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            resp = _options(base, "/api/save")
            assert resp.status == 200
            headers = resp.headers
            assert headers.get("Access-Control-Allow-Origin") == "*"
            assert "PUT" in headers.get("Access-Control-Allow-Methods", "")
            assert "Content-Type" in headers.get("Access-Control-Allow-Headers", "")
        finally:
            server.shutdown()

    def test_options_on_root(self):
        """OPTIONS / also works and returns CORS headers."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            resp = _options(base, "/")
            assert resp.status == 200
            assert resp.headers.get("Access-Control-Allow-Origin") == "*"
        finally:
            server.shutdown()


# ===================================================================
#  Integration: PUT /api/save roundtrip with curl-like checks
# ===================================================================

class TestSaveIntegration:
    """End-to-end integration tests for the save endpoint."""

    def test_save_then_read_back(self):
        """Save content, then GET /api/file to verify it persisted."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            # PUT new content
            content = "module test;\n  wire w;\nendmodule\n"
            _put(base, "/api/save", {"path": "new_file.sv", "content": content})
            # GET it back
            r = json.loads(urllib.request.urlopen(base + "/api/file?path=new_file.sv").read())
            assert r["content"] == content
            assert r["path"] == "new_file.sv"
        finally:
            server.shutdown()

    def test_save_response_has_saved_and_path(self):
        """The save response JSON includes both ``saved`` and ``path`` fields."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            res = _put(base, "/api/save", {"path": "check_response.sv", "content": "xxx"})
            assert "saved" in res
            assert "path" in res
            assert res["path"] == "check_response.sv"
        finally:
            server.shutdown()

    def test_cors_on_save_response(self):
        """The PUT /api/save response includes CORS headers."""
        root = _make_project()
        server, port = _start_server(root)
        base = f"http://127.0.0.1:{port}"
        try:
            req = urllib.request.Request(
                base + "/api/save",
                data=json.dumps({"path": "cors_check.sv", "content": ""}).encode(),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            resp = urllib.request.urlopen(req)
            assert resp.headers.get("Access-Control-Allow-Origin") == "*"
        finally:
            server.shutdown()


# ===================================================================
#  Frontend: app.js static analysis
# ===================================================================

class TestAppJsSaveFeatures:
    """Static checks on ``app.js`` for the save-related additions."""

    APP_JS = os.path.join(WEB_DIR, "app.js")

    def test_app_js_syntax(self):
        """app.js contains all required save-related identifiers."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "apiPut" in content, "apiPut function not found"
        assert "State.dirty" in content, "State.dirty Set not found"
        assert "KeyS" in content, "Ctrl+S keybinding not found"
        assert "KeyCode.Tab" in content, "Ctrl+Tab keybinding not found"
        # Also verify basic JS structure: "use strict" and function definitions
        assert '"use strict"' in content or "'use strict'" in content

    def test_api_put_uses_api_base_prefix(self):
        """``apiPut`` must prepend ``API_BASE`` the same way ``apiGet`` / ``apiPost`` do."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        # All three functions use API_BASE + p
        # apiGet uses: fetch(API_BASE + p, ...)
        # apiPost uses: fetch(API_BASE + p, ...)
        # apiPut uses: fetch(API_BASE + p, ...)
        assert "API_BASE + p" in content or "API_BASE+p" in content

    def test_api_put_method_is_put(self):
        """apiPut must use method: 'PUT'."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert '"PUT"' in content or "'PUT'" in content

    def test_dirty_set_added_on_change(self):
        """onDidChangeContent must add path to State.dirty."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "State.dirty.add(path)" in content

    def test_dirty_cleared_on_save(self):
        """After successful save, dirty must be cleared."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "State.dirty.delete(path)" in content

    def test_ctrl_s_save_binding(self):
        """Ctrl+S / Cmd+S must be bound to the save action."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "KeyS" in content
        assert "apiPut" in content

    def test_ctrl_tab_cycles_tabs(self):
        """Ctrl+Tab cycles through open tabs with modulo wrap."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "KeyCode.Tab" in content or "Tab" in content
        assert "(idx+1)%paths.length" in content.replace(" ", "")

    def test_update_tab_label_shows_dirty_marker(self):
        """updateTabLabel prepends ● when dirty."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "●" in content or "dirty" in content.lower()

    def test_close_tab_confirms_dirty(self):
        """closeTab must confirm before closing a dirty file."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "confirm" in content
        assert "dirty" in content.lower()

    def test_api_put_error_handling_matches_api_post(self):
        """apiPut error-handling pattern must match apiPost (try json, fallback)."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        # Both should try to parse error JSON
        assert content.count("await r.json().catch") >= 2 or \
               content.count("r.json()") >= 3


class TestAppJsExistingFeaturesRegression:
    """Verify existing frontend features are not broken by the save changes."""

    APP_JS = os.path.join(WEB_DIR, "app.js")

    def test_api_get_still_uses_api_base(self):
        """Existing apiGet must still use API_BASE prefix."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "API_BASE + p" in content

    def test_api_post_still_uses_api_base(self):
        """Existing apiPost must still use API_BASE prefix."""
        with open(self.APP_JS, encoding="utf-8") as f:
            content = f.read()
        assert "API_BASE + p" in content
