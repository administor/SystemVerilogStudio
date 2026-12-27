#!/usr/bin/env python3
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
"""Minimal stdio MCP server for SystemVerilogStudio (stdlib only).

Exposes SVStudio's own capabilities to Claude Code / any MCP client:

  * svstudio_capabilities      adapter/tool inventory on this host
  * svstudio_project_analysis  complexity metrics + design graph summary
  * svstudio_list_sources      project source file listing
  * svstudio_search            project-wide text search
  * svstudio_discover_tests    candidate testbenches for regress.list
  * svstudio_compile           compile a project/file set via active adapter
  * svstudio_simulate          compile + simulate, waveform/log capture
  * svstudio_run_regression    batch regression (one or more regress.list)
  * svstudio_coverage          run scripts/coverage_report.py and return summary
  * svstudio_release_selftest  run scripts/release_selftest.py against the exe

Protocol: MCP stdio transport (newline-delimited JSON-RPC 2.0 on stdin/stdout).
No third-party dependencies so it works in the project venv or system Python.

Register via project ``.mcp.json``::

    {"mcpServers": {"svstudio": {"command": "python",
                                 "args": ["scripts/svstudio_mcp_server.py"]}}}
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import subprocess
import sys
import traceback
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from svstudio import __version__ as SV_VERSION  # noqa: E402

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "svstudio"

_SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv", "node_modules", "_vobj",
    "_vobj_trace", "_vgen", "_vgen_trace", "work", "build", "dist",
    ".pytest-tmp", ".pytest-tmp-env", ".pytest_cache", "_e2e_out",
    "thirdparty", ".svregress", ".idea", ".vscode", "deliverables",
}
_SOURCE_EXTS = (".sv", ".svh", ".v", ".vh")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _walk_files(root: str, exts: Optional[tuple] = None) -> List[str]:
    out: List[str] = []
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fn in filenames:
            if exts and not fn.lower().endswith(tuple(exts)):
                continue
            out.append(os.path.join(dirpath, fn))
    return sorted(out)


def _rel(root: str, path: str) -> str:
    try:
        return os.path.relpath(path, root).replace(os.sep, "/")
    except ValueError:
        return path


def _truncate(text: str, limit: int = 4000) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[: limit // 2] + "\n...<truncated>...\n" + text[-limit // 2:]


def _require_args(args: dict, *names: str) -> Optional[str]:
    missing = [n for n in names if not args.get(n)]
    if missing:
        return "missing required argument(s): " + ", ".join(missing)
    return None


def _load_texts(root: str) -> Dict[str, str]:
    from svstudio.util import read_text
    texts: Dict[str, str] = {}
    for path in _walk_files(root, _SOURCE_EXTS):
        try:
            texts[path] = read_text(path)
        except Exception:
            continue
    return texts


def _resolve_project_files(root: str, cfg, files: Optional[List[str]] = None) -> List[str]:
    if files:
        out = []
        for f in files:
            out.append(f if os.path.isabs(f) else os.path.normpath(os.path.join(root, f)))
        return out
    if cfg is not None and getattr(cfg, "filelist", None):
        out = []
        for rel in cfg.filelist:
            out.append(rel if os.path.isabs(rel) else
                       os.path.normpath(os.path.join(root, rel)))
        if out:
            return out
    return _walk_files(root, _SOURCE_EXTS)


def _serialize_toolresult(res) -> Dict[str, Any]:
    data = dict(getattr(res, "data", None) or {})
    stages = []
    for st in data.get("stages") or []:
        item = dict(st)
        item["stdout"] = _truncate(str(item.get("stdout") or ""), 3000)
        item["stderr"] = _truncate(str(item.get("stderr") or ""), 3000)
        stages.append(item)
    diags = data.get("diagnostics") or []
    data["diagnostics"] = diags[:60]
    if stages:
        data["stages"] = stages
    return {
        "ok": bool(getattr(res, "ok", False)),
        "error": getattr(res, "error", None),
        "exit_code": getattr(res, "exit_code", None),
        "stdout_tail": _truncate(getattr(res, "stdout", "") or "", 3000),
        "stderr_tail": _truncate(getattr(res, "stderr", "") or "", 3000),
        "data": data,
    }


def _build_suite(root: str, simulator: Optional[str] = None):
    from svstudio.app import StudioApp
    from svstudio.project_config import ProjectConfig
    cfg = ProjectConfig.load(root) if root and os.path.isdir(root) else None
    app = StudioApp()
    app.configure().register_adapters().build_suite(root=root)
    suite = app.suite()
    sim_name = simulator or (getattr(cfg, "simulator", "") if cfg else "")
    if sim_name:
        try:
            suite.select_simulator(sim_name)
        except Exception:
            pass
    return app, suite, cfg


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------
def tool_capabilities(args: dict) -> dict:
    from svstudio.app import StudioApp
    root = args.get("root")
    app = StudioApp()
    app.configure().register_adapters().load_extensions().init_sync()
    if root and os.path.isdir(root):
        app.build_suite(root=os.path.abspath(root))
    suite = app.suite()
    caps = []
    try:
        for c in suite.capabilities():
            caps.append(dataclasses.asdict(c))
    except Exception:
        caps = []
    return {
        "version": SV_VERSION,
        "platform": sys.platform,
        "root": os.path.abspath(root) if root else None,
        "adapters": app.adapter_summary(),
        "tools": app.check_tools(),
        "capabilities": caps,
        "extensions": [getattr(e, "id", getattr(e, "name", repr(e)))
                       for e in app.extensions],
    }


def tool_project_analysis(args: dict) -> dict:
    err = _require_args(args, "root")
    if err:
        return {"ok": False, "error": err}
    from svstudio.analysis import analyze_project, summarize
    from svstudio.graph import build_graph
    root = os.path.abspath(args["root"])
    if not os.path.isdir(root):
        return {"ok": False, "error": f"project root not found: {root}"}
    texts = _load_texts(root)
    metrics = analyze_project(texts)
    summary = summarize(metrics)
    summary["hotspots"] = [
        {**h, "file": _rel(root, h["file"])} for h in summary.get("hotspots", [])
    ]
    graph_json: Dict[str, Any] = {}
    try:
        graph_json = build_graph(texts).to_json()
    except Exception as exc:
        graph_json = {"error": repr(exc)}
    nodes = graph_json.get("nodes", [])
    return {
        "ok": True,
        "root": root,
        "source_files": len(texts),
        "summary": summary,
        "graph": {
            "stats": graph_json.get("stats", {}),
            "layers": graph_json.get("layers", {}),
            "nodes_preview": [
                {"id": n.get("id"), "kind": n.get("kind"),
                 "file": _rel(root, n.get("file", ""))}
                for n in nodes[:80]
            ],
        },
    }


def tool_list_sources(args: dict) -> dict:
    err = _require_args(args, "root")
    if err:
        return {"ok": False, "error": err}
    root = os.path.abspath(args["root"])
    exts = args.get("exts") or list(_SOURCE_EXTS)
    max_files = int(args.get("max_files") or 1000)
    files = _walk_files(root, tuple(exts))
    return {
        "ok": True,
        "root": root,
        "count": len(files),
        "files": [_rel(root, f) for f in files[:max_files]],
        "truncated": len(files) > max_files,
    }


def tool_search(args: dict) -> dict:
    err = _require_args(args, "root", "query")
    if err:
        return {"ok": False, "error": err}
    root = os.path.abspath(args["root"])
    query = str(args["query"])
    case_sensitive = bool(args.get("case_sensitive"))
    use_regex = bool(args.get("regex"))
    max_results = int(args.get("max_results") or 100)
    exts = args.get("exts") or list(_SOURCE_EXTS)
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        pattern = re.compile(query if use_regex else re.escape(query), flags)
    except re.error as exc:
        return {"ok": False, "error": f"invalid regex: {exc}"}
    matches = []
    for path in _walk_files(root, tuple(exts)):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                for lineno, line in enumerate(fh, 1):
                    m = pattern.search(line)
                    if m:
                        matches.append({
                            "file": _rel(root, path),
                            "line": lineno,
                            "col": m.start() + 1,
                            "text": line.rstrip("\r\n")[:240],
                        })
                        if len(matches) >= max_results:
                            return {"ok": True, "count": len(matches),
                                    "truncated": True, "matches": matches}
        except OSError:
            continue
    return {"ok": True, "count": len(matches), "truncated": False,
            "matches": matches}


def tool_discover_tests(args: dict) -> dict:
    err = _require_args(args, "root")
    if err:
        return {"ok": False, "error": err}
    root = os.path.abspath(args["root"])
    candidates = []
    for path in _walk_files(root, _SOURCE_EXTS):
        rel = _rel(root, path)
        base = os.path.basename(path).lower()
        if not (base.endswith("_tb.sv") or base.startswith("tb_")
                or "testbench" in rel.lower() or "/tb/" in "/" + rel.lower()):
            continue
        try:
            text = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        mods = re.findall(r"\bmodule\s+([A-Za-z_]\w*)", text)
        # Prefer a top module whose name matches tb/test conventions.
        top = ""
        for m in mods:
            if re.search(r"tb|test|top", m, re.I):
                top = m
                break
        if not top and mods:
            top = mods[0]
        if top:
            candidates.append({"top": top, "tb": rel, "modules": mods[:8]})
    return {"ok": True, "root": root, "count": len(candidates),
            "regress_list_suggestion": [
                f"{c['top']}  {c['tb']}" for c in candidates
            ],
            "candidates": candidates}


def tool_compile(args: dict) -> dict:
    err = _require_args(args, "root")
    if err:
        return {"ok": False, "error": err}
    root = os.path.abspath(args["root"])
    app, suite, cfg = _build_suite(root, args.get("simulator"))
    files = _resolve_project_files(root, cfg, args.get("files"))
    opts = dict(getattr(cfg, "sim_params", None) or {})
    opts["project_root"] = root
    if args.get("top") is not None:
        opts["top"] = args["top"]
    if args.get("trace") is not None:
        opts["trace"] = bool(args["trace"])
    if args.get("timeout"):
        opts["timeout"] = int(args["timeout"])
    res = suite.compile(files, opts)
    out = _serialize_toolresult(res)
    out["root"] = root
    out["files"] = [_rel(root, f) for f in files]
    return out


def tool_simulate(args: dict) -> dict:
    err = _require_args(args, "root")
    if err:
        return {"ok": False, "error": err}
    root = os.path.abspath(args["root"])
    app, suite, cfg = _build_suite(root, args.get("simulator"))
    files = _resolve_project_files(root, cfg, args.get("files"))
    opts = dict(getattr(cfg, "sim_params", None) or {})
    opts["project_root"] = root
    opts.setdefault("cwd", root)
    if args.get("top") is not None:
        opts["top"] = args["top"]
    if args.get("uvm_test") is not None:
        opts["uvm_test"] = args["uvm_test"]
    if args.get("trace") is not None:
        opts["trace"] = bool(args["trace"])
    if args.get("timeout"):
        opts["timeout"] = int(args["timeout"])
    res = suite.simulate(files, opts)
    out = _serialize_toolresult(res)
    out["root"] = root
    out["files"] = [_rel(root, f) for f in files]
    try:
        from svstudio.webapp import _persist_sim_log
        log_rel = _persist_sim_log(root, res, opts)
        if log_rel:
            out["log_file"] = log_rel
    except Exception:
        pass
    return out


def tool_run_regression(args: dict) -> dict:
    err = _require_args(args, "root")
    if err:
        return {"ok": False, "error": err}
    root = os.path.abspath(args["root"])
    if not os.path.isdir(root):
        return {"ok": False, "error": f"project root not found: {root}"}
    from svstudio.regress import RegressionRunner
    from svstudio.regress_report import write_report

    app, suite, cfg = _build_suite(root, args.get("simulator"))
    rcfg = dict(getattr(cfg, "regress", None) or {})
    lists_arg = args.get("lists") or []
    if isinstance(lists_arg, str):
        lists_arg = [lists_arg]
    if not lists_arg:
        lists_arg = [args.get("list") or rcfg.get("list") or "regress.list"]
    jobs = args.get("jobs", rcfg.get("jobs", 1))
    timeout = args.get("timeout", rcfg.get("timeout"))
    gate = args.get("gate", rcfg.get("gate"))
    files = _resolve_project_files(root, cfg, args.get("files"))
    runner = RegressionRunner(suite, root)
    results = []
    reports = []
    total = passed = failed = 0
    gate_pass = True
    missing_lists = []
    ran_lists = 0
    for rel_list in lists_arg:
        list_path = rel_list if os.path.isabs(rel_list) else os.path.join(root, rel_list)
        if not os.path.isfile(list_path):
            missing_lists.append(list_path)
            results.append({"list": rel_list, "ok": False,
                            "error": f"regress list not found: {list_path}"})
            failed += 1
            total += 1
            gate_pass = False
            continue
        ran_lists += 1
        rep = runner.run(list_path, {
            "root": root,
            "files": files,
            "jobs": int(jobs) if jobs else 1,
            "timeout": timeout,
            "gate": gate,
        })
        reports.append({"list": rel_list, "total": rep.get("total", 0),
                        "passed": rep.get("passed", 0),
                        "failed": rep.get("failed", 0),
                        "gate_pass": rep.get("gate_pass", True)})
        total += rep.get("total", 0)
        passed += rep.get("passed", 0)
        failed += rep.get("failed", 0)
        if not rep.get("gate_pass", True):
            gate_pass = False
        for r in rep.get("results", []):
            results.append({**r, "list": rel_list})
    if ran_lists == 0:
        return {
            "ok": False,
            "root": root,
            "error": "regress list not found: " + ", ".join(missing_lists),
            "lists": lists_arg,
            "total": 0, "passed": 0, "failed": 0,
            "gate": gate, "gate_pass": False,
            "report": "", "per_list": [], "results": results,
        }
    combined = {
        "total": total, "passed": passed, "failed": failed,
        "gate": gate, "gate_pass": gate_pass, "results": results,
    }
    report_path = ""
    try:
        out_arg = args.get("report")
        if out_arg:
            report_path = out_arg if os.path.isabs(out_arg) else os.path.join(root, out_arg)
            os.makedirs(os.path.dirname(report_path) or root, exist_ok=True)
            report_path = write_report(combined, root, report_path)
        else:
            report_path = write_report(combined, root)
    except Exception as exc:
        report_path = f"(report write failed: {exc})"
    return {
        "ok": failed == 0 and gate_pass,
        "root": root,
        "lists": lists_arg,
        "total": total,
        "passed": passed,
        "failed": failed,
        "gate": gate,
        "gate_pass": gate_pass,
        "report": _rel(root, report_path) if os.path.isabs(report_path) else report_path,
        "per_list": reports,
        "results": results,
    }


def tool_coverage(args: dict) -> dict:
    script = os.path.join(ROOT, "scripts", "coverage_report.py")
    if not os.path.isfile(script):
        return {"ok": False, "error": "scripts/coverage_report.py missing"}
    cmd = [sys.executable, script, "--json"]
    if args.get("pytest_args"):
        cmd += ["--pytest-args", str(args["pytest_args"])]
    if args.get("include_cloud"):
        cmd.append("--include-cloud")
    if args.get("min") is not None:
        cmd += ["--min", str(args["min"])]
    if args.get("no_html"):
        cmd.append("--no-html")
    env = dict(os.environ)
    try:
        proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=int(args.get("timeout") or 900))
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "coverage run timed out"}
    out = (proc.stdout or "").strip()
    try:
        data = json.loads(out[out.index("{"):]) if "{" in out else {}
    except Exception:
        data = {}
    return {
        "ok": proc.returncode == 0,
        "error": None if proc.returncode == 0 else _truncate(proc.stderr or out, 2000),
        "returncode": proc.returncode,
        "summary": data,
        "stderr_tail": _truncate(proc.stderr or "", 1500),
    }


def tool_release_selftest(args: dict) -> dict:
    script = os.path.join(ROOT, "scripts", "release_selftest.py")
    if not os.path.isfile(script):
        return {"ok": False, "error": "scripts/release_selftest.py missing"}
    cmd = [sys.executable, script, "--json"]
    for key, flag in (("exe", "--exe"), ("project", "--project"),
                      ("timeout", "--timeout"), ("report", "--report")):
        if args.get(key) is not None:
            cmd += [flag, str(args[key])]
    if args.get("skip_compile"):
        cmd.append("--skip-compile")
    if args.get("skip_ui"):
        cmd.append("--skip-ui")
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=int(args.get("timeout") or 600) + 120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "release selftest timed out"}
    out = (proc.stdout or "").strip()
    try:
        data = json.loads(out[out.index("{"):]) if "{" in out else {}
    except Exception:
        data = {}
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "report": data,
        "stderr_tail": _truncate(proc.stderr or "", 1500),
    }


# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------
TOOLS: List[Dict[str, Any]] = [
    {
        "name": "svstudio_capabilities",
        "description": "Inspect SVStudio adapters, external EDA tools and capabilities on this host.",
        "inputSchema": {
            "type": "object",
            "properties": {"root": {"type": "string", "description": "Optional project root to probe."}},
        },
        "handler": tool_capabilities,
    },
    {
        "name": "svstudio_project_analysis",
        "description": "Compute complexity metrics (McCabe/NLOC/nesting) and design-graph summary for a SystemVerilog project.",
        "inputSchema": {
            "type": "object",
            "properties": {"root": {"type": "string", "description": "Project root directory."}},
            "required": ["root"],
        },
        "handler": tool_project_analysis,
    },
    {
        "name": "svstudio_list_sources",
        "description": "List SystemVerilog source files in a project (skips scratch/vendor dirs).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "exts": {"type": "array", "items": {"type": "string"}},
                "max_files": {"type": "integer"},
            },
            "required": ["root"],
        },
        "handler": tool_list_sources,
    },
    {
        "name": "svstudio_search",
        "description": "Search text across project source files (literal or regex).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "query": {"type": "string"},
                "regex": {"type": "boolean"},
                "case_sensitive": {"type": "boolean"},
                "exts": {"type": "array", "items": {"type": "string"}},
                "max_results": {"type": "integer"},
            },
            "required": ["root", "query"],
        },
        "handler": tool_search,
    },
    {
        "name": "svstudio_discover_tests",
        "description": "Discover candidate testbenches in a project and suggest regress.list entries.",
        "inputSchema": {
            "type": "object",
            "properties": {"root": {"type": "string"}},
            "required": ["root"],
        },
        "handler": tool_discover_tests,
    },
    {
        "name": "svstudio_compile",
        "description": "Compile/elaborate the project (or given files) with the active simulator adapter; returns diagnostics and artifact path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "simulator": {"type": "string", "description": "Adapter id, e.g. verilator / iverilog."},
                "top": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}},
                "trace": {"type": "boolean"},
                "timeout": {"type": "integer"},
            },
            "required": ["root"],
        },
        "handler": tool_compile,
    },
    {
        "name": "svstudio_simulate",
        "description": "Compile and simulate (optionally with +UVM_TESTNAME); captures waveform path and persists simulation log.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "simulator": {"type": "string"},
                "top": {"type": "string"},
                "uvm_test": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}},
                "trace": {"type": "boolean"},
                "timeout": {"type": "integer"},
            },
            "required": ["root"],
        },
        "handler": tool_simulate,
    },
    {
        "name": "svstudio_run_regression",
        "description": "Batch run test-case regression from one or more regress.list files (parallel jobs, timeout, gate) and write an HTML report.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "list": {"type": "string", "description": "regress.list path relative to root (default regress.list)."},
                "lists": {"type": "array", "items": {"type": "string"},
                          "description": "Multiple regress lists to run and aggregate."},
                "jobs": {"type": "integer"},
                "timeout": {"type": "integer"},
                "gate": {"type": "number"},
                "files": {"type": "array", "items": {"type": "string"}},
                "simulator": {"type": "string"},
                "report": {"type": "string"},
            },
            "required": ["root"],
        },
        "handler": tool_run_regression,
    },
    {
        "name": "svstudio_coverage",
        "description": "Run Python test coverage (scripts/coverage_report.py) and return the JSON summary.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pytest_args": {"type": "string"},
                "include_cloud": {"type": "boolean"},
                "min": {"type": "number"},
                "no_html": {"type": "boolean"},
                "timeout": {"type": "integer"},
            },
        },
        "handler": tool_coverage,
    },
    {
        "name": "svstudio_release_selftest",
        "description": "Run scripts/release_selftest.py against the frozen dist/SystemVerilogStudio.exe.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "exe": {"type": "string"},
                "project": {"type": "string"},
                "skip_compile": {"type": "boolean"},
                "skip_ui": {"type": "boolean"},
                "timeout": {"type": "integer"},
            },
        },
        "handler": tool_release_selftest,
    },
]
_TOOL_MAP = {t["name"]: t for t in TOOLS}


# ---------------------------------------------------------------------------
# JSON-RPC stdio loop
# ---------------------------------------------------------------------------
def _reply(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _handle_message(msg: dict) -> Optional[dict]:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": msg_id,
            "result": {
                "protocolVersion": params.get("protocolVersion", PROTOCOL_VERSION),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SV_VERSION},
            },
        }
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {
            "jsonrpc": "2.0", "id": msg_id,
            "result": {"tools": [
                {k: t[k] for k in ("name", "description", "inputSchema")}
                for t in TOOLS
            ]},
        }
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": msg_id,
                "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"prompts": []}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        tool = _TOOL_MAP.get(name)
        if not tool:
            return {
                "jsonrpc": "2.0", "id": msg_id,
                "error": {"code": -32602, "message": f"unknown tool: {name}"},
            }
        try:
            result = tool["handler"](args)
            text = json.dumps(result, ensure_ascii=False, indent=1, default=str)
            return {
                "jsonrpc": "2.0", "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0", "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({
                        "ok": False, "error": repr(exc),
                        "traceback": traceback.format_exc()[-2000:],
                    }, ensure_ascii=False)}],
                    "isError": True,
                },
            }
    if msg_id is None:
        return None  # notification we do not handle
    return {
        "jsonrpc": "2.0", "id": msg_id,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or "-h" in argv:
        print("svstudio MCP server (stdio JSON-RPC). Tools:")
        for t in TOOLS:
            print(f"  - {t['name']}: {t['description']}")
        return 0
    if "--list-tools" in argv:
        print(json.dumps([t["name"] for t in TOOLS], indent=1))
        return 0
    stream = sys.stdin.buffer
    for raw in stream:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            _reply({"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": "parse error"}})
            continue
        if isinstance(msg, list):  # JSON-RPC batch
            responses = [r for r in (_handle_message(m) for m in msg) if r]
            if responses:
                _reply(responses)
            continue
        resp = _handle_message(msg)
        if resp is not None:
            _reply(resp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
