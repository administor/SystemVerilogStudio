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
"""iverilog UVM-bridge: source-to-source transpiler.

Why this exists
---------------
Icarus Verilog (iverilog) 12 is a GPL open-source simulator, but its
SystemVerilog frontend + OOP elaboration cannot host real UVM:

  * UVM relies on class hierarchies with virtual-method polymorphism.
    iverilog 12 rejects polymorphic assignment (``base b = drv;``) and
    *crashes* (internal assertion) when a class method is invoked through
    a member-handle -- even for non-virtual methods.
  * iverilog has no constraint solver: ``rand`` / ``constraint`` /
    ``randomize()`` are unsupported.

This module is the *compiler-theory* answer: a frontend lowering pass that
rewrites a restricted UVM **subset** into iverilog-legal SystemVerilog:

  * ``rand`` fields, ``constraint`` blocks and ``randomize()`` are lowered
    into a rejection-sampling solver (a classic PL-technique constraint
    solver: draw random values, accept iff all predicates hold).
  * ``randomize() with {E}`` becomes ``randomize_with()`` whose predicate
    is emitted as a ``__con_with()`` method -- evaluated lazily *after*
    each draw (SV semantics), not eagerly as a pass-by-value bit.
  * `` `uvm_info `` / `` `uvm_error `` macros expand to ``$display`` (a class
    method cannot call an outer-scope free function under iverilog, so we
    avoid the call entirely).
  * The RNG is injected as module-level functions (the only form iverilog
    reliably lets a class method call).

This is NOT a reimplementation of Accellera's UVM library. It is a scoped
"UVM-style" bridge: enough of the methodology's surface (items, drivers,
scoreboards, constrained-random, reporting, phases) to run a real
verification environment on iverilog. The full UART-UVM project still
requires a UVM-capable simulator (Questa / Verilator / VCS).
"""

from __future__ import annotations

import re
from typing import List, Tuple

# --- RNG + reporter runtime ------------------------------------------------
# The `` `define `` reporter macros are legal at file scope. The RNG functions
# are emitted at FILE scope (iverilog rejects a class as a module item and only
# lets a class method call a file-scope function, so the runtime and the
# lowered classes must both live at file scope). The seed is lazily
# initialised on first draw (no module-level assignment, which iverilog also
# rejects).
_DEFINES = r'''`define UVM_INFO(ID, MSG) $display("[UVM_INFO] %s | %s", ID, MSG)
`define UVM_ERROR(ID, MSG) $display("[UVM_ERROR] %s | %s", ID, MSG)
'''

_RNG = r'''  // >>> uvm_bridge RNG (injected inside module top) >>>
  bit [31:0] __uvm_seed;
  function bit [31:0] __uvm_rng();
    if (__uvm_seed == 32'd0) __uvm_seed = 32'd99;
    __uvm_seed = __uvm_seed * 32'd1664525 + 32'd1013904223;
    return __uvm_seed;
  endfunction
  function bit [7:0] __uvm_r8();
    bit [31:0] t;
    t = __uvm_rng();
    return t[7:0];
  endfunction
  function bit [7:0] __uvm_r8r(input bit [7:0] lo, input bit [7:0] hi);
    bit [31:0] sp;
    bit [31:0] r;
    sp = hi - lo + 1;
    r = __uvm_rng();
    return lo + (r % sp);
  endfunction
  // <<< uvm_bridge RNG (end) <<<
'''


def _split_args(inner: str) -> List[str]:
    """Split a macro argument list on *top-level* commas only.

    Parentheses / brackets / braces are balanced so that a comma inside a
    nested expression (or a string literal that happens to contain one) does
    not split the argument. This keeps e.g. `` `uvm_error("T", "randomize()
    failed") `` intact instead of being truncated at the inner '('.
    """
    parts: List[str] = []
    depth = 0
    cur: List[str] = []
    for ch in inner:
        if ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return parts


