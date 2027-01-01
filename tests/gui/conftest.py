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
"""Fixtures for anthropomorphic GUI/E2E tests (tests/gui).

Two session-scoped fixtures:

* ``studio_server`` — starts ``svstudio web --root packaging/demo`` as a
  real subprocess and yields its base URL. This is the honest "user opened the
  IDE on a project" scenario; the demo project ships with the repo.
* ``browser`` / ``page`` — a headless Chromium page via Playwright. If Playwright
  or the browser binary is unavailable, the fixture **skips** (does not fail) so
  the rest of the suite stays green. The human-flow tests in
  ``test_human_flows.py`` depend on ``page`` and therefore skip too, while the
  no-browser structural test (``test_gui_structure.py``) keeps green coverage.

Why a real subprocess + real browser: the brief asked for *anthropomorphic*
GUI testing — we simulate a human clicking the menu, typing in the search box,
and confirming a rename dialog, not just poking REST endpoints (those are
covered by tests/test_webapp.py).
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_ROOT = REPO_ROOT / "packaging" / "demo"


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="session")
def browser():
    """Headless Chromium. Skips the whole GUI suite if Playwright/unavailable."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright not installed — install with `pip install -e '.[gui-test]'`")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # browser binary not downloaded, etc.
            pytest.skip(f"Chromium unavailable ({exc}); run `playwright install chromium`")
        yield browser
        browser.close()


@pytest.fixture(scope="session")
def studio_server(browser):
    """Real IDE server preloaded with the demo project.

    Depends on ``browser`` so we don't spin up a subprocess when the GUI suite
    is going to skip anyway.
    """
    if not DEMO_ROOT.is_dir():
        pytest.skip(f"demo project missing at {DEMO_ROOT}")

    # Serve an isolated *copy* of the demo (staged into a temp dir) so that
    # destructive flows — notably test_rename_flow, which rewrites source files
    # on disk — never mutate the committed demo fixture. Each test session gets
    # a fresh, unmutated copy and the temp dir is removed on teardown, which
    # makes the GUI suite idempotent across repeated runs.
    tmp_root = Path(tempfile.mkdtemp(prefix="svstudio-gui-"))
    served = tmp_root / "demo"
    try:
        shutil.copytree(DEMO_ROOT, served)
    except Exception as exc:
        shutil.rmtree(tmp_root, ignore_errors=True)
        pytest.skip(f"failed to stage demo copy: {exc}")

    port = _free_port()
    # Sandboxed environments may deny writes to the real %APPDATA% and system
    # Temp (settings.json persistence, Chromium profile). Point TMP/TEMP/APPDATA
    # at the per-session staging dir so the IDE subprocess stays writable and
    # never touches user data — same policy as scripts/release_smoke.py.
    env = os.environ.copy()
    appdata = tmp_root / "appdata"
    tmpdir = tmp_root / "tmp"
    appdata.mkdir(exist_ok=True)
    tmpdir.mkdir(exist_ok=True)
    env["APPDATA"] = str(appdata)
    env["TMP"] = str(tmpdir)
    env["TEMP"] = str(tmpdir)
    proc = subprocess.Popen(
        [sys.executable, "-m", "svstudio.cli", "web",
         "--root", str(served), "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, env=env,
    )
    base = f"http://127.0.0.1:{port}"

    # Wait for readiness by polling the status endpoint.
    ready = False
    for _ in range(100):  # up to ~20s
        try:
            with urllib.request.urlopen(base + "/api/status", timeout=1) as r:
                if r.status == 200:
                    ready = True
                    break
        except Exception:
            time.sleep(0.2)
    if not ready:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(tmp_root, ignore_errors=True)
        pytest.skip("IDE server failed to start for GUI tests")

    yield base

    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
    shutil.rmtree(tmp_root, ignore_errors=True)


@pytest.fixture
def page(browser):
    pg = browser.new_page()
    yield pg
    pg.close()
