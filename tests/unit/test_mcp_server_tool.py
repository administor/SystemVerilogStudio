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
"""Tests for the stdlib SVStudio MCP server + coverage helper scripts."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_script(name: str, rel: str):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_mcp_tool_registry_and_direct_handlers():
    mod = _load_script("svstudio_mcp_test", "scripts/svstudio_mcp_server.py")
    names = {t["name"] for t in mod.TOOLS}
    assert {
        "svstudio_capabilities",
        "svstudio_project_analysis",
        "svstudio_list_sources",
        "svstudio_search",
        "svstudio_discover_tests",
        "svstudio_compile",
        "svstudio_simulate",
        "svstudio_run_regression",
        "svstudio_coverage",
        "svstudio_release_selftest",
    } <= names
    demo = str(ROOT / "packaging" / "demo")
    an = mod.tool_project_analysis({"root": demo})
    assert an["ok"] is True
    assert an["source_files"] >= 2
    assert an["summary"]["files"] >= 2
    assert "nodes" in an["graph"]["stats"]

    src = mod.tool_list_sources({"root": demo})
    assert src["ok"] and src["count"] >= 2
    assert any(f.endswith(".sv") for f in src["files"])

    srch = mod.tool_search({"root": demo, "query": "module"})
    assert srch["ok"] and srch["count"] >= 2

    missing = mod.tool_run_regression({"root": demo})
    assert missing["ok"] is False and "not found" in missing["error"]
    assert missing["report"] == ""

    err = mod.tool_search({"root": demo, "query": "[" , "regex": True})
    assert err["ok"] is False
    assert mod.tool_project_analysis({})["ok"] is False


def test_mcp_stdio_initialize_list_and_call():
    script = str(ROOT / "scripts" / "svstudio_mcp_server.py")
    demo = str(ROOT / "packaging" / "demo")
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "svstudio_project_analysis",
                    "arguments": {"root": demo}}},
        {"jsonrpc": "2.0", "id": 4, "method": "ping"},
    ]
    text = "\n".join(json.dumps(m) for m in messages) + "\n"
    proc = subprocess.run(
        [sys.executable, "-u", script], input=text,
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    by_id = {r.get("id"): r for r in replies}
    assert by_id[1]["result"]["serverInfo"]["name"] == "svstudio"
    tools = [t["name"] for t in by_id[2]["result"]["tools"]]
    assert "svstudio_run_regression" in tools
    payload = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert payload["ok"] is True and payload["source_files"] >= 2
    assert by_id[4]["result"] == {}


def test_coverage_summary_helper(tmp_path):
    mod = _load_script("svstudio_cov_test", "scripts/coverage_report.py")
    raw = {
        "totals": {
            "percent_covered": 62.5, "covered_lines": 50, "num_statements": 80,
            "missing_lines": 30, "num_branches": 10, "covered_branches": 5,
        },
        "files": {
            "svstudio/a.py": {"summary": {
                "percent_covered": 40.0, "num_statements": 10, "covered_lines": 4,
                "missing_lines": 6, "num_branches": 2, "covered_branches": 0}},
            "svstudio/b.py": {"summary": {
                "percent_covered": 90.0, "num_statements": 20, "covered_lines": 18,
                "missing_lines": 2, "num_branches": 4, "covered_branches": 4}},
        },
    }
    s = mod._build_summary(raw, 0, str(tmp_path), True, str(tmp_path / "html" / "index.html"))
    assert s["percent_covered"] == 62.5
    assert s["covered_lines"] == 50 and s["missing_lines"] == 30
    assert s["files_lowest"][0]["file"].endswith("a.py")
    assert s["html"].endswith("index.html")


def test_coverage_runner_missing_dependency_messages(monkeypatch):
    mod = _load_script("svstudio_cov_test2", "scripts/coverage_report.py")
    monkeypatch.setattr(mod.importlib.util, "find_spec", lambda name: None)
    rc = mod.main(["--json"])
    assert rc == 2
