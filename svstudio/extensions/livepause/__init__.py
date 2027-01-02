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
"""Live Pause -- first-party extension: HDL-level pause control of a running
simulation.

Comes from the SVStudio Verilator fork's patch 0006 (``VerilatedPause``):
every ``--binary`` model built by SVStudio's Verilator reaches an HDL
time-slot checkpoint after each ``eval()``.  When started with the pause
service enabled (the default through :class:`svstudio.pause_api.LiveSimulation`)
the model parks at time 0, accepts control commands on a loopback socket and
freezes at any chosen HDL boundary, where signal values are consistent and can
be read through VPI.

This extension owns the HTTP endpoints -- the IDE trunk stays free of pause
logic (same pattern as the AI Chat extension, INTERFACES.md §3):

  POST /api/pause/start    {"artifact": "<compiled exe>", "args": [...],
                            "cwd": "...", "env": {...},
                            "start_paused": true}
                           or {"command": ["...exe", "+arg"], ...}
  POST /api/pause/control  {"cmd": "pause" | "resume" | "step" |
                                   "run_to" | "step_time",
                            "cycles": 1, "ticks": 500,
                            "time": 10, "unit": "ns", "wait": true}
  POST /api/pause/signal   {"signal": "TOP.dut.counter"}
  POST /api/pause/status   {}
  POST /api/pause/stop     {}
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from ..api import Command, Extension, ExtensionContext, Route


MANIFEST = {
    "id": "svstudio.livepause",
    "name": "Live Pause",
    "version": "0.1.0",
    "engines": {"core": ">=0.1.0"},
    "activationEvents": ["onCommand:svstudio.livepause.status"],
    "contributes": {
        "commands": [
            {"id": "svstudio.livepause.status", "title": "Live Pause: Status"},
        ],
        "views": [],
        "routes": [
            {"method": "POST", "path": "/api/pause/start"},
            {"method": "POST", "path": "/api/pause/control"},
            {"method": "POST", "path": "/api/pause/signal"},
            {"method": "POST", "path": "/api/pause/status"},
            {"method": "POST", "path": "/api/pause/stop"},
        ],
    },
}

COMMAND_ID = "svstudio.livepause.status"


class LivePauseExtension(Extension):
    id = MANIFEST["id"]
    version = MANIFEST["version"]

    def __init__(self) -> None:
        self._ctx: Optional[ExtensionContext] = None
        self._sim = None  # svstudio.pause_api.LiveSimulation | None

    # --- lifecycle ---------------------------------------------------------
    def activate(self, ctx: ExtensionContext) -> None:
        self._ctx = ctx
        ctx.register_command(
            Command(id=COMMAND_ID, title="Live Pause: Status",
                    run=lambda *a, **k: self._status(None, {}))
        )
        ctx.register_route(Route("POST", "/api/pause/start", self._start))
        ctx.register_route(Route("POST", "/api/pause/control", self._control))
        ctx.register_route(Route("POST", "/api/pause/signal", self._signal))
        ctx.register_route(Route("POST", "/api/pause/status", self._status))
        ctx.register_route(Route("POST", "/api/pause/stop", self._stop))

    def deactivate(self) -> None:
        self._stop(None, {})
        self._ctx = None

    # --- internals ---------------------------------------------------------
    def _client(self):
        sim = self._sim
        if sim is None or sim.client is None:
            return None
        return sim.client

    def _describe(self) -> Dict[str, Any]:
        sim = self._sim
        if sim is None:
            return {"active": False}
        return {
            "active": True,
            "pid": sim.proc.pid if sim.proc is not None else None,
            "port": sim.port,
            "alive": sim.poll() is None,
            "command": list(sim.command),
            "cwd": sim.cwd,
        }

    def _ended(self, exc: Exception) -> Dict[str, Any]:
        out: Dict[str, Any] = {"ok": False, "error": str(exc), "ended": True}
        sim = self._sim
        if sim is not None:
            out["rc"] = sim.poll()
            out["log"] = sim.log_tail(2000)
        return out

    # --- routes ------------------------------------------------------------
    def _start(self, ctx: ExtensionContext, data: Optional[Dict[str, Any]] = None):
        data = data or {}
        from ...pause_api import LiveSimulation

        if self._sim is not None:
            self._stop(ctx, {})
        command = data.get("command")
        artifact = data.get("artifact")
        if not command:
            if not artifact:
                return {"ok": False, "error": "artifact or command required"}
            artifact = str(artifact)
            if not os.path.exists(artifact):
                return {"ok": False, "error": "artifact not found: " + artifact}
            command = [artifact] + [str(a) for a in (data.get("args") or [])]
        cwd = data.get("cwd") or (
            os.path.dirname(str(artifact)) if artifact else os.getcwd())
        extra_env = data.get("env") if isinstance(data.get("env"), dict) else None
        sim = LiveSimulation(
            [str(c) for c in command],
            cwd=str(cwd),
            start_paused=bool(data.get("start_paused", True)),
            timeout=float(data.get("timeout", 30.0)),
            extra_env=extra_env,
        )
        try:
            sim.start()
            client = sim.connect()
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            log = sim.log_tail(2000)
            sim.terminate()
            sim.cleanup()
            return {"ok": False, "error": str(exc), "log": log}
        self._sim = sim
        out: Dict[str, Any] = {"ok": True, "session": self._describe()}
        try:
            out["info"] = client.info()
            out["status"] = client.status()
        except Exception as exc:  # noqa: BLE001
            out.update(self._ended(exc))
        return out

    def _control(self, ctx: ExtensionContext, data: Optional[Dict[str, Any]] = None):
        data = data or {}
        client = self._client()
        if client is None:
            return {"ok": False, "error": "no live pause session; call "
                                          "/api/pause/start first"}
        cmd = str(data.get("cmd") or data.get("command") or "").lower()
        wait = bool(data.get("wait", True))
        timeout = float(data.get("timeout", 30.0))
        try:
            if cmd == "status":
                return {"ok": True, **client.status()}
            if cmd == "pause":
                return {"ok": True, **client.pause()}
            if cmd == "resume":
                return {"ok": True, **client.resume()}
            if cmd == "step":
                n = int(data.get("cycles", data.get("steps", data.get("n", 1))))
                st = client.step(n)
                if wait:
                    st = client.wait_paused(timeout=timeout)
                return {"ok": True, **st}
            if cmd in ("run_to", "runto"):
                ticks = self._resolve_ticks(client, data)
                st = client.run_to(ticks)
                if wait:
                    st = client.wait_paused(timeout=timeout)
                return {"ok": True, **st}
            if cmd in ("step_time", "steptime"):
                ticks = self._resolve_ticks(client, data)
                st = client.step_time(ticks)
                if wait:
                    st = client.wait_paused(timeout=timeout)
                return {"ok": True, **st}
            return {"ok": False, "error": "unknown cmd: " + cmd}
        except Exception as exc:  # noqa: BLE001
            out = self._ended(exc)
            out["cmd"] = cmd
            return out

    @staticmethod
    def _resolve_ticks(client, data: Dict[str, Any]) -> int:
        if "ticks" in data:
            return int(data["ticks"])
        value = data.get("time")
        unit = str(data.get("unit") or "ns")
        if value is None:
            raise ValueError("ticks or time is required")
        return int(client.ticks(float(value), unit))

    def _signal(self, ctx: ExtensionContext, data: Optional[Dict[str, Any]] = None):
        data = data or {}
        client = self._client()
        if client is None:
            return {"ok": False, "error": "no live pause session; call "
                                          "/api/pause/start first"}
        name = data.get("signal") or data.get("name")
        if not name:
            return {"ok": False, "error": "signal name required"}
        try:
            sig = client.signal(str(name))
            return {"ok": True, **sig}
        except Exception as exc:  # noqa: BLE001
            out = self._ended(exc)
            out["signal"] = str(name)
            return out

    def _status(self, ctx: ExtensionContext, data: Optional[Dict[str, Any]] = None):
        sim = self._sim
        if sim is None:
            return {"ok": True, "session": {"active": False}}
        out: Dict[str, Any] = {"ok": True, "session": self._describe()}
        client = self._client()
        if client is not None and sim.poll() is None:
            try:
                out["status"] = client.status()
            except Exception as exc:  # noqa: BLE001
                out["ended"] = True
                out["error"] = str(exc)
                out["rc"] = sim.poll()
        else:
            out["ended"] = True
            out["rc"] = sim.poll()
            out["log"] = sim.log_tail(2000)
        return out

    def _stop(self, ctx: Optional[ExtensionContext],
              data: Optional[Dict[str, Any]] = None):
        sim, self._sim = self._sim, None
        if sim is None:
            return {"ok": True, "stopped": False}
        rc = sim.poll()
        sim.terminate()
        if rc is None:
            rc = sim.poll()
        log = sim.log_tail(2000)
        sim.cleanup()
        return {"ok": True, "stopped": True, "rc": rc, "log": log}


def activate(ctx: ExtensionContext) -> None:
    """Entry point used by the extension loader."""
    LivePauseExtension().activate(ctx)
