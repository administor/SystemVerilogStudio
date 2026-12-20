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
"""RefactoringCore — a FEATURE facade over the refactoring engines.

This module lives under ``svstudio/features/`` (NOT ``svstudio/core/``): per
``docs/ARCHITECTURE-CORE.md``, refactoring is a *feature* that consumes the
semantic core, not the core itself. ``SemanticCore`` (``svstudio.core``) is
the canonical core; this class is the stable port/adapter that higher layers
(extensions, IDE, cloud) depend on for rename / extract / analyze / graph /
recommend.

Historically ``RefactoringCore`` lived inside ``svstudio/core/__init__.py``.
The step-3 migration moved it here so ``svstudio.core`` carries only the
semantic-model surface. ``svstudio.core.RefactoringCore`` is re-exported from
this new home to keep the frozen contract (``docs/INTERFACES.md`` §1) intact
— edit this file, never duplicate the implementation in ``svstudio.core``.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from ..engine import SVEngine, RenameResult, Target
from ..symbols import Symbol
from .. import analysis, graph, recommend
from ..refactor import Project, rename_at, undo_run


class RefactoringCore:
    """Stable facade over the refactoring engines."""

    def __init__(self, backend: str = "auto"):
        self.engine = SVEngine(backend=backend)

    # --- rename / extract ------------------------------------------------
    def rename(
        self,
        project: Dict[str, str],
        cursor_file: str,
        row: int,
        col: int,
        new_name: str,
    ) -> RenameResult:
        return self.engine.rename(project, cursor_file, row, col, new_name)

    def extract_variable(
        self,
        project: Dict[str, str],
        file: str,
        start: int,
        end: int,
        new_name: Optional[str] = None,
    ) -> RenameResult:
        return self.engine.extract_variable(project, file, start, end, new_name)

    def list_definitions(self, text: str, file: str = "") -> List[Symbol]:
        return self.engine.list_definitions(text, file)

    def classify(self, tree, row: int, col: int) -> Optional[Target]:
        return self.engine.classify(tree, row, col)

    # --- analysis / graph / recommend ------------------------------------
    def analyze_project(self, texts: Dict[str, str]) -> dict:
        return analysis.summarize(analysis.analyze_project(texts))

    def build_graph(self, texts: Dict[str, str]) -> graph.DesignGraph:
        return graph.build_graph(texts, self.engine)

    def recommend(self, texts: Dict[str, str]) -> List[recommend.Recommendation]:
        return recommend.recommend_project(texts)
