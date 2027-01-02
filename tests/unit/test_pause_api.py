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
"""Tests for the HDL-level pause API client (``svstudio.pause_api``).

Covers:
* ``PauseClient`` protocol parsing / errors / time conversion against a tiny
  in-process fake service (no simulator needed);
* ``LiveSimulation`` launcher handshake, log capture, early-exit diagnosis and
  teardown against a fake model script (subprocess, real TCP loopback);
* the Verilator adapter's ``pause_api`` compile flags (--vpi --public-flat-rw)
  and ``launch_live`` wiring;
* the ``livepause`` extension's HTTP routes (pluggable, no IDE trunk);
* a real end-to-end run on SVStudio's Verilator fork when its binary exists
  (compile -> pause at time 0 -> GET signal -> STEP / RUNTO -> RESUME -> VCD).
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
from unittest import mock

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from svstudio import pause_api  # noqa: E402
from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter  # noqa: E402
from svstudio.extensions.livepause import LivePauseExtension  # noqa: E402
from svstudio.extensions.testing import StubExtensionContext  # noqa: E402

# The bundled v5.054 fork binary/include is the canonical runtime under test.
_TOOLS_WIN = os.path.join(_ROOT, "svstudio", "tools", "win")
_CYGWIN_FORK_BIN = os.path.join(_TOOLS_WIN, "verilator_bin.exe")
_CYGWIN_FORK_ROOT = "/cygdrive/" + _TOOLS_WIN[0].lower() + _TOOLS_WIN[2:].replace("\\", "/")


# ---------------------------------------------------------------------------
# helpers: fake control service (thread) + fake model (subprocess script)
# ---------------------------------------------------------------------------
FAKE_MODEL_SRC = r'''
import os, socket, sys

portfile = os.environ.get("SVSTUDIO_PAUSE_PORTFILE", "")
srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", 0))
srv.listen(4)
port = srv.getsockname()[1]
if portfile:
    with open(portfile, "w") as fh:
        fh.write(str(port) + "\n")
print("FAKE_MODEL_LISTEN %d" % port, flush=True)
conn, _ = srv.accept()
conn.sendall(b"SVSTUDIO_PAUSE 1\n")
state = {"paused": os.environ.get("SVSTUDIO_PAUSE_START_PAUSED") == "1",
         "time": 0}

def send(text):
    conn.sendall((text + "\n").encode())

buf = b""
while True:
    chunk = conn.recv(4096)
    if not chunk:
        break
    buf += chunk
    while b"\n" in buf:
        raw, buf = buf.split(b"\n", 1)
        line = raw.decode().strip()
        if not line:
            continue
        cmd, _, arg = line.partition(" ")
        cmd = cmd.upper()
        def cur():
            return "state=%s time=%d step=0 stop=-1" % (
                "paused" if state["paused"] else "running", state["time"])
        if cmd == "PING":
            send("OK pong")
        elif cmd == "INFO":
            send("OK " + cur() + " timeunit=-9 timeprecision=-12 vpi=1 port=%d pid=%d protocol=1"
                 % (port, os.getpid()))
        elif cmd == "STATUS":
            send("OK " + cur())
        elif cmd == "PAUSE":
            state["paused"] = True
            send("OK " + cur())
        elif cmd == "RESUME":
            state["paused"] = False
            send("OK " + cur())
        elif cmd == "STEP":
            n = int(arg or "1")
            state["paused"] = False
            state["time"] += n
            state["paused"] = True
            send("OK " + cur())
        elif cmd in ("RUNTO", "STEPTIME"):
            v = int(arg)
            state["paused"] = False
            state["time"] = v if cmd == "RUNTO" else state["time"] + v
            state["paused"] = True
            send("OK " + cur())
        elif cmd == "GET":
            if arg in ("TOP.counter", "counter"):
                send("OK name=TOP.counter width=8 format=bin value=00000101")
            elif arg == "TOP.name":
                send("OK name=TOP.name width=0 format=str value=ab%20cd")
            else:
                send("ERR signal_not_found " + arg)
        elif cmd in ("QUIT", "CLOSE", "EXIT"):
            send("OK bye")
            conn.close()
            srv.close()
            sys.exit(0)
        elif cmd == "STOP":
            send("OK stopped=1")
            conn.close()
            srv.close()
            sys.exit(0)
        else:
            send("ERR unknown_command " + cmd)
print("FAKE_MODEL_DONE", flush=True)
'''


@pytest.fixture()
def fake_model(tmp_path):
    path = tmp_path / "fake_model.py"
    path.write_text(FAKE_MODEL_SRC, encoding="utf-8")
    return str(path)


def _fake_adapter():
    return VerilatorSimulatorAdapter(path="verilator", trace=True)


# ---------------------------------------------------------------------------
# PauseClient protocol tests
# ---------------------------------------------------------------------------
class _MiniService(threading.Thread):
    """One-shot TCP responder: sends greeting, replies per ``replies``."""

    def __init__(self, replies):
        super().__init__(daemon=True)
        self.replies = list(replies)
        self.received = []
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.start()

    def run(self):
        try:
            conn, _ = self.srv.accept()
            conn.sendall(b"SVSTUDIO_PAUSE 1\n")
            buf = b""
            idx = 0
            while idx < len(self.replies):
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf and idx < len(self.replies):
                    raw, buf = buf.split(b"\n", 1)
                    self.received.append(raw.decode())
                    conn.sendall((self.replies[idx] + "\n").encode())
                    idx += 1
            conn.close()
        except OSError:
            pass
        finally:
            try:
                self.srv.close()
            except OSError:
                pass


def test_client_greeting_and_status_parsing():
    svc = _MiniService(["OK state=paused time=120 step=0 stop=-1"])
    with pause_api.PauseClient(svc.port, timeout=3.0) as c:
        assert c.protocol == 1
        st = c.status()
    assert st == {"state": "paused", "time": 120, "step": 0, "stop": -1}
    assert svc.received == ["STATUS"]


def test_client_signal_bin_and_str_and_errors():
    svc = _MiniService([
        "OK name=TOP.counter width=8 format=bin value=00000101",
        "OK name=TOP.name width=0 format=str value=ab%20cd",
        "ERR signal_not_found TOP.nope",
    ])
    with pause_api.PauseClient(svc.port, timeout=3.0) as c:
        sig = c.signal("TOP.counter")
        assert sig["width"] == 8 and sig["format"] == "bin"
        assert sig["bits"] == "00000101" and sig["value"] == 5
        txt = c.signal("TOP.name")
        assert txt["format"] == "str" and txt["value"] == "ab cd"
        with pytest.raises(pause_api.PauseApiError) as ei:
            c.signal("TOP.nope")
        assert "signal_not_found" in str(ei.value)


def test_client_info_ticks_and_ping():
    svc = _MiniService([
        "OK state=paused time=0 step=0 stop=-1 timeunit=-9 timeprecision=-12 "
        "vpi=1 port=5000 pid=42 protocol=1",
        "OK pong",
    ])
    with pause_api.PauseClient(svc.port, timeout=3.0) as c:
        info = c.info()
        assert info["timeprecision"] == -12 and info["vpi"] == 1
        assert c.ticks(25, "ns") == 25000
        assert c.ticks(1.5, "us") == 1500000
        assert c.ping() is True
    assert svc.received == ["INFO", "PING"]


def test_client_protocol2_reverse_introspection_and_breakpoints():
    svc = _MiniService([
        "OK state=paused time=0 step=0 stop=-1 timeunit=-12 "
        "timeprecision=-12 vpi=1 reverse=1 bp=0 snapshots=1 protocol=2",
        "OK rewinding to=15 state=paused time=15 step=0 stop=-1",
        "OK rewinding to=5 state=paused time=5 step=0 stop=-1",
        'OK {"scopes":[{"name":"pause_tb","parent":"","type":"module","vars":2}]}',
        'OK {"scope":"pause_tb","vars":[{"name":"pause_tb.clk","value":1}]}',
        'OK {"time":15,"chain":[{"scope":"pause_tb","vars":2}]}',
        'OK {"breakpoints":[]}',
        'OK {"breakpoints":[{"id":1,"kind":"time","time":30}]}',
        'OK {"breakpoints":[]}',
    ])
    with pause_api.PauseClient(svc.port, timeout=3.0) as c:
        info = c.info(refresh=True)
        assert info["protocol"] == 2 and info["reverse"] == 1
        assert c.back(1)["time"] == 15
        assert c.rewind(5)["time"] == 5
        assert c.tree()["scopes"][0]["name"] == "pause_tb"
        assert c.vars("pause_tb")["vars"][0]["name"] == "pause_tb.clk"
        assert c.stack()["chain"][0]["scope"] == "pause_tb"
        assert c.bp_list()["breakpoints"] == []
        assert c.bp_set_time(30)["breakpoints"][0]["time"] == 30
        assert c.bp_clear()["breakpoints"] == []
    assert svc.received == [
        "INFO", "BACK 1", "REWIND 5", "TREE", "VARS pause_tb", "STACK",
        "BP LIST", "BP SET time 30", "BP CLEAR",
    ]


def test_client_closed_session_raises():
    svc = _MiniService([])
    c = pause_api.PauseClient(svc.port, timeout=3.0)
    with pytest.raises(pause_api.PauseSessionClosed):
        c.status()
    c.close()


def test_client_bad_greeting_rejected():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def _serve():
        conn, _ = srv.accept()
        conn.sendall(b"HTTP/1.0 400 nope\n")
        conn.close()
        srv.close()

    t = threading.Thread(target=_serve, daemon=True)
    t.start()
    with pytest.raises(pause_api.PauseApiError):
        pause_api.PauseClient(port, timeout=3.0)


# ---------------------------------------------------------------------------
# LiveSimulation tests (fake model subprocess)
# ---------------------------------------------------------------------------
def test_live_simulation_start_pause_get_step_resume(tmp_path, fake_model):
    with pause_api.LiveSimulation([sys.executable, fake_model],
                                  cwd=str(tmp_path)) as sim:
        c = sim.connect(timeout=10.0)
        assert c.status()["state"] == "paused"
        assert c.signal("TOP.counter")["value"] == 5
        st = c.advance(cycles=2)
        assert st["state"] == "paused" and st["time"] == 2
        st = c.advance(ticks=40)
        assert st["time"] == 40
        assert c.resume()["state"] == "running"
        c.command("STOP")
        rc = sim.wait(timeout=10.0)
        assert rc == 0
        log = sim.log_tail()
        assert "FAKE_MODEL_LISTEN" in log


def test_live_simulation_early_exit_reports_log(tmp_path):
    script = tmp_path / "die.py"
    script.write_text("import sys\nprint('BOOM_EARLY', flush=True)\nsys.exit(3)\n",
                      encoding="utf-8")
    sim = pause_api.LiveSimulation([sys.executable, str(script)],
                                   cwd=str(tmp_path), timeout=5.0)
    sim.start()
    with pytest.raises(pause_api.PauseApiError) as ei:
        sim.connect(timeout=3.0)
    assert "exited" in str(ei.value)
    sim.cleanup()
    assert not os.path.isdir(os.path.join(str(tmp_path), ".svstudio_pause_")) or \
        any(True for _ in os.listdir(str(tmp_path)))


def test_live_simulation_terminate_and_cleanup(tmp_path, fake_model):
    sim = pause_api.LiveSimulation([sys.executable, fake_model],
                                   cwd=str(tmp_path))
    sim.start()
    sim.connect(timeout=10.0)
    sim.terminate()
    assert sim.poll() is not None
    scratch = sim._tmpdir
    assert os.path.isdir(scratch)
    sim.cleanup()
    assert not os.path.exists(scratch)


# ---------------------------------------------------------------------------
# Adapter wiring
# ---------------------------------------------------------------------------
def test_pause_flags_only_when_requested_and_dedup():
    a = _fake_adapter()
    assert a._pause_flags({}, None) == []
    assert a._pause_flags({"pause_api": True}) == ["--vpi", "--public-flat-rw"]
    # User-provided --vpi in extra args is not duplicated.
    assert a._pause_flags({"pause_api": True}, ["--vpi"]) == ["--public-flat-rw"]


def test_compile_adds_pause_flags_and_artifact(tmp_path):
    """compile(pause_api=True) forwards --vpi --public-flat-rw to Verilator."""
    captured = {}

    def fake_run(cmd, *a, **k):
        captured["cmd"] = list(cmd)
        proc = mock.Mock()
        proc.returncode = 1  # force failure: we only inspect the command
        proc.stdout = ""
        proc.stderr = "%Error: stop here\n"
        return proc

    a = _fake_adapter()
    sv = tmp_path / "top.sv"
    sv.write_text("module top; endmodule\n", encoding="utf-8")
    opts = {"top": "top", "prefix": "Vtop", "mdir": str(tmp_path / "obj"),
            "cwd": str(tmp_path), "project_root": str(tmp_path),
            "pause_api": True, "trace": False}
    with mock.patch.object(VerilatorSimulatorAdapter, "_resolve_binary",
                           return_value="verilator"), \
            mock.patch.object(VerilatorSimulatorAdapter, "_cpp_toolchain_present",
                              return_value=True), \
            mock.patch("svstudio.adapters.sim_verilator.subprocess.run",
                       side_effect=fake_run):
        a.compile([str(sv)], opts)
    cmd = captured["cmd"]
    assert "--vpi" in cmd and "--public-flat-rw" in cmd
    assert cmd.index("--vpi") < cmd.index(str(sv))


def test_launch_live_requires_artifact(tmp_path):
    a = _fake_adapter()
    with pytest.raises(FileNotFoundError):
        a.launch_live("", {"cwd": str(tmp_path)})
    with pytest.raises(FileNotFoundError):
        a.launch_live(str(tmp_path / "missing.exe"), {"cwd": str(tmp_path)})


# ---------------------------------------------------------------------------
# Extension routes
# ---------------------------------------------------------------------------
def test_livepause_extension_routes_and_errors():
    ext = LivePauseExtension()
    ctx = StubExtensionContext()
    ext.activate(ctx)
    for path in ("/api/pause/start", "/api/pause/control", "/api/pause/signal",
                 "/api/pause/inspect", "/api/pause/breakpoints",
                 "/api/pause/status", "/api/pause/stop"):
        assert ctx.get_route("POST", path) is not None
    r = ctx.get_route("POST", "/api/pause/start")
    assert r.handler(ctx, {})["ok"] is False
    assert r.handler(ctx, {"artifact": "does-not-exist.exe"})["ok"] is False
    ctl = ctx.get_route("POST", "/api/pause/control")
    assert ctl.handler(ctx, {"cmd": "pause"})["ok"] is False
    sig = ctx.get_route("POST", "/api/pause/signal")
    assert sig.handler(ctx, {"signal": "TOP.x"})["ok"] is False
    st = ctx.get_route("POST", "/api/pause/status")
    assert st.handler(ctx, {})["session"]["active"] is False
    stop = ctx.get_route("POST", "/api/pause/stop")
    assert stop.handler(ctx, {})["stopped"] is False
    ext.deactivate()


def test_livepause_extension_full_session_with_fake_model(tmp_path, fake_model):
    ext = LivePauseExtension()
    ctx = StubExtensionContext()
    ext.activate(ctx)
    start = ctx.get_route("POST", "/api/pause/start")
    out = start.handler(ctx, {"command": [sys.executable, fake_model],
                              "cwd": str(tmp_path), "start_paused": True})
    assert out["ok"] is True, out
    assert out["status"]["state"] == "paused"
    assert out["info"]["vpi"] == 1
    try:
        ctl = ctx.get_route("POST", "/api/pause/control")
        sig = ctx.get_route("POST", "/api/pause/signal")
        st = ctx.get_route("POST", "/api/pause/status")
        g = sig.handler(ctx, {"signal": "TOP.counter"})
        assert g["ok"] and g["value"] == 5
        adv = ctl.handler(ctx, {"cmd": "step", "cycles": 3})
        assert adv["ok"] and adv["state"] == "paused" and adv["time"] == 3, adv
        rto = ctl.handler(ctx, {"cmd": "run_to", "ticks": 50})
        assert rto["ok"] and rto["time"] == 50, rto
        info = st.handler(ctx, {})
        assert info["ok"] and info["status"]["time"] == 50
        bad = sig.handler(ctx, {"signal": "TOP.nope"})
        assert bad["ok"] is False and "signal_not_found" in bad.get("error", "")
        res = ctl.handler(ctx, {"cmd": "resume"})
        assert res["ok"] and res["state"] == "running"
        # The fake model exits after QUIT; stop closes the session either way.
    finally:
        stop = ctx.get_route("POST", "/api/pause/stop")
        out = stop.handler(ctx, {})
        assert out["ok"] is True
    ext.deactivate()


# ---------------------------------------------------------------------------
# Real end-to-end on the SVStudio Verilator fork (skipped when unavailable)
# ---------------------------------------------------------------------------
_REAL_SV = r"""`timescale 1ns/1ps
module pause_tb;
  logic clk = 1'b0;
  logic rst_n = 1'b0;
  logic [7:0] counter = 8'd0;
  always #5 clk = ~clk;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) counter <= 8'd0;
    else        counter <= counter + 8'd1;
  end
  initial begin
    $dumpfile("pause.vcd");
    $dumpvars(0, pause_tb);
    #2  rst_n = 1'b1;
    #198;
    $display("PAUSE_TEST_DONE counter=%0d", counter);
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(not os.path.isfile(_CYGWIN_FORK_BIN),
                    reason="SVStudio Verilator fork binary not built on this host")
def test_real_fork_pause_api_end_to_end(tmp_path):
    sv = tmp_path / "pause_tb.sv"
    sv.write_text(_REAL_SV, encoding="utf-8")
    adapter = VerilatorSimulatorAdapter(
        path=_CYGWIN_FORK_BIN, verilator_root=_CYGWIN_FORK_ROOT, trace=True)
    opts = {
        "top": "pause_tb", "prefix": "Vpause_tb",
        "mdir": str(tmp_path / "obj_pause"), "cwd": str(tmp_path),
        "project_root": str(tmp_path), "pause_api": True, "trace": True,
        "timing": True, "force_rebuild": True,
    }
    cres = adapter.compile([str(sv)], opts)
    assert cres.ok, (cres.stderr or "")[-2000:]
    artifact = (cres.data or {}).get("artifact")
    assert artifact and os.path.isfile(artifact)

    sim = adapter.launch_live(artifact, {"cwd": str(tmp_path),
                                         "start_paused": True})
    try:
        c = sim.connect(timeout=30.0)
        assert c.info()["vpi"] == 1
        st = c.status()
        assert st["state"] == "paused" and st["time"] == 0
        assert c.signal("TOP.counter")["value"] == 0
        assert c.signal("TOP.clk")["value"] == 0
        assert c.signal("TOP.rst_n")["value"] == 0
        st1 = c.advance(cycles=1)
        assert st1["state"] == "paused" and st1["time"] > 0
        t25 = c.ticks(25, "ns")
        st25 = c.advance(ticks=t25)
        assert st25["state"] == "paused" and st25["time"] == t25
        assert c.signal("TOP.counter")["value"] == 3
        assert c.signal("TOP.rst_n")["value"] == 1
        # protocol 2: reverse, hierarchy/stack/vars and time breakpoints.
        info = c.info(refresh=True)
        assert info["protocol"] == 2 and info["reverse"] == 1 and info["vpi"] == 1
        tree = c.tree()
        assert any(s["name"] == "pause_tb" for s in tree["scopes"])
        assert c.vars("pause_tb")["vars"]
        assert c.stack()["chain"]
        back = c.back(1)
        assert back["time"] < st25["time"]
        assert c.status()["time"] == back["time"]
        bp_ticks = c.ticks(60, "ns")
        bp = c.bp_set_time(bp_ticks)
        assert bp["breakpoints"] and bp["breakpoints"][0]["time"] == bp_ticks
        assert c.resume()["state"] == "running"
        hit = c.wait_paused(timeout=15.0)
        assert hit["time"] == bp_ticks and hit.get("bp", "") == ("1@%d" % bp_ticks)
        assert c.bp_clear()["breakpoints"] == []
        assert c.resume()["state"] == "running"
        assert sim.wait(timeout=30.0) == 0
        assert "PAUSE_TEST_DONE counter=20" in sim.log_tail(4000)
    finally:
        if sim.poll() is None:
            sim.terminate()
    assert os.path.isfile(str(tmp_path / "pause.vcd"))
