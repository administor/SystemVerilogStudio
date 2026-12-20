"""Audit this vendored UVM tree against a pristine upstream copy.

``uvm_compat`` must never drift beyond the deliberate Verilator work-arounds
documented in ``PATCHES.md``. This script diffs every file against an upstream
UVM 1.2 install and reports which ones differ, so an accidental (or
semantics-breaking) edit is caught immediately.

    python check_patches.py                      # auto-detect upstream
    python check_patches.py --upstream <uvm-1.2> # explicit upstream root
    python check_patches.py --diff base/uvm_phase.svh   # show one file's patch

Exit code is non-zero when a file differs that ``PATCHES.md`` does not list, so
this doubles as a CI guard.
"""
from __future__ import annotations

import argparse
import difflib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_SRC = os.path.join(HERE, "src")

# Files that PATCHES.md documents as intentionally modified / added.
EXPECTED_MODIFIED = {
    "base/uvm_base.svh",
    "base/uvm_callback.svh",
    "base/uvm_component.svh",
    "base/uvm_phase.svh",
    "base/uvm_printer.svh",
    "base/uvm_tr_database.svh",
    "base/uvm_tr_stream.svh",
    "base/uvm_traversal.svh",
    "dpi/uvm_dpi.h",
    "dpi/uvm_hdl.c",
    "macros/uvm_version_defines.svh",
    "reg/sequences/uvm_reg_mem_built_in_seq.svh",
    "reg/uvm_reg_adapter.svh",
    "reg/uvm_reg_predictor.svh",
    "seq/uvm_sequencer.svh",
    "uvm_pkg.sv",
}
EXPECTED_ADDED = {
    "base/uvm_phase_state_change.svh",
    "dpi/uvm_hdl_verilator.c",
}

_UPSTREAM_GUESSES = [
    r"C:\intelFPGA\20.1\modelsim_ase\verilog_src\uvm-1.2",
    r"C:\questasim64\verilog_src\uvm-1.2",
    "/usr/share/uvm-1.2",
    os.environ.get("UVM_HOME", ""),
]


def find_upstream(explicit: str | None) -> str | None:
    for cand in ([explicit] if explicit else []) + _UPSTREAM_GUESSES:
        if cand and os.path.isfile(os.path.join(cand, "src", "uvm_pkg.sv")):
            return cand
    return None


def read(path: str) -> str:
    """Read text with line endings normalised (a copy may have flipped CRLF)."""
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        return fh.read().replace("\r\n", "\n").replace("\r", "\n")


def rel_files(root: str) -> set:
    out = set()
    for dirpath, _dirs, names in os.walk(root):
        for name in names:
            p = os.path.relpath(os.path.join(dirpath, name), root)
            out.add(p.replace(os.sep, "/"))
    return out


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--upstream", help="pristine UVM 1.2 root (contains src/)")
    ap.add_argument("--diff", metavar="REL", help="print the patch for one file")
    args = ap.parse_args(argv)

    up = find_upstream(args.upstream)
    if not up:
        print("upstream UVM 1.2 not found; pass --upstream <path to uvm-1.2>")
        return 2
    up_src = os.path.join(up, "src")
    print("upstream: %s" % up)

    if args.diff:
        v = read(os.path.join(up_src, args.diff.replace("/", os.sep)))
        l = read(os.path.join(LOCAL_SRC, args.diff.replace("/", os.sep)))
        sys.stdout.write("\n".join(difflib.unified_diff(
            v.splitlines(), l.splitlines(), "upstream/" + args.diff,
            "uvm_compat/" + args.diff, lineterm="", n=2)) + "\n")
        return 0

    local, upstream = rel_files(LOCAL_SRC), rel_files(up_src)
    modified = sorted(
        r for r in local & upstream
        if read(os.path.join(LOCAL_SRC, r.replace("/", os.sep)))
        != read(os.path.join(up_src, r.replace("/", os.sep)))
    )
    added = sorted(local - upstream)
    removed = sorted(upstream - local)

    print("modified: %d, added: %d, removed: %d" % (len(modified), len(added), len(removed)))
    problems = []
    for r in modified:
        tag = "ok " if r in EXPECTED_MODIFIED else "NEW"
        if tag == "NEW":
            problems.append("undocumented modification: " + r)
        print("  %s M %s" % (tag, r))
    for r in added:
        tag = "ok " if r in EXPECTED_ADDED else "NEW"
        if tag == "NEW":
            problems.append("undocumented addition: " + r)
        print("  %s A %s" % (tag, r))
    for r in removed:
        problems.append("missing upstream file: " + r)
        print("  NEW D %s" % r)
    for r in sorted(EXPECTED_MODIFIED - set(modified)):
        problems.append("PATCHES.md lists %s but it matches upstream" % r)

    if problems:
        print("\nFAIL:")
        for p in problems:
            print("  - " + p)
        return 1
    print("\nOK: tree matches PATCHES.md exactly")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
