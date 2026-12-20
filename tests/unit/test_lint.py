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
"""Lint adapter tests.

Covers the three LinterAdapter implementations:
* IverilogLinterAdapter  -> real iverilog lint-lite (works in this sandbox)
* VerilatorLinterAdapter -> via the faithful verilator_emu substitute
* suite.lint             -> first-available fallback (verible/verilator absent
                            here, so it resolves to iverilog)
"""

import os
import shutil
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.adapters.base import REGISTRY, ToolKind
from svstudio.adapters.lint_iverilog import IverilogLinterAdapter
from svstudio.adapters.lint_verilator import VerilatorLinterAdapter
from svstudio.suite import SVStudio


def _write(root, name, content):
    p = os.path.join(root, name)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(content)
    return p


GOOD = "module good; endmodule\n"
BROKEN = "module broken(\n  assign x = ;\nendmodule\n"

EMU = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "svstudio", "selftest", "verilator_emu.py")
)


# --- registration ---------------------------------------------------------
def test_linter_adapters_registered():
    for name in ("iverilog", "verilator", "verible"):
        assert REGISTRY.names(ToolKind.LINTER) is not None
        assert name in REGISTRY.names(ToolKind.LINTER)


# --- iverilog (real, available in sandbox) --------------------------------
def test_iverilog_lint_clean():
    if not IverilogLinterAdapter().is_available():
        pytest.skip("iverilog not installed")
    with tempfile.TemporaryDirectory() as d:
        f = _write(d, "good.sv", GOOD)
        r = IverilogLinterAdapter().lint([f], {})
        assert r.ok is True
        assert r.data["diagnostics"] == []


def test_iverilog_lint_reports_error():
    if not IverilogLinterAdapter().is_available():
        pytest.skip("iverilog not installed")
    with tempfile.TemporaryDirectory() as d:
        f = _write(d, "broken.sv", BROKEN)
        r = IverilogLinterAdapter().lint([f], {})
        assert r.ok is False
        diags = r.data["diagnostics"]
        assert any(dg["severity"] == "error" for dg in diags)
        dg = next(x for x in diags if x["severity"] == "error")
        # Windows-path-safe parse: line captured even on C:\... paths
        assert dg["line"] == 2
        assert dg["file"].endswith("broken.sv")


# --- verilator via emulator substitute ------------------------------------
def test_verilator_lint_via_emulator():
    if not os.path.isfile(EMU):
        pytest.skip("verilator_emu not found")
    if shutil.which("iverilog") is None:
        pytest.skip("verilator_emu delegates to iverilog, which is not installed")
    with tempfile.TemporaryDirectory() as d:
        f = _write(d, "broken.sv", BROKEN)
        a = VerilatorLinterAdapter(path=EMU)
        assert a.is_available()
        r = a.lint([f], {})
        # emulator delegates to iverilog -> a broken design must fail lint
        assert r.ok is False
        assert any(dg["severity"] == "error" for dg in r.data["diagnostics"])


# --- suite fallback -------------------------------------------------------
def test_suite_lint_falls_back_to_iverilog():
    if not IverilogLinterAdapter().is_available():
        pytest.skip("iverilog not installed")
    suite = SVStudio()
    with tempfile.TemporaryDirectory() as d:
        f = _write(d, "good.sv", GOOD)
        r = suite.lint([f], {})
        assert r.ok is True
        assert r.data["diagnostics"] == []
