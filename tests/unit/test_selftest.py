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
"""Self-test: drive a real GitHub-cloned SV project end-to-end through SVStudio.

This mirrors ``python -m svstudio.selftest`` as an automated regression guard.
It exercises the Icarus adapter (real), the automated regression runner, and the
Verilator adapter contract via the faithful CLI emulator. Skipped when no
Icarus Verilog binary is available in the environment.
"""

import shutil

import pytest

pytestmark = pytest.mark.skipif(
    shutil.which("iverilog") is None,
    reason="Icarus Verilog (iverilog) not on PATH; cannot run real self-test",
)


def test_selftest_end_to_end():
    from svstudio.selftest import run_selftest

    r = run_selftest(verbose=False)

    # (1) Real Icarus simulate -> log + VCD
    assert r["iverilog"]["ok"], "iverilog simulate failed"
    assert r["iverilog"]["log_lines"] > 0, "no simulation log produced"
    assert r["iverilog"]["waveform"].endswith(".vcd"), "no VCD waveform produced"
    assert not r["iverilog"]["errors"], "unexpected compile errors"

    # (2) Automated regression -> all pass with waveforms
    assert r["regress"]["total"] >= 1, "no regression tests discovered"
    assert r["regress"]["passed"] == r["regress"]["total"], "regression failures"
    for t in r["regress"]["results"]:
        assert t["waveform"].endswith(".vcd"), f"{t['name']} produced no VCD"

    # (3) Verilator adapter contract via emulator -> compile + run + VCD
    ve = r["verilator_emu"]
    assert ve["compile_ok"], "verilator emulator compile failed"
    assert ve["shim_exists"], "verilator emulator did not write a runnable shim"
    assert ve["sim_ok"], "verilator emulator simulate failed"
    assert ve["waveform"].endswith(".vcd"), "verilator emulator produced no VCD"
