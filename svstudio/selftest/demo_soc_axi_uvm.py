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
"""Demonstrate the gopro AXI4 Interconnect UVM (SOC fabric) testbench through
the real SVStudio orchestration -- the exact code path the GUI's ``Simulate``
button uses.

This is a *third-party open-source SOC UVM project* (gopro/AXI4-Interconnect,
MIT). Per the task constraints we do **NOT** modify any project source file:
only :file:`build_verilator.sh` (a wrapper) and this descriptor/demo are added.
Making the project's constrained-random UVM tests pass requires Verilator's
``randomize() with {constraint}`` solver, which shells out to **z3**. We add a
Cygwin-ABI z3 binary to the toolchain (``z3_build/``) -- the lightest possible
"modify Verilator / add toolchain" fix -- instead of recompiling Verilator.

The GUI ``Simulate`` entry point is ``StudioApp.suite().simulate(files, opts)``,
which (per ``svstudio/suite.py``) ALWAYS compiles then runs. To avoid compiling
the heavy UVM tree three times, this script compiles ONCE via the active
Verilator adapter and then runs each of the project's three named UVM tests
(``base_test`` / ``backpressure_test`` / ``qos_fairness_test``) through the same
adapter's ``simulate(artifact, opts)`` -- the identical backend the GUI would
drive, just amortised over one compile.

A UVM test is judged PASS when its log reports ``UVM_ERROR: 0`` and
``UVM_FATAL: 0`` and the simulator exits 0.

Run (from the SystemVerilogStudio repo root):
    python svstudio/selftest/demo_soc_axi_uvm.py
"""
from __future__ import annotations

import json
import os
import sys

from svstudio.app import StudioApp

_HERE = os.path.dirname(os.path.abspath(__file__))
_SOC = os.path.join(_HERE, "fixtures", "soc_axi_uvm")
_DESC = os.path.join(_SOC, ".svproject.verilator.json")

# The Cygwin-built z3 binary that Verilator's constrained-random solver calls.
# Override with Z3_BIN_DIR if your build lives elsewhere.
_Z3_DIR = os.environ.get(
    "Z3_BIN_DIR",
    os.path.normpath(
        os.path.join(_HERE, "..", "..", "..", "z3_build", "z3src", "build")
    ),
)

# The three named UVM tests the open-source project ships.
UVM_TESTS = ["base_test", "backpressure_test", "qos_fairness_test"]


def _uvm_passed(log: str) -> bool:
    """A UVM test passes iff no errors/fatals are reported and it reached $finish."""
    if "UVM_ERROR:   0" not in log and "UVM_ERROR: 0" not in log:
        return False
    if "UVM_FATAL:   0" not in log and "UVM_FATAL: 0" not in log:
        return False
    # UVM prints the summary only after run_phase completes; absence means it
    # never booted (e.g. missing +UVM_TESTNAME or a solver hang).
    return ("UVM_REPORT_SUMMARY" in log) or ("--- UVM Report Summary" in log)


def main() -> int:
    # Make the z3 toolchain visible to Verilator's solver subprocess. The
    # Verilator adapter already prepends the Cygwin bin dir (for cygwin1.dll);
    # we only need to add z3's own directory here.
    os.environ["PATH"] = _Z3_DIR + os.pathsep + os.environ.get("PATH", "")
    if not os.path.isfile(os.path.join(_Z3_DIR, "z3.exe")) and \
       not os.path.isfile(os.path.join(_Z3_DIR, "z3")):
        print(f"[WARN] z3 binary not found in {_Z3_DIR}; "
              f"constrained-random tests will fail to solve constraints.")

    with open(_DESC, "r", encoding="utf-8") as fh:
        desc = json.load(fh)

    # The exact source set the IDE would compile for this project.
    files = [os.path.join(_SOC, f) for f in desc["filelist"]]

    # sim_params are forwarded verbatim to the Verilator adapter as `opts`.
    opts = dict(desc.get("sim_params", {}))
    opts["project_root"] = _SOC        # resolve relative uvm_home/incdirs
    opts["cwd"] = _SOC                 # run the artifact here
    opts["timeout"] = 7200

    app = StudioApp().configure().register_adapters().build_suite()
    app.suite().select_simulator(desc.get("simulator", "verilator"))

    # Pinned simulator adapter: compile once, then run each UVM test.
    sim = app.suite()._pick_simulator()
    if sim is None or not sim.is_available():
        print("[SVStudio] Verilator adapter unavailable")
        return 3

    print("[SVStudio] compiling SOC AXI UVM (one time) via Verilator adapter ...")
    compiled = sim.compile(files, opts)
    if not compiled.ok:
        log = (compiled.stdout or "") + (compiled.stderr or "")
        print(log[-6000:] if len(log) > 6000 else log)
        print("[SVStudio] compile FAILED:", compiled.error)
        return 3
    artifact = compiled.data.get("artifact", "")
    print(f"[SVStudio] compiled -> {artifact}")

    overall_ok = True
    for test in UVM_TESTS:
        run_opts = dict(opts)
        run_opts["uvm_test"] = test
        print(f"\n[SVStudio] running UVM test: {test} ...")
        res = sim.simulate(artifact, run_opts)
        log = (res.stdout or "") + (res.stderr or "")
        print(log[-4000:] if len(log) > 4000 else log)
        if not res.ok:
            print(f"[SVStudio] {test}: simulator exit={res.exit_code} ({res.error})")
            overall_ok = False
            continue
        ok = _uvm_passed(log)
        print(f"[SVStudio] {test}: {'PASSED' if ok else 'FAILED'}")
        overall_ok = overall_ok and ok

    print(f"\n[SVStudio] VERDICT: {'PASSED' if overall_ok else 'FAILED'} "
          f"({len(UVM_TESTS)} UVM tests)")
    return 0 if overall_ok else 3


if __name__ == "__main__":
    sys.exit(main())
