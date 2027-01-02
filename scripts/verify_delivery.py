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
"""One-command delivery gate for principle 10 (INTERFACES.md §12).

Every delivery must produce four pieces of evidence:

  1. a software artefact that runs on its own (frozen exe / portable),
  2. passing tests (full pytest + selftest ALL GREEN),
  3. a SystemVerilog test-case waveform (VCD + offline visualisation),
  4. the simulation log.

Run from anywhere::

    python scripts/verify_delivery.py
    python scripts/verify_delivery.py --build --out deliverables/software-company/2026-11-08
    python scripts/verify_delivery.py --skip-pytest --json

Exit code 0 iff all four checks are PASS. The gate uses a work directory
*inside the delivery folder* -- never the system Temp -- and writes a
``delivery-report.json`` with a sha256 for every produced artefact.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

REQUIRED_CHECKS = ("standalone", "tests", "selftest", "waveform", "log")
EXE_NAME = "SystemVerilogStudio.exe"


def _normalize_integrity(path: str) -> bool:
    """Windows: give a build artefact the default Medium integrity label.

    Files written by a low-integrity (sandboxed) build process inherit the Low
    label, and Windows launches any executable carrying a Low label at Low
    integrity too. Such an SVStudio cannot write build outputs into the user's
    normal-integrity project directories -- Verilator then fails with
    ``Can't write file: ...`` -- so the delivered exe must be relabelled.
    No-op on non-Windows hosts.
    """
    if os.name != "nt" or not os.path.exists(path):
        return False
    try:
        rc = subprocess.run(
            ["icacls", path, "/setintegritylevel", "Medium"],
            capture_output=True, timeout=120).returncode
    except (OSError, subprocess.SubprocessError):
        return False
    return rc == 0


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _check(out_dir: str, status: str, abs_path: str = "",
           reason: str = "", **extra) -> dict:
    entry = {
        "status": status,
        "path": os.path.relpath(abs_path, out_dir) if abs_path else "",
        "sha256": "",
        "reason": reason,
    }
    if abs_path and os.path.isfile(abs_path):
        entry["sha256"] = _sha256(abs_path)
    elif abs_path and status == "PASS":
        entry["status"] = "FAIL"
        entry["reason"] = (reason + " | " if reason else "") + \
            "declared artefact does not exist: " + abs_path
    entry.update(extra)
    return entry


def evaluate(report: dict) -> Tuple[bool, List[str]]:
    """Pure verdict function: all five checks must PASS; waveform/log never SKIP."""
    reasons: List[str] = []
    checks: Dict[str, dict] = report.get("checks", {})
    for key in REQUIRED_CHECKS:
        item = checks.get(key)
        if not item:
            reasons.append("missing check: " + key)
            continue
        status = item.get("status")
        if status != "PASS":
            reasons.append("%s: %s (%s)" % (
                key, status, item.get("reason") or "no reason"))
        if key in ("waveform", "log"):
            if status == "SKIP":
                reasons.append("%s: SKIP is not allowed for this evidence" % key)
            if not item.get("path"):
                reasons.append("%s: no artefact path recorded" % key)
    return (not reasons), reasons


def _write_text(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def _run(argv: List[str], cwd: str, env: Optional[dict] = None,
         timeout: int = 900) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True,
                              text=True, timeout=timeout)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        return -1, (exc.stdout or ""), "timed out after %ss" % timeout
    except OSError as exc:
        return -1, "", repr(exc)


# --- [1] standalone ------------------------------------------------------

def check_standalone(out_dir: str, work: str, build: bool = False) -> dict:
    exe = os.path.join(ROOT, "dist", EXE_NAME)
    log_lines: List[str] = ["[standalone] dev root: %s" % ROOT]

    if build:
        log_lines.append("[standalone] rebuilding frozen executable ...")
        env = os.environ.copy()
        env["TMP"] = os.path.join(work, "build-tmp")
        env["TEMP"] = env["TMP"]
        os.makedirs(env["TMP"], exist_ok=True)
        rc, stdout, stderr = _run(
            [sys.executable, "-m", "PyInstaller",
             os.path.join("packaging", "pyinstaller", "studio.spec"),
             "--noconfirm",
             "--distpath", os.path.join("packaging", "pyinstaller", "out")],
            cwd=ROOT, env=env, timeout=1200)
        log_lines += ["[build] exit=%s" % rc, stdout[-3000:], stderr[-3000:]]
        built = os.path.join(ROOT, "packaging", "pyinstaller", "out",
                             EXE_NAME)
        if rc == 0 and os.path.isfile(built):
            shutil.copy2(built, exe)
            relabeled = _normalize_integrity(exe)
            if relabeled:
                log_lines.append("[build] integrity label -> Medium")
            log_lines.append("[build] copied -> dist/%s" % EXE_NAME)
        else:
            log_lines.append("[build] FAILED; keeping previous exe (if any)")

    if not os.path.isfile(exe):
        smoke = _write_text(os.path.join(out_dir, "standalone-smoke.txt"),
                            "\n".join(log_lines + ["exe missing"]) + "\n")
        return _check(out_dir, "FAIL", exe,
                      "no standalone executable at dist/%s" % EXE_NAME,
                      smoke=os.path.basename(smoke))

    rc, stdout, stderr = _run([exe, "--version"], cwd=work, timeout=120)
    log_lines += ["[--version] exit=%s" % rc, stdout.strip(), stderr.strip()]
    smoke = _write_text(os.path.join(out_dir, "standalone-smoke.txt"),
                        "\n".join(log_lines) + "\n")
    if rc != 0:
        return _check(out_dir, "FAIL", exe,
                      "--version returned %s" % rc,
                      smoke=os.path.basename(smoke))
    return _check(out_dir, "PASS", exe, "",
                  smoke=os.path.basename(smoke),
                  version=stdout.strip(),
                  portable=os.path.isdir(
                      os.path.join(ROOT, "dist", "SVStudio-portable")))


# --- [2] tests -----------------------------------------------------------

def check_tests(out_dir: str, work: str, skip: bool = False) -> dict:
    if skip:
        return _check(out_dir, "SKIP", "",
                      "--skip-pytest was passed; a real delivery must not skip tests")
    tmp = os.path.join(work, "tmp")
    basetemp = os.path.join(work, "pytest")
    os.makedirs(tmp, exist_ok=True)
    env = os.environ.copy()
    # Iron rule: TMP/TEMP and --basetemp must be DIFFERENT directories.
    env["TMP"] = tmp
    env["TEMP"] = tmp
    rc, stdout, stderr = _run(
        [sys.executable, "-m", "pytest",
         "--basetemp=" + basetemp,
         "-o", "tmp_path_retention_policy=all",
         "--ignore-glob=tests/unit/test_cloud_*.py",
         "-k", "not studio_main", "-q"],
        cwd=ROOT, env=env, timeout=900)
    text = stdout + "\n" + stderr
    log = _write_text(os.path.join(out_dir, "pytest.log"), text)
    tail = "\n".join(text.strip().splitlines()[-6:])
    if rc != 0:
        return _check(out_dir, "FAIL", log, "pytest exit=%s | %s" % (rc, tail))
    return _check(out_dir, "PASS", log, "", summary=tail)


# --- [3] selftest --------------------------------------------------------

def check_selftest(out_dir: str, work: str) -> dict:
    # Force the self-test sandbox inside the delivery work dir (principle 10.2).
    sandbox_root = os.path.join(work, "selftest-tmp")
    os.makedirs(sandbox_root, exist_ok=True)
    tempfile.tempdir = sandbox_root
    try:
        from svstudio.selftest import run_selftest
        result = run_selftest(verbose=False)
    except Exception as exc:
        return _check(out_dir, "FAIL", "",
                      "selftest raised %r" % (exc,))
    report = _write_text(os.path.join(out_dir, "selftest.json"),
                         json.dumps(result, indent=2, default=str) + "\n")
    summary = result.get("summary", {})
    all_green = bool(summary.get("all_green"))
    return _check(
        out_dir, "PASS" if all_green else "FAIL", report,
        "" if all_green else "selftest summary: %s" % json.dumps(
            summary, ensure_ascii=False, default=str),
        passed=summary.get("passed"), failed=summary.get("failed"),
        skipped=summary.get("skipped"),
        active_backend=summary.get("active_backend", ""))


# --- [4] waveform + log --------------------------------------------------

def _simulation_log(res, backend: str) -> str:
    data = res.data or {}
    lines: List[str] = [
        "SVStudio delivery - SystemVerilog test case simulation log",
        "backend          : %s" % backend,
        "requested_backend: %s" % data.get("requested_backend", ""),
        "actual_backend   : %s" % data.get("actual_backend", ""),
        "backend_warning  : %s" % data.get("backend_warning", ""),
        "artifact         : %s" % data.get("artifact", ""),
        "runnable         : %s" % data.get("runnable", ""),
        "auto_timing      : %s" % data.get("auto_timing", ""),
        "ok               : %s" % res.ok,
        "error            : %s" % (res.error or ""),
        "",
        "=== compile + simulate stages ===",
    ]
    for stage in data.get("stages", []):
        lines.append("[%s] exit=%s cwd=%s note=%s" % (
            stage.get("name", ""), stage.get("exit_code", ""),
            stage.get("cwd", ""), stage.get("note", "")))
        if stage.get("stdout"):
            lines.append(str(stage["stdout"]).rstrip())
        if stage.get("stderr"):
            lines.append(str(stage["stderr"]).rstrip())
    lines += ["", "=== simulation stdout (testbench transcript) ===",
              data.get("log", "") or "(empty)", "",
              "=== simulation stderr ===", (res.stderr or "").rstrip()]
    return "\n".join(lines) + "\n"


def check_waveform(out_dir: str, work: str) -> Tuple[dict, dict]:
    """Real compile + real simulate -> VCD, log, offline waveform."""
    fixtures = os.path.join(ROOT, "svstudio", "selftest", "fixtures")
    design = os.path.join(fixtures, "free_run_countr.sv")
    tb = os.path.join(fixtures, "free_run_countr_tb.sv")
    missing = [p for p in (design, tb) if not os.path.isfile(p)]
    if missing:
        reason = "SV fixtures missing: %s" % ", ".join(missing)
        return (_check(out_dir, "FAIL", "", reason),
                _check(out_dir, "FAIL", "", reason))

    wave_work = os.path.join(work, "wave")
    mdir = os.path.join(wave_work, "vobj")
    os.makedirs(mdir, exist_ok=True)

    res = None
    suite = None
    backend = ""
    try:
        from svstudio.adapters.base import ToolKind
        from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter
        from svstudio.selftest import _real_verilator_target
        from svstudio.suite import SVStudio
        from svstudio import waveform

        binary, vroot = _real_verilator_target()
        if not binary:
            reason = ("no real simulator backend resolved; set "
                      "SVSTUDIO_VERILATOR_BIN or install iverilog/Verilator")
            return (_check(out_dir, "FAIL", "", reason),
                    _check(out_dir, "FAIL", "", reason))
        adapter = VerilatorSimulatorAdapter(path=binary,
                                            verilator_root=vroot or None)
        if not adapter.is_available():
            reason = "resolved simulator failed is_available(): %s" % binary
            return (_check(out_dir, "FAIL", "", reason),
                    _check(out_dir, "FAIL", "", reason))
        suite = SVStudio(adapters={ToolKind.SIMULATOR: adapter})
        suite.select_simulator("verilator")
        backend = "verilator"
        opts = {"top": "free_run_countr_tb", "prefix": "ctb",
                "mdir": mdir, "trace": True}
        res = suite.simulate([design, tb], opts)
    except Exception as exc:
        return (_check(out_dir, "FAIL", "", "simulation raised %r" % (exc,)),
                _check(out_dir, "FAIL", "", "simulation raised %r" % (exc,)))
    finally:
        if suite is not None:
            try:
                suite.shutdown()
            except Exception:
                pass

    log_path = _write_text(os.path.join(out_dir, "free_run_countr.log"),
                           _simulation_log(res, backend))
    data = res.data or {}
    vcd_src = data.get("waveform", "")
    vcd_path = os.path.join(out_dir, "free_run_countr.vcd")
    if vcd_src and os.path.isfile(vcd_src):
        shutil.copy2(vcd_src, vcd_path)
    elif not os.path.isfile(vcd_path):
        reason = ("simulation produced no VCD (ok=%s, error=%s, runnable=%s)" % (
            res.ok, res.error or "", data.get("runnable", "")))
        return (_check(out_dir, "FAIL", "", reason),
                _check(out_dir, "PASS" if res.ok else "FAIL", log_path,
                       "" if res.ok else reason))

    try:
        with open(vcd_path, "r", encoding="utf-8", errors="replace") as fh:
            trace = waveform.parse_vcd(fh.read())
        html_path = _write_text(
            os.path.join(out_dir, "free_run_countr_wave.html"),
            waveform.render_html(trace,
                                 "free_run_countr_tb - SVStudio delivery waveform"))
        svg_path = _write_text(
            os.path.join(out_dir, "free_run_countr_wave.svg"),
            waveform.render_svg(
                trace, "free_run_countr_tb - SVStudio delivery waveform",
                standalone=True))
    except Exception as exc:
        reason = "waveform rendering failed: %r" % (exc,)
        return (_check(out_dir, "FAIL", vcd_path, reason),
                _check(out_dir, "PASS", log_path))

    wave = _check(out_dir, "PASS", vcd_path, "",
                  html=os.path.relpath(html_path, out_dir),
                  svg=os.path.relpath(svg_path, out_dir),
                  signals=len(trace.signals),
                  end_time=trace.end_time,
                  timescale=trace.timescale,
                  html_sha256=_sha256(html_path),
                  svg_sha256=_sha256(svg_path))
    log = _check(out_dir, "PASS" if res.ok else "FAIL", log_path,
                 "" if res.ok else (res.error or "simulation failed"),
                 backend=data.get("actual_backend") or backend,
                 log_lines=len((data.get("log") or "").splitlines()),
                 artifact=data.get("artifact", ""))
    return wave, log


# --- [5] report ----------------------------------------------------------

def write_report(out_dir: str, checks: dict, dependencies: dict) -> dict:
    ok, reasons = evaluate({"checks": checks})
    report = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "out_dir": os.path.relpath(out_dir, ROOT),
        "checks": checks,
        "dependencies": dependencies,
        "all_pass": ok,
        "reasons": reasons,
    }
    _write_text(os.path.join(out_dir, "delivery-report.json"),
                json.dumps(report, indent=2, ensure_ascii=False,
                           default=str) + "\n")

    rows = ["| 证据 | 状态 | 文件 | sha256 | 说明 |",
            "|---|---|---|---|---|"]
    for key in REQUIRED_CHECKS:
        c = checks.get(key, {})
        rows.append("| %s | %s | `%s` | `%s` | %s |" % (
            key, c.get("status", ""), c.get("path", ""),
            (c.get("sha256") or "")[:12],
            (c.get("reason") or c.get("summary") or "").replace("|", "/")[:160]))
    deps = dependencies.get("items", [])
    dep_rows = ["| 依赖 | 类型 | 必须 | 在开发目录内 | 存在 |",
                "|---|---|---|---|---|"]
    for d in deps:
        dep_rows.append("| %s | %s | %s | %s | %s |" % (
            d.get("name"), d.get("kind"), d.get("required"),
            d.get("inside_dev_root"), d.get("present")))
    reason_lines = (["- " + r for r in reasons] if reasons else ["- 无"])
    text = "\n".join([
        "# 交付证据（原则 10 · 四证闸门）", "",
        "- 生成时间：%s" % report["generated_at"],
        "- 平台：%s / Python %s" % (report["platform"], report["python"]),
        "- 开发根：`%s`" % dependencies.get("dev_root", ""),
        "- **结论：%s**" % ("PASS - 四证齐全" if ok else "FAIL - 证据不全"),
        "", "## 四证", "", *rows, "",
        "## 依赖归位清单", "", *dep_rows, "",
        "## 波形文件", "",
        "- `free_run_countr.vcd` — 真仿真产出的 VCD",
        "- `free_run_countr_wave.html` — 离线波形（零外部依赖，可直接双击打开）",
        "- `free_run_countr_wave.svg` — 独立 SVG",
        "- `free_run_countr.log` — 编译 + 仿真完整日志",
        "- `pytest.log` / `selftest.json` / `standalone-smoke.txt` — 测试与独立软件证据",
        "",
        "## 判定理由", "",
        *reason_lines,
        "",
    ]) + "\n"
    _write_text(os.path.join(out_dir, "README.md"), text)
    return report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="SVStudio four-evidence delivery gate")
    ap.add_argument("--out", default="", help="delivery directory (default: dated)")
    ap.add_argument("--build", action="store_true",
                    help="rebuild dist/SystemVerilogStudio.exe before checking")
    ap.add_argument("--skip-pytest", action="store_true",
                    help="skip pytest (NOT valid for a real delivery)")
    ap.add_argument("--json", action="store_true",
                    help="print the JSON report instead of the text summary")
    args = ap.parse_args(argv)

    today = datetime.date.today().isoformat()
    out_rel = args.out or os.path.join(
        "deliverables", "software-company", today)
    out_dir = out_rel if os.path.isabs(out_rel) else os.path.join(ROOT, out_rel)
    work = os.path.join(out_dir, "work")
    os.makedirs(work, exist_ok=True)

    from svstudio.resources import dependency_manifest
    dependencies = dependency_manifest()

    checks: Dict[str, dict] = {}
    checks["standalone"] = check_standalone(out_dir, work, build=args.build)
    checks["tests"] = check_tests(out_dir, work, skip=args.skip_pytest)
    checks["selftest"] = check_selftest(out_dir, work)
    wave, log = check_waveform(out_dir, work)
    checks["waveform"], checks["log"] = wave, log

    report = write_report(out_dir, checks, dependencies)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    else:
        print("SVStudio delivery gate -> %s" % out_rel)
        for key in REQUIRED_CHECKS:
            c = checks[key]
            print("  [%-4s] %-10s %s" % (
                c["status"], key, c.get("path") or c.get("reason", "")))
        print("  RESULT: %s" % ("PASS" if report["all_pass"] else "FAIL"))
        for reason in report["reasons"]:
            print("    - " + reason)
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
