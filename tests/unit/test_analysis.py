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
"""Tests for the complexity metrics engine (svstudio.analysis)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.analysis import analyze_text, analyze_project, summarize

_SAMPLE = """
module m;
  always_ff @(posedge clk) begin
    if (a) x <= 1; else y <= 2;
    case (s)
      1: a<=1; 2: a<=2; default: a<=0;
    endcase
    for (i=0;i<3;i++) a=a+1;
    while(b) c=c+1;
    repeat(2) d=d+1;
    forever e=e+1;
    z <= p ? 1 : 0;
    w <= (a && b) || c;
  end
  function int f(input int x, output int y);
    if (x) return 1; else return 0;
  endfunction
  generate
    if (EN) begin : g1 end
    for (g=0; g<2; g=g+1) begin : g2 end
  endgenerate
endmodule
"""


def _by_name(fm, name):
    return [s for s in fm.scopes if s.name == name]


def test_scope_kinds_found():
    fm = analyze_text(_SAMPLE, "m.sv")
    kinds = {s.kind for s in fm.scopes}
    assert "module" in kinds
    assert "always" in kinds
    assert "function" in kinds


def test_module_cyclomatic_counts_generate_only():
    # module CC must NOT absorb the always block or the function.
    fm = analyze_text(_SAMPLE, "m.sv")
    mod = _by_name(fm, "m")[0]
    assert mod.kind == "module"
    # 1 (base) + if_generate(1) + loop_generate(1) = 3
    assert mod.cyclomatic == 3
    assert mod.decision_points == 2


def test_always_block_high_complexity():
    fm = analyze_text(_SAMPLE, "m.sv")
    always = [s for s in fm.scopes if s.kind == "always"]
    assert always, "always scope should be reported"
    # 1 base + if(1)+case(1)+2 case_items + for/while/repeat/forever(4)
    #     + ternary(1) + &&(1) + ||(1) = 12
    assert always[0].cyclomatic == 12
    assert always[0].severity == "high"


def test_function_low_complexity():
    fm = analyze_text(_SAMPLE, "m.sv")
    fn = _by_name(fm, "f")[0]
    assert fn.kind == "function"
    assert fn.cyclomatic == 2  # base + one if


def test_file_cc_aggregate():
    fm = analyze_text(_SAMPLE, "m.sv")
    # total decision points across scopes: mod 2 + always 11 + f 1 = 14
    assert fm.file_cc == 15


def test_nloc_and_nesting_positive():
    fm = analyze_text(_SAMPLE, "m.sv")
    assert fm.file_nloc > 0
    always = [s for s in fm.scopes if s.kind == "always"][0]
    assert always.nesting >= 1


def test_ports_and_params_counted():
    src = "module top #(parameter int W=8) (input clk, output q); endmodule\n"
    fm = analyze_text(src, "top.sv")
    top = fm.scopes[0]
    assert top.params >= 1
    assert top.ports >= 2


def test_project_summarize():
    texts = {"a.sv": _SAMPLE, "b.sv": "module n; endmodule\n"}
    out = summarize(analyze_project(texts))
    assert out["files"] == 2
    assert out["total_cc"] == 16  # a.sv file_cc=15 + b.sv module CC=1
    assert out["hotspots"][0]["cyclomatic"] >= out["hotspots"][-1]["cyclomatic"]
    # the always block (CC 12) must be the top hotspot
    assert out["hotspots"][0]["cyclomatic"] == 12
