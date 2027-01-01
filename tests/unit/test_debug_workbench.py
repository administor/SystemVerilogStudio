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
"""Contract tests for the Verdi-style toolbar, GUI debug and option txt flow."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from svstudio import debug, webapp, waveform

WEB = Path(__file__).resolve().parents[2] / "svstudio" / "web"

VCD = """$date Test $end
$version SVStudio $end
$timescale 1ns $end
$scope module tb $end
$var wire 1 ! clk $end
$scope module u_sub $end
$var wire 1 " q $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
0!
0"
#5
1!
#10
0!
1"
#15
1!
"""

UVM_LOG = """UVM_INFO @ 0: reporter [UVM/PHASE] build phase started
UVM_INFO @ 5: reporter [UVM/CONFIGDB] set db uvm_test_top.env
UVM_INFO @ 10: uvm_test_top.env [SEQ] start_item tx
UVM_INFO @ 10: reporter [UVM/PHASE] run phase started
UVM_ERROR @ 15: uvm_test_top [CHK] data mismatch
--- UVM Report Summary ---
UVM_ERROR : 1
UVM_FATAL : 0
"""


def test_split_options_and_adapter_translation():
    tokens = debug.split_options("-DFOO=1\n--timing  # note\n+define+BAR +BAZ\n-X \"a b\"")
    assert tokens == ["-DFOO=1", "--timing", "+define+BAR", "+BAZ", "-X", "a b"]
    defines, extra = debug.compile_option_args(tokens)
    assert defines == ["FOO=1", "BAR"] and "--timing" in extra and "-X" in extra
    assert debug.compile_option_args(debug.split_options("'unclosed"))[1]
    opts = debug.debug_compile_opts({"trace": False}, "-DFOO=1 --coverage")
    assert opts["trace"] is True and "--timing" in opts["verilator_extra_args"]
    assert "FOO=1" in opts["verilator_defines"] and "--coverage" in opts["verilator_extra_args"]
    run = debug.debug_run_opts({}, "+UVM_VERBOSITY=UVM_HIGH +MY_ARG")
    assert "+UVM_PHASE_TRACE" in run["run_args"]
    assert "+UVM_CONFIG_DB_TRACE" in run["run_args"]
    assert "+MY_ARG" in run["run_args"]


def test_parse_uvm_log_and_verdict():
    uvm = debug.parse_uvm_log(UVM_LOG)
    assert uvm["verdict"] is False and uvm["errors"] == 1 and uvm["fatals"] == 0
    assert len(uvm["phases"]) == 2 and len(uvm["config"]) == 1
    assert len(uvm["transactions"]) == 1 and len(uvm["messages"]) >= 5
    ok = debug.parse_uvm_log("--- UVM Report Summary ---\nUVM_ERROR : 0\nUVM_FATAL : 0")
    assert ok["verdict"] is True


def test_source_index_and_waveform_signal_resolution(tmp_path):
    (tmp_path / "top.sv").write_text(
        "module top;\n  logic clk;\n  sub u_sub(.clk(clk));\nendmodule\n",
        encoding="utf-8")
    (tmp_path / "sub.sv").write_text(
        "module sub(input clk, output logic q);\n  assign q = clk;\nendmodule\n",
        encoding="utf-8")
    idx = debug.index_sources(str(tmp_path))
    assert "top" in idx["modules"] and "sub" in idx["modules"]
    assert idx["instances"]["u_sub"] == "sub"
    hit = debug.resolve_signal_source(str(tmp_path), "top.u_sub.q", idx)
    assert hit and hit["file"] == "sub.sv" and hit["line"] >= 1
    assert debug.resolve_signal_source(str(tmp_path), "no.such.sig", idx) is None


def test_debug_state_stepping_and_breakpoints():
    trace = waveform.parse_vcd(VCD)
    dbg = debug.DebugState(trace, debug.parse_uvm_log(UVM_LOG))
    assert dbg.end_time == 15
    assert dbg.hierarchy and dbg.hierarchy[0]["name"] == "tb"
    st = dbg.state_at(5)
    assert st["signals"]["tb.clk"] == "1" and st["errors"] == 0
    assert dbg.step("next_event", 5)["time"] == 10
    assert dbg.step("prev_event", 10)["time"] == 5
    assert dbg.step("first", 10)["time"] == 0
    assert dbg.step("finish", 0)["time"] == 15
    bps = [{"kind": "time", "time": 10},
           {"kind": "severity", "severity": "ERROR"}]
    hit = dbg.step("continue", 0, bps)
    assert hit["time"] == 10 and hit["hits"]
    assert dbg.step("continue", 11, bps)["time"] == 15


def test_debug_start_endpoint_builds_session(tmp_path, monkeypatch):
    """POST /api/debug/start passes free-form options and builds the debug DB."""
    (tmp_path / "tb.sv").write_text("module tb; logic clk; endmodule\n", encoding="utf-8")
    vcd = tmp_path / "sim.vcd"
    vcd.write_text(VCD, encoding="utf-8")
    log = tmp_path / "sim.log"
    log.write_text(UVM_LOG, encoding="utf-8")

    captured = {}

    class FakeSuite:
        def compile(self, files, opts):
            captured["compile"] = opts
            return SimpleNamespace(ok=True, stdout="compile ok", stderr="",
                                   data={"command": "verilator --binary"})

        def simulate(self, files, opts):
            captured["simulate"] = opts
            return SimpleNamespace(ok=True, stdout=UVM_LOG, stderr="",
                                   data={"command": "./sim", "waveform": str(vcd)})

    monkeypatch.setattr(webapp, "_suite", lambda: FakeSuite())
    monkeypatch.setattr(webapp, "load_project", lambda root: {"root": str(root), "files": 1})
    monkeypatch.setattr(webapp, "_persist_sim_log", lambda root, res, opts: "sim.log")
    monkeypatch.setitem(webapp.STATE, "root", str(tmp_path))
    monkeypatch.setitem(webapp.STATE, "config", SimpleNamespace(
        sim_params={"top": "tb"}, filelist=[]))
    monkeypatch.setitem(webapp.STATE, "project", SimpleNamespace(files=[]))

    handler = object.__new__(webapp.Handler)
    status, body = handler._r_post_debug_start({
        "compile_options": "-DDEBUG=1 --coverage",
        "run_options": "+UVM_VERBOSITY=UVM_HIGH",
    })
    assert status == 200 and body["ok"] is True
    assert captured["compile"]["verilator_defines"].count("DEBUG=1") == 1
    assert "--coverage" in captured["compile"]["verilator_extra_args"]
    assert "--timing" in captured["compile"]["verilator_extra_args"]
    assert "+UVM_VERBOSITY=UVM_HIGH" in captured["simulate"]["run_args"]
    assert "+UVM_PHASE_TRACE" in captured["simulate"]["run_args"]
    assert body["summary"]["signal_count"] == 2
    assert body["summary"]["uvm"]["errors"] == 1
    assert body["state"]["signals"]["tb.clk"] == "0"

    st, st_body = handler._r_get_debug_state({"action": ["next_event"], "time": ["0"]})
    assert st == 200 and st_body["time"] == 5
    st, bp_body = handler._r_post_debug_breakpoints(
        {"breakpoints": [{"kind": "time", "time": 10}]})
    assert st == 200 and bp_body["count"] == 1


def test_free_options_in_compile_and_simulate(monkeypatch):
    captured = {}

    class FakeSuite:
        def compile(self, files, opts):
            captured["compile"] = opts
            return SimpleNamespace(ok=True, stdout="", stderr="",
                                   exit_code=0, error="", data={})

        def simulate(self, files, opts):
            captured["simulate"] = opts
            return SimpleNamespace(ok=True, stdout="", stderr="",
                                   exit_code=0, error="", data={})

    monkeypatch.setattr(webapp, "_suite", lambda: FakeSuite())
    monkeypatch.setattr(webapp, "_persist_sim_log", lambda *a: "")
    monkeypatch.setitem(webapp.STATE, "root", "")
    monkeypatch.setitem(webapp.STATE, "config", SimpleNamespace(sim_params={}, filelist=[]))
    monkeypatch.setitem(webapp.STATE, "project", SimpleNamespace(files=[]))
    handler = object.__new__(webapp.Handler)
    handler._r_post_compile({"compile_options": "-DFOO=1", "run_options": "+A=1"})
    handler._r_post_simulate({"compile_options": "-DFOO=1", "run_options": "+A=1"})
    assert captured["compile"]["verilator_defines"] == ["FOO=1"]
    assert captured["simulate"]["run_args"] == ["+A=1"]


def test_verdi_toolbar_debug_view_and_waveform_source_link_static():
    idx = (WEB / "index.html").read_text(encoding="utf-8")
    app = (WEB / "app.js").read_text(encoding="utf-8")
    wave = (WEB.parent / "waveform.py").read_text(encoding="utf-8")
    pop = (WEB / "popout.html").read_text(encoding="utf-8")
    dock = (WEB / "app-dock.js").read_text(encoding="utf-8")
    css = (WEB / "debug.css").read_text(encoding="utf-8")
    for token in ('id="verdiToolbar"', 'id="tbCompile"', 'id="tbDebug"',
                  'id="tbCompileOpts"', 'id="tbRunOpts"', 'id="view-debug"',
                  'data-view="debug"'):
        assert token in idx, "missing toolbar/debug markup: " + token
    for token in ("showOptionsDialog", "persistOptionsToProject", "project_save_file",
                  "startDebug", "gotoSource", "svstudio:goto-source", "debugStep"):
        assert token in app, "missing app.js wiring: " + token
    for token in ("tb-src", "gotoSource", "svstudio:cursor"):
        assert token in wave, "missing waveform source linkage: " + token
    assert "svstudio:goto-source" in pop and "svstudio:goto-source" in dock
    assert ".verdi-toolbar" in css and ".debug-body" in css
    assert '"/api/waveform/source"' in (WEB.parent / "webapp.py").read_text(encoding="utf-8")
