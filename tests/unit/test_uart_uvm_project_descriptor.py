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
"""Wiring test for the real open-source UART-UVM project descriptor.

The ``uart_uvm`` fixture (a full UVM 1.2 environment: agents, env, scoreboard,
virtual sequences, RTL) cannot be hosted by iverilog. It needs a UVM-capable
simulator (Questa / Verilator / VCS).

The project ships **descriptor variants**; the default one is the open-source
path so that opening the folder in the GUI and pressing Simulate just works:

* ``.svproject.json``           -> ``verilator`` (default, open source)
* ``.svproject.verilator.json`` -> same, addressed explicitly by the self-tests
* ``.svproject.questa.json``    -> ``questa`` (commercial, needs a licence)

This test locks the *Questa* wiring, which stays supported as a variant:

* ``ProjectConfig.load_file`` reads ``.svproject.questa.json`` and selects the
  ``questa`` adapter with the right filelist + include dirs + default test;
* the Questa adapter's compile command injects both the UVM library include
  path and the project's own include dir (so ``UART_pkg``'s `` `include ``
  components resolve).

Note: actually *executing* this project via Questa requires a licence.
ModelSim ASE (present in this sandbox) compiles UVM but disables randomization
(vlog-2186), so it cannot run the verification -- that is a tooling
limitation, not a wiring defect. The Verilator path (see
``test_studioapp_verilator_uvm.py`` / ``test_webapp_uvm_run.py``) is the
open-source route that does run it.
"""

from __future__ import annotations

import os

from svstudio.project_config import ProjectConfig
from svstudio.adapters.sim_questa import QuestaSimulatorAdapter

_HERE = os.path.dirname(os.path.abspath(__file__))
_UART_UVM = os.path.normpath(os.path.join(
    _HERE, "..", "..", "svstudio", "selftest", "fixtures", "uart_uvm"))


def test_default_descriptor_selects_open_source_verilator():
    """Opening the folder in the GUI must pick the route that needs no licence."""
    cfg = ProjectConfig.load(_UART_UVM)
    assert cfg.simulator == "verilator", \
        "the default descriptor must select the open-source Verilator path"
    assert cfg.sim_params.get("uvm_home"), "Verilator run needs a UVM library"


def test_questa_variant_descriptor_keeps_filelist_and_incdirs():
    cfg = ProjectConfig.load_file(os.path.join(_UART_UVM, ".svproject.questa.json"))
    assert cfg.simulator == "questa", "the questa variant must select the Questa adapter"
    assert cfg.filelist, "descriptor must declare an explicit filelist"
    assert "top/top.sv" in cfg.filelist
    assert cfg.sim_params.get("test") == "UART_test_base", \
        "default UVM test name must match the project's uvm_test"
    assert "top" in cfg.sim_params.get("incdirs", []), \
        "UART_pkg's component `include`s need the top/ include dir"


def test_questa_compile_injects_uvm_and_project_incdirs(monkeypatch):
    """Without executing vlog, capture the compile command and assert both the
    UVM library and the project-local include dir are present."""
    import subprocess

    calls = []

    def fake_run(proc, *a, **k):
        calls.append(list(proc))
        # Minimal success-shaped result.
        class _R:
            returncode = 0
            stdout = ""
            stderr = ""
        return _R()

    monkeypatch.setattr(subprocess, "run", fake_run)

    ad = QuestaSimulatorAdapter(
        vlog="vlog", vsim="vsim", uvm_home="X:/uvm/distrib"
    )
    res = ad.compile(
        ["top/top.sv"],
        {"incdirs": ["top"], "project_root": _UART_UVM, "work": "work"},
    )
    assert res.ok, res.stderr
    # The last captured call is the vlog command (after vlib).
    vlog_cmd = calls[-1]
    uvm_inc = [c for c in vlog_cmd if c.startswith("+incdir+") and "uvm" in c]
    proj_inc = [c for c in vlog_cmd if c.startswith("+incdir+") and c.endswith("top")]
    assert uvm_inc, f"UVM include path missing from vlog cmd: {vlog_cmd}"
    assert proj_inc, f"project include dir (top/) missing from vlog cmd: {vlog_cmd}"
