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
"""Tests for the design graph builder (svstudio.graph)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.graph import build_graph, graph_diff

PKG = """
package p;
  class animal;
    virtual function void speak(); endfunction
  endclass
  class dog extends animal;
    function void speak(); endfunction
  endclass
endpackage
"""

SUB = "module sub(input clk, output q); assign q=clk; endmodule\n"
TOP = """
module top;
  import p::*;
  reg clk;
  sub u_sub(.clk(clk));
  sub u_sub2(.clk(clk));
endmodule
"""


def _project():
    return {"p.sv": PKG, "sub.sv": SUB, "top.sv": TOP}


def test_nodes_discovered():
    g = build_graph(_project())
    ids = set(g.nodes)
    assert {"sub", "top", "p", "animal", "dog"} <= ids
    assert g.nodes["sub"].kind == "module"
    assert g.nodes["animal"].kind == "class"
    assert g.nodes["p"].kind == "package"


def test_instantiation_edges():
    g = build_graph(_project())
    inst = [e for e in g.edges if e.kind == "instantiation"]
    # top instantiates sub twice (u_sub, u_sub2)
    top_sub = [e for e in inst if e.src == "top" and e.dst == "sub"]
    assert len(top_sub) == 2
    labels = {e.label for e in top_sub}
    assert labels == {"u_sub", "u_sub2"}


def test_extends_and_import_edges():
    g = build_graph(_project())
    ext = [e for e in g.edges if e.kind == "extends"]
    assert any(e.src == "dog" and e.dst == "animal" for e in ext)
    imp = [e for e in g.edges if e.kind == "import"]
    assert any(e.src == "top" and e.dst == "p" for e in imp)


def test_graph_stats():
    g = build_graph(_project())
    j = g.to_json()
    assert j["stats"]["nodes"] == 5
    assert j["stats"]["edges"] == 4  # 2 inst + 1 extends + 1 import


def test_before_after_diff_on_rename():
    before = build_graph(_project())
    # simulate renaming module `sub` -> `sub_new` everywhere
    after_texts = {
        "p.sv": PKG,
        "sub.sv": SUB.replace("module sub", "module sub_new"),
        "top.sv": TOP.replace("sub u_sub", "sub_new u_sub").replace(
            "sub u_sub2", "sub_new u_sub2"),
    }
    after = build_graph(after_texts)
    d = graph_diff(before, after)
    assert any(n["id"] == "sub" for n in d["removed_nodes"])
    assert any(n["id"] == "sub_new" for n in d["added_nodes"])
    # both instantiation edges (u_sub, u_sub2) are removed and re-added
    removed = {(e["from"], e["to"]) for e in d["removed_edges"]}
    added = {(e["from"], e["to"]) for e in d["added_edges"]}
    assert ("top", "sub") in removed
    assert ("top", "sub_new") in added


def test_levels_dag_longest_path():
    g = build_graph(_project())
    # roots (no incoming instantiation/extends edge) -> 0
    assert g.nodes["top"].level == 0   # top-level module
    assert g.nodes["dog"].level == 0   # root class (extends animal, not extended)
    assert g.nodes["p"].level == 0     # package (import target, ignored for layering)
    # sub is instantiated by top -> +1
    assert g.nodes["sub"].level == 1
    # animal is extended by dog -> +1
    assert g.nodes["animal"].level == 1
    j = g.to_json()
    assert j["layers"] == {"0": 3, "1": 2}


def test_groups_by_source_file():
    g = build_graph(_project())
    j = g.to_json()
    # p.sv holds package p + classes animal/dog; sub.sv holds sub; top.sv holds top
    assert set(j["groups"]["p"]) == {"p", "animal", "dog"}
    assert j["groups"]["sub"] == ["sub"]
    assert j["groups"]["top"] == ["top"]
    # every node carries its group
    assert g.nodes["animal"].group == "p"
    assert g.nodes["sub"].group == "sub"


def test_to_json_enrich_backward_compatible():
    g = build_graph(_project())
    j = g.to_json()
    # nodes/edges/stats shape preserved (existing consumers rely on these)
    assert j["stats"] == {"nodes": 5, "edges": 4}
    n = {x["id"]: x for x in j["nodes"]}
    assert set(n) == {"sub", "top", "p", "animal", "dog"}
    # new fields present on every node
    for x in j["nodes"]:
        assert "level" in x and "group" in x
    # edges keep from/to/kind/label
    assert all({"from", "to", "kind", "label"} <= set(e) for e in j["edges"])


def test_levels_handle_acyclic_relaxation():
    # mutually-extending classes must still get finite (capped) levels
    cyclic = {
        "a.sv": "class a extends b; endclass\nclass b extends a; endclass\n",
    }
    g = build_graph(cyclic)
    assert g.nodes["a"].level >= 0 and g.nodes["b"].level >= 0
    # bounded: within len(nodes)+1 of each other at most
    assert abs(g.nodes["a"].level - g.nodes["b"].level) <= 1
