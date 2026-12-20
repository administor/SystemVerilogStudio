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
"""Headless one-click UVM simulation on Verilator (the open-source path).

Run this on a machine that has Verilator + a C/C++ toolchain installed:

    python svstudio/selftest/run_verilator_uvm.py

It loads the UART-UVM project's Verilator descriptor, selects the ``verilator``
simulator component inside the real SVStudio ``StudioApp`` orchestration,
compiles the genuine Accellera ``uvm_pkg.sv`` alongside the testbench, and runs
the simulation -- a real UVM environment executing on an open-source simulator
(no bridge, no commercial license).

Prerequisites (Debian/Ubuntu):  apt install verilator gcc g++ make
Prerequisites (macOS):          brew install verilator
On Windows: install Verilator inside MSYS2 / WSL, with a C++ toolchain.
"""
from __future__ import annotations

import os
import sys

from svstudio.adapters.base import REGISTRY, ToolKind
from svstudio.app import StudioApp
from svstudio.project_config import ProjectConfig
from svstudio.selftest import _uvm_verdict

_HERE = os.path.dirname(os.path.abspath(__file__))
_UART_UVM = os.path.join(_HERE, "fixtures", "uart_uvm")
_DESC = os.path.join(_UART_UVM, ".svproject.verilator.json")


def main() -> int:
    cfg = ProjectConfig.load_file(_DESC)
    cfg.root = _UART_UVM

    app = StudioApp().configure().register_adapters().build_suite()
    app.suite().select_simulator(cfg.simulator)

    # Explicitly verify the *verilator* backend itself (not a silent fallback
    # to iverilog, which cannot compile the UVM source).
    sim = REGISTRY.create(ToolKind.SIMULATOR, cfg.simulator)
    if not sim.is_available():
        print("Verilator (the 'verilator' simulator) is not available on this machine.")
        print("This open-source UVM path needs Verilator + a C/C++ toolchain.")
        print("Install them, then re-run:")
        print("  Debian/Ubuntu: apt install verilator gcc g++ make")
        print("  macOS:         brew install verilator")
        print("Also ensure the UVM source exists at the `uvm_home` in")
        print(f"  {cfg.sim_params.get('uvm_home')!r} (or edit the descriptor).")
        return 1

    files = [os.path.normpath(os.path.join(cfg.root, rel)) for rel in cfg.filelist]
    opts = dict(cfg.sim_params)
    opts["project_root"] = cfg.root

    print(f"[SVStudio] compiling UART-UVM with Verilator ({cfg.sim_params.get('uvm_home')}) ...")
    cres = app.suite().compile(files, opts)
    if not cres.ok:
        print("COMPILE FAILED (exit %s)" % cres.exit_code)
        print(cres.stderr)
        return 2

    print("[SVStudio] simulating ...")
    sim_opts = {"cwd": cres.data["mdir"]}
    # ``uart_directed_test`` by default: it drives the DUT with fixed stimulus,
    # so it needs no SMT solver. The constrained-random ``uart_test_base``
    # requires an external z3 on Verilator and hangs silently without one.
    uvm_test = os.environ.get("SVSTUDIO_SELFTEST_UVM_TEST") or opts.get("uvm_test")
    if uvm_test:
        sim_opts["uvm_test"] = uvm_test
    if opts.get("sim_timeout"):
        sim_opts["timeout"] = opts["sim_timeout"]
    sres = app.suite().simulate(cres.data["artifact"], sim_opts)
    log = (sres.stdout or "") + (sres.stderr or "")
    print(log)
    # The verdict is the UVM report summary's error/fatal tally -- shared with
    # the self-test harness so both agree. A clean exit code alone is not a
    # pass: UVM reports failures through the summary, not through $exit status.
    ok, why = _uvm_verdict(log, bool(sres.ok))
    print(f"[SVStudio] VERDICT: {'PASSED' if ok else 'FAILED'} ({why})")
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
