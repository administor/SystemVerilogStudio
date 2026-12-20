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
"""Debug helper: print tree-sitter node types for a sample so we can verify
the rename classifier uses the right node types. Run after install:

    python tests/smoke/inspect_grammar.py
"""

import sys

try:
    from tree_sitter import Language, Parser
    import tree_sitter_systemverilog as _ts_sv
    lang = Language(_ts_sv.language())
except Exception as e:
    try:
        from tree_sitter_language_pack import get_language
        lang = get_language("systemverilog")
    except Exception as e2:
        print("tree-sitter unavailable:", e, e2)
        sys.exit(1)

p = Parser()
p.language = lang

SAMPLE = """
module sub(input clk, input rst, output q);
  // a comment about clk
  string s = "clk in string";
  parameter WIDTH = 8;
  wire [WIDTH-1:0] bus;
  assign q = clk;
  function int f(input en); return en; endfunction
endmodule

module top;
  reg clk;
  sub u_sub(.clk(clk));
endmodule
"""


def walk(n, depth=0):
    print("  " * depth + f"{n.type}  [{n.start_byte}:{n.end_byte}]  {n.text[:30]!r}")
    for c in n.children:
        walk(c, depth + 1)


tree = p.parse(SAMPLE.encode())
print("=== FULL TREE ===")
walk(tree.root_node)
