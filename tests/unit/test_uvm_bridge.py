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
"""Unit tests for the iverilog UVM-bridge transpiler.

The bridge lowers a UVM *subset* into iverilog-legal SystemVerilog. These
tests lock the lowering invariants that the manual "it compiles and prints
UVM TEST PASSED" smoke test cannot catch on its own:

* ``rand`` is stripped, ``constraint`` blocks are removed (iverilog has no
  constraint solver);
* ``__draw`` / ``__check`` / ``randomize`` / ``randomize_with`` methods are
  injected into each randomized class;
* classes are **lifted to file scope** (iverilog 12 rejects a class as a
  module item) and the RNG runtime is likewise at file scope;
* `` `uvm_info `` / `` `uvm_error `` expand to ``$display`` *with* a trailing
  ``;`` (UVM bakes the ``;`` into the macro body; our expansion must too,
  otherwise the statement is left dangling);
* ``randomize() with {E}`` is rewritten to ``randomize_with()`` and ``E`` is
  planted into the class's ``__con_with`` predicate (evaluated lazily *after*
  each draw, matching SV semantics).
"""

from __future__ import annotations

import os
import re
import shutil

from svstudio.tools.uvm_bridge.uvm_bridge import transpile

_HERE = os.path.dirname(os.path.abspath(__file__))
_LITE = os.path.normpath(os.path.join(
    _HERE, "..", "..", "svstudio", "selftest", "fixtures",
    "uart_uvm_lite", "uart_uvm_lite.sv",
))


def _load() -> str:
    with open(_LITE, encoding="utf-8") as fh:
        return fh.read()


def test_rand_keyword_stripped():
    out = transpile(_load())
    # The `rand` *qualifier* must be gone (it may still appear inside comments
    # and in `randomize`, which is fine).
    assert "rand bit" not in out
    assert not re.search(r"\brand\s+(bit|logic|integer|reg|byte|shortint|int)\b", out)


def test_constraint_blocks_removed():
    out = transpile(_load())
    # A constraint *declaration* (constraint NAME { ... }) must be gone. The
    # word "constraint" may still appear in comments -- that's harmless.
    assert not re.search(r"constraint\s+[A-Za-z_]\w*\s*\{", out)


def test_randomize_methods_injected():
    out = transpile(_load())
    assert "__draw" in out
    assert "__check" in out
    assert "function bit randomize();" in out
    assert "function bit randomize_with();" in out


def test_classes_lifted_above_module_top():
    out = transpile(_load())
    cls = out.find("class packet")
    mod = out.find("module top;")
    assert cls != -1 and mod != -1, "both class packet and module top must exist"
    assert cls < mod, "classes must be lifted to file scope, above module top"


def test_no_class_inside_module_top_body():
    out = transpile(_load())
    mt = out.find("module top;")
    me = out.find("endmodule", mt)
    body = out[mt:me]
    assert "class " not in body, "iverilog rejects classes as module items"


def test_rng_injected_at_file_scope():
    out = transpile(_load())
    assert "__uvm_rng" in out
    assert "__uvm_r8" in out


def test_macros_expanded_with_trailing_semicolon():
    out = transpile(_load())
    # No macro *invocation* (`uvm_info( / `uvm_error() remains; the `define
    # header (uppercase, with `define) is expected and fine.
    assert "`uvm_info(" not in out
    assert "`uvm_error(" not in out
    assert '$display("[UVM_INFO]' in out
    assert '$display("[UVM_ERROR]' in out
    # The macro body must supply its own ';' (UVM does), so a user who omits
    # it still gets a complete statement.
    assert (
        '$display("[UVM_INFO] %s | %s", "TOP", "UART UVM-lite environment starting");'
        in out
    )


def test_randomize_with_is_lowered_and_predicate_planted():
    src = """
class pkt;
  rand bit [7:0] a;
  constraint c { a > 5; }
endclass
module top;
  initial begin
    pkt p; p = new();
    if (p.randomize() with { a < 10; }) begin
      $display("ok a=%0d", p.a);
    end
    $finish;
  end
endmodule
"""
    out = transpile(src)
    assert "randomize_with()" in out, "randomize() with must become randomize_with()"
    assert "randomize() with" not in out
    # The predicate is folded into __con_with and evaluated lazily.
    assert "(a < 10)" in out, "with-predicate must be planted into __con_with"


def test_parens_inside_string_literal_not_truncated():
    """A diagnostic message containing parentheses (e.g. "packet randomize()
    failed") must survive macro expansion intact -- the balanced-paren scanner
    must not cut the argument at the inner '('."""
    src = """
module top;
  initial begin
    `uvm_error("TOP", "packet randomize() failed")
    $finish;
  end
endmodule
"""
    out = transpile(src)
    assert '"packet randomize() failed"' in out, "string with parens was truncated"
    assert '$display("[UVM_ERROR] %s | %s", "TOP", "packet randomize() failed");' in out


def test_full_pipeline_passes_on_iverilog():
    """End-to-end guard: transpile the lite fixture, compile + run on the real
    iverilog, and require the UVM verdict. Skipped where iverilog is absent."""
    if shutil.which("iverilog") is None or shutil.which("vvp") is None:
        import pytest
        pytest.skip("iverilog/vvp not available on PATH")
    import subprocess
    import tempfile

    lowered = transpile(_load())
    work = tempfile.mkdtemp(prefix="uvm_bridge_t_")
    svp = os.path.join(work, "lowered.sv")
    vvp = os.path.join(work, "lowered.vvp")
    with open(svp, "w", encoding="utf-8") as fh:
        fh.write(lowered)
    c = subprocess.run(
        ["iverilog", "-g2012", "-o", vvp, svp],
        capture_output=True, text=True, timeout=300,
    )
    assert c.returncode == 0, c.stderr
    r = subprocess.run(["vvp", vvp], capture_output=True, text=True, timeout=120)
    assert "UVM TEST PASSED" in r.stdout, r.stdout + r.stderr
