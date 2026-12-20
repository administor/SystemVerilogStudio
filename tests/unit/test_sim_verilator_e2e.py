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
"""End-to-end verification of the Verilator adapter chain (mocked subprocess).

These tests do NOT require a real Verilator binary. Instead they emulate
Verilator's *actual filesystem behaviour* discovered from its docs:

* ``verilator --binary --Mdir D --prefix P ...`` writes the executable to
  ``D/<P>`` (``.exe`` on Windows) and may emit ``%Error``/``%Warning`` lines.
* running that executable writes a ``.vcd``/``.fst`` waveform into its cwd.

So the full ``compile -> artifact -> simulate -> waveform`` and
``SVStudio.simulate`` / ``regress`` chains are exercised for real, proving
the corrected artifact-naming fix works against Verilator's contract.
"""
from __future__ import annotations

import os
from unittest import mock

import pytest

from svstudio.adapters.base import ToolResult
from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter


def _verilator_side_effect(with_error: bool = False, vcd_name: str = "dump.vcd"):
    def _run(cmd, *a, **k):
        proc = mock.Mock()
        # Discriminate a Verilator *compile* invocation by its own flags rather
        # than the program basename: the resolved binary is now SVStudio's
        # bundled verilator_bin.exe (an absolute path) when one ships in
        # svstudio/tools/<plat>/, so cmd[0] is no longer the literal
        # "verilator". The produced-binary run carries no --binary/--lint-only.
        if cmd and ("--binary" in cmd or "--lint-only" in cmd):
            # faithfully parse the very flags the adapter emits
            mdir = cmd[cmd.index("--Mdir") + 1]
            prefix = cmd[cmd.index("--prefix") + 1]
            # The adapter hands Cygwin-style paths to the (Cygwin) Verilator;
            # emulate that by resolving them back to real Windows paths so the
            # mock can materialise the artifact where the adapter expects it.
            mdir = VerilatorSimulatorAdapter._to_windows(mdir)
            artifact = VerilatorSimulatorAdapter._artifact_path(mdir, prefix)
            os.makedirs(mdir, exist_ok=True)
            with open(artifact, "w") as fh:
                fh.write("// emulated verilator binary\n")
            proc.returncode = 1 if with_error else 0
            proc.stdout = ""
            proc.stderr = (
                "%Error: top.sv:3:5: Syntax error in 'x'\n"
                if with_error
                else "%Warning-UNUSED: top.sv:2:0: Signal is not used\n"
            )
        else:
            # the produced binary runs and dumps a waveform into cwd
            cwd = k.get("cwd") or "."
            os.makedirs(cwd, exist_ok=True)
            with open(os.path.join(cwd, vcd_name), "w") as fh:
                fh.write("dummy vcd\n")
            proc.returncode = 0
            proc.stdout = "Hello from sim\n"
            proc.stderr = ""
        return proc

    return _run


def test_compile_builds_artifact_then_simulate_finds_waveform(tmp_path):
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="verilator"
    ), mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run",
        side_effect=_verilator_side_effect(),
    ) as run:
        a = VerilatorSimulatorAdapter(path="verilator", trace=True)
        compiled = a.compile(["top.sv"], {"top": "top"})

        # command carries the deterministic --Mdir/--prefix/--trace flags
        cmd = run.call_args_list[0][0][0]
        assert "--Mdir" in cmd and "--prefix" in cmd and "--trace" in cmd
        assert "--top-module" in cmd and "top" in cmd
        # compile succeeded and produced a REAL file at the resolved path
        assert compiled.ok is True
        artifact = compiled.data["artifact"]
        # --binary names the executable exactly <prefix> (here "top")
        expected = "top" + (".exe" if os.name == "nt" else "")
        assert os.path.basename(artifact) == expected
        assert os.path.exists(artifact)

        # simulate runs the produced artifact and discovers the waveform
        sim = a.simulate(artifact, {"cwd": os.path.dirname(artifact)})
        assert sim.ok is True
        assert sim.data["waveform"].endswith("dump.vcd")
        # the binary was executed directly
        assert run.call_args_list[1][0][0] == [artifact]


def test_compile_error_blocks_simulation_and_omits_artifact():
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="verilator"
    ), mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run",
        side_effect=_verilator_side_effect(with_error=True),
    ):
        a = VerilatorSimulatorAdapter(path="verilator", trace=True)
        compiled = a.compile(["top.sv"], {})
        assert compiled.ok is False
        assert compiled.data["artifact"] == ""  # no artifact on failure
        assert any(d["severity"] == "error" for d in compiled.data["diagnostics"])


def test_suite_simulate_end_to_end(tmp_path):
    """SVStudio.simulate -> adapter -> artifact -> waveform, all real."""
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="verilator"
    ), mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run",
        side_effect=_verilator_side_effect(),
    ):
        from svstudio.suite import SVStudio

        s = SVStudio()
        s.select_simulator("verilator")
        res = s.simulate(["top.sv"], {"top": "top"})
        assert res.ok is True
        assert res.data["waveform"].endswith("dump.vcd")


def test_regress_end_to_end_runs_full_source_set(tmp_path):
    """regress.list drives the whole chain with the emulated backend."""
    (tmp_path / "regress.list").write_text(
        "top_a tests/tb_a.sv\n", encoding="utf-8"
    )
    (tmp_path / "design.sv").write_text("module m; endmodule", encoding="utf-8")
    # Emulate SVStudio.simulate end-to-end through the real adapter, pinned to
    # verilator so the (sandbox-installed) iverilog fallback doesn't shadow it.
    from svstudio.suite import SVStudio
    from svstudio.regress import RegressionRunner

    suite = SVStudio()
    suite.select_simulator("verilator")
    with mock.patch(
        "svstudio.adapters.sim_verilator.shutil.which", return_value="verilator"
    ), mock.patch(
        "svstudio.adapters.sim_verilator.subprocess.run",
        side_effect=_verilator_side_effect(),
    ):
        runner = RegressionRunner(suite=suite, root=str(tmp_path))
        rep = runner.run(
            str(tmp_path / "regress.list"),
            {"root": str(tmp_path), "files": [str(tmp_path / "design.sv")]},
        )
    assert rep["total"] == 1 and rep["passed"] == 1
    assert rep["results"][0]["waveform"].endswith("dump.vcd")
