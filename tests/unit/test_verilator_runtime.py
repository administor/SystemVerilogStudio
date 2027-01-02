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
"""Shared Verilator runtime: discovery, path dialect, artifact naming.

These lock down drift that already cost real debugging time:

* the lint adapter reported a Cygwin Verilator as "missing" while the
  simulator adapter used it happily -- one binary, two answers;
* paths were translated to ``/cygdrive/...`` unconditionally, so the ``.py``
  self-test emulator (and any native Windows Verilator) got a path shape it
  cannot resolve;
* the emulator kept writing ``V<prefix>`` after the adapter moved to
  ``--binary``'s real ``<prefix>`` naming, so ``simulate`` could never find
  what ``compile`` had just produced.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from unittest import mock

import pytest

from svstudio.adapters.lint_verilator import VerilatorLinterAdapter
from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter
from svstudio.adapters.verilator_runtime import VerilatorRuntimeMixin
import svstudio.adapters.verilator_runtime as vrt

EMU = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..",
                 "svstudio", "selftest", "verilator_emu.py")
)

COUNTER = """
module tiny (input wire clk, output reg [3:0] q);
  initial q = 0;
  always @(posedge clk) q <= q + 1;
endmodule

module tb;
  reg clk = 0;
  wire [3:0] q;
  tiny dut(.clk(clk), .q(q));
  initial begin
    $dumpfile("tiny.vcd");
    $dumpvars(0, tb);
    repeat (8) #5 clk = ~clk;
    $finish;
  end
endmodule
"""


def _write(d: str, name: str, text: str) -> str:
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return p


# --- one binary, one answer -------------------------------------------------
def test_lint_and_sim_adapters_agree_on_availability():
    """They drive the same executable; disagreeing means one of them lies."""
    assert (
        VerilatorLinterAdapter().is_available()
        == VerilatorSimulatorAdapter().is_available()
    )


def test_pinned_missing_binary_reports_unavailable():
    """No 空头支票: a pinned path that does not exist must not be papered over
    by auto-discovering some other Verilator."""
    missing = os.path.join(tempfile.gettempdir(), "no_such_verilator_bin")
    assert VerilatorSimulatorAdapter(path=missing).is_available() is False
    assert VerilatorLinterAdapter(path=missing).is_available() is False


def test_autodiscovery_only_applies_to_the_unconfigured_default():
    a = VerilatorSimulatorAdapter()
    assert a._may_autodiscover() is (os.name == "nt")
    pinned = VerilatorSimulatorAdapter(path=r"C:\tools\verilator\bin\verilator")
    assert pinned._may_autodiscover() is False


# --- path dialect follows the binary ---------------------------------------
def test_python_emulator_gets_host_paths_not_cygwin_ones():
    a = VerilatorSimulatorAdapter(path=EMU)
    assert a._needs_cygwin_paths() is False
    p = os.path.join("C:" + os.sep, "src", "top.sv") if os.name == "nt" else "/src/top.sv"
    assert a._host_to_tool(p) == p


@pytest.mark.skipif(os.name != "nt", reason="Cygwin path dialect is Windows-only")
def test_cygwin_binary_gets_posix_paths():
    a = VerilatorSimulatorAdapter(path="verilator")
    with mock.patch.object(a, "_needs_cygwin_paths", return_value=True):
        assert a._host_to_tool(r"C:\src\top.sv") == "/cygdrive/c/src/top.sv"
        assert a._tool_to_host("/cygdrive/c/src/top.sv") == r"C:\src\top.sv"


# --- artifact naming contract ----------------------------------------------
def test_artifact_name_is_the_prefix_verbatim():
    """Real Verilator's ``--binary`` link target is ``$(VM_PREFIX)`` -- the
    familiar ``Vtop`` only appears because ``V<top>`` is the default prefix."""
    got = VerilatorSimulatorAdapter._artifact_path("/obj", "uart_uvm")
    expected = "uart_uvm.exe" if os.name == "nt" else "uart_uvm"
    assert os.path.basename(got) == expected


def test_emulator_writes_the_artifact_the_adapter_looks_for():
    """compile -> simulate must agree on the filename without any fixup."""
    a = VerilatorSimulatorAdapter(path=EMU)
    with tempfile.TemporaryDirectory() as d:
        src = _write(d, "tiny.sv", COUNTER)
        mdir = os.path.join(d, "obj")
        r = a.compile([src], {"mdir": mdir, "prefix": "top"})
        assert r.ok, r.stderr
        artifact = r.data["artifact"]
        assert os.path.basename(artifact) in ("top", "top.exe")
        # simulate() resolves the script shim standing in for the binary
        assert os.path.isfile(a._resolve_run_target(artifact))


def test_emulator_rejects_flags_it_does_not_know():
    """If the adapter grows a value-taking flag, the emulator must say so --
    previously '--build-jobs 4' left a bare '4' that became a *source file*."""
    proc = subprocess.run(
        [sys.executable, EMU, "--binary", "--Mdir", ".", "--prefix", "top",
         "--totally-new-flag", "7", "x.sv"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 2
    assert "drifted" in proc.stderr


def test_emulator_accepts_the_flags_the_adapter_actually_sends():
    """The real compile() command line must round-trip through the stand-in."""
    a = VerilatorSimulatorAdapter(path=EMU)
    with tempfile.TemporaryDirectory() as d:
        src = _write(d, "tiny.sv", COUNTER)
        mdir = os.path.join(d, "obj")
        r = a.compile(
            [src],
            {"mdir": mdir, "prefix": "top", "top": "tb",
             "build_jobs": 4, "make_flags": "OPT_FAST=-O0",
             "waivers": ["WIDTHTRUNC"]},
        )
        assert r.ok, r.stderr
        assert "drifted" not in r.stderr


# --- SVStudio ships its own Verilator (source checkout too) -----------------
def _repo_tools_dir() -> str:
    """Mirrors ``_own_tools_candidate_dirs``' source-tree candidate."""
    plat = "win" if os.name == "nt" else (
        "mac" if sys.platform == "darwin" else "linux")
    pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(vrt.__file__)))
    return os.path.join(pkg_dir, "tools", plat)


