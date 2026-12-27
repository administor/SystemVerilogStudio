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
"""CLI batch-regression command (`SystemVerilogStudio regress`)."""

from __future__ import annotations

import json

from svstudio import cli
from svstudio import regress as regress_mod


class _FakeSuite:
    def __init__(self):
        self.selected = None

    def select_simulator(self, name):
        self.selected = name


class _FakeApp:
    def __init__(self):
        self._suite = _FakeSuite()

    def configure(self):
        return self

    def register_adapters(self):
        return self

    def build_suite(self, root=None, backend="auto"):
        return self

    def suite(self):
        return self._suite


def test_regress_parser_defaults():
    args = cli.build_parser().parse_args([
        "regress", "--root", "proj", "--jobs", "4", "--gate", "0.9", "--json",
    ])
    assert args.func is cli.cmd_regress
    assert args.list is None and args.jobs == 4 and args.gate == 0.9
    assert args.json is True


def test_regress_missing_root_returns_2(tmp_path):
    args = cli.build_parser().parse_args([
        "regress", "--root", str(tmp_path / "nope"),
    ])
    assert cli.cmd_regress(args) == 2


def test_regress_runs_and_writes_report(tmp_path, monkeypatch):
    root = tmp_path
    (root / "regress.list").write_text("tb_top tb.sv\n", encoding="utf-8")
    (root / "tb.sv").write_text("module tb_top; endmodule\n", encoding="utf-8")

    captured = {}

    def fake_run(self, list_path, opts):
        captured["list"] = list_path
        captured["opts"] = opts
        return {
            "total": 2, "passed": 2, "failed": 0, "gate": 1.0,
            "gate_pass": True,
            "results": [
                {"name": "a", "tb": "a.sv", "ok": True, "waveform": "", "error": ""},
                {"name": "b", "tb": "b.sv", "ok": True, "waveform": "", "error": ""},
            ],
        }

    monkeypatch.setattr(cli, "StudioApp", _FakeApp)
    monkeypatch.setattr(regress_mod.RegressionRunner, "run", fake_run)

    args = cli.build_parser().parse_args([
        "regress", "--root", str(root), "--jobs", "2", "--timeout", "30",
        "--gate", "1.0", "--simulator", "verilator", "--json",
    ])
    assert cli.cmd_regress(args) == 0
    assert captured["opts"]["jobs"] == 2
    assert captured["opts"]["timeout"] == 30
    assert captured["opts"]["root"] == str(root.resolve())
    report = root / "regress_report.html"
    assert report.is_file()
    assert "Passed 2" in report.read_text(encoding="utf-8")


def test_regress_failure_exit_code(tmp_path, monkeypatch):
    root = tmp_path
    (root / "regress.list").write_text("tb_top tb.sv\n", encoding="utf-8")
    monkeypatch.setattr(cli, "StudioApp", _FakeApp)
    monkeypatch.setattr(
        regress_mod.RegressionRunner, "run",
        lambda self, list_path, opts: {
            "total": 1, "passed": 0, "failed": 1, "gate": 1.0,
            "gate_pass": False,
            "results": [{"name": "x", "tb": "tb.sv", "ok": False,
                         "waveform": "", "error": "boom"}],
        },
    )
    args = cli.build_parser().parse_args(["regress", "--root", str(root), "--json"])
    assert cli.cmd_regress(args) == 1
