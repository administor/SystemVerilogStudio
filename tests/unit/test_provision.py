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
"""Tests for the tool provisioner (svstudio.adapters.provision)."""
from __future__ import annotations

import os
from unittest import mock

import pytest

from svstudio.adapters.provision import ToolProvisioner


def _provisioner(tmp_path):
    return ToolProvisioner(tools_dir=str(tmp_path / "tools"))


def test_resolve_explicit_path_when_file_exists(tmp_path):
    target = tmp_path / "myverilator"
    target.write_text("", encoding="utf-8")
    p = _provisioner(tmp_path)
    assert p.resolve("verilator", str(target)) == os.path.abspath(str(target))


def test_resolve_via_path(tmp_path):
    p = _provisioner(tmp_path)
    with mock.patch(
        "svstudio.adapters.provision.shutil.which",
        side_effect=lambda x: "/usr/bin/verilator" if x == "verilator" else None,
    ):
        assert p.resolve("verilator") == "/usr/bin/verilator"


def test_resolve_bundled_file(tmp_path):
    p = _provisioner(tmp_path)
    bundled = p._bundled_path("verilator")  # platform-aware (.exe on win)
    os.makedirs(os.path.dirname(bundled), exist_ok=True)
    with open(bundled, "w") as fh:
        fh.write("")
    with mock.patch(
        "svstudio.adapters.provision.shutil.which", return_value=None
    ):
        assert p.resolve("verilator") == bundled


def test_resolve_missing_returns_none(tmp_path):
    p = _provisioner(tmp_path)
    with mock.patch(
        "svstudio.adapters.provision.shutil.which", return_value=None
    ):
        assert p.resolve("verilator") is None


def test_missing_lists_unresolved(tmp_path):
    p = _provisioner(tmp_path)
    with mock.patch(
        "svstudio.adapters.provision.shutil.which", return_value=None
    ):
        assert set(p.missing(["verilator", "gtkwave"])) == {"verilator", "gtkwave"}


def test_resolve_bundled_verilator_bin_wins_over_host_path(tmp_path):
    """Standalone rule: SVStudio's own tools/win/verilator_bin.exe must win over
    a different verilator that happens to sit on the host PATH."""
    p = _provisioner(tmp_path)
    pdir = tmp_path / "tools" / p.platform_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    bundled = pdir / ("verilator_bin.exe" if os.name == "nt" else "verilator_bin")
    bundled.write_text("", encoding="utf-8")
    with mock.patch(
        "svstudio.adapters.provision.shutil.which",
        side_effect=lambda x: "/usr/bin/verilator" if x == "verilator" else None,
    ):
        got = p.resolve("verilator", "verilator")
    assert got == os.path.abspath(str(bundled))


def test_resolve_pinned_missing_path_is_not_replaced(tmp_path):
    p = _provisioner(tmp_path)
    with mock.patch(
        "svstudio.adapters.provision.shutil.which", return_value="/usr/bin/verilator"
    ):
        assert p.resolve("verilator", str(tmp_path / "missing" / "verilator")) is None


def test_platform_dir_naming():
    p = ToolProvisioner()
    with mock.patch("svstudio.adapters.provision.sys") as s:
        s.platform = "win32"
        assert p.platform_dir() == "win"
        s.platform = "linux"
        assert p.platform_dir() == "linux"
        s.platform = "darwin"
        assert p.platform_dir() == "darwin"
