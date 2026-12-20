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
"""End-to-end test of the web IDE /api/diagnostics endpoint (L2)."""

import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from svstudio.webapp import Handler, load_project

GHOST = ("module top;\n  ghost u_ghost();\nendmodule\n")
CLEAN = ("module top;\n  logic a;\n  assign a = 1'b0;\nendmodule\n")


def _make_project():
    root = tempfile.mkdtemp(prefix="svdiag_web_")
    with open(os.path.join(root, "ghost.sv"), "w", encoding="utf-8") as fh:
        fh.write(GHOST)
    with open(os.path.join(root, "clean.sv"), "w", encoding="utf-8") as fh:
        fh.write(CLEAN)
    return root


def _post(base, path, body):
    req = urllib.request.Request(
        base + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        return json.loads(urllib.request.urlopen(req).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())


def test_api_diagnostics_flags_unknown_module():
    root = _make_project()
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    res = _post(base, "/api/diagnostics", {"path": "ghost.sv"})
    assert "Unknown module type 'ghost'" in res["diagnostics"][0]["message"], res
    assert res["diagnostics"][0]["severity"] == 2  # Warning

    clean = _post(base, "/api/diagnostics", {"path": "clean.sv"})
    assert clean["diagnostics"] == [], clean


def test_api_diagnostics_invalid_path():
    root = _make_project()
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    res = _post(base, "/api/diagnostics", {"path": "missing.sv"})
    assert "error" in res, res
