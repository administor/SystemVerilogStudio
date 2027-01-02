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

import filecmp
import hashlib
import json
import os
import re
import shlex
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
        # Two-phase mode (opt-in via sim_params.gen_dir / two_phase): generate
        # C++ into a staging dir, sync only changed files into the object dir
        # (preserving object mtimes), then run make with the project's own
        # makefile. Required for large UVM projects whose object cache would
        # otherwise be invalidated by Verilator rewriting every generated .cpp.
        if opts.get("gen_dir") or opts.get("two_phase"):
            return self._compile_two_phase(
                binary, cyg_files, opts, mdir_c, prefix, top, to_host, to_tool,
                inc_args, define_args, extra_args, dpi_args,
            )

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
        cmd += self._pause_flags(opts, extra_args)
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

        # --- incremental build cache ---------------------------------------
        # Re-running Verilator's --binary flow for an unchanged UVM project
        # rewrites thousands of generated C++ files and forces a full rebuild
        # (10-20 minutes). A small stamp in the build directory keyed on the
        # exact command + all source/include content lets "compile" be an
        # instant no-op until something actually changed. force_rebuild=true
        # bypasses it.
        cache_sig = None
        if not binary.endswith(".py") and not opts.get("force_rebuild"):
            cache_sig = self._build_signature(cmd, cyg_files, opts, binary,
                                              project_root, to_host)
            cached = self._cached_build(cache_sig, mdir_c, prefix, to_host,
                                        cmd, opts)
            if cached is not None:
                return cached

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
        if ok and cache_sig:
            self._write_build_stamp(cache_sig, mdir_c, prefix, artifact, to_host)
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

    # --- two-phase (cc + incremental make) build -------------------------
    def _compile_two_phase(self, binary: str, cyg_files: List[str],
                           opts: Dict[str, Any], mdir_c: str, prefix: str,
                           top: Optional[str], to_host, to_tool,
                           inc_args: List[str], define_args: List[str],
                           extra_args: List[str],
                           dpi_args: List[str]) -> ToolResult:
        project_root_c = to_tool(opts.get("project_root") or ".")
        project_root_h = to_host(project_root_c)
        gen = opts.get("gen_dir") or (os.path.join(os.path.dirname(to_host(mdir_c)),
                                                   "svstudio_vgen"))
        gen_c = to_tool(gen)
        if not self._is_abs(gen_c):
            gen_c = to_tool(os.path.join(project_root_c, str(gen)))
        gen_h = to_host(gen_c)
        mdir_h = to_host(mdir_c)
        try:
            os.makedirs(gen_h, exist_ok=True)
            os.makedirs(mdir_h, exist_ok=True)
        except OSError as exc:
            return ToolResult.failure("cannot create build directory: %s" % exc)

        trace = bool(opts.get("trace", self.trace))
        cmd_cc = self._cmd(binary, "--cc", "--main", "--exe",
                           "--Mdir", gen_c, "--prefix", prefix)
        if trace:
            cmd_cc.append("--trace")
        if top:
            cmd_cc += ["--top-module", top]
        if opts.get("timing"):
            cmd_cc.append("--timing")
        if opts.get("coverage"):
            cmd_cc.append("--coverage")
        cmd_cc += self._pause_flags(opts, extra_args)
        cmd_cc += self._waivers(opts)
        cmd_cc += dpi_args
        cmd_cc += inc_args + define_args + extra_args + cyg_files

        makefile = opts.get("makefile") or (prefix + ".mk")
        if not os.path.isabs(str(makefile)):
            makefile = os.path.join(project_root_h, str(makefile))
        makefile_arg = (self._to_cygwin(makefile)
                        if self._needs_cygwin_paths() else str(makefile))
        make_exe = self._make_binary()
        make_args = [make_exe, "-f", makefile_arg,
                     "-j", str(self._build_jobs(opts))]
        mf = opts.get("make_flags")
        if mf:
            make_args += shlex.split(str(mf)) if isinstance(mf, str) else list(mf)
        if opts.get("make_skip_deps", False):
            # Avoid parsing thousands of .d files on every incremental build;
            # validity is guarded by the content signature + Verilator
            # regenerating changed sources.
            make_args.append("DEPS=")

        cache_sig = None
        if not binary.endswith(".py") and not opts.get("force_rebuild"):
            cache_sig = self._build_signature(
                cmd_cc + make_args + [mdir_h, str(opts.get("verilator_root") or "")],
                cyg_files, opts, binary, project_root_c, to_host)
            cached = self._cached_build(cache_sig, mdir_c, prefix, to_host,
                                        cmd_cc, opts)
            if cached is not None:
                return cached

        timeout = self._timeout(opts, self.compile_timeout)
        t0 = time.time()
        try:
            proc1 = subprocess.run(
                cmd_cc, capture_output=True, timeout=timeout,
                env=self._verilator_env(cmd_cc, opts),
                encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "verilator code generation timed out",
                data={"stages": [stage_log("verilate", cmd_cc, started=t0,
                                           exit_code=-1,
                                           note="code generation timed out")]},
            )
        except FileNotFoundError:
            return ToolResult.failure(
                "verilator binary not found",
                data={"stages": [stage_log("verilate", cmd_cc, started=t0,
                                           exit_code=-1,
                                           note="binary not found: " + binary)]},
            )
        diags = self._parse(proc1.stderr or "")
        ok1 = proc1.returncode == 0 and not any(
            d["severity"] == "error" for d in diags)
        st1 = stage_log("verilate", cmd_cc, proc1.stdout, proc1.stderr,
                        proc1.returncode, t0)
        if not ok1:
            return ToolResult(
                ok=False, stdout=proc1.stdout, stderr=proc1.stderr,
                exit_code=proc1.returncode,
                data={"artifact": "", "mdir": mdir_h, "diagnostics": diags,
                      "runnable": False, "stages": [st1]},
                error="verilator code generation failed",
            )

        sync_started = time.time()
        synced = self._sync_generated(gen_h, mdir_h)
        st_sync = stage_log(
            "sync", ["sync", gen_h, "->", mdir_h], exit_code=0,
            started=sync_started,
            note="%d changed generated file(s)" % synced)

        make_env = self._verilator_env(make_args, opts)
        t2 = time.time()
        try:
            proc2 = subprocess.run(
                make_args, cwd=mdir_h, capture_output=True,
                timeout=timeout, env=make_env,
                encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired:
            return ToolResult.failure(
                "incremental make timed out",
                data={"stages": [st1, st_sync,
                                 stage_log("build", make_args, started=t2,
                                           exit_code=-1, cwd=mdir_h,
                                           note="make timed out")]},
            )
        except FileNotFoundError:
            return ToolResult.failure(
                "make binary not found: %s" % make_exe,
                data={"stages": [st1, st_sync,
                                 stage_log("build", make_args, started=t2,
                                           exit_code=-1, cwd=mdir_h,
                                           note="make not found")]},
            )
        artifact = to_host(self._artifact_path(mdir_c, prefix))
        ok2 = proc2.returncode == 0 and os.path.isfile(artifact)
        st2 = stage_log("build", make_args, proc2.stdout, proc2.stderr,
                        proc2.returncode, t2, cwd=mdir_h,
                        note="" if ok2 else "make failed")
        # Make output can contain real compiler errors; fold them into diags.
        diags2 = self._parse(proc2.stderr or "") + diags
        if ok2 and cache_sig:
            self._write_build_stamp(cache_sig, mdir_c, prefix, artifact,
                                    to_host)
        return ToolResult(
            ok=ok2, stdout=proc2.stdout, stderr=proc2.stderr,
            exit_code=proc2.returncode,
            data={
                "artifact": artifact if ok2 else "",
                "mdir": mdir_h,
                "diagnostics": diags2,
                "runnable": bool(ok2 and artifact),
                "auto_timing": bool(opts.get("timing")),
                "cached": False,
                "stages": [st1, st_sync, st2],
            },
            error=None if ok2 else "incremental build failed",
        )

    def _make_binary(self) -> str:
        """Resolve ``make``: prefer the Cygwin/MSYS toolchain for Cygwin builds.

        Prefer the scratch shim root over the host install: its ``make`` loads
        the same ``cygwin1.dll`` as every other child in ``_verilator_env``'s
        PATH. Running the host-root ``make.exe`` instead puts the build in a
        different Cygwin root, where spawning ``sh`` fails and make reports a
        bare ``Error 127`` for every recipe.
        """
        if self._needs_cygwin_paths():
            dirs: List[str] = []
            shim = self.ensure_cygwin_dll_shim()
            if shim:
                dirs.append(shim)
            dirs += list(self._cygwin_bin_candidates())
            for b in dirs:
                for name in ("make.exe", "make"):
                    cand = os.path.join(b, name)
                    if os.path.isfile(cand):
                        return cand
        found = shutil.which("make")
        if found:
            return found
        for b in self._cygwin_bin_candidates():
            cand = os.path.join(b, "make.exe")
            if os.path.isfile(cand):
                return cand
        return "make"

    @staticmethod
    def _sync_generated(src_dir: str, dst_dir: str) -> int:
        """Copy only content-changed generated files into the object dir.

        Identical files are left untouched so their mtimes stay older than
        cached .o objects (the core of the incremental UVM build cache).
        """
        changed = 0
        for dirpath, _dirnames, filenames in os.walk(src_dir):
            rel = os.path.relpath(dirpath, src_dir)
            for name in filenames:
                if name.endswith((".o", ".a", ".d", ".gch", ".tmpdir")):
                    continue
                src = os.path.join(dirpath, name)
                dst_dir_full = dst_dir if rel == "." else os.path.join(dst_dir, rel)
                dst = os.path.join(dst_dir_full, name)
                try:
                    if os.path.isfile(dst) and os.path.getsize(src) == os.path.getsize(dst):
                        if filecmp.cmp(src, dst, shallow=False):
                            continue
                    os.makedirs(dst_dir_full, exist_ok=True)
                    shutil.copyfile(src, dst)
                    os.utime(dst, None)
                    changed += 1
                except OSError:
                    continue
        return changed

    # --- incremental build cache -----------------------------------------
    _STAMP_NAME = ".svstudio_build_stamp.json"
    _CACHE_SKIP_DIRS = {"_vobj", "_vobj_trace", "_vgen", "_vgen_trace",
                        ".git", "node_modules", ".venv", "__pycache__",
                        "work", "build", "dist", "_e2e_out"}

    def _build_signature(self, cmd: List[str], source_files: List[str],
                         opts: Dict[str, Any], binary: str,
                         project_root: str, to_host) -> str:
        """Content hash of everything that can change the compiled artifact."""
        h = hashlib.sha256()
        h.update(json.dumps(cmd, sort_keys=True, default=str).encode("utf-8"))
        try:
            st = os.stat(binary)
            h.update(("bin:%s:%d:%d" % (binary, st.st_size, st.st_mtime_ns)).encode())
        except OSError:
            pass
        hashed = set()

        def hash_file(path: str) -> None:
            try:
                real = os.path.abspath(path)
            except (OSError, ValueError):
                return
            if real in hashed:
                return
            hashed.add(real)
            try:
                with open(real, "rb") as fh:
                    h.update(real.encode("utf-8", "replace"))
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
            except OSError:
                h.update(("missing:" + real).encode())

        def hash_tree(root: str) -> None:
            try:
                real_root = os.path.abspath(root)
            except (OSError, ValueError):
                return
            if not os.path.isdir(real_root):
                return
            for dirpath, dirnames, filenames in os.walk(real_root):
                dirnames[:] = [d for d in dirnames
                               if d not in self._CACHE_SKIP_DIRS]
                for fn in filenames:
                    if fn.lower().endswith(
                            (".sv", ".svh", ".v", ".vh", ".cc", ".c", ".h",
                             ".cpp", ".hpp")):
                        hash_file(os.path.join(dirpath, fn))

        for f in source_files:
            host = to_host(f) if isinstance(f, str) else f
            hash_file(host)
        # Include directories / uv m so edits to `included files invalidate.
        proj_host = to_host(project_root) if project_root else ""
        if proj_host and os.path.isabs(proj_host) and os.path.isdir(proj_host):
            hash_tree(proj_host)
        for d in (opts.get("incdirs") or []):
            dpath = d if os.path.isabs(str(d)) else os.path.join(proj_host, str(d)) if proj_host else str(d)
            hash_tree(dpath)
        uvm = opts.get("uvm_home") or self.uvm_home
        if uvm:
            udir = str(uvm) if os.path.isabs(str(uvm)) else os.path.join(proj_host, str(uvm)) if proj_host else str(uvm)
            hash_tree(udir)
        return h.hexdigest()

    def _stamp_path(self, mdir_c: str, to_host) -> str:
        return os.path.join(to_host(mdir_c), self._STAMP_NAME)

    def _cached_build(self, sig: str, mdir_c: str, prefix: str, to_host,
                      cmd: List[str], opts: Dict[str, Any]) -> Optional[ToolResult]:
        artifact = to_host(self._artifact_path(mdir_c, prefix))
        stamp = self._stamp_path(mdir_c, to_host)
        if not (os.path.isfile(artifact) and os.path.isfile(stamp)):
            return None
        try:
            with open(stamp, encoding="utf-8") as fh:
                info = json.load(fh)
        except (OSError, ValueError):
            return None
        if info.get("signature") != sig or info.get("prefix") != prefix:
            return None
        return ToolResult(
            ok=True, stdout="", stderr="", exit_code=0,
            data={
                "artifact": artifact,
                "mdir": to_host(mdir_c),
                "diagnostics": [],
                "runnable": True,
                "auto_timing": bool(opts.get("timing")),
                "cached": True,
                "stages": [stage_log(
                    "compile", cmd, exit_code=0, started=time.time(),
                    note="up to date (cached build)")],
            },
            error=None,
        )

    def _write_build_stamp(self, sig: str, mdir_c: str, prefix: str,
                           artifact: str, to_host) -> None:
        try:
            dest = self._stamp_path(mdir_c, to_host)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8") as fh:
                json.dump({
                    "signature": sig,
                    "prefix": prefix,
                    "artifact": artifact,
                    "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                }, fh, indent=1)
        except OSError:
            pass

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
            cmd, capture_output=True, timeout=timeout,
            env=self._verilator_env(cmd, opts),
            encoding="utf-8", errors="replace",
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
                    cmd, capture_output=True, timeout=timeout,
                    env=self._verilator_env(cmd, opts),
                    encoding="utf-8", errors="replace",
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

    def _pause_flags(self, opts: Dict[str, Any],
                     extra_args: Optional[List[str]] = None) -> List[str]:
        """Flags that make the compiled model's HDL pause API usable.

        SVStudio's Verilator fork (patch 0002-hdl-pause-and-reverse-debug-api)
        emits ``VerilatedPause::checkpoint()`` into every generated main loop, so
        pause/resume/step/run-to work on any ``--binary`` model.  Reading HDL
        signal values while paused (``GET <signal>``) goes through Verilator's
        VPI and needs two stock flags at verilation time:
        ``--vpi`` (compile the VPI runtime) and ``--public-flat-rw`` (register
        every signal in the VPI scope tables).  Both are stock Verilator
        options -- no fork-specific command line switch is added.
        """
        if not opts.get("pause_api"):
            return []
        extra = set(str(a) for a in (extra_args or []))
        out: List[str] = []
        for flag in ("--vpi", "--public-flat-rw"):
            if flag not in extra:
                out.append(flag)
        return out

    def _sim_command(self, artifact: str, opts: Dict[str, Any]):
        """Build ``(cmd, cwd, target)`` to run a compiled model, or None."""
        if not artifact:
            return None
        target = self._resolve_run_target(artifact)
        if not os.path.exists(target):
            return None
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
        # Verbatim runtime options from the project's run-options txt
        # (plusargs, simulator switches). Appended after the adapter's own
        # flags so explicit user options take effect last.
        for arg in (opts.get("run_args") or []):
            cmd.append(str(arg))
        return cmd, cwd, target

    def launch_live(self, artifact: str, opts: Optional[Dict[str, Any]] = None):
        """Launch ``artifact`` with the HDL pause service enabled.

        Returns a started :class:`svstudio.pause_api.LiveSimulation`; call
        ``sim.connect()`` to obtain the :class:`PauseClient`.  The caller owns
        the session and must ``terminate()`` it (or use ``with``).

        The model must have been compiled with ``pause_api=True`` (adds
        ``--vpi --public-flat-rw``) on SVStudio's Verilator fork.
        """
        from ..pause_api import LiveSimulation, pause_env

        opts = dict(opts or {})
        built = self._sim_command(artifact, opts)
        if built is None:
            raise FileNotFoundError("no simulation artifact (compile first)")
        cmd, cwd, _target = built
        env = pause_env(self._verilator_env(cmd, opts, simulate=True))
        sim = LiveSimulation(
            cmd, cwd=cwd, env=env,
            start_paused=bool(opts.get("start_paused", True)),
            timeout=float(opts.get("pause_timeout", 30.0)),
            reverse=bool(opts.get("reverse", True)),
        )
        return sim.start()

    def simulate(self, artifact: str, opts: Dict[str, str]) -> ToolResult:
        built = self._sim_command(artifact, opts)
        if built is None:
            return ToolResult.failure("no simulation artifact (compile first)")
        cmd, cwd, target = built
        started = time.time()
        try:
            proc = subprocess.run(
                cmd, capture_output=True, cwd=cwd,
                timeout=self._timeout(opts, _DEFAULT_SIM_TIMEOUT),
                env=self._verilator_env(cmd, opts, simulate=True),
                encoding="utf-8", errors="replace",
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
        cov_data: Dict[str, Any] = {}
        try:
            from ..coverage import (detect_simulator, parse_log_coverage,
                                    parse_verilator_coverage_text)
            log_text = (proc.stdout or "") + "\n" + (proc.stderr or "")
            func_metrics = parse_log_coverage(log_text)
            if func_metrics:
                cov_data["functional"] = {
                    "simulator": detect_simulator(log_text),
                    "metrics": func_metrics,
                }
            cov_path = os.path.join(os.path.abspath(cwd), "coverage.dat")
            if (os.path.isfile(cov_path) and
                    (opts.get("coverage") or
                     os.path.getmtime(cov_path) >= started - 2.0)):
                with open(cov_path, "r", encoding="utf-8",
                          errors="replace") as fh:
                    code_cov = parse_verilator_coverage_text(fh.read())
                if code_cov.get("total"):
                    cov_data["code"] = {
                        "file": cov_path,
                        **code_cov,
                    }
        except Exception:
            cov_data = {}
        data: Dict[str, Any] = {
            "waveform": waveforms[0] if waveforms else "",
            "log": proc.stdout,
            "stages": [stage_log("simulate", cmd, proc.stdout, proc.stderr,
                                 proc.returncode, started, cwd=cwd)],
        }
        if cov_data:
            data["coverage"] = cov_data
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data=data,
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

        Walks the run directory (skipping build scratch trees) because
        testbenches commonly write ``$dumpfile("sim/logs/x.vcd")`` into a
        sub-directory rather than the CWD itself. Filtering by modification
        time keeps stale VCDs from an unrelated run that happens to share the
        scratch directory out of the result.
        """
        found = []
        cutoff = (since - 2.0) if since else 0.0
        skip = {"_vobj", "_vobj_trace", "_vgen", "_vgen_trace", ".git",
                "node_modules", ".venv", "__pycache__", "work", "build",
                "dist", "_e2e_out"}
        stack = [cwd]
        seen_dirs = set()
        while stack:
            cur = stack.pop()
            try:
                key = os.path.abspath(cur)
            except (OSError, ValueError):
                key = cur
            if key in seen_dirs:
                continue
            seen_dirs.add(key)
            try:
                names = os.listdir(cur)
            except OSError:
                continue
            for name in names:
                full = os.path.join(cur, name)
                try:
                    is_dir = os.path.isdir(full)
                except OSError:
                    is_dir = False
                if is_dir:
                    if name not in skip:
                        stack.append(full)
                    continue
                if not name.endswith((".vcd", ".fst", ".vcd.gz")):
                    continue
                if cutoff:
                    try:
                        if os.path.getmtime(full) < cutoff:
                            continue
                    except OSError:
                        continue
                found.append(full)
        return sorted(found)


REGISTRY.register(ToolKind.SIMULATOR, "verilator", VerilatorSimulatorAdapter)
