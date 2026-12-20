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
"""Design graph (module / interface / class / package) extraction.

Builds a directed graph of the hardware/software structure from the parse
trees:

* **nodes** -- every ``module`` / ``interface`` / ``package`` / ``class`` /
  ``program`` definition.
* **edges** --
  * ``instantiation`` -- a module/interface instantiates another (the
    enclosing container is the source, the instantiated type is the target).
  * ``extends`` -- a class extends another class.
  * ``import`` -- a scope imports a package (``import pkg::*``).

The graph powers the "class graph before / after refactoring" view: the
caller builds one graph for the pre-refactor project and one for the
post-refactor project and diffs them.

Serialised to JSON for the web UI (vis-network expects ``{nodes, edges}``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .engine import CONTAINER_KINDS, SVEngine, walk

DECL_TYPES = {
    "module_declaration",
    "interface_declaration",
    "package_declaration",
    "class_declaration",
    "program_declaration",
}
KIND_MAP = {
    "module_declaration": "module",
    "interface_declaration": "interface",
    "package_declaration": "package",
    "class_declaration": "class",
    "program_declaration": "program",
}


@dataclass
class GraphNode:
    id: str
    label: str
    kind: str
    file: str = ""
    line: int = 0
    level: int = 0       # DAG 最长路径分层（L3 分层增强）
    group: str = ""      # 聚类/折叠键 = 源文件 stem（模块折叠）


@dataclass
class GraphEdge:
    src: str
    dst: str
    kind: str  # instantiation | extends | import
    label: str = ""


@dataclass
class DesignGraph:
    nodes: Dict[str, GraphNode] = field(default_factory=dict)
    edges: List[GraphEdge] = field(default_factory=list)

    def add_node(self, node: GraphNode) -> None:
        # first definition wins (keeps a stable id when a name appears twice)
        self.nodes.setdefault(node.id, node)

    def add_edge(self, edge: GraphEdge) -> None:
        if not edge.src or not edge.dst:
            return
        if any(e.src == edge.src and e.dst == edge.dst and e.kind == edge.kind
               and e.label == edge.label for e in self.edges):
            return
        self.edges.append(edge)

    def to_json(self) -> dict:
        levels: Dict[str, int] = {}
        groups: Dict[str, List[str]] = {}
        nodes = []
        for n in self.nodes.values():
            lvl = str(getattr(n, "level", 0))
            levels[lvl] = levels.get(lvl, 0) + 1
            grp = getattr(n, "group", "") or ""
            groups.setdefault(grp, []).append(n.id)
            nodes.append({
                "id": n.id, "label": n.label, "kind": n.kind,
                "file": n.file, "line": n.line,
                "level": getattr(n, "level", 0),
                "group": grp,
            })
        return {
            "nodes": nodes,
            "edges": [
                {"from": e.src, "to": e.dst, "kind": e.kind, "label": e.label}
                for e in self.edges
            ],
            "stats": {"nodes": len(self.nodes), "edges": len(self.edges)},
            "layers": levels,
            "groups": groups,
        }


def compute_levels(g: "DesignGraph") -> Dict[str, int]:
    """Longest-path layering on the hierarchy DAG (L3 分层增强).

    Hierarchy edges = ``instantiation`` + ``extends``: the *source* is the
    parent container (placed higher), the *target* is contained (placed
    lower), so ``layer[dst] = layer[src] + 1``. ``import`` edges are
    dependency edges and excluded (a package is a container, not a level).
    Roots (no incoming hierarchy edge) start at 0. Cycles (e.g. mutual
    inheritance) are tolerated by capping relaxation at ``len(nodes)+1``
    passes, guaranteeing a finite result.
    """
    incoming: Dict[str, List[str]] = {}
    for e in g.edges:
        if e.kind in ("instantiation", "extends"):
            incoming.setdefault(e.dst, []).append(e.src)
    # Seed every declared node at level 0, then also seed any edge endpoint
    # that is referenced but not declared in the project (external / library
    # types such as UVM base classes). Without this, dangling edges like
    # ``class foo extends uvm_sequence_item`` would KeyError in the relaxation
    # loop below -- those edges are simply treated as roots (level 0).
    layer = {nid: 0 for nid in g.nodes}
    for dst, srcs in incoming.items():
        layer.setdefault(dst, 0)
        for src in srcs:
            layer.setdefault(src, 0)
    for _ in range(len(layer) + 1):
        changed = False
        for dst, srcs in incoming.items():
            for src in srcs:
                if layer[src] + 1 > layer[dst]:
                    layer[dst] = layer[src] + 1
                    changed = True
        if not changed:
            break
    return layer


def compute_groups(g: "DesignGraph") -> Dict[str, str]:
    """Cluster key for folding (L3 模块折叠).

    Each node groups by its defining file's stem (basename without
    extension). A ``.sv``/``.svh`` holding a package plus its classes thus
    collapses into one foldable unit.
    """
    out: Dict[str, str] = {}
    for nid, node in g.nodes.items():
        stem = os.path.splitext(os.path.basename(node.file or nid))[0] or nid
        out[nid] = stem
    return out


def _name_of(decl_node) -> Optional[str]:
    for c in walk(decl_node):
        if c.type in ("simple_identifier", "class_identifier",
                      "interface_identifier", "package_identifier",
                      "type_identifier"):
            return c.text.decode("utf-8", "replace")
    return None


def _enclosing_container(node):
    p = node.parent
    while p is not None:
        if p.type in CONTAINER_KINDS:
            return p
        p = p.parent
    return None


def _first_id(node) -> Optional[str]:
    for c in walk(node):
        if c.type == "simple_identifier":
            return c.text.decode("utf-8", "replace")
    return None


def build_graph(texts: Dict[str, str], engine: Optional[SVEngine] = None) -> DesignGraph:
    engine = engine or SVEngine(backend="treesitter")
    g = DesignGraph()
    for f, text in texts.items():
        tree = engine.parse(text)
        root = tree.root_node
        for n in walk(root):
            if n.type in DECL_TYPES:
                name = _name_of(n)
                if not name:
                    continue
                g.add_node(GraphNode(
                    id=name, label=name, kind=KIND_MAP[n.type],
                    file=f, line=n.start_point[0] + 1,
                ))
        # edges
        for n in walk(root):
            if n.type == "module_instantiation":
                # first child is the instantiated type (simple_identifier)
                modtype = n.children[0].text.decode("utf-8", "replace") \
                    if n.children else None
                inst = ""
                for c in n.children:
                    if c.type == "hierarchical_instance":
                        inst = _first_id(c) or ""
                        break
                parent = _enclosing_container(n)
                pname = _name_of(parent) if parent else None
                if pname and modtype:
                    g.add_edge(GraphEdge(pname, modtype, "instantiation", inst))
            elif n.type == "class_declaration":
                kids = [c.type for c in n.children]
                if "extends" in kids:
                    seen = False
                    ct = None
                    for c in n.children:
                        if c.type == "extends":
                            seen = True
                            continue
                        if seen and c.type == "class_type":
                            ct = c
                            break
                    if ct is not None:
                        parent_cls = _first_id(ct)
                        cname = _name_of(n)
                        if cname and parent_cls:
                            g.add_edge(GraphEdge(cname, parent_cls,
                                                 "extends", "extends"))
            elif n.type == "package_import_item":
                pkg = n.children[0].text.decode("utf-8", "replace") \
                    if n.children else None
                parent = _enclosing_container(n)
                pname = _name_of(parent) if parent else None
                if pname and pkg:
                    g.add_edge(GraphEdge(pname, pkg, "import", "import"))
    # L3 分层增强：为每个节点计算 level / group（供前端分层布局 + 模块折叠）
    levels = compute_levels(g)
    groups = compute_groups(g)
    for nid, node in g.nodes.items():
        node.level = levels.get(nid, 0)
        node.group = groups.get(nid, "")
    return g


def graph_diff(before: DesignGraph, after: DesignGraph) -> dict:
    """Structural diff used by the before/after view."""
    bn = set(before.nodes)
    an = set(after.nodes)
    be = {(e.src, e.dst, e.kind, e.label) for e in before.edges}
    ae = {(e.src, e.dst, e.kind, e.label) for e in after.edges}
    return {
        "added_nodes": [before.nodes[i].__dict__ if i in before.nodes
                        else after.nodes[i].__dict__ for i in (an - bn)],
        "removed_nodes": [before.nodes[i].__dict__ for i in (bn - an)],
        "added_edges": [
            {"from": s, "to": d, "kind": k, "label": l} for (s, d, k, l) in (ae - be)
        ],
        "removed_edges": [
            {"from": s, "to": d, "kind": k, "label": l} for (s, d, k, l) in (be - ae)
        ],
    }
