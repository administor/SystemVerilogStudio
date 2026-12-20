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
"""Tests for the project-wide search and replace endpoints of the web IDE.

Covers ``GET /api/search`` (matching, extension filter, case sensitivity) and
``POST /api/replace`` (bulk replace, on-disk persistence, undo history).
"""

import json
import os
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.webapp import Handler, load_project  # noqa: E402


def _make_project():
    root = tempfile.mkdtemp(prefix="svsearch_")
    with open(os.path.join(root, "sub.sv"), "w") as f:
        f.write("module sub(input clk, output q); assign q=clk; endmodule\n")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write("module top;\n  reg clk;\n  sub u0(.clk(clk));\n"
                "  sub u1(.clk(clk));\n  sub u2(.clk(clk));\nendmodule\n")
    return root


def _start(root):
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def get(p):
        return json.loads(urllib.request.urlopen(base + p).read())

    def post(p, body):
        req = urllib.request.Request(
            base + p, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())

    return server, get, post


# ---------------- Search ----------------

def test_search_finds_matches():
    root = _make_project()
    server, get, _ = _start(root)
    try:
        data = get("/api/search?q=" + urllib.parse.quote("clk"))
        assert data["query"] == "clk"
        assert data["count"] > 0
        assert any(r["path"] == "top.sv" for r in data["results"])
        r0 = data["results"][0]
        assert {"path", "line", "col", "text"} <= set(r0.keys())
        assert "clk" in r0["text"]
    finally:
        server.shutdown()
        server.server_close()


def test_search_respects_ext_filter():
    root = _make_project()
    server, get, _ = _start(root)
    try:
        # No .svh files exist -> zero matches.
        data = get("/api/search?" + urllib.parse.urlencode({"q": "clk", "ext": ".svh"}))
        assert data["count"] == 0
        # Restricting to .sv still matches.
        data = get("/api/search?" + urllib.parse.urlencode({"q": "clk", "ext": ".sv"}))
        assert data["count"] > 0
    finally:
        server.shutdown()
        server.server_close()


def test_search_case_sensitivity():
    root = _make_project()
    server, get, _ = _start(root)
    try:
        # Default (case-insensitive) finds lowercase "clk".
        ci = get("/api/search?q=" + urllib.parse.quote("CLK"))
        assert ci["count"] > 0
        # Case-sensitive mode should find nothing for "CLK".
        cs = get("/api/search?" + urllib.parse.urlencode({"q": "CLK", "case": "1"}))
        assert cs["count"] == 0
    finally:
        server.shutdown()
        server.server_close()


# ---------------- Replace ----------------

def test_replace_all_and_persist():
    root = _make_project()
    server, get, post = _start(root)
    try:
        res = post("/api/replace", {"q": "clk", "replacement": "clock"})
        assert res["count"] > 0, res
        assert "top.sv" in res["changed"] and "sub.sv" in res["changed"]

        # On-disk content reflects the replacement.
        top = open(os.path.join(root, "top.sv")).read()
        assert "clock" in top and "clk" not in top

        # Re-search confirms the new text and the absence of the old.
        after = get("/api/search?q=" + urllib.parse.quote("clock"))
        assert after["count"] > 0
        gone = get("/api/search?q=" + urllib.parse.quote("clk"))
        assert gone["count"] == 0
    finally:
        server.shutdown()
        server.server_close()


def test_replace_case_sensitive():
    root = _make_project()
    server, get, post = _start(root)
    try:
        # "CLK" (uppercase) does not appear -> nothing replaced.
        res = post("/api/replace", {"q": "CLK", "replacement": "X", "case": 1})
        assert res["count"] == 0
        assert res["changed"] == []
        # Now case-insensitive replaces all occurrences.
        res = post("/api/replace", {"q": "clk", "replacement": "clock"})
        assert res["count"] > 0
    finally:
        server.shutdown()
        server.server_close()


def test_replace_requires_query():
    root = _make_project()
    server, _, post = _start(root)
    try:
        import urllib.error
        try:
            post("/api/replace", {"q": "", "replacement": "x"})
            assert False, "expected 400"
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_replace_records_history():
    root = _make_project()
    server, get, post = _start(root)
    try:
        post("/api/replace", {"q": "clk", "replacement": "clock"})
        hist = get("/api/history")
        assert any(r["op_type"] == "replace" for r in hist["runs"])
    finally:
        server.shutdown()
        server.server_close()


# ---------------- Rename preview (cross-file, no disk write) ----------------

def test_rename_preview_does_not_write_then_apply():
    """``/api/rename_preview`` shows a cross-file diff without touching disk;
    the real ``/api/rename`` must then apply it to every affected file."""
    root = _make_project()  # sub.sv declares `module sub`; top.sv instantiates it
    server, get, post = _start(root)
    try:
        # Rename the module `sub` from its declaration (line 1, col 8).
        preview = post("/api/rename_preview",
                       {"file": "sub.sv", "line": 1, "col": 8, "newName": "sub_x"})
        preview_paths = [c["path"] for c in preview["changed"]]
        assert "sub.sv" in preview_paths and "top.sv" in preview_paths, preview
        assert preview.get("summary"), preview
        top_diff = next(c for c in preview["changed"] if c["path"] == "top.sv")
        assert top_diff["added"] > 0 and top_diff["removed"] > 0, top_diff
        assert top_diff["diff"], "expected a non-empty unified diff"

        # Preview must NOT write to disk.
        top_disk = open(os.path.join(root, "top.sv")).read()
        assert "sub_x" not in top_disk and "sub u0" in top_disk

        # Apply through the real rename endpoint.
        applied = post("/api/rename",
                      {"file": "sub.sv", "line": 1, "col": 8, "newName": "sub_x"})
        assert "top.sv" in applied["changed"], applied
        top_after = open(os.path.join(root, "top.sv")).read()
        assert "sub_x" in top_after and "sub u0" not in top_after
    finally:
        server.shutdown()
        server.server_close()