def test_own_tools_candidates_include_repo_tools_tree():
    """A cloned (non-frozen) checkout must consider svstudio/tools/<plat> so
    SVStudio elaborates UVM with *its own* Verilator, no host install."""
    assert _repo_tools_dir() in VerilatorRuntimeMixin._own_tools_candidate_dirs()


@pytest.mark.skipif(os.name != "nt", reason="svstudio/tools/win only shipped on Windows")
def test_bundled_tools_dir_resolves_repo_tools_win():
    """On Windows the repo's own svstudio/tools/win is the bundled dir when
    its verilator_bin.exe is present."""
    a = VerilatorSimulatorAdapter(path="verilator")
    expect = _repo_tools_dir()
    assert os.path.isfile(os.path.join(expect, "verilator_bin.exe"))
    assert a._bundled_tools_dir() == expect


@pytest.mark.skipif(os.name != "nt", reason="svstudio/tools/win only shipped on Windows")
def test_default_path_resolves_to_repo_tools_win():
    """The default 'verilator' path resolves to SVStudio's own binary."""
    a = VerilatorSimulatorAdapter(path="verilator")
    assert a._resolve_binary() == os.path.join(_repo_tools_dir(), "verilator_bin.exe")


def test_pinned_missing_binary_still_unavailable_when_own_verilator_present():
    """Even if SVStudio's own Verilator ships in the repo, a *pinned* path
    that does not exist must report unavailable — the bundled binary must
    never paper over an explicit, missing pin (no 空头支票)."""
    missing = os.path.join(tempfile.gettempdir(), "no_such_verilator_bin")
    a = VerilatorSimulatorAdapter(path=missing)
    assert a.is_available() is False


# --- compile degrades to elaboration when no C++ toolchain is present --------
def test_compile_without_toolchain_falls_back_to_lint_only():
    """On a host lacking g++/make (e.g. the standalone frozen exe, which ships
    Verilator but not a toolchain) compile() must degrade to ``--lint-only``
    elaboration rather than failing to launch ``--binary``."""
    a = VerilatorSimulatorAdapter(path="verilator")
    captured: dict = {}
    fake = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    def _fake_run(*args, **kwargs):
        captured["cmd"] = list(args[0])
        return fake

    with mock.patch.object(a, "_cpp_toolchain_present", return_value=False), \
         mock.patch.object(a, "_resolve_binary", return_value="verilator_bin.exe"), \
         mock.patch.object(subprocess, "run", side_effect=_fake_run):
        with tempfile.TemporaryDirectory() as d:
            src = _write(d, "t.sv", COUNTER)
            r = a.compile([src], {"prefix": "p", "top": "tb"})
    cmd = captured["cmd"]
    assert "--lint-only" in cmd, cmd
    assert "--binary" not in cmd, cmd
    assert r.data.get("elaborated") is True
    assert r.data.get("artifact") == ""


