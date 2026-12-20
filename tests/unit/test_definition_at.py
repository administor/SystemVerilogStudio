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
"""Unit tests for the ctags-style go-to-definition resolver (definition_at).

This is the building block behind the editor's F12 / Ctrl+Click "jump to
class definition" feature. It reuses the same engine.classify + SymbolIndex
that rename/hover already rely on, so the test doubles as a regression guard
for the *navigation* half of the semantic model.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.engine import SVEngine
from svstudio.index import SymbolIndex
from svstudio.core.services import definition_at


def cursor_at(text, marker, occurrence=0):
    """Return (0-based row, 0-based col) of the Nth occurrence of ``marker``."""
    idx = -1
    for _ in range(occurrence + 1):
        idx = text.index(marker, idx + 1)
    row = text.count("\n", 0, idx)
    line_start = text.rfind("\n", 0, idx)
    col = idx - (line_start + 1)
    return row, col


def test_definition_at_class_reference_resolves():
    """Cursor on a class *usage* jumps to the class *definition* (the user's
    literal ask: 'class 跳转')."""
    src = "package p;\n  class Foo;\n  endclass\n  Foo f;\nendpackage\n"
    engine = SVEngine(backend="treesitter")
    index = SymbolIndex()
    index.add_file("a.sv", src)
    row, col = cursor_at(src, "Foo", occurrence=1)  # the reference on line 4
    loc = definition_at(engine, index, src, "a.sv", row + 1, col + 1)
    assert loc is not None, "class Foo definition should be resolvable"
    assert loc.line == 2, "should point at 'class Foo' (line 2)"


def test_definition_at_package_member_resolves():
    """Cursor on a ``pkg::Type`` reference jumps to the type in that package."""
    src = "package p;\n  class Foo;\n  endclass\nendpackage\nmodule m;\n  p::Foo f;\nendmodule\n"
    engine = SVEngine(backend="treesitter")
    index = SymbolIndex()
    index.add_file("c.sv", src)
    row, col = cursor_at(src, "Foo", occurrence=1)  # the `p::Foo` reference
    loc = definition_at(engine, index, src, "c.sv", row + 1, col + 1)
    assert loc is not None, "package member Foo should be resolvable"
    assert loc.line == 2


def test_definition_at_scope_is_type_level_only():
    """Documented scope: the index stores top-level type defs (module/
    interface/package/class/program) and package members. Fine-grained
    intra-file signal/method jumps are a separate enhancement, so an
    un-indexed scoped name resolves to None rather than crashing."""
    src = "module m(input clk);\n  reg q;\n  always @(posedge clk) q <= 1;\nendmodule\n"
    engine = SVEngine(backend="treesitter")
    index = SymbolIndex()
    index.add_file("b.sv", src)
    row, col = cursor_at(src, "clk", occurrence=1)
    loc = definition_at(engine, index, src, "b.sv", row + 1, col + 1)
    assert loc is None


def test_definition_at_missing_index_or_engine_is_safe():
    src = "module m; endmodule"
    engine = SVEngine(backend="treesitter")
    assert definition_at(engine, None, src, "x.sv", 1, 1) is None
    assert definition_at(None, SymbolIndex(), src, "x.sv", 1, 1) is None


def test_definition_at_unknown_symbol_returns_none():
    """A reference with no indexed definition yields None, not a crash."""
    src = "module m;\n  reg a;\n  initial begin b = 1; end\nendmodule\n"
    engine = SVEngine(backend="treesitter")
    index = SymbolIndex()
    index.add_file("c.sv", src)
    row, col = cursor_at(src, "b")  # 'b' is never declared anywhere
    loc = definition_at(engine, index, src, "c.sv", row + 1, col + 1)
    assert loc is None
