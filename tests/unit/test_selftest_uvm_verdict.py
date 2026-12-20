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
"""The UVM verdict must be earned, not assumed.

Before this suite existed the self-test scored a UVM run with
``ok = proc_ok and "UVM" in log``. Every UVM run prints a banner within
microseconds of booting, so that expression returned *pass* for a testbench
that subsequently died on ``UVM_FATAL`` -- and for one that hung forever in
``randomize()`` with no z3 solver installed and got killed on timeout.

These tests pin the real contract: a pass requires a clean exit, a report
summary that proves the run actually finished, and a zero error/fatal tally.
They are pure log parsing -- no Verilator, no toolchain, no fixtures.
"""

from __future__ import annotations

import json
import os

from svstudio.selftest import _uvm_verdict

HERE = os.path.dirname(os.path.abspath(__file__))
DESC = os.path.join(
    HERE, "..", "..", "svstudio", "selftest", "fixtures",
    "uart_uvm", ".svproject.verilator.json",
)

_BANNER = (
    "UVM_INFO uvm_compat/src/base/uvm_root.svh(392) @ 0: reporter "
    "[UVM/RELNOTES]\nUVM-1.2\n"
    "UVM_INFO @ 0: reporter [RNTST] Running test uart_directed_test...\n"
)


def _summary(errors: int = 0, fatals: int = 0, warnings: int = 0) -> str:
    """A UVM report summary in the exact shape uvm_report_server emits."""
    return (
        "UVM_INFO uvm_compat/src/base/uvm_report_server.svh(847) @ 842000: "
        "reporter [UVM/REPORT/SERVER]\n"
        "--- UVM Report Summary ---\n"
        "\n** Report counts by severity\n"
        "UVM_INFO :   29\n"
        "UVM_WARNING : %4d\n"
        "UVM_ERROR : %4d\n"
        "UVM_FATAL : %4d\n" % (warnings, errors, fatals)
    )


class TestUvmVerdictPasses:
    def test_clean_run_passes(self):
        ok, why = _uvm_verdict(_BANNER + _summary(), True)
        assert ok is True
        assert "UVM_ERROR=0" in why and "UVM_FATAL=0" in why

    def test_warnings_alone_do_not_fail(self):
        # The directed test emits a non-fatal loopback warning by design.
        ok, _ = _uvm_verdict(_BANNER + _summary(warnings=2), True)
        assert ok is True


class TestUvmVerdictFails:
    def test_banner_without_summary_is_not_a_pass(self):
        """The old ``"UVM" in log`` heuristic scored this as PASS."""
        ok, why = _uvm_verdict(_BANNER, True)
        assert ok is False
        assert "summary" in why

    def test_hang_killed_on_timeout_fails(self):
        # What a z3-less randomize() hang actually looks like: banner, test
        # start, then silence until the harness kills it.
        hung = _BANNER + "(top.DUT1) UART INFO: Data bus width is 8.\n"
        ok, why = _uvm_verdict(hung, False)
        assert ok is False
        assert "non-zero" in why

    def test_uvm_error_fails_even_with_clean_exit(self):
        ok, why = _uvm_verdict(_BANNER + _summary(errors=3), True)
        assert ok is False
        assert "UVM_ERROR=3" in why

    def test_uvm_fatal_fails(self):
        ok, why = _uvm_verdict(_BANNER + _summary(fatals=1), True)
        assert ok is False
        assert "UVM_FATAL=1" in why

    def test_truncated_summary_fails(self):
        """A summary header with no tallies means the log was cut short."""
        ok, why = _uvm_verdict(_BANNER + "--- UVM Report Summary ---\n", True)
        assert ok is False
        assert "tallies" in why

    def test_per_message_error_lines_are_not_mistaken_for_tallies(self):
        """``UVM_ERROR path.sv(12) @ 5: ...`` is a message, not a count.

        If the regex were loose enough to match it, a failing run could parse
        as ``UVM_ERROR=12`` -- or a passing run's message lines could corrupt
        an otherwise-zero tally. Here the tally says zero and the message
        lines must not override it.
        """
        log = (
            _BANNER
            + "UVM_ERROR top/scoreboard.sv(25) @ 834000: uvm_test_top.env "
              "[SCOREBOARD] mismatch\n"
            + _summary(errors=0)
        )
        ok, why = _uvm_verdict(log, True)
        assert ok is True, why


class TestUvmFixtureDescriptor:
    """The shipped descriptor must stay on the solver-free test.

    ``uart_test_base`` uses constrained randomisation; on Verilator that needs
    an external z3 and hangs silently without one, which would make the CI
    self-test a 60-minute timeout instead of a verdict.
    """

    def test_default_uvm_test_needs_no_constraint_solver(self):
        with open(DESC, "r", encoding="utf-8") as fh:
            desc = json.load(fh)
        assert desc["sim_params"]["uvm_test"] == "uart_directed_test"

    def test_simulation_has_a_timeout(self):
        with open(DESC, "r", encoding="utf-8") as fh:
            desc = json.load(fh)
        assert int(desc["sim_params"]["sim_timeout"]) > 0
