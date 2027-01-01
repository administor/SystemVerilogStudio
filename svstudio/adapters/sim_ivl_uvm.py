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
"""Icarus Verilog + UVM-bridge simulator adapter (GPL-2.0).

This adapter is the concrete "modified compiler" the project asked for: it runs
the ``uvm_bridge`` source-to-source transpiler (see
``svstudio/tools/uvm_bridge/uvm_bridge.py``) on the input, then invokes
Icarus Verilog (iverilog, GPL-2.0) as an *independent subprocess* -- never
linked or inlined -- to compile and simulate the lowered SystemVerilog.

What the bridge buys us
-----------------------
iverilog 12 cannot host Accellera UVM (no class hierarchies / polymorphism /
constraint solver). The bridge lowers a UVM *subset* (sequence items with
``rand`` + ``constraint``, ``randomize()`` / ``randomize() with``, ``uvm_info``
/ ``uvm_error`` reporting, driver/scoreboard-style methodology) into
iverilog-legal SV via a rejection-sampling constraint solver. The result runs
on the stock, unmodified iverilog binary -- so we "support UVM" without
forking iverilog's C++ core.

iverilog flow (after transpilation)::
    iverilog -g2012 -o <artifact.vvp> <transpiled.sv>   # compile
    vvp <artifact.vvp>                                  # run -> UVM log

Diagnostics are surfaced through the same structured ``diagnostics`` shape as
the plain iverilog adapter so the IDE can jump to ``file:line``.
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
from ..tools.uvm_bridge.uvm_bridge import transpile

# iverilog reports diagnostics in the same two shapes as the plain adapter.
_DIAG_RE = re.compile(
    r"^(?P<file>.+):(?P<line>\d+):\s*"
    r"(?:(?P<sev>error|warning|fatal)(?::|\s)\s*)?(?P<msg>.*)$"
)
_SYNTAX_HARD = re.compile(r"\b(syntax error|fatal|unknown)\b", re.IGNORECASE)
_SEV_MAP = {"error": "error", "warning": "warning", "fatal": "error"}


class IvlUvmSimulatorAdapter(SimulatorAdapter):
    name = "ivl_uvm"
    display_name = "Icarus Verilog (UVM-bridge)"

    def __init__(
        self,
        path: str = "iverilog",
        vvp: str = "vvp",
        lang: str = "2012",
        seed: int = 99,
        transpile: bool = True,
        trace: bool = True,
    ) -> None:
        self.path = path
        self.vvp = vvp
        self.lang = lang
        self.seed = seed
        # The whole point of this adapter: lower UVM-subset input before
        # handing it to iverilog. Kept as a flag so callers can bypass the
        # bridge for already-legal SV.
        self.do_transpile = transpile
        self.trace = trace

    def is_available(self) -> bool:
        return (
            shutil.which(self.path) is not None or os.path.isfile(self.path)
        ) and (shutil.which(self.vvp) is not None or os.path.isfile(self.vvp))

    # --- transpile ------------------------------------------------------
    def _transpiled(self, files: List[str], workdir: str) -> List[str]:
        """Transpile every input file; return the list of lowered .sv paths.

        Each input is lowered independently. The bridge injects its RNG runtime
        per file, which is harmless when only one file is compiled; for
        multi-file projects the caller is expected to pass a single concatenated
        source or a self-contained top, so duplicate-runtime is avoided.
        """
        out_paths: List[str] = []
        for idx, fpath in enumerate(files):
            with open(fpath, encoding="utf-8") as fh:
                src = fh.read()
            lowered = transpile(src, seed=self.seed)
            outp = os.path.join(workdir, f"_uvm_bridge_{idx}.sv")
            with open(outp, "w", encoding="utf-8") as fh:
                fh.write(lowered)
            out_paths.append(outp)
        return out_paths

    # --- compile --------------------------------------------------------
    def compile(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        if not files:
            return ToolResult.failure("no source files to compile")
        workdir = opts.get("workdir") or tempfile.mkdtemp(
            prefix="svstudio_ivl_uvm_"
        )
        out = opts.get("out") or os.path.join(workdir, "uart_uvm.vvp")

        if self.do_transpile:
            try:
                compile_files = self._transpiled(files, workdir)
            except Exception as exc:  # transpiler bug must not look like a pass
                return ToolResult.failure(f"uvm_bridge transpile failed: {exc}")
        else:
            compile_files = list(files)

        cmd = [self.path, f"-g{opts.get('lang', self.lang)}", "-o", out]
        cmd += compile_files
        started = time.time()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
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
                "workdir": workdir,
                "stages": [stage_log("compile", cmd, proc.stdout, proc.stderr,
                                     proc.returncode, started)],
            },
            error=None if ok else "compile failed",
        )

    # --- simulate -------------------------------------------------------
    def simulate(self, artifact: str, opts: Dict[str, str]) -> ToolResult:
        if not artifact or not os.path.exists(artifact):
            return ToolResult.failure("no simulation artifact (compile first)")
        cwd = opts.get("cwd") or os.path.dirname(artifact) or "."
        # A free-running clock without a $finish in the testbench would make
        # vvp run forever; cap it so a one-click run can never hang the IDE.
        timeout = int(opts.get("timeout", "120"))
        run_cmd = [self.vvp, artifact] + [str(a) for a in (opts.get("run_args") or [])]
        started = time.time()
        try:
            proc = subprocess.run(
                run_cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=cwd,
            )
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "simulation timed out (no $finish? testbench may be hanging)",
                data={"stages": [stage_log("simulate", run_cmd, started=started,
                                           exit_code=-1, cwd=cwd,
                                           note=f"timed out after {timeout}s")]},
            )
        ok = proc.returncode == 0
        # Surface a clear pass/fail verdict if the testbench printed one.
        log = proc.stdout
        verdict = None
        for line in log.splitlines():
            if "UVM TEST PASSED" in line:
                verdict = "passed"
                break
            if "UVM TEST FAILED" in line:
                verdict = "failed"
                break
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "log": log,
                "verdict": verdict,
                "stages": [stage_log("simulate", run_cmd, proc.stdout, proc.stderr,
                                     proc.returncode, started, cwd=cwd)],
            },
            error=None if ok else "simulation failed",
        )

    # --- diagnostics ----------------------------------------------------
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


REGISTRY.register(ToolKind.SIMULATOR, "ivl_uvm", IvlUvmSimulatorAdapter)
