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
"""The window ladder: the app must open *something* on every machine.

The native pywebview shell needs pythonnet, i.e. a .NET runtime on the host.
A frozen one-file build cannot count on one being there - and when it is
missing the shell dies with it, which is exactly the "double-click, nothing
happens" failure the standalone build must not have.

So the launcher falls back: native shell -> chromeless Chromium app window
(``msedge --app=URL``: a real OS window, no address bar, no .NET) -> the
default browser. These tests pin that ladder so a future refactor cannot
quietly drop a rung.
"""

import os
import sys

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from svstudio import desktop  # noqa: E402


def _fake_edge(tmp_path):
    """A fake msedge.exe where the launcher expects to find one."""
    exe = tmp_path / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    return exe


def test_chromium_executable_finds_the_browser_we_point_at(monkeypatch, tmp_path):
    exe = _fake_edge(tmp_path)
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path))
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "nope"))
    monkeypatch.setenv("LocalAppData", str(tmp_path / "nope"))
    assert desktop.chromium_executable() == str(exe)


def test_chromium_executable_is_empty_without_a_browser(monkeypatch, tmp_path):
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
        monkeypatch.setenv(var, str(tmp_path))
    assert desktop.chromium_executable() == ""


def test_open_window_uses_the_native_shell_when_it_works(monkeypatch):
    monkeypatch.setattr(desktop, "open_native_window", lambda *a, **k: True)
    mode, err, proc = desktop.open_window("http://127.0.0.1:8765/")
    assert mode == desktop.WINDOW_NATIVE
    assert err is None
    assert proc is None


def test_open_window_falls_back_to_the_app_window(monkeypatch):
    """A native shell that cannot start must not end the app."""
    boom = RuntimeError("no .NET runtime")

    def broken_native(*args, **kwargs):
        raise boom

    class _FakeProc:
        def poll(self):
            return None

    monkeypatch.setattr(desktop, "open_native_window", broken_native)
    monkeypatch.setattr(desktop, "launch_app_window", lambda *a, **k: _FakeProc())
    mode, err, proc = desktop.open_window("http://127.0.0.1:8765/")
    assert mode == desktop.WINDOW_APP
    assert err is boom, "the native failure must be reported, not swallowed"
    assert proc is not None


def test_open_window_falls_back_to_the_browser(monkeypatch):
    def broken_native(*args, **kwargs):
        raise RuntimeError("no .NET runtime")

    opened = {}
    monkeypatch.setattr(desktop, "open_native_window", broken_native)
    monkeypatch.setattr(desktop, "launch_app_window", lambda *a, **k: None)
    monkeypatch.setattr(desktop.webbrowser, "open",
                        lambda url: opened.setdefault("url", url))
    mode, err, proc = desktop.open_window("http://127.0.0.1:8765/")
    assert mode == desktop.WINDOW_BROWSER
    assert err is not None
    assert opened["url"] == "http://127.0.0.1:8765/"


def test_launch_app_window_without_a_browser_returns_none(monkeypatch):
    monkeypatch.setattr(desktop, "chromium_executable", lambda: "")
    assert desktop.launch_app_window("http://127.0.0.1:8765/") is None


def test_launch_app_window_asks_for_a_chromeless_app_window(monkeypatch, tmp_path):
    exe = _fake_edge(tmp_path)
    seen = {}

    class _FakeProc:
        def poll(self):
            return None

    def fake_popen(cmd, **kwargs):
        seen["cmd"] = cmd
        return _FakeProc()

    monkeypatch.setattr(desktop, "chromium_executable", lambda: str(exe))
    monkeypatch.setattr(desktop.subprocess, "Popen", fake_popen)
    proc = desktop.launch_app_window(
        "http://127.0.0.1:8765/", width=1200, height=800,
        profile_dir=str(tmp_path / "profile"), settle=0.01,
    )
    assert proc is not None
    cmd = seen["cmd"]
    assert "--app=http://127.0.0.1:8765/" in cmd
    assert "--window-size=1200,800" in cmd
    assert any(c.startswith("--user-data-dir=") for c in cmd), \
        "the app window needs its own profile so we can notice when it closes"


def test_app_profile_dir_lives_under_the_user_config(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert desktop.app_profile_dir().startswith(str(tmp_path))
