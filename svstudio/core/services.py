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
"""SemanticCore — the canonical semantic-model facade (PSI kernel).

This is what ``ExtensionContext.core`` SHOULD eventually point to
(see docs/ARCHITECTURE-CORE.md). It bundles the language-agnostic semantic
services: parse/AST, cross-file indexing, and diagnostics. Refactoring,
simulation, linting and chat are FEATURES that consume this core — they are
not the core itself.

As of migration step 2 this class IS the injected facade: ``ExtensionContext``
(carried by both the IDE app and the kernel) now points ``core`` here, so
``RefactoringCore`` is demoted to a feature wrapper that extensions no longer
depend on directly. Refactoring is a feature that CONSUMES this core.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from ..engine import SVEngine, RenameKind
from ..index import SymbolIndex
from ..symbols import SymbolKind, Location
from ..diagnostics import Diagnostic, collect_diagnostics


class SemanticCore:
    """Language-agnostic semantic services over a project."""

    def __init__(self, backend: str = "treesitter"):
        self.engine = SVEngine(backend=backend)
        self.index = SymbolIndex()

    # --- parse / AST -----------------------------------------------------
    def parse(self, text: str):
        return self.engine.parse(text)

    def list_definitions(self, text: str, file: Optional[str] = None) -> List:
        return self.engine.list_definitions(text, file=file or "")

    # --- refactor delegation (refactoring is a FEATURE over this core) ---
    def rename(self, project, cursor_file, row, col, new_name):
        """Cross-file / scoped rename — delegates to the engine."""
        return self.engine.rename(project, cursor_file, row, col, new_name)

    def extract_variable(self, project, file, start, end, new_name=None):
        """Extract a selection into a new variable — delegates to the engine."""
        return self.engine.extract_variable(project, file, start, end, new_name)

    # --- cross-file index ------------------------------------------------
    def index_file(self, path: str, text: str) -> None:
        self.index.add_file(path, text)

    def build_index(self, root: str, exts=None):
        if exts is None:
            return self.index.build(root)
        return self.index.build(root, exts=exts)

    def lookup_type(self, name: str):
        return self.index.lookup_type(name)

    def lookup_package_member(self, pkg: str, member: str):
        return self.index.lookup_package_member(pkg, member)

    def definitions_in(self, path: str):
        return self.index.definitions_in(path)

    # --- diagnostics -----------------------------------------------------
    def diagnostics(self, text: str, index=None) -> List[Diagnostic]:
        return collect_diagnostics(text, index or self.index)


# --- go to definition (ctags-style navigation) --------------------------
# Module-level helper so both the webapp HTTP route and the LSP server can
# reuse the exact same resolution logic (single source of truth).
_DECL_KINDS = (
    SymbolKind.FUNCTION, SymbolKind.TASK, SymbolKind.CLASS,
    SymbolKind.MODULE, SymbolKind.INTERFACE, SymbolKind.PACKAGE,
    SymbolKind.STRUCT, SymbolKind.ENUM, SymbolKind.TYPEDEF,
    SymbolKind.PROGRAM,
)


def definition_at(engine, index, text: str, file: str,
                  line: int, col: int) -> Optional[Location]:
    """Resolve the definition site of the symbol under (1-based) ``line/col``.

    Resolution strategy (mirrors the rename classifier):
      * ``TYPE`` cursor (module/interface/package/class/program name) ->
        ``index.lookup_type`` (or ``lookup_package_member`` for ``pkg::mem``).
      * ``SCOPED`` cursor (method/field/local) -> search ``definitions_in``
        of the same file first, then fall back to a project-wide match.

    Returns the declaration :class:`Location` (1-based line/col) or ``None``.
    """
    if engine is None or index is None:
        return None
    try:
        tree = engine.parse(text)
        target = engine.classify(tree.root_node, line - 1, col - 1)
    except Exception:
        return None
    if target is None:
        return None
    name = target.old_name
    if target.kind == RenameKind.TYPE:
        sym = None
        if "::" in name:
            pkg, _, member = name.partition("::")
            sym = index.lookup_package_member(pkg, member)
        else:
            sym = index.lookup_type(name)
        return sym.decl if sym is not None else None
    # SCOPED: method / field / local. Prefer the same file, then project-wide.
    candidates = [s for s in index.definitions_in(file) if s.name == name]
    if not candidates:
        candidates = [s for s in index.all_definitions() if s.name == name]
    if not candidates:
        return None
    for s in candidates:
        if s.kind in _DECL_KINDS:
            return s.decl
    return candidates[0].decl
