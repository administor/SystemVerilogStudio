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
"""Tests for the Verilator simulator adapter.

Verilator is an external LGPL binary invoked only as a subprocess (ROADMAP
§6.3). These tests prove the adapter's contract — command assembly, diagnostic
parsing, and waveform discovery — WITHOUT requiring Verilator to be installed,
by mocking ``subprocess.run`` / ``shutil.which`` / ``os`` helpers.
"""
from __future__ import annotations

import os
import time

import pytest
from unittest import mock

from svstudio.adapters.base import ToolResult
from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter


def _adapter(path: str = "verilator") -> VerilatorSimulatorAdapter:
    return VerilatorSimulatorAdapter(path=path, trace=True)


def test_is_available_probes_binary():
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="/usr/bin/verilator"
    ):
        assert _adapter().is_available() is True
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value=None
    ), mock.patch(
        "svstudio.adapters.sim_verilator.os.path.isfile", return_value=False
    ), mock.patch(
        "svstudio.adapters.sim_verilator.VerilatorSimulatorAdapter._cygwin_bin_candidates",
        return_value=[],
    ):
        assert _adapter().is_available() is False


def test_compile_builds_command_and_parses_diagnostics():
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="/usr/bin/verilator"
    ), mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run"
    ) as run:
        proc = mock.Mock()
        proc.returncode = 1
        proc.stdout = ""
        proc.stderr = (
            "%Error: top.sv:12:9: Syntax error in 'foo'\n"
            "%Warning-UNUSED: top.sv:5:0: Signal is not used\n"
        )
        run.return_value = proc

        res = _adapter().compile(["top.sv"], {"top": "top"})

        cmd = run.call_args[0][0]
        # The resolved binary is either the configured "verilator" (PATH/PATH) or
        # SVStudio's bundled verilator_bin.exe when present in svstudio/tools/win.
        assert os.path.basename(cmd[0]).replace(".exe", "") in (
            "verilator", "verilator_bin")
        assert "--binary" in cmd
        assert "--trace" in cmd
        assert "--top-module" in cmd and "top" in cmd
        assert "top.sv" in cmd

        diags = res.data["diagnostics"]
        assert len(diags) == 2
        err = next(d for d in diags if d["severity"] == "error")
        assert err["file"] == "top.sv"
        assert err["line"] == 12 and err["column"] == 9
        assert res.ok is False  # rc != 0


def test_compile_ok_with_only_warnings():
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="/usr/bin/verilator"
    ), mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run"
    ) as run:
        proc = mock.Mock()
        proc.returncode = 0
        proc.stdout = "build ok"
        proc.stderr = "%Warning-UNUSED: top.sv:5:0: Signal is not used\n"
        run.return_value = proc

        res = _adapter().compile(["top.sv"], {})
        assert res.ok is True
        # no top -> prefix defaults to "svstudio_sim"; --binary names the exe <prefix>[.exe]
        assert os.path.basename(res.data["artifact"]).startswith("svstudio_sim")
        assert any(d["severity"] == "warning" for d in res.data["diagnostics"])


def _mocked_compile(files, opts, adapter=None):
    """Run ``compile`` with the verilator binary mocked; return the argv."""
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="/usr/bin/verilator"
    ), mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run"
    ) as run:
        run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
        (adapter or _adapter()).compile(files, opts)
        return run.call_args[0][0], run.call_args[1]


def test_waivers_merge_adapter_baseline_with_project_additions():
    """Verilator treats warnings as fatal; the adapter must demote them and
    accept per-project waivers (bare code or full flag), de-duplicated."""
    cmd, _ = _mocked_compile(
        ["top.sv"], {"waivers": ["WIDTHTRUNC", "-Wno-CASEX", "CASEX", "  "]}
    )
    assert "-Wno-fatal" in cmd            # adapter baseline, always present
    assert "-Wno-WIDTHTRUNC" in cmd       # bare code normalized to a flag
    assert cmd.count("-Wno-CASEX") == 1   # flag/code duplicate collapsed
    # waivers precede the source files so Verilator applies them everywhere
    assert cmd.index("-Wno-fatal") < cmd.index("top.sv")


