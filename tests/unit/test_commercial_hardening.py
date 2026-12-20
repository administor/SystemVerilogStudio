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
"""Commercial hardening regression tests (no external EDA tools required).

Locks down the honesty contracts from ``docs/PRD-commercial-incremental.md``:

* Verilator auto-enables ``--timing`` exactly once, and only on NEEDTIMINGOPT;
* a real user-code error is never mistaken for a toolchain failure;
* an elaboration-only fallback advertises ``runnable=False``;
* the facade labels requested/actual backends and warns on a fallback;
* ``simulate()`` short-circuits on a non-runnable compile;
* self-test uses PASS/FAIL/SKIP and ALL GREEN needs real chain evidence.
"""

import os
import subprocess
from unittest import mock

from svstudio.adapters.base import ToolKind, ToolResult
from svstudio.adapters.sim_verilator import (
    VerilatorSimulatorAdapter, _with_timing_flag,
)
from svstudio.cli import build_parser
from svstudio.selftest import _skip, _step_status, _summarise
from svstudio.suite import SVStudio

_MOD = "svstudio.adapters.sim_verilator"
_NEED_TIMING = ("%Error-NEEDTIMINGOPT: Use --timing or --no-timing "
                "to enable timing support")


def _proc(rc, stderr="", stdout=""):
    return subprocess.CompletedProcess(args=[], returncode=rc,
                                       stdout=stdout, stderr=stderr)


def _adapter():
    adp = VerilatorSimulatorAdapter(path="verilator.exe")
    return adp


# --- automatic --timing ----------------------------------------------------
def test_with_timing_flag_inserts_after_mode():
    assert _with_timing_flag(["v", "--binary", "--Mdir", "x"]) == [
        "v", "--binary", "--timing", "--Mdir", "x"]
    assert _with_timing_flag(["v", "--lint-only", "top.sv"]) == [
        "v", "--lint-only", "--timing", "top.sv"]
    assert _with_timing_flag(["v", "--version"]) is None


def test_auto_timing_retries_exactly_once_and_mutates_cmd():
    adp = _adapter()
    cmd = ["verilator", "--binary", "--Mdir", "x", "top.sv"]
    with mock.patch.object(adp, "_verilator_env", return_value={}), \
         mock.patch(_MOD + ".subprocess.run",
                    side_effect=[_proc(1, _NEED_TIMING), _proc(0)]) as run:
        proc, effective, auto, first_err = adp._run_verilator_with_retry(
            cmd, {}, 30)
    assert proc.returncode == 0
    assert auto is True
    assert run.call_count == 2
    assert "--timing" in effective
    # in-place mutation keeps the caller's stage log truthful
    assert "--timing" in cmd
    assert "NEEDTIMINGOPT" in first_err


def test_auto_timing_never_retries_a_user_code_error():
    adp = _adapter()
    cmd = ["verilator", "--binary", "top.sv"]
    with mock.patch.object(adp, "_verilator_env", return_value={}), \
         mock.patch(_MOD + ".subprocess.run",
                    return_value=_proc(1, "%Error: top.sv:3:9: syntax error")) as run:
        proc, effective, auto, _ = adp._run_verilator_with_retry(cmd, {}, 30)
    assert proc.returncode == 1
    assert auto is False
    assert run.call_count == 1
    assert "--timing" not in effective


def test_auto_timing_respects_explicit_opt_and_stops_after_one_retry():
    adp = _adapter()
    cmd = ["verilator", "--binary", "--timing", "top.sv"]
    with mock.patch.object(adp, "_verilator_env", return_value={}), \
         mock.patch(_MOD + ".subprocess.run",
                    return_value=_proc(1, _NEED_TIMING)) as run:
        _, _, auto, _ = adp._run_verilator_with_retry(
            cmd, {"timing": True}, 30)
    assert auto is False
    assert run.call_count == 1

    # A failed retry must NOT loop forever.
    cmd2 = ["verilator", "--binary", "top.sv"]
    with mock.patch.object(adp, "_verilator_env", return_value={}), \
         mock.patch(_MOD + ".subprocess.run",
                    side_effect=[_proc(1, _NEED_TIMING),
                                 _proc(1, "%Error: real design error")]) as run2:
        proc2, eff2, auto2, _ = adp._run_verilator_with_retry(cmd2, {}, 30)
    assert auto2 is True
    assert run2.call_count == 2
    assert "--timing" in eff2
    assert "real design error" in proc2.stderr


# --- honest degradation ----------------------------------------------------
def test_toolchain_failure_detection_never_hides_user_errors():
    detect = VerilatorSimulatorAdapter._is_toolchain_environment_failure
    assert detect("system(make) returned unexpected value of 127") is True
    assert detect("make: command not found") is True
    assert detect("error while loading shared libraries: cygwin1.dll") is True
    assert detect("%Error: top.sv:3:9: syntax error") is False
    assert detect("") is False


