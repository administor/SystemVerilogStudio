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
"""Git-diff endpoint test.

Builds a throwaway git repo, mutates a tracked file, then proves
GET /api/git/diff returns the changed file list with per-file unified diffs.
Skips gracefully when git is unavailable.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.webapp import Handler, load_project

ORIG = "module top;\n  reg a;\nendmodule\n"
MUT = "module top;\n  reg a;\n  reg b;\nendmodule\n"


def _git(root, *args):
    subprocess.run(
        ["git", "-C", root, *args], check=True, capture_output=True, text=True, timeout=30
    )


def _make_git_project():
    root = tempfile.mkdtemp(prefix="svgit_")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@svstudio.local")
    _git(root, "config", "user.name", "SVStudio Test")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write(ORIG)
    _git(root, "add", "top.sv")
    _git(root, "commit", "-qm", "initial")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write(MUT)
    return root


def test_git_diff_endpoint():
    try:
        subprocess.run(["git", "--version"], check=True, capture_output=True, timeout=10)
    except Exception:
        pytest.skip("git not available")
        return
    root = _make_git_project()
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        req = urllib.request.Request(base + "/api/git/diff", method="GET")
        data = json.loads(urllib.request.urlopen(req).read())
        assert data["git"] is True
        assert data["branch"]
        files = data["files"]
        assert len(files) == 1
        f0 = files[0]
        assert f0["path"].endswith("top.sv")
        assert f0["status"] in ("修改", "M")
        assert f0["additions"] >= 1
        assert "reg b" in f0["diff"]
    finally:
        server.shutdown()
