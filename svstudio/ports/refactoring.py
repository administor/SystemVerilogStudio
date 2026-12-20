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
"""RefactoringPort — 重构核心门面端口（稳定）。

把 ``RefactoringCore`` 这个门面提升为"端口"，使引擎实现可替换
（Python -> Rust，tree-sitter -> slang），调用方（扩展 / IDE / 云端）依赖端口
而非具体门面。

``EngineRefactoringAdapter`` 是默认实现，包 ``svstudio.features.refactoring.RefactoringCore``
（重构是 feature，非 core；其实现单一归属 features/，svstudio.core 仅做兼容 re-export）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from ..features.refactoring import RefactoringCore
from ..engine import RenameResult, Target
from ..symbols import Symbol


class RefactoringPort(ABC):
    """Stable surface over the refactoring engines."""

    @abstractmethod
    def rename(
        self,
        project: Dict[str, str],
        cursor_file: str,
        row: int,
        col: int,
        new_name: str,
    ) -> RenameResult:
        ...

    @abstractmethod
    def extract_variable(
        self,
        project: Dict[str, str],
        file: str,
        start: int,
        end: int,
        new_name: Optional[str] = None,
    ) -> RenameResult:
        ...

    @abstractmethod
    def list_definitions(self, text: str, file: str = "") -> List[Symbol]:
        ...

    @abstractmethod
    def analyze_project(self, texts: Dict[str, str]) -> Dict[str, Any]:
        ...

    @abstractmethod
    def build_graph(self, texts: Dict[str, str]):
        ...

    @abstractmethod
    def recommend(self, texts: Dict[str, str]) -> List[Any]:
        ...


class EngineRefactoringAdapter(RefactoringPort):
    """Default adapter wrapping ``RefactoringCore``."""

    def __init__(self, backend: str = "auto") -> None:
        self._core = RefactoringCore(backend=backend)

    def rename(self, project, cursor_file, row, col, new_name):
        return self._core.rename(project, cursor_file, row, col, new_name)

    def extract_variable(self, project, file, start, end, new_name=None):
        return self._core.extract_variable(project, file, start, end, new_name)

    def list_definitions(self, text, file=""):
        return self._core.list_definitions(text, file)

    def analyze_project(self, texts):
        return self._core.analyze_project(texts)

    def build_graph(self, texts):
        return self._core.build_graph(texts)

    def recommend(self, texts):
        return self._core.recommend(texts)
