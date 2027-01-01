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
"""Questa/ModelSim simulator adapter (UVM-capable, proprietary license).

Questa (Siemens) and ModelSim are the canonical *UVM-capable* simulators:
they understand ``class``/``rand``/``break``/``uvm_pkg`` and the full IEEE
UVM 1.2 library. This adapter is what makes real UVM projects such as the
open-source **UART-UVM** suite runnable from SystemVerilogStudio (compile -> elaborate
-> simulate with ``+UVM_TESTNAME=...``).

License rule (ROADMAP §6.3): Questa is invoked ONLY as an independent
subprocess (``vlib`` / ``vlog`` / ``vsim``) — never linked or inlined — so the
IDE's own distribution is unaffected. The user supplies the licensed binary.

Questa flow::

    vlib work                                  # create work library
    vlog -sv -work work +incdir+<uvm_home>/src \\
         <uvm_home>/src/uvm_pkg.sv <files...>  # compile + UVM include
    vsim -c -do "run -all; quit -f" \\
         work.<top> +UVM_TESTNAME=<test>       # batch simulate

Unlike iverilog (which only accepts ``-I``), Questa uses ``+incdir+`` for
include search — the adapter honors that difference. When a UVM library home
is configured (via ``tools.toml [uvm].home`` / ``[simulator.questa].uvm_home``
or the ``UVM_HOME`` env var), the adapter injects ``+incdir+<uvm>/src`` and
prepends ``uvm_pkg.sv`` automatically so ``import uvm_pkg::*`` resolves
without manual command-line juggling.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

from .base import SimulatorAdapter, ToolKind, ToolResult, REGISTRY, stage_log

# Questa reports diagnostics like:
#   ** Error: tb.sv(12): message
#   ** Warning: counter.sv(5): message
#   ** Fatal: ...
# We parse these into structured diagnostics so the IDE can jump to file:line.
_DIAG_RE = re.compile(
    r"^\s*\*\*\s*(?P<sev>Error|Warning|Fatal)\s*:\s*"
    r"(?P<file>.+?)\((?P<line>\d+)\)\s*:\s*(?P<msg>.*)$"
)
_SEV_MAP = {"error": "error", "warning": "warning", "fatal": "error"}


class QuestaSimulatorAdapter(SimulatorAdapter):
    name = "questa"
    display_name = "Questa/ModelSim"

    def __init__(
        self,
        vlog: str = "vlog",
        vsim: str = "vsim",
        uvm_home: Optional[str] = None,
        work: str = "work",
        lang: str = "-sv",
        default_test: Optional[str] = None,
        default_top: Optional[str] = None,
    ) -> None:
        self.vlog = vlog
        self.vsim = vsim
        # UVM library home: explicit cfg > UVM_HOME env. A simulator-independent
        # [uvm].home (wired through app._adapter_cfg) lands here as uvm_home.
        self.uvm_home = uvm_home or os.environ.get("UVM_HOME") or None
        self.work = work
        self.lang = lang
        self.default_test = default_test
        self.default_top = default_top

    def is_available(self) -> bool:
        # Both binaries must be present for a usable Questa flow.
        return bool(
            shutil.which(self.vlog) is not None
            and shutil.which(self.vsim) is not None
        )

    # --- UVM include wiring --------------------------------------------
    def _uvm_args(self) -> List[str]:
        """Compile flags to locate a user-supplied UVM lib (Questa form)."""
        if not self.uvm_home:
            return []
        uvm_src = os.path.join(self.uvm_home, "src")
        if not os.path.isdir(uvm_src):
            return []
        return [f"+incdir+{uvm_src}", os.path.join(uvm_src, "uvm_pkg.sv")]

    def _with_uvm_pkg(self, files: List[str]) -> List[str]:
        """Prepend uvm_pkg.sv exactly once (Questa form, +incdir variant)."""
        args = self._uvm_args()
        pkg = args[1] if len(args) == 2 else None
        if pkg and pkg not in files:
            return [pkg] + list(files)
        return list(files)

    # --- compile --------------------------------------------------------
    def compile(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        if not files:
            return ToolResult.failure("no source files to compile")
        worklib = opts.get("work", self.work)
        cmd = [self.vlog, self.lang, "-work", worklib]
        cmd += self._uvm_args()
        # Project-local include dirs (relative paths resolved against the
        # project root). A UVM project such as UART-UVM pulls its components in
        # via `include "foo.sv" inside a package, so the package's own
        # directory must be on the include search path.
        for d in opts.get("incdirs", []) or []:
            root = opts.get("project_root") or ""
            full = d if os.path.isabs(d) else os.path.join(root, d)
            cmd.append(f"+incdir+{full}")
        cmd += list(files)
        stages: List[Dict[str, Any]] = []
        vlib_cmd = ["vlib", worklib]
        started = time.time()
        try:
            # vlib first so the work library exists for vlog -work.
            mk = subprocess.run(
                vlib_cmd, capture_output=True, text=True, timeout=120
            )
            stages.append(stage_log("vlib", vlib_cmd, mk.stdout, mk.stderr,
                                    mk.returncode, started))
            if mk.returncode != 0:
                return ToolResult.failure(
                    "vlib failed", stderr=mk.stderr, stdout=mk.stdout,
                    data={"stages": stages},
                )
            started = time.time()
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            stages.append(stage_log("vlog", cmd, started=started, exit_code=-1,
                                    note="compile timed out"))
            return ToolResult.failure("Questa compile timed out",
                                      data={"stages": stages})
        except FileNotFoundError:
            stages.append(stage_log("vlog", cmd, started=started, exit_code=-1,
                                    note="Questa (vlog/vsim) binary not found"))
            return ToolResult.failure("Questa (vlog/vsim) binary not found",
                                      data={"stages": stages})
        stages.append(stage_log("vlog", cmd, proc.stdout, proc.stderr,
                                proc.returncode, started))
        diags = self._parse(proc.stdout + proc.stderr)
        ok = proc.returncode == 0 and not any(
            d["severity"] == "error" for d in diags
        )
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={"diagnostics": diags, "stages": stages},
            error=None if ok else "compile failed",
        )

    # --- simulate -------------------------------------------------------
    def simulate(self, artifact: str, opts: Dict[str, str]) -> ToolResult:
        top = opts.get("top", self.default_top)
        test = opts.get("test", self.default_test) or "uvm_test_top"
        if not top:
            return ToolResult.failure("no top module specified for vsim")
        do = opts.get("do") or "run -all; quit -f"
        cmd = [
            self.vsim,
            "-c",
            "-do",
            do,
            f"work.{top}",
        ]
        if test:
            cmd.append(f"+UVM_TESTNAME={test}")
        for arg in (opts.get("run_args") or []):
            cmd.append(str(arg))
        started = time.time()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "Questa simulation timed out",
                data={"stages": [stage_log("vsim", cmd, started=started,
                                           exit_code=-1,
                                           note="simulation timed out")]},
            )
        ok = proc.returncode == 0
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "log": proc.stdout,
                "stages": [stage_log("vsim", cmd, proc.stdout, proc.stderr,
                                     proc.returncode, started)],
            },
            error=None if ok else "simulation failed",
        )

    # --- diagnostics ----------------------------------------------------
    def _parse(self, text: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for line in text.splitlines():
            m = _DIAG_RE.match(line)
            if not m:
                continue
            sev = _SEV_MAP.get(m.group("sev").lower(), "error")
            out.append(
                {
                    "severity": sev,
                    "file": m.group("file"),
                    "line": int(m.group("line")),
                    "column": 0,
                    "message": (m.group("msg") or "").strip(),
                }
            )
        return out


REGISTRY.register(ToolKind.SIMULATOR, "questa", QuestaSimulatorAdapter)