def test_build_is_parallel_and_make_flags_pass_through():
    """``--binary`` builds serially by default; a UVM model is thousands of
    translation units, so the adapter must use the machine and let a project
    dial the optimisation level down."""
    cmd, _ = _mocked_compile(["top.sv"], {"build_jobs": 8, "make_flags": "OPT_FAST=-O0"})
    assert cmd[cmd.index("--build-jobs") + 1] == "8"
    assert cmd[cmd.index("--MAKEFLAGS") + 1] == "OPT_FAST=-O0"
    cmd, _ = _mocked_compile(["top.sv"], {})
    assert int(cmd[cmd.index("--build-jobs") + 1]) >= 1  # defaults to cpu count
    assert "--MAKEFLAGS" not in cmd                      # opt-in only


def test_compile_timeout_is_project_overridable_and_uvm_sized():
    _, kw = _mocked_compile(["top.sv"], {"timeout": 42})
    assert kw["timeout"] == 42
    _, kw = _mocked_compile(["top.sv"], {})
    assert kw["timeout"] >= 1800  # a UVM C++ build takes far longer than 5 min
    _, kw = _mocked_compile(["top.sv"], {"timeout": "bogus"})
    assert kw["timeout"] >= 1800  # malformed value falls back, never crashes


def test_relative_uvm_home_and_mdir_resolve_against_project_root(tmp_path):
    """A project may vendor its own patched UVM tree; a relative ``uvm_home``
    (and obj dir) must resolve against the project root, not the CWD."""
    root = tmp_path / "proj"
    (root / "uvm_compat" / "src").mkdir(parents=True)
    (root / "uvm_compat" / "src" / "uvm_pkg.sv").write_text("package uvm_pkg;\nendpackage\n")
    cmd, _ = _mocked_compile(
        ["top.sv"],
        {
            "top": "top",
            "project_root": str(root),
            "uvm_home": "uvm_compat",
            "mdir": "_vobj",
        },
    )
    norm = [a.replace("\\", "/") for a in cmd]
    assert any(a.endswith("proj/uvm_compat/src/uvm_pkg.sv") for a in norm), norm
    assert any(
        a.startswith("-I") and a.endswith("proj/uvm_compat/src") for a in norm
    ), norm
    mdir = norm[norm.index("--Mdir") + 1]
    assert mdir.endswith("proj/_vobj"), mdir


def test_absolute_uvm_home_still_honoured(tmp_path):
    """An absolute uvm_home (a machine-wide UVM install) is used as given."""
    uvm = tmp_path / "uvm-1.2"
    (uvm / "src").mkdir(parents=True)
    (uvm / "src" / "uvm_pkg.sv").write_text("package uvm_pkg;\nendpackage\n")
    cmd, _ = _mocked_compile(
        ["top.sv"], {"project_root": str(tmp_path / "elsewhere"), "uvm_home": str(uvm)}
    )
    norm = [a.replace("\\", "/") for a in cmd]
    assert any(a.endswith("uvm-1.2/src/uvm_pkg.sv") for a in norm), norm
    assert not any("elsewhere" in a for a in norm), norm


def test_compile_empty_files_is_safe_failure():
    res = _adapter().compile([], {})
    assert res.ok is False
    assert "no source files" in res.error


def test_simulate_returns_first_waveform():
    # ``time.time()`` is the moment the run starts; the adapter only accepts
    # waveforms modified at/after it (minus a 2s slack), so the fake dumps must
    # look freshly written.
    with mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run"
    ) as run, mock.patch(
        "svstudio.adapters.sim_verilator.os.path.exists", return_value=True
    ), mock.patch(
        "svstudio.adapters.sim_verilator.os.listdir",
        return_value=["notes.txt", "dump.fst", "dump.vcd"],
    ), mock.patch(
        "svstudio.adapters.sim_verilator.os.path.getmtime",
        return_value=time.time() + 1,
    ):
        proc = mock.Mock()
        proc.returncode = 0
        proc.stdout = "sim output"
        proc.stderr = ""
        run.return_value = proc

        res = _adapter().simulate("/tmp/sim_bin", {"cwd": "/tmp"})
        assert res.ok is True
        # sorted -> .fst before .vcd
        assert res.data["waveform"].endswith("dump.fst")
        # binary invoked directly
        assert run.call_args[0][0] == ["/tmp/sim_bin"]


