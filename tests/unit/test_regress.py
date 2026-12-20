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
"""Tests for the automated regression runner (regress.list).

The runner is verified WITHOUT a real simulator: ``suite.simulate`` is replaced
by a fake that returns canned ``ToolResult``s, so we exercise list parsing,
full-source-set assembly, and pass/fail collection only.
"""
from __future__ import annotations

import threading
import time
from unittest import mock

import pytest

from svstudio.adapters.base import ToolResult
from svstudio.regress import RegressionRunner


def _write_list(tmp_path, text: str) -> str:
    p = tmp_path / "regress.list"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_parse_list_handles_comments_blanks_and_two_forms(tmp_path):
    text = (
        "# regression plan\n"
        "\n"
        "adder_top  tests/tb_adder.sv\n"
        "   \n"
        "tests/tb_alone.sv   # bare, no explicit top\n"
    )
    path = _write_list(tmp_path, text)
    tests = RegressionRunner().parse_list(path)
    assert len(tests) == 2
    assert tests[0] == {
        "top": "adder_top",
        "tb": "tests/tb_adder.sv",
        "name": "tb_adder",
    }
    assert tests[1] == {
        "top": "",
        "tb": "tests/tb_alone.sv",
        "name": "tb_alone",
    }


def test_run_collects_pass_fail(tmp_path):
    path = _write_list(
        tmp_path, "top_a tests/tb_a.sv\ntop_b tests/tb_b.sv\n"
    )
    fake_suite = mock.Mock()
    good = ToolResult(ok=True, data={"waveform": "w.vcd", "diagnostics": []})
    bad = ToolResult(
        ok=True, data={"waveform": "", "diagnostics": [{"severity": "error"}]}
    )
    fake_suite.simulate.side_effect = [good, bad]

    runner = RegressionRunner(suite=fake_suite, root=str(tmp_path))
    res = runner.run(path, {"root": str(tmp_path)})

    assert res["total"] == 2
    assert res["passed"] == 1
    assert res["failed"] == 1
    assert len(fake_suite.simulate.call_args_list) == 2
    # each test compiled the testbench (full source set + tb)
    files_b = fake_suite.simulate.call_args_list[1][0][0]
    assert any("tb_b.sv" in f for f in files_b)


def test_run_test_passes_when_no_error_diagnostics(tmp_path):
    path = _write_list(tmp_path, "top_x tests/tb_x.sv\n")
    fake_suite = mock.Mock()
    fake_suite.simulate.return_value = ToolResult(
        ok=True, data={"waveform": "w.vcd", "diagnostics": []}
    )
    runner = RegressionRunner(suite=fake_suite, root=str(tmp_path))
    res = runner.run(path, {"root": str(tmp_path), "files": ["src/top_x.sv"]})
    # full source set + tb both forwarded to the simulator
    sent = fake_suite.simulate.call_args[0][0]
    assert any("top_x.sv" in f for f in sent)
    assert any("tb_x.sv" in f for f in sent)
    assert res["passed"] == 1


def test_run_defaults_to_project_files_when_no_files_opt(tmp_path):
    # a real .sv source sits in the root so _project_files picks it up
    (tmp_path / "design.sv").write_text("module m; endmodule", encoding="utf-8")
    path = _write_list(tmp_path, "top tests/tb.sv\n")
    fake_suite = mock.Mock()
    fake_suite.simulate.return_value = ToolResult(
        ok=True, data={"waveform": "", "diagnostics": []}
    )
    runner = RegressionRunner(suite=fake_suite, root=str(tmp_path))
    runner.run(path, {"root": str(tmp_path)})
    sent = fake_suite.simulate.call_args[0][0]
    assert any("design.sv" in f for f in sent)


def test_run_gate_fails_below_ratio(tmp_path):
    path = _write_list(tmp_path, "a tests/tb_a.sv\nb tests/tb_b.sv\n")
    fake = mock.Mock()
    fake.simulate.return_value = ToolResult(
        ok=True, data={"waveform": "", "diagnostics": [{"severity": "error"}]}
    )
    runner = RegressionRunner(suite=fake, root=str(tmp_path))
    res = runner.run(path, {"root": str(tmp_path), "gate": 1.0})
    assert res["passed"] == 0
    assert res["gate"] == 1.0
    assert res["gate_pass"] is False


def test_run_concurrency_runs_in_parallel(tmp_path):
    path = _write_list(tmp_path, "\n".join(f"t{i} tb.sv" for i in range(6)))
    lock = threading.Lock()
    concurrent = {"now": 0, "max": 0}

    class S:
        def simulate(self, files, opts=None):
            with lock:
                concurrent["now"] += 1
                concurrent["max"] = max(concurrent["max"], concurrent["now"])
            time.sleep(0.25)
            with lock:
                concurrent["now"] -= 1
            return ToolResult(ok=True, data={"waveform": "", "diagnostics": []})

    runner = RegressionRunner(suite=S(), root=str(tmp_path))
    res = runner.run(path, {"root": str(tmp_path), "jobs": 4})
    assert res["total"] == 6 and res["passed"] == 6
    assert concurrent["max"] > 1  # genuinely parallel, not serial


def test_run_timeout_marks_failure(tmp_path):
    path = _write_list(tmp_path, "a tb.sv\nb tb.sv\n")

    class S:
        def simulate(self, files, opts=None):
            time.sleep(2)  # longer than the runner's per-test timeout
            return ToolResult(ok=True, data={"waveform": "", "diagnostics": []})

    runner = RegressionRunner(suite=S(), root=str(tmp_path))
    res = runner.run(path, {"root": str(tmp_path), "timeout": 1, "jobs": 2})
    assert res["total"] == 2
    assert res["passed"] == 0
    assert all(r["error"] == "timeout exceeded" for r in res["results"])

