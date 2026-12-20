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
"""Headless smoke test for the frozen SystemVerilogStudio binary.

Launches ``SystemVerilogStudio.exe`` with ``--no-window`` (serve-only, browser
fallback), waits for the bundled HTTP backend to come up, exercises two real
endpoints (``/api/config`` + ``/api/simulators``), then terminates the process.

This proves the packed exe actually boots, imports the whole ``svstudio`` spine,
and serves the IDE — without needing a display / WebView2 runtime.

Usage::

    python packaging/pyinstaller/smoke_test.py [path/to/SystemVerilogStudio.exe]
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _get(url: str, timeout: float = 5.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def main() -> int:
    exe = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        REPO, "packaging", "pyinstaller", "out", "SystemVerilogStudio.exe"
    )
    if not os.path.isfile(exe):
        print(f"[smoke] SKIP: exe not found at {exe}")
        return 2

    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [exe, "--no-window", "--port", str(port), "--root", REPO],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 60.0
        up = False
        while time.time() < deadline:
            try:
                _get(f"{url}/api/config", timeout=2.0)
                up = True
                break
            except (urllib.error.URLError, ConnectionError, OSError):
                if proc.poll() is not None:
                    break
                time.sleep(0.5)
        if not up:
            print("[smoke] FAIL: server did not come up within 60s")
            return 1

        status, body = _get(f"{url}/api/config")
        assert status == 200, f"/api/config status {status}"
        assert "root" in body, "/api/config missing 'root'"
        print(f"[smoke] /api/config OK ({status})")

        status, body = _get(f"{url}/api/simulators")
        assert status == 200, f"/api/simulators status {status}"
        assert "simulators" in body, "/api/simulators missing 'simulators'"
        print(f"[smoke] /api/simulators OK ({status})")
        print("[smoke] PASS")
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
