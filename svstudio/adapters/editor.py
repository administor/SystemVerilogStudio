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
"""EditorAdapter — editor kernel abstraction (normal / vim / emacs).

The IDE renders with Monaco. The 'mode' adapter only changes *interaction*,
never the document model, so the rest of the IDE is mode-agnostic.
Vim mode reuses the MIT-licensed `monaco-vim` (no license impact); the
front-end wiring lives in app.js (MonacoVim.initVimMode / handle.dispose),
while this adapter is the Python-side handle/state for the active editor
kernel. See docs/INTERFACES.md §2.2.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from .base import REGISTRY, ToolAdapter, ToolKind


class EditorMode(str, Enum):
    NORMAL = "normal"
    VIM = "vim"
    EMACS = "emacs"


class EditorAdapter(ToolAdapter):
    kind = ToolKind.EDITOR
    mode: EditorMode = EditorMode.NORMAL

    @abstractmethod
    def activate(self, editor: Any, status_node: Optional[Any] = None) -> None:
        """Attach the interaction layer to a Monaco editor instance."""

    @abstractmethod
    def deactivate(self) -> None:
        """Detach and restore default (normal) keybindings."""

    @abstractmethod
    def is_active(self) -> bool:
        ...


class NormalEditorAdapter(EditorAdapter):
    name = "normal"
    display_name = "Normal"
    mode = EditorMode.NORMAL

    def __init__(self) -> None:
        self._active = False

    def is_available(self) -> bool:
        return True

    def run(self, *args, **kwargs) -> None:  # pragma: no cover - use activate/deactivate
        raise NotImplementedError("use activate()/deactivate()")

    def activate(self, editor: Any, status_node: Optional[Any] = None) -> None:
        self._active = True

    def deactivate(self) -> None:
        self._active = False

    def is_active(self) -> bool:
        return self._active


class VimEditorAdapter(EditorAdapter):
    """gVim mode via monaco-vim (MIT). Front-end side lives in app.js; this
    adapter is the Python-side handle/state for the active editor kernel."""

    name = "vim"
    display_name = "Vim (gVim mode)"
    mode = EditorMode.VIM

    def __init__(self) -> None:
        self._active = False
        self._handle: Optional[Any] = None

    def is_available(self) -> bool:
        # Vim mode is a pure-frontend feature (monaco-vim, MIT). It is only
        # usable when the bundled web frontend actually ships monaco-vim.js,
        # so we probe that vendor asset instead of always claiming True. This
        # removes the earlier false-positive (adapter reported availability
        # before the front-end was wired).
        vendor = Path(__file__).resolve().parent.parent / "web" / "vendor" / "monaco-vim.js"
        return vendor.is_file()

    def run(self, *args, **kwargs) -> None:  # pragma: no cover - use activate/deactivate
        raise NotImplementedError("use activate()/deactivate()")

    def activate(self, editor: Any, status_node: Optional[Any] = None) -> None:
        # Front-end: app.js calls MonacoVim.initVimMode(editor, statusNode).
        # This adapter records the active kernel for the command bus.
        self._active = True
        self._handle = editor

    def deactivate(self) -> None:
        # Front-end: dispose the vim handle.
        self._active = False
        self._handle = None

    def is_active(self) -> bool:
        return self._active


REGISTRY.register(ToolKind.EDITOR, "normal", NormalEditorAdapter)
REGISTRY.register(ToolKind.EDITOR, "vim", VimEditorAdapter)
