# ============================================================================
# SystemVerilogStudio
# Copyright (c) 2026 Simon. All Rights Reserved By Simon.
# Author: Simon
# Version: 0.1.0
# Developed: 2026-12
# Contact: QQ 1470240938
# License: Non-commercial use only. Commercial use requires permission.
# Notice: Developed with the assistance of AI. Development is in progress.
# ============================================================================
"""Verilator simulator adapter (LGPL-3.0).

Verilator is invoked ONLY as an independent subprocess — never linked or
inlined — so the IDE's own license is unaffected (ROADMAP §6.3). This adapter
implements the frozen ``SimulatorAdapter`` contract: ``compile`` builds a
simulation binary from the full SV source set; ``simulate`` runs it and
captures the log + any VCD/FST waveform.

Verilator diagnostic lines look like::

    %Error: top.sv:12:9: Syntax error in '...'
    %Warning-UNUSED: top.sv:5:0: Signal is not used

We parse these into structured ``diagnostics`` so the IDE can jump to the
offending ``file:line``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

from .base import SimulatorAdapter, ToolKind, ToolResult, REGISTRY, stage_log
from .verilator_runtime import VerilatorRuntimeMixin

# Verilator makes *warnings* fatal by default, so a lint-clean-by-its-own-rules
# library such as UVM (thousands of WIDTHTRUNC/SYMRSVDWORD notes) would abort a
# build that has no real error. An IDE must surface those as diagnostics, not
# refuse to build -- so we demote warnings and let ``_parse`` report them.
_DEFAULT_WAIVERS = ("-Wno-fatal",)

# Building a real UVM testbench compiles ~thousands of generated C++ classes;
# 5 minutes is nowhere near enough. Kept overridable per project/call.
_DEFAULT_COMPILE_TIMEOUT = 3600
_DEFAULT_SIM_TIMEOUT = 600

# Signatures of a ``--binary`` build that died for *environmental* reasons
# (the host has no usable C++ toolchain reachable from Verilator's internal
# ``system(make)`` call) rather than a defect in the user's code. When one of
# these appears, compile() degrades to ``--lint-only`` elaboration instead of
# reporting a confusing hard failure. See :meth:`_is_toolchain_environment_failure`.
_TOOLCHAIN_ENV_FAILURE_RE = re.compile(
    r"(returned unexpected value of \d+"          # V3Os.cpp system(make) rc
    r"|command not found"                          # make/g++ not on PATH
    r"|error while loading shared libraries"        # cygwin1.dll missing
    r"|%Error: Internal Error:.*\bsystem\()",         # internal system() spawn
    re.IGNORECASE,
)

# Verilator refuses ANY design containing #delay / event controls unless
# --timing (or --no-timing) is passed. A commercial IDE must enable the flag
# itself instead of surfacing %Error-NEEDTIMINGOPT and making the user guess.
# Detection is error-driven, so a design *without* timing constructs keeps its
# original command and semantics (never silently recompiled with changed timing).
_NEED_TIMING_RE = re.compile(
    r"NEEDTIMINGOPT|Use --timing or --no-timing", re.IGNORECASE)


def _with_timing_flag(cmd: List[str]) -> Optional[List[str]]:
    """Return ``cmd`` with ``--timing`` inserted right after the mode flag."""
    for mode in ("--binary", "--lint-only", "--cc", "--sc"):
        if mode in cmd:
            out = list(cmd)
            out.insert(out.index(mode) + 1, "--timing")
            return out
    return None


class VerilatorSimulatorAdapter(VerilatorRuntimeMixin, SimulatorAdapter):
    name = "verilator"
    display_name = "Verilator"

    def __init__(self, path: str = "verilator", trace: bool = True,
                 uvm_home: Optional[str] = None,
                 verilator_root: Optional[str] = None,
                 waivers: Optional[List[str]] = None,
                 compile_timeout: int = _DEFAULT_COMPILE_TIMEOUT) -> None:
        self.path = path
        self.trace = trace
        self.uvm_home = uvm_home
        self.verilator_root = verilator_root
        self.waivers = list(waivers) if waivers is not None else list(_DEFAULT_WAIVERS)
        self.compile_timeout = compile_timeout

    def is_available(self) -> bool:
        # Verilator is an external binary; probe it for real so callers degrade
        # gracefully. Discovery/spawn logic is shared with the lint adapter --
        # see VerilatorRuntimeMixin.
        return self._is_verilator_available()

    def compile(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        if not files:
            return ToolResult.failure("no source files to compile")
        top = opts.get("top")
        # Paths are translated only when the resolved binary is a Cygwin build
        # (see VerilatorRuntimeMixin._needs_cygwin_paths); a native Windows
        # Verilator and the self-test emulator get plain host paths.
        to_tool = self._host_to_tool
        to_host = self._tool_to_host
        project_root = to_tool(opts.get("project_root") or ".")
        uvm_home = opts.get("uvm_home") or self.uvm_home
        inc_args: List[str] = []
        cyg_files: List[str] = []
        dpi_args: List[str] = []
        if uvm_home:
            # A *relative* uvm_home resolves against the project root, so a
            # project can vendor its own patched UVM tree (self-contained,
            # machine-independent) instead of hard-coding an install path.
            uvm_home_c = to_tool(uvm_home)
            if not self._is_abs(uvm_home_c):
                uvm_home_c = to_tool(os.path.join(project_root, uvm_home_c))
            pkg = to_tool(os.path.join(uvm_home_c, "src", "uvm_pkg.sv"))
            if os.path.isfile(pkg) or os.path.isfile(to_host(pkg)):
                cyg_files.append(pkg)
            src_inc = to_tool(os.path.join(uvm_home_c, "src"))
            if os.path.isdir(src_inc) or os.path.isdir(to_host(src_inc)):
                inc_args.append("-I" + src_inc)
            dpi_args = self._uvm_dpi_args(uvm_home_c, to_tool, to_host)
        for d in (opts.get("incdirs") or []):
            dpath = d if os.path.isabs(d) else os.path.join(project_root, d)
            if os.path.isdir(dpath) or os.path.isdir(to_host(dpath)):
                inc_args.append("-I" + to_tool(dpath))
        # Optional ``+define+`` macros forwarded verbatim from the project
        # descriptor (sim_params.verilator_defines). Lets a third-party UVM
        # project pin required macros (e.g. UVM_NO_DEPRECATED) without forking
        # the adapter or the UVM source tree.
        define_args: List[str] = []
        for d in (opts.get("verilator_defines") or []):
            define_args.append("+define+" + str(d))
        # Optional verbatim Verilator flags forwarded from the project
        # descriptor (sim_params.verilator_extra_args). A last-resort escape
        # hatch for project-specific knobs (e.g. --assert/--hierarchical/
        # --x-assign) without forking the adapter.
        extra_args: List[str] = []
        for a in (opts.get("verilator_extra_args") or []):
            extra_args.append(str(a))
        for f in files:
            cyg_files.append(to_tool(f))
        mdir = opts.get("mdir") or tempfile.mkdtemp(prefix="svstudio_obj_")
        mdir_c = to_tool(mdir)
        if not self._is_abs(mdir_c):  # relative obj dir lives inside the project
            mdir_c = to_tool(os.path.join(project_root, mdir_c))
        prefix = opts.get("prefix") or top or "svstudio_sim"
        binary = self._resolve_binary()

        # Verilator's full ``--binary`` mode compiles the generated C++ itself
        # and therefore needs a C++ toolchain (g++/clang++ + make). SVStudio's
        # standalone frozen build ships Verilator but *not* a toolchain, so on a
        # host without Cygwin/MSYS2 the build cannot run. Rather than failing
        # hard, degrade to ``--lint-only``: a complete SystemVerilog
        # elaboration that still surfaces every syntax / semantic error -- which
        # is exactly the "does this SV compile?" question a user asks first.
        # An explicit ``elaborate_only`` opt forces this mode; the ``.py``
        # self-test emulator compiles through iverilog and is never downgraded.
        elaborate_only = bool(opts.get("elaborate_only"))
        degrade_note: Optional[str] = None
        if (not binary.endswith(".py")
                and not elaborate_only
                and not self._cpp_toolchain_present()):
            elaborate_only = True
            # Even the *pre-check* fallback must say why in the build console;
            # an unexplained "compile succeeded, nothing to run" is not honest.
            degrade_note = ("C++ toolchain unavailable for --binary build; "
                            "degraded to --lint-only elaboration")

        if elaborate_only:
            return self._elaborate_only(
                binary, cyg_files, opts, mdir_c, top, to_host,
                inc_args, define_args, extra_args,
                note=degrade_note,
            )

        # --- full --binary simulation build (needs a C++ toolchain) --------
        cmd = self._cmd(binary, "--binary", "--Mdir", mdir_c, "--prefix", prefix)
        # Waveform tracing: adapter default, overridable per project. A UVM
        # regression run usually wants it off -- tracing multiplies the amount
        # of generated C++ for no effect on pass/fail.
        if opts.get("trace", self.trace):
            cmd.append("--trace")
        if top:
            cmd += ["--top-module", top]
        # Optional Verilator elaboration knobs forwarded from the project
        # descriptor (sim_params). Off by default so existing fixtures are
        # unchanged; a SOC/UVM testbench needs --timing (SVA/clocking) and
        # --coverage (covergroups) to elaborate.
        if opts.get("timing"):
            cmd.append("--timing")
        if opts.get("coverage"):
            cmd.append("--coverage")
        # ``--binary`` compiles the generated C++ itself and defaults to one
        # job; a UVM testbench expands to thousands of translation units, so
        # use the whole machine unless the project says otherwise.
        cmd += ["--build-jobs", str(self._build_jobs(opts))]
        make_flags = opts.get("make_flags")
        if make_flags:  # e.g. "OPT_FAST=-O0" -- trade run speed for build speed
            cmd += ["--MAKEFLAGS", str(make_flags)]
        cmd += self._waivers(opts)
        cmd += dpi_args
        cmd += inc_args + define_args + extra_args
        cmd += cyg_files
        started = time.time()
        try:
            proc, effective_cmd, auto_timing, _first_stderr = (
                self._run_verilator_with_retry(
                    cmd, opts, self._timeout(opts, self.compile_timeout)))
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "verilator compile timed out",
                data={"stages": [stage_log("compile", cmd, started=started,
                                           exit_code=-1,
                                           note="compile timed out")]},
            )
        except FileNotFoundError:
            return ToolResult.failure(
                "verilator binary not found",
                data={"stages": [stage_log("compile", cmd, started=started,
                                           exit_code=-1,
                                           note=f"binary not found: {binary}")]},
            )
        diags = self._parse(proc.stderr)
        ok = proc.returncode == 0 and not any(d["severity"] == "error" for d in diags)
        if not ok and self._is_toolchain_environment_failure(proc.stderr):
            # The user's *design* is fine (Verilator fully elaborated it); the
            # host merely lacks a usable C++ toolchain reachable from
            # Verilator's internal ``system(make)`` call -- a common state for
            # SVStudio's standalone frozen build, which ships Verilator but not
            # a compiler. Rather than reporting the build error as a design
            # defect, degrade to ``--lint-only`` elaboration so the "compile"
            # action still returns meaningful SystemVerilog diagnostics.
            # Keep the ACTUAL failure text: "degraded" alone is not a diagnosis.
            cause = (proc.stderr or "").strip().replace("\n", " | ")[-600:]
            note = ("C++ toolchain unavailable for --binary build; "
                    "degraded to --lint-only elaboration")
            if cause:
                note += " | cause: " + cause
            return self._elaborate_only(
                binary, cyg_files, opts, mdir_c, top, to_host,
                inc_args, define_args, extra_args,
                note=note,
            )
        artifact = to_host(self._artifact_path(mdir_c, prefix))
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "artifact": artifact if ok else "",
                "mdir": to_host(mdir_c),
                "diagnostics": diags,
                # `runnable` is the honest bit: ok=True only means Verilator
                # accepted the SV source. A --lint-only fallback has NO binary,
                # so callers must be able to tell "compiles" from "can run".
                "runnable": bool(ok and artifact),
                "auto_timing": auto_timing,
                "stages": [stage_log(
                    "compile", effective_cmd, proc.stdout, proc.stderr,
                    proc.returncode, started,
                    note="auto-enabled --timing (NEEDTIMINGOPT)"
                         if auto_timing else "")],
            },
            error=None if ok else "compile failed",
        )

    # --- helpers ---------------------------------------------------------
    def _run_verilator_with_retry(
        self, cmd: List[str], opts: Dict[str, Any], timeout: int,
    ) -> Tuple[Any, List[str], bool, str]:
        """Run Verilator, auto-enabling ``--timing`` once when the design needs it.

        Verilator rejects any design containing ``#delay`` / event controls
        unless ``--timing`` is passed (``%Error-NEEDTIMINGOPT``). A commercial
        IDE should not make the user discover that flag: on the first failure
        we retry *once* with the flag inserted right after the mode flag. The
        retry is error-driven, so a design without timing constructs keeps its
        exact original command and semantics; an explicit ``opts["timing"]``
        is never overridden.

        ``cmd`` is mutated **in place** on retry so the caller's stage log and
        exception diagnostics always describe the command actually executed.
        Returns ``(proc, effective_cmd, auto_timing, first_stderr)``.
        """
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            env=self._verilator_env(cmd),
        )
        if (proc.returncode != 0
                and not opts.get("timing")
                and "--timing" not in cmd
                and _NEED_TIMING_RE.search(proc.stderr or "")):
            retry = _with_timing_flag(cmd)
            if retry is not None:
                first_stderr = proc.stderr or ""
                cmd[:] = retry
                proc = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=timeout,
                    env=self._verilator_env(cmd),
                )
                return proc, cmd, True, first_stderr
        return proc, cmd, False, ""

    def _elaborate_only(self, binary: str, files_cyg: List[str], opts: Dict[str, Any],
                        mdir_c: str, top: Optional[str], to_host, inc_args: List[str],
                        define_args: List[str], extra_args: List[str],
                        note: Optional[str] = None) -> ToolResult:
        """Run a ``--lint-only`` SystemVerilog elaboration (no C++ build).

        A complete front-end elaboration: every syntax / semantic / lint
        diagnostic the user asks about first when they hit "compile". This is
        the fallback when (a) the caller forces ``elaborate_only`` or no C++
        toolchain is reachable, or (b) a ``--binary`` build died for an
        *environmental* reason (see :meth:`_is_toolchain_environment_failure`).
        Shared so the pre-check path and the post-failure path behave identically.
        """
        cmd = self._cmd(binary, "--lint-only")
        if top:
            cmd += ["--top-module", top]
        if opts.get("timing"):
            cmd.append("--timing")
        cmd += self._waivers(opts)
        # No DPI/C++ linking in elaboration mode -- just the SV sources,
        # include dirs and verbatim flags.
        cmd += inc_args + define_args + extra_args + files_cyg
        started = time.time()
        try:
            proc, effective_cmd, auto_timing, _first_stderr = (
                self._run_verilator_with_retry(cmd, opts, 300))
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "verilator elaboration timed out",
                data={"stages": [stage_log("elaborate", cmd, started=started,
                                           exit_code=-1,
                                           note="elaboration timed out")]},
            )
        except FileNotFoundError:
            return ToolResult.failure(
                "verilator binary not found",
                data={"stages": [stage_log("elaborate", cmd, started=started,
                                           exit_code=-1,
                                           note=f"binary not found: {binary}")]},
            )
        diags = self._parse(proc.stderr)
        ok = proc.returncode == 0 and not any(
            d["severity"] == "error" for d in diags)
        stage_note = "; ".join(n for n in (
            note,
            "auto-enabled --timing (NEEDTIMINGOPT)" if auto_timing else "",
        ) if n)
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "artifact": "",
                "mdir": to_host(mdir_c),
                "diagnostics": diags,
                "elaborated": True,
                # Elaboration never produces an executable: explicitly tell
                # callers not to feed the empty artifact into simulate().
                "runnable": False,
                "auto_timing": auto_timing,
                "stages": [stage_log("elaborate", effective_cmd, proc.stdout,
                                     proc.stderr,                                      proc.returncode, started,
                                     note=stage_note)],
            },
            error=None if ok else "elaboration found issues",
        )

    @staticmethod
    def _is_toolchain_environment_failure(stderr: str) -> bool:
        """True when a ``--binary`` build died for an *environmental* reason
        (missing/unreachable C++ toolchain), not a defect in the user's code.

        Verilator elaborates the design *before* the C++ build, so a real
        design error surfaces as a user-code ``%Error: <file>:<line>:`` long
        before its internal ``system(make)`` runs. The signatures here are the
        ones emitted when that make/g++ step itself cannot even start -- e.g.
        ``system(make ...) returned unexpected value of 127`` or
        ``command not found``. Such a failure must be degraded to elaboration,
        never reported as a design error.
        """
        if not stderr:
            return False
        return bool(_TOOLCHAIN_ENV_FAILURE_RE.search(stderr))

    def simulate(self, artifact: str, opts: Dict[str, str]) -> ToolResult:
        if not artifact:
            return ToolResult.failure("no simulation artifact (compile first)")
        target = self._resolve_run_target(artifact)
        if not os.path.exists(target):
            return ToolResult.failure("no simulation artifact (compile first)")
        cwd = opts.get("cwd") or os.path.dirname(artifact) or "."
        if target.endswith(".py"):
            cmd = [sys.executable, target]
        elif os.name == "nt" and target.endswith(".cmd"):
            cmd = ["cmd", "/c", target]
        elif os.name != "nt" and target.endswith(".sh"):
            cmd = ["sh", target]
        else:
            cmd = [target]
        # UVM projects that call the no-arg ``run_test()`` (this fixture's
        # top.sv does) need the test name supplied as a plusarg, otherwise UVM
        # boots but instantiates nothing and exits with ``[NOCOMP]``. Mirror
        # the Questa adapter, which reads ``test`` from opts; we accept either
        # ``uvm_test`` (descriptor-driven, preferred) or ``test`` for parity.
        uvm_test = opts.get("uvm_test") or opts.get("test")
        if uvm_test:
            cmd.append("+UVM_TESTNAME=" + str(uvm_test))
        started = time.time()
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, cwd=cwd,
                timeout=self._timeout(opts, _DEFAULT_SIM_TIMEOUT),
                env=self._verilator_env(cmd),
            )
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "simulation timed out",
                data={"stages": [stage_log("simulate", cmd, started=started,
                                           exit_code=-1, cwd=cwd,
                                           note="simulation timed out")]},
            )
        waveforms = self._find_waveforms(cwd, since=started)
        ok = proc.returncode == 0
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={
                "waveform": waveforms[0] if waveforms else "",
                "log": proc.stdout,
                "stages": [stage_log("simulate", cmd, proc.stdout, proc.stderr,
                                     proc.returncode, started, cwd=cwd)],
            },
            error=None if ok else "simulation failed",
        )

    # --- helpers ---------------------------------------------------------
    def _uvm_dpi_args(self, uvm_home_c: str, to_tool, to_host) -> List[str]:
        """Flags that link UVM's DPI-C layer into the simulation binary.

        The UVM *class library* is only half of UVM: ``uvm_pkg`` imports ~14
        ``DPI-C`` functions (``uvm_re_match``, ``uvm_glob_to_re``,
        ``uvm_hdl_read``, ``uvm_dpi_get_next_arg_c`` ...) whose bodies live in
        C, not SystemVerilog. Compiling only ``uvm_pkg.sv`` therefore links
        with a wall of ``undefined reference to 'uvm_glob_to_re'``.

        Accellera funnels every C file through the single translation unit
        ``src/dpi/uvm_dpi.cc``, so handing that one file to Verilator (which
        forwards non-HDL sources to the C++ compiler) supplies them all. We
        also need:

        * ``-DVERILATOR`` -- selects the Verilator HDL backdoor backend
          (``uvm_hdl_verilator.c``; stock UVM only ships VCS/Questa/INCA and
          ``#error``s otherwise) and skips the Cadence-only ``veriuser.h``.
        * ``-I<dpi>`` -- ``uvm_dpi.cc`` ``#include``s its siblings by name.
        * ``-DDPI_DLLISPEC= -DPLI_DLLISPEC=`` -- on Windows toolchains
          (Cygwin/MinGW/MSVC) ``svdpi.h`` and ``vpi_user.h`` decorate every
          declaration with ``__declspec(dllimport)``, so the DPI object asks
          the linker for ``__imp_vpi_handle_by_name`` while Verilator's runtime
          defines the plain symbol -- an ``undefined reference`` wall at the
          very last link step. We link statically into one executable, so the
          import decoration is simply wrong here. Both macros are ``#ifndef``
          guarded and already empty on Unix, making this a no-op there.
        * ``--vpi`` -- UVM calls ``vpi_get_vlog_info()`` for ``$test$plusargs``
          and the register backdoor, so Verilator's VPI runtime must be linked.

        Returns an empty list when the tree has no DPI directory (e.g. a
        stripped-down UVM subset) -- never guesses at a path that isn't there.
        """
        dpi_dir = to_tool(os.path.join(uvm_home_c, "src", "dpi"))
        entry = to_tool(os.path.join(dpi_dir, "uvm_dpi.cc"))
        if not (os.path.isfile(entry) or os.path.isfile(to_host(entry))):
            return []
        cflags = "-DVERILATOR -DDPI_DLLISPEC= -DPLI_DLLISPEC= -I" + dpi_dir
        return ["--vpi", "-CFLAGS", cflags, entry]

    def _waivers(self, opts: Dict[str, Any]) -> List[str]:
        """``-Wno-*`` flags: adapter defaults plus per-project additions.

        The project descriptor may waive design-specific noise (e.g. the UVM
        library's WIDTHTRUNC storm) via ``sim_params.waivers`` without losing
        the adapter's baseline behaviour.
        """
        out: List[str] = []
        for w in list(self.waivers) + list(opts.get("waivers") or []):
            w = str(w).strip()
            if not w:
                continue
            if not w.startswith("-"):
                w = "-Wno-" + w
            if w not in out:
                out.append(w)
        return out

    @staticmethod
    def _build_jobs(opts: Dict[str, Any]) -> int:
        try:
            val = int(opts.get("build_jobs") or 0)
        except (TypeError, ValueError):
            val = 0
        return val if val > 0 else max(1, os.cpu_count() or 1)

    @staticmethod
    def _timeout(opts: Dict[str, Any], default: int) -> int:
        try:
            val = int(opts.get("timeout") or 0)
        except (TypeError, ValueError):
            return default
        return val if val > 0 else default

    def _cpp_toolchain_present(self) -> bool:
        """Whether a C++ build toolchain (compiler + make) is reachable.

        Verilator's ``--binary`` mode compiles the generated C++ itself, so it
        needs a working ``g++``/``clang++``/``cc`` and ``make``. SVStudio's
        standalone frozen build ships Verilator but not the toolchain, and on a
        host without Cygwin/MSYS2 these are absent -- in which case
        :meth:`compile` degrades to ``--lint-only`` elaboration instead of
        failing hard. The Cygwin install root (where a bundled Verilator's host
        toolchain would live) is searched too, in case it is on the machine but
        not on the current ``PATH``.
        """
        search = os.environ.get("PATH", "")
        for b in self._cygwin_bin_candidates():
            if b and b not in search.split(os.pathsep):
                search = b + os.pathsep + search
        has_cc = any(shutil.which(c, path=search)
                     for c in ("g++", "clang++", "cc", "gcc"))
        has_make = bool(shutil.which("make", path=search))
        return bool(has_cc and has_make)

    def _resolve_run_target(self, artifact: str) -> str:
        """Pick a runnable form of the compiled artifact.

        Real Verilator drops a PE/ELF binary (``<prefix>[.exe]``) which we run
        directly. When a generated *script* shim stands in for the binary (e.g.
        the self-test Verilator emulator writes ``<prefix>.py``), resolve to
        that so ``simulate`` still works cross-platform.
        """
        if os.path.isfile(artifact):
            return artifact
        base, _ = os.path.splitext(artifact)
        for ext in (".cmd", ".sh", ".py"):
            cand = base + ext
            if os.path.isfile(cand):
                return cand
        return artifact

    @staticmethod
    def _artifact_path(mdir: str, prefix: str) -> str:
        """Where Verilator ``--binary`` drops the executable.

        Unlike the legacy ``--build`` mode (which produced ``V<prefix>``),
        ``--binary`` names the binary exactly ``<prefix>`` (``<prefix>.exe``
        on Windows). Mirror that here so ``simulate`` can find it.
        """
        name = prefix
        if os.name == "nt":
            name += ".exe"
        return os.path.join(mdir, name)

    def _parse(self, stderr: str) -> List[Dict[str, Any]]:
        """Verilator diagnostics -> structured list (shared with the linter)."""
        return self._parse_diagnostics(stderr)

    def _find_waveforms(self, cwd: str, since: float = 0.0) -> List[str]:
        """Waveforms produced by *this* run (see the iverilog adapter).

        Filtering by modification time keeps stale VCDs from an unrelated run
        that happens to share the scratch directory out of the result.
        """
        found = []
        cutoff = (since - 2.0) if since else 0.0
        try:
            names = os.listdir(cwd)
        except OSError:
            return found
        for name in names:
            if not name.endswith((".vcd", ".fst", ".vcd.gz")):
                continue
            full = os.path.join(cwd, name)
            if cutoff:
                try:
                    if os.path.getmtime(full) < cutoff:
                        continue
                except OSError:
                    continue
            found.append(full)
        return sorted(found)


REGISTRY.register(ToolKind.SIMULATOR, "verilator", VerilatorSimulatorAdapter)
