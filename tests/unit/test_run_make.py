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
"""Unit + E2E tests for the Project Makefile runner adapter.

This adapter is what makes *downloaded open-source verification projects* (they
almost all ship their own Makefile) runnable with one click: open the folder,
pick the ``make`` simulator, click Run, and the IDE shells out to
``make <sim_target>`` with ``UVM_HOME`` exported.

``make`` itself is not present in this sandbox, so the E2E test installs a
*synthetic* ``make`` (a small Python script driven through ``make_cmd``) that
re-enacts a real project flow: it compiles the iverilog-compatible
``sv_verify_counter`` fixture with the real iverilog on PATH and runs it. That
proves the whole chain end-to-end (project Makefile -> iverilog compile ->
simulate -> VERIFICATION PASSED) without depending on a real ``make`` binary.

We avoid pytest's ``tmp_path`` fixture on purpose: the WorkBuddy shim's trash
hook raises a "network path" OSError when tearing down ``.pytest-tmp``. All temp
dirs here live under a normal project path and are removed in ``finally``.
"""
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from svstudio.adapters.run_make import MakeRunnerAdapter  # noqa: E402

_FIXTURE = os.path.normpath(
    os.path.join(ROOT, "svstudio", "selftest", "fixtures", "sv_verify_counter")
)
# Normal project path (NOT .pytest-tmp) to dodge the shim teardown OSError.
_WORK = os.path.join(os.path.dirname(__file__), ".make_e2e")

# Only the E2E case below replays a real verification flow through iverilog;
# the pure contract tests stay runnable on a host without an EDA toolchain.
_IVERILOG_OK = (shutil.which("iverilog") is not None
                and shutil.which("vvp") is not None)

# A fake "make" that replays a real verification flow using the sandbox's
# iverilog: compile the counter fixture, run it, and surface the UVM_HOME the
# IDE exported so the test can assert it propagated.
_FAKE_MAKE = '''
import os, subprocess, sys
target = sys.argv[1] if len(sys.argv) > 1 else "sim"
fx = os.environ["SV_FIXTURE"]
sim_dir = os.path.join(fx, "sim")
pkg = os.path.join(fx, "tb", "tb_pkg.sv")
rtl = os.path.join(fx, "rtl", "counter.sv")
top = os.path.join(fx, "tb", "top.sv")
if target in ("sim", "all"):
    subprocess.run(["iverilog", "-g2012", "-o", "sim.vvp", pkg, rtl, top],
                   check=True, cwd=sim_dir)
    out = subprocess.run(["vvp", "sim.vvp"], capture_output=True, text=True,
                         cwd=sim_dir)
    sys.stdout.write(out.stdout)
    sys.stdout.write("SVSTUDIO_UVM_HOME=" + os.environ.get("UVM_HOME", "") + "\\n")
sys.exit(0)
'''


def _work_fixture():
    if os.path.isdir(_WORK):
        shutil.rmtree(_WORK, ignore_errors=True)
    shutil.copytree(_FIXTURE, _WORK)
    return _WORK


def _clean():
    try:
        shutil.rmtree(_WORK, ignore_errors=True)
    except Exception:
        pass


def _write_fake_make(dest):
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write(textwrap.dedent(_FAKE_MAKE))


def test_make_runner_builds_command():
    adp = MakeRunnerAdapter(make_cmd="make", compile_target="sv_cmp", sim_target="run_test")
    assert adp.make_cmd.split() + ["sv_cmp"] == ["make", "sv_cmp"]
    assert adp.sim_target == "run_test"


def test_make_runner_availability():
    # sys.executable is always resolvable -> available
    assert MakeRunnerAdapter(make_cmd=sys.executable).is_available() is True
    # a nonsense command -> not available (no 空头支票)
    assert MakeRunnerAdapter(make_cmd="no_such_make_xyz").is_available() is False


@pytest.mark.skipif(
    not _IVERILOG_OK,
    reason="Icarus Verilog (iverilog/vvp) is not installed on this host",
)
def test_make_runner_exports_uvm_home_and_runs_e2e(monkeypatch):
    """One-click run of an open-source-style verification project: the adapter
    shells out to make <sim_target> with UVM_HOME exported, and the project's
    own flow (here replayed by the synthetic make via real iverilog) passes."""
    fx = _work_fixture()
    try:
        script = os.path.join(fx, "sim", "_fakemake_e2e.py")
        _write_fake_make(script)
        monkeypatch.setenv("SV_FIXTURE", fx)
        adp = MakeRunnerAdapter(
            make_cmd=f"{sys.executable} {script}",
            cwd=os.path.join(fx, "sim"),
            uvm_home="/tmp/my_uvm_lib",
        )
        res = adp.simulate("", {})
        assert res.ok is True, res.stderr
        assert "VERIFICATION PASSED" in res.stdout, res.stdout
        # The UVM_HOME the IDE configured must reach the project's Makefile.
        assert "SVSTUDIO_UVM_HOME=/tmp/my_uvm_lib" in res.stdout, res.stdout
    finally:
        _clean()


def test_make_runner_compile_target_is_honored(monkeypatch):
    # subprocess is mocked, so the make_cmd target need not exist as a file;
    # we only assert the configured compile_target is passed through.
    captured = {}

    def spy(cmd, **kwargs):
        captured.setdefault("cmds", []).append(list(cmd))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    adp = MakeRunnerAdapter(make_cmd=f"{sys.executable} /nonexistent/fakemake.py",
                             cwd=_FIXTURE, uvm_home="/tmp/u")
    with mock.patch("subprocess.run", side_effect=spy):
        res = adp.compile([], {"compile_target": "sv_cmp"})
    assert res.ok is True
    assert captured["cmds"][0][-1] == "sv_cmp"


def test_make_runner_uvm_home_from_env(monkeypatch):
    monkeypatch.setenv("UVM_HOME", "/env/uvm/home")
    adp = MakeRunnerAdapter()
    assert adp.uvm_home == "/env/uvm/home"
