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
"""Release-binary end-to-end self-test against a real project.

Exercises the *released* standalone executable (``dist/SystemVerilogStudio.exe``)
against the AXI4 verification project and proves the full user workflow:

  1. launch the frozen exe with ``--root <project> --no-window``
  2. browse project folders/files (``GET /api/tree``, ``/api/file``)
  3. edit + save a source file and verify it round-trips, then restore it
  4. compile the UVM project with the bundled Verilator (``POST /api/compile``)
  5. simulate it (``POST /api/simulate``) and check the UVM verdict
  6. verify the generated waveform and simulation log are listed / viewable
     through the IDE endpoints
  7. optionally drive the real browser UI (Playwright) to check the tree,
     Monaco editor, waveform iframe, log pane and language switch

Usage::

    python scripts/release_selftest.py
    python scripts/release_selftest.py --project C:\\path\\to\\proj --skip-ui
    python scripts/release_selftest.py --skip-compile   # reuse cached build

Exit code 0 iff every executed check passes.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_EXE = os.path.join(ROOT, "dist", "SystemVerilogStudio.exe")
DEFAULT_PROJECT = os.path.join(ROOT, "svstudio", "selftest", "fixtures", "uart_uvm")

_UVM_TALLY_RE = re.compile(r"^UVM_(ERROR|FATAL)\s*:\s*(\d+)\s*$", re.M)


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


def _flatten_tree(nodes: List[dict], out: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    out = {} if out is None else out
    for n in nodes or []:
        rel = str(n.get("path", "")).replace("\\", "/")
        out[rel] = n.get("type", "")
        if n.get("children"):
            _flatten_tree(n["children"], out)
    return out


class Runner:
    def __init__(self, exe: str, project: str, port: int, verbose: bool = True):
        self.exe = os.path.abspath(exe)
        self.project = os.path.abspath(project)
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.verbose = verbose
        self.proc: Optional[subprocess.Popen] = None
        self.checks: List[dict] = []

    # --- reporting -------------------------------------------------------
    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"name": name, "ok": bool(ok), "detail": detail})
        tag = "PASS" if ok else "FAIL"
        if self.verbose:
            print(f"  [{tag}] {name}" + (f" — {detail}" if detail else ""))
        return bool(ok)

    # --- lifecycle -------------------------------------------------------
    def start(self) -> bool:
        if not os.path.isfile(self.exe):
            self.check("release exe exists", False, self.exe)
            return False
        env = dict(os.environ)
        env.pop("SVSTUDIO_VERILATOR_BIN", None)
        self.proc = subprocess.Popen(
            [self.exe, "--root", self.project, "--port", str(self.port),
             "--no-window"],
            cwd=ROOT, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 120
        while time.time() < deadline:
            if self.proc.poll() is not None:
                self.check("release exe started", False,
                           f"exited early with code {self.proc.returncode}")
                return False
            try:
                st = http_json(self.base + "/api/status", timeout=2)
                if st and st.get("ok"):
                    root = os.path.normcase(os.path.abspath(st.get("root") or ""))
                    want = os.path.normcase(self.project)
                    if root == want:
                        return self.check("release exe started", True,
                                          f"{os.path.basename(self.exe)} on port {self.port}")
            except Exception:
                time.sleep(0.4)
        self.check("release exe started", False, "server did not become ready in 120s")
        return False

    def stop(self) -> None:
        if self.proc is not None:
            proc = self.proc
            pid = proc.pid
            if os.name == "nt":
                # PyInstaller one-file runs a bootloader parent + extracted
                # child; kill the whole tree while the parent still exists.
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                                   capture_output=True, timeout=15)
                except Exception:
                    pass
                # Fallback: any process of ours still bound to this unique port.
                try:
                    ps = (
                        "Get-CimInstance Win32_Process -Filter "
                        "\"Name='SystemVerilogStudio.exe'\" | Where-Object { "
                        "$_.CommandLine -like '*--port %d*' } | ForEach-Object { "
                        "Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
                        % self.port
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

    # --- steps -----------------------------------------------------------
    def step_tree(self) -> bool:
        data = http_json(self.base + "/api/tree", timeout=30)
        flat = _flatten_tree(data.get("tree") or [])
        required_files = [
            "rtl/axi4_slave_ctrl.sv",
            "tb/top/axi4_tb_top.sv",
            "tb/interfaces/axi4_if.sv",
            "tb/uvm/axi4_pkg.sv",
            "tb/tests/axi4_test_pkg.sv",
            "assertions/axi4_assertions.sv",
        ]
        required_dirs = ["rtl", "tb", "tb/uvm", "tb/top", "tb/tests", "sim", "docs"]
        missing = [p for p in required_files + required_dirs
                   if flat.get(p) != ("file" if p.endswith(".sv") else "dir")]
        ok = self.check("view project folder contents", not missing,
                        f"{len(flat)} entries; missing={missing[:5]}" if missing
                        else f"{len(flat)} entries, {len(required_files)} key sources visible")
        # Also read one file through /api/file (what clicking it in the tree does).
        f = http_json(self.base + "/api/file?path=" + urllib.parse.quote("tb/top/axi4_tb_top.sv"))
        ok &= self.check("read project file content", "module axi4_tb_top" in (f.get("content") or ""),
                         f"{len(f.get('content') or '')} bytes")
        return ok

    def step_edit(self) -> bool:
        rel = "rtl/axi4_slave_ctrl.sv"
        path = os.path.join(self.project, rel)
        original = open(path, encoding="utf-8").read()
        marker = "\n// SystemVerilogStudio release selftest edit — safe to remove\n"
        edited = original + marker
        ok = True
        try:
            saved = http_json(self.base + "/api/save", "PUT",
                              {"path": rel, "content": edited}, timeout=30)
            disk = open(path, encoding="utf-8").read()
            ok &= self.check("edit and save project file",
                             saved.get("ok", True) is not False and disk == edited,
                             f"{rel} written ({len(edited)} bytes)")
        finally:
            # Always restore the original source, even if a check failed.
            http_json(self.base + "/api/save", "PUT", {"path": rel, "content": original}, timeout=30)
            restored = open(path, encoding="utf-8").read()
        ok &= self.check("restore edited file", restored == original, rel)
        return ok

    def step_config(self) -> bool:
        cfg = http_json(self.base + "/api/config", timeout=30)
        sp = cfg.get("sim_params") or {}
        ok = (
            cfg.get("simulator") == "verilator"
            and sp.get("top") == "axi4_tb_top"
            and bool(cfg.get("filelist"))
        )
        return self.check("project run configuration", ok,
                          f"simulator={cfg.get('simulator')} top={sp.get('top')} "
                          f"files={len(cfg.get('filelist') or [])}")

    def step_compile(self, timeout: int) -> bool:
        t0 = time.time()
        try:
            r = http_json(self.base + "/api/compile", "POST", {"opts": {}}, timeout=timeout)
        except Exception as exc:
            return self.check("compile AXI4 UVM project", False, repr(exc))
        elapsed = time.time() - t0
        data = r.get("data") or {}
        artifact = data.get("artifact") or ""
        ok = (bool(r.get("ok")) and bool(artifact) and os.path.isfile(artifact)
              and bool(data.get("runnable")) and not data.get("elaborated"))
        note = data.get("stages", [{}])[-1].get("note", "") if data.get("stages") else ""
        if not ok:
            tail = (r.get("stderr") or r.get("error") or "")[-800:]
            return self.check("compile AXI4 UVM project", False, tail or str(data)[:300])
        return self.check("compile AXI4 UVM project", True,
                          f"artifact={artifact} ({elapsed:.1f}s"
                          + (f"; {note}" if note else "") + ")")

    def step_simulate(self, timeout: int) -> bool:
        t0 = time.time()
        try:
            r = http_json(self.base + "/api/simulate", "POST", {"opts": {}}, timeout=timeout)
        except Exception as exc:
            return self.check("simulate AXI4 UVM project", False, repr(exc))
        elapsed = time.time() - t0
        data = r.get("data") or {}
        ok = bool(r.get("ok"))
        log_text = data.get("log") or ""
        # Prefer the transcript written to disk for the log viewer.
        log_rel = data.get("log_file") or ""
        log_path = os.path.join(self.project, log_rel) if log_rel else ""
        if log_path and os.path.isfile(log_path):
            log_text = open(log_path, encoding="utf-8", errors="replace").read()
        counts = {sev: int(n) for sev, n in _UVM_TALLY_RE.findall(log_text)}
        uvm_ok = ("UVM Report Summary" in log_text
                  and counts.get("ERROR") == 0 and counts.get("FATAL") == 0)
        ok = ok and uvm_ok
        wf = data.get("waveform") or ""
        wf_ok = bool(wf) and os.path.isfile(wf) and os.path.getsize(wf) > 0
        ok = ok and wf_ok
        ok = self.check("simulate AXI4 UVM project", ok,
                        f"UVM_ERROR={counts.get('ERROR')} UVM_FATAL={counts.get('FATAL')} "
                        f"waveform={'yes' if wf_ok else 'no'} log={log_rel or '-'} ({elapsed:.1f}s)")
        ok &= self.check("simulation waveform file generated", wf_ok,
                         f"{wf} ({os.path.getsize(wf) if wf_ok else 0} bytes)")
        ok &= self.check("simulation log file generated", bool(log_path) and os.path.isfile(log_path),
                         f"{log_rel} ({len(log_text.splitlines())} lines)")
        return ok

    def step_viewers(self) -> bool:
        wl = http_json(self.base + "/api/waveform/list", timeout=30)
        waveforms = wl.get("waveforms") or []
        rel_wf = next((w for w in waveforms if w.endswith(".vcd")
                       and "axi4" in w.lower()), waveforms[0] if waveforms else "")
        ok = self.check("waveform listed by IDE", bool(rel_wf), str(waveforms[:4]))
        if rel_wf:
            html = http_json(self.base + "/api/waveform/view?path="
                             + urllib.parse.quote(rel_wf), timeout=60)
            ok &= self.check("waveform renders in IDE viewer",
                             isinstance(html, str) and ("window.__wave" in html or "<svg" in html),
                             f"{len(html) if isinstance(html, str) else 0} chars")
        ll = http_json(self.base + "/api/logs/list", timeout=30)
        logs = ll.get("logs") or []
        sim_logs = [l for l in logs if l.endswith("_sim.log")]
        ok &= self.check("simulation log listed by IDE", bool(sim_logs or logs),
                         f"{len(logs)} logs, newest={logs[0] if logs else '-'}")
        if logs:
            picked = sim_logs[0] if sim_logs else logs[0]
            lr = http_json(self.base + "/api/logs/read?path="
                           + urllib.parse.quote(picked), timeout=30)
            content = lr.get("content") or ""
            ok &= self.check("simulation log readable in IDE log pane",
                             "UVM Report Summary" in content or "UVM_INFO" in content,
                             f"{picked} ({len(content.splitlines())} lines)")
        return ok

    def step_ui(self) -> bool:
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            print(f"  [SKIP] browser UI check (playwright unavailable: {exc})")
            return True
        ok = True
        try:
            with sync_playwright() as p:
                try:
                    browser = p.chromium.launch()
                except Exception as exc:
                    print(f"  [SKIP] browser UI check (Chromium unavailable: {exc})")
                    return True
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    errors: List[str] = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(self.base + "/")
                    page.wait_for_function(
                        "(() => { const t = document.querySelector('#explorerTree')?.innerText || ''; "
                        "return t.includes('rtl') && t.includes('tb'); })()",
                        timeout=30000)
                    # Default UI language is English; menu labels are translated.
                    lang = page.evaluate("document.documentElement.lang")
                    menu = page.evaluate(
                        "Array.from(document.querySelectorAll('#menubar .menu-btn')).map(x=>x.innerText)")
                    ok &= self.check("UI default language is English",
                                     lang == "en" and "Project" in menu and "Verify" in menu,
                                     f"lang={lang} menus={menu}")
                    # Switch to German and back through the status-bar language selector.
                    page.select_option("#sbLangQuick", "de")
                    page.wait_for_timeout(300)
                    menu_de = page.evaluate(
                        "Array.from(document.querySelectorAll('#menubar .menu-btn')).map(x=>x.innerText)")
                    ok &= self.check("UI language switch to German",
                                     "Projekt" in menu_de and "Verifizieren" in menu_de,
                                     str(menu_de))
                    page.select_option("#sbLangQuick", "en")
                    page.wait_for_timeout(200)
                    # Open a file from the explorer and verify the Monaco model.
                    page.click('[data-view="explorer"]')
                    page.wait_for_selector("#explorerTree", timeout=10000)
                    page.wait_for_timeout(300)
                    # Top-level folders are expanded by default; the file row is
                    # visible directly once the explorer view is active.
                    page.wait_for_selector("#explorerTree >> text=axi4_slave_ctrl.sv",
                                           state="visible", timeout=10000)
                    page.click("#explorerTree >> text=axi4_slave_ctrl.sv")
                    page.wait_for_function(
                        "typeof _ed !== 'undefined' && _ed && _ed.getModel() && "
                        "_ed.getModel().getValue().includes('module axi4_slave_ctrl')",
                        timeout=20000)
                    ok &= self.check("UI shows project tree and opens a file in editor", True,
                                     "axi4_slave_ctrl.sv loaded in Monaco")
                    # Waveform + log viewer: the iframe must render the VCD and
                    # the log pane must show the UVM report summary.
                    page.click('[data-view="waveform"]')
                    page.wait_for_function(
                        "(() => { const f = document.querySelector('#waveformFrame'); "
                        "return f && f.src && f.src.includes('/api/waveform/view'); })()",
                        timeout=20000)
                    page.wait_for_function(
                        "document.querySelector('#logContent')?.textContent.includes('UVM Report Summary')",
                        timeout=20000)
                    log_text = page.inner_text("#logContent")
                    ok &= self.check("UI waveform and log panes populated",
                                     "UVM Report Summary" in log_text, "log pane shows UVM summary")
                    ok &= self.check("UI has no JavaScript errors", not errors, str(errors[:3]))
                    try:
                        out_dir = os.path.join(ROOT, "deliverables", "software-company",
                                               datetime.date.today().isoformat())
                        os.makedirs(out_dir, exist_ok=True)
                        page.screenshot(path=os.path.join(out_dir, "release-selftest-ui.png"))
                    except Exception:
                        pass
                finally:
                    browser.close()
        except Exception as exc:
            ok &= self.check("UI browser flow", False, repr(exc))
        return ok

    def report(self) -> dict:
        return {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "exe": self.exe,
            "exe_sha256": _sha256(self.exe) if os.path.isfile(self.exe) else "",
            "project": self.project,
            "checks": self.checks,
            "all_pass": all(c["ok"] for c in self.checks) and bool(self.checks),
        }


def _sha256(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Released SystemVerilogStudio.exe self-test")
    ap.add_argument("--exe", default=DEFAULT_EXE, help="release binary to test")
    ap.add_argument("--project", default=DEFAULT_PROJECT, help="project directory")
    ap.add_argument("--port", type=int, default=0, help="HTTP port (0 = auto)")
    ap.add_argument("--timeout", type=int, default=2400,
                    help="compile/simulate HTTP timeout (seconds)")
    ap.add_argument("--skip-compile", action="store_true",
                    help="skip the compile step (expects an up-to-date build)")
    ap.add_argument("--skip-ui", action="store_true", help="skip Playwright UI checks")
    ap.add_argument("--json", action="store_true", help="print JSON report")
    ap.add_argument("--report", default="", help="write JSON report to this path")
    args = ap.parse_args(argv)

    print("SystemVerilogStudio release self-test")
    print(f"  exe     : {os.path.abspath(args.exe)}")
    print(f"  project : {os.path.abspath(args.project)}")
    runner = Runner(args.exe, args.project, args.port or _free_port())
    ok = False
    try:
        if runner.start():
            ok = runner.step_tree()
            ok = runner.step_edit() and ok
            ok = runner.step_config() and ok
            if not args.skip_compile:
                ok = runner.step_compile(args.timeout) and ok
            ok = runner.step_simulate(args.timeout) and ok
            ok = runner.step_viewers() and ok
            if not args.skip_ui:
                ok = runner.step_ui() and ok
    except Exception as exc:
        runner.check("self-test aborted", False, repr(exc))
        ok = False
    finally:
        runner.stop()

    rep = runner.report()
    default_report = os.path.join(
        ROOT, "deliverables", "software-company",
        datetime.date.today().isoformat(), "release-selftest.json")
    report_path = args.report or default_report
    try:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=2, ensure_ascii=False)
    except OSError:
        pass
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(f"RESULT: {'PASS' if rep['all_pass'] else 'FAIL'}"
              f" ({sum(1 for c in rep['checks'] if c['ok'])}/{len(rep['checks'])} checks)")
        print(f"report: {report_path}")
    return 0 if rep["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
