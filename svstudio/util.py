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
"""Small filesystem / diff helpers (no external deps)."""

from __future__ import annotations

import difflib
import os
from typing import Dict, List, Tuple


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def write_text(path: str, text: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_diff(old: str, new: str, path: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=path,
            tofile=path,
        )
    )


def norm_path(path: str) -> str:
    """Canonicalise a filesystem path so the same file always maps to the
    same dict key, regardless of ``\\`` vs ``/`` separators or drive-letter
    case (Windows). This prevents the same file being counted twice when it
    is reached through different code paths (e.g. project scan vs. an LSP
    open-document URI)."""
    p = os.path.normpath(path)
    if os.name == "nt" and len(p) >= 2 and p[1] == ":":
        p = p[0].lower() + p[1:]
    return p


def collect_sv_files(root: str, extensions=(".sv", ".svh", ".v", ".vh")) -> List[str]:
    out: List[str] = []
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if fn.lower().endswith(extensions):
                out.append(norm_path(os.path.join(dirpath, fn)))
    return sorted(out)


def byte_to_line_col(text: str, byte_off: int) -> Tuple[int, int]:
    line = text.count("\n", 0, byte_off) + 1
    line_start = text.rfind("\n", 0, byte_off)
    col = byte_off - (line_start + 1)
    return line, col + 1  # 1-based
