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
"""ProjectPort — 工作区（工程）抽象（端口）。

解耦"工程从哪来"：本地文件系统、远端仓库、云端对象存储都只是 ``ProjectPort``
的实现。IDE 与云端协同都只依赖此端口，因此本地工程与云端工程可无缝互换——
这正是"可被别的工具复用 + 云端协同就绪"的落点之一。

实现 ``FileSystemProject`` 是本地默认；后续可加 ``CloudProject``（走对象存储
适配器）而不动任何调用方。
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class ProjectPort(ABC):
    """Workspace abstraction the IDE / cloud kernel depend on."""

    @abstractmethod
    def open(self, root: str) -> None:
        """Open (or point at) a project rooted at ``root``."""

    @abstractmethod
    def close(self) -> None:
        """Release any held handles."""

    @abstractmethod
    def list_files(self, ext: Optional[List[str]] = None) -> List[str]:
        """Relative paths of project files (optionally filtered by extension)."""

    @abstractmethod
    def read(self, path: str) -> str:
        """Read a file (path relative to root)."""

    @abstractmethod
    def write(self, path: str, text: str) -> None:
        """Write a file (path relative to root)."""

    @abstractmethod
    def tree(self) -> Dict[str, Any]:
        """Nested directory structure for the explorer view."""


class FileSystemProject(ProjectPort):
    """Local filesystem-backed project (default implementation)."""

    def __init__(self, root: Optional[str] = None) -> None:
        self._root: Optional[str] = os.path.abspath(root) if root else None

    def open(self, root: str) -> None:
        self._root = os.path.abspath(root)

    def close(self) -> None:
        self._root = None

    def _abs(self, path: str) -> str:
        if os.path.isabs(path):
            return path
        if self._root is None:
            raise ValueError("project not opened")
        return os.path.join(self._root, path)

    def list_files(self, ext: Optional[List[str]] = None) -> List[str]:
        if self._root is None:
            raise ValueError("project not opened")
        out: List[str] = []
        for dp, _dirs, fns in os.walk(self._root):
            for fn in fns:
                if fn.startswith("."):
                    continue
                p = os.path.join(dp, fn)
                if ext is None or any(p.endswith(e) for e in ext):
                    out.append(os.path.relpath(p, self._root))
        return sorted(out)

    def read(self, path: str) -> str:
        with open(self._abs(path), "r", encoding="utf-8") as fh:
            return fh.read()

    def write(self, path: str, text: str) -> None:
        ap = self._abs(path)
        parent = os.path.dirname(ap) or "."
        os.makedirs(parent, exist_ok=True)
        with open(ap, "w", encoding="utf-8") as fh:
            fh.write(text)

    def tree(self) -> Dict[str, Any]:
        if self._root is None:
            raise ValueError("project not opened")

        def build(d: str) -> Dict[str, Any]:
            node: Dict[str, Any] = {
                "name": os.path.basename(d) or d,
                "dir": True,
                "children": [],
            }
            for name in sorted(os.listdir(d)):
                if name.startswith("."):
                    continue
                p = os.path.join(d, name)
                if os.path.isdir(p):
                    node["children"].append(build(p))
                else:
                    node["children"].append({"name": name, "dir": False})
            return node

        return build(self._root)
