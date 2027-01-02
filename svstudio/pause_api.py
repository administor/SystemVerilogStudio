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
"""Client for the SVStudio Verilator fork's HDL-level pause API.

The forked Verilator (``svstudio/thirdparty/verilator``, patch
``0002-hdl-pause-and-reverse-debug-api``) emits
``VerilatedPause::checkpoint()`` into the generated ``main()``.  Every
evaluated HDL time slot therefore reaches a checkpoint where the model can be
frozen *after* ``eval()`` settled that time slot -- a consistent HDL state,
not an OS-suspended instruction pointer.

When a model is started with the pause service enabled, it listens on a
loopback TCP port and speaks a tiny line protocol (protocol 2)::

    S: SVSTUDIO_PAUSE 2                      (greeting on connect)
    C: PAUSE            S: OK state=paused time=120 step=0 stop=-1
    C: STEP 5           S: OK state=running time=120 step=5 stop=-1
    C: RUNTO 1000       S: OK state=running time=120 step=0 stop=1000
    C: BACK 1           S: OK rewinding to=100 state=paused time=100 ...
    C: REWIND 40        S: OK rewinding to=40 state=paused time=40 ...
    C: TREE             S: OK {"scopes": [...]}       (SV process/scope tree)
    C: STACK [focus]    S: OK {"frames": [...]}       (instance/call stack)
    C: VARS <scope>     S: OK {"scope": "...", "vars": [...]}
    C: BP SET time 100  S: OK {"breakpoints": [...]}
    C: BP LIST          S: OK {"breakpoints": [...]}
    C: GET tb.dut.cnt   S: OK name=tb.dut.cnt width=8 format=bin value=00000101
    C: RESUME           S: OK state=running time=125 step=0 stop=-1
    C: ...              S: ERR <code> <human readable detail>

``PAUSE`` / ``RESUME`` / ``STEP`` / ``RUNTO`` / ``STEPTIME`` take effect at the
next HDL boundary; ``GET`` reads the *current* (frozen) HDL signal value
through Verilator's VPI and needs the model to be verilated with
``--vpi --public-flat-rw`` (the ``pause_api`` compile option of the Verilator
adapter adds both).

Reverse execution (``BACK`` / ``REWIND``) is provided by the fork-based
snapshot chain enabled with ``SVSTUDIO_PAUSE_REVERSE=1``.  Forward commands
fork a child to keep running while the parent stays frozen as a snapshot; a
rewind unwinds the chain to the nearest ancestor at or before the target time.
This requires POSIX ``fork()`` (Linux/macOS/Cygwin), so ``INFO reverse=1``
must be checked before offering reverse controls.

This module is pure Python stdlib: no simulator linkage, no OS suspend.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from typing import Any, Dict, List, Optional, Sequence

GREETING_PREFIX = "SVSTUDIO_PAUSE"
PROTOCOL_VERSION = 2

# Environment knobs understood by the forked Verilator runtime.
ENV_PORT = "SVSTUDIO_PAUSE_PORT"
ENV_PORTFILE = "SVSTUDIO_PAUSE_PORTFILE"
ENV_START_PAUSED = "SVSTUDIO_PAUSE_START_PAUSED"
ENV_REVERSE = "SVSTUDIO_PAUSE_REVERSE"

_UNIT_EXP = {"s": 0, "ms": -3, "us": -6, "ns": -9, "ps": -12, "fs": -15}


class PauseApiError(RuntimeError):
    """Protocol / transport / simulator reported error from the pause API."""


class PauseSessionClosed(PauseApiError):
    """The simulator ended (or closed the control channel)."""


# ---------------------------------------------------------------------------
# Environment helper
# ---------------------------------------------------------------------------
def pause_env(base: Optional[Dict[str, str]] = None,
              extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Environment for launching a compiled model with the pause service.

    On Windows a Cygwin-built model needs the Cygwin ``bin`` directory on
    ``PATH`` (``cygwin1.dll`` + runtime), exactly like the Verilator binary
    itself.  The candidate dirs come from the Verilator runtime mixin so there
    is a single source of truth for where Cygwin lives on this host.
    """
    env = dict(os.environ if base is None else base)
    if os.name == "nt":
        try:
            from .adapters.verilator_runtime import VerilatorRuntimeMixin

            dirs = [d for d in VerilatorRuntimeMixin._cygwin_bin_candidates()
                    if os.path.isdir(d)]
            shim = VerilatorRuntimeMixin.ensure_cygwin_dll_shim()
            if shim:
                real = {os.path.normcase(os.path.abspath(d)) for d in dirs}
                dirs = [shim] + [d for d in dirs
                                 if os.path.normcase(os.path.abspath(d)) not in real]
        except Exception:
            dirs = []
        if dirs:
            cur = env.get("PATH", "")
            real = {os.path.normcase(os.path.abspath(d))
                    for d in VerilatorRuntimeMixin._cygwin_bin_candidates()}
            parts = dirs + [p for p in cur.split(os.pathsep) if p
                            and os.path.normcase(os.path.abspath(p)) not in real]
            seen = set()
            uniq: List[str] = []
            for p in parts:
                key = os.path.normcase(os.path.abspath(p))
                if key not in seen:
                    seen.add(key)
                    uniq.append(p)
            env["PATH"] = os.pathsep.join(uniq)
    if extra:
        for k, v in extra.items():
            env[str(k)] = str(v)
    return env


