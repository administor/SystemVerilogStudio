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
"""Browser-backed UI acceptance for SystemVerilogStudio (QA gate).

Drives the SPA through the Chrome DevTools Protocol so every feature view is
exercised the way a real user would see it: switch views, open a Verilog file,
click a refactor suggestion, inspect the waveform/log pane, measure layout
boxes, collect console errors, and walk the read-only API surface.

This is a standalone acceptance *tool* (a sibling of ``verify_delivery.py``),
not a pytest case -- it needs a running webapp and a Chromium browser. It is
kept in ``scripts/`` so ``tests/`` stays pure pytest.

Usage::

    SystemVerilogStudio web --root <project> --port 8812
    python scripts/ui_acceptance.py --port 8812

Outputs ``deliverables/software-company/<YYYY-MM-DD>/ui-test/report.json``
plus one PNG per feature view (override with ``--out``). Exit code 0 when all
checks pass, 1 otherwise.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

REPO_ROOT = Path(__file__).resolve().parents[1]
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]

# Read-only routes only. Mutating routes (rename/replace/compile/simulate/
# git_*/project_save/undo/settings) are deliberately excluded.
GET_ROUTES = [
    "/", "/api/status", "/api/settings", "/api/version", "/api/tools",
    "/api/extensions", "/api/simulators", "/api/tree", "/api/metrics",
    "/api/graph", "/api/history", "/api/config", "/api/git_status",
    "/api/git_branch", "/api/regress_status", "/api/regress_report",
    "/api/waveform/list", "/api/logs/list", "/api/pane/events",
]
POST_ROUTES = ["/api/recommend", "/api/graph_after"]

VIEWS = [
    ("explorer", "文件浏览器 / 编辑器"),
    ("metrics", "复杂度度量"),
    ("recommend", "智能重构"),
    ("graph", "设计类图"),
    ("search", "项目查找"),
    ("waveform", "波形与日志"),
]


def http_json(url: str, method: str = "GET"):
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


class CDP:
    """Minimal synchronous CDP client."""

    def __init__(self, ws_url: str):
        self.ws = connect(ws_url, max_size=32 * 1024 * 1024)
        self.seq = 0

    def call(self, method: str, params=None, timeout: float = 40.0):
        self.seq += 1
        mid = self.seq
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = max(1.0, deadline - time.time())
            msg = json.loads(self.ws.recv(timeout=remaining))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(method)

    def evaluate(self, expression: str, await_promise: bool = False):
        result = self.call("Runtime.evaluate", {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": await_promise,
        })
        if "exceptionDetails" in result:
            return {"__js_error": str(result["exceptionDetails"].get("text", "unknown"))}
        return result.get("result", {}).get("value")

    def screenshot(self, path: Path):
        data = self.call("Page.captureScreenshot", {"format": "png"})["data"]
        path.write_bytes(base64.b64decode(data))

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def start_edge(edge: str, profile: Path, port: int):
    profile.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [edge, "--headless=new", "--disable-gpu", "--no-first-run",
         "--no-default-browser-check", "--disable-extensions",
         "--disable-popup-blocking",
         f"--remote-debugging-port={port}", "--remote-allow-origins=*",
         f"--user-data-dir={profile.as_posix()}",
         "--window-size=1600,900", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        try:
            http_json(f"http://127.0.0.1:{port}/json/version")
            return proc
        except Exception:
            time.sleep(0.25)
    proc.terminate()
    raise RuntimeError("CDP endpoint did not come up")


def open_tab(port: int, url: str) -> str:
    endpoint = "http://127.0.0.1:%d/json/new?%s" % (
        port, urllib.parse.quote("about:blank", safe=""))
    tab = http_json(endpoint, method="PUT")
    return tab["webSocketDebuggerUrl"]


def rgb_is_dark(css: str) -> bool:
    """Return True for a dark computed background colour."""
    import re
    nums = [int(n) for n in re.findall(r"\d+", css or "")[:3]]
    if len(nums) < 3:
        return False
    return (nums[0] + nums[1] + nums[2]) / 3 < 90


class Report:
    def __init__(self):
        self.checks = []

    def add(self, name: str, passed, detail: str = ""):
        self.checks.append({"name": name, "pass": bool(passed), "detail": str(detail)})
        print(("  PASS  " if passed else "  FAIL  ") + name + ("  -- " + detail if detail else ""))

    @property
    def failed(self):
        return [c for c in self.checks if not c["pass"]]


def api_sweep(base: str, report: Report) -> dict:
    results = {}
    # A 404 from these two endpoints is a legitimate "no job / no report yet"
    # business response, not a broken route.
    expected_404 = {"/api/regress_status", "/api/regress_report"}
    for route in GET_ROUTES:
        try:
            with urllib.request.urlopen(base + route, timeout=20) as r:
                body = r.read(4096)
                status = r.status
            results[route] = {"status": status, "bytes": len(body)}
            ok = status == 200 or (route in expected_404 and status == 404)
            report.add("GET " + route, ok, f"status={status}")
        except urllib.error.HTTPError as exc:
            results[route] = {"status": exc.code}
            ok = route in expected_404 and exc.code == 404
            report.add("GET " + route, ok, f"status={exc.code} (expected no-data 404)")
        except Exception as exc:
            results[route] = {"error": str(exc)}
            report.add("GET " + route, False, str(exc))
    for route in POST_ROUTES:
        try:
            req = urllib.request.Request(
                base + route, data=b"{}", method="POST",
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read(4096)
                results[route] = {"status": r.status, "bytes": len(body)}
            report.add("POST " + route, r.status == 200, f"status={r.status}")
        except Exception as exc:
            results[route] = {"error": str(exc)}
            report.add("POST " + route, False, str(exc))
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8812)
    ap.add_argument("--cdp-port", type=int, default=9223)
    ap.add_argument("--out", default="")
    ap.add_argument("--edge", default="")
    args = ap.parse_args()

    base = f"http://127.0.0.1:{args.port}"
    # Default to the dated deliverables folder, NOT .pytest-tmp: pytest's
    # --basetemp wipes that scratch dir and would delete the evidence.
    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = REPO_ROOT / out
    else:
        out = (REPO_ROOT / "deliverables" / "software-company"
               / datetime.date.today().isoformat() / "ui-test")
    out.mkdir(parents=True, exist_ok=True)

    edge = args.edge or next((p for p in EDGE_CANDIDATES if Path(p).is_file()), "")
    if not edge:
        print("No Chromium/Edge browser found", file=sys.stderr)
        return 2

    report = Report()
    print("== API sweep ==")
    api_results = api_sweep(base, report)

    print("== Browser acceptance ==")
    # Unique profile per run: a leftover headless process otherwise holds an
    # exclusive lock on the user-data dir and the next run cannot start. It is
    # removed in the finally block so the deliverables folder stays lean.
    profile = out / ("edge-cdp-%d" % time.time_ns())
    proc = start_edge(edge, profile, args.cdp_port)
    cdp = None
    try:
        ws_url = open_tab(args.cdp_port, base + "/")
        cdp = CDP(ws_url)
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": """
            window.__qaErrors = [];
            window.addEventListener('error', function (e) {
              window.__qaErrors.push('error: ' + e.message);
            });
            window.addEventListener('unhandledrejection', function (e) {
              window.__qaErrors.push('rejection: ' + String(e.reason));
            });
            var _ce = console.error;
            console.error = function () {
              window.__qaErrors.push('console: ' + Array.prototype.join.call(arguments, ' '));
              return _ce.apply(console, arguments);
            };
        """})
        cdp.call("Page.navigate", {"url": base + "/"})
        # Wait for the SPA to finish auto-opening the project.
        ready = False
        for _ in range(80):
            # `State` is a top-level `const` (global lexical scope), NOT a
            # property of `window`; and Monaco is lazily loaded on first file
            # open, so it is absent on the welcome/first paint.
            state = cdp.evaluate(
                "({ready: document.readyState, "
                " proj: (document.querySelector('#explorerRoot')||{}).textContent || '',"
                " files: typeof State !== 'undefined' ? State.allFiles.length : 0})")
            if isinstance(state, dict) and state.get("ready") == "complete" \
                    and state.get("files", 0) > 0:
                ready = True
                break
            time.sleep(0.5)
        report.add("SPA loads project tree", ready, "project files > 0")
        cdp.screenshot(out / "01-initial.png")

        # Global layout geometry.
        geom = cdp.evaluate("""(() => {
          const box = (s) => { const e = document.querySelector(s); if (!e) return null;
            const r = e.getBoundingClientRect(); return {x:Math.round(r.x), y:Math.round(r.y),
              w:Math.round(r.width), h:Math.round(r.height)}; };
          return {
            activitybar: box('#activitybar'), sidebar: box('#primarySidebar'),
            main: box('#main'), statusbar: box('#statusbar'), menubar: box('#menubar'),
            viewport: {w: window.innerWidth, h: window.innerHeight},
            scrollW: document.documentElement.scrollWidth,
            overflowX: document.documentElement.scrollWidth - window.innerWidth
          };
        })()""")
        report.add("no horizontal overflow", isinstance(geom, dict)
                   and geom.get("overflowX", 999) <= 2, json.dumps(
                       {"overflowX": (geom or {}).get("overflowX")}))
        for key in ("activitybar", "sidebar", "main", "statusbar", "menubar"):
            b = (geom or {}).get(key) or {}
            report.add(f"layout box #{key} visible", b.get("w", 0) > 0 and b.get("h", 0) > 0,
                       json.dumps(b))

        # Per-view switching + screenshots.
        for idx, (view, label) in enumerate(VIEWS, start=2):
            cdp.evaluate(f"switchView('{view}')")
            time.sleep(1.0)
            info = cdp.evaluate("""(() => {
              const active = document.querySelector('#activitybar .act.active');
              const vis = [...document.querySelectorAll('.feature-view')]
                .filter(e => !e.classList.contains('hidden')).map(e => e.id);
              const container = document.querySelector('#mainContent');
              const r = container ? container.getBoundingClientRect() : null;
              return {activeView: typeof State !== 'undefined' ? State.activeView : null,
                      activeBtn: active ? active.dataset.view : null,
                      visible: vis, mainW: r ? Math.round(r.width) : 0,
                      mainH: r ? Math.round(r.height) : 0};
            })()""")
            expected = None if view in ("explorer", "chat") else "view-" + view
            ok = isinstance(info, dict) and info.get("activeView") == view \
                and info.get("activeBtn") == view \
                and (expected is None or expected in info.get("visible", []))
            report.add(f"view '{label}' switches + activity bar syncs", ok, json.dumps(info))
            cdp.screenshot(out / f"{idx:02d}-{view}.png")

        # Editor: open a SystemVerilog file and check the dark theme.
        cdp.evaluate("switchView('explorer')")
        opened = cdp.evaluate("""(async () => {
          const p = State.allFiles.find(x => /\\.(sv|svh|v)$/.test(x));
          if (!p) return null;
          await openFile(p);
          showEditor();
          return p;
        })()""", await_promise=True)
        time.sleep(1.0)
        theme = cdp.evaluate("""(() => {
          const el = document.querySelector('#editor .monaco-editor');
          if (!el) return null;
          const bg = getComputedStyle(el.querySelector('.monaco-editor-background') || el).backgroundColor;
          return {classes: el.className, bg: bg,
                  optTheme: typeof State !== 'undefined' && State.settings ? State.settings.theme : null};
        })()""")
        report.add("editor opens a .sv file", bool(opened), str(opened))
        report.add("Monaco uses dark theme (matches IDE chrome)",
                   isinstance(theme, dict) and ("vs-dark" in theme.get("classes", "")
                                                or rgb_is_dark(theme.get("bg", ""))),
                   json.dumps(theme))
        cdp.screenshot(out / "08-editor-open.png")

        # Refactor view: split before/after + click-to-annotate rationale.
        cdp.evaluate("switchView('recommend')")
        time.sleep(1.2)
        rec = cdp.evaluate("""(() => {
          const cards = document.querySelectorAll('#recommendViewList .rec-card');
          const split = document.querySelector('#recommendViewList .rec-split');
          const cols = split ? getComputedStyle(split).gridTemplateColumns : '';
          const lines = document.querySelectorAll('#recommendViewList .rec-line');
          return {cards: cards.length, cols: cols, lines: lines.length};
        })()""")
        report.add("refactor cards rendered", isinstance(rec, dict) and rec.get("cards", 0) > 0,
                   json.dumps(rec))
        report.add("refactor before/after is a 2-column split",
                   isinstance(rec, dict) and len(rec.get("cols", "").split()) == 2,
                   json.dumps(rec))
        ann = cdp.evaluate("""(() => {
          const line = document.querySelector('#recommendViewList .rec-line');
          if (!line) return {clicked: false};
          line.click();
          const open = [...document.querySelectorAll('#recommendViewList .rec-annotation')]
            .filter(e => !e.hidden);
          return {clicked: true, open: open.length, text: open[0] ? open[0].textContent.trim().slice(0, 120) : ''};
        })()""")
        report.add("clicking a code line reveals rationale annotation",
                   isinstance(ann, dict) and ann.get("open", 0) == 1, json.dumps(ann))
        cdp.screenshot(out / "09-recommend-annotation.png")

        # Waveform + log live in separate tabs of the bottom panel.
        cdp.evaluate("switchView('waveform')")
        time.sleep(1.5)
        wave = cdp.evaluate("""(() => {
          const panel = document.querySelector('#panel');
          const waveTab = document.querySelector('.ptab[data-ptab="wave"]');
          const wavePane = document.querySelector('.pcontent[data-ptab="wave"] .waveform-pane');
          const frame = document.querySelector('#waveformFrame');
          const log = document.querySelector('#logContent');
          const r = wavePane ? wavePane.getBoundingClientRect() : {width:0, height:0};
          let frameBg = null;
          try {
            const d = frame.contentDocument;
            if (d && d.body) frameBg = getComputedStyle(d.body).backgroundColor;
          } catch (e) { frameBg = 'cross-origin'; }
          return {panelOpen: !!panel && !panel.classList.contains('hidden'),
                  waveActive: !!waveTab && waveTab.classList.contains('active'),
                  paneW: Math.round(r.width), paneH: Math.round(r.height),
                  frameSrc: frame ? frame.src : '', frameBg: frameBg,
                  logLen: log ? log.textContent.trim().length : 0,
                  logHead: log ? log.textContent.trim().slice(0, 60) : ''};
        })()""")
        report.add("waveform lives in a bottom-panel tab with real size",
                   isinstance(wave, dict) and wave.get("panelOpen") is True
                   and wave.get("waveActive") is True
                   and wave.get("paneW", 0) > 0 and wave.get("paneH", 0) > 0,
                   json.dumps(wave))
        report.add("waveform iframe loaded a VCD",
                   isinstance(wave, dict) and "/api/waveform/view" in wave.get("frameSrc", ""),
                   json.dumps(wave))
        report.add("waveform page uses dark theme (matches IDE chrome)",
                   isinstance(wave, dict) and rgb_is_dark(wave.get("frameBg", "")),
                   json.dumps(wave))
        simlog = cdp.evaluate("""(() => {
          const tab = document.querySelector('.ptab[data-ptab="slog"]');
          if (tab) tab.click();
          const log = document.querySelector('#logContent');
          const pane = document.querySelector('.pcontent[data-ptab="slog"]');
          return {slogActive: !!pane && pane.classList.contains('active'),
                  panelOpen: !document.querySelector('#panel').classList.contains('hidden'),
                  logLen: log ? log.textContent.trim().length : 0,
                  logHead: log ? log.textContent.trim().slice(0, 60) : ''};
        })()""")
        report.add("simulation log has its own bottom-panel tab (auto-loaded)",
                   isinstance(simlog, dict) and simlog.get("slogActive") is True
                   and simlog.get("logLen", 0) > 0
                   and "尚未加载日志" not in simlog.get("logHead", ""),
                   json.dumps(simlog))
        # Return to the waveform tab for the interactive viewer assertions below.
        cdp.evaluate("document.querySelector('.ptab[data-ptab=\"wave\"]').click()")

        # ---- Verdi-style interactive waveform (INTERFACES.md 12.3.1) ----
        # The viewer lives inside the same-origin iframe; reach into it via
        # contentWindow.__wave (exposed purely for automated acceptance).
        wv = cdp.evaluate("""(() => {
          const f = document.querySelector('#waveformFrame');
          if (!f || !f.contentWindow) return {ok:false, why:'no iframe'};
          const w = f.contentWindow.__wave;
          if (!w) return {ok:false, why:'no __wave hook'};
          const before = w.getState();
          w.zoomAt(0.5, before.end / 2);          // zoom in 2x
          const zoomed = w.getState();
          w.setCursor('A', Math.round(before.end * 0.25));
          w.setCursor('B', Math.round(before.end * 0.75));
          const measured = w.getState();
          w.fit();                                 // back to full range
          const after = w.getState();
          return {ok:true, before:before, zoomed:zoomed,
                  measured:measured, after:after,
                  valAt0: w.valueAt(0, 0),
                  toolbar: !!f.contentWindow.document.getElementById('tb-in'),
                  svg: !!f.contentWindow.document.getElementById('wave-svg')};
        })()""")
        report.add("waveform viewer exposes interaction hooks",
                   isinstance(wv, dict) and wv.get("ok") is True, json.dumps(wv))
        report.add("waveform zoom narrows the visible time window",
                   isinstance(wv, dict) and wv.get("zoomed", {}).get("t1", 0)
                   - wv.get("zoomed", {}).get("t0", 0)
                   < wv.get("before", {}).get("t1", 1)
                   - wv.get("before", {}).get("t0", 0),
                   json.dumps({"before": (wv or {}).get("before"),
                               "zoomed": (wv or {}).get("zoomed")}))
        report.add("waveform cursor A/B measures delta-t",
                   isinstance(wv, dict) and wv.get("measured", {}).get("dt", 0) > 0,
                   json.dumps((wv or {}).get("measured")))
        report.add("waveform Fit restores full time range",
                   isinstance(wv, dict)
                   and wv.get("after", {}).get("t0", -1) == 0
                   and wv.get("after", {}).get("t1", 0) == wv.get("after", {}).get("end", -1),
                   json.dumps((wv or {}).get("after")))
        report.add("waveform valueAt reads signal at a timestamp",
                   isinstance(wv, dict) and wv.get("valAt0") is not None,
                   json.dumps({"valAt0": (wv or {}).get("valAt0")}))
        report.add("waveform has toolbar + drawable SVG canvas",
                   isinstance(wv, dict) and wv.get("toolbar") and wv.get("svg"),
                   json.dumps({"toolbar": (wv or {}).get("toolbar"),
                               "svg": (wv or {}).get("svg")}))
        cdp.screenshot(out / "10-waveform-zoomed.png")

        # ---- VSCode-style chrome: command center + sidebar sections ----
        chrome = cdp.evaluate("""(() => {
          const cc = document.getElementById('cmdCenter');
          const secs = [...document.querySelectorAll('#primarySidebar .sb-section')]
            .map(e => ({name: e.getAttribute('data-section'),
                        title: (e.querySelector('.sb-section-title')||{}).textContent || '',
                        bodyHidden: !!(e.querySelector('.sb-section-body')||{}).hidden}));
          return {cmdCenter: !!cc, cmdText: cc ? cc.textContent.trim().slice(0,40) : '',
                  gear: !!document.getElementById('activityGear'),
                  sections: secs,
                  overflowX: document.documentElement.scrollWidth - window.innerWidth};
        })()""")
        report.add("VSCode command center present",
                   isinstance(chrome, dict) and chrome.get("cmdCenter") is True,
                   json.dumps(chrome))
        report.add("sidebar has collapsible view sections",
                   isinstance(chrome, dict) and len(chrome.get("sections", [])) >= 2,
                   json.dumps((chrome or {}).get("sections")))
        report.add("activity bar has settings entry",
                   isinstance(chrome, dict) and chrome.get("gear") is True,
                   json.dumps({"gear": (chrome or {}).get("gear")}))
        report.add("no horizontal overflow after UI polish",
                   isinstance(chrome, dict) and chrome.get("overflowX", 999) <= 2,
                   json.dumps({"overflowX": (chrome or {}).get("overflowX")}))

        # Sidebar section collapse is interactive ("files" section; the
        # "Open Editors" section was deliberately removed from the explorer).
        collapse = cdp.evaluate("""(() => {
          const t = document.querySelector('.sb-section[data-section="files"] .sb-section-title');
          if (!t) return {ok:false};
          const body = t.parentNode.querySelector('.sb-section-body');
          const was = body.hidden; t.click(); const now = body.hidden;
          t.click();  // restore
          return {ok:true, changed: was !== now, restored: body.hidden === was};
        })()""")
        report.add("sidebar section toggles collapse",
                   isinstance(collapse, dict) and collapse.get("changed") is True
                   and collapse.get("restored") is True, json.dumps(collapse))

        # ---- Detachable panes: a REAL independent window, never a DOM overlay ----
        popped_state = cdp.evaluate("""(() => {
          if (typeof window.Dock === 'undefined') return {ok:false, why:'no Dock'};
          const panes = Dock.panes();
          const before = Dock.isPopped('log');
          Dock.pop('log');
          return {ok:true, panes:panes, before:before,
            popped: Dock.isPopped('log'), mode: Dock.mode('log'),
            overlayWins: document.querySelectorAll('.float-window, [class*="float-"]').length,
            placeholder: !!document.querySelector('[data-pane-placeholder="log"]'),
            offsite: !!document.querySelector('.log-pane.pane-offsite'),
            last: Dock.lastWindow(), windows: Dock.windows(),
            dotted: {
              badges: document.querySelectorAll('.badge, [id$="Badge"]').length,
              sidebarIcons: document.querySelectorAll('.sidebar-header-actions, .sb-icon-btn').length
            },
            tools: document.querySelectorAll('[data-pane-tools]').length};
        })()""")
        # A genuinely separate window shows up as its own browser target.
        time.sleep(0.8)
        try:
            tabs = http_json("http://127.0.0.1:%d/json/list" % args.cdp_port)
            pop_targets = [t for t in tabs
                           if "popout.html" in (t.get("url") or "")]
        except Exception as exc:
            pop_targets, tab_err = [], str(exc)

        # End-to-end: attach to the NEW window and verify it really received
        # the pane snapshot over the bus, then use its own "嵌回主窗口" button.
        child_view = {"ok": False, "why": "no popout target"}
        child_cdp = None
        if pop_targets and pop_targets[0].get("webSocketDebuggerUrl"):
            try:
                child_cdp = CDP(pop_targets[0]["webSocketDebuggerUrl"])
                child_cdp.call("Runtime.enable")
                child_view = child_cdp.evaluate("""(async () => {
                  const start = Date.now();
                  while (Date.now() - start < 6000) {
                    const pre = document.querySelector('#pw-body .pw-log');
                    if (pre && pre.textContent.length > 0) {
                      return {ok:true,
                        title: document.getElementById('pw-title').textContent,
                        textLen: pre.textContent.length,
                        head: pre.textContent.slice(0, 60),
                        hasDock: !!document.getElementById('pw-more')};
                    }
                    await new Promise(r => setTimeout(r, 200));
                  }
                  return {ok:false,
                    body: (document.getElementById('pw-body')||{}).textContent};
                })()""", await_promise=True)
                if child_view and child_view.get("ok"):
                    # "…" menu -> 嵌回主窗口 (works in browser windows too)
                    child_cdp.evaluate("document.getElementById('pw-more').click();"
                                       "document.querySelector('.pane-menu .pane-menu-item').click()")
            except Exception as exc:
                child_view = {"ok": False, "error": str(exc)}
            finally:
                if child_cdp:
                    child_cdp.close()
        # The child's dock event travels over the bus; give the main window's
        # 400 ms poll one cycle before checking the re-docked state.
        time.sleep(1.2)
        docked_via_child = cdp.evaluate("""(() => ({
            popped: Dock.isPopped('log'),
            offsite: !!document.querySelector('.log-pane.pane-offsite'),
            placeholder: !!document.querySelector('[data-pane-placeholder="log"]')
        }))()""")
        report.add("detached window renders the pane snapshot from the bus",
                   isinstance(child_view, dict) and child_view.get("ok") is True
                   and child_view.get("textLen", 0) > 100
                   and child_view.get("hasDock") is True,
                   json.dumps(child_view))
        report.add("child window's 嵌回主窗口 button docks the pane back",
                   isinstance(docked_via_child, dict)
                   and docked_via_child.get("popped") is False
                   and docked_via_child.get("offsite") is False
                   and docked_via_child.get("placeholder") is False,
                   json.dumps(docked_via_child))

        restored_state = cdp.evaluate("""(() => {
          Dock.dock('log');
          return {popped: Dock.isPopped('log'),
            overlayWins: document.querySelectorAll('.float-window, [class*="float-"]').length,
            placeholder: !!document.querySelector('[data-pane-placeholder="log"]'),
            offsite: !!document.querySelector('.log-pane.pane-offsite'),
            nodeBack: !!document.querySelector('.log-pane')};
        })()""")
        dock = {"ok": (popped_state or {}).get("ok"),
                "panes": (popped_state or {}).get("panes", []),
                "tools": (popped_state or {}).get("tools", 0),
                "popped": popped_state, "restored": restored_state}
        report.add("Dock API available with >= 8 panes",
                   isinstance(popped_state, dict) and popped_state.get("ok") is True
                   and len(popped_state.get("panes", [])) >= 8, json.dumps(dock))
        report.add("every pane has a detach toolbar",
                   (popped_state or {}).get("tools", 0) >= 8,
                   json.dumps({"tools": (popped_state or {}).get("tools")}))
        report.add("pane pops out into a REAL independent window + placeholder",
                   (popped_state or {}).get("popped") is True
                   and (popped_state or {}).get("mode") == "window"
                   and (popped_state or {}).get("overlayWins", 9) == 0
                   and (popped_state or {}).get("placeholder") is True
                   and (popped_state or {}).get("offsite") is True
                   and "popout.html?pane=log&token=" in
                       ((popped_state or {}).get("last") or {}).get("url", ""),
                   json.dumps(popped_state))
        report.add("detached pane is a separate browser target (not an overlay)",
                   len(pop_targets) >= 1,
                   json.dumps({"targets": [t.get("url") for t in pop_targets],
                               "error": locals().get("tab_err", "")}))
        report.add("pane docks back to its original position",
                   (restored_state or {}).get("popped") is False
                   and (restored_state or {}).get("overlayWins", 9) == 0
                   and (restored_state or {}).get("placeholder") is False
                   and (restored_state or {}).get("offsite") is False
                   and (restored_state or {}).get("nodeBack") is True,
                   json.dumps(restored_state))
        report.add("sidebar/activity-bar icon dots removed",
                   ((popped_state or {}).get("dotted") or {}).get("badges", 9) == 0
                   and ((popped_state or {}).get("dotted") or {}).get("sidebarIcons", 9) == 0,
                   json.dumps((popped_state or {}).get("dotted")))
        cdp.screenshot(out / "11-ui-polish.png")

        # Popout window page is served and offline.
        try:
            with urllib.request.urlopen(base + "/popout.html?pane=log", timeout=10) as r:
                pop_html = r.read().decode("utf-8", "replace")
            pop_ok = ("<!DOCTYPE html>" in pop_html and "pw-more" in pop_html
                      and "<script src=" not in pop_html and "http://" not in pop_html)
        except Exception as exc:
            pop_html, pop_ok = str(exc), False
        report.add("popout.html served & fully offline",
                   pop_ok, json.dumps({"bytes": len(pop_html)}))

        # Independent-window transport: snapshot round trip over the pane bus.
        try:
            req = urllib.request.Request(
                base + "/api/pane/snapshot",
                data=json.dumps({"pane": "cdpcheck", "token": "t1",
                                 "data": {"kind": "log", "text": "bus-ok"}}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=10) as r:
                pushed = json.loads(r.read().decode("utf-8"))
            with urllib.request.urlopen(
                    base + "/api/pane/snapshot?pane=cdpcheck&token=t1", timeout=10) as r:
                pulled = json.loads(r.read().decode("utf-8"))
            bus_ok = (pushed.get("ok") is True and pulled.get("ok") is True
                      and pulled["data"]["text"] == "bus-ok")
        except Exception as exc:
            bus_ok, pushed, pulled = False, str(exc), {}
        report.add("pane bus round-trips a detached window snapshot", bus_ok,
                   json.dumps({"push": pushed, "pull": pulled}))

        # Menu bar still renders after removing the debug inline script.
        menu = cdp.evaluate("""(() => {
          const b = document.querySelector('[data-menu="project"]');
          if (!b) return {ok:false};
          b.click();
          const dd = document.getElementById('menu-project');
          const open = dd ? dd.style.display !== 'none' : false;
          const items = dd ? dd.querySelectorAll('.menu-item').length : 0;
          if (typeof closeAllMenus === 'function') closeAllMenus();
          return {ok:true, open:open, items:items};
        })()""")
        report.add("menu bar renders & opens after debug script removal",
                   isinstance(menu, dict) and menu.get("open") is True
                   and menu.get("items", 0) > 0, json.dumps(menu))

        errs = cdp.evaluate("window.__qaErrors || []")
        real_errs = [e for e in (errs or []) if "favicon" not in str(e).lower()]
        report.add("no uncaught JS/console errors", len(real_errs) == 0,
                   json.dumps(real_errs[:8]))
    finally:
        if cdp:
            cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        # A headless Chromium profile is ~60 MB of pure scratch -- never leave
        # it behind in the deliverables tree.
        shutil.rmtree(profile, ignore_errors=True)

    summary = {
        "total": len(report.checks),
        "passed": len(report.checks) - len(report.failed),
        "failed": len(report.failed),
        "checks": report.checks,
        "api": api_results,
    }
    (out / "report.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
    print("\n== SUMMARY == %d/%d passed, %d failed ==" % (
        summary["passed"], summary["total"], summary["failed"]))
    for c in report.failed:
        print("  FAILED: " + c["name"] + "  -- " + c["detail"][:200])
    print("Report: " + str(out / "report.json"))
    return 0 if not report.failed else 1


if __name__ == "__main__":
    sys.exit(main())
