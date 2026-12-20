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
"""Unit tests for the project-wide semantic symbol index (L2)."""

import os
import tempfile

from svstudio.index import SymbolIndex

PKG = """
package my_pkg;
  parameter int WIDTH = 8;
  function int add(input int a, input int b);
    return a + b;
  endfunction
  typedef logic [WIDTH-1:0] bus_t;
endpackage

module top;
  my_pkg::bus_t data;
  sub u_sub();
endmodule

module sub;
endmodule
"""


def _proj(files):
    d = tempfile.mkdtemp(prefix="svidx_")
    for name, content in files.items():
        with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
            fh.write(content)
    return d


def test_build_and_lookup_type():
    d = _proj({"top.sv": PKG})
    idx = SymbolIndex()
    idx.build(d)
    assert idx.lookup_type("top") is not None
    assert idx.lookup_type("sub") is not None
    assert idx.lookup_type("does_not_exist") is None


def test_package_member_resolution():
    d = _proj({"top.sv": PKG})
    idx = SymbolIndex()
    idx.build(d)
    assert idx.is_known_package("my_pkg")
    add = idx.lookup_package_member("my_pkg", "add")
    assert add is not None and add.kind.value == "function"
    bus = idx.lookup_package_member("my_pkg", "bus_t")
    assert bus is not None and bus.kind.value == "typedef"
    # unknown member -> None
    assert idx.lookup_package_member("my_pkg", "nope") is None


def test_definitions_in_and_all():
    d = _proj({"top.sv": PKG})
    idx = SymbolIndex()
    idx.build(d)
    defs = idx.definitions_in(os.path.join(d, "top.sv"))
    names = {s.name for s in defs}
    assert {"top", "sub", "my_pkg"} <= names
    assert len(idx.all_definitions()) >= 3


def test_remove_file_drops_symbols():
    d = _proj({"top.sv": PKG,
               "extra.sv": "module extra;\nendmodule\n"})
    idx = SymbolIndex()
    idx.build(d)
    assert idx.lookup_type("extra") is not None
    idx.remove_file(os.path.join(d, "extra.sv"))
    assert idx.lookup_type("extra") is None


def test_package_members_keyed_by_owning_file():
    d = _proj({"top.sv": PKG})
    idx = SymbolIndex()
    idx.build(d)
    assert idx._pkg_file.get("my_pkg", "").endswith("top.sv")
