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
"""Run pytest with coverage and emit a compact, machine-readable summary.

Usage::

    python scripts/coverage_report.py                 # full suite, HTML + JSON
    python scripts/coverage_report.py --json          # print summary JSON only
    python scripts/coverage_report.py --pytest-args "tests/unit tests/contract"
    python scripts/coverage_report.py --min 60        # fail if total < 60%
    python scripts/coverage_report.py --include-cloud # also run cloud tests

Requires ``pytest-cov`` in the active Python environment::

    uv pip install pytest-cov        # or: pip install -e ".[test]"

Outputs (default ``deliverables/coverage/latest/``):
  summary.json   totals + per-file coverage sorted by lowest coverage
  coverage.json  raw coverage.py JSON
  html/index.html (unless --no-html)
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_coverage_json(path: str) -> Optional[dict]:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _build_summary(raw: dict, returncode: int, out_dir: str,
                   html: bool, html_index: str) -> dict:
    totals = dict(raw.get("totals") or {})
    percent = float(totals.get("percent_covered", 0.0) or 0.0)
    files = []
    for fname, info in (raw.get("files") or {}).items():
        summ = info.get("summary") or {}
        rel = fname
        try:
            rel = os.path.relpath(fname, ROOT).replace(os.sep, "/")
        except ValueError:
            pass
        files.append({
            "file": rel,
            "percent": round(float(summ.get("percent_covered", 0.0) or 0.0), 2),
            "statements": int(summ.get("num_statements", 0) or 0),
            "covered_lines": int(summ.get("covered_lines", 0) or 0),
            "missing_lines": int(summ.get("missing_lines", 0) or 0),
            "branches": int(summ.get("num_branches", 0) or 0),
            "covered_branches": int(summ.get("covered_branches", 0) or 0),
        })
    files.sort(key=lambda f: (f["percent"], -f["missing_lines"]))
    return {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "returncode": returncode,
        "percent_covered": round(percent, 2),
        "covered_lines": int(totals.get("covered_lines", 0) or 0),
        "num_statements": int(totals.get("num_statements", 0) or 0),
        "missing_lines": int(totals.get("missing_lines", 0) or 0),
        "num_branches": int(totals.get("num_branches", 0) or 0),
        "covered_branches": int(totals.get("covered_branches", 0) or 0),
        "out_dir": out_dir,
        "html": html_index if html else "",
        "files_lowest": files[:40],
        "files_total": len(files),
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="SVStudio pytest coverage runner")
    ap.add_argument("--pytest-args", default="",
                    help="custom pytest selection/args (e.g. 'tests/unit tests/contract')")
    ap.add_argument("--include-cloud", action="store_true",
                    help="include tests/unit/test_cloud_*.py and -k studio_main exclusions")
    ap.add_argument("--min", type=float, default=0.0,
                    help="minimum total coverage percent; exit 1 when below")
    ap.add_argument("--html", action="store_true",
                    help="write HTML report (enabled by default; kept for scripts/CLAUDE.md)")
    ap.add_argument("--no-html", action="store_true", help="skip HTML report")
    ap.add_argument("--out", default="", help="output directory (default deliverables/coverage/latest)")
    ap.add_argument("--json", action="store_true", help="print summary JSON only")
    ap.add_argument("--run-timeout", type=int, default=1800,
                    help="outer timeout for the pytest run (seconds)")
    args = ap.parse_args(argv)

    if importlib.util.find_spec("pytest_cov") is None:
        print("pytest-cov is not installed. Install it with:\n"
              "  uv pip install pytest-cov\n"
              "  # or: python -m pip install pytest-cov", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": "pytest-cov not installed"}))
        return 2

    out_dir = args.out or os.path.join(ROOT, "deliverables", "coverage", "latest")
    if not os.path.isabs(out_dir):
        out_dir = os.path.join(ROOT, out_dir)
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)
    cov_json = os.path.join(out_dir, "coverage.json")
    html_dir = os.path.join(out_dir, "html")

    tmp_dir = os.path.join(ROOT, ".pytest-tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    env = dict(os.environ)
    env["TMP"] = tmp_dir
    env["TEMP"] = tmp_dir
    env["COVERAGE_FILE"] = os.path.join(out_dir, ".coverage")

    cmd = [sys.executable, "-m", "pytest", "--cov=svstudio",
           "--cov-report=term-missing", "--cov-report=json:" + cov_json]
    if not args.no_html:
        cmd.append("--cov-report=html:" + html_dir)
    cmd += ["--basetemp=.pytest-tmp", "-o", "tmp_path_retention_policy=all",
            "--timeout=120"]
    if args.pytest_args:
        cmd += shlex.split(args.pytest_args)
    elif not args.include_cloud:
        cmd.append("--ignore-glob=tests/unit/test_cloud_*.py")
        cmd += ["-k", "not studio_main"]
    cmd.append("-q")

    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=args.run_timeout)
    # Persist the pytest transcript for debugging.
    try:
        with open(os.path.join(out_dir, "pytest-coverage.log"), "w",
                  encoding="utf-8") as fh:
            fh.write((proc.stdout or "") + "\n" + (proc.stderr or ""))
    except OSError:
        pass

    raw = _load_coverage_json(cov_json) or {}
    html_index = os.path.join(html_dir, "index.html")
    summary = _build_summary(raw, proc.returncode, out_dir,
                             bool(args.no_html is False and os.path.isfile(html_index)),
                             html_index)
    failed_min = bool(args.min and summary["percent_covered"] < args.min)
    summary["min_required"] = args.min
    summary["min_passed"] = not failed_min
    summary["ok"] = proc.returncode == 0 and not failed_min
    try:
        with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2, ensure_ascii=False)
    except OSError:
        pass

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        if proc.stdout:
            tail = "\n".join(proc.stdout.strip().splitlines()[-25:])
            print(tail)
        if proc.returncode not in (0,):
            print(proc.stderr.strip()[-1500:], file=sys.stderr)
        print("-" * 68)
        print(f"coverage: {summary['percent_covered']:.2f}% "
              f"({summary['covered_lines']}/{summary['num_statements']} lines, "
              f"branches {summary['covered_branches']}/{summary['num_branches']})")
        if summary["files_lowest"]:
            print("lowest-covered files:")
            for f in summary["files_lowest"][:15]:
                print(f"  {f['percent']:6.1f}%  miss {f['missing_lines']:4d}  {f['file']}")
        print(f"summary: {os.path.join(out_dir, 'summary.json')}")
        if summary["html"]:
            print(f"html   : {summary['html']}")
        if failed_min:
            print(f"FAIL: coverage {summary['percent_covered']:.2f}% < min {args.min:.2f}%")
    if proc.returncode != 0:
        return proc.returncode
    return 1 if failed_min else 0


if __name__ == "__main__":
    raise SystemExit(main())
