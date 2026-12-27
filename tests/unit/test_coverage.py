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
"""Verification coverage collector (functional logs / Verilator / waveform)."""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from svstudio import coverage, webapp
from svstudio.webapp import Handler, load_project


def _vdat_row(spec: str, count: int) -> str:
    return "C '%s' %d" % (spec, count)


def _cov_spec(file: str, line: int, typ: str) -> str:
    return ("\x01f\x02%s\x01l\x02%d\x01t\x02%s" % (file, line, typ))


def test_parse_log_coverage_verilator_and_questa_prefix():
    vlog = """
UVM_INFO ...
==============================
   COVERAGE SUMMARY
==============================
  Write CG : 0.0%
  Read  CG : 0.0%
  Strobe CG: 0.0%
==============================
UVM_ERROR :    0
"""
    assert coverage.parse_log_coverage(vlog) == [
        {"name": "Write CG", "percent": 0.0},
        {"name": "Read CG", "percent": 0.0},
        {"name": "Strobe CG", "percent": 0.0},
    ]
    qlog = """
# ==============================
#    COVERAGE SUMMARY
# ==============================
#   Write CG : 38.7%
#   Read  CG : 42.4%
#   Strobe CG: 14.3%
# ==============================
"""
    got = coverage.parse_log_coverage(qlog)
    assert [m["name"] for m in got] == ["Write CG", "Read CG", "Strobe CG"]
    assert got[0]["percent"] == 38.7 and got[2]["percent"] == 14.3
    # Percentages outside an explicit COVERAGE SUMMARY block are ignored.
    assert coverage.parse_log_coverage("something : 99.0%\n") == []


def test_detect_simulator():
    assert coverage.detect_simulator("- S i m u l a t i o n Report: Verilator 5.030") == "verilator"
    assert coverage.detect_simulator("# QuestaSim transcript") == "questa"
    assert coverage.detect_simulator("--- UVM Report Summary ---") == ""


def test_parse_verilator_coverage_text():
    text = "\n".join([
        "# SystemC::Coverage-3",
        _vdat_row(_cov_spec("rtl/a.sv", 10, "line"), 3),
        _vdat_row(_cov_spec("rtl/a.sv", 11, "line"), 0),
        _vdat_row(_cov_spec("rtl/a.sv", 12, "toggle"), 1),
        _vdat_row(_cov_spec("rtl/b.sv", 5, "user"), 0),
    ]) + "\n"
    s = coverage.parse_verilator_coverage_text(text)
    assert s["total"] == 4 and s["covered"] == 2
    assert s["percent"] == 50.0
    assert s["by_type"]["line"] == {"total": 2, "covered": 1}
    assert s["by_type"]["toggle"] == {"total": 1, "covered": 1}
    assert s["by_file"]["rtl/a.sv"] == {"total": 3, "covered": 2}


def test_waveform_activity(tmp_path):
    vcd = tmp_path / "wave.vcd"
    vcd.write_text(
        "$timescale 1ns $end\n"
        "$scope module top $end\n"
        "$var wire 1 ! clk $end\n"
        "$var wire 1 \" sig $end\n"
        "$upscope $end\n"
        "$enddefinitions $end\n"
        "#0\n0!\n0\"\n#5\n1!\n#10\n0!\n",
        encoding="utf-8",
    )
    act = coverage.waveform_activity(str(vcd))
    assert act["signals_total"] == 2
    assert act["signals_toggled"] == 1
    assert act["transitions"] == 2
    assert act["percent"] == 50.0


def test_collect_project_coverage(tmp_path):
    root = tmp_path
    (root / "sim" / "logs").mkdir(parents=True)
    (root / "reports").mkdir()
    (root / "sim" / "logs" / "base_test_sim.log").write_text(
        "Verilator 5.030\n==============================\nCOVERAGE SUMMARY\n"
        "==============================\nWrite CG : 0.0%\nRead CG : 0.0%\n",
        encoding="utf-8",
    )
    (root / "logs").mkdir()
    (root / "logs" / "old_questa.log").write_text(
        "# COVERAGE SUMMARY\n# ======\n# Write CG : 38.7%\n# Read CG : 42.4%\n# ======\n",
        encoding="utf-8",
    )
    (root / "reports" / "regression_results.json").write_text(json.dumps({
        "simulator": "Siemens Questa 2025.2", "seed": 1, "status": "done",
        "results": {
            "base_test": {"status": "PASS", "seed": 1, "write_cg": 38.7,
                          "read_cg": 42.4, "strobe_cg": 14.3},
        },
    }), encoding="utf-8")
    (root / "coverage.dat").write_text(
        _vdat_row(_cov_spec("rtl/a.sv", 1, "line"), 1) + "\n" +
        _vdat_row(_cov_spec("rtl/a.sv", 2, "line"), 0) + "\n",
        encoding="utf-8",
    )
    (root / "wave.vcd").write_text(
        "$timescale 1ns $end\n$scope module top $end\n"
        "$var wire 1 ! clk $end\n$upscope $end\n$enddefinitions $end\n"
        "#0\n0!\n#5\n1!\n",
        encoding="utf-8",
    )
    rep = coverage.collect_project_coverage(str(root))
    assert rep["ok"] is True
    assert rep["summary"]["functional_runs"] == 2
    assert rep["summary"]["code_runs"] == 1
    sims = {r["log"]: r["simulator"] for r in rep["functional_runs"]}
    assert sims["sim/logs/base_test_sim.log"] == "verilator"
    assert sims["logs/old_questa.log"] == "questa"
    assert rep["archived"]["simulator"].startswith("Siemens Questa")
    assert rep["archived"]["max_percent"] == 42.4
    assert rep["archived"]["has_nonzero"] is True
    assert rep["code_coverage"][0]["percent"] == 50.0
    assert rep["waveform_activity"]["percent"] == 100.0


def test_api_coverage_route(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "base_test_sim.log").write_text(
        "Verilator\nCOVERAGE SUMMARY\n====\nWrite CG : 12.5%\n====\n",
        encoding="utf-8",
    )
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "regression_results.json").write_text(json.dumps({
        "simulator": "Questa", "seed": 1,
        "results": {"base_test": {"write_cg": 38.7}},
    }), encoding="utf-8")
    root = str(tmp_path)
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        data = json.loads(urllib.request.urlopen(
            "http://127.0.0.1:%d/api/coverage" % port).read())
        assert data["ok"] is True
        assert data["archived"]["metrics"][0]["percent"] == 38.7
        assert any(r["log"] == "logs/base_test_sim.log"
                   for r in data["functional_runs"])
    finally:
        server.shutdown()
        webapp.STATE["root"] = None
        webapp.STATE["project"] = None
        webapp.STATE["config"] = None
        webapp.STATE["index"] = None
        webapp.STATE["db"] = None
