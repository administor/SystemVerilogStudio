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
"""Tests for the frozen architecture interface layer (svstudio.ports / kernel).

These pin down the contract surface so the ports stay stable and swappable:
- every new port is abstract (cannot be instantiated directly);
- each reference implementation behaves as the contract promises;
- StudioKernel wires the defaults and degrades gracefully.
"""

import pytest

from svstudio.util import norm_path
from svstudio.ports import (
    CollaborationSessionPort,
    DocumentOperation,
    EngineRefactoringAdapter,
    FileSystemProject,
    LanguageServicePort,
    LocalCollaborationSession,
    OpType,
    ProjectPort,
    RefactoringPort,
    TreeSitterLanguageService,
    UserPresence,
)
from svstudio.kernel import CapabilityRegistry, StudioKernel


def test_ports_are_abstract():
    for cls in (ProjectPort, LanguageServicePort, RefactoringPort, CollaborationSessionPort):
        with pytest.raises(TypeError):
            cls()


def test_filesystem_project_roundtrip(tmp_path):
    p = FileSystemProject()
    p.open(str(tmp_path))
    p.write("a.sv", "module top;\nendmodule")
    assert "a.sv" in p.list_files()
    assert p.read("a.sv") == "module top;\nendmodule"
    assert p.tree()["name"] == tmp_path.name
    p.close()


def test_language_service_definitions():
    ls = TreeSitterLanguageService()
    syms = ls.list_definitions("module top;\nendmodule", "top.sv")
    assert "top" in [s.name for s in syms]


def test_refactoring_rename(tmp_path):
    ra = EngineRefactoringAdapter()
    f = tmp_path / "top.sv"
    f.write_text("module top;\n  reg clk;\n  sub u(.clk(clk));\nendmodule")
    text = f.read_text()
    # Engine contract: project keys are norm_path'd (drive letter is lowercased).
    key = norm_path(str(f))
    project = {key: text}
    # cursor on 'top' in "module top;" (row 0, col 9 -> 'p')
    res = ra.rename(project, key, 0, 9, "top2")
    assert res.target is not None
    assert "top2" in res.changed_files[key]


def test_local_collaboration_op_roundtrip():
    sess = LocalCollaborationSession(user="alice")
    sess.join("room")
    got = []
    sess.on_remote_op(lambda op: got.append(op))
    op = DocumentOperation(
        file="top.sv", type=OpType.INSERT, start_byte=0, end_byte=0, text="//"
    )
    sess.publish_local_op(op)
    assert len(got) == 1
    assert got[0].text == "//"
    sess.close()


def test_collaboration_presence():
    sess = LocalCollaborationSession(user="bob")
    seen = []
    sess.on_presence(lambda ps: seen.append(ps))
    sess.update_presence(
        UserPresence(user="bob", cursor_file="top.sv", cursor_byte=5)
    )
    assert any(p.user == "bob" for p in sess.presence())
    sess.close()


def test_kernel_wires_defaults():
    k = StudioKernel()
    k.load_extensions()
    st = k.status()
    assert set(st["capabilities"].keys()) == {
        "project", "language", "refactoring", "sync", "bus", "collaboration",
    }
    assert st["collaboration"] == "LocalCollaborationSession"
    assert "svstudio.refactor" in st["extensions"]
    assert isinstance(k.caps, CapabilityRegistry)
    k.shutdown()
