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
"""Real end-to-end tests for the Icarus Verilog (iverilog) simulator adapter.

Unlike the Verilator suite (which is mocked / emulated because Verilator is
not installable in this sandbox), iverilog IS available here, so we exercise
the *real* subprocess path: compile -> simulate -> VCD discovery, plus the
diagnostics parser and graceful-degradation paths.
"""

import os
import shutil
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Every test in this module drives the REAL iverilog/vvp subprocess chain.
# On a host without Icarus Verilog they cannot pass by definition, so skip the
# module with an explicit reason instead of reporting a dozen false failures.
pytestmark = pytest.mark.skipif(
    shutil.which("iverilog") is None or shutil.which("vvp") is None,
    reason="Icarus Verilog (iverilog/vvp) is not installed on this host",
)

from svstudio.adapters.sim_iverilog import IverilogSimulatorAdapter
from svstudio.suite import SVStudio

DUT = """\
module counter(input clk, input rst, output reg [7:0] q);
  always @(posedge clk or posedge rst) begin
    if (rst) q <= 8'd0;
    else q <= q + 8'd1;
  end
endmodule
"""

TB = """\
module tb;
  reg clk;
  reg rst;
  wire [7:0] q;
  counter u(.clk(clk), .rst(rst), .q(q));
  initial begin
    $dumpfile("dump.vcd");
    $dumpvars(0, tb);
    clk = 0; rst = 1;
    #10 rst = 0;
    repeat (20) #5 clk = ~clk;
    $finish;
  end
endmodule
"""

BROKEN = """\
module broken(
  assign x = ;
endmodule
"""


def _make_proj():
    root = tempfile.mkdtemp(prefix="sviv_")
    with open(os.path.join(root, "counter.sv"), "w") as f:
        f.write(DUT)
    with open(os.path.join(root, "tb.sv"), "w") as f:
        f.write(TB)
    return root


def test_is_available_true():
    assert IverilogSimulatorAdapter().is_available() is True


def test_is_available_false_for_missing_binary():
    a = IverilogSimulatorAdapter(path="no_such_iverilog_binary_xyz")
    assert a.is_available() is False


def test_compile_and_simulate_real():
    root = _make_proj()
    out = os.path.join(root, "work.vvp")
    a = IverilogSimulatorAdapter()
    comp = a.compile(
        [os.path.join(root, "tb.sv"), os.path.join(root, "counter.sv")],
        {"out": out},
    )
    assert comp.ok is True, comp.stderr
    assert os.path.isfile(comp.data["artifact"])
    sim = a.simulate(comp.data["artifact"], {})
    assert sim.ok is True, sim.stderr
    assert sim.data["waveform"] and sim.data["waveform"].endswith((".vcd", ".fst"))
    assert os.path.isfile(sim.data["waveform"])


def test_diagnostics_on_syntax_error():
    root = _make_proj()
    broken = os.path.join(root, "broken.sv")
    with open(broken, "w") as f:
        f.write(BROKEN)
    a = IverilogSimulatorAdapter()
    comp = a.compile([broken], {"out": os.path.join(root, "bad.vvp")})
    assert comp.ok is False
    errs = [d for d in comp.data["diagnostics"] if d["severity"] == "error"]
    assert errs, "expected at least one error diagnostic"
    # iverilog reports "file:line: syntax error" — the parser must capture the
    # absolute (Windows-drive) path and line so the IDE can jump to it.
    assert errs[0]["file"].endswith("broken.sv")
    assert errs[0]["line"] == 2


def test_graceful_no_files():
    a = IverilogSimulatorAdapter()
    assert a.compile([], {}).ok is False
    assert a.simulate("", {}).ok is False


def test_graceful_missing_binary():
    a = IverilogSimulatorAdapter(path="no_such_iverilog_binary_xyz")
    res = a.compile([__file__], {})
    assert res.ok is False
    assert "not found" in (res.error or "").lower()


