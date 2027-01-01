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
"""Contract tests for INTERFACES.md §12.5 — real independent pane windows.

Pure in-memory: no server socket, no GUI, no system Temp, no EDA tools.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from svstudio import desktop, pane_bus, webapp


WEB = Path(__file__).resolve().parents[2] / "svstudio" / "web"


@pytest.fixture(autouse=True)
def _clean_bus():
    pane_bus.reset()
    yield
    pane_bus.reset()


def _handler():
    # The four bus handlers only use their arguments; no socket is touched.
    return object.__new__(webapp.Handler)


# --- in-memory bus ---------------------------------------------------------

def test_snapshot_roundtrip():
    assert pane_bus.put_snapshot("log", "tok1", {"kind": "log", "text": "hello"})
    rec = pane_bus.get_snapshot("log", "tok1")
    assert rec["data"]["text"] == "hello"
    assert rec["pane"] == "log" and rec["token"] == "tok1"
    assert pane_bus.get_snapshot("log", "other") is None


def test_invalid_ids_and_payloads_are_rejected():
    assert pane_bus.put_snapshot("../etc/passwd", "tok", {}) is None
    assert pane_bus.put_snapshot("log", "bad token", {}) is None
    assert pane_bus.put_snapshot("log", "tok", ["not", "a", "dict"]) is None
    assert pane_bus.get_snapshot("", "tok") is None


def test_events_are_monotonic_and_filterable():
    a = pane_bus.emit("svstudio:pane-ready", "log", "t1")
    b = pane_bus.emit("svstudio:dock", "metrics", "t2")
    assert b == a + 1
    assert [e["seq"] for e in pane_bus.poll(0)["events"]] == [a, b]
    assert pane_bus.poll(a)["events"][0]["pane"] == "metrics"
    assert pane_bus.poll(0, pane="log")["events"][0]["token"] == "t1"
    assert pane_bus.poll(0, pane="log", token="t2")["events"] == []


def test_event_type_whitelist_and_ring_buffer():
    with pytest.raises(ValueError):
        pane_bus.emit("evil:event", "log")
    with pytest.raises(ValueError):
        pane_bus.emit("svstudio:dock", "")
    for _ in range(300):
        pane_bus.emit("svstudio:snapshot", "log", "t")
    assert len(pane_bus.poll(0)["events"]) <= 256
    assert pane_bus.poll(0)["seq"] == 300


# --- HTTP route table & handlers ------------------------------------------

def test_bus_routes_exist_without_project_guard():
    assert "/api/pane/snapshot" in webapp._GET_ROUTES
    assert "/api/pane/events" in webapp._GET_ROUTES
    assert "/api/pane/snapshot" in webapp._POST_ROUTES
    assert "/api/pane/event" in webapp._POST_ROUTES
    for table in (webapp._GET_ROUTES, webapp._POST_ROUTES):
        for path in ("/api/pane/snapshot", "/api/pane/events", "/api/pane/event"):
            if path in table:
                assert table[path][0] is None, "bus must work before a project is opened"


def test_snapshot_handler_roundtrip():
    h = _handler()
    status, body = h._r_post_pane_snapshot(
        {"pane": "log", "token": "t1", "data": {"kind": "log", "text": "x"}})
    assert status == 200 and body["ok"] is True
    status2, body2 = h._r_get_pane_snapshot({"pane": ["log"], "token": ["t1"]})
    assert status2 == 200 and body2["data"]["text"] == "x"
    assert h._r_get_pane_snapshot({"pane": ["log"], "token": ["nope"]})[0] == 404
    assert h._r_post_pane_snapshot({"pane": "log", "token": "t", "data": []})[0] == 400


def test_event_handler_whitelist_and_poll():
    h = _handler()
    assert h._r_post_pane_event({"type": "evil", "pane": "log"})[0] == 400
    assert h._r_post_pane_event(
        {"type": "svstudio:dock", "pane": "log", "token": "t1"})[0] == 200
    status, body = h._r_get_pane_events({"pane": ["log"], "since": ["0"]})
    assert status == 200 and body["ok"] is True
    assert any(e["type"] == "svstudio:dock" for e in body["events"])
    assert h._r_get_pane_events({"since": ["not-a-number"]})[0] == 200


# --- native window API -----------------------------------------------------

def test_studio_api_creates_and_destroys_real_windows(monkeypatch):
    created = []

    class Win:
        def __init__(self):
            self.destroyed = False

        def destroy(self):
            self.destroyed = True

    def create_window(title, url, **kwargs):
        win = Win()
        created.append((title, url, kwargs, win))
        return win

    fake = types.ModuleType("webview")
    fake.create_window = create_window
    monkeypatch.setitem(sys.modules, "webview", fake)

    api = desktop.StudioApi()
    url = "http://127.0.0.1:8765/popout.html?pane=log&token=abc"
    assert api.open_pane_window("log", url, "仿真 Log") is True
    assert len(created) == 1
    title, opened_url, kwargs, win = created[0]
    assert "popout.html" in opened_url and "仿真 Log" in title
    assert kwargs["text_select"] is True
    assert api.close_pane_window("log") is True and win.destroyed
    assert api.close_pane_window("log") is False
    # js_api must never be a generic "open arbitrary URL" primitive.
    assert api.open_pane_window("log", "https://evil.example/", "x") is False
    assert api.open_pane_window("", url, "x") is False


# --- static frontend contract ----------------------------------------------

def test_no_inpage_overlay_and_no_icon_dots():
    js = (WEB / "app-dock.js").read_text(encoding="utf-8")
    css = (WEB / "dock.css").read_text(encoding="utf-8")
    idx = (WEB / "index.html").read_text(encoding="utf-8")
    app = (WEB / "app.js").read_text(encoding="utf-8")
    styles = (WEB / "styles.css").read_text(encoding="utf-8")
    for text in (js, css):
        assert "float-window" not in text
        assert "buildFloat" not in text
    assert "open_pane_window" in js and "floating:" not in js
    assert "sidebar-header-actions" not in css and ".sb-icon-btn" not in css
    for gone in ("metricsBadge", "recBadge", "sbNewFile", "sbRefresh",
                 "sbCollapse", 'class="badge"'):
        assert gone not in idx, "leftover icon dot: " + gone
    assert "metricsBadge" not in app and "recBadge" not in app
    assert "\n.badge {" not in styles


def test_popout_uses_bus_and_stays_offline():
    text = (WEB / "popout.html").read_text(encoding="utf-8")
    assert "/api/pane/snapshot" in text and "/api/pane/event" in text
    assert "svstudio:pane-ready" in text and "svstudio:dock" in text
    assert "svstudio:closed" in text
    for bad in ("http://", "https://", "@import", "url(http"):
        assert bad not in text, "popout leaked external resource: " + bad
    # Local bundled scripts (i18n.js) are offline-safe; external ones are not.
    import re
    for src in re.findall(r'<script[^>]+src="([^"]+)"', text):
        assert not re.match(r"^(https?:)?//", src), "external script: " + src


def test_pane_window_caption_apis_destroy_minimize_and_maximize(monkeypatch):
    """Detached popout caption buttons drive the real native window."""
    created = []

    class Win:
        def __init__(self):
            self.destroyed = False
            self.minimized = False
            self.maximized = False
            self.restored = False

        def minimize(self):
            self.minimized = True

        def maximize(self):
            self.maximized = True

        def restore(self):
            self.restored = True

        def destroy(self):
            self.destroyed = True

    fake = types.ModuleType("webview")
    fake.create_window = lambda title, url, **kw: created.append(Win()) or created[-1]
    monkeypatch.setitem(sys.modules, "webview", fake)

    api = desktop.StudioApi()
    url = "http://127.0.0.1:8765/popout.html?pane=wave&token=t1"
    assert api.open_pane_window("wave", url, "波形") is True
    win = created[0]
    assert api.pane_window_minimize("wave") is True and win.minimized
    assert api.pane_window_toggle_maximize("wave") is True and win.maximized
    assert api.pane_window_toggle_maximize("wave") is True and win.restored
    assert api.pane_window_close("wave") is True and win.destroyed
    assert api.pane_window_close("wave") is False


def test_layout_menu_and_native_caption_wiring():
    """Only one explorer root line; layout menu + popout caption work."""
    idx = (WEB / "index.html").read_text(encoding="utf-8")
    app = (WEB / "app.js").read_text(encoding="utf-8")
    dock = (WEB / "app-dock.js").read_text(encoding="utf-8")
    pop = (WEB / "popout.html").read_text(encoding="utf-8")
    assert 'id="explorerRoot"' in idx and 'id="projectName"' not in idx
    assert '$("#explorerRoot")' in app and "projectName" not in app
    for key in ("'布局'", "'恢复默认布局'", "'恢复到上次布局'",
                "case 'layoutReset'", "case 'layoutRestoreLast'"):
        assert key in app, "missing layout menu wiring: " + key
    for key in ("window.Layout", "layoutReset", "layoutRestoreLast",
                "svstudio.layout.history.v1", "layoutSnapshot"):
        assert key in dock, "missing layout history: " + key
    for key in ("pywebviewready", "pane_window_close", "pane_window_toggle_maximize",
                "pane_window_minimize", "setupCaption", 'data-a="max"'):
        assert key in pop, "missing popout caption wiring: " + key
