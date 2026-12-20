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
"""L2 semantic-precision tests (ROADMAP §Phase C).

Validates the pyslang-backed reference resolution and its integration into
TYPE rename, *without* requiring the native ``pyslang`` package (which needs a
C/C++ toolchain to build). The real pyslang code path is exercised by a
``skipif``-gated test that runs only where ``pyslang`` is importable, so the
suite stays green in sandboxes / CI without EDA toolchains.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import pytest

from svstudio.engine import RenameKind, SlangBackend, SVEngine


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _pyslang_importable() -> bool:
    try:
        import pyslang  # noqa: F401
        return True
    except Exception:
        return False


def _cursor(text: str, marker: str):
    idx = text.index(marker)
    row = text.count("\n", 0, idx)
    line_start = text.rfind("\n", 0, idx)
    col = idx - (line_start + 1)
    return row, col


PROJECT = {
    "sub.sv": "module sub(input clk, input rst, output q);\n  assign q = clk;\nendmodule\n",
    "top.sv": "module top;\n  reg clk;\n  sub u_sub(.clk(clk));\nendmodule\n",
}


class _FakeSlang:
    """Stand-in for SlangBackend returning fixed references."""

    def __init__(self, refs):
        self._refs = refs

    def type_references(self, project, type_name):
        return self._refs


# --------------------------------------------------------------------------
# Backend selection safety
# --------------------------------------------------------------------------
def test_backend_slang_without_pyslang_falls_back():
    # Requesting slang when pyslang is absent must be safe (no crash) and
    # silently degrade to tree-sitter -- the feature is opt-in by default.
    eng = SVEngine(backend="slang")
    assert eng.backend_name == "treesitter"
    assert eng.slang is None


# --------------------------------------------------------------------------
# semantic_references()
# --------------------------------------------------------------------------
def test_semantic_references_falls_back_without_slang():
    eng = SVEngine(backend="treesitter")
    assert eng.slang is None
    refs = eng.semantic_references("sub", PROJECT)
    # cross-file: definition in sub.sv + instantiation in top.sv
    assert ("sub.sv", 7, 10) in refs
    assert ("top.sv", 25, 28) in refs
    assert len(refs) == 2


def test_semantic_references_uses_slang_when_available():
    eng = SVEngine(backend="treesitter")
    eng.slang = _FakeSlang([("top.sv", 25, 28)])  # only the usage
    assert eng.semantic_references("sub", PROJECT) == [("top.sv", 25, 28)]


def test_semantic_references_slang_failure_falls_back():
    class _Boom:
        def type_references(self, project, type_name):
            raise RuntimeError("pyslang API changed")

    eng = SVEngine(backend="treesitter")
    eng.slang = _Boom()
    refs = eng.semantic_references("sub", PROJECT)
    # must still return the tree-sitter fallback, never raise into caller
    assert ("top.sv", 25, 28) in refs


# --------------------------------------------------------------------------
# TYPE rename integration (the L2 payoff)
# --------------------------------------------------------------------------
def test_rename_l2_uses_slang_refs_and_keeps_definition():
    # slang returns ONLY the usage (omits the def) -> engine must still
    # rename the declaration name via the tree-sitter safety net.
    eng = SVEngine(backend="treesitter")
    eng.slang = _FakeSlang([("top.sv", 25, 28)])
    row, col = _cursor(PROJECT["sub.sv"], "sub")
    res = eng.rename(PROJECT, "sub.sv", row, col, "sub_new")
    assert res.target.kind == RenameKind.TYPE
    assert "module sub_new" in res.changed_files["sub.sv"]
    assert "sub_new u_sub" in res.changed_files["top.sv"]
    assert "clk" in res.changed_files["sub.sv"]  # substring-safe
    assert len(res.edits) == 2


def test_rename_l2_dedups_when_slang_also_returns_def():
    # slang returns both def and usage -> no double edit on the same span
    eng = SVEngine(backend="treesitter")
    eng.slang = _FakeSlang([("sub.sv", 7, 10), ("top.sv", 25, 28)])
    row, col = _cursor(PROJECT["sub.sv"], "sub")
    res = eng.rename(PROJECT, "sub.sv", row, col, "sub_new")
    assert len(res.edits) == 2
    assert "module sub_new" in res.changed_files["sub.sv"]
    assert "sub_new u_sub" in res.changed_files["top.sv"]


def test_rename_without_slang_is_unchanged_behavior():
    eng = SVEngine(backend="treesitter")
    assert eng.slang is None
    row, col = _cursor(PROJECT["sub.sv"], "sub")
    res = eng.rename(PROJECT, "sub.sv", row, col, "sub_new")
    assert "module sub_new" in res.changed_files["sub.sv"]
    assert "sub_new u_sub" in res.changed_files["top.sv"]


# --------------------------------------------------------------------------
# Real pyslang backend (only where the native package is installed)
# --------------------------------------------------------------------------
@pytest.mark.skipif(
    not _pyslang_importable(),
    reason="pyslang not installed (needs a C/C++ toolchain to build)",
)
def test_slang_backend_real_type_references():
    sb = SlangBackend()
    refs = sb.type_references(PROJECT, "sub")
    # The real path must return a list and never raise, regardless of the
    # pyslang version's exact API surface.
    assert isinstance(refs, list)
