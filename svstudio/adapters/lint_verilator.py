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
"""Verilator lint adapter (LGPL-3.0).

Verilator is invoked ONLY as an independent subprocess -- never linked or
inlined (ROADMAP §6.3). ``verilator --lint-only`` performs a full lint pass
without generating a simulation binary. The faithful self-test emulator
(``svstudio/selftest/verilator_emu.py``) stands in for the binary so the
contract is exercisable without a real Verilator install (it delegates to
Icarus Verilog for the actual check).

Verilator diagnostic lines look like::

    %Error: top.sv:12:9: Syntax error in '...'
    %Warning-UNUSED: top.sv:5:0: Signal is not used

We parse these into structured ``diagnostics`` so the IDE can jump to the
offending ``file:line``.
"""

from __future__ import annotations

import subprocess
from typing import Any, Dict, List

from .base import LinterAdapter, ToolKind, ToolResult, REGISTRY
from .verilator_runtime import VerilatorRuntimeMixin


class VerilatorLinterAdapter(VerilatorRuntimeMixin, LinterAdapter):
    name = "verilator"
    display_name = "Verilator (lint)"

    def __init__(self, path: str = "verilator", wall: bool = True) -> None:
        self.path = path
        self.wall = wall

    def is_available(self) -> bool:
        # Same binary as the simulator adapter, so the same probe: previously
        # this one reported "missing" for a Cygwin Verilator that the simulator
        # happily used.
        return self._is_verilator_available()

    def lint(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        if not files:
            return ToolResult.failure("no source files to lint")
        cmd = self._cmd(self._resolve_binary(), "--lint-only")
        if self.wall:
            cmd.append("--Wall")
        top = opts.get("top")
        if top:
            cmd += ["--top-module", top]
        # A Cygwin-built Verilator only understands POSIX paths; handing it
        # "C:\src\top.sv" makes it look for a *relative* file and report a
        # missing-file error that reads like a project problem. A native
        # Windows build needs the opposite, hence _host_to_tool.
        cmd += [self._host_to_tool(f) for f in files]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=300,
                env=self._verilator_env(cmd),
            )
        except subprocess.TimeoutExpired:
            return ToolResult.failure("verilator lint timed out")
        except FileNotFoundError:
            return ToolResult.failure("verilator binary not found")
        diags = self._parse(proc.stderr)
        ok = proc.returncode == 0 and not any(
            d["severity"] == "error" for d in diags
        )
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={"diagnostics": diags},
            error=None if ok else "lint found issues",
        )

    def _parse(self, stderr: str) -> List[Dict[str, Any]]:
        """Verilator diagnostics -> structured list (shared with the simulator)."""
        return self._parse_diagnostics(stderr)


REGISTRY.register(ToolKind.LINTER, "verilator", VerilatorLinterAdapter)
