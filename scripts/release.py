#!/usr/bin/env python3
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
"""One-click release builder (L4).

Wraps the Makefile targets so a maintainer can produce all deliverables from a
single command. The wheel is buildable on any host; the exe (PyInstaller) and
vsix (vsce) require their respective native toolchains and are gated by flags.

    python scripts/release.py                 # build wheel only
    python scripts/release.py --exe           # + PyInstaller native binary
    python scripts/release.py --vsix          # + VS Code extension package
    python scripts/release.py --all           # everything
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd: list[str]) -> bool:
    print("+", " ".join(cmd))
    return subprocess.call(cmd, cwd=ROOT) == 0


def main() -> int:
    ap = argparse.ArgumentParser(description="SVStudio one-click release builder")
    ap.add_argument("--exe", action="store_true", help="also build PyInstaller native binary")
    ap.add_argument("--vsix", action="store_true", help="also package the VS Code extension")
    ap.add_argument("--all", action="store_true", help="build wheel + exe + vsix")
    args = ap.parse_args()

    ok = True
    ok &= run(["uv", "build"])
    if args.exe or args.all:
        ok &= run([
            "python", "-m", "PyInstaller",
            "packaging/pyinstaller/studio.spec",
            "--noconfirm", "--distpath", "packaging/pyinstaller/out",
        ])
    if args.vsix or args.all:
        ok &= run([
            "bash", "-c",
            "cd packaging/vscode-extension && npm install && npx --yes @vscode/vsce package",
        ])
    print("RELEASE OK" if ok else "RELEASE FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
