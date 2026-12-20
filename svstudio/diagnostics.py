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
"""Static diagnostics for SystemVerilog sources (L2 real-time diagnostics).

``collect_diagnostics`` is a *pure* function (no LSP machinery) so it can be
unit-tested directly and reused by both:
  * the LSP server (``server.py`` -> ``textDocument/publishDiagnostics``), and
  * the web IDE (``webapp.py`` -> ``POST /api/diagnostics`` -> Monaco markers).

Two diagnostic families are produced today:

1. **Syntax errors** -- tree-sitter ``ERROR`` / missing nodes. These are
   rock-solid: if the grammar rejects a span, we flag it.
2. **Unknown type / package references** -- semantic, cross-file, *low false
   positive*:
     * a ``module``/``interface``/``program`` instantiation whose type name is
       not a builtin primitive and not defined anywhere in the project index
       ("Unknown module type 'foo' (not defined in project)"), and
     * a ``pkg::member`` reference where ``pkg`` is a known package but
       ``member`` is not one of its indexed members.

A full type system (``pyslang``) would extend family (2); the heuristics here
are deliberately conservative to avoid noisy false positives.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .engine import TreeSitterBackend, _is_type_id, _is_value_id, _text, walk
from .util import norm_path

SEVERITY_ERROR = 1
SEVERITY_WARNING = 2

# SystemVerilog primitive / builtin types that never need a project definition.
_BUILTIN_TYPES = {
    "logic", "reg", "wire", "bit", "byte", "shortint", "int", "integer",
    "longint", "shortreal", "real", "realtime", "time", "signed", "unsigned",
    "string", "event", "chandle", "void", "var", "tri", "tri0", "tri1",
    "wor", "wand", "supply0", "supply1", "triand", "trior", "uwire",
    "genvar", "virtual", "type", "void",
}

# Instantiation node types whose *first type-identifier child* names the
# instantiated module/interface/program.
_INSTANTIATION_NODES = {
    "module_instantiation", "interface_instantiation", "program_instantiation",
}
_TYPE_ID_NODES = {
    "type_identifier", "class_identifier", "interface_identifier",
    "package_identifier", "net_type_identifier", "type_reference",
}


@dataclass
class Diagnostic:
    line: int          # 1-based
    col: int           # 1-based
    end_line: int      # 1-based
    end_col: int       # 1-based
    severity: int      # SEVERITY_ERROR / SEVERITY_WARNING
    message: str
    source: str = "svstudio"


def _span_to_pos(text: str, start: int, end: int):
    """Map byte offsets to (sline, scol, eline, ecol), 1-based."""
    sb = text.encode("utf-8")
    s_pref = sb[:start]
    s_line = s_pref.count(b"\n")
    s_last = s_pref.rfind(b"\n")
    s_col = len(s_pref) - (s_last + 1)
    e_pref = sb[:end]
    e_line = e_pref.count(b"\n")
    e_last = e_pref.rfind(b"\n")
    e_col = len(e_pref) - (e_last + 1)
    # Clamp columns to >=1.
    s_col = max(1, s_col + 1)
    e_col = max(1, e_col + 1)
    return s_line + 1, s_col, e_line + 1, e_col


def _instantiation_type_name(node) -> Optional[str]:
    """First type-identifier child of an instantiation node."""
    for c in node.children:
        if c.type in _TYPE_ID_NODES:
            return _text(c)
    # Fallback: any direct identifier child that isn't the instance name.
    for c in node.children:
        if c.type.endswith("identifier") and c.type != "instance_identifier":
            return _text(c)
    return None


def collect_diagnostics(text: str, index=None) -> List[Diagnostic]:
    """Return diagnostics for ``text``.

    ``index`` is an optional :class:`svstudio.index.SymbolIndex`; when present,
    semantic (family-2) diagnostics are emitted. Without it, only syntax
    errors (family-1) are produced.
    """
    engine = TreeSitterBackend()
    tree = engine.parse(text)
    diags: List[Diagnostic] = []

    # --- Family 1: syntax errors ---------------------------------------
    for n in walk(tree.root_node):
        is_err = n.type == "ERROR" or getattr(n, "is_missing", False)
        if not is_err:
            continue
        start, end = n.start_byte, max(n.end_byte, n.start_byte + 1)
        sline, scol, eline, ecol = _span_to_pos(text, start, end)
        if getattr(n, "is_missing", False):
            msg = f"Syntax error: missing '{_text(n) or '<token>'}'"
        else:
            msg = "Syntax error"
        diags.append(Diagnostic(sline, scol, eline, ecol,
                                SEVERITY_ERROR, msg))

    # --- Family 2: semantic (requires index) --------------------------
    if index is not None:
        # Unknown module/interface/program instantiations.
        for n in walk(tree.root_node):
            if n.type not in _INSTANTIATION_NODES:
                continue
            tname = _instantiation_type_name(n)
            if not tname:
                continue
            if tname in _BUILTIN_TYPES:
                continue
            if index.lookup_type(tname) is not None:
                continue
            start, end = n.start_byte, max(n.end_byte, n.start_byte + 1)
            sline, scol, eline, ecol = _span_to_pos(text, start, end)
            diags.append(Diagnostic(
                sline, scol, eline, ecol, SEVERITY_WARNING,
                f"Unknown module type '{tname}' (not defined in project)",
            ))

        # Unknown package members: pkg::member where pkg is known but member
        # is not one of its indexed members. ``pkg::member`` parses as a
        # subroutine/method call node with a ``::`` child, so we locate the
        # ``::`` node and read the package (left identifier) and member (right
        # identifier) from its siblings.
        for dnode in walk(tree.root_node):
            if dnode.type != "::":
                continue
            parent = dnode.parent
            if parent is None:
                continue
            kids = parent.children
            i = kids.index(dnode)

            def _ids(segment):
                out = []
                for node in segment:
                    for c in walk(node):
                        if _is_value_id(c.type) or _is_type_id(c.type):
                            out.append(_text(c))
                return out

            left_ids = _ids(kids[:i])
            right_ids = _ids(kids[i + 1:])
            if not left_ids or not right_ids:
                continue
            pkg = left_ids[-1]      # closest identifier on the left
            member = right_ids[0]   # closest identifier on the right
            if not index.is_known_package(pkg):
                continue
            if index.lookup_package_member(pkg, member) is not None:
                continue
            start, end = dnode.start_byte, max(dnode.end_byte, dnode.start_byte + 1)
            sline, scol, eline, ecol = _span_to_pos(text, start, end)
            diags.append(Diagnostic(
                sline, scol, eline, ecol, SEVERITY_WARNING,
                f"Unknown member '{member}' in package '{pkg}'",
            ))

    diags.sort(key=lambda d: (d.line, d.col))
    return diags
