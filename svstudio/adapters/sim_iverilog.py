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
"""Icarus Verilog (iverilog) simulator adapter (GPL-2.0).

iverilog is invoked ONLY as an independent subprocess — never linked or
inlined — so the IDE's own license is unaffected (ROADMAP §6.3). It is a
legitimate, lighter-weight alternative to Verilator and is handy for projects
that only need IEEE-Verilog/SystemVerilog simulation + VCD dumping.

iverilog flow:
    iverilog -g<lang> -o <artifact.vvp> <files...>     # compile -> .vvp
    vvp <artifact.vvvp>                                # run -> dumps VCD per $dumpfile

Diagnostics look like::

    tb.sv:12: error: syntax error
    counter.sv:5: warning: ...

We parse these into structured ``diagnostics`` so the IDE can jump to the
offending ``file:line``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any, Dict, List, Optional

from .base import SimulatorAdapter, ToolKind, ToolResult, REGISTRY, stage_log

# iverilog reports diagnostics in two shapes:
#   file:line: error: message        (tagged severity, easy)
#   file:line: syntax error          (severity word trails "syntax")
#   file:line: fatal: ... / unknown ... (hard failures)
# We accept both a leading `error|warning` tag and any line containing
# `syntax error` / `fatal` / `unknown`, so a broken design is never reported
# as a successful compile.
# iverilog emits "<path>:<line>: <msg>". The path may itself contain colons
# (Windows drive letters "C:\..."), so we match the LAST "<line>:" — the file
# portion is everything before it. `msg` then carries the optional
# "error:/warning:" severity tag (iverilog) or a bare "syntax error" (no tag).
_DIAG_RE = re.compile(
    r"^(?P<file>.+):(?P<line>\d+):\s*"
    r"(?:(?P<sev>error|warning|fatal)(?::|\s)\s*)?(?P<msg>.*)$"
)
_SYNTAX_HARD = re.compile(r"\b(syntax error|fatal|unknown)\b", re.IGNORECASE)
_SEV_MAP = {"error": "error", "warning": "warning", "fatal": "error"}


class IverilogSimulatorAdapter(SimulatorAdapter):
    name = "iverilog"
    display_name = "Icarus Verilog"

    def __init__(
        self,
        path: str = "iverilog",
        vvp: str = "vvp",
        lang: str = "2012",
        trace: bool = True,
        uvm_home: Optional[str] = None,
    ) -> None:
        self.path = path
        self.vvp = vvp
        self.lang = lang
        self.trace = trace
        # UVM is NOT bundled with iverilog. The user must point at a UVM
        # library (Accellera/Verilator/Questa distribution). We honor an
        # explicit ``uvm_home`` (from tools.toml ``[simulator.iverilog] uvm_home``)
        # and fall back to the ``UVM_HOME`` environment variable. When set, the
        # adapter injects the include path and the package source automatically
        # so a project that does ``import uvm_pkg::*`` resolves without manual
        # command-line juggling. NOTE: iverilog 12 only accepts ``-I<dir>`` for
        # include search — ``+incdir+`` is NOT recognized and is treated as a
        # file (verified empirically).
        self.uvm_home = uvm_home or os.environ.get("UVM_HOME") or None

    def is_available(self) -> bool:
        # accept both a PATH-resident name and a bundled absolute path
        return shutil.which(self.path) is not None or os.path.isfile(self.path)

    def _uvm_args(self) -> List[str]:
        """Return the compile flags needed to locate a user-supplied UVM lib.

        Empty list when no UVM home is configured. The include flag uses
        ``-I`` (iverilog-only supported form); ``+incdir+`` is rejected.
        """
        if not self.uvm_home:
            return []
        uvm_src = os.path.join(self.uvm_home, "src")
        if not os.path.isdir(uvm_src):
            return []
        return [f"-I{uvm_src}"]

    def _with_uvm_pkg(self, files: List[str]) -> List[str]:
        """Prepend the UVM package source when a UVM home is configured.

        Avoids double-inclusion if the caller already lists uvm_pkg.sv.
        """
        if not self.uvm_home:
            return list(files)
        pkg = os.path.join(self.uvm_home, "src", "uvm_pkg.sv")
        if os.path.isfile(pkg) and pkg not in files:
            return [pkg] + list(files)
        return list(files)

    def compile(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        if not files:
            return ToolResult.failure("no source files to compile")
        out = opts.get("out") or tempfile.mktemp(
            prefix="svstudio_sim_", suffix=".vvp"
        )
        cmd = [self.path, f"-g{opts.get('lang', self.lang)}", "-o", out]
        # ``-v`` makes iverilog narrate its pipeline (version banner,
        # preprocess/parse/elaborate/code-generation). A clean compile is
        # otherwise completely silent, which is exactly why the IDE console
        # could only ever say "success" -- opt-in verbose gives users a real
        # per-line build log.
        if opts.get("verbose"):
            cmd.append("-v")
        cmd += self._uvm_args()
        cmd += self._with_uvm_pkg(list(files))
        started = time.time()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            # Even a run that produced no transcript must report *what* was
            # attempted -- otherwise the console shows a bare "failed".
            return ToolResult.failure(
                "iverilog compile timed out",
                data={"stages": [stage_log("compile", cmd, started=started,
                                           exit_code=-1,
                                           note="compile timed out after 300s")]},
            )
        except FileNotFoundError:
            return ToolResult.failure(
                "iverilog binary not found",
                data={"stages": [stage_log("compile", cmd, started=started,
                                           exit_code=-1,
                                           note=f"binary not found: {self.path}")]},
            )
        diags = self._parse(proc.stderr)
        ok = proc.returncode == 0 and not any(
            d["severity"] == "error" for d in diags
        )
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "artifact": out if ok else "",
                "diagnostics": diags,
                "stages": [stage_log("compile", cmd, proc.stdout, proc.stderr,
                                     proc.returncode, started)],
            },
            error=None if ok else "compile failed",
        )

    def simulate(self, artifact: str, opts: Dict[str, str]) -> ToolResult:
        if not artifact or not os.path.exists(artifact):
            return ToolResult.failure("no simulation artifact (compile first)")
        cwd = opts.get("cwd") or os.path.dirname(artifact) or "."
        run_cmd = [self.vvp, artifact] + [str(a) for a in (opts.get("run_args") or [])]
        started = time.time()
        try:
            proc = subprocess.run(
                run_cmd, capture_output=True, text=True, timeout=600, cwd=cwd
            )
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "simulation timed out",
                data={"stages": [stage_log("simulate", run_cmd, started=started,
                                           exit_code=-1, cwd=cwd,
                                           note="simulation timed out after 600s")]},
            )
        waveforms = self._find_waveforms(cwd, since=started)
        ok = proc.returncode == 0
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "waveform": waveforms[0] if waveforms else "",
                "log": proc.stdout,
                "stages": [stage_log("simulate", run_cmd, proc.stdout, proc.stderr,
                                     proc.returncode, started, cwd=cwd)],
            },
            error=None if ok else "simulation failed",
        )

    # --- helpers ---------------------------------------------------------
    def _parse(self, stderr: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for line in stderr.splitlines():
            m = _DIAG_RE.match(line)
            if not m:
                continue
            sev = m.group("sev")
            msg = (m.group("msg") or "").strip()
            if sev:
                sev = _SEV_MAP.get(sev.lower(), "error")
            elif _SYNTAX_HARD.search(msg):
                sev = "error"
            else:
                sev = "warning"
            out.append(
                {
                    "severity": sev,
                    "file": m.group("file"),
                    "line": int(m.group("line")),
                    "column": 0,
                    "message": msg,
                }
            )
        return out

    def _find_waveforms(self, cwd: str, since: float = 0.0) -> List[str]:
        """Waveforms produced by *this* run.

        ``cwd`` is frequently a shared scratch directory (the system temp dir),
        so a plain listing also picks up stale VCDs left behind by unrelated
        runs and mis-reports them as this test's waveform. ``since`` is the
        wall-clock time the simulation started; anything older than that is a
        leftover, not our artifact. A 2s slack absorbs coarse mtime resolution
        on some filesystems (FAT/CIFS round to 2s).
        """
        found = []
        cutoff = (since - 2.0) if since else 0.0
        try:
            names = os.listdir(cwd)
        except OSError:
            return found
        for name in names:
            if not name.endswith((".vcd", ".fst", ".vcd.gz")):
                continue
            full = os.path.join(cwd, name)
            if cutoff:
                try:
                    if os.path.getmtime(full) < cutoff:
                        continue
                except OSError:
                    continue
            found.append(full)
        return sorted(found)


REGISTRY.register(ToolKind.SIMULATOR, "iverilog", IverilogSimulatorAdapter)