def test_compile_binary_toolchain_failure_degrades_to_elaboration():
    """Even when a C++ toolchain *looks* present (shutil.which finds make),
    Verilator's internal ``system(make)`` can still fail to launch it (e.g.
    ``returned unexpected value of 127`` / ``command not found`` on a host where
    the toolchain isn't reachable from the binary's own process). compile() must
    detect that *environmental* failure and degrade to ``--lint-only``
    elaboration rather than reporting it as a design error."""
    a = VerilatorSimulatorAdapter(path="verilator")
    seen: dict = {"binary": [], "elaborate": []}
    bin_proc = subprocess.CompletedProcess(
        args=[], returncode=1, stdout="",
        stderr="%Error: Internal Error: "
               "../V3Os.cpp:471: system(make -C /cygdrive/c/x -f tiny.mk -j 4) "
               "returned unexpected value of 127\n",
    )
    elab_proc = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    def _fake_run(*args, **kwargs):
        argv = list(args[0])
        if "--binary" in argv:
            seen["binary"].append(argv)
            return bin_proc
        seen["elaborate"].append(argv)
        return elab_proc

    with mock.patch.object(a, "_cpp_toolchain_present", return_value=True), \
         mock.patch.object(a, "_resolve_binary", return_value="verilator_bin.exe"), \
         mock.patch.object(subprocess, "run", side_effect=_fake_run):
        with tempfile.TemporaryDirectory() as d:
            src = _write(d, "t.sv", COUNTER)
            r = a.compile([src], {"prefix": "p", "top": "tb"})
    assert seen["binary"], "should have attempted --binary first"
    assert seen["elaborate"], "should have degraded to --lint-only"
    assert "--binary" in seen["binary"][0]
    assert "--lint-only" in seen["elaborate"][0]
    assert r.data.get("elaborated") is True
    assert r.data.get("artifact") == ""
    assert r.ok is True
    # The degrade reason should be recorded on the elaboration stage.
    notes = [s.get("note") for s in r.data.get("stages", [])]
    assert any(n and "degraded" in n for n in notes), notes


def test_compile_binary_user_code_error_is_not_degraded():
    """A genuine design error from --binary must NOT be silently downgraded to
    elaboration -- the user needs to see it as a compile failure."""
    a = VerilatorSimulatorAdapter(path="verilator")
    seen: dict = {"binary": [], "elaborate": []}
    bin_proc = subprocess.CompletedProcess(
        args=[], returncode=1, stdout="",
        stderr="%Error: top.sv:3:9: Syntax error in 'foo'\n",
    )

    def _fake_run(*args, **kwargs):
        argv = list(args[0])
        if "--binary" in argv:
            seen["binary"].append(argv)
            return bin_proc
        seen["elaborate"].append(argv)
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    with mock.patch.object(a, "_cpp_toolchain_present", return_value=True), \
         mock.patch.object(a, "_resolve_binary", return_value="verilator_bin.exe"), \
         mock.patch.object(subprocess, "run", side_effect=_fake_run):
        with tempfile.TemporaryDirectory() as d:
            src = _write(d, "t.sv", COUNTER)
            r = a.compile([src], {"prefix": "p", "top": "tb"})
    assert seen["binary"], "should have attempted --binary"
    assert not seen.get("elaborate"), "real design error must not trigger degrade"
    assert r.ok is False
    assert r.data.get("elaborated") is not True


# --- the bundled Verilator must actually elaborate real SystemVerilog --------
@pytest.mark.skipif(os.name != "nt", reason="bundled Verilator is Windows-only")
def test_bundled_verilator_elaborates_a_real_sv():
    """The binary SVStudio ships in svstudio/tools/win must really elaborate a
    SystemVerilog design — that is the whole point of bundling it. A timing-free
    design so the default ``--lint-only`` (no ``--timing``) accepts it."""
    a = VerilatorLinterAdapter(path="verilator")
    if not a._bundled_tools_dir():
        pytest.skip("bundled verilator_bin.exe not present")
    good = (
        "module tiny (input wire clk, output reg [3:0] q);\n"
        "  always @(posedge clk) q <= q + 1;\n"
        "endmodule\n"
    )
    with tempfile.TemporaryDirectory() as d:
        src = _write(d, "tiny.sv", good)
        r = a.lint([src], {})
        assert r.ok, r.stderr


@pytest.mark.skipif(os.name != "nt", reason="bundled Verilator is Windows-only")
def test_bundled_verilator_reports_elaboration_errors():
    """And it must surface a precise diagnostic for a broken design."""
    a = VerilatorLinterAdapter(path="verilator")
    if not a._bundled_tools_dir():
        pytest.skip("bundled verilator_bin.exe not present")
    with tempfile.TemporaryDirectory() as d:
        bad = _write(d, "bad.sv", "module m; assign a = ; endmodule\n")
        r = a.lint([bad], {})
        assert not r.ok
        assert r.data["diagnostics"], r.stderr


