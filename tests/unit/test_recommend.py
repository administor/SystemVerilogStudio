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
"""Tests for the recommendation engine (svstudio.recommend)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.recommend import recommend_project, recommend_to_json
from svstudio.analysis import analyze_text

# R4: mixed blocking/non-blocking in one always
MIX = """
module m;
  always_ff @(posedge clk) begin
    a = b;
    c <= d;
  end
endmodule
"""

# R1: high cyclomatic complexity
HIGHCC = """
module h;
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
endmodule
"""

# R8: repeated instantiation of the same submodule
REPEAT = """
module leaf; endmodule
module top;
  leaf l0(); leaf l1(); leaf l2(); leaf l3();
endmodule
"""

# R6: two scopes with identical bodies (duplicated code)
DUP = """
module a;
  function int f();
    int x;
    x = 0;
    x = x + 1;
    x = x + 2;
    x = x + 3;
    x = x + 4;
    x = x + 5;
    x = x + 6;
    x = x + 7;
    x = x + 8;
    return x;
  endfunction
endmodule
module b;
  function int g();
    int x;
    x = 0;
    x = x + 1;
    x = x + 2;
    x = x + 3;
    x = x + 4;
    x = x + 5;
    x = x + 6;
    x = x + 7;
    x = x + 8;
    return x;
  endfunction
endmodule
"""


def test_r4_blocking_mix_detected():
    recs = recommend_project({"m.sv": MIX})
    assert any(r.rule == "R4" for r in recs)


def test_r1_high_cc_detected():
    recs = recommend_project({"h.sv": HIGHCC})
    r1 = [r for r in recs if r.rule == "R1"]
    assert r1, "R1 (high CC) should fire"
    assert r1[0].severity in ("high", "critical")
    assert "Strategy" in r1[0].pattern or "Extract" in r1[0].pattern


def test_r8_repeated_instantiation_detected():
    recs = recommend_project({"leaf.sv": "module leaf; endmodule\n", "top.sv": REPEAT})
    r8 = [r for r in recs if r.rule == "R8"]
    assert r8, "R8 (repeated instantiation) should fire"
    assert "generate" in r8[0].after


def test_r6_duplicate_code_detected():
    recs = recommend_project({"a.sv": DUP, "b.sv": DUP})
    r6 = [r for r in recs if r.rule == "R6"]
    assert r6, "R6 (duplicated code) should fire"
    assert "2 scopes" in r6[0].scope or "scope" in r6[0].scope


def test_recommend_to_json_shape():
    recs = recommend_project({"h.sv": HIGHCC})
    out = recommend_to_json(recs)
    assert out["count"] == len(recs)
    assert isinstance(out["recommendations"], list)
    assert all("severity" in r and "pattern" in r for r in out["recommendations"])


def test_recommend_is_deterministic_offline():
    # with no LLM configured, results are stable and pure rule-based
    texts = {"h.sv": HIGHCC, "m.sv": MIX}
    a = [r.id for r in recommend_project(texts)]
    b = [r.id for r in recommend_project(texts)]
    assert a == b
