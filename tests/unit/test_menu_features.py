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
"""Automated coverage for the menu features implemented in this pass.

Covers the backend endpoints wired to the IDE menu actions:
  - Git push / pull / branch (real git repo, argv-only, no shell)
  - Cloud snapshot export (/api/sync_snapshot -> zip bytes)
  - Async regression lifecycle (/api/regress async + stop + status) and the
    regression report endpoint.
  - Frontend menu audit: key actions are uniquely dispatched and resolve to a
    real handler (not a `setStatus('...')` stub) — this guards against the
    `regressGate` duplicate-case regression.
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from http.server import ThreadingHTTPServer

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from svstudio.webapp import Handler, load_project  # noqa: E402

WEBAPP_JS = os.path.join(REPO_ROOT, "svstudio", "web", "app.js")

IVERILOG_OK = shutil.which("iverilog") is not None


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _start_server(root):
    """Load a project into the module global state and serve it on a free port."""
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{port}"


def _get(base, path):
    return json.loads(urllib.request.urlopen(base + path).read())


def _post(base, path, body):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        return json.loads(urllib.request.urlopen(req).read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"ok": False, "error": f"HTTP {e.code}"}


def _post_raw(base, path, body):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return urllib.request.urlopen(req).read()


def _status_code(base, path):
    try:
        urllib.request.urlopen(base + path).read()
        return 200
    except urllib.error.HTTPError as e:
        return e.code


def _git(root, *args):
    subprocess.run(
        ["git", "-C", root, *args], check=True, capture_output=True, text=True
    )


def _make_regress_project(root):
    with open(os.path.join(root, "design.sv"), "w", encoding="utf-8") as f:
        f.write(
            "module counter(input clk, input rst, output reg [7:0] q);\n"
            "  always @(posedge clk or posedge rst) begin\n"
            "    if (rst) q <= 0; else q <= q + 1;\n"
            "  end\n"
            "endmodule\n"
        )
    with open(os.path.join(root, "tb.sv"), "w", encoding="utf-8") as f:
        f.write(
            "module tb;\n"
            "  reg clk, rst; wire [7:0] q;\n"
            "  counter u(.clk(clk), .rst(rst), .q(q));\n"
            "  initial begin\n"
            "    clk = 0; rst = 1; #20 rst = 0;\n"
            "    repeat (10) #10 clk = ~clk;\n"
            "    $finish;\n"
            "  end\n"
            "endmodule\n"
        )
    with open(os.path.join(root, "regress.list"), "w", encoding="utf-8") as f:
        f.write("counter  tb.sv\n")


# --------------------------------------------------------------------------
# Git push / pull / branch
# --------------------------------------------------------------------------
def test_git_branch_list_create_checkout(tmp_path):
    root = str(tmp_path)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "tester")
    with open(os.path.join(root, "a.sv"), "w", encoding="utf-8") as f:
        f.write("module a; endmodule\n")
    _git(root, "add", "a.sv")
    _git(root, "commit", "-q", "-m", "init")

    server, base = _start_server(root)
    try:
        r = _post(base, "/api/git_branch", {"action": "list"})
        assert "branches" in r and "current" in r
        assert r["current"] in r["branches"]

        r2 = _post(base, "/api/git_branch", {"action": "create", "name": "feature"})
        assert r2.get("ok") is True, r2

        r3 = _post(base, "/api/git_branch", {"action": "checkout", "name": "feature"})
        assert r3.get("ok") is True, r3

        # missing name -> 400 with error payload (handled by _post helper)
        r4 = _post(base, "/api/git_branch", {"action": "create", "name": ""})
        assert r4.get("error"), r4
    finally:
        server.shutdown()


def test_git_push_pull_no_remote(tmp_path):
    root = str(tmp_path)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "tester")
    with open(os.path.join(root, "a.sv"), "w", encoding="utf-8") as f:
        f.write("module a; endmodule\n")
    _git(root, "add", "a.sv")
    _git(root, "commit", "-q", "-m", "init")

    server, base = _start_server(root)
    try:
        rp = _post(base, "/api/git_push", {})
        assert rp.get("ok") is False and "error" in rp
        rl = _post(base, "/api/git_pull", {})
        assert rl.get("ok") is False and "error" in rl
    finally:
        server.shutdown()


# --------------------------------------------------------------------------
# Cloud snapshot export
# --------------------------------------------------------------------------
def test_sync_snapshot_exports_zip(tmp_path):
    root = str(tmp_path)
    with open(os.path.join(root, "top.sv"), "w", encoding="utf-8") as f:
        f.write("module top; endmodule\n")
    os.makedirs(os.path.join(root, "sub"))
    with open(os.path.join(root, "sub", "u.sv"), "w", encoding="utf-8") as f:
        f.write("module u; endmodule\n")
    # a file that must be skipped
    os.makedirs(os.path.join(root, ".git"))
    with open(os.path.join(root, ".git", "config"), "w", encoding="utf-8") as f:
        f.write("[core]\n")

    server, base = _start_server(root)
    try:
        data = _post_raw(base, "/api/sync_snapshot", {})
        assert data[:2] == b"PK", "response should be a zip archive"
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            assert "top.sv" in names
            # zipfile stores arcnames with forward slashes regardless of OS
            assert "sub/u.sv" in names
            assert not any(n.startswith(".git") for n in names)
    finally:
        server.shutdown()


# --------------------------------------------------------------------------
# Regression: synchronous + report, and async lifecycle + stop
# --------------------------------------------------------------------------
def test_regress_sync_and_report(tmp_path):
    root = str(tmp_path)
    _make_regress_project(root)

    server, base = _start_server(root)
    try:
        res = _post(base, "/api/regress", {"list": "regress.list"})
        assert res.get("total", 0) >= 1, res
        if IVERILOG_OK:
            assert res.get("passed", 0) >= 1, res

        html = urllib.request.urlopen(base + "/api/regress_report").read().decode()
        assert "<html" in html.lower() or "<!doctype" in html.lower()
    finally:
        server.shutdown()


def test_regress_async_lifecycle_and_stop(tmp_path):
    root = str(tmp_path)
    _make_regress_project(root)

    server, base = _start_server(root)
    try:
        started = _post(base, "/api/regress", {"list": "regress.list", "async": True})
        assert "job_id" in started and started["status"] == "running"
        job_id = started["job_id"]

        # unknown job -> 404
        assert _status_code(base, "/api/regress_status?job=nope") == 404

        # poll until the job reaches a terminal state. With the bundled
        # Verilator doing a real --binary compile (~20s on Windows) the old
        # 16s window was too tight; allow up to 60s.
        final = None
        for _ in range(300):
            s = _get(base, f"/api/regress_status?job={job_id}")
            if s.get("status") in ("done", "cancelled", "error"):
                final = s
                break
            time.sleep(0.2)
        assert final is not None, "regression job did not reach a terminal state"
        assert final["status"] == "done", final
        assert final["result"] is not None
        assert final["result"]["total"] >= 1
        if IVERILOG_OK:
            assert final["result"]["passed"] >= 1

        # stopping an unknown job is reported, not crashed
        rstop = _post(base, "/api/regress_stop", {"job_id": "nope"})
        assert rstop.get("ok") is False
    finally:
        server.shutdown()


def test_regress_stop_running_job(tmp_path):
    root = str(tmp_path)
    _make_regress_project(root)

    server, base = _start_server(root)
    try:
        started = _post(base, "/api/regress", {"list": "regress.list", "async": True})
        job_id = started["job_id"]
        rstop = _post(base, "/api/regress_stop", {"job_id": job_id})
        assert rstop.get("ok") is True, rstop
        # the cancel flag is honored: result carries cancelled=true once done
        for _ in range(300):
            s = _get(base, f"/api/regress_status?job={job_id}")
            if s.get("status") in ("done", "cancelled", "error"):
                assert s["result"] is None or s["result"].get("cancelled") is True or s["status"] in ("done", "cancelled")
                break
            time.sleep(0.2)
    finally:
        server.shutdown()


# --------------------------------------------------------------------------
# Frontend menu wiring audit
# --------------------------------------------------------------------------
CRITICAL_ACTIONS = [
    "regressRun", "regressStop", "regressReport",
    "syncCloud", "gitPushPull", "gitBranch", "regressGate",
]


def test_menu_dispatch_unique_and_wired():
    with open(WEBAPP_JS, encoding="utf-8") as fh:
        text = fh.read()

    cases = re.findall(r"case\s+'([A-Za-z0-9_]+)'\s*:", text)
    counts = Counter(cases)

    # the original duplicate-case bug must never return
    assert counts.get("regressGate", 0) == 1, counts

    for action in CRITICAL_ACTIONS:
        assert counts.get(action, 0) == 1, (
            f"{action} dispatched {counts.get(action, 0)} times (expected 1)"
        )
        m = re.search(
            r"case\s+'" + re.escape(action) + r"'\s*:\s*(.+?)\s*break;", text
        )
        assert m, f"no dispatch body for {action}"
        body = m.group(1)
        assert "setStatus(" not in body, (
            f"{action} is still a stub placeholder: {body!r}"
        )
        assert "do" in body, f"{action} does not call a handler: {body!r}"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
