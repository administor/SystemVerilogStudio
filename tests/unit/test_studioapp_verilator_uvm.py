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
"""Integration test: fuse Verilator as a first-class SVStudio component and
run a UVM project simulation through the real StudioApp / SVStudio pipeline.

The external Verilator binary is mocked (it is not installed in this sandbox
and needs a C/C++ toolchain), but EVERYTHING ELSE is the shipped code path:

  * ``StudioApp`` composition root (configure -> register_adapters -> build_suite)
  * the REGISTRY-resolved ``verilator`` simulator adapter
  * the project's ``.svproject.verilator.json`` descriptor (uvm_home + incdirs
    + filelist) loaded via ``ProjectConfig.load_file``
  * the adapter's genuine command assembly (uvm_pkg.sv prepended, -I include,
    --top-module) and verdict parsing

So this proves the open-source Verilator component is *fused into* SVStudio and
can drive a real UVM project. On a machine with Verilator installed the exact
same pipeline executes a genuine UVM run (no bridge, no commercial license).
"""
from __future__ import annotations

import os
from unittest import mock

from svstudio.app import StudioApp
from svstudio.project_config import ProjectConfig

_UART_UVM = os.path.join(
    os.path.dirname(__file__), "..", "..", "svstudio", "selftest", "fixtures", "uart_uvm"
)
_DESC = os.path.join(_UART_UVM, ".svproject.verilator.json")


def _mock_verilator():
    """Patch shutil.which + subprocess.run so verilator 'exists'. The first
    subprocess call (compile) and the second (simulate) return different
    payloads via side_effect."""
    w = mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which",
        return_value="/usr/bin/verilator",
    )
    r = mock.patch("svstudio.adapters.sim_verilator.subprocess.run")
    return w, r


def test_studioapp_fuses_verilator_and_runs_uart_uvm(tmp_path):
    cfg = ProjectConfig.load_file(_DESC)
    cfg.root = _UART_UVM
    assert cfg.simulator == "verilator"          # descriptor selects verilator
    assert cfg.sim_params.get("uvm_home")         # real UVM source wired in

    w, r = _mock_verilator()
    with w, r as run:
        # call 0 = compile (rc 0, no output); call 1 = simulate (UVM verdict)
        run.side_effect = [
            mock.Mock(returncode=0, stdout="", stderr=""),
            mock.Mock(
                returncode=0,
                stdout="UVM TEST PASSED (packets checked=50)\n",
                stderr="",
            ),
        ]

        # --- real SVStudio orchestration (composition root) ---
        app = StudioApp().configure().register_adapters().build_suite()
        app.suite().select_simulator(cfg.simulator)   # pin from project config
        assert app.suite().active_simulator() == "verilator"

        files = [os.path.normpath(os.path.join(cfg.root, rel)) for rel in cfg.filelist]
        opts = dict(cfg.sim_params)
        opts["project_root"] = cfg.root
        opts["mdir"] = str(tmp_path)   # keep the fixture's real _vobj/ untouched

        # compile via the fused suite -> verilator adapter (real code path)
        cres = app.suite().compile(files, opts)

        # the compile command must have injected real UVM source + includes
        compile_cmd = run.call_args_list[0][0][0]
        norm = [a.replace("\\", "/") for a in compile_cmd]
        assert any("uvm_pkg.sv" in a for a in norm), norm
        # uvm_home is a *project-relative* vendored tree (self-contained: no
        # dependency on a machine-specific UVM install), resolved by the adapter
        uvm_home = cfg.sim_params["uvm_home"].replace("\\", "/")
        assert not os.path.isabs(uvm_home), uvm_home
        assert any(uvm_home + "/src" in a for a in norm), norm
        assert any(a.startswith("-I") and uvm_home + "/src" in a for a in norm), norm
        # Verilator makes warnings fatal by default; the descriptor's waivers
        # plus the adapter baseline must reach the command line
        assert "-Wno-fatal" in compile_cmd
        assert "-Wno-WIDTHTRUNC" in compile_cmd
        assert "--top-module" in compile_cmd and "top" in compile_cmd
        assert any("top.sv" in a for a in norm)
        # UVM's DPI-C layer must be linked in: uvm_pkg imports ~14 DPI-C
        # functions whose bodies are C, funnelled through src/dpi/uvm_dpi.cc.
        # Omitting it links with a wall of "undefined reference to
        # 'uvm_glob_to_re'" -- a failure that only surfaces after a ~40min
        # compile, so guard it here.
        assert any(a.endswith("uvm_dpi.cc") for a in norm), norm
        assert "--vpi" in compile_cmd, norm   # UVM calls vpi_get_vlog_info()
        cflags = compile_cmd[compile_cmd.index("-CFLAGS") + 1]
        # -DVERILATOR selects our Verilator HDL backdoor backend; stock UVM
        # ships VCS/Questa/INCA only and #errors on anything else.
        assert "-DVERILATOR" in cflags, cflags
        assert "/src/dpi" in cflags.replace("\\", "/"), cflags
        # On Windows toolchains svdpi.h/vpi_user.h decorate declarations with
        # __declspec(dllimport), so the DPI object would demand
        # __imp_vpi_handle_by_name while Verilator defines the plain symbol.
        assert "-DDPI_DLLISPEC=" in cflags, cflags
        assert "-DPLI_DLLISPEC=" in cflags, cflags
        assert cres.ok, cres.stderr

        # In a real run Verilator's --binary writes this executable; emulate
        # that so the simulate half (which stats the artifact) can proceed.
        artifact = cres.data["artifact"]
        os.makedirs(os.path.dirname(artifact), exist_ok=True)
        with open(artifact, "w"):
            pass
        sim = app.suite()._pick_simulator()
        sres = sim.simulate(artifact, {"cwd": cres.data["mdir"]})

    # the simulate step reported a UVM verdict, parsed as success
    assert sres.ok, sres.stderr
    assert "UVM" in (sres.stdout or "")
