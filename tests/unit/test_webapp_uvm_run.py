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
"""Headless GUI test: drive the UART-UVM example through the exact code path
the desktop GUI's "Simulate" button uses --

    POST /api/simulate -> Handler._r_post_simulate
                       -> SVStudio.simulate(files, opts)
                       -> verilator adapter (compile + simulate)

The external Verilator binary is mocked (it is not installed in this sandbox
and the sandbox has no C/C++ toolchain). Everything else is the *shipped* code
path -- STATE wiring, descriptor loading, adapter command assembly, verdict
parsing -- so this proves the GUI->simulator wiring is correct end-to-end.

On a machine with Verilator installed (incl. the SVStudio fork under
``svstudio/thirdparty/verilator/bin``), the identical handler executes a genuine
UVM run; the only difference is the mocked ``subprocess.run`` becomes real.
"""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest import mock

import svstudio.adapters.sim_verilator  # self-registers the verilator adapter into REGISTRY
import svstudio.webapp as webapp
from svstudio.project_config import ProjectConfig

_UART_UVM = os.path.join(
    os.path.dirname(__file__), "..", "..", "svstudio", "selftest", "fixtures", "uart_uvm"
)
_DESC = os.path.join(_UART_UVM, ".svproject.verilator.json")


def _mock_verilator():
    """Patch shutil.which + subprocess.run so verilator 'exists'."""
    w = mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which",
        return_value="/usr/bin/verilator",
    )
    r = mock.patch("svstudio.adapters.sim_verilator.subprocess.run")
    return w, r


def test_gui_simulate_button_runs_uart_uvm(tmp_path):
    cfg = ProjectConfig.load_file(_DESC)
    cfg.root = _UART_UVM

    # Replicate what POST /api/open does to the web backend's global STATE.
    webapp.STATE["root"] = _UART_UVM
    webapp.STATE["config"] = cfg
    webapp.STATE["project"] = SimpleNamespace(files=[], texts={})

    # Pin the verilator backend the descriptor selects; otherwise the suite
    # falls back to "first usable", which is non-deterministic in tests.
    webapp._suite().select_simulator(cfg.simulator)

    # ``--binary`` names the executable exactly <prefix> (top) with a .exe
    # suffix on Windows; the adapter refuses to run an artifact that is not on
    # disk, so the fake "compile" must drop the file just like Verilator does.
    artifact = os.path.join(str(tmp_path), "top.exe" if os.name == "nt" else "top")

    calls: list[object] = []

    def _fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) == 1:  # verilator --binary ... (compile)
            with open(artifact, "w", encoding="utf-8"):
                pass
            return mock.Mock(returncode=0, stdout="", stderr="")
        return mock.Mock(  # ./top (run)
            returncode=0,
            stdout="UVM_INFO @ 0: reporter [RNTST] Running test uart_test...\n"
            "UVM TEST PASSED (packets checked=50)\n"
            "UVM_INFO : ** Report counts by severity ** UVM_FATAL : 0 UVM_ERROR : 0\n",
            stderr="",
        )

    w, r = _mock_verilator()
    with w, r as run:
        run.side_effect = _fake_run
        # Bypass BaseHTTPRequestHandler.__init__ (needs a socket); the handler
        # method only touches module globals, never `self`.
        handler = webapp.Handler.__new__(webapp.Handler)
        status, body = handler._r_post_simulate({"opts": {"mdir": str(tmp_path)}})

    assert status == 200, body
    assert body["ok"] is True, body
    assert "UVM TEST PASSED" in (body.get("stdout") or ""), body
    # The GUI endpoint must have routed through the verilator adapter (not a
    # silent iverilog fallback, which cannot compile UVM).
    assert run.call_count == 2, run.call_args_list

    # --- the compile invocation must be a genuine UVM verilation -----------
    compile_cmd = [str(x) for x in calls[0]]
    joined = " ".join(compile_cmd)
    assert "--binary" in compile_cmd, joined
    assert compile_cmd[compile_cmd.index("--top-module") + 1] == "top", joined
    assert "uvm_pkg.sv" in joined, joined  # the real UVM library is compiled in
    # The UVM src tree is on the include path. Accept either POSIX (/src, a real
    # Cygwin Verilator) or Windows host form (\src, the sandbox emulator / a
    # native-Windows binary) -- both are valid and resolve to the same tree.
    assert any(
        a.startswith("-I") and (a.endswith("/src") or a.endswith("\\src"))
        for a in compile_cmd
    ), joined
    assert "-Wno-WIDTHTRUNC" in compile_cmd, joined  # descriptor waivers applied
    # filelist order preserved: the last source is the top-level top.sv (under
    # the project's top/ dir). Accept POSIX (/) or Windows host (\) separators.
    _tail = joined.rstrip()
    assert _tail.endswith("top/top.sv") or _tail.endswith("top\\top.sv"), joined

    # --- the run invocation must exec the artifact the compile produced ----
    run_cmd = [str(x) for x in calls[1]]
    assert run_cmd[0] == artifact, run_cmd
