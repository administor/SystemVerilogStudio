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
"""End-to-end acceptance test: run an open-source-style verification project.

This is the regression guard for the exact gap behind 'why didn't we notice
UVM was missing' — we had only ever tested the *config plumbing* (uvm_home
injection) and the *unit* compile path, never a real 'open folder -> compile
-> simulate -> pass' run of a verification project.

The fixture under test (``svstudio/selftest/fixtures/sv_verify_counter``) is
an iverilog-runnable, class-based SystemVerilog verification environment with
full run scripts. It stands in for a full UVM project, which iverilog cannot
compile (Accellera UVM 1.2 fails to parse under Icarus). See that fixture's
README for the UVM-capable-simulator story.
"""
import os

import pytest

from svstudio.adapters.sim_iverilog import IverilogSimulatorAdapter

_HERE = os.path.dirname(os.path.abspath(__file__))
_FIXTURE = os.path.normpath(os.path.join(
    _HERE, "..", "..", "svstudio", "selftest", "fixtures", "sv_verify_counter"))


def _project_files():
    return [
        os.path.join(_FIXTURE, "tb", "tb_pkg.sv"),
        os.path.join(_FIXTURE, "rtl", "counter.sv"),
        os.path.join(_FIXTURE, "tb", "top.sv"),
    ]


@pytest.mark.skipif(
    not IverilogSimulatorAdapter().is_available(),
    reason="iverilog/vvp not available on PATH",
)
def test_sv_verify_counter_e2e():
    """Open the open-source-style verification project and run it end-to-end
    through the iverilog adapter: compile -> simulate -> VCD -> PASS.

    Uses the fixture's own ``sim/`` directory for artifacts (cleaned up
    afterwards) instead of pytest tmp_path, which trips a WorkBuddy path
    shim (GetShortPathNameW) in this sandbox.
    """
    sim = IverilogSimulatorAdapter()
    assert sim.is_available()

    sim_dir = os.path.join(_FIXTURE, "sim")
    artifact = os.path.join(sim_dir, "e2e_sim.vvp")
    try:
        cmp_res = sim.compile(_project_files(), {"out": artifact, "lang": "2012"})
        assert cmp_res.ok, cmp_res.stderr
        assert os.path.exists(artifact), "compiled artifact missing"

        run_res = sim.simulate(artifact, {"cwd": sim_dir})
        assert run_res.ok, run_res.stderr

        wav = run_res.data.get("waveform")
        assert wav and os.path.exists(wav), "no VCD waveform produced"
        assert "VERIFICATION PASSED" in run_res.stdout, run_res.stdout
    finally:
        for p in (artifact, os.path.join(sim_dir, "wave.vcd")):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
