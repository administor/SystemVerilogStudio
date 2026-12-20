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
"""SVStudio version bumper (L4 — 版本统一).

Single source of truth: ``svstudio/__init__.py::__version__``. This script keeps
the three version-bearing files in sync and moves the CHANGELOG ``Unreleased``
section to the new version:

  * svstudio/__init__.py                     (__version__ = "X.Y.Z")
  * pyproject.toml                          (version = "X.Y.Z")
  * packaging/vscode-extension/package.json  ("version": "X.Y.Z")

Usage::

    python scripts/bump_version.py --current          # print current version
    python scripts/bump_version.py --check            # assert all three match (CI)
    python scripts/bump_version.py --bump patch       # 0.1.0 -> 0.1.1
    python scripts/bump_version.py --apply 0.2.0      # explicit version
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INIT = os.path.join(REPO, "svstudio", "__init__.py")
PYPROJECT = os.path.join(REPO, "pyproject.toml")
VSCODE = os.path.join(REPO, "packaging", "vscode-extension", "package.json")
CHANGELOG = os.path.join(REPO, "CHANGELOG.md")


def read_version() -> str:
    txt = open(INIT, encoding="utf-8").read()
    m = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', txt, re.M)
    if not m:
        raise SystemExit("cannot find __version__ in svstudio/__init__.py")
    return m.group(1)


def pyproject_version() -> str:
    txt = open(PYPROJECT, encoding="utf-8").read()
    m = re.search(r'^version\s*=\s*["\']([^"\']+)["\']', txt, re.M)
    return m.group(1) if m else ""


def vscode_version() -> str:
    return json.load(open(VSCODE, encoding="utf-8"))["version"]


def all_versions() -> dict:
    return {
        "svstudio/__init__.py": read_version(),
        "pyproject.toml": pyproject_version(),
        "vscode-extension/package.json": vscode_version(),
    }


def check() -> int:
    vs = all_versions()
    if len(set(vs.values())) != 1:
        print("VERSION DRIFT:", vs, file=sys.stderr)
        return 1
    print("versions in sync:", vs["svstudio/__init__.py"])
    return 0


def _bump_semver(cur: str, kind: str) -> str:
    major, minor, patch = (int(x) for x in cur.split("."))
    if kind == "major":
        major, minor, patch = major + 1, 0, 0
    elif kind == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"{major}.{minor}.{patch}"


def apply(new: str) -> None:
    # svstudio/__init__.py
    t = open(INIT, encoding="utf-8").read()
    t = re.sub(r'^__version__\s*=\s*["\']([^"\']+)["\']',
               f'__version__ = "{new}"', t, flags=re.M)
    open(INIT, "w", encoding="utf-8").write(t)
    # pyproject.toml
    t = open(PYPROJECT, encoding="utf-8").read()
    t = re.sub(r'^version\s*=\s*["\']([^"\']+)["\']',
               f'version = "{new}"', t, flags=re.M)
    open(PYPROJECT, "w", encoding="utf-8").write(t)
    # vscode package.json
    pkg = json.load(open(VSCODE, encoding="utf-8"))
    pkg["version"] = new
    with open(VSCODE, "w", encoding="utf-8") as fh:
        json.dump(pkg, fh, indent=2)
        fh.write("\n")
    # CHANGELOG: move Unreleased -> new version (stamp today)
    if os.path.isfile(CHANGELOG):
        t = open(CHANGELOG, encoding="utf-8").read()
        today = datetime.date.today().isoformat()
        t = t.replace("## [Unreleased]\n",
                      f"## [Unreleased]\n\n## [{new}] - {today}\n", 1)
        open(CHANGELOG, "w", encoding="utf-8").write(t)
    print(f"bumped to {new}; CHANGELOG Unreleased -> [{new}]")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--current", action="store_true", help="print current version")
    ap.add_argument("--check", action="store_true", help="assert all three match (CI)")
    ap.add_argument("--apply", metavar="X.Y.Z", help="set explicit version")
    ap.add_argument("--bump", choices=["major", "minor", "patch"], help="bump from current")
    args = ap.parse_args(argv)
    if args.current:
        print(read_version())
        return 0
    if args.check:
        return check()
    new = None
    if args.apply:
        if not re.match(r"^\d+\.\d+\.\d+$", args.apply):
            print("invalid version (expected X.Y.Z)", file=sys.stderr)
            return 1
        new = args.apply
    elif args.bump:
        new = _bump_semver(read_version(), args.bump)
    if new:
        apply(new)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
