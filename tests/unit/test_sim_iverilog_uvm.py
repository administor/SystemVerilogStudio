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
"""Unit tests for iverilog adapter UVM-library injection.

iverilog does NOT bundle UVM; the IDE must let the user point at a UVM
distribution. These tests lock the contract that ``uvm_home`` (from
tools.toml ``[simulator.iverilog] uvm_home`` or the ``UVM_HOME`` env var)
causes the adapter to inject ``-I<uvm_home>/src`` and prepend ``uvm_pkg.sv``
automatically — and that a missing/invalid path degrades gracefully.

We avoid pytest's ``tmp_path`` fixture on purpose: the WorkBuddy shim's trash
hook raises a "network path" OSError when tearing down ``.pytest-tmp``. Temp
dirs here live under a normal project path and are removed in ``finally``.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

# Ensure the repo root is importable (the package lives under svstudio/).
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from svstudio.adapters.sim_iverilog import IverilogSimulatorAdapter  # noqa: E402

# Normal project path (NOT .pytest-tmp) to dodge the shim teardown OSError.
_WORK = os.path.join(os.path.dirname(__file__), ".iverilog_uvm_work")


def _mkwork():
    d = Path(_WORK)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _rmwork():
    try:
        shutil.rmtree(_WORK, ignore_errors=True)
    except Exception:
        pass


def _fake_proc(returncode=0, stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stderr=stderr)


def test_no_uvm_home_means_no_include_flag(monkeypatch):
    monkeypatch.delenv("UVM_HOME", raising=False)
    cap = {}
    with mock.patch("subprocess.run", side_effect=lambda *a, **k: (_fake_proc(), cap.update({"cmd": a[0]}))[0]):
        adp = IverilogSimulatorAdapter(uvm_home=None)
        res = adp.compile(["tb.sv"], {})
    assert res.ok is True
    cmd = cap["cmd"]
    assert not any(c.startswith("-I") for c in cmd), f"unexpected -I in {cmd}"
    assert "uvm_pkg.sv" not in " ".join(cmd)


def test_uvm_home_injects_include_and_pkg(monkeypatch):
    monkeypatch.delenv("UVM_HOME", raising=False)
    work = _mkwork()
    try:
        uvm_src = work / "uvm" / "distrib" / "src"
        uvm_src.mkdir(parents=True, exist_ok=True)
        (uvm_src / "uvm_pkg.sv").write_text("// fake uvm package\n")
        cap = {}
        with mock.patch("subprocess.run", side_effect=lambda *a, **k: (_fake_proc(), cap.update({"cmd": a[0]}))[0]):
            adp = IverilogSimulatorAdapter(uvm_home=str(uvm_src.parent))
            res = adp.compile(["tb.sv"], {})
        assert res.ok is True
        cmd = cap["cmd"]
        expected_inc = f"-I{uvm_src}"
        assert expected_inc in cmd, f"expected {expected_inc} in {cmd}"
        # uvm_pkg.sv must appear (prepended) exactly once
        pkg_path = str(uvm_src / "uvm_pkg.sv")
        assert cmd.count(pkg_path) == 1, f"uvm_pkg.sv should appear once in {cmd}"
        assert cmd.index(pkg_path) < cmd.index("tb.sv"), "uvm_pkg.sv must be prepended"
    finally:
        _rmwork()


def test_uvm_home_avoids_double_inclusion(monkeypatch):
    monkeypatch.delenv("UVM_HOME", raising=False)
    work = _mkwork()
    try:
        uvm_src = work / "uvm" / "distrib" / "src"
        uvm_src.mkdir(parents=True, exist_ok=True)
        pkg = uvm_src / "uvm_pkg.sv"
        pkg.write_text("// fake uvm package\n")
        cap = {}
        with mock.patch("subprocess.run", side_effect=lambda *a, **k: (_fake_proc(), cap.update({"cmd": a[0]}))[0]):
            adp = IverilogSimulatorAdapter(uvm_home=str(uvm_src.parent))
            # caller already lists uvm_pkg.sv
            res = adp.compile([str(pkg), "tb.sv"], {})
        assert res.ok is True
        cmd = cap["cmd"]
        assert cmd.count(str(pkg)) == 1, f"uvm_pkg.sv doubled in {cmd}"
    finally:
        _rmwork()


def test_uvm_home_missing_src_degrades_gracefully(monkeypatch):
    monkeypatch.delenv("UVM_HOME", raising=False)
    work = _mkwork()
    try:
        # uvm_home set but has no src/ subdir
        bogus = work / "no_such_uvm"
        bogus.mkdir(parents=True)
        cap = {}
        with mock.patch("subprocess.run", side_effect=lambda *a, **k: (_fake_proc(), cap.update({"cmd": a[0]}))[0]):
            adp = IverilogSimulatorAdapter(uvm_home=str(bogus))
            res = adp.compile(["tb.sv"], {})
        assert res.ok is True
        cmd = cap["cmd"]
        assert not any(c.startswith("-I") for c in cmd), f"should not inject -I for missing src: {cmd}"
    finally:
        _rmwork()


def test_uvm_home_from_env_var(monkeypatch):
    work = _mkwork()
    try:
        uvm_src = work / "uvm" / "distrib" / "src"
        uvm_src.mkdir(parents=True, exist_ok=True)
        (uvm_src / "uvm_pkg.sv").write_text("// fake\n")
        monkeypatch.setenv("UVM_HOME", str(uvm_src.parent))
        cap = {}
        with mock.patch("subprocess.run", side_effect=lambda *a, **k: (_fake_proc(), cap.update({"cmd": a[0]}))[0]):
            adp = IverilogSimulatorAdapter()  # no explicit uvm_home -> falls back to env
            res = adp.compile(["tb.sv"], {})
        assert res.ok is True
        assert f"-I{uvm_src}" in cap["cmd"]
    finally:
        _rmwork()
