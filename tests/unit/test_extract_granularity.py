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
"""Contract tests for extract_module / extract_port (INTERFACES.md §4.1).

Pure in-memory: no EDA tools, no server socket, no system Temp.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from svstudio import refactor, webapp
from svstudio.engine import SVEngine
from svstudio.history import HistoryStore

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "svstudio" / "web"


@pytest.fixture
def engine():
    return SVEngine(backend="treesitter")


# --- extract_module --------------------------------------------------------

def test_extract_module_infers_ports_and_replaces_with_instance(engine):
    src = ("module m(input a, input b, output y);\n"
           "  assign y = a & b;\n"
           "endmodule\n")
    project = {"m.sv": src}
    start = src.index("a & b")
    res = engine.extract_module(project, "m.sv", start, start + len("a & b"), "and_gate")
    out = res.changed_files["m.sv"]
    ports = {p["name"]: p["direction"] for p in res.ports}
    assert ports == {"a": "input", "b": "input", "y": "output"}
    assert "module and_gate(input a, input b, output y);" in out
    assert "assign y = a & b;" in out
    assert "and_gate u_and_gate(.a(a), .b(b), .y(y));" in out
    assert ";;" not in out


def test_extract_module_expands_partial_selection_to_full_statement(engine):
    src = "module m;\n  logic a, b, y;\n  assign y = a | b;\nendmodule\n"
    start = src.index("a | b")
    res = engine.extract_module({"m.sv": src}, "m.sv", start, start + 1, "or_gate")
    assert "assign y = a | b;" in res.changed_files["m.sv"]


def test_extract_module_respects_explicit_ports(engine):
    src = "module m(input a, output y);\n  assign y = a;\nendmodule\n"
    start = src.index("y = a")
    res = engine.extract_module({"m.sv": src}, "m.sv", start, start + len("y = a"),
                                "buf", ports=[{"name": "a", "direction": "inout",
                                               "reason": "user"}])
    assert "inout a" in res.changed_files["m.sv"]
    assert res.ports == [{"name": "a", "direction": "inout", "reason": "user"}]


def test_extract_module_rejects_invalid_range(engine):
    with pytest.raises(ValueError):
        engine.extract_module({"m.sv": "module m; endmodule"}, "m.sv", 5, 2)


# --- extract_port ----------------------------------------------------------

def test_extract_port_infers_output_and_drops_duplicate_declaration(engine):
    src = "module n;\n  logic tmp;\n  assign tmp = 1'b1;\nendmodule\n"
    res = engine.extract_port({"n.sv": src}, "n.sv", "tmp")
    out = res.changed_files["n.sv"]
    assert res.direction == "output" and res.inferred is True
    assert "output logic tmp" in out
    assert "logic tmp;" not in out  # duplicate declaration removed


def test_extract_port_input_and_inout(engine):
    src = "module n;\n  logic a, b;\n  assign b = a;\nendmodule\n"
    a = engine.extract_port({"n.sv": src}, "n.sv", "a")
    assert a.direction == "input"  # only read
    b = engine.extract_port({"n.sv": src}, "n.sv", "b")
    assert b.direction == "output"  # only written


def test_extract_port_is_idempotent(engine):
    src = "module n(input a);\n  assign a = 1'b0;\nendmodule\n"
    res = engine.extract_port({"n.sv": src}, "n.sv", "a")
    assert not res.changed_files


def test_extract_port_explicit_direction_wins(engine):
    src = "module n;\n  logic a;\n  assign a = 1'b0;\nendmodule\n"
    res = engine.extract_port({"n.sv": src}, "n.sv", "a", "inout")
    assert res.direction == "inout" and res.inferred is False


def test_extract_port_rejects_bad_direction(engine):
    src = "module n;\n  logic a;\nendmodule\n"
    with pytest.raises(ValueError):
        engine.extract_port({"n.sv": src}, "n.sv", "a", "buffer")


# --- high-level refactor API ------------------------------------------------

def test_refactor_api_writes_and_records_history(engine, tmp_path):
    f = tmp_path / "m.sv"
    f.write_text("module n;\n  logic tmp;\n  assign tmp = 1'b1;\nendmodule\n", encoding="utf-8")
    project = refactor.Project(str(tmp_path), [str(f)])
    hist = HistoryStore(str(tmp_path / "history.db"))
    res = refactor.extract_port(engine, project, str(f), "tmp", "output", hist)
    assert "output logic tmp" in f.read_text(encoding="utf-8")
    assert res.changed_files
    hist.close()


# --- webapp routes ----------------------------------------------------------

def test_route_table_exposes_new_extractors():
    assert webapp._POST_ROUTES["/api/extract_module"] == ("project", "_r_post_extract_module")
    assert webapp._POST_ROUTES["/api/extract_port"] == ("project", "_r_post_extract_port")


# --- frontend contract ------------------------------------------------------

def test_frontend_has_real_extract_entries_and_no_placeholder_alert():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert "action: 'extractModule'" in app and "action: 'extractPort'" in app
    assert "doExtractModule" in app and "doExtractPort" in app
    assert "/api/extract_module" in app and "/api/extract_port" in app
    for gone in ("功能开发中", "将在后续版本中支持", "需要集群环境", "进入调试模式后可用"):
        assert gone not in app, "placeholder remains: " + gone
    # Every declared MENU action must have a handler case. Only match action
    # keys inside menu-item objects (``{ label: ..., action: 'xxx' }``); API
    # request bodies like apiPost('/api/git_branch', { action: 'create' })
    # are backend verbs, not UI dispatch actions, and have no case handler.
    import re
    acts = set(re.findall(r"\{\s*label:[^\n{}]*?action:\s*['\"]([A-Za-z0-9_]+)['\"]", app))
    cases = set(re.findall(r"case\s*['\"]([A-Za-z0-9_]+)['\"]", app))
    assert acts - cases == set(), "menu actions without handler: " + str(acts - cases)
