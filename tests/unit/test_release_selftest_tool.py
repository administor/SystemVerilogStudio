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
"""Pure helpers of the release-binary self-test tool (scripts/release_selftest.py)."""

import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(REPO, "scripts", "release_selftest.py")


def _load():
    spec = importlib.util.spec_from_file_location("release_selftest", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_flatten_tree_normalizes_windows_separators():
    mod = _load()
    tree = [
        {"path": "rtl", "type": "dir", "children": [
            {"path": r"rtl\axi4_slave_ctrl.sv", "type": "file"},
        ]},
        {"path": "tb/top/axi4_tb_top.sv", "type": "file"},
    ]
    flat = mod._flatten_tree(tree)
    assert flat["rtl"] == "dir"
    assert flat["rtl/axi4_slave_ctrl.sv"] == "file"
    assert flat["tb/top/axi4_tb_top.sv"] == "file"


def test_uvm_tally_regex_reads_summary_lines_only():
    mod = _load()
    log = ("UVM_ERROR /path/x.sv(10) @ 5: reporter [X] something\n"
           "--- UVM Report Summary ---\n"
           "UVM_ERROR :    0\n"
           "UVM_FATAL :    0\n")
    counts = {sev: int(n) for sev, n in mod._UVM_TALLY_RE.findall(log)}
    assert counts == {"ERROR": 0, "FATAL": 0}


def test_default_project_and_exe_constants():
    mod = _load()
    assert mod.DEFAULT_EXE.endswith(os.path.join("dist", "SystemVerilogStudio.exe"))
    # Default must be portable (bundled fixture), never a developer-machine path.
    assert os.path.isabs(mod.DEFAULT_PROJECT)
    assert os.path.isdir(mod.DEFAULT_PROJECT)
    assert os.path.basename(mod.DEFAULT_PROJECT) == "uart_uvm"
    assert "svstudio" in mod.DEFAULT_PROJECT.replace("\\", "/").lower()
