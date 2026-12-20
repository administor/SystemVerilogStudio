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
"""Code complexity & size metrics for SystemVerilog.

Tree-sitter based, no elaboration required. Provides per-scope (module /
interface / package / class / program / function / task / always block)
metrics that feed the complexity report, the before/after comparison and the
refactoring recommendations:

* **Cyclomatic complexity** (McCabe, CC) -- ``1 +`` number of independent
  decision points in the scope. Decision points counted:
  - ``if`` / ``else if`` (``conditional_statement``)
  - ``case`` statement (+ one per non-``default`` ``case_item``)
  - loops ``for`` / ``while`` / ``repeat`` / ``forever`` (``loop_statement``)
  - ternary ``?:`` (``conditional_expression``)
  - boolean operators ``&&`` / ``||``
  - generate ``if`` / ``case`` / ``for`` (``*_generate_construct``)
* **NLOC** -- non-comment, non-blank lines of code.
* **Nesting depth** -- maximum nesting of control structures.
* **Port / parameter counts**, **start/end line**.

Severity thresholds (industry-common) are exposed so the UI can colour-code
them: CC > 10 = high, CC > 20 = very high.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .engine import walk
from .symbols import SymbolKind

# Scope node types that get their own metric block.
SCOPE_TYPES = {
    "module_declaration",
    "interface_declaration",
    "package_declaration",
    "class_declaration",
    "program_declaration",
    "function_declaration",
    "task_declaration",
    "always_construct",
}

# Control-flow node types that each add +1 to cyclomatic complexity.
# NOTE: a ``generate if`` parses as BOTH ``conditional_generate_construct``
# (wrapper) and ``if_generate_construct`` (the real decision) -- we only count
# the specific construct to avoid double counting.
_DECISION_TYPES = {
    "conditional_statement",
    "case_statement",
    "loop_statement",
    "conditional_expression",
    "if_generate_construct",
    "loop_generate_construct",
    "case_generate_construct",
}

_CONTROL_TYPES = _DECISION_TYPES | {"case_item"}

_COMMENT_RE = re.compile(r"/\*.*?\*/|//[^\n]*", re.DOTALL)


def _strip_comments(text: str) -> str:
    return _COMMENT_RE.sub("", text)


def _nloc(text: str) -> int:
    cleaned = _strip_comments(text)
    return sum(1 for ln in cleaned.splitlines() if ln.strip())


def _weight(node) -> int:
    """Cyclomatic contribution of a single node (not its descendants)."""
    t = node.type
    if t in _DECISION_TYPES:
        return 1
    if t == "case_item":
        # a `default` branch is not an extra path
        if any(c.type == "default" for c in node.children):
            return 0
        return 1
    # Boolean short-circuit operators (&& / ||) are direct children of an
    # `expression` node in this grammar (there is no `binary_expression`
    # node type). Each one adds an independent path.
    if t in ("expression", "binary_expression"):
        return sum(1 for c in node.children if c.type in ("&&", "||"))
    return 0


def _is_control(node) -> bool:
    return node.type in _CONTROL_TYPES


def _cc_in_scope(scope_node) -> int:
    """Local cyclomatic complexity: 1 + decision points strictly inside this
    scope (descending into child statements but stopping at nested scopes so
    that, e.g., a module's CC does not absorb its functions')."""

    def rec(node) -> int:
        total = 0
        for child in node.children:
            if child.type in SCOPE_TYPES:
                # nested function/task/always -> counted as its own scope
                continue
            total += _weight(child) + rec(child)
        return total

    return 1 + rec(scope_node)


def _nesting_in_scope(scope_node, depth: int = 0) -> int:
    best = depth
    for child in scope_node.children:
        if child.type in SCOPE_TYPES:
            continue
        if _is_control(child):
            best = max(best, _nesting_in_scope(child, depth + 1))
        else:
            best = max(best, _nesting_in_scope(child, depth))
    return best


_SCOPE_KIND = {
    "module_declaration": "module",
    "interface_declaration": "interface",
    "package_declaration": "package",
    "class_declaration": "class",
    "program_declaration": "program",
    "function_declaration": "function",
    "task_declaration": "task",
    "always_construct": "always",
}


@dataclass
class ScopeMetrics:
    name: str
    kind: str
    cyclomatic: int
    nloc: int
    nesting: int
    ports: int = 0
    params: int = 0
    decision_points: int = 0
    start_line: int = 0
    end_line: int = 0
    file: str = ""

    @property
    def severity(self) -> str:
        if self.cyclomatic > 20:
            return "critical"
        if self.cyclomatic > 10:
            return "high"
        if self.cyclomatic > 6:
            return "medium"
        return "low"


@dataclass
class FileMetrics:
    file: str
    scopes: List[ScopeMetrics] = field(default_factory=list)

    @property
    def file_cc(self) -> int:
        """Aggregate CC of the file = 1 + total decision points."""
        return 1 + sum(s.decision_points for s in self.scopes)

    @property
    def file_nloc(self) -> int:
        return sum(s.nloc for s in self.scopes)

    @property
    def worst(self) -> Optional[ScopeMetrics]:
        return max(self.scopes, key=lambda s: s.cyclomatic) if self.scopes else None


def _count_ports(scope_node) -> int:
    n = 0
    for c in walk(scope_node):
        if c.type in ("ansi_port_declaration", "tf_port_item"):
            n += 1
    return n


def _count_params(scope_node) -> int:
    n = 0
    for c in walk(scope_node):
        if c.type in ("parameter_port_declaration", "parameter_declaration"):
            n += 1
    return n


def _scope_name(scope_node, kind: str) -> str:
    # The first identifier descendant is the definition name.
    for c in walk(scope_node):
        if c.type in ("simple_identifier", "class_identifier",
                      "interface_identifier", "package_identifier",
                      "type_identifier"):
            return c.text.decode("utf-8", "replace")
    # always blocks have no name -> use the always keyword
    if kind == "always":
        return "always"
    return "<anon>"


def analyze_text(text: str, file: str = "") -> FileMetrics:
    from .engine import SVEngine

    engine = SVEngine(backend="treesitter")
    tree = engine.parse(text)
    fm = FileMetrics(file=file)
    for node in walk(tree.root_node):
        if node.type not in SCOPE_TYPES:
            continue
        kind = _SCOPE_KIND[node.type]
        name = _scope_name(node, kind)
        full_text = node.text.decode("utf-8", "replace")
        sm = ScopeMetrics(
            name=name,
            kind=kind,
            cyclomatic=_cc_in_scope(node),
            nloc=_nloc(full_text),
            nesting=_nesting_in_scope(node),
            ports=_count_ports(node) if kind in ("module", "interface", "function", "task") else 0,
            params=_count_params(node),
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            file=file,
        )
        # decision_points is the local CC minus the base 1
        sm.decision_points = sm.cyclomatic - 1
        fm.scopes.append(sm)
    return fm


def analyze_project(texts: Dict[str, str]) -> Dict[str, FileMetrics]:
    return {f: analyze_text(t, f) for f, t in texts.items()}


def summarize(metrics: Dict[str, FileMetrics]) -> dict:
    total_cc = sum(fm.file_cc for fm in metrics.values())
    total_nloc = sum(fm.file_nloc for fm in metrics.values())
    worst: List[ScopeMetrics] = []
    for fm in metrics.values():
        worst.extend(fm.scopes)
    worst.sort(key=lambda s: s.cyclomatic, reverse=True)
    return {
        "files": len(metrics),
        "total_nloc": total_nloc,
        "total_cc": total_cc,
        "scope_count": sum(len(fm.scopes) for fm in metrics.values()),
        "hotspots": [
            {
                "file": s.file,
                "name": s.name,
                "kind": s.kind,
                "cyclomatic": s.cyclomatic,
                "nloc": s.nloc,
                "nesting": s.nesting,
                "severity": s.severity,
                "line": s.start_line,
            }
            for s in worst[:20]
        ],
    }
