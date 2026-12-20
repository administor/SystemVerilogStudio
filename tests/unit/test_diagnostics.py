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
"""Unit tests for the static diagnostics engine (L2 real-time diagnostics)."""

import os
import tempfile

from svstudio.diagnostics import (
    SEVERITY_ERROR,
    SEVERITY_WARNING,
    collect_diagnostics,
)
from svstudio.index import SymbolIndex


def test_syntax_error_detected():
    bad = "module m;\n  assign a = (1 + 2;\nendmodule\n"  # unbalanced paren
    diags = collect_diagnostics(bad)
    assert any(d.severity == SEVERITY_ERROR for d in diags), diags


def test_no_diagnostics_on_clean_source():
    good = ("module m;\n  logic a;\n  assign a = 1'b0;\nendmodule\n")
    diags = collect_diagnostics(good)
    assert diags == [], diags


def test_unknown_module_type_flagged():
    src = "module top;\n  ghost u_ghost();\nendmodule\n"
    idx = SymbolIndex()
    diags = collect_diagnostics(src, idx)
    assert any("Unknown module type 'ghost'" in d.message for d in diags), diags
    assert all(d.severity == SEVERITY_WARNING for d in diags
               if "Unknown module type" in d.message)


def test_known_module_type_not_flagged():
    src = ("module sub;\nendmodule\n"
           "module top;\n  sub u_sub();\nendmodule\n")
    idx = SymbolIndex()
    idx.add_file("top.sv", src)
    diags = collect_diagnostics(src, idx)
    assert not any("Unknown module type" in d.message for d in diags), diags


def test_unknown_package_member_flagged():
    pkg = "package p;\n  parameter int X = 1;\nendpackage\n"
    use = ("module top;\n  import p::*;\n  logic y;\n"
           "  assign y = p::Z;\nendmodule\n")
    d = tempfile.mkdtemp(prefix="svdiag_")
    with open(os.path.join(d, "p.sv"), "w", encoding="utf-8") as fh:
        fh.write(pkg)
    with open(os.path.join(d, "t.sv"), "w", encoding="utf-8") as fh:
        fh.write(use)
    idx = SymbolIndex()
    idx.build(d)
    diags = collect_diagnostics(use, idx)
    assert any("Unknown member 'Z' in package 'p'" in d.message
               for d in diags), diags


def test_builtin_type_not_flagged():
    # 'logic' is a builtin primitive; instantiating with it must not warn.
    src = "module top;\n  logic a;\n  assign a = 1'b0;\nendmodule\n"
    idx = SymbolIndex()
    diags = collect_diagnostics(src, idx)
    assert not any(d.severity == SEVERITY_WARNING for d in diags), diags
