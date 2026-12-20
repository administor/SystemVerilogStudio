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
"""Performance smoke test for million-line-class workloads.

Generates a large single-module design (tens of thousands of lines) plus a
top-level file that instantiates it, then performs a cross-file type rename and
a scoped rename, asserting correctness and reporting timing.
"""

import sys
import os
import time
from typing import Dict

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.engine import RenameKind, SVEngine


@pytest.mark.slow
def test_large_design_rename():
    N = int(os.environ.get("SVREFACTOR_PERF_LINES", "2000"))


def _big_module(n_lines: int):
    lines = ["module big("]
    ports = ", ".join(f"input w{i}" for i in range(n_lines))
    lines.append("  " + ports)
    lines.append(");")
    for i in range(n_lines):
        lines.append(f"  wire w{i} = w{(i+1) % n_lines};")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def test_large_design_rename():
    N = int(os.environ.get("SVREFACTOR_PERF_LINES", "2000"))
    engine = SVEngine(backend="treesitter")

    big = _big_module(N)
    top = (
        "module top;\n"
        "  big u_big();\n"
        "endmodule\n"
    )
    project = {"big.sv": big, "top.sv": top}

    total_lines = big.count("\n") + top.count("\n")
    print(f"\n[perf] design size ~ {total_lines} lines "
          f"({N} signals in one module)")

    # cross-file type rename of `big`
    t0 = time.time()
    row, col = 0, 0  # 'module big' name is at start
    # find the module name
    idx = big.index("big")
    row = big.count("\n", 0, idx)
    ls = big.rfind("\n", 0, idx)
    col = idx - (ls + 1)
    res = engine.rename(project, "big.sv", row, col, "big_new")
    dt = time.time() - t0
    assert res.target.kind == RenameKind.TYPE
    assert "big_new u_big" in res.changed_files["top.sv"]
    assert "module big_new(" in res.changed_files["big.sv"]
    print(f"[perf] cross-file type rename: {dt*1000:.1f} ms "
          f"over {total_lines} lines, {res.file_count} files changed")

    # scoped rename of w0 inside big
    t1 = time.time()
    idx2 = big.index("w0")
    row2 = big.count("\n", 0, idx2)
    ls2 = big.rfind("\n", 0, idx2)
    col2 = idx2 - (ls2 + 1)
    res2 = engine.rename(project, "big.sv", row2, col2, "w0_renamed")
    dt2 = time.time() - t1
    out = res2.changed_files["big.sv"]
    assert "w0_renamed = w1" in out  # w0 renamed, but w0_renamed must not clash name again
    # w10 etc must NOT become w0_renamed10
    assert "w0_renamed10" not in out
    print(f"[perf] scoped rename: {dt2*1000:.1f} ms, "
          f"{len(res2.edits)} occurrences rewritten")


def _module(name: str, n_wires: int) -> str:
    body = "\n".join(
        f"  wire w{i} = w{(i + 1) % n_wires};" for i in range(n_wires)
    )
    return (
        f"module {name} (\n  input clk,\n  output q\n);\n"
        f"{body}\n  assign q = w0;\nendmodule\n"
    )


@pytest.mark.slow
def test_realistic_million_line_project():
    """A realistic million-line design = thousands of independent modules
    across many files. Renaming one module type must only touch the files
    that actually mention it (lazy parse), so cost is independent of the
    total project size -- this is what makes million-line projects scale."""
    n_mod = int(os.environ.get("SVREFACTOR_PERF_MODULES", "2500"))
    lines_per = int(os.environ.get("SVREFACTOR_PERF_LINES_PER", "400"))
    engine = SVEngine(backend="treesitter")

    project: Dict[str, str] = {}
    for i in range(n_mod):
        name = f"mod_{i:04d}"
        project[f"{name}.sv"] = _module(name, lines_per)

    target = "mod_0042"
    # top instantiates the target module many times
    top_inst = "\n".join(
        f"  {target} u_{target}_{k}();" for k in range(50)
    )
    project["top.sv"] = f"module top;\n{top_inst}\nendmodule\n"

    total_lines = sum(v.count("\n") for v in project.values())
    print(f"\n[perf] realistic project ~ {total_lines} lines "
          f"across {len(project)} files")

    ttext = project[f"{target}.sv"]
    idx = ttext.index(target)
    row = ttext.count("\n", 0, idx)
    ls = ttext.rfind("\n", 0, idx)
    col = idx - (ls + 1)

    t0 = time.time()
    res = engine.rename(project, f"{target}.sv", row, col, f"{target}_new")
    dt = time.time() - t0

    assert res.target.kind == RenameKind.TYPE
    # Only the module's own file and top.sv mention the name -> 2 files.
    # The other 2498 modules are skipped instantly by the substring pre-check.
    assert res.file_count == 2, res.file_count
    assert f"{target}_new u_{target}_0" in res.changed_files["top.sv"]
    assert f"module {target}_new" in res.changed_files[f"{target}.sv"]
    print(f"[perf] cross-file type rename across {len(project)} files "
          f"({total_lines} lines): {dt*1000:.1f} ms, "
          f"{res.file_count} files changed")
