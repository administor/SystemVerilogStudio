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
"""Adapter E2E test for the iverilog UVM-bridge simulator adapter (``ivl_uvm``).

This is the wiring-level regression guard for the exact deliverable the user
asked for: a *modified* iverilog-based compiler that supports a UVM subset,
wired into SystemVerilogStudio as one of its simulation tools, and able to one-click run
a UART UVM-style environment.

The fixture (``uart_uvm_lite``) is a constrained-random UART verification
environment written in the UVM *subset* the bridge understands. The adapter
transpiles it, then compiles + simulates it on the stock iverilog binary. The
run must print ``UVM TEST PASSED``.

Mirrors ``tests/e2e/test_verify_project_e2e.py``: artifacts go under the
fixture's own output dir (not pytest tmp_path, which trips a WorkBuddy path
shim in this sandbox).
"""

from __future__ import annotations

import os
import shutil

import pytest

from svstudio.adapters.sim_ivl_uvm import IvlUvmSimulatorAdapter

_HERE = os.path.dirname(os.path.abspath(__file__))
_LITE = os.path.normpath(os.path.join(
    _HERE, "..", "..", "svstudio", "selftest", "fixtures",
    "uart_uvm_lite", "uart_uvm_lite.sv",
))


@pytest.mark.skipif(
    not IvlUvmSimulatorAdapter().is_available(),
    reason="iverilog/vvp not available on PATH",
)
def test_ivl_uvm_uart_uvm_lite_one_click():
    """Open the UART-UVM-lite project and run it one-click through the bridge
    adapter: transpile -> compile -> simulate -> UVM TEST PASSED."""
    sim = IvlUvmSimulatorAdapter()
    assert sim.is_available()

    out_dir = os.path.join(os.path.dirname(_LITE), "_e2e_out")
    os.makedirs(out_dir, exist_ok=True)
    artifact = os.path.join(out_dir, "uart_uvm.vvp")

    cmp_res = sim.compile([_LITE], {"out": artifact, "workdir": out_dir, "lang": "2012"})
    assert cmp_res.ok, cmp_res.stderr
    assert os.path.exists(artifact), "compiled artifact missing"

    run_res = sim.simulate(artifact, {"cwd": out_dir, "timeout": 120})
    assert run_res.ok, run_res.stderr
    assert run_res.data.get("verdict") == "passed", run_res.data.get("log")


@pytest.mark.skipif(
    not IvlUvmSimulatorAdapter().is_available(),
    reason="iverilog/vvp not available on PATH",
)
def test_ivl_uvm_reports_compile_diagnostics():
    """A design with a real syntax error must surface structured diagnostics
    (not a silent pass)."""
    sim = IvlUvmSimulatorAdapter()
    bad = os.path.join(os.path.dirname(_LITE), "_e2e_out", "bad.sv")
    with open(bad, "w", encoding="utf-8") as fh:
        fh.write("module top; this is not valid sv @@ endmodule\n")
    res = sim.compile([bad], {"workdir": os.path.dirname(bad), "lang": "2012"})
    assert not res.ok
    assert any(d["severity"] == "error" for d in res.data.get("diagnostics", []))
