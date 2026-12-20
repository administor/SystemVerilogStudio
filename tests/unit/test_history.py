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
"""History store + undo integration test (uses a temp project on disk)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.engine import SVEngine
from svstudio.history import HistoryStore
from svstudio.refactor import Project, rename_at


def _write(root, name, text):
    p = os.path.join(root, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def test_history_record_and_undo():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
        src = (
            "module sub(input clk, output q);\n"
            "  assign q = clk;\n"
            "endmodule\n"
        )
        f = _write(root, "sub.sv", src)
        engine = SVEngine(backend="treesitter")
        project = Project.load(root)
        db = os.path.join(root, ".svstudio_history.db")
        history = HistoryStore(db)

        # locate `clk` (port) and rename
        idx = f.index if False else src.index("clk")
        row = src.count("\n", 0, idx)
        line_start = src.rfind("\n", 0, idx)
        col = idx - (line_start + 1)

        res = rename_at(engine, project, f, row, col, "clk_new", history=history)
        assert res.file_count == 1
        with open(f) as fh:
            assert "input clk_new" in fh.read()

        runs = history.list()
        assert len(runs) == 1
        run_id = runs[0].run_id

        # undo
        from svstudio.refactor import undo_run
        undo_run(history, run_id, project)
        with open(f) as fh:
            assert "input clk" in fh.read()
            assert "clk_new" not in fh.read()
        history.close()