@pytest.mark.skipif(os.name != "nt", reason="bundled Verilator is Windows-only")
def test_bundled_verilator_compile_elaborates_via_fallback():
    """compile() in elaboration mode (the no-C++-toolchain fallback) must run
    the bundled binary and report success with no simulation artifact."""
    a = VerilatorSimulatorAdapter(path="verilator")
    if not a._bundled_tools_dir():
        pytest.skip("bundled verilator_bin.exe not present")
    good = (
        "module tiny (input wire clk, output reg [3:0] q);\n"
        "  always @(posedge clk) q <= q + 1;\n"
        "endmodule\n"
    )
    with tempfile.TemporaryDirectory() as d:
        src = _write(d, "tiny.sv", good)
        r = a.compile([src], {"elaborate_only": True, "top": "tiny"})
        assert r.ok, r.stderr
        assert r.data.get("elaborated") is True
        assert r.data.get("artifact") == ""


# --- bundled Verilator Cygwin runtime layout --------------------------------
@pytest.mark.skipif(os.name != "nt", reason="bundled Verilator is Windows-only")
def test_bundled_cygwin_dlls_are_not_next_to_the_binary():
    """cygwin1.dll beside verilator_bin.exe hijacks Cygwin's root detection.

    Cygwin derives its root from the directory holding cygwin1.dll. Loaded
    from ``svstudio/tools/win/`` it picks ``svstudio/tools`` as root, so its
    internal ``system(make ...)`` cannot find /bin/sh and every --binary
    build dies with ``returned unexpected value of 127``. The DLLs therefore
    live in a ``cygwin/`` subdirectory kept off the executable directory.
    """
    tools = _repo_tools_dir()
    if not os.path.isfile(os.path.join(tools, "verilator_bin.exe")):
        pytest.skip("bundled verilator_bin.exe not present")
    assert not os.path.isfile(os.path.join(tools, "cygwin1.dll"))
    assert os.path.isfile(os.path.join(tools, "cygwin", "cygwin1.dll"))
    # verilated.mk invokes $(VERILATOR_ROOT)/bin/verilator_includer
    assert os.path.isfile(os.path.join(tools, "bin", "verilator_includer"))


@pytest.mark.skipif(os.name != "nt", reason="bundled Verilator is Windows-only")
def test_bundled_verilator_runtime_env_ordering():
    """Bundled binary gets Cygwin path dialect; the bundled DLL fallback dir
    sits *after* real Cygwin bins so an installed Cygwin's cygwin1.dll (with
    the right root) wins when present."""
    a = VerilatorSimulatorAdapter(path="verilator")
    if not a._bundled_tools_dir():
        pytest.skip("bundled verilator_bin.exe not present")
    assert a._needs_cygwin_paths() is True
    entries = a._verilator_env(["verilator", "--binary"])["PATH"].split(os.pathsep)
    tools = _repo_tools_dir()
    assert tools in entries
    fallback = os.path.join(tools, "cygwin")
    if os.path.isdir(fallback):
        assert fallback in entries
        for real_bin in a._cygwin_bin_candidates():
            if real_bin in entries:
                assert entries.index(real_bin) < entries.index(fallback)


@pytest.mark.skipif(os.name != "nt", reason="bundled Verilator is Windows-only")
def test_bundled_verilator_env_reorders_preinstalled_cygwin_bin(monkeypatch):
    """If PATH already contains the bundled fallback ahead of a real Cygwin
    bin (e.g. launched from a Cygwin/MSYS shell), the env builder must move
    the real Cygwin bin before the fallback -- otherwise cygwin1.dll root
    detection is hijacked by the bundled copy."""
    a = VerilatorSimulatorAdapter(path="verilator")
    if not a._bundled_tools_dir():
        pytest.skip("bundled verilator_bin.exe not present")
    tools = _repo_tools_dir()
    fallback = os.path.join(tools, "cygwin")
    if not os.path.isdir(fallback):
        pytest.skip("bundled cygwin fallback dir not present")
    real_bin = r"C:\fake-cygwin\bin"
    monkeypatch.setattr(
        VerilatorSimulatorAdapter, "_cygwin_bin_candidates",
        staticmethod(lambda: [real_bin]),
    )
    monkeypatch.setenv("PATH", os.pathsep.join(
        [fallback, r"C:\Windows", real_bin, r"C:\Windows\System32"]))
    entries = a._verilator_env(["verilator", "--binary"])["PATH"].split(os.pathsep)
    assert entries.index(real_bin) < entries.index(fallback)


