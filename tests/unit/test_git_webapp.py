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
"""Web integration tests for the Git commit + waveform endpoints (Step 2b/2c)."""

import json
import os
import subprocess
import threading
import urllib.request

from svstudio.app import StudioApp


def _start(root):
    app = (
        StudioApp()
        .configure()
        .register_adapters()
        .load_extensions()
        .init_sync()
    )
    app.load_project(root)
    server = app.start_server("127.0.0.1", 0, open_browser=False)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return app, server, f"http://127.0.0.1:{port}"


def _post(base, path, payload):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        return json.loads(urllib.request.urlopen(req).read())
    except urllib.error.HTTPError as e:
        # The backend returns JSON error bodies (e.g. 400) — surface them.
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"ok": False, "error": f"HTTP {e.code}"}


def _git(root, *args):
    subprocess.run(
        ["git", "-C", root, *args],
        check=True, capture_output=True, text=True,
    )


def test_git_commit_staged_only(tmp_path):
    root = str(tmp_path)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "tester")
    # a staged file (should be committed)
    with open(os.path.join(root, "a.sv"), "w", encoding="utf-8") as f:
        f.write("module a; endmodule\n")
    _git(root, "add", "a.sv")
    # an untracked file (must NOT be committed by a staged-only commit)
    with open(os.path.join(root, "b.sv"), "w", encoding="utf-8") as f:
        f.write("module b; endmodule\n")

    app, server, base = _start(root)
    try:
        # empty message is rejected
        r = _post(base, "/api/git_commit", {"message": "   "})
        assert r.get("ok") is not True

        # commit the staged file
        r = _post(base, "/api/git_commit", {"message": "add a"})
        assert r.get("ok") is True, r

        # b.sv is still untracked -> nothing left to commit
        r2 = _post(base, "/api/git_commit", {"message": "should fail: nothing staged"})
        assert r2.get("ok") is False
    finally:
        server.shutdown()
        app.shutdown()


def test_waveform_endpoint_graceful_without_backend(tmp_path):
    root = str(tmp_path)
    with open(os.path.join(root, "top.sv"), "w", encoding="utf-8") as f:
        f.write("module top; endmodule\n")
    app, server, base = _start(root)
    try:
        # GTKWave is not installed in the sandbox -> safe failure, not a crash
        r = _post(base, "/api/waveform", {"path": os.path.join(root, "x.fst")})
        assert r.get("ok") is False
        assert "error" in r
    finally:
        server.shutdown()
        app.shutdown()
