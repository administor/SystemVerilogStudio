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
"""LanguageServicePort — 语言服务抽象（端口）。

把"怎么解析 / 语义分析 SystemVerilog"收敛成一个端口。换后端
（tree-sitter -> slang -> 云端 LSP）只换实现，调用方（重构 / IDE / 云端）零改动。

``TreeSitterLanguageService`` 是本地默认实现，包 ``svstudio.engine.SVEngine``。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, List, Optional

from ..engine import SVEngine, Target
from ..symbols import Symbol


class LanguageServicePort(ABC):
    """Parse + semantic-query surface over SystemVerilog sources."""

    @abstractmethod
    def parse(self, text: str):
        """Parse source text; returns an opaque tree (tree-sitter Tree)."""

    @abstractmethod
    def classify(self, tree, row: int, col: int) -> Optional[Target]:
        """Decide what identifier the cursor (0-based row/col) sits on."""

    @abstractmethod
    def list_definitions(self, text: str, file: str = "") -> List[Symbol]:
        """Top-level definitions (module/interface/package/...) in ``text``."""


class TreeSitterLanguageService(LanguageServicePort):
    """Local tree-sitter backed language service (default)."""

    def __init__(self, backend: str = "auto") -> None:
        self._engine = SVEngine(backend=backend)

    def parse(self, text: str):
        return self._engine.parse(text)

    def classify(self, tree, row: int, col: int) -> Optional[Target]:
        return self._engine.classify(tree, row, col)

    def list_definitions(self, text: str, file: str = "") -> List[Symbol]:
        return self._engine.list_definitions(text, file)
