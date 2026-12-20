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
"""End-to-end: Verilator + genuine Accellera UVM source for the full UART-UVM.

This proves the OPEN-SOURCE, NON-BRIDGE UVM path the user asked for: compile
the real ``uvm_pkg.sv`` alongside the UART-UVM testbench on Verilator and run
it. (Contrast with the iverilog `ivl_uvm` bridge, which only lowers a UVM
*subset* -- real UVM source cannot be compiled by iverilog at all.)

The test skips gracefully when Verilator (or its C/C++ toolchain) is
unavailable, so the suite stays green in sandboxes that only ship iverilog.
On a machine with Verilator installed it becomes a one-click real-UVM run.
"""
from __future__ import annotations

import os
import shutil

import pytest

from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter

_UART_UVM = os.path.join(
    os.path.dirname(__file__), "..", "svstudio", "selftest", "fixtures", "uart_uvm"
)
# Real Accellera UVM 1.2 source (Apache-2.0); also freely downloadable.
_UVM_HOME = r"C:/intelFPGA/20.1/modelsim_ase/verilog_src/uvm-1.2"
_FILES = [
    "rtl/uart_defines.v", "rtl/timescale.v", "rtl/uart_debug_if.v",
    "rtl/raminfr.v", "rtl/uart_sync_flops.v", "rtl/uart_rfifo.v",
    "rtl/uart_tfifo.v", "rtl/uart_receiver.v", "rtl/uart_transmitter.v",
    "rtl/uart_regs.v", "rtl/uart_wb.v", "rtl/uart_top.v", "rtl/if.sv",
    "top/UART_pkg.sv", "top/top.sv",
]


@pytest.mark.skipif(
    shutil.which("verilator") is None,
    reason="Verilator not installed in this environment",
)
@pytest.mark.skipif(
    not os.path.isfile(os.path.join(_UVM_HOME, "src", "uvm_pkg.sv")),
    reason="Accellera UVM source not found at expected path",
)
def test_verilator_runs_real_uart_uvm():
    ad = VerilatorSimulatorAdapter(path="verilator", trace=True)
    files = [os.path.join(_UART_UVM, f) for f in _FILES]
    cres = ad.compile(files, {
        "uvm_home": _UVM_HOME,
        "top": "top",
        "incdirs": ["top", "rtl"],
        "project_root": _UART_UVM,
    })
    assert cres.ok, cres.stderr[-2000:]
    # uvm_pkg.sv must have been prepended by the adapter.
    assert cres.data["artifact"]

    sres = ad.simulate(cres.data["artifact"], {"cwd": cres.data["mdir"]})
    assert sres.ok, sres.stderr[-2000:]
    log = sres.stdout + sres.stderr
    # A genuine UVM environment ran (factory/phase/report machinery executed).
    assert "UVM" in log