def _host_path_for_tool(path: str) -> str:
    """Forward-slash path accepted by both Windows APIs and Cygwin fopen()."""
    return path.replace("\\", "/")


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------
class PauseClient:
    """Line-protocol client for one running model's pause service."""

    def __init__(self, port: int, host: str = "127.0.0.1",
                 timeout: float = 10.0, sock: Optional[socket.socket] = None,
                 expect_greeting: bool = True) -> None:
        self.host = host
        self.port = int(port)
        self.timeout = float(timeout)
        self._buf = b""
        self._info_cache: Optional[Dict[str, Any]] = None
        if sock is not None:
            self._sock = sock
        else:
            self._sock = socket.create_connection((host, self.port),
                                                  timeout=self.timeout)
            self._sock.settimeout(self.timeout)
        self.protocol = 0
        if expect_greeting:
            line = self._readline(self.timeout)
            m = re.match(r"^SVSTUDIO_PAUSE\s+(\d+)$", line.strip())
            if not m:
                self.close()
                raise PauseApiError(
                    "unexpected pause-service greeting: %r" % line)
            self.protocol = int(m.group(1))

    # --- transport ---------------------------------------------------------
    def _readline(self, timeout: float) -> str:
        deadline = time.monotonic() + max(0.0, float(timeout))
        while b"\n" not in self._buf:
            remain = deadline - time.monotonic()
            if remain <= 0:
                raise PauseApiError("pause API response timeout")
            self._sock.settimeout(max(0.05, remain))
            try:
                chunk = self._sock.recv(4096)
            except socket.timeout:
                raise PauseApiError("pause API response timeout") from None
            except OSError as exc:
                raise PauseSessionClosed(
                    "pause control channel closed: %s" % exc) from None
            if not chunk:
                raise PauseSessionClosed(
                    "simulation ended (control channel closed)")
            self._buf += chunk
        raw, self._buf = self._buf.split(b"\n", 1)
        return raw.decode("utf-8", errors="replace").rstrip("\r")

    def raw_command(self, line: str, timeout: Optional[float] = None) -> str:
        """Send one command and return the raw ``OK ...`` / ``ERR ...`` line."""
        if self._sock is None:
            raise PauseSessionClosed("pause client is closed")
        to = self.timeout if timeout is None else float(timeout)
        try:
            self._sock.sendall((line.strip() + "\n").encode("utf-8"))
        except OSError as exc:
            raise PauseSessionClosed(
                "cannot send to pause service: %s" % exc) from None
        reply = self._readline(to)
        while not reply:
            reply = self._readline(to)
        if reply.startswith("OK") or reply.startswith("ERR"):
            return reply
        raise PauseApiError("malformed pause-service reply: %r" % reply)

    def command(self, line: str, timeout: Optional[float] = None) -> Dict[str, Any]:
        """Send one command; return parsed OK payload or raise PauseApiError."""
        reply = self.raw_command(line, timeout)
        if reply.startswith("OK"):
            return _parse_ok(reply[2:].strip())
        rest = reply[3:].strip()
        code, _, detail = rest.partition(" ")
        raise PauseApiError("%s: %s" % (code or "error", detail.strip()))

    def json_command(self, line: str, timeout: Optional[float] = None) -> Any:
        """Send a command whose OK payload is a JSON document."""
        reply = self.raw_command(line, timeout)
        if reply.startswith("ERR"):
            rest = reply[3:].strip()
            code, _, detail = rest.partition(" ")
            raise PauseApiError("%s: %s" % (code or "error", detail.strip()))
        body = reply[2:].strip()
        try:
            return json.loads(body)
        except ValueError as exc:
            raise PauseApiError("malformed JSON payload: %r" % body) from exc

    # --- session -----------------------------------------------------------
    def close(self) -> None:
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def __enter__(self) -> "PauseClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- commands ----------------------------------------------------------
    def ping(self) -> bool:
        return "pong" in self.command("PING")

    def info(self, refresh: bool = False) -> Dict[str, Any]:
        if self._info_cache is not None and not refresh:
            return dict(self._info_cache)
        data = self.command("INFO")
        out: Dict[str, Any] = dict(data)
        for key in ("time", "step", "stop", "timeunit", "timeprecision",
                    "vpi", "port", "pid", "protocol", "reverse", "bp",
                    "snapshots"):
            if key in out:
                try:
                    out[key] = int(out[key])
                except (TypeError, ValueError):
                    pass
        self._info_cache = out
        return dict(out)

    def status(self) -> Dict[str, Any]:
        st = self.command("STATUS")
        for key in ("time", "step", "stop"):
            if key in st:
                try:
                    st[key] = int(st[key])
                except (TypeError, ValueError):
                    pass
        return st

    def pause(self) -> Dict[str, Any]:
        return _status_ints(self.command("PAUSE"))

    def resume(self) -> Dict[str, Any]:
        return _status_ints(self.command("RESUME"))

    def step(self, cycles: int = 1) -> Dict[str, Any]:
        """Advance ``cycles`` evaluated HDL time slots, then pause again.

        The reply is sent when the command is accepted; the simulation is
        running again until it reaches the requested boundary.  Use
        :meth:`wait_paused` to block until the new boundary is reached.
        """
        if int(cycles) < 1:
            raise ValueError("step count must be >= 1")
        return _status_ints(self.command("STEP %d" % int(cycles)))

    def run_to(self, ticks: int) -> Dict[str, Any]:
        """Run until simulation time reaches absolute ``ticks`` (then pause)."""
        return _status_ints(self.command("RUNTO %d" % int(ticks)))

    def step_time(self, ticks: int) -> Dict[str, Any]:
        """Run for ``ticks`` more time units, then pause."""
        return _status_ints(self.command("STEPTIME %d" % int(ticks)))

    def ticks(self, value: float, unit: str = "ns") -> int:
        """Convert a real time value to the model's integer time ticks."""
        if unit not in _UNIT_EXP:
            raise ValueError("unknown time unit: %r" % unit)
        info = self.info()
        prec = int(info.get("timeprecision", -12))
        return int(round(float(value) * (10 ** (_UNIT_EXP[unit] - prec))))

    def signal(self, name: str) -> Dict[str, Any]:
        """Read one HDL signal at the current frozen boundary.

        Returns ``{"name", "width", "format", "bits"|"text", "value"}`` where
        ``value`` is an ``int`` for ``format == "bin"`` and the decoded string
        for ``format == "str"``.  Raises :class:`PauseApiError` when the
        signal does not exist or VPI is unavailable.
        """
        raw = self.command("GET " + name)
        out: Dict[str, Any] = {
            "name": raw.get("name", name),
            "format": raw.get("format", "bin"),
        }
        try:
            out["width"] = int(raw.get("width", "0"))
        except (TypeError, ValueError):
            out["width"] = 0
        value = raw.get("value", "")
        if out["format"] == "bin":
            out["bits"] = value
            try:
                out["value"] = int(value, 2) if value else None
            except ValueError:
                out["value"] = None
        else:
            out["text"] = _percent_decode(value)
            out["value"] = out["text"]
        return out

    def signal_value(self, name: str) -> Any:
        return self.signal(name).get("value")

    def wait_paused(self, timeout: float = 30.0, poll: float = 0.02) -> Dict[str, Any]:
        """Poll STATUS until the model reports ``state=paused``."""
        deadline = time.monotonic() + float(timeout)
        last: Dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = self.status()
            if last.get("state") == "paused":
                return last
            time.sleep(poll)
        raise PauseApiError("simulation did not reach a paused boundary "
                            "(last status: %r)" % (last,))

    def advance(self, timeout: float = 30.0, **kw) -> Dict[str, Any]:
        """Send STEP/RUNTO/STEPTIME and wait until the model is paused again."""
        if "cycles" in kw or "steps" in kw:
            self.step(int(kw.get("cycles", kw.get("steps", 1))))
        elif "ticks" in kw:
            self.run_to(int(kw["ticks"]))
        elif "step_ticks" in kw:
            self.step_time(int(kw["step_ticks"]))
        else:
            raise TypeError("advance() needs cycles=, ticks= or step_ticks=")
        return self.wait_paused(timeout=timeout)

    # --- protocol 2: reverse / introspection / breakpoints -----------------
    def back(self, steps: int = 1, timeout: Optional[float] = None) -> Dict[str, Any]:
        """Step backwards ``steps`` distinct HDL time-slot boundaries."""
        n = int(steps)
        if n < 1:
            raise ValueError("back count must be >= 1")
        # The active process exits with 99; a frozen ancestor answers on the
        # inherited socket, so a generous timeout is needed for deep chains.
        to = self.timeout if timeout is None else float(timeout)
        return _status_ints(self.command("BACK %d" % n, timeout=max(to, 60.0)))

    def rewind(self, ticks: int, timeout: Optional[float] = None) -> Dict[str, Any]:
        """Move the current simulation time backwards to absolute ``ticks``."""
        to = self.timeout if timeout is None else float(timeout)
        return _status_ints(self.command("REWIND %d" % int(ticks),
                                         timeout=max(to, 60.0)))

    def tree(self) -> Dict[str, Any]:
        """Return the SV hierarchy / process scope tree at this boundary."""
        return self.json_command("TREE")

    def vars(self, scope: str) -> Dict[str, Any]:
        """Return the variables and current values of one hierarchy scope."""
        return self.json_command("VARS " + str(scope))

    def stack(self, focus: str = "") -> Dict[str, Any]:
        """Return the instance/call stack chain at this boundary."""
        line = "STACK" + ((" " + str(focus)) if focus else "")
        return self.json_command(line)

    def bp_list(self) -> Dict[str, Any]:
        return self.json_command("BP LIST")

    def bp_clear(self) -> Dict[str, Any]:
        return self.json_command("BP CLEAR")

    def bp_del(self, bp_id: int) -> Dict[str, Any]:
        return self.json_command("BP DEL %d" % int(bp_id))

    def bp_set_time(self, ticks: int) -> Dict[str, Any]:
        return self.json_command("BP SET time %d" % int(ticks))

    def bp_set_signal(self, name: str, value: Optional[str] = None,
                      op: Optional[str] = None) -> Dict[str, Any]:
        """Set a value breakpoint on ``name``.

        ``op`` may be ``eq``, ``ne`` or ``changed``; when omitted, ``eq`` is
        used if ``value`` is given, otherwise ``changed``.
        """
        if op is None:
            op = "eq" if value is not None else "changed"
        op = str(op).lower()
        if op == "changed":
            return self.json_command("BP SET %s changed" % name)
        if value is None:
            raise ValueError("value is required for eq/ne breakpoints")
        return self.json_command("BP SET %s %s %s" % (name, op, value))


