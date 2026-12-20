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
"""Formatter adapter + suite delegation (Phase B — remaining item).

The only real formatter backend in the SystemVerilogStudio toolchain is
``verible-verilog-format`` (Apache-2.0). It is NOT installed in this sandbox,
so these tests focus on:
  * registration (the adapter is wired into REGISTRY),
  * graceful degradation when the binary is absent,
  * suite.format() correctly delegating to the FORMATTER tool kind.

When Verible is present, `VeribleFormatterAdapter.format` performs a real
in-place format; that path is covered by `test_format_verible_real` (skipped
automatically if Verible is unavailable).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.adapters import REGISTRY
from svstudio.adapters.base import ToolKind
from svstudio.adapters.format_verible import VeribleFormatterAdapter


def test_formatter_registered():
    assert "verible" in REGISTRY.names(ToolKind.FORMATTER)


def test_verible_unavailable_in_sandbox():
    a = VeribleFormatterAdapter()
    # No verible-verilog-format on PATH in CI/sandbox -> graceful.
    assert a.is_available() is False
    res = a.format("module m; endmodule", {})
    assert res.ok is False
    assert res.error


def test_suite_format_delegates_without_adapter():
    from svstudio.suite import SVStudio

    suite = SVStudio()
    # No FORMATTER adapter resolved in the sandbox -> failure, not a crash.
    res = suite.format("module m; endmodule", {})
    assert res.ok is False
    assert "formatter" in (res.error or "").lower() or res.error


def test_verible_real_format_skipped_without_binary():
    a = VeribleFormatterAdapter()
    if not a.is_available():
        import pytest

        pytest.skip("verible-verilog-format not installed")
    src = "module   m\n;endmodule\n"
    res = a.format(src, {})
    assert res.ok
    assert res.data["changed"] is True
    assert "module" in res.data["formatted"]
