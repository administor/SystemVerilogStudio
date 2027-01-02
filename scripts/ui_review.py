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
"""Automated UI review: screenshots of every workbench state + flat-theme audit.

Every run wipes the review directory first, then captures a fresh screenshot of
each UI state into ``deliverables/ui-review/`` together with ``report.json``
(theme checks + file list). The stale screenshots from the previous run never
pile up, so what you review is always the current build.

Usage:
    python scripts/ui_review.py                 # launch demo IDE + capture
    python scripts/ui_review.py --base-url URL  # attach to a running IDE
    python scripts/ui_review.py --execute-tests # pytest does exactly this

Screenshots (deliverables/ui-review/):
    01-welcome.png    welcome / empty editor
    02..07-<view>.png metrics / recommend / graph / search / waveform / coverage
    08-editor.png     Monaco editor with a demo file open
    09-palette.png    command palette
    10-panel.png      bottom panel (Problems tab)
    report.json       theme audit results + captured files
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
REVIEW_DIR = REPO_ROOT / "deliverables" / "ui-review"
DEMO_ROOT = REPO_ROOT / "packaging" / "demo"

VIEW_NAMES = ("metrics", "recommend", "graph", "search", "waveform", "coverage")


def reset_review_dir(review_dir: Path = REVIEW_DIR) -> Path:
    """Wipe the review directory so every run starts from a clean slate."""
    if review_dir.exists():
        shutil.rmtree(review_dir, ignore_errors=True)
    review_dir.mkdir(parents=True, exist_ok=True)
    return review_dir


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_demo_server() -> tuple[str, subprocess.Popen, Path]:
    """Serve an isolated copy of the demo project (never mutates the fixture)."""
    tmp_root = Path(tempfile.mkdtemp(prefix="svstudio-ui-review-"))
    served = tmp_root / "demo"
    shutil.copytree(DEMO_ROOT, served)
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "svstudio.cli", "web",
         "--root", str(served), "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            with urllib.request.urlopen(base + "/api/status", timeout=1) as r:
                if r.status == 200:
                    return base, proc, tmp_root
        except Exception:
            time.sleep(0.2)
    proc.terminate()
    shutil.rmtree(tmp_root, ignore_errors=True)
    raise RuntimeError("IDE server failed to start for UI review")


def stop_demo_server(proc: subprocess.Popen, tmp_root: Path) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
    shutil.rmtree(tmp_root, ignore_errors=True)


# ---------------------------------------------------------------------------
# theme audit (flat VS Code style) — evaluated in the page
# ---------------------------------------------------------------------------
THEME_CHECK_JS = """
() => {
  const cs = (sel, prop) => {
    const el = document.querySelector(sel);
    return el ? getComputedStyle(el)[prop] : null;
  };
  const radiusOf = (sel) => {
    const el = document.querySelector(sel);
    return el ? parseFloat(getComputedStyle(el).borderTopLeftRadius) : null;
  };
  return {
    menubar_solid: cs('#menubar', 'backgroundImage') === 'none',
    menubar_color: cs('#menubar', 'backgroundColor'),
    statusbar_color: cs('#statusbar', 'backgroundColor'),
    statusbar_flat: cs('#statusbar', 'backgroundImage') === 'none',
    menubtn_radius: radiusOf('.menu-btn'),
    welcome_flat: cs('.welcome-page', 'backgroundImage') === 'none',
    welcome_title_flat: cs('.welcome-content h1', 'backgroundImage') === 'none',
    activitybar_color: cs('#activitybar', 'backgroundColor'),
    sidebar_color: cs('.sidebar', 'backgroundColor'),
    palette_radius: radiusOf('.palette-box'),
    view_header_color: cs('#view-search .view-header', 'backgroundColor'),
    panel_color: cs('#panel', 'backgroundColor'),
  };
}
"""

# (name, expected) — flat VS Code Dark+ values
THEME_EXPECTATIONS = [
    ("menubar_solid", True),
    ("menubar_color", "rgb(60, 60, 60)"),          # #3c3c3c
    ("statusbar_color", "rgb(0, 122, 204)"),        # #007acc
    ("statusbar_flat", True),
    ("welcome_flat", True),
    ("welcome_title_flat", True),
    ("activitybar_color", "rgb(51, 51, 51)"),       # #333333
    ("sidebar_color", "rgb(37, 37, 38)"),           # #252526
    ("view_header_color", "rgb(37, 37, 38)"),       # #252526
    ("panel_color", "rgb(37, 37, 38)"),             # #252526
]


def collect_theme_checks(page) -> list[dict]:
    """Assert the flat VS Code theme actually applied (no gradient survivors)."""
    got = page.evaluate(THEME_CHECK_JS) or {}
    checks = []
    for name, expected in THEME_EXPECTATIONS:
        actual = got.get(name)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": actual == expected})
    # Radii: flat = 0 or <= 2px.
    for name in ("menubtn_radius", "palette_radius"):
        actual = got.get(name)
        checks.append({"name": f"{name}<=2px", "expected": "<=2",
                       "actual": actual,
                       "ok": actual is not None and actual <= 2.0})
    return checks


# ---------------------------------------------------------------------------
# screenshot capture
# ---------------------------------------------------------------------------
def _shot(page, review_dir: Path, name: str) -> str:
    path = review_dir / f"{name}.png"
    page.screenshot(path=str(path), full_page=False)
    return path.name


def capture_states(page, base: str, review_dir: Path = REVIEW_DIR) -> list[str]:
    """Drive the real UI and screenshot every workbench state."""
    saved: list[str] = []
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/")
    page.wait_for_function(
        "document.querySelector('#explorerTree')?.innerText.includes('top.sv')",
        timeout=20000,
    )
    page.wait_for_timeout(400)
    saved.append(_shot(page, review_dir, "01-welcome"))

    for i, view in enumerate(VIEW_NAMES, start=2):
        page.click(f'[data-view="{view}"]')
        if view == "waveform":
            # Waveform lives in a bottom-panel tab (not a full-area feature view).
            page.wait_for_selector('.pcontent[data-ptab="wave"].active', timeout=10000)
        else:
            page.wait_for_selector(f"#view-{view}:not(.hidden)", timeout=10000)
        page.wait_for_timeout(400)
        saved.append(_shot(page, review_dir, f"{i:02d}-{view}"))

    # Editor with a real demo file open (Monaco).
    page.click('[data-view="explorer"]')
    page.wait_for_selector("#editorArea:not(.hidden)", timeout=10000)
    page.click("#explorerTree .tnode.file")
    page.wait_for_selector(".tab.active", timeout=15000)
    page.wait_for_timeout(1200)
    saved.append(_shot(page, review_dir, "08-editor"))

    # Command palette.
    page.click("#cmdCenter")
    try:
        page.wait_for_selector("#palette:not(.hidden)", timeout=4000)
    except Exception:
        page.keyboard.press("Control+Shift+P")
        page.wait_for_selector("#palette:not(.hidden)", timeout=4000)
    page.wait_for_timeout(300)
    saved.append(_shot(page, review_dir, "09-palette"))
    page.keyboard.press("Escape")

    # Bottom panel (Problems).
    page.click('.ptab[data-ptab="problems"]')
    page.wait_for_timeout(300)
    saved.append(_shot(page, review_dir, "10-panel"))

    # Project menu dropdown (new/open/exit structure with shortcuts).
    page.click('[data-menu="project"]')
    page.wait_for_selector("#menu-project", state="visible", timeout=5000)
    page.wait_for_timeout(200)
    saved.append(_shot(page, review_dir, "11-project-menu"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)

    # Editable keyboard-shortcuts editor (Help > 键盘快捷方式).
    page.evaluate("typeof showKeybindingsEditor === 'function' && showKeybindingsEditor()")
    page.wait_for_selector("#menuDialog", timeout=5000)
    page.wait_for_timeout(200)
    saved.append(_shot(page, review_dir, "12-keybindings"))
    page.evaluate("document.getElementById('menuDialog')?.remove()")

    # Layout submenu (View > 布局).
    page.click('[data-menu="ui"]')
    layout_item = ('#menu-ui .menu-item:has-text("布局"), '
                   '#menu-ui .menu-item:has-text("Layout")')
    page.hover(layout_item)
    page.wait_for_selector(
        '.menu-submenu .menu-item:has-text("恢复默认布局"), '
        '.menu-submenu .menu-item:has-text("Reset Layout")', timeout=5000)
    page.wait_for_timeout(200)
    saved.append(_shot(page, review_dir, "13-layout-menu"))
    page.keyboard.press("Escape")

    # Verdi-style compile/run options txt dialog (persisted to .svstudio).
    page.click("#tbCompileOpts")
    page.wait_for_selector("#optValue", timeout=5000)
    page.wait_for_timeout(200)
    saved.append(_shot(page, review_dir, "14-options"))
    page.evaluate("document.getElementById('menuDialog')?.remove()")

    # GUI Debug view + real waveform-signal -> RTL source linkage.
    page.click('[data-view="debug"]')
    page.wait_for_selector("#view-debug:not(.hidden)", timeout=5000)
    page.evaluate("typeof gotoSource === 'function' && gotoSource('top.u_sub.q', 0)")
    page.wait_for_timeout(500)
    saved.append(_shot(page, review_dir, "15-gui-debug"))
    return saved


def run_review(page, base: str, review_dir: Path = REVIEW_DIR) -> dict:
    """Full review pass: reset dir -> capture -> theme audit -> report.json."""
    reset_review_dir(review_dir)
    screenshots = capture_states(page, base, review_dir)
    checks = collect_theme_checks(page)
    missing = [s for s in screenshots if not (review_dir / s).is_file()]
    report = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "base_url": base,
        "review_dir": str(review_dir),
        "screenshots": screenshots,
        "missing_screenshots": missing,
        "theme_checks": checks,
        "all_pass": not missing and all(c["ok"] for c in checks),
    }
    (review_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="UI screenshot review + flat-theme audit")
    ap.add_argument("--base-url", default="",
                    help="attach to an already-running IDE server")
    ap.add_argument("--review-dir", default=str(REVIEW_DIR))
    args = ap.parse_args(argv)

    from playwright.sync_api import sync_playwright

    review_dir = Path(args.review_dir)
    proc = tmp = None
    base = args.base_url
    if not base:
        base, proc, tmp = start_demo_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            report = run_review(page, base, review_dir)
            browser.close()
    finally:
        if proc is not None:
            stop_demo_server(proc, tmp)

    for s in report["screenshots"]:
        print(f"  [shot] {s}")
    failed = [c["name"] for c in report["theme_checks"] if not c["ok"]]
    for name in failed:
        print(f"  [FAIL] {name}")
    print(f"UI review -> {report['review_dir']}  "
          f"({'PASS' if report['all_pass'] else 'FAIL'})")
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
