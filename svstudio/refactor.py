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
"""High-level refactoring API: load a project, apply a rename/extract, and
record it to the history store. Shared by the CLI and the LSP server.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

from .engine import SVEngine, RenameResult
from .history import HistoryStore
from .util import collect_sv_files, norm_path, read_text, write_text


class Project:
    def __init__(self, root: str, files: List[str]):
        self.root = root
        self.files = files
        # Key texts by the same canonical path the engine uses (norm_path):
        # engine.rename/extract_* all call norm_path on the incoming file, so
        # un-normalised keys here (e.g. upper-case drive letter on Windows)
        # caused KeyError on extract_port. Keep one canonical spelling.
        self.texts: Dict[str, str] = {norm_path(f): read_text(f) for f in files}

    def relative(self, path: str) -> str:
        return os.path.relpath(path, self.root)

    @classmethod
    def load(cls, root: str) -> "Project":
        files = collect_sv_files(root)
        return cls(root, files)


def apply_rename_result(
    project: Project,
    result: RenameResult,
    history: Optional[HistoryStore] = None,
    new_name: Optional[str] = None,
) -> None:
    """Write a RenameResult's changed files to disk and record undo history.

    Shared by ``rename_at`` and the CLI delivery surface so the *pure* suite
    result (from ``SVStudio.rename``) actually touches the filesystem. The
    suite itself stays side-effect-free; the delivery surface owns apply+undo.
    No-op when there are no changed files.
    """
    if not result.changed_files:
        return
    old_snapshot = {f: project.texts[f] for f in result.changed_files}
    for f, new_text in result.changed_files.items():
        write_text(f, new_text)
        project.texts[f] = new_text
    if history is not None:
        changes = {
            f: (old_snapshot[f], new_text)
            for f, new_text in result.changed_files.items()
        }
        summary = (
            f"rename {result.target.old_name} -> {new_name or result.target.old_name} "
            f"({result.file_count} file(s))"
        )
        history.record("rename", summary, changes)


def rename_at(
    engine: SVEngine,
    project: Project,
    cursor_file: str,
    row: int,  # 0-based line for engine
    col: int,  # 0-based byte column
    new_name: str,
    history: Optional[HistoryStore] = None,
    apply: bool = True,
) -> RenameResult:
    result = engine.rename(project.texts, cursor_file, row, col, new_name)
    if not result.changed_files:
        return result
    if apply:
        apply_rename_result(project, result, history, new_name)
    return result


def _apply_extract_result(
    project: Project,
    result,
    history: Optional[HistoryStore],
    kind: str,
    summary: str,
) -> None:
    """Write an extraction result to disk and record undo history.

    Shared by ``extract_module`` / ``extract_port``; mirrors
    ``apply_rename_result`` so all refactorings have identical apply/undo
    semantics (INTERFACES.md §4.1).
    """
    if not result.changed_files:
        return
    old_snapshot = {f: project.texts[f] for f in result.changed_files}
    for f, new_text in result.changed_files.items():
        write_text(f, new_text)
        project.texts[f] = new_text
    if history is not None:
        changes = {f: (old_snapshot[f], new) for f, new in result.changed_files.items()}
        history.record(kind, summary, changes)


def extract_module(
    engine: SVEngine,
    project: Project,
    file: str,
    start: int,
    end: int,
    new_name: Optional[str] = None,
    ports: Optional[List[dict]] = None,
    history: Optional[HistoryStore] = None,
    apply: bool = True,
):
    """Extract a contiguous statement range into a standalone module."""
    result = engine.extract_module(project.texts, file, start, end, new_name, ports)
    if apply:
        _apply_extract_result(project, result, history, "extract_module",
                              f"extract module -> {new_name or 'extracted_mod'}")
    return result


def extract_port(
    engine: SVEngine,
    project: Project,
    file: str,
    signal: str,
    direction: Optional[str] = None,
    history: Optional[HistoryStore] = None,
    apply: bool = True,
):
    """Promote an internal signal to a module port (idempotent)."""
    result = engine.extract_port(project.texts, file, signal, direction)
    if apply:
        _apply_extract_result(project, result, history, "extract_port",
                              f"extract port -> {signal}")
    return result


def undo_run(history: HistoryStore, run_id: int, project: Optional[Project] = None):
    restore = history.undo(run_id)
    for f, old_text in restore.items():
        write_text(f, old_text)
        if project is not None:
            project.texts[f] = old_text
    return restore


def summarise(result: RenameResult) -> str:
    if result.target is None:
        return "Nothing to rename at that location."
    if not result.changed_files:
        return f"No references to '{result.target.old_name}' found."
    lines = [f"Renamed '{result.target.old_name}' "
             f"({result.target.kind.value}) in {result.file_count} file(s):"]
    for e in result.edits[:200]:
        rel = e.file
        lines.append(f"  {rel}:{e.line}:{e.col}  {e.old} -> {e.new}")
    if len(result.edits) > 200:
        lines.append(f"  ... and {len(result.edits) - 200} more occurrences")
    return "\n".join(lines)
