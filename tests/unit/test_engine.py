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
"""Behavior-based tests for the SV refactoring engine.

These assert *outcomes* (e.g. an instantiation type gets renamed) rather than
internal node types, so they stay valid regardless of grammar details.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.engine import RenameKind, SVEngine


def cursor_at(text: str, marker: str, occurrence: int = 0):
    idx = -1
    for _ in range(occurrence + 1):
        idx = text.index(marker, idx + 1)
    row = text.count("\n", 0, idx)
    line_start = text.rfind("\n", 0, idx)
    col = idx - (line_start + 1)
    return row, col


def test_module_type_rename_crossfile():
    engine = SVEngine(backend="treesitter")
    project = {
        "sub.sv": "module sub(input clk, input rst, output q);\n  assign q = clk;\nendmodule\n",
        "top.sv": "module top;\n  reg clk;\n  sub u_sub(.clk(clk));\nendmodule\n",
    }
    row, col = cursor_at(project["sub.sv"], "sub")
    res = engine.rename(project, "sub.sv", row, col, "sub_new")
    assert res.target.kind == RenameKind.TYPE
    assert "sub_new" in res.changed_files["sub.sv"]
    assert "sub_new u_sub" in res.changed_files["top.sv"]
    # the port name `clk` inside sub must NOT change
    assert "clk" in res.changed_files["sub.sv"]


def test_signal_rename_scoped_and_substring_safe():
    engine = SVEngine(backend="treesitter")
    src = (
        "module uart(input clk, input rst, output reg tx);\n"
        "  // comment about clk should stay\n"
        '  string s = "clk inside string";\n'
        "  wire clk_int = clk;\n"
        "  assign tx = clk_int;\n"
        "endmodule\n"
    )
    project = {"uart.sv": src}
    row, col = cursor_at(src, "clk")  # first occurrence = the port declaration
    res = engine.rename(project, "uart.sv", row, col, "clk_new")
    assert res.target.kind == RenameKind.SCOPED
    out = res.changed_files["uart.sv"]
    assert "input clk_new" in out
    assert 'wire clk_int = clk_new;' in out
    # substring safety: clk_int must remain clk_int, not clk_new_int
    assert "clk_new_int" not in out
    # comment untouched
    assert "comment about clk should stay" in out
    # string literal untouched
    assert '"clk inside string"' in out
    # tx = clk_int must be unchanged (no clk token there anyway)
    assert "assign tx = clk_int;" in out


def test_param_rename():
    engine = SVEngine(backend="treesitter")
    src = (
        "module m #(parameter WIDTH = 8)(\n"
        "  output wire [WIDTH-1:0] bus\n"
        ");\n"
        "  wire [WIDTH-1:0] inner;\n"
        "endmodule\n"
    )
    project = {"m.sv": src}
    row, col = cursor_at(src, "WIDTH")  # the parameter declaration
    res = engine.rename(project, "m.sv", row, col, "DEPTH")
    out = res.changed_files["m.sv"]
    assert "parameter DEPTH = 8" in out
    assert "wire [DEPTH-1:0] bus" in out
    assert "wire [DEPTH-1:0] inner" in out


def test_rename_does_not_touch_other_module_same_name():
    engine = SVEngine(backend="treesitter")
    # two modules; renaming signal `en` inside `a` must not touch `en` inside `b`
    src = (
        "module a(input en, output q);\n"
        "  assign q = en;\n"
        "endmodule\n"
        "module b(input en, output q);\n"
        "  assign q = en;\n"
        "endmodule\n"
    )
    project = {"ab.sv": src}
    # locate first `en` (inside module a)
    row, col = cursor_at(src, "en")
    res = engine.rename(project, "ab.sv", row, col, "en_new")
    out = res.changed_files["ab.sv"]
    # module a updated
    assert "input en_new" in out
    assert "assign q = en_new;" in out
    # module b untouched (still has its own `en`)
    assert out.count("input en,") == 1


def test_extract_variable():
    engine = SVEngine(backend="treesitter")
    src = (
        "module m(input a, input b, input c, output y);\n"
        "  assign y = a + b * c;\n"
        "endmodule\n"
    )
    project = {"m.sv": src}
    start = src.index("b * c")
    end = start + len("b * c")
    res = engine.extract_variable(project, "m.sv", start, end, "term")
    out = res.changed_files["m.sv"]
    assert "logic term;" in out
    assert "assign term = b * c;" in out
    assert "assign y = a + term;" in out


def test_list_definitions():
    engine = SVEngine(backend="treesitter")
    src = "module top;\n  sub u0();\nendmodule\nmodule sub;\nendmodule\n"
    defs = engine.list_definitions(src, "top.sv")
    names = {d.name for d in defs}
    assert "top" in names
    assert "sub" in names