@pytest.mark.skipif(os.name != "nt", reason="bundled Verilator is Windows-only")
def test_make_prefers_cygwin_shim_root(tmp_path):
    """`make` must run from the same Cygwin root (the shim) as every other
    build child. The host-root make.exe loads its own cygwin1.dll, cannot spawn
    /bin/sh from that root, and every recipe then fails with a bare
    ``Error 127`` (verilated.o etc.) after Verilator has already succeeded."""
    a = VerilatorSimulatorAdapter(path="verilator")
    shim = tmp_path / "cygroot" / "bin"
    shim.mkdir(parents=True)
    (shim / "make.exe").write_bytes(b"make")
    host = tmp_path / "cygwin64" / "bin"
    host.mkdir(parents=True)
    (host / "make.exe").write_bytes(b"make")
    with mock.patch.object(VerilatorSimulatorAdapter, "_needs_cygwin_paths",
                           return_value=True), \
         mock.patch.object(VerilatorSimulatorAdapter,
                           "_cygwin_bin_candidates",
                           staticmethod(lambda: [str(host)])), \
         mock.patch.object(VerilatorRuntimeMixin,
                           "ensure_cygwin_dll_shim",
                           staticmethod(lambda: str(shim))):
        assert a._make_binary() == str(shim / "make.exe")


# --- incremental build cache ------------------------------------------------
def test_incremental_build_cache_round_trip(tmp_path):
    """An unchanged build stamp turns compile into an instant cache hit; a
    different signature or a missing artifact misses."""
    a = VerilatorSimulatorAdapter(path="verilator")
    mdir = tmp_path / "obj"
    mdir.mkdir()
    prefix = "top"
    artifact = mdir / ("top.exe" if os.name == "nt" else "top")
    artifact.write_bytes(b"binary")
    to_host = lambda p: p
    a._write_build_stamp("sig-1", str(mdir), prefix, str(artifact), to_host)
    r = a._cached_build("sig-1", str(mdir), prefix, to_host,
                        ["verilator", "--binary"], {})
    assert r is not None and r.ok
    assert r.data["cached"] is True
    assert r.data["artifact"] == str(artifact)
    assert r.data["runnable"] is True
    # Changed sources (different signature) -> rebuild.
    assert a._cached_build("sig-2", str(mdir), prefix, to_host, [], {}) is None
    # Deleted artifact -> rebuild.
    artifact.unlink()
    assert a._cached_build("sig-1", str(mdir), prefix, to_host, [], {}) is None


def test_build_signature_changes_with_source_content(tmp_path):
    a = VerilatorSimulatorAdapter(path="verilator")
    src = tmp_path / "top.sv"
    src.write_text("module top; endmodule\n", encoding="utf-8")
    opts = {"incdirs": [], "uvm_home": ""}
    cmd = ["verilator", "--binary", "--Mdir", str(tmp_path / "obj")]
    sig1 = a._build_signature(cmd, [str(src)], opts, "verilator",
                              str(tmp_path), lambda p: p)
    src.write_text("module top; wire x; endmodule\n", encoding="utf-8")
    sig2 = a._build_signature(cmd, [str(src)], opts, "verilator",
                              str(tmp_path), lambda p: p)
    assert sig1 != sig2


def test_sync_generated_preserves_identical_file_mtime(tmp_path):
    """Incremental UVM builds depend on unchanged generated files keeping
    their old timestamps so cached .o objects stay valid."""
    gen = tmp_path / "gen"
    obj = tmp_path / "obj"
    gen.mkdir()
    obj.mkdir()
    (gen / "same.cpp").write_text("// identical\n", encoding="utf-8")
    (obj / "same.cpp").write_text("// identical\n", encoding="utf-8")
    old = 1700000000  # far in the past
    os.utime(obj / "same.cpp", (old, old))
    (gen / "changed.cpp").write_text("// new content\n", encoding="utf-8")
    (obj / "changed.cpp").write_text("// old content\n", encoding="utf-8")
    (gen / "added.h").write_text("#pragma once\n", encoding="utf-8")

    changed = VerilatorSimulatorAdapter._sync_generated(str(gen), str(obj))
    assert changed == 2
    assert int(os.path.getmtime(obj / "same.cpp")) == old
    assert (obj / "changed.cpp").read_text() == "// new content\n"
    assert (obj / "added.h").read_text() == "#pragma once\n"
