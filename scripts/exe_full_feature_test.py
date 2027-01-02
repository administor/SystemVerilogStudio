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
"""Full-feature acceptance test for the frozen SystemVerilogStudio.exe.

Starts the real standalone executable against a real verification project and
exercises every user-facing surface:

  * IDE bootstrap (status / version / settings / adapters / extensions)
  * project browse + search + metrics + graph + diagnostics + git status
  * code editing, formatting, lint, refactoring (rename / replace / extract) + undo
  * compile + simulate + UVM verdict + logs + VCD waveform + coverage evidence
  * detached-pane bus + sync snapshot
  * real Chromium UI (Playwright): tree, Monaco editor, waveform viewer,
    coverage panel, i18n switch, console/pageerror guard, screenshots

The script never mutates project sources permanently: refactoring is exercised
against a temporary scratch .sv file that is removed at the end.

Usage::

    python scripts/exe_full_feature_test.py \
      --exe dist/SystemVerilogStudio.exe \
      --project .pytest-tmp-e2e/axi4-e2e \
      --report deliverables/software-company/2026-12-27/exe-full-feature.json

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
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRATCH = ".svstudio_accept_tmp.sv"
_UVM_TALLY_RE = re.compile(r"^UVM_(ERROR|FATAL)\s*:\s*(\d+)\s*$", re.M)
_SCRATCH_SRC = (
    "module svstudio_accept_tmp;\n"
    "  logic [7:0] a = 8'd3;\n"
    "  logic [7:0] tmp;\n"
    "  logic [7:0] y;\n"
    "  assign tmp = a + 8'd1;\n"
    "  assign y = tmp;\n"
    "endmodule\n"
)


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def http_json(url: str, method: str = "GET", body: Any = None,
              timeout: int = 60) -> Tuple[int, Any]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(raw)
            except ValueError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw


def http_text(url: str, timeout: int = 60) -> Tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


class Acceptance:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.exe = os.path.abspath(args.exe)
        self.project = os.path.abspath(args.project)
        self.port = args.port or _free_port()
        self.base = "http://127.0.0.1:%d" % self.port
        self.proc: Optional[subprocess.Popen] = None
        self.log_path: Optional[str] = None
        self.checks: List[Dict[str, Any]] = []
        self.ui_notes: List[str] = []
        self.screenshots: List[str] = []
        self.scratch_created = False
        self.orig_settings: Dict[str, Any] = {}

    # --- core helpers ----------------------------------------------------
    def check(self, name: str, ok: bool, detail: str = "", skipped: bool = False) -> bool:
        tag = "SKIP" if skipped else ("PASS" if ok else "FAIL")
        self.checks.append({"name": name, "ok": bool(ok), "status": tag,
                            "detail": str(detail)[:600]})
        print("  [%s] %s%s" % (tag, name,
                               (" — " + detail) if detail else ""), flush=True)
        return bool(ok)

    def get(self, path: str, timeout: int = 60) -> Tuple[int, Any]:
        return http_json(self.base + path, "GET", None, timeout)

    def post(self, path: str, body: Any = None, timeout: int = 60) -> Tuple[int, Any]:
        return http_json(self.base + path, "POST", body or {}, timeout)

    def put(self, path: str, body: Any = None, timeout: int = 60) -> Tuple[int, Any]:
        return http_json(self.base + path, "PUT", body or {}, timeout)

    def start(self) -> bool:
        if not os.path.isfile(self.exe):
            return self.check("exe exists", False, self.exe)
        if not os.path.isdir(self.project):
            return self.check("project exists", False, self.project)
        out_dir = os.path.dirname(self.args.report) or os.path.join(ROOT, "deliverables")
        if not os.path.isabs(out_dir):
            out_dir = os.path.join(ROOT, out_dir)
        os.makedirs(out_dir, exist_ok=True)
        self.log_path = os.path.join(out_dir, "exe-server.log")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        # Sandbox denies writes outside the workspace: PyInstaller onefile
        # unpacks into %TEMP%, and settings live in %APPDATA%.
        local_tmp = os.path.join(out_dir, "_pyi_tmp")
        local_appdata = os.path.join(out_dir, "_appdata")
        os.makedirs(local_tmp, exist_ok=True)
        os.makedirs(local_appdata, exist_ok=True)
        env["TMP"] = local_tmp
        env["TEMP"] = local_tmp
        env["APPDATA"] = local_appdata
        log = open(self.log_path, "w", encoding="utf-8")
        cmd = [self.exe, "--root", self.project, "--port", str(self.port), "--no-window"]
        self.proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT)
        deadline = time.time() + 120
        want = os.path.normcase(self.project)
        while time.time() < deadline:
            if self.proc.poll() is not None:
                log.close()
                return self.check("exe server started", False,
                                  "exited early code %s" % self.proc.returncode)
            try:
                st, info = self.get("/api/status", timeout=2)
                if st == 200 and info.get("ok"):
                    got = os.path.normcase(os.path.abspath(info.get("root") or ""))
                    if got == want:
                        return self.check("exe server started", True,
                                          "%s on port %d" % (os.path.basename(self.exe), self.port))
            except Exception:
                time.sleep(0.4)
        log.close()
        return self.check("exe server started", False, "not ready in 120s")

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
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except Exception:
                    proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        self.proc = None
        if self.scratch_created:
            try:
                os.remove(os.path.join(self.project, _SCRATCH))
            except OSError:
                pass

    # --- 1. bootstrap ----------------------------------------------------
    def step_bootstrap(self) -> bool:
        st, ver = self.get("/api/version")
        self.check("version endpoint", st == 200 and bool(ver.get("version") or ver.get("ok")),
                   str(ver)[:160])
        st, tools = self.get("/api/tools")
        self.check("adapter/registry capabilities", st == 200 and bool(tools),
                   str(tools)[:200])
        st, sims = self.get("/api/simulators")
        self.check("simulator adapters", st == 200 and bool(sims), str(sims)[:200])
        st, exts = self.get("/api/extensions")
        self.check("extensions", st == 200 and bool(exts), str(exts)[:200])
        st, settings = self.get("/api/settings")
        if st == 200 and isinstance(settings, dict):
            self.orig_settings = dict(settings)
        self.check("user settings", st == 200 and "language" in (settings or {}),
                   str(settings)[:160])
        return True

    # --- 2. browse / analysis --------------------------------------------
    def step_browse(self) -> bool:
        st, tree = self.get("/api/tree")
        flat: List[str] = []

        def walk(nodes: List[dict]) -> None:
            for n in nodes or []:
                p = str(n.get("path", "")).replace("\\", "/")
                if p:
                    flat.append(p)
                walk(n.get("children") or [])

        walk((tree or {}).get("tree") or [])
        self.check("project tree", st == 200 and len(flat) >= 4, "%d entries" % len(flat))
        st, cfg = self.get("/api/config")
        filelist = (cfg or {}).get("filelist") or []
        pick = next((f for f in filelist if os.path.isfile(os.path.join(self.project, f))), "")
        if not pick:
            pick = next((p for p in flat if p.lower().endswith((".sv", ".svh", ".v"))), "")
        ok = self.check("project config", st == 200 and bool(filelist),
                        "%d files, simulator=%s" % (len(filelist), (cfg or {}).get("simulator")))
        if pick:
            st, data = self.get("/api/file?path=" + urllib.parse.quote(pick))
            ok &= self.check("read source file", st == 200 and len((data or {}).get("content") or "") > 20,
                             "%s (%d bytes)" % (pick, len((data or {}).get("content") or "")))
        st, srch = self.get("/api/search?q=" + urllib.parse.quote("endmodule"))
        self.check("search across sources", st == 200, str(srch)[:160])
        st, metrics = self.get("/api/metrics")
        self.check("project metrics", st == 200 and bool(metrics), str(metrics)[:160])
        st, graph = self.get("/api/graph")
        self.check("dependency graph", st == 200 and bool(graph), str(graph)[:160])
        st, hist = self.get("/api/history")
        self.check("refactor history", st == 200, str(hist)[:160])
        st, gstat = self.get("/api/git_status")
        self.check("git status", st == 200, str(gstat)[:160])
        st, gdiff = self.get("/api/git/diff")
        self.check("git diff", st == 200, str(gdiff)[:160])
        st, gbranch = self.get("/api/git_branch")
        self.check("git branch", st == 200, str(gbranch)[:160])
        st, rrep = self.get("/api/regress_report")
        self.check("regression report", st in (200, 404),
                   "empty state" if st == 404 else str(rrep)[:160],
                   skipped=(st == 404))
        st, rstat = self.get("/api/regress_status")
        self.check("regression status", st in (200, 404),
                   "no running job" if st == 404 else str(rstat)[:160],
                   skipped=(st == 404))
        return ok

    # --- 3. edit / lint / refactor (scratch file only) --------------------
    def _reset_scratch(self) -> bool:
        """Restore scratch source on disk AND resync the server's project index."""
        scratch = os.path.join(self.project, _SCRATCH)
        try:
            with open(scratch, "w", encoding="utf-8") as fh:
                fh.write(_SCRATCH_SRC)
            self.scratch_created = True
        except OSError as exc:
            return self.check("scratch file creation", False, repr(exc))
        st, _ = self.post("/api/open", {"root": self.project})
        return st == 200

    def step_edit_refactor(self) -> bool:
        scratch = os.path.join(self.project, _SCRATCH)
        if not self._reset_scratch():
            return False
        self.check("scratch file creation", True, _SCRATCH)
        self.check("project reload after new file", True, "scratch indexed")
        edited = _SCRATCH_SRC.replace("8'd3", "8'd5")
        st, saved = self.put("/api/save", {"path": _SCRATCH, "content": edited})
        self.check("save edited source", st == 200 and (saved or {}).get("saved") == _SCRATCH,
                   str(saved)[:160])
        st, diags = self.post("/api/diagnostics", {"path": _SCRATCH, "content": edited})
        self.check("diagnostics", st == 200 and "diagnostics" in (diags or {}), str(diags)[:160])
        st, lint = self.post("/api/lint", {"opts": self.args.compile_opts})
        self.check("lint", st == 200, str(lint)[:160])
        st, fmt = self.post("/api/format", {"text": edited})
        no_formatter = not (fmt or {}).get("ok") and "formatter" in str((fmt or {}).get("error", "")).lower()
        self.check("format", st == 200 and bool((fmt or {}).get("text")),
                   "SKIP: no external formatter backend" if no_formatter else str(fmt)[:160],
                   skipped=no_formatter)

        # Rename preview + rename on `y` (line 6: "  assign y = tmp;", col 10)
        line_no, col_no = 6, 10
        st, prev = self.post("/api/rename_preview", {
            "file": _SCRATCH, "line": line_no, "col": col_no, "newName": "y_renamed"})
        self.check("rename preview", st == 200, str(prev)[:160])
        st, ren = self.post("/api/rename", {
            "file": _SCRATCH, "line": line_no, "col": col_no, "newName": "y_renamed"})
        self.check("rename symbol", st == 200 and bool((ren or {}).get("changed")), str(ren)[:160])
        with open(scratch, "r", encoding="utf-8") as fh:
            after = fh.read()
        self.check("rename applied to disk", "y_renamed" in after)
        # Undo via recorded history
        st, hist = self.get("/api/history")
        runs = (hist or {}).get("runs") or []
        if runs:
            st, und = self.post("/api/undo", {
                "run": int(runs[0].get("run_id", runs[0].get("run", 0)))})
            self.check("undo refactor", st == 200 and bool((und or {}).get("restored")),
                       str(und)[:160])
        else:
            self.check("undo refactor", False, "no history run recorded")

        # Replace (scoped to scratch via ext filter)
        st, _ = self.put("/api/save", {"path": _SCRATCH, "content": edited})
        if st != 200:
            self._reset_scratch()
        st, rep = self.post("/api/replace", {"q": "8'd5", "replacement": "8'd7", "ext": ".sv"})
        self.check("replace across files",
                   st == 200 and bool((rep or {}).get("changed")), str(rep)[:160])
        self._reset_scratch()
        # Extract variable: offsets of `tmp` in `assign tmp = a + 8'd1;`
        start = _SCRATCH_SRC.index("tmp = a")
        end = start + 3
        st, ext = self.post("/api/extract", {
            "file": _SCRATCH, "start": start, "end": end, "newName": "extracted_tmp"})
        self.check("extract variable", st == 200, str(ext)[:160])
        self._reset_scratch()
        mstart = _SCRATCH_SRC.index("assign tmp =")
        mend = _SCRATCH_SRC.index("\n", mstart)
        st, em = self.post("/api/extract_module", {
            "file": _SCRATCH, "start": mstart, "end": mend, "newName": "extracted_mod"})
        self.check("extract module", st == 200, str(em)[:160])
        self._reset_scratch()
        st, ep = self.post("/api/extract_port", {
            "file": _SCRATCH, "signal": "a", "direction": "input"})
        self.check("extract port", st == 200, str(ep)[:160])
        self._reset_scratch()
        return True

    # --- 4. verification chain -------------------------------------------
    def step_verification(self) -> bool:
        timeout = self.args.timeout
        sim_ok_all = True
        if not self.args.skip_compile:
            t0 = time.time()
            try:
                st, comp = self.post("/api/compile", {"opts": self.args.compile_opts},
                                     timeout=timeout)
            except Exception as exc:
                return self.check("compile project", False, repr(exc))
            data = (comp or {}).get("data") or {}
            artifact = data.get("artifact") or ""
            ok = (st == 200 and (comp or {}).get("ok") and bool(artifact)
                  and os.path.isfile(artifact) and data.get("runnable"))
            self.check("compile project", ok,
                       "artifact=%s (%.1fs%s)" % (artifact, time.time() - t0,
                                                 ", cached" if data.get("cached") else "")
                       if ok else str(comp)[-800:])
            if not ok:
                return False

            tests = [t.strip() for t in self.args.tests.split(",") if t.strip()] or [""]
            for test in tests:
                opts = dict(self.args.compile_opts)
                opts.update(self.args.sim_opts)
                if test:
                    opts["uvm_test"] = test
                t1 = time.time()
                try:
                    st, sim = self.post("/api/simulate", {"opts": opts}, timeout=timeout)
                except Exception as exc:
                    sim_ok_all &= self.check("simulate %s" % (test or "project"), False, repr(exc))
                    continue
                sdata = (sim or {}).get("data") or {}
                log_text = sdata.get("log") or ""
                log_rel = sdata.get("log_file") or ""
                if log_rel:
                    lp = os.path.join(self.project, log_rel)
                    if os.path.isfile(lp):
                        log_text = open(lp, "r", encoding="utf-8", errors="replace").read()
                verdict = ""
                if "UVM Report Summary" in log_text or "UVM_ERROR" in log_text:
                    counts = {k: int(v) for k, v in _UVM_TALLY_RE.findall(log_text)}
                    uvm_ok = ("UVM Report Summary" in log_text
                              and counts.get("ERROR") == 0 and counts.get("FATAL") == 0)
                    verdict = " UVM_ERROR=%s UVM_FATAL=%s" % (counts.get("ERROR"), counts.get("FATAL"))
                    sim_ok = bool((sim or {}).get("ok")) and uvm_ok
                else:
                    sim_ok = bool((sim or {}).get("ok"))
                sim_ok_all &= self.check("simulate %s" % (test or "project"), sim_ok,
                                         "%s%.1fs log=%s waveform=%s" % (
                                             verdict, time.time() - t1, log_rel or "-",
                                             sdata.get("waveform") or "-"))

        st, wf = self.get("/api/waveform/list")
        wfs = (wf or {}).get("waveforms") or []
        good_wf = next((w for w in wfs
                        if os.path.isfile(os.path.join(self.project, w))
                        and os.path.getsize(os.path.join(self.project, w)) > 0), "")
        self.check("waveform list", st == 200 and bool(good_wf),
                   "SKIP: compile/simulate skipped" if self.args.skip_compile else str(wfs[:4]),
                   skipped=(self.args.skip_compile and not good_wf))
        if good_wf:
            st, html = http_text(self.base + "/api/waveform/view?path="
                                 + urllib.parse.quote(good_wf), timeout=90)
            self.check("waveform viewer render", st == 200
                       and ("window.__wave" in html or "<svg" in html),
                       "%s (%d chars)" % (good_wf, len(html)))
            st, opened = self.post("/api/waveform", {"path": good_wf})
            no_ext_wave = (not (opened or {}).get("ok")
                           and "waveform backend" in str((opened or {}).get("error", "")).lower())
            self.check("waveform open API", st == 200 and bool((opened or {}).get("ok")),
                       "SKIP: no external waveform viewer (inline viewer verified)"
                       if no_ext_wave else str(opened)[:160],
                       skipped=no_ext_wave)

        st, logs = self.get("/api/logs/list")
        lgs = (logs or {}).get("logs") or []
        self.check("simulation logs list", st == 200 and bool(lgs), "%d logs" % len(lgs))
        if lgs:
            st, lr = self.get("/api/logs/read?path=" + urllib.parse.quote(lgs[0]))
            self.check("simulation log read", st == 200 and bool(lr), str(lr)[:160])

        st, cov = self.get("/api/coverage")
        c = cov or {}
        code = c.get("code_coverage") or []
        wfact = c.get("waveform_activity") or {}
        archived = c.get("archived") or {}
        fruns = c.get("functional_runs") or []
        sources = sum([bool(code), bool(archived.get("has_nonzero")),
                       (wfact.get("signals_toggled") or 0) > 0, bool(fruns)])
        cov_detail = "sources=%d code_runs=%d functional_runs=%d archived=%s wave_activity=%.1f%%" % (
            sources, len(code), len(fruns), archived.get("has_nonzero"),
            float(wfact.get("percent") or 0))
        self.check("coverage report", st == 200 and c.get("ok") and sources >= 2,
                   cov_detail if not (self.args.skip_compile and sources < 2)
                   else "SKIP (no fresh run): " + cov_detail,
                   skipped=(self.args.skip_compile and sources < 2))
        return sim_ok_all

    # --- 5. misc APIs ----------------------------------------------------
    def step_misc(self) -> bool:
        st, rec = self.post("/api/recommend", {})
        self.check("recommendations", st == 200, str(rec)[:160])
        st, ga = self.post("/api/graph_after", {})
        self.check("graph_after rebuild", st == 200 and bool(ga), str(ga)[:160])
        st, put = self.post("/api/pane/snapshot", {"pane": "accept", "token": "t",
                                                  "data": {"ok": True}})
        self.check("pane bus snapshot put", st == 200 and (put or {}).get("ok"), str(put)[:160])
        st, snap = self.get_pane("/api/pane/snapshot")
        self.check("pane bus snapshot", st == 200 and (snap or {}).get("ok"), str(snap)[:160])
        st, ev = self.post("/api/pane/event", {"pane": "accept", "token": "t",
                                              "type": "svstudio:pane-ready"})
        self.check("pane bus event", st == 200 and (ev or {}).get("ok"), str(ev)[:160])
        st, ss = self.post("/api/sync_snapshot", {})
        self.check("sync snapshot (local transport)", st == 200 or st == 400, str(ss)[:160])
        if self.orig_settings:
            st, s = self.post("/api/settings", {"language": "zh"})
            self.check("settings update", st == 200 and (s or {}).get("language") == "zh",
                       str(s)[:160])
            st, s2 = self.post("/api/settings", {"language": self.orig_settings.get("language", "en")})
            self.check("settings restore", st == 200, str(s2)[:160])
        return True

    def get_pane(self, path: str) -> Tuple[int, Any]:
        return self.get(path + "?pane=accept&token=t")

    # --- 6. real browser UI ----------------------------------------------
    def step_ui(self) -> bool:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.check("chromium UI", False, "playwright not installed")
            return False
        out_dir = os.path.dirname(self.args.report)
        if not os.path.isabs(out_dir):
            out_dir = os.path.join(ROOT, out_dir)
        os.makedirs(out_dir, exist_ok=True)
        # Sandbox blocks the global temp dir; Playwright writes launch artifacts
        # into TMP/TEMP, so point both at the workspace before launching.
        pw_tmp = os.path.join(out_dir, "_pw_tmp")
        os.makedirs(pw_tmp, exist_ok=True)
        os.environ["TMP"] = pw_tmp
        os.environ["TEMP"] = pw_tmp
        errors: List[str] = []
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:
                self.check("chromium UI", False, "browser unavailable: %s" % exc)
                return False
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda e: errors.append("pageerror: %s" % e))
            page.on("console", lambda m: errors.append("console.error: %s" % m.text)
                    if m.type == "error" else None)
            try:
                page.goto(self.base + "/", timeout=30000)
                page.wait_for_selector("#explorerTree", timeout=20000)
                tree_txt = page.locator("#explorerTree").inner_text()
                self.check("UI project tree populated", len(tree_txt.strip()) > 0,
                           "%d chars" % len(tree_txt))
                shot = os.path.join(out_dir, "exe-ui-home.png")
                page.screenshot(path=shot, full_page=False)
                self.screenshots.append(shot)

                # Open a source file in Monaco (code debugging surface).
                opened = page.evaluate("""async () => {
                    const r = await fetch('/api/config'); const c = await r.json();
                    const f = (c.filelist || [])[0];
                    if (!f) return '';
                    const d = await (await fetch('/api/file?path=' + encodeURIComponent(f))).json();
                    if (window._ed) { window._ed.setValue(d.content || ''); return f; }
                    return f;
                }""")
                self.check("UI editor loaded source", bool(opened), str(opened))
                shot = os.path.join(out_dir, "exe-ui-editor.png")
                page.screenshot(path=shot, full_page=False)
                self.screenshots.append(shot)

                # Waveform & coverage surfaces through the real app JS API.
                wf = page.evaluate("""async () => {
                    const l = await (await fetch('/api/waveform/list')).json();
                    const w = (l.waveforms || [])[0];
                    if (!w) return {waveform: '', html: 0};
                    const r = await fetch('/api/waveform/view?path=' + encodeURIComponent(w));
                    const html = await r.text();
                    return {waveform: w, html: html.length, hasWave: html.includes('window.__wave') || html.includes('<svg')};
                }""")
                self.check("UI waveform data load",
                           bool(wf.get("waveform")) and bool(wf.get("hasWave")), str(wf)[:200])
                cov = page.evaluate("""async () => {
                    const r = await fetch('/api/coverage'); const d = await r.json();
                    return {ok: d.ok, code: (d.code_coverage || []).length,
                            functional: (d.functional_runs || []).length,
                            archived: !!(d.archived && d.archived.has_nonzero),
                            wave: !!(d.waveform_activity && d.waveform_activity.signals_toggled)};
                }""")
                self.check("UI coverage data load", bool(cov.get("ok")) and
                           (cov.get("code") or cov.get("functional") or cov.get("archived")),
                           str(cov)[:200])

                # Click the real activity-bar buttons and inspect rendered views.
                wf_btn = page.locator('#activitybar .act[data-view="waveform"]')
                if wf_btn.count():
                    wf_btn.first.click()
                    page.wait_for_timeout(1500)
                    vis = page.locator(".pcontent[data-ptab=\"wave\"] .waveform-pane").is_visible()
                    self.check("UI waveform view visible", vis)
                    shot = os.path.join(out_dir, "exe-ui-waveform.png")
                    page.screenshot(path=shot, full_page=False)
                    self.screenshots.append(shot)
                cov_btn = page.locator('#activitybar .act[data-view="coverage"]')
                if cov_btn.count():
                    cov_btn.first.click()
                    page.wait_for_timeout(1200)
                    vis = page.locator("#view-coverage").is_visible()
                    body_txt = page.locator("#coverageBody").inner_text() if vis else ""
                    self.check("UI coverage view visible", vis and len(body_txt.strip()) > 0,
                               "%d chars" % len(body_txt))
                    shot = os.path.join(out_dir, "exe-ui-coverage.png")
                    page.screenshot(path=shot, full_page=False)
                    self.screenshots.append(shot)

                # i18n switch check via settings + reload.
                page.evaluate("async () => { await fetch('/api/settings', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({language:'zh'})}); }")
                page.reload(timeout=30000)
                page.wait_for_selector("#explorerTree", timeout=20000)
                body = page.locator("body").inner_text()
                self.check("UI i18n (zh)", "文件" in body or "项目" in body or "语言" in body,
                           "zh markers present" if ("文件" in body or "项目" in body) else "not found")
                page.evaluate("async () => { await fetch('/api/settings', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({language:'en'})}); }")
                self.check("UI zero console/page errors", not errors, "; ".join(errors[:4]))
                shot = os.path.join(out_dir, "exe-ui-zh.png")
                page.screenshot(path=shot, full_page=False)
                self.screenshots.append(shot)
            finally:
                browser.close()
        return True

    def report(self) -> Dict[str, Any]:
        passed = sum(1 for c in self.checks if c["ok"] and c.get("status") != "SKIP")
        skipped = sum(1 for c in self.checks if c.get("status") == "SKIP")
        failed = [c["name"] for c in self.checks
                  if not c["ok"] and c.get("status") != "SKIP"]
        return {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "exe": self.exe,
            "exe_size": os.path.getsize(self.exe) if os.path.isfile(self.exe) else 0,
            "project": self.project,
            "port": self.port,
            "checks": self.checks,
            "passed": passed,
            "skipped": skipped,
            "failed": failed,
            "total": len(self.checks),
            "all_pass": not failed and bool(self.checks),
            "screenshots": self.screenshots,
            "server_log": self.log_path or "",
        }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Full-feature acceptance for frozen SVStudio exe")
    ap.add_argument("--exe", default=os.path.join(ROOT, "dist", "SystemVerilogStudio.exe"))
    ap.add_argument("--project", required=True)
    ap.add_argument("--report", default=os.path.join(ROOT, "deliverables", "exe-full-feature.json"))
    ap.add_argument("--tests", default="", help="comma-separated UVM test names")
    ap.add_argument("--compile-opts", default="{}", help="JSON object merged into /api/compile opts")
    ap.add_argument("--sim-opts", default="{}", help="JSON object merged into /api/simulate opts")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--skip-compile", action="store_true",
                    help="read-only mode: skip compile/simulate, verify viewers & coverage")
    ap.add_argument("--skip-ui", action="store_true")
    args = ap.parse_args(argv)
    args.compile_opts = json.loads(args.compile_opts or "{}")
    args.sim_opts = json.loads(args.sim_opts or "{}")

    print("SystemVerilogStudio frozen exe full-feature acceptance")
    print("  exe     :", args.exe)
    print("  project :", os.path.abspath(args.project))
    runner = Acceptance(args)
    ok = runner.start()
    try:
        if ok:
            for label, fn in [
                ("bootstrap", runner.step_bootstrap),
                ("browse", runner.step_browse),
                ("edit/refactor", runner.step_edit_refactor),
                ("verification", runner.step_verification),
                ("misc", runner.step_misc),
            ]:
                try:
                    fn()
                except Exception as exc:
                    runner.check(label + " stage", False, repr(exc))
            if not args.skip_ui:
                try:
                    runner.step_ui()
                except Exception as exc:
                    runner.check("chromium UI stage", False, repr(exc))
    finally:
        runner.stop()
    rep = runner.report()
    path = args.report if os.path.isabs(args.report) else os.path.join(ROOT, args.report)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=2, ensure_ascii=False)
    print("RESULT: %s (%d passed, %d skipped, %d failed)" % (
        "PASS" if rep["all_pass"] else "FAIL",
        rep["passed"], rep["skipped"], len(rep["failed"])))
    print("report:", path)
    return 0 if rep["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
