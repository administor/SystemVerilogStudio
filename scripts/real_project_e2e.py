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
"""Real verification-project end-to-end test (source server or frozen exe).

Drives the actual SVStudio HTTP backend against a complete SystemVerilog/UVM
verification project and verifies every verification step end to end:

  * open project + folder/file viewing (``/api/tree``, ``/api/file``)
  * compile the project through the active simulator adapter (``/api/compile``)
  * simulate one or more tests / UVM test names (``/api/simulate``)
  * verify UVM verdict when a UVM log is produced (``UVM_ERROR=0`` etc.)
  * verify a VCD waveform is generated and renders in the IDE viewer
  * verify coverage evidence via ``/api/coverage`` (functional log summaries,
    archived simulator report, Verilator ``coverage.dat`` and waveform activity)

Usage::

    # Local Windows: frozen release exe against the real AXI4 UVM project
    python scripts/real_project_e2e.py \
      --exe dist/SystemVerilogStudio.exe \
      --project C:\\Users\\AI\\WorkBuddy\\Claw\\svstudio-tests\\axi4-verification \
      --in-place \
      --tests base_test,burst_write_test,burst_read_test,random_stress_test

    # CI (source mode) against the bundled GitHub UART-UVM project with
    # Verilator --coverage + VCD waveform (macro-guarded dump in top.sv):
    python scripts/real_project_e2e.py \
      --project svstudio/selftest/fixtures/uart_uvm \
      --descriptor .svproject.verilator.json \
      --tests uart_directed_test \
      --compile-opts '{"trace": true, "coverage": true,
                       "verilator_defines": ["SVSTUDIO_WAVEFORM"]}'

Exit code 0 iff every check passes.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_UVM_TALLY_RE = re.compile(r"^UVM_(ERROR|FATAL)\s*:\s*(\d+)\s*$", re.M)
_SKIP_COPY = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules",
              "_vobj", "_vgen", "obj_dir", "apb_uart_obj_dir", "work",
              "build", "dist", ".svregress", "_e2e_out"}


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def http_json(url: str, method: str = "GET", body: Optional[dict] = None,
              timeout: int = 60) -> Any:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
        try:
            return json.loads(raw)
        except ValueError:
            return raw


def _walk_tree(nodes: List[dict]) -> List[str]:
    out: List[str] = []
    for n in nodes or []:
        out.append(str(n.get("path", "")).replace("\\", "/"))
        if n.get("children"):
            out.extend(_walk_tree(n["children"]))
    return out


def _copy_project(src: str, dest: str) -> None:
    def ignore(dirpath: str, names: List[str]) -> List[str]:
        skip = set(_SKIP_COPY)
        if os.path.basename(dirpath) == "sim":
            skip.update({"_vobj", "_vgen"})
        return [n for n in names if n in skip or n.endswith(".vcd")]
    shutil.copytree(src, dest, ignore=ignore)


class Runner:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.original_project = os.path.abspath(args.project)
        self.project = self.original_project
        self.temp_dir: Optional[str] = None
        self.port = args.port or _free_port()
        self.base = "http://127.0.0.1:%d" % self.port
        self.proc: Optional[subprocess.Popen] = None
        self.checks: List[Dict[str, Any]] = []
        self.test_results: List[Dict[str, Any]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name,
                               (" — " + detail) if detail else ""), flush=True)
        return bool(ok)

    def prepare(self) -> bool:
        if not os.path.isdir(self.original_project):
            return self.check("project exists", False, self.original_project)
        if self.args.in_place:
            self.project = self.original_project
        else:
            self.temp_dir = tempfile.mkdtemp(prefix="svstudio_realproj_")
            self.project = os.path.join(self.temp_dir, "project")
            _copy_project(self.original_project, self.project)
        desc = self.args.descriptor
        if desc:
            src_desc = desc if os.path.isabs(desc) else os.path.join(
                self.project, desc)
            if not os.path.isfile(src_desc):
                return self.check("project descriptor exists", False, src_desc)
            shutil.copyfile(src_desc, os.path.join(self.project, ".svproject.json"))
        return self.check("prepare project working copy", True,
                          self.project)

    def start(self) -> bool:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        if self.args.exe:
            exe = os.path.abspath(self.args.exe)
            if not os.path.isfile(exe):
                return self.check("release exe exists", False, exe)
            env.pop("SVSTUDIO_VERILATOR_BIN", None)
            cmd = [exe, "--root", self.project, "--port", str(self.port),
                   "--no-window"]
        else:
            cmd = [sys.executable, "-m", "svstudio.cli", "web",
                   "--root", self.project, "--port", str(self.port)]
        self.proc = subprocess.Popen(
            cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 120
        want = os.path.normcase(self.project)
        while time.time() < deadline:
            if self.proc.poll() is not None:
                return self.check("SVStudio server started", False,
                                  "exited early code %s" % self.proc.returncode)
            try:
                st = http_json(self.base + "/api/status", timeout=2)
                if st and st.get("ok"):
                    got = os.path.normcase(os.path.abspath(st.get("root") or ""))
                    if got == want:
                        return self.check("SVStudio server started", True,
                                          "%s on port %d" % (
                                              self.args.exe or "source-mode",
                                              self.port))
            except Exception:
                time.sleep(0.4)
        return self.check("SVStudio server started", False, "not ready in 120s")

    def stop(self) -> None:
        if self.proc is not None:
            proc = self.proc
            pid = proc.pid
            if os.name == "nt":
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                                   capture_output=True, timeout=15)
                except Exception:
                    pass
                try:
                    ps = (
                        "Get-CimInstance Win32_Process | Where-Object { "
                        "$_.CommandLine -like '*--port %d*' -and "
                        "($_.Name -like 'SystemVerilogStudio*' -or "
                        "$_.CommandLine -like '*svstudio.cli*web*') } | "
                        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force "
                        "-ErrorAction SilentlyContinue }" % self.port
                    )
                    subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                                   capture_output=True, timeout=20)
                except Exception:
                    pass
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        self.proc = None
        if self.temp_dir:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None

    # --- steps -----------------------------------------------------------
    def step_browse(self) -> bool:
        tree = http_json(self.base + "/api/tree", timeout=30)
        flat = [p for p in _walk_tree(tree.get("tree") or []) if p]
        ok = self.check("view project folder contents", len(flat) > 0,
                        "%d entries" % len(flat))
        cfg = http_json(self.base + "/api/config", timeout=30)
        filelist = cfg.get("filelist") or []
        pick = next((f for f in filelist
                     if os.path.isfile(os.path.join(self.project, f))), "")
        if not pick:
            pick = next((p for p in flat
                         if p.lower().endswith((".sv", ".svh", ".v") )), "")
        if pick:
            data = http_json(self.base + "/api/file?path="
                             + urllib.parse.quote(pick), timeout=30)
            content = data.get("content") or ""
            ok &= self.check("read project source file", len(content.strip()) > 0,
                             "%s (%d bytes)" % (pick, len(content)))
        else:
            ok &= self.check("read project source file", False, "no source file found")
        return ok

    def step_compile(self) -> bool:
        opts = dict(self.args.compile_opts)
        t0 = time.time()
        try:
            r = http_json(self.base + "/api/compile", "POST", {"opts": opts},
                          timeout=self.args.timeout)
        except Exception as exc:
            return self.check("compile project", False, repr(exc))
        elapsed = time.time() - t0
        data = r.get("data") or {}
        artifact = data.get("artifact") or ""
        ok = (bool(r.get("ok")) and bool(artifact) and os.path.isfile(artifact)
              and bool(data.get("runnable")) and not data.get("elaborated"))
        detail = ("artifact=%s (%.1fs%s)" % (
            artifact, elapsed, ", cached" if data.get("cached") else ""))
        if not ok:
            detail = (r.get("stderr") or r.get("error") or str(data))[-1200:]
        return self.check("compile project", ok, detail)

    def step_simulate(self) -> bool:
        ok = True
        compile_opts = dict(self.args.compile_opts)
        for test in self.args.tests:
            opts = dict(compile_opts)
            opts.update(self.args.sim_opts)
            if test:
                if self.args.test_arg == "uvm_test":
                    opts["uvm_test"] = test
                else:
                    opts["top"] = test
            t0 = time.time()
            try:
                r = http_json(self.base + "/api/simulate", "POST",
                              {"opts": opts}, timeout=self.args.timeout)
            except Exception as exc:
                ok &= self.check("simulate %s" % (test or "project"), False, repr(exc))
                continue
            elapsed = time.time() - t0
            data = r.get("data") or {}
            log_text = data.get("log") or ""
            log_rel = data.get("log_file") or ""
            log_path = os.path.join(self.project, log_rel) if log_rel else ""
            if log_path and os.path.isfile(log_path):
                log_text = open(log_path, "r", encoding="utf-8",
                                errors="replace").read()
            sim_ok = bool(r.get("ok"))
            verdict = ""
            if "UVM Report Summary" in log_text or "UVM_ERROR" in log_text:
                counts = {sev: int(n) for sev, n in _UVM_TALLY_RE.findall(log_text)}
                uvm_ok = ("UVM Report Summary" in log_text
                          and counts.get("ERROR") == 0
                          and counts.get("FATAL") == 0)
                sim_ok = sim_ok and uvm_ok
                verdict = " UVM_ERROR=%s UVM_FATAL=%s" % (
                    counts.get("ERROR"), counts.get("FATAL"))
            wave = data.get("waveform") or ""
            cov = data.get("coverage") or {}
            self.test_results.append({
                "test": test, "ok": sim_ok, "elapsed_s": round(elapsed, 2),
                "waveform": wave, "log_file": log_rel,
                "coverage": cov,
                "error": r.get("error") or "",
            })
            detail = ("%s%.1fs log=%s waveform=%s" % (
                verdict, elapsed, log_rel or "-", wave or "-"))
            if not sim_ok:
                detail = (r.get("stderr") or r.get("error") or detail)[-1200:]
            ok &= self.check("simulate %s" % (test or "project"), sim_ok, detail)
        # Verify a generated waveform exists and renders through the IDE viewer.
        wl = http_json(self.base + "/api/waveform/list", timeout=30)
        waveforms = wl.get("waveforms") or []
        wf_rel = ""
        for w in waveforms:
            full = os.path.join(self.project, w)
            if os.path.isfile(full) and os.path.getsize(full) > 0:
                wf_rel = w
                break
        ok &= self.check("waveform generated", bool(wf_rel),
                         str(waveforms[:4]))
        if wf_rel:
            html = http_json(self.base + "/api/waveform/view?path="
                             + urllib.parse.quote(wf_rel), timeout=60)
            ok &= self.check("waveform renders in IDE viewer",
                             isinstance(html, str)
                             and ("window.__wave" in html or "<svg" in html),
                             "%s (%d chars)" % (
                                 wf_rel,
                                 len(html) if isinstance(html, str) else 0))
        return ok

    def step_coverage(self) -> bool:
        try:
            cov = http_json(self.base + "/api/coverage", timeout=60)
        except Exception as exc:
            return self.check("coverage report API", False, repr(exc))
        ok = self.check("coverage report API", bool(cov.get("ok")),
                        json.dumps(cov.get("summary") or {}))
        archived = cov.get("archived") or {}
        code_runs = cov.get("code_coverage") or []
        wf = cov.get("waveform_activity") or {}
        runs = cov.get("functional_runs") or []
        code_nonzero = any((c.get("covered") or 0) > 0 for c in code_runs)
        arch_nonzero = bool(archived.get("has_nonzero"))
        wf_toggled = bool((wf.get("signals_toggled") or 0) > 0
                          and (wf.get("transitions") or 0) > 0)
        evidence = sum([arch_nonzero, code_nonzero, wf_toggled])
        detail = ("logs=%d archived_nonzero=%s code_nonzero=%s "
                  "waveform_activity=%.1f%%" % (
                      len(runs), arch_nonzero, code_nonzero,
                      float(wf.get("percent") or 0)))
        ok &= self.check("coverage evidence collected (>=2 independent sources)",
                         evidence >= 2, detail)
        if archived.get("metrics"):
            ok &= self.check("archived simulator coverage parsed",
                             arch_nonzero or bool(archived.get("metrics")),
                             "simulator=%s metrics=%d max=%.1f%%" % (
                                 archived.get("simulator"),
                                 len(archived["metrics"]),
                                 float(archived.get("max_percent") or 0)))
        if code_runs:
            best = max(code_runs, key=lambda c: c.get("percent") or 0)
            ok &= self.check("Verilator coverage.dat parsed",
                             best.get("total", 0) > 0,
                             "%s: %.1f%% (%d/%d) file=%s" % (
                                 "coverage.dat", float(best.get("percent") or 0),
                                 int(best.get("covered") or 0),
                                 int(best.get("total") or 0),
                                 best.get("file", "")))
        if runs:
            ok &= self.check("simulation coverage summaries parsed",
                             any(r.get("metrics") for r in runs),
                             "%d logs, simulators=%s" % (
                                 len(runs), cov.get("summary", {}).get("simulators")))
        return ok

    def report(self) -> dict:
        return {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "mode": "release-exe" if self.args.exe else "source",
            "exe": os.path.abspath(self.args.exe) if self.args.exe else "",
            "project": self.original_project,
            "tests": self.args.tests,
            "compile_opts": self.args.compile_opts,
            "test_results": self.test_results,
            "checks": self.checks,
            "all_pass": all(c["ok"] for c in self.checks) and bool(self.checks),
        }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Real verification-project E2E test for SystemVerilogStudio")
    ap.add_argument("--project", required=True, help="verification project directory")
    ap.add_argument("--exe", default="", help="frozen release exe (default: source server)")
    ap.add_argument("--descriptor", default="",
                    help="project descriptor JSON to copy to .svproject.json")
    ap.add_argument("--in-place", action="store_true",
                    help="run against the project directly (reuse existing build cache)")
    ap.add_argument("--tests", default="",
                    help="comma-separated tests/uvm_test names (empty = project default)")
    ap.add_argument("--test-arg", default="uvm_test", choices=["uvm_test", "top"],
                    help="how --tests values are passed to /api/simulate")
    ap.add_argument("--compile-opts", default="{}",
                    help="JSON object merged into /api/compile opts")
    ap.add_argument("--sim-opts", default="{}",
                    help="JSON object merged into /api/simulate opts")
    ap.add_argument("--timeout", type=int, default=2400,
                    help="compile/simulate HTTP timeout seconds")
    ap.add_argument("--port", type=int, default=0, help="port (0 = auto)")
    ap.add_argument("--json", action="store_true", help="emit JSON report")
    ap.add_argument("--report", default="", help="report path (JSON)")
    ap.add_argument("--skip-coverage", action="store_true",
                    help="skip coverage evidence check")
    args = ap.parse_args(argv)
    args.tests = [t.strip() for t in args.tests.split(",") if t.strip()]
    args.compile_opts = json.loads(args.compile_opts or "{}")
    args.sim_opts = json.loads(args.sim_opts or "{}")

    print("SystemVerilogStudio real verification-project E2E")
    print("  mode    : %s" % ("release exe" if args.exe else "source web server"))
    print("  project : %s" % os.path.abspath(args.project))
    print("  tests   : %s" % (", ".join(args.tests) or "(project default)"))

    runner = Runner(args)
    ok = runner.prepare()
    if ok:
        ok = runner.start()
    try:
        if ok:
            ok = runner.step_browse() and ok
            ok = runner.step_compile() and ok
            ok = runner.step_simulate() and ok
            if not args.skip_coverage:
                ok = runner.step_coverage() and ok
    finally:
        runner.stop()
    rep = runner.report()
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.report:
        path = args.report if os.path.isabs(args.report) else os.path.join(ROOT, args.report)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
        print("report: %s" % path)
    if args.json:
        print(payload)
    passed = sum(1 for c in rep["checks"] if c["ok"])
    print("RESULT: %s (%d/%d checks)" % (
        "PASS" if rep["all_pass"] else "FAIL", passed, len(rep["checks"])))
    return 0 if rep["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
