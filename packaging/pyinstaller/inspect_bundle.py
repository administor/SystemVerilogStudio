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
"""Inspect a frozen SystemVerilogStudio binary: what data actually made it in.

Usage::

    python packaging/pyinstaller/inspect_bundle.py [path/to/SystemVerilogStudio.exe]

Verifies the bundle carries the things the standalone build promises:
web assets, adapter config, extension manifests and the vendored UVM
libraries. Exits non-zero when a required group is missing, so it can be
used as a packaging gate in CI.
"""

from __future__ import annotations

import collections
import os
import sys

DEFAULT = os.path.join("packaging", "pyinstaller", "out", "SystemVerilogStudio.exe")

# group name -> (path fragment, required?)
GROUPS = {
    "web assets": ("svstudio/web/", True),
    "adapter config (tools.toml)": ("svstudio/adapters/tools.toml", True),
    "extensions": ("svstudio/extensions/", True),
    "vendored UVM": ("svstudio/vendor/uvm/", True),
    "tree-sitter grammar": ("tree_sitter_systemverilog", True),
}


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    target = argv[0] if argv else DEFAULT
    if not os.path.isfile(target):
        print(f"[FAIL] not found: {target}")
        return 2

    from PyInstaller.archive.readers import CArchiveReader

    names = [n.replace("\\", "/") for n in CArchiveReader(target).toc]
    size_mb = os.path.getsize(target) / (1024 * 1024)
    print(f"binary        : {target}")
    print(f"size          : {size_mb:.1f} MB")
    print(f"total entries : {len(names)}")
    print()

    missing = []
    for label, (fragment, required) in GROUPS.items():
        hits = [n for n in names if fragment in n]
        mark = "OK " if hits else ("MISS" if required else "-- ")
        print(f"[{mark}] {label:<28} {len(hits):>5} entries")
        if not hits and required:
            missing.append(label)

    uvm = [n for n in names if "svstudio/vendor/uvm/" in n]
    if uvm:
        flavors = collections.Counter(
            n.split("svstudio/vendor/uvm/")[1].split("/")[0] for n in uvm
        )
        print()
        print("UVM libraries bundled:")
        for name, count in sorted(flavors.items()):
            print(f"  - {name:<12} {count:>5} files")

    print()
    if missing:
        print("RESULT: FAIL - missing " + ", ".join(missing))
        return 1
    print("RESULT: PASS - the bundle is self-contained")
    return 0


if __name__ == "__main__":
    sys.exit(main())
