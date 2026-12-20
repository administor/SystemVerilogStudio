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
"""Refactoring history store (SQLite).

Each refactoring run is recorded with, per changed file, the *old* and *new*
content so it can be rolled back with `undo`. Only changed files are stored,
which keeps the footprint small even for million-line projects (a rename
typically touches a handful of files).
"""

from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class ChangeRecord:
    file: str
    old_text: str
    new_text: str


@dataclass
class RunRecord:
    run_id: int
    op_type: str
    summary: str
    created_at: float
    changes: List[ChangeRecord]


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    op_type     TEXT NOT NULL,
    summary     TEXT,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS changes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER NOT NULL,
    file        TEXT NOT NULL,
    old_text    TEXT NOT NULL,
    new_text    TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_changes_run ON changes(run_id);
"""


class HistoryStore:
    def __init__(self, db_path: str = ".svstudio_history.db"):
        self.db_path = db_path
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def record(
        self,
        op_type: str,
        summary: str,
        changes: Dict[str, tuple[str, str]],  # file -> (old, new)
    ) -> int:
        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO runs(op_type, summary, created_at) VALUES (?,?,?)",
            (op_type, summary, time.time()),
        )
        run_id = cur.lastrowid
        for file, (old, new) in changes.items():
            cur.execute(
                "INSERT INTO changes(run_id, file, old_text, new_text) VALUES (?,?,?,?)",
                (run_id, file, old, new),
            )
        self._conn.commit()
        return run_id

    def list(self, limit: int = 50) -> List[RunRecord]:
        cur = self._conn.cursor()
        cur.execute(
            "SELECT run_id, op_type, summary, created_at FROM runs "
            "ORDER BY run_id DESC LIMIT ?",
            (limit,),
        )
        runs = cur.fetchall()
        out: List[RunRecord] = []
        for run_id, op_type, summary, created_at in runs:
            ch = cur.execute(
                "SELECT file, old_text, new_text FROM changes WHERE run_id=?",
                (run_id,),
            ).fetchall()
            out.append(
                RunRecord(
                    run_id=run_id,
                    op_type=op_type,
                    summary=summary or "",
                    created_at=created_at,
                    changes=[
                        ChangeRecord(file=f, old_text=o, new_text=n) for f, o, n in ch
                    ],
                )
            )
        return out

    def get(self, run_id: int) -> Optional[RunRecord]:
        c = self._conn.execute(
            "SELECT run_id, op_type, summary, created_at "
            "FROM runs WHERE run_id = ?", (run_id,)
        )
        row = c.fetchone()
        if not row:
            return None
        run_id, op_type, summary, created_at = row
        changes = self._conn.execute(
            "SELECT file, old_text, new_text FROM changes WHERE run_id = ?",
            (run_id,),
        ).fetchall()
        return RunRecord(
            run_id=run_id,
            op_type=op_type,
            summary=summary or "",
            created_at=created_at,
            changes=[ChangeRecord(file=f, old_text=o, new_text=n) for f, o, n in changes],
        )

    def undo(self, run_id: int) -> Dict[str, str]:
        """Return a mapping file -> old_content to restore for the given run."""
        r = self.get(run_id)
        if r is None:
            return {}
        return {c.file: c.old_text for c in r.changes}

    def close(self) -> None:
        self._conn.close()