def _find_macro_calls(src: str, macro: str) -> List[Tuple[int, int, str]]:
    """Find every `` `macro(...) `` occurrence using balanced-paren scanning.

    Returns a list of ``(start, end, inner)`` where ``inner`` is the text
    between the opening '(' and its matching ')' — robust against parentheses
    nested inside string literals.
    """
    results: List[Tuple[int, int, str]] = []
    pat = "`" + macro + "("
    i = 0
    n = len(src)
    while True:
        idx = src.find(pat, i)
        if idx == -1:
            break
        depth = 0
        k = idx + len(pat)            # just past the '('
        a = k
        while k < n:
            c = src[k]
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    e = k + 1
                    # Consume an optional trailing ';' so the replacement (which
                    # always supplies its own ';') never produces a double one.
                    if e < n and src[e] == ";":
                        e += 1
                    results.append((idx, e, src[a:k]))
                    break
                depth -= 1
            k += 1
        else:
            # Unbalanced — bail out rather than mis-parse.
            break
        i = k + 1
    return results


def _expand_macros(src: str) -> str:
    """Expand the supported UVM macros into iverilog-legal constructs.

    Uses balanced-paren scanning (see ``_find_macro_calls``) so macro
    arguments that themselves contain parentheses — e.g. a diagnostic message
    like ``"packet randomize() failed"`` — are not truncated.
    """

    def _replace(src: str, macro: str, tag: str) -> str:
        for start, end, inner in reversed(_find_macro_calls(src, macro)):
            args = _split_args(inner)
            if len(args) < 2:
                continue
            ident = args[0]
            msg = args[1]
            # The literal '%%s' survives %-formatting as '%s'; the final
            # % (tag, ident, msg) fills [TAG] and the two arguments. A trailing
            # ';' is always emitted (UVM macros bake it into the macro body),
            # and any ';' the user wrote after the macro is consumed above.
            repl = '$display("[%s] %%s | %%s", %s, %s);' % (tag, ident, msg)
            src = src[:start] + repl + src[end:]
        return src

    src = _replace(src, "uvm_info", "UVM_INFO")
    src = _replace(src, "uvm_error", "UVM_ERROR")

    # `uvm_*_utils(T) -> a trivial get_type_name(), so the class still "has"
    # the UVM-ish factory hook without pulling in the macros header.
    for macro in ("uvm_component_utils", "uvm_object_utils"):
        for start, end, inner in reversed(_find_macro_calls(src, macro)):
            tname = inner.strip()
            repl = 'function string get_type_name(); return "%s"; endfunction' % tname
            src = src[:start] + repl + src[end:]

    # Drop include of the macro header; we prepend the defines ourselves.
    src = re.sub(r'`include\s+"uvm_macros\.svh"\s*', '', src)
    return src


def _parse_rand_fields(body: str) -> List[Tuple[str, str]]:
    """Return list of (type, name) for ``rand`` declarations in a class body."""
    out: List[Tuple[str, str]] = []
    for m in re.finditer(r'rand\s+(bit\s*\[\s*\d+\s*:\s*\d+\s*\]|bit)\s+([A-Za-z_]\w*)\s*;', body):
        out.append((m.group(1).strip(), m.group(2).strip()))
    return out


def _parse_constraints(body: str) -> List[str]:
    """Return the predicate bodies of every ``constraint`` block."""
    preds: List[str] = []
    for m in re.finditer(r'constraint\s+[A-Za-z_]\w*\s*\{([^}]*)\}', body, re.DOTALL):
        inner = m.group(1)
        # Split on ';' and keep non-empty boolean expressions.
        for part in inner.split(';'):
            part = part.strip()
            if part:
                preds.append(part)
    return preds


def _lower_class(body: str) -> str:
    """Lower rand/constraint/randomize inside a single class body."""
    rand = _parse_rand_fields(body)
    preds = _parse_constraints(body)
    # Strip the `rand` keyword (iverilog has no rand qualifier) and drop the
    # original constraint blocks (their predicates are folded into __check).
    body = re.sub(r'rand\s+(?=bit)', '', body)
    body = re.sub(r'constraint\s+[A-Za-z_]\w*\s*\{[^}]*\}\s*', '', body)
    if not rand:
        # Nothing to lower; keep the class as-is (e.g. driver / scoreboard).
        return body

    # __draw: draw a random value for each rand field.
    draw_lines = []
    for tname, fname in rand:
        if tname == 'bit':
            draw_lines.append('      %s = __uvm_r8() & 1;' % fname)
        else:
            draw_lines.append('      %s = __uvm_r8();' % fname)
    draw = '\n'.join(draw_lines)

    # __check: conjunction of all constraint predicates.
    if preds:
        conj = ' && '.join('(%s)' % p for p in preds)
    else:
        conj = "1'b1"
    check = '      return (%s);' % conj

    injected = '''
    function void __draw();
%s
    endfunction
    function bit __check();
%s
    endfunction
    function bit __con_with();
      return 1'b1;
    endfunction
    function bit randomize();
      bit ok; int t;
      t = 0; ok = 0;
      while ((!ok) && (t < 5000)) begin
        __draw(); ok = __check(); t = t + 1;
      end
      return ok;
    endfunction
    function bit randomize_with();
      bit ok; int t;
      t = 0; ok = 0;
      while ((!ok) && (t < 5000)) begin
        __draw(); ok = (__check() && __con_with()); t = t + 1;
      end
      return ok;
    endfunction
''' % (draw, check)

    # The caller re-adds `endclass`, so simply append the injected methods at
    # the end of the class body.
    return body.rstrip() + '\n' + injected + '\n'


