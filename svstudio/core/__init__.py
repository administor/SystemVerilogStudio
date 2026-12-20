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
"""SVStudio Core package — the language-agnostic semantic model (PSI kernel).

This package is the canonical "core" of SVStudio (see docs/ARCHITECTURE-CORE.md):

  * The semantic-model surface (parse/AST, cross-file index, diagnostics) is
    re-exported here, so ``svstudio.core`` is the single import root for
    language intelligence.
  * ``SemanticCore`` (in ``svstudio/core/services.py``) is the canonical core
    facade that extensions consume (injected as ``ExtensionContext.core``).
  * ``RefactoringCore`` is a FEATURE, not the core. Its single source of truth
    lives in ``svstudio/features/refactoring.py``; it is re-exported here only
    for backward-compat with the frozen contract (docs/INTERFACES.md §1) so
    ``ports/refactoring.py`` and the contract test need no change. The
    duplicate implementation that once lived in this file was removed in the
    step-3 migration.

Reuse guarantee: swapping the UI shell (pywebview -> Tauri), the sync transport
(local -> WebSocket), or even the language (Python -> Rust) only requires
replacing the corresponding adapter. This Facade and everything behind it
(90%+ of developed components) is reused unchanged.
"""
from __future__ import annotations

# --- legacy refactoring facade (FEATURE, lives in svstudio/features) ------
# Re-exported for contract backward-compat (docs/INTERFACES.md §1 pins
# ``svstudio.core.RefactoringCore``). Do NOT add a duplicate implementation
# here — edit svstudio/features/refactoring.py instead.
from ..features.refactoring import RefactoringCore
from ..refactor import Project, rename_at, undo_run

# --- semantic-model public surface (PSI kernel) --------------------------
from ..engine import SVEngine
from ..index import SymbolIndex
from ..diagnostics import (
    Diagnostic,
    collect_diagnostics,
    SEVERITY_ERROR,
    SEVERITY_WARNING,
)

# Kept at the end so the semantic facade can live in its own module.
from .services import SemanticCore


__all__ = [
    "RefactoringCore",
    "Project",
    "rename_at",
    "undo_run",
    # semantic-model public surface
    "SVEngine",
    "SymbolIndex",
    "Diagnostic",
    "collect_diagnostics",
    "SEVERITY_ERROR",
    "SEVERITY_WARNING",
    "SemanticCore",
]