def _parse_ok(text: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for tok in text.split():
        key, sep, val = tok.partition("=")
        if sep:
            out[key] = val
        else:
            out[key] = "1"
    return out


def _status_ints(data: Dict[str, Any]) -> Dict[str, Any]:
    for key in ("time", "step", "stop"):
        if key in data:
            try:
                data[key] = int(data[key])
            except (TypeError, ValueError):
                pass
    return data


def _percent_decode(text: str) -> str:
    raw = bytearray()
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "%" and i + 2 < len(text):
            try:
                raw.append(int(text[i + 1:i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        raw.extend(ch.encode("utf-8"))
        i += 1
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Launcher
# ---------------------------------------------------------------------------
class LiveSimulation:
    """Run a compiled Verilator model with its HDL pause service enabled.

    Usage::

        with LiveSimulation([artifact], cwd=work, env=env) as sim:
            client = sim.connect()          # blocks until the service is up
            st = client.status()            # starts paused at time 0
            v = client.signal("TOP.dut.count")
            client.step(1)                  # one HDL time slot...
            client.wait_paused()            # ...then frozen again
    """

    def __init__(self, command: Sequence[str], cwd: Optional[str] = None,
                 env: Optional[Dict[str, str]] = None,
                 start_paused: bool = True, timeout: float = 30.0,
                 extra_env: Optional[Dict[str, str]] = None,
                 stdout=None, reverse: bool = False) -> None:
        self.command = [str(c) for c in command]
        self.cwd = cwd
        self._base_env = env
        self.start_paused = bool(start_paused)
        self.reverse = bool(reverse)
        self.timeout = float(timeout)
        self._extra_env = extra_env
        self._stdout = stdout
        self.proc: Optional[subprocess.Popen] = None
        self.client: Optional[PauseClient] = None
        self.port: Optional[int] = None
        self.portfile: str = ""
        self.log_path: str = ""
        self._tmpdir: str = ""
        self._log_fh = None

    # --- lifecycle ---------------------------------------------------------
    def start(self) -> "LiveSimulation":
        if self.proc is not None:
            return self
        base_dir = self.cwd or os.getcwd()
        os.makedirs(base_dir, exist_ok=True)
        self._tmpdir = tempfile.mkdtemp(prefix=".svstudio_pause_", dir=base_dir)
        self.portfile = os.path.join(self._tmpdir, "port")
        self.log_path = os.path.join(self._tmpdir, "sim.log")
        env = pause_env(self._base_env)
        env[ENV_PORT] = "0"
        env[ENV_PORTFILE] = _host_path_for_tool(self.portfile)
        if self.start_paused:
            env[ENV_START_PAUSED] = "1"
        else:
            env.pop(ENV_START_PAUSED, None)
        if self.reverse:
            env[ENV_REVERSE] = "1"
        else:
            env.pop(ENV_REVERSE, None)
        if self._extra_env:
            for k, v in self._extra_env.items():
                env[str(k)] = str(v)
        if self._stdout is None:
            self._log_fh = open(self.log_path, "wb")
            stdout = self._log_fh
            stderr = subprocess.STDOUT
        else:
            stdout = self._stdout
            stderr = subprocess.STDOUT
        self.proc = subprocess.Popen(
            self.command, cwd=self.cwd, env=env, stdout=stdout, stderr=stderr)
        return self

    def log_tail(self, limit: int = 4000) -> str:
        if not self.log_path or not os.path.isfile(self.log_path):
            return ""
        try:
            with open(self.log_path, "r", encoding="utf-8",
                      errors="replace") as fh:
                data = fh.read()
            return data[-limit:]
        except OSError:
            return ""

    def connect(self, timeout: Optional[float] = None) -> PauseClient:
        if self.proc is None:
            self.start()
        assert self.proc is not None
        deadline = time.monotonic() + (self.timeout if timeout is None
                                       else float(timeout))
        port = 0
        while time.monotonic() < deadline:
            rc = self.proc.poll()
            if rc is not None and not os.path.isfile(self.portfile):
                raise PauseApiError(
                    "simulation exited before the pause service started "
                    "(rc=%s)\n%s" % (rc, self.log_tail()))
            if os.path.isfile(self.portfile) and not port:
                try:
                    with open(self.portfile, "r", encoding="ascii",
                              errors="replace") as fh:
                        txt = fh.read().strip()
                    port = int(txt.split()[0]) if txt else 0
                except (OSError, ValueError):
                    port = 0
            if port:
                try:
                    sock = socket.create_connection(
                        ("127.0.0.1", port), timeout=min(2.0, self.timeout))
                    self.client = PauseClient(port, sock=sock,
                                              timeout=self.timeout)
                    self.port = port
                    return self.client
                except OSError:
                    pass
            time.sleep(0.02)
        raise PauseApiError(
            "timed out waiting for the pause service (portfile=%r)\n%s"
            % (self.portfile, self.log_tail()))

    def wait(self, timeout: Optional[float] = None) -> int:
        if self.proc is None:
            return 0
        rc = self.proc.wait(timeout=timeout)
        self._close_log()
        return rc

    def poll(self) -> Optional[int]:
        return None if self.proc is None else self.proc.poll()

    def terminate(self, wait: float = 5.0) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                try:
                    self.proc.kill()
                except OSError:
                    pass
                try:
                    self.proc.wait(timeout=wait)
                except subprocess.TimeoutExpired:
                    pass
        self._close_log()

    def _close_log(self) -> None:
        fh, self._log_fh = self._log_fh, None
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass

    def cleanup(self) -> None:
        """Remove the per-run scratch dir (portfile + captured log)."""
        tmpdir = self._tmpdir
        self._tmpdir = ""
        if not tmpdir or not os.path.isdir(tmpdir):
            return
        # Windows releases a terminated child's inherited stdout handle
        # asynchronously; retry briefly instead of leaking the scratch dir.
        for attempt in range(20):
            shutil.rmtree(tmpdir, ignore_errors=True)
            if not os.path.exists(tmpdir):
                return
            time.sleep(0.05 * (attempt + 1))

    def __enter__(self) -> "LiveSimulation":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.terminate()

    def __del__(self) -> None:  # pragma: no cover - best effort only
        try:
            self.terminate(wait=0.5)
        except Exception:
            pass


def launch(command: Sequence[str], cwd: Optional[str] = None,
           env: Optional[Dict[str, str]] = None, start_paused: bool = True,
           timeout: float = 30.0,
           extra_env: Optional[Dict[str, str]] = None,
           reverse: bool = False) -> LiveSimulation:
    """Start ``command`` and return a session with an active control client.

    The returned :class:`LiveSimulation` owns the process and the connected
    :class:`PauseClient` (``sim.client``).
    """
    sim = LiveSimulation(command, cwd=cwd, env=env, start_paused=start_paused,
                         timeout=timeout, extra_env=extra_env, reverse=reverse)
    sim.start()
    try:
        sim.connect()
    except Exception:
        sim.terminate()
        raise
    return sim
