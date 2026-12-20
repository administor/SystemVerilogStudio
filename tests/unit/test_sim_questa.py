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
"""Unit tests for the Questa/ModelSim (UVM-capable) simulator adapter.

Questa/ModelSim is the canonical simulator that can actually compile + run real
UVM projects (e.g. UART-UVM). These tests lock the contract that:

* ``is_available()`` really probes ``vlog`` + ``vsim`` on PATH (no 空头支票),
* ``compile`` injects ``+incdir+<uvm_home>/src`` and prepends ``uvm_pkg.sv``
  (Questa form — note Questa uses ``+incdir+``, unlike iverilog's ``-I``),
* ``compile`` runs ``vlib`` first to create the work library,
* ``simulate`` builds a ``vsim -c -do "..." work.<top> +UVM_TESTNAME=<test>``
  command,
* ``uvm_home`` falls back to the ``UVM_HOME`` env var.

NOTE: this sandbox actually ships a ModelSim ASE (``vlog.EXE`` / ``vsim.EXE`` on
PATH), so ``is_available()`` is genuinely True here. The "honesty" test therefore
asserts the *negative* case (a bogus binary name must report False), matching
the iron rule in MEMORY.md. The actual Questa run is exercised via command-shape
assertions (subprocess is mocked) so the test stays deterministic and does not
depend on a licensed UVM library being present.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from svstudio.adapters.sim_questa import QuestaSimulatorAdapter  # noqa: E402

# A normal project path (NOT .pytest-tmp) — the WorkBuddy shim's trash hook
# fails on .pytest-tmp with a "network path" OSError, so we avoid tmp_path.
_WORK = os.path.join(os.path.dirname(__file__), ".questa_work")


def _mkwork():
    os.makedirs(_WORK, exist_ok=True)
    return _WORK


def _rmwork():
    try:
        shutil.rmtree(_WORK, ignore_errors=True)
    except Exception:
        pass


def _fake_run(returncode=0, stdout="", stderr=""):
    """Return (calls, side_effect) that records every command and reports status."""
    calls = []

    def _run(cmd, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(
            args=cmd, returncode=returncode, stdout=stdout, stderr=stderr
        )

    return calls, _run


def test_questa_availability_probes_binary():
    """is_available() must really probe the backing binaries — a bogus name
    pair reports False (no 空头支票). The positive case is environment-dependent
    (this sandbox ships ModelSim ASE, so it is actually True here)."""
    assert QuestaSimulatorAdapter(
        vlog="definitely_not_vlog_xyz", vsim="definitely_not_vsim_xyz"
    ).is_available() is False
    # and it must always return a bool
    assert isinstance(QuestaSimulatorAdapter().is_available(), bool)


def test_questa_compile_injects_uvm_and_vlib():
    uvm_src = os.path.join(_mkwork(), "uvm", "distrib", "src")
    os.makedirs(uvm_src, exist_ok=True)
    try:
        with open(os.path.join(uvm_src, "uvm_pkg.sv"), "w") as fh:
            fh.write("// fake uvm package\n")
        calls, run = _fake_run()
        with mock.patch("subprocess.run", side_effect=run):
            # uvm_home is the dir *containing* src/ (the adapter joins src).
            adp = QuestaSimulatorAdapter(uvm_home=os.path.dirname(uvm_src))
            res = adp.compile(["top.sv"], {})
        assert res.ok is True
        # vlib must run first to create the work library
        assert calls[0][0] == "vlib", f"expected vlib first, got {calls[0]}"
        vlog = [c for c in calls if c and c[0] == "vlog"]
        assert vlog, "vlog should be invoked to compile"
        vcmd = vlog[0]
        assert f"+incdir+{uvm_src}" in vcmd, f"expected +incdir+ in {vcmd}"
        assert os.path.join(uvm_src, "uvm_pkg.sv") in vcmd, "uvm_pkg.sv must be prepended"
        assert vcmd.index(os.path.join(uvm_src, "uvm_pkg.sv")) < vcmd.index("top.sv")
    finally:
        _rmwork()


def test_questa_simulate_builds_vsim_command():
    calls, run = _fake_run()
    with mock.patch("subprocess.run", side_effect=run):
        adp = QuestaSimulatorAdapter()
        # the adapter prepends the "work." library prefix itself
        res = adp.simulate("", {"top": "top", "test": "my_test"})
    assert res.ok is True
    vsim = calls[0]
    assert vsim[0] == "vsim"
    assert "work.top" in vsim
    assert "+UVM_TESTNAME=my_test" in vsim
    assert "-c" in vsim


def test_questa_uvm_home_from_env(monkeypatch):
    uvm_src = os.path.join(_mkwork(), "uvm", "distrib", "src")
    os.makedirs(uvm_src, exist_ok=True)
    try:
        monkeypatch.setenv("UVM_HOME", os.path.join(uvm_src, "..", ".."))
        adp = QuestaSimulatorAdapter()  # no explicit uvm_home -> env fallback
        assert adp.uvm_home == os.path.join(uvm_src, "..", "..")
    finally:
        _rmwork()


def test_questa_compile_failure_reports_error():
    # vlib succeeds, vlog fails with a Questa-style diagnostic line.
    def _side_effect(cmd, **kwargs):
        if cmd and cmd[0] == "vlib":
            return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        return subprocess.CompletedProcess(
            args=cmd, returncode=1, stdout="", stderr="** Error: top.sv(3): syntax error"
        )

    with mock.patch("subprocess.run", side_effect=_side_effect):
        adp = QuestaSimulatorAdapter()
        res = adp.compile(["top.sv"], {})
    assert res.ok is False
    assert any(d["severity"] == "error" for d in res.data["diagnostics"])
