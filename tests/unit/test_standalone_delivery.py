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
"""Contract tests for principle 10 (INTERFACES.md §12).

Pure in-memory fixtures / mocks only: no EDA binary, no network, no system
Temp dependency beyond pytest's own tmp_path (the suite runs with a
project-local TMP/TEMP and a separate --basetemp).
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from svstudio import resources, waveform

GATE_PATH = (Path(__file__).resolve().parents[2] / "scripts"
             / "verify_delivery.py")


@pytest.fixture(scope="module")
def gate():
    spec = importlib.util.spec_from_file_location("verify_delivery", GATE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VCD = """$date
   2026-11-08
$end
$version SVStudio delivery gate $end
$timescale 1ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 1 \" rst $end
$var wire 4 % o_count [3:0] $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
1\"
b0000 %
$end
#5
1!
b0001 %
#10
0!
x\"
b0010 %
#15
1!
z!
b0011 %
"""


# --- 12.3 waveform contract ---------------------------------------------

def test_parse_vcd_scalar_vector_scope_and_unknown_states():
    trace = waveform.parse_vcd(VCD)
    assert trace.timescale == "1ns"
    assert trace.end_time == 15
    assert [s.name for s in trace.signals] == [
        "top.clk", "top.rst", "top.o_count"]
    assert [s.width for s in trace.signals] == [1, 1, 4]

    clk = trace.signals[0]
    assert clk.changes[0] == (0, "0")
    assert (5, "1") in clk.changes
    # Two declarations at #15: the last one wins, unknown state preserved.
    assert clk.changes[-1] == (15, "z")

    rst = trace.signals[1]
    assert (10, "x") in rst.changes

    bus = trace.signals[2]
    assert bus.changes == [(0, "0000"), (5, "0001"),
                           (10, "0010"), (15, "0011")]


def test_parse_vcd_deduplicates_no_op_transitions():
    text = VCD.replace("#5\n1!\nb0001 %", "#5\n1!\nb0001 %\n#6\n1!\nb0001 %")
    trace = waveform.parse_vcd(text)
    clk = trace.signals[0]
    assert [t for t, _ in clk.changes].count(6) == 0


def test_render_svg_and_html_are_fully_offline():
    trace = waveform.parse_vcd(VCD)
    svg = waveform.render_svg(trace, "delivery waveform")
    assert "<svg" in svg and "top.clk" in svg and "0001" in svg
    assert "http" not in svg  # embed form carries no namespace URI

    page = waveform.render_html(trace, "delivery waveform")
    assert page.startswith("<!DOCTYPE html>")
    assert "<svg" in page and "top.clk" in page
    for forbidden in ("http://", "https://", "<script src=", "@import",
                      "url(http"):
        assert forbidden not in page, "external resource leaked: " + forbidden


def test_render_svg_standalone_adds_namespace():
    trace = waveform.parse_vcd(VCD)
    assert "xmlns=" in waveform.render_svg(trace, standalone=True)
    assert "xmlns=" not in waveform.render_svg(trace, standalone=False)


def test_render_file_produces_readable_html(tmp_path):
    vcd = tmp_path / "case.vcd"
    vcd.write_text(VCD, encoding="utf-8")
    out = waveform.render_file(str(vcd), str(tmp_path / "waves" / "case.html"))
    assert os.path.isfile(out)
    body = Path(out).read_text(encoding="utf-8")
    assert "top.o_count" in body and "<svg" in body


def test_waveform_module_does_not_import_ide_trunk():
    """Reusability: renderer must stand alone (INTERFACES.md §12.3)."""
    source = (Path(waveform.__file__).read_text(encoding="utf-8"))
    assert "from svstudio" not in source
    assert "import svstudio" not in source


# --- 12.2 dependency locality contract ----------------------------------

def test_dependency_manifest_reports_only_development_root_paths():
    m = resources.dependency_manifest()
    assert m["platform"] in ("win", "linux", "darwin")
    assert os.path.isabs(m["dev_root"])
    assert m["tools_dir"].startswith(m["dev_root"])
    assert m["tools_dir"].endswith(os.path.join("tools", m["platform"]))
    assert m["items"]
    for item in m["items"]:
        assert set(("name", "path", "inside_dev_root", "present",
                    "kind", "required")) <= set(item)
        assert item["kind"] in ("bundled", "runtime-package", "optional-tool")
        assert isinstance(item["inside_dev_root"], bool)
        if item["required"]:
            assert item["inside_dev_root"], (
                "required dependency escaped the development root: %s -> %s"
                % (item["name"], item["path"]))
    assert m["all_required_inside"] is True


def test_tools_dir_honours_explicit_platform():
    assert resources.tools_dir("linux").endswith(os.path.join("tools", "linux"))
    assert resources.tools_dir("darwin").endswith(os.path.join("tools", "darwin"))
    assert resources.tools_dir() == resources.tools_dir(resources.platform_key())


def test_dev_root_matches_resource_path_root():
    web = resources.resource_path("web")
    if web:
        assert resources._inside_dev_root(web)
    assert resources._inside_dev_root(resources.dev_root())


# --- 12.4 delivery gate contract ----------------------------------------

def _report(**overrides):
    checks = {}
    for key in ("standalone", "tests", "selftest", "waveform", "log"):
        checks[key] = {"status": "PASS", "path": "evidence/" + key,
                       "sha256": "abc", "reason": ""}
    checks.update(overrides)
    return {"checks": checks}


def test_evaluate_accepts_only_complete_evidence(gate):
    ok, reasons = gate.evaluate(_report())
    assert ok is True and reasons == []


def test_evaluate_rejects_missing_failed_or_skipped_evidence(gate):
    missing = _report()
    del missing["checks"]["log"]
    ok, reasons = gate.evaluate(missing)
    assert ok is False and any("missing check: log" in r for r in reasons)

    ok, reasons = gate.evaluate(_report(
        tests={"status": "FAIL", "path": "pytest.log", "reason": "3 failed"}))
    assert ok is False and any("tests: FAIL" in r for r in reasons)

    # Waveform / log may never be SKIP, even with a plausible reason.
    ok, reasons = gate.evaluate(_report(
        waveform={"status": "SKIP", "path": "", "reason": "no GTKWave"}))
    assert ok is False
    assert any("SKIP is not allowed" in r for r in reasons)


def test_evaluate_requires_real_artefact_paths(gate):
    ok, reasons = gate.evaluate(_report(
        log={"status": "PASS", "path": "", "sha256": "", "reason": ""}))
    assert ok is False and any("no artefact path" in r for r in reasons)


def test_check_downgrades_missing_artefact_to_fail(gate, tmp_path):
    entry = gate._check(str(tmp_path), "PASS", str(tmp_path / "missing.vcd"))
    assert entry["status"] == "FAIL"
    assert "does not exist" in entry["reason"]
    assert entry["sha256"] == ""


def test_write_report_is_machine_and_human_readable(gate, tmp_path):
    checks = _report()["checks"]
    deps = resources.dependency_manifest()
    report = gate.write_report(str(tmp_path), checks, deps)
    assert report["all_pass"] is True
    payload = json.loads((tmp_path / "delivery-report.json").read_text(
        encoding="utf-8"))
    assert set(gate.REQUIRED_CHECKS) <= set(payload["checks"])
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "四证" in readme and "依赖归位清单" in readme
