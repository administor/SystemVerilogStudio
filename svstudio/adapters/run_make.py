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
"""Project Makefile runner adapter (one-click for downloaded verification IP).

Open-source SystemVerilog / UVM verification projects almost always ship their
*own* build+run flow as a ``Makefile`` (or ``sim.py``) — e.g. the **UART-UVM**
suite uses ``make sv_cmp`` / ``make run_test`` driving Questa's ``vlog``/``vsim``.
Rather than re-encoding every project's flow inside the IDE, this adapter runs
the project's native ``make`` target directly. That makes "open folder -> click
Run" actually execute *the project's* verification flow — the most robust path
for "run an open-source verification project".

It also exports ``UVM_HOME`` (from ``tools.toml [uvm].home`` / ``[simulator.make].
uvm_home`` / the ``UVM_HOME`` env var) so the project's Makefile can resolve
``import uvm_pkg::*`` without manual edits.

License rule (ROADMAP §6.3): the project's own Makefile invokes the simulator as
an independent subprocess; this adapter only shells out to ``make``. No EDA tool
is linked or inlined.

Flow::

    # compile
    UVM_HOME=<uvm_home> make <compile_target>     # e.g. "sv_cmp" / "all"
    # simulate
    UVM_HOME=<uvm_home> make <sim_target>         # e.g. "run_test" / "sim"

The adapter conforms to the frozen ``SimulatorAdapter`` contract
(``compile`` / ``simulate``) so the IDE's existing ``/api/compile`` and
``/api/simulate`` routes drive it unchanged — that is the "one click".
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

from .base import SimulatorAdapter, ToolKind, ToolResult, REGISTRY, stage_log


class MakeRunnerAdapter(SimulatorAdapter):
    name = "make"
    display_name = "Project Makefile Runner"

    def __init__(
        self,
        make_cmd: str = "make",
        compile_target: str = "all",
        sim_target: str = "sim",
        uvm_home: Optional[str] = None,
        cwd: Optional[str] = None,
        timeout: int = 900,
    ) -> None:
        self.make_cmd = make_cmd
        self.compile_target = compile_target
        self.sim_target = sim_target
        # UVM library home: explicit cfg > UVM_HOME env. Exported so the
        # project's Makefile resolves import uvm_pkg::*.
        self.uvm_home = uvm_home or os.environ.get("UVM_HOME") or None
        # Directory holding the Makefile, relative to the project root or
        # absolute. None => project root (injected by the webapp as
        # opts["project_root"]).
        self.cwd = cwd
        self.timeout = timeout

    def is_available(self) -> bool:
        exe = self.make_cmd.split()[0]
        return shutil.which(exe) is not None or os.path.isfile(exe)

    # --- helpers --------------------------------------------------------
    def _env(self) -> Dict[str, str]:
        env = dict(os.environ)
        if self.uvm_home:
            env["UVM_HOME"] = self.uvm_home
        return env

    def _effective_cwd(self, opts: Dict[str, str]) -> str:
        cwd = self.cwd or opts.get("project_root") or "."
        if not os.path.isabs(cwd):
            root = opts.get("project_root")
            if root:
                cwd = os.path.join(root, cwd)
        return cwd

    def _run(self, target: str, opts: Dict[str, str]) -> ToolResult:
        cwd = self._effective_cwd(opts)
        cmd = self.make_cmd.split() + [target]
        started = time.time()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                cwd=cwd,
                env=self._env(),
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                f"make {target} timed out",
                data={"stages": [stage_log(target, cmd, started=started, cwd=cwd,
                                           exit_code=-1,
                                           note=f"timed out after {self.timeout}s")]},
            )
        except FileNotFoundError:
            return ToolResult.failure(
                f"make command not found: {self.make_cmd}",
                data={"stages": [stage_log(target, cmd, started=started, cwd=cwd,
                                           exit_code=-1,
                                           note=f"command not found: {self.make_cmd}")]},
            )
        ok = proc.returncode == 0
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "log": proc.stdout + proc.stderr,
                "cwd": cwd,
                "target": target,
                "stages": [stage_log(target, cmd, proc.stdout, proc.stderr,
                                     proc.returncode, started, cwd=cwd)],
            },
            error=None if ok else f"make {target} failed",
        )

    # --- SimulatorAdapter contract -------------------------------------
    def compile(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        return self._run(opts.get("compile_target") or self.compile_target, opts)

    def simulate(self, artifact: str, opts: Dict[str, str]) -> ToolResult:
        return self._run(opts.get("sim_target") or self.sim_target, opts)


REGISTRY.register(ToolKind.SIMULATOR, "make", MakeRunnerAdapter)
