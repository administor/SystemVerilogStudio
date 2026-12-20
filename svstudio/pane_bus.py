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
"""In-process transport between the IDE main window and detached pane windows.

Why this module exists
----------------------
A detached pane lives in a **real, independent OS window** created by
:meth:`svstudio.desktop.StudioApi.open_pane_window` (``webview.create_window``).
pywebview's WebView2/EdgeChromium backend hijacks ``window.open`` into an
in-place navigation, and a window created from Python has no ``window.opener``.
That means ``postMessage`` and ``localStorage`` events cannot be relied upon as
the primary transport (localStorage may also be isolated per WebView2 profile
in private mode).

Both windows are, however, same-origin HTTP clients of the very same
``ThreadingHTTPServer``.  This tiny in-memory, thread-safe bus is therefore the
only transport that works identically in the native shell, in a normal browser
and in headless CDP acceptance.  It is deliberately stateless on disk and holds
no project data beyond the lifetime of one IDE session.

Contract: ``docs/INTERFACES.md`` §12.4.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_ALLOWED_EVENTS = frozenset({
    "svstudio:pane-ready",   # child window booted, wants the snapshot
    "svstudio:dock",         # child clicked "嵌回主窗口"
    "svstudio:snapshot",     # main window pushed/updated a snapshot
    "svstudio:close",        # main window asks the child to close
    "svstudio:closed",       # child is going away
})

_LOCK = threading.RLock()
_SNAPSHOTS: dict[str, dict[str, Any]] = {}
_EVENTS: list[dict[str, Any]] = []
_SEQ = 0
_MAX_EVENTS = 256
_SNAPSHOT_TTL = 1800.0  # seconds; snapshots are also pruned on every write


def _valid(value: str) -> bool:
    return bool(_ID_RE.match(value or ""))


def _key(pane: str, token: str) -> str:
    return pane + ":" + token


def put_snapshot(pane: str, token: str, data: Any) -> dict[str, Any] | None:
    """Store the pane snapshot for one detached window. Returns its record."""
    if not _valid(pane) or not _valid(token) or not isinstance(data, dict):
        return None
    with _LOCK:
        cutoff = time.time() - _SNAPSHOT_TTL
        for key in [k for k, v in _SNAPSHOTS.items() if v["ts"] < cutoff]:
            del _SNAPSHOTS[key]
        rec = {
            "pane": pane,
            "token": token,
            "data": data,
            "ts": time.time(),
        }
        _SNAPSHOTS[_key(pane, token)] = rec
        return rec


def get_snapshot(pane: str, token: str) -> dict[str, Any] | None:
    """Return the snapshot record, or ``None`` when it is not available yet."""
    if not _valid(pane) or not _valid(token):
        return None
    with _LOCK:
        rec = _SNAPSHOTS.get(_key(pane, token))
        return dict(rec) if rec is not None else None


def emit(kind: str, pane: str, token: str = "", **extra: Any) -> int:
    """Append an event to the bus and return its monotonic sequence number."""
    if kind not in _ALLOWED_EVENTS or not _valid(pane):
        raise ValueError("invalid pane bus event")
    if token and not _valid(token):
        raise ValueError("invalid pane bus token")
    global _SEQ
    with _LOCK:
        _SEQ += 1
        event = {
            "seq": _SEQ,
            "type": kind,
            "pane": pane,
            "token": token or "",
            "ts": time.time(),
        }
        event.update(extra)
        _EVENTS.append(event)
        if len(_EVENTS) > _MAX_EVENTS:
            del _EVENTS[: len(_EVENTS) - _MAX_EVENTS]
        return _SEQ


def poll(since: int = 0, pane: str | None = None,
         token: str | None = None) -> dict[str, Any]:
    """Return events newer than ``since`` (optionally filtered)."""
    with _LOCK:
        seq = _SEQ
        events = [
            dict(e) for e in _EVENTS
            if e["seq"] > since
            and (pane is None or e["pane"] == pane)
            and (token is None or not e["token"] or e["token"] == token)
        ]
    return {"ok": True, "events": events, "seq": seq}


def reset() -> None:
    """Drop all bus state. Used by unit tests and by ``verify_delivery``."""
    global _SEQ
    with _LOCK:
        _SNAPSHOTS.clear()
        _EVENTS.clear()
        _SEQ = 0
