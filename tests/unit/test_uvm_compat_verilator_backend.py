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
"""Guard the ``uvm_compat`` patches that make Accellera UVM linkable by Verilator.

Stock UVM 1.2 cannot be built by any open-source simulator:

* ``dpi/uvm_hdl.c`` dispatches to a VCS / Questa / INCA backend and
  ``#error "hdl vendor backend is missing"`` for everything else.
* ``dpi/uvm_dpi.h`` includes ``veriuser.h``, a Cadence/Verilog-XL legacy TF
  header that Verilator does not ship.

``svstudio/selftest/fixtures/uart_uvm/uvm_compat`` carries the minimal patches
plus a new ``uvm_hdl_verilator.c`` backend. These are easy to lose when the
vendored tree is refreshed from upstream -- and the loss only shows up after a
multi-minute compile, as a link-time wall of undefined references. Hence these
cheap, fast structural checks.
"""
from __future__ import annotations

import os
import re

_DPI = os.path.join(
    os.path.dirname(__file__), "..", "..",
    "svstudio", "selftest", "fixtures", "uart_uvm", "uvm_compat", "src", "dpi",
)


def _read(name: str) -> str:
    with open(os.path.join(_DPI, name), "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def test_verilator_hdl_backend_exists_and_is_selected():
    """``uvm_hdl.c`` must route VERILATOR to our backend, not to ``#error``."""
    hdl = _read("uvm_hdl.c")
    assert "uvm_hdl_verilator.c" in hdl, \
        "uvm_hdl.c lost its VERILATOR branch -- UVM will #error under Verilator"
    # the VERILATOR branch has to be *before* the #error fallback
    assert hdl.index("uvm_hdl_verilator.c") < hdl.index('#error'), hdl
    assert os.path.isfile(os.path.join(_DPI, "uvm_hdl_verilator.c"))


def test_veriuser_header_is_skipped_under_verilator():
    """``veriuser.h`` is Cadence-only; including it breaks the Verilator build."""
    header = _read("uvm_dpi.h")
    guard = re.search(
        r"#ifndef\s+VERILATOR\s*\n\s*#include\s+\"veriuser\.h\"\s*\n\s*#endif",
        header,
    )
    assert guard, "veriuser.h must be guarded by #ifndef VERILATOR"


def test_backend_implements_every_dpi_import_uvm_declares():
    """Every ``import "DPI-C"`` in ``uvm_hdl.svh`` needs a C body, or the link
    fails with ``undefined reference``."""
    declared = set(re.findall(
        r'import\s+"DPI-C"[^;]*?function\s+\w+\s+(uvm_hdl_\w+)\s*\(',
        _read("uvm_hdl.svh"),
    ))
    assert declared, "no DPI-C imports found -- parsing regression in this test"
    backend = _read("uvm_hdl_verilator.c")
    defined = set(re.findall(r"^int\s+(uvm_hdl_\w+)\s*\(", backend, re.MULTILINE))
    missing = declared - defined
    assert not missing, f"Verilator backend is missing: {sorted(missing)}"


def test_backend_never_fakes_success_on_an_unknown_path():
    """空头支票铁律: an unresolvable HDL path must report failure, and the
    force/release degradation must be announced -- never silently pretended."""
    backend = _read("uvm_hdl_verilator.c")
    # check_path/release decide via a real lookup rather than `return 1;`
    assert "vpi_handle_by_name" in backend
    assert not re.search(r"int\s+uvm_hdl_check_path[^{]*\{\s*return\s+1\s*;", backend), \
        "uvm_hdl_check_path must probe, not assume success"
    # Verilator has no force primitive -- the deposit fallback must say so
    assert "no force" in backend or "degraded to a deposit" in backend
    assert backend.count("UVM_WARNING") >= 2