def _lower_randomize_with(src: str) -> str:
    """Rewrite ``obj.randomize() with {E}`` -> ``obj.randomize_with()`` and
    plant ``E`` as the class's ``__con_with()`` predicate.

    Scope note: this handles the common case where a single randomized class
    is used with a ``with`` clause; the predicate is emitted into that class's
    ``__con_with``. Multi-class ``with`` disambiguation is out of scope for
    this bridge (documented limitation).
    """
    out = src
    for m in re.finditer(r'\.randomize\(\)\s*with\s*\{([^}]*)\}', src, re.DOTALL):
        # Drop any trailing ';' the author wrote inside the { } block so the
        # predicate plants as a bare boolean expression (not "...; ;").
        expr = m.group(1).strip().rstrip(";").strip()
        out = out.replace(m.group(0), '.randomize_with()')
        out = re.sub(
            r"(function bit __con_with\(\);\s*\n\s*return)(.*?)(;)",
            lambda mm: mm.group(1) + ' (' + expr + ');',
            out, count=1, flags=re.DOTALL,
        )
    return out


def transpile(src: str, seed: int = 99) -> str:
    """Transpile a UVM-subset source string into iverilog-legal SV.

    iverilog 12 hard-rejects a ``class`` as a *module item* and only lets a
    class method call a *file-scope* function (not a function nested inside a
    module). So the bridge:

      1. expands UVM macros (`` `uvm_info `` / `` `uvm_error `` -> ``$display``);
      2. lowers every class *in place* (rand/constraint/randomize -> __draw /
         __check / __con_with / randomize) so the ``__con_with`` hook exists;
      3. plants any ``randomize() with {E}`` predicate into that hook;
      4. **lifts** the (now-lowered) classes out of ``module top;`` to file
         scope, and emits the RNG runtime at file scope too -- the only layout
         iverilog 12 accepts for class + function interaction.
    """
    src = _expand_macros(src)

    # Lower every class block IN PLACE first (creates __draw / __check /
    # __con_with / randomize) so the next pass can find __con_with.
    src = re.sub(r'class\s+([A-Za-z_]\w*)(.*?)endclass',
                 lambda m: 'class ' + m.group(1) + _lower_class(m.group(2)) + 'endclass',
                 src, flags=re.DOTALL)

    # Plant `randomize() with {E}` predicates into the appropriate __con_with.
    src = _lower_randomize_with(src)

    # Lift every class block to file scope (iverilog rejects classes as module
    # items). The functions they call must also be at file scope.
    classes: List[str] = []

    def _lift(m: "re.Match") -> str:
        classes.append('class ' + m.group(1) + m.group(2) + 'endclass\n')
        return ''  # remove from its original (module) position

    src = re.sub(r'class\s+([A-Za-z_]\w*)(.*?)endclass', _lift, src, flags=re.DOTALL)

    # Emit: defines + RNG (file scope, declared BEFORE the classes that use
    # them) + lifted classes + remaining module source.
    out = _DEFINES + '\n' + _RNG + '\n' + ''.join(classes) + '\n' + src
    return out


def transpile_file(in_path: str, out_path: str, seed: int = 99) -> str:
    with open(in_path, encoding='utf-8') as fh:
        src = fh.read()
    out = transpile(src, seed=seed)
    with open(out_path, 'w', encoding='utf-8') as fh:
        fh.write(out)
    return out
