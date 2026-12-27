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
"""Verification coverage evidence collector (pure domain / stdlib only).

Collects honest coverage evidence produced by verification runs:

* **Functional coverage summaries** printed by testbenches/logs
  (``COVERAGE SUMMARY`` blocks such as ``Write CG : 38.7%``);
* **Archived regression coverage** from ``reports/regression_results.json``
  (e.g. real Questa run evidence shipped with a verification project);
* **Verilator code coverage** from ``coverage.dat`` (line/toggle/user points);
* **Waveform activity coverage** measured from the newest ``.vcd`` waveform
  (signals that toggled at least once / total signals).

The collector is deliberately read-only and never invents numbers: a missing
metric is reported as missing, and 0.0% (e.g. Verilator covergroup stub) is
kept as 0.0% with the source simulator recorded.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

_SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv", "node_modules", "_vobj",
    "_vobj_trace", "_vgen", "_vgen_trace", "work", "build", "dist",
    ".pytest-tmp", ".pytest-tmp-env", ".pytest_cache", "_e2e_out",
    "thirdparty", ".svregress", ".idea", ".vscode", "deliverables",
    "apb_uart_obj_dir", "obj_dir",
}

_MAX_LOG_BYTES = 16 * 1024 * 1024
_MAX_VCD_BYTES = 32 * 1024 * 1024
_MAX_CODE_COV_BYTES = 64 * 1024 * 1024

_METRIC_LINE_RE = re.compile(
    r"^([A-Za-z][A-Za-z0-9_ ()/.\-]{0,80}?)\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*%\s*$"
)


def parse_log_coverage(text: str) -> List[Dict[str, Any]]:
    """Parse ``COVERAGE SUMMARY`` metric blocks from a simulation log.

    Handles both Verilator-style plain blocks and Questa transcript lines that
    are prefixed with ``#``. Only lines inside an explicit ``COVERAGE SUMMARY``
    block are considered, so unrelated percentages never leak in.
    """
    metrics: List[Dict[str, Any]] = []
    in_block = False
    seen_metric = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        norm = line.lstrip("#/* ").strip()
        if not norm:
            if in_block and seen_metric:
                in_block = False
            continue
        if "COVERAGE SUMMARY" in norm.upper():
            in_block = True
            seen_metric = False
            continue
        if not in_block:
            continue
        if set(norm) <= set("=-*_ "):
            if seen_metric:
                in_block = False
            continue
        m = _METRIC_LINE_RE.match(norm)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).strip()
            metrics.append({
                "name": name,
                "percent": float(m.group(2)),
            })
            seen_metric = True
    return metrics


def detect_simulator(text: str, filename: str = "") -> str:
    """Best-effort simulator identification from log contents / file name."""
    low = (text or "").lower()
    if "verilator" in low:
        return "verilator"
    if "questa" in low or "modelsim" in low:
        return "questa"
    if "xcelium" in low or "xrun" in low:
        return "xcelium"
    if re.search(r"\bvcs\b", low):
        return "vcs"
    fname = (filename or "").lower()
    for sim, needles in (("verilator", ("verilator",)),
                         ("questa", ("questa", "modelsim")),
                         ("xcelium", ("xcelium", "xrun")),
                         ("vcs", ("_vcs", "-vcs"))):
        if any(n in fname for n in needles):
            return sim
    return ""


def parse_verilator_coverage_text(text: str) -> Dict[str, Any]:
    """Summarise a Verilator ``coverage.dat`` payload.

    Format (``verilated_cov.cpp``): one ``C '<name>' <count>`` line per point;
    key/value fields inside ``<name>`` are separated by ``\\x01key\\x02value``
    (short keys: ``f`` file, ``l`` line, ``t`` type, ``n`` column). Also
    tolerates a plain ``key=value`` representation for hand-written files.
    """
    points: List[Dict[str, Any]] = []
    line_re = re.compile(r"^C '(.*)' (\d+)\s*$")
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line.startswith("C '"):
            continue
        m = line_re.match(line)
        if not m:
            continue
        spec, count_s = m.group(1), m.group(2)
        fields: Dict[str, str] = {}
        for km in re.finditer("\x01([^\x02]*)\x02([^\x01]*)", spec):
            fields[km.group(1)] = km.group(2)
        if not fields:
            for part in spec.split(","):
                if "=" in part:
                    k, v = part.split("=", 1)
                    fields[k.strip()] = v.strip().strip("'")
        fname = (fields.get("f") or fields.get("filename") or "").strip()
        typ = (fields.get("t") or fields.get("type") or "line").strip() or "line"
        lineno = (fields.get("l") or fields.get("lineno") or "").strip()
        points.append({"file": fname, "line": lineno, "type": typ,
                       "count": int(count_s)})
    total = len(points)
    covered = sum(1 for p in points if p["count"] > 0)
    by_type: Dict[str, Dict[str, int]] = {}
    by_file: Dict[str, Dict[str, int]] = {}
    for p in points:
        hit = 1 if p["count"] > 0 else 0
        t = by_type.setdefault(p["type"], {"total": 0, "covered": 0})
        t["total"] += 1
        t["covered"] += hit
        f = by_file.setdefault(p["file"] or "(unknown)",
                               {"total": 0, "covered": 0})
        f["total"] += 1
        f["covered"] += hit
    return {
        "total": total,
        "covered": covered,
        "percent": round((covered * 100.0 / total), 2) if total else 0.0,
        "by_type": by_type,
        "by_file": by_file,
    }


def waveform_activity(vcd_path: str) -> Optional[Dict[str, Any]]:
    """Measure signal-toggle activity of a VCD waveform (honest proxy metric)."""
    try:
        if not vcd_path or os.path.getsize(vcd_path) > _MAX_VCD_BYTES:
            return None
        with open(vcd_path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        from .waveform import parse_vcd
        trace = parse_vcd(text)
        total = len(trace.signals)
        if not total:
            return None
        toggled = 0
        transitions = 0
        for sig in trace.signals:
            n = len(sig.changes)
            if n >= 2:
                toggled += 1
                transitions += n - 1
        return {
            "signals_total": total,
            "signals_toggled": toggled,
            "transitions": transitions,
            "percent": round(toggled * 100.0 / total, 2),
        }
    except Exception:
        return None


def _test_name(filename: str) -> str:
    stem = os.path.splitext(os.path.basename(filename))[0]
    stem = re.sub(r"_seed\d+.*$", "", stem)
    stem = re.sub(r"_(questa|verilator|vcs|xcelium)$", "", stem)
    stem = re.sub(r"_sim$", "", stem)
    return stem


def _rel(root: str, path: str) -> str:
    try:
        return os.path.relpath(path, root).replace(os.sep, "/")
    except ValueError:
        return path


def _load_archived(root: str) -> Optional[Dict[str, Any]]:
    path = os.path.join(root, "reports", "regression_results.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    metrics: List[Dict[str, Any]] = []
    results = data.get("results")
    if isinstance(results, dict):
        for test, r in results.items():
            if not isinstance(r, dict):
                continue
            for key, label in (("write_cg", "Write CG"),
                               ("read_cg", "Read CG"),
                               ("strobe_cg", "Strobe CG")):
                val = r.get(key)
                if isinstance(val, (int, float)):
                    metrics.append({"test": str(test), "name": label,
                                    "percent": float(val)})
    if not metrics and isinstance(data.get("coverage"), list):
        for item in data["coverage"]:
            if isinstance(item, dict) and isinstance(item.get("pct"), (int, float)):
                metrics.append({"test": str(item.get("name", "")),
                                "name": "coverage",
                                "percent": float(item["pct"])})
    tests = []
    if isinstance(results, dict):
        for name, r in results.items():
            if isinstance(r, dict):
                tests.append({"name": str(name),
                              "status": str(r.get("status", "")),
                              "uvm_errors": r.get("uvm_errors"),
                              "seed": r.get("seed")})
    nonzero = [m["percent"] for m in metrics if m["percent"] > 0]
    return {
        "source": "reports/regression_results.json",
        "simulator": str(data.get("simulator") or ""),
        "seed": data.get("seed"),
        "status": str(data.get("status") or ""),
        "uvm_version": str(data.get("uvm_version") or ""),
        "metrics": metrics,
        "tests": tests,
        "max_percent": max((m["percent"] for m in metrics), default=0.0),
        "average_percent": (
            round(sum(m["percent"] for m in metrics) / len(metrics), 2)
            if metrics else 0.0),
        "has_nonzero": bool(nonzero),
        "notes": str(data.get("notes") or ""),
    }


def collect_project_coverage(root: str) -> Dict[str, Any]:
    """Collect all coverage evidence available under a project root."""
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        return {"ok": False, "error": "project root not found: " + root}
    functional_runs: List[Dict[str, Any]] = []
    code_runs: List[Dict[str, Any]] = []
    vcds: List[tuple] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in _SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            low = fn.lower()
            try:
                st = os.stat(full)
            except OSError:
                continue
            if low.endswith(".log") and st.st_size <= _MAX_LOG_BYTES:
                try:
                    with open(full, "r", encoding="utf-8",
                              errors="replace") as fh:
                        text = fh.read()
                except OSError:
                    continue
                metrics = parse_log_coverage(text)
                if not metrics:
                    continue
                avg = round(sum(m["percent"] for m in metrics) / len(metrics), 2)
                functional_runs.append({
                    "test": _test_name(fn),
                    "log": _rel(root, full),
                    "simulator": detect_simulator(text, fn),
                    "metrics": metrics,
                    "average_percent": avg,
                    "max_percent": max(m["percent"] for m in metrics),
                    "mtime": st.st_mtime,
                })
            elif low == "coverage.dat" and st.st_size <= _MAX_CODE_COV_BYTES:
                try:
                    with open(full, "r", encoding="utf-8",
                              errors="replace") as fh:
                        summary = parse_verilator_coverage_text(fh.read())
                except OSError:
                    continue
                if summary.get("total"):
                    code_runs.append({
                        "file": _rel(root, full),
                        "mtime": st.st_mtime,
                        **summary,
                    })
            elif low.endswith(".vcd") and st.st_size <= _MAX_VCD_BYTES:
                vcds.append((st.st_mtime, full, _rel(root, full)))
    functional_runs.sort(key=lambda r: (-r["mtime"], r["log"]))
    code_runs.sort(key=lambda r: (-r["mtime"], r["file"]))
    vcds.sort(key=lambda t: (-t[0], t[2]))
    activity = None
    if vcds:
        act = waveform_activity(vcds[0][1])
        if act:
            activity = {"waveform": vcds[0][2], **act}
    archived = _load_archived(root)
    return {
        "ok": True,
        "root": root,
        "functional_runs": functional_runs[:80],
        "code_coverage": code_runs[:20],
        "archived": archived,
        "waveform_activity": activity,
        "summary": {
            "functional_runs": len(functional_runs),
            "code_runs": len(code_runs),
            "has_archived": archived is not None,
            "waveform": activity["waveform"] if activity else "",
            "simulators": sorted({r["simulator"] for r in functional_runs
                                  if r["simulator"]}),
        },
    }