def test_elaboration_fallback_advertises_not_runnable():
    adp = _adapter()
    with mock.patch.object(adp, "_cpp_toolchain_present", return_value=False), \
         mock.patch.object(adp, "_resolve_binary", return_value="verilator.exe"), \
         mock.patch.object(adp, "_verilator_env", return_value={}), \
         mock.patch.object(adp, "_parse_diagnostics", return_value=[]), \
         mock.patch(_MOD + ".subprocess.run", return_value=_proc(0)):
        res = adp.compile(
            ["dut.sv"],
            {"mdir": os.path.join(os.path.dirname(__file__), ".obj_hardening")},
        )
    assert res.ok is True
    assert res.data["artifact"] == ""
    assert res.data["runnable"] is False
    assert res.data["elaborated"] is True
    assert res.data["auto_timing"] is False
    assert any("degraded" in (s.get("note") or "")
               for s in res.data["stages"])


# --- facade honesty --------------------------------------------------------
def _fake_simulator(compile_data, simulate_data=None):
    fake = mock.Mock()
    fake.name = "verilator"
    fake.is_available.return_value = True
    fake.compile.return_value = ToolResult(ok=True, data=dict(compile_data))
    fake.simulate.return_value = ToolResult(
        ok=True, data=dict(simulate_data or {"waveform": "w.vcd", "log": "ok"}))
    return fake


def test_facade_labels_requested_vs_actual_backend():
    fake = _fake_simulator({"artifact": "sim.exe", "runnable": True})
    suite = SVStudio(adapters={ToolKind.SIMULATOR: fake})
    suite.select_simulator("iverilog")  # unavailable -> resolves to fake
    res = suite.compile(["a.sv"], {})
    assert res.data["requested_backend"] == "iverilog"
    assert res.data["actual_backend"] == "verilator"
    assert "fell back" in res.data["backend_warning"]


def test_facade_has_no_warning_when_backend_matches():
    fake = _fake_simulator({"artifact": "sim.exe", "runnable": True})
    suite = SVStudio(adapters={ToolKind.SIMULATOR: fake})
    suite.select_simulator("verilator")
    res = suite.compile(["a.sv"], {})
    assert res.data["backend_warning"] == ""


def test_simulate_short_circuits_non_runnable_compile():
    fake = _fake_simulator({"artifact": "", "runnable": False,
                            "diagnostics": [], "stages": []})
    suite = SVStudio(adapters={ToolKind.SIMULATOR: fake})
    suite.select_simulator("verilator")
    res = suite.simulate(["a.sv"], {})
    assert res.ok is False
    assert "C++ toolchain" in (res.error or "")
    assert res.data["runnable"] is False
    # The empty artifact must never reach the simulator adapter.
    fake.simulate.assert_not_called()


def test_simulate_carries_compile_evidence_when_runnable():
    fake = _fake_simulator({"artifact": "sim.exe", "runnable": True,
                            "auto_timing": True, "diagnostics": []})
    suite = SVStudio(adapters={ToolKind.SIMULATOR: fake})
    suite.select_simulator("verilator")
    res = suite.simulate(["a.sv"], {})
    assert res.data["artifact"] == "sim.exe"
    assert res.data["runnable"] is True
    assert res.data["auto_timing"] is True
    assert res.data["waveform"] == "w.vcd"


# --- self-test three-state reporting ---------------------------------------
def test_step_status_trichotomy():
    assert _step_status({"status": "SKIP"}) == "SKIP"
    assert _step_status({"attempted": False}) == "SKIP"
    assert _step_status({"attempted": True, "ok": True}) == "PASS"
    assert _step_status({"attempted": True, "ok": False}) == "FAIL"


def test_all_green_never_comes_from_all_skips():
    keys = ("iverilog", "regress", "verilator_emu", "real_verilator",
            "real_verilator_uvm", "refactor", "e2e")
    r = {k: _skip("no backend") for k in keys}
    r["backends"] = {"active": ""}
    s = _summarise(r)
    assert s["failed"] == 0
    assert s["skipped"] == 7
    assert s["all_green"] is False
    assert all(c["status"] != "PASS" for c in s["chains"].values())


def test_all_green_requires_real_evidence_on_all_three_chains():
    keys = ("iverilog", "regress", "verilator_emu", "real_verilator",
            "real_verilator_uvm", "refactor", "e2e")
    r = {k: _skip("not applicable") for k in keys}
    r["backends"] = {"active": "verilator"}
    r["e2e"] = {"status": "PASS", "ok": True, "backend": "verilator",
                "artifact": "ctb.exe", "runnable": True,
                "waveform": "free_run_countr.vcd", "log_lines": 50}
    r["refactor"] = {"status": "PASS", "ok": True}
    s = _summarise(r)
    assert s["all_green"] is True
    assert s["passed"] == 2
    assert s["chains"]["compile"]["evidence"] == ["e2e"]
    assert s["chains"]["simulate"]["evidence"] == ["e2e"]
    assert s["chains"]["refactor"]["evidence"] == ["refactor"]

    # Any real FAIL must break the verdict, even with all three chains green.
    r["iverilog"] = {"status": "FAIL", "ok": False, "reason": "compile failed"}
    assert _summarise(r)["all_green"] is False


# --- CLI surface -----------------------------------------------------------
def test_selftest_subcommand_is_registered():
    p = build_parser()
    args = p.parse_args(["selftest"])
    assert args.command == "selftest"
    assert args.json is False
    assert callable(args.func)
    assert p.parse_args(["selftest", "--json"]).json is True