def test_simulate_ignores_stale_waveform_from_shared_scratch():
    """A VCD left behind by an unrelated run must not be reported as ours."""
    with mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run"
    ) as run, mock.patch(
        "svstudio.adapters.sim_verilator.os.path.exists", return_value=True
    ), mock.patch(
        "svstudio.adapters.sim_verilator.os.listdir",
        return_value=["someone_elses.vcd"],
    ), mock.patch(
        "svstudio.adapters.sim_verilator.os.path.getmtime",
        return_value=time.time() - 3600,  # an hour old
    ):
        proc = mock.Mock()
        proc.returncode = 0
        proc.stdout = ""
        proc.stderr = ""
        run.return_value = proc

        res = _adapter().simulate("/tmp/sim_bin", {"cwd": "/tmp"})
        assert res.ok is True
        assert res.data["waveform"] == ""


def test_simulate_missing_artifact_fails():
    res = _adapter().simulate("", {})
    assert res.ok is False
    assert "artifact" in res.error


def test_simulate_injects_uvm_testname_plusarg():
    """A no-arg ``run_test()`` top instantiates nothing without +UVM_TESTNAME
    and exits with a silent ``[NOCOMP]``. The adapter must forward the
    descriptor's ``uvm_test`` (preferred) as that plusarg -- mirroring the
    Questa adapter's ``test`` handling -- so the GUI / one-click CLI run passes
    without manual intervention."""
    with mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run"
    ) as run, mock.patch(
        "svstudio.adapters.sim_verilator.os.path.exists", return_value=True
    ), mock.patch(
        "svstudio.adapters.sim_verilator.os.listdir", return_value=[]
    ):
        run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
        _adapter().simulate("/tmp/sim_bin", {"cwd": "/tmp", "uvm_test": "uart_test_base"})
        cmd = run.call_args[0][0]
        assert cmd[0] == "/tmp/sim_bin"
        assert "+UVM_TESTNAME=uart_test_base" in cmd

    # Without uvm_test configured, the adapter must not invent a plusarg
    # (a non-UVM design would choke on an unknown +UVM_TESTNAME).
    with mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run"
    ) as run, mock.patch(
        "svstudio.adapters.sim_verilator.os.path.exists", return_value=True
    ), mock.patch(
        "svstudio.adapters.sim_verilator.os.listdir", return_value=[]
    ):
        run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
        _adapter().simulate("/tmp/sim_bin", {"cwd": "/tmp"})
        cmd = run.call_args[0][0]
        assert not any(a.startswith("+UVM_TESTNAME") for a in cmd)


def test_to_cygwin_normalizes_separators():
    """Windows->Cygwin path translation must accept forward, backward, and
    mixed separators (a ``C:/...`` uvm_home joined with ``\\src`` by
    os.path.join on Windows produces a mixed path)."""
    if os.name != "nt":
        pytest.skip("path translation only applies on Windows")
    V = VerilatorSimulatorAdapter
    assert V._to_cygwin("C:/intelFPGA/uvm-1.2/src/uvm_pkg.sv") == \
        "/cygdrive/c/intelFPGA/uvm-1.2/src/uvm_pkg.sv"
    assert V._to_cygwin("C:\\intelFPGA\\uvm-1.2\\src\\uvm_pkg.sv") == \
        "/cygdrive/c/intelFPGA/uvm-1.2/src/uvm_pkg.sv"
    # mixed separators (the bug case surfaced by the UART-UVM descriptor)
    assert V._to_cygwin("C:/intelFPGA/uvm-1.2\\src\\uvm_pkg.sv") == \
        "/cygdrive/c/intelFPGA/uvm-1.2/src/uvm_pkg.sv"
    # relative / already-POSIX paths pass through unchanged
    assert V._to_cygwin("top") == "top"
    assert V._to_cygwin("/cygdrive/c/foo/bar.sv") == "/cygdrive/c/foo/bar.sv"
