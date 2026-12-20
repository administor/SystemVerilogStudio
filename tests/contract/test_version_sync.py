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
"""Version-unification gate (L4 — 版本号统一).

Asserts the three version-bearing files agree. ``scripts/bump_version.py`` is
the single updater; this test is the CI enforcement so drift is caught before
release.
"""
from __future__ import annotations

import json
import os
import re

import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _sv_version() -> str:
    txt = open(os.path.join(REPO, "svstudio", "__init__.py"), encoding="utf-8").read()
    return re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', txt).group(1)


def _pyproject_version() -> str:
    with open(os.path.join(REPO, "pyproject.toml"), "rb") as fh:
        data = tomllib.load(fh)
    return data["project"]["version"]


def _vscode_version() -> str:
    path = os.path.join(REPO, "packaging", "vscode-extension", "package.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["version"]


def test_versions_in_sync():
    versions = {
        "svstudio/__init__.py": _sv_version(),
        "pyproject.toml": _pyproject_version(),
        "vscode-extension/package.json": _vscode_version(),
    }
    assert len(set(versions.values())) == 1, f"version drift detected: {versions}"
