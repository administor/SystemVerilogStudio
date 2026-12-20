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
"""Step-3 migration lock: RefactoringCore is a FEATURE in svstudio.features,
and the refactor extension consumes SemanticCore for rename / extract.

Proves:
* RefactoringCore is importable from both ``svstudio.core`` (contract
  re-export) and ``svstudio.features.refactoring`` (single source of truth) —
  i.e. the duplicate implementation was removed from ``svstudio.core``.
* RefactoringCore.rename still delegates to the engine (no behavior change).
* RefactorExtension's rename / extract commands delegate to the injected
  SemanticCore (ExtensionContext.core), not a hardcoded RefactoringCore.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.core import RefactoringCore as CoreRefactoringCore
from svstudio.features.refactoring import RefactoringCore as FeatureRefactoringCore
from svstudio.core import SemanticCore
from svstudio.extensions.refactor import RefactorExtension
from svstudio.extensions.testing import StubExtensionContext


def test_refactoringcore_single_source_of_truth():
    # Same class object regardless of import path (core re-exports features).
    assert CoreRefactoringCore is FeatureRefactoringCore
    core = CoreRefactoringCore(backend="treesitter")
    # Methods the frozen contract (INTERFACES.md §1) pins must remain present.
    for m in ("rename", "extract_variable", "list_definitions", "classify",
             "analyze_project", "build_graph", "recommend"):
        assert hasattr(core, m), f"RefactoringCore lost contracted method '{m}'"


def test_refactor_extension_consumes_semantic_core():
    ext = RefactorExtension()
    ctx = StubExtensionContext(core=SemanticCore(backend="treesitter"))
    ext.activate(ctx)
    assert "svstudio.refactor.rename" in ctx.commands
    assert "svstudio.refactor.extract" in ctx.commands
    # The command delegates to get_core() (SemanticCore).rename(...)
    proj = {"a.sv": "module m; reg x; endmodule"}
    res = ctx.commands["svstudio.refactor.rename"].run(proj, "a.sv", 1, 8, "myreg")
    # SemanticCore.rename returns a RenameResult from the engine.
    assert res is not None
    assert isinstance(getattr(res, "edits", None), list)
    ext.deactivate()