def test_suite_compile_simulate_real():
    root = _make_proj()
    out = os.path.join(root, "suite.vvp")
    suite = SVStudio()
    res = suite.simulate(
        [os.path.join(root, "tb.sv"), os.path.join(root, "counter.sv")],
        {"out": out},
    )
    assert res.ok is True, res.stderr
    assert res.data["waveform"]


# --- build-log transcript -------------------------------------------------
# Regression for "编译结果只有『成功』两个字": the adapter used to discard the
# command line it ran and the IDE console had nothing but a verdict to show.
# Every shell-out must now leave a replayable stage record behind.

def test_compile_records_stage_transcript():
    root = _make_proj()
    a = IverilogSimulatorAdapter()
    res = a.compile(
        [os.path.join(root, "tb.sv"), os.path.join(root, "counter.sv")],
        {"out": os.path.join(root, "t.vvp")},
    )
    assert res.ok is True, res.stderr
    stages = res.data["stages"]
    assert len(stages) == 1
    st = stages[0]
    assert st["name"] == "compile"
    # The exact command must be reproducible by the user from the console.
    assert "iverilog" in st["command"]
    assert "-g2012" in st["command"]
    assert "tb.sv" in st["command"]
    assert st["exit_code"] == 0
    assert st["duration_ms"] >= 0
    assert set(st) >= {"name", "command", "cwd", "exit_code",
                       "duration_ms", "stdout", "stderr", "note"}


def test_compile_failure_keeps_full_stderr_in_stage():
    root = tempfile.mkdtemp(prefix="sviv_bad_")
    bad = os.path.join(root, "broken.sv")
    with open(bad, "w") as f:
        f.write(BROKEN)
    res = IverilogSimulatorAdapter().compile([bad], {"out": os.path.join(root, "b.vvp")})
    assert res.ok is False
    st = res.data["stages"][0]
    # Not just the parsed diagnostics -- the raw transcript must survive whole.
    assert st["stderr"] == res.stderr
    assert st["stderr"].strip(), "compiler stderr must be captured verbatim"
    assert st["exit_code"] != 0


def test_verbose_opt_produces_a_real_multiline_log():
    root = _make_proj()
    a = IverilogSimulatorAdapter()
    quiet = a.compile(
        [os.path.join(root, "tb.sv"), os.path.join(root, "counter.sv")],
        {"out": os.path.join(root, "q.vvp")},
    )
    loud = a.compile(
        [os.path.join(root, "tb.sv"), os.path.join(root, "counter.sv")],
        {"out": os.path.join(root, "v.vvp"), "verbose": True},
    )
    assert quiet.ok and loud.ok
    assert "-v" not in quiet.data["stages"][0]["command"].split()
    assert "-v" in loud.data["stages"][0]["command"].split()
    quiet_lines = (quiet.stdout + quiet.stderr).splitlines()
    loud_lines = (loud.stdout + loud.stderr).splitlines()
    # A clean compile is silent; verbose is what gives users a per-line log.
    assert len(loud_lines) > len(quiet_lines) + 5


def test_missing_binary_still_reports_the_attempted_command():
    a = IverilogSimulatorAdapter(path="no_such_iverilog_binary_xyz")
    res = a.compile([__file__], {})
    assert res.ok is False
    st = res.data["stages"][0]
    assert "no_such_iverilog_binary_xyz" in st["command"]
    assert "not found" in st["note"].lower()


def test_suite_simulate_carries_both_compile_and_simulate_stages():
    root = _make_proj()
    res = SVStudio().simulate(
        [os.path.join(root, "tb.sv"), os.path.join(root, "counter.sv")],
        {"out": os.path.join(root, "both.vvp")},
    )
    assert res.ok is True, res.stderr
    names = [s["name"] for s in res.data["stages"]]
    # A "simulate" click runs compile *then* vvp -- both transcripts must show.
    assert names == ["compile", "simulate"]
    assert "vvp" in res.data["stages"][1]["command"]
