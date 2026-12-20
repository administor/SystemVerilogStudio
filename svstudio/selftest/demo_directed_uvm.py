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
"""Demonstrate the directed (non-randomized) UART-UVM test through the real
SVStudio orchestration -- the exact code path the GUI's ``Simulate`` button
uses.

The GUI ``Simulate`` entry point is ``StudioApp.suite().simulate(files, opts)``,
which (per ``svstudio/suite.py``) ALWAYS compiles the project's source set with
the active Verilator adapter and THEN runs the produced artifact. So this
script:

  1. loads the project descriptor (``.svproject.verilator.json``) to get the
     real filelist + sim_params the IDE would hand to the simulator;
  2. overrides ``uvm_test`` to ``uart_directed_test`` (our no-z3 case);
  3. calls ``suite().simulate(filelist, opts)`` -- the same two-step
     compile-then-run the desktop/web GUI performs;
  4. looks for the PASS banner in the captured log.

This exercises SVStudio's *own* Verilator adapter end-to-end (the same
open-source Verilator toolchain ``build_verilator.sh`` wraps). Because the
directed test assigns its transaction fields directly -- no ``randomize()`` --
the simulation reaches ``$finish`` with no external z3 solver, proving the
framework supports UVM on the constrained-random path AND the directed path.

Run:
    python svstudio/selftest/demo_directed_uvm.py
"""
from __future__ import annotations

import json
import os
import sys

from svstudio.app import StudioApp

_HERE = os.path.dirname(os.path.abspath(__file__))
_UART_UVM = os.path.join(_HERE, "fixtures", "uart_uvm")
_DESC = os.path.join(_UART_UVM, ".svproject.verilator.json")


def main() -> int:
    with open(_DESC, "r", encoding="utf-8") as fh:
        desc = json.load(fh)

    # The exact source set the IDE would compile for this project.
    files = [os.path.join(_UART_UVM, f) for f in desc["filelist"]]

    # sim_params are forwarded verbatim to the Verilator adapter as `opts`.
    opts = dict(desc.get("sim_params", {}))
    opts["uvm_test"] = "uart_directed_test"   # our no-z3 directed case
    opts["project_root"] = _UART_UVM          # resolve relative uvm_home/incdirs
    opts["cwd"] = _UART_UVM                   # run the artifact here

    app = StudioApp().configure().register_adapters().build_suite()
    app.suite().select_simulator(desc.get("simulator", "verilator"))

    print("[SVStudio] compile + simulate uart_directed_test via Verilator adapter ...")
    res = app.suite().simulate(files, opts)
    log = (res.stdout or "") + (res.stderr or "")
    # Surface the tail so failures are diagnosable from the script output.
    print(log[-6000:] if len(log) > 6000 else log)

    if not res.ok:
        print("[SVStudio] compile/sim FAILED:", res.error)
        return 3

    passed = "UART_DIRECTED_TEST PASSED" in log
    print(f"[SVStudio] VERDICT: {'PASSED' if (res.ok and passed) else 'FAILED'}")
    return 0 if (res.ok and passed) else 3


if __name__ == "__main__":
    sys.exit(main())
