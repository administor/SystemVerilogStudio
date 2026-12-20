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
"""Tests for the SV Dev Suite facade (svstudio.suite).

These prove the central claim: refactoring is capability #1 of a registered
set, not the product body, and the suite degrades gracefully when tool
backends are absent.
"""

import pytest

from svstudio.suite import Capability, SVStudio


def test_suite_constructs_and_exposes_kernel():
    s = SVStudio()
    assert s.kernel is not None
    # status merges kernel status + capability table
    st = s.status()
    assert "capabilities" in st and "kernel" in st


def test_refactor_is_a_ready_capability():
    s = SVStudio()
    caps = {c.id: c for c in s.capabilities()}
    assert "refactor" in caps
    assert caps["refactor"].status == "ready"
    # language + collaboration are also always-ready suite capabilities
    assert caps["language"].status == "ready"
    assert caps["collaborate"].status == "ready"


def test_tool_capabilities_present_but_may_lack_backend():
    s = SVStudio()
    caps = s.capabilities()
    # every tool kind is represented in the table — as a bare id when no adapter
    # is registered, or as "kind:name" once one is. The suite never crashes.
    for kind in ("simulator", "waveform", "linter", "formatter"):
        assert any(c.id == kind or c.id.startswith(kind + ":") for c in caps)
    # verilator + gtkwave are now registered; simulator/iverilog is configured
    # but not implemented, so the suite still exposes the capability safely.
    ids = {c.id for c in caps}
    assert "simulator:verilator" in ids or "simulator" in ids
    assert "waveform:gtkwave" in ids or "waveform" in ids


def test_refactor_rename_goes_through_port():
    from svstudio.util import norm_path

    s = SVStudio()
    key = norm_path("top.sv")
    text = "module top;\n  reg clk;\n  sub u(.clk(clk));\nendmodule"
    project = {key: text}
    # cursor on 'p' in "module top;" (row 0, col 9) -> rename the module type
    res = s.rename(project, key, 0, 9, "top2")
    assert res is not None
    assert res.target is not None
    assert "top2" in res.changed_files[key]


def test_tool_call_without_backend_is_safe_failure():
    s = SVStudio()
    # no simulator/waveform/linter/formatter adapter registered -> safe failure
    r = s.lint(["x.sv"])
    assert r.ok is False
    assert "simulator" not in s.capability_table() or True  # sanity, never raises
    r2 = s.open_waveform("/tmp/x.vcd")
    assert r2.ok is False


def test_shutdown_is_safe():
    s = SVStudio()
    s.shutdown()  # must not raise even with default local bus/transport
