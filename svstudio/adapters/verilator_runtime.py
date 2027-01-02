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
"""Shared "how do I actually launch Verilator on this machine" logic.

The simulator adapter and the lint adapter drive the **same** binary. When each
carried its own bootstrap, they disagreed: the simulator could auto-discover a
Cygwin-built Verilator and put ``cygwin1.dll`` on PATH, while the linter
reported the very same install as missing — and, if it did find it, handed a
Windows path to a binary that only understands POSIX ones. One tool, one
runtime story: that lives here.

Adapters mix this in and keep their own contracts (``lint`` / ``compile`` /
``simulate``) untouched — the mixin only answers *where is it* and *how do I
spawn it*.

Verilator is invoked ONLY as an independent subprocess — never linked or
inlined — so the IDE's own license is unaffected (ROADMAP §6.3).
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from typing import Dict, List, Optional

from .procenv import sanitized_env

# Verilator emits "%Error: <path>:<line>:<col>: <msg>". The path may contain
# colons (Windows drive letters "C:\..."), so match the LAST "<line>:<col>:".
DIAG_RE = re.compile(
    r"^(?P<sev>%Error|%Fatal|%Warning)(?:-[A-Za-z]+)?:\s*"
    r"(?P<file>.+):(?P<line>\d+):(?P<col>\d+):\s*(?P<msg>.*)$"
)
SEV_MAP = {"%error": "error", "%fatal": "error", "%warning": "warning"}

_WIN_PATH_RE = re.compile(r"^([A-Za-z]):[\\/]")
_CYG_PATH_RE = re.compile(r"^/cygdrive/([a-z])/(.*)$")


class VerilatorRuntimeMixin:
    """Binary discovery, path translation and spawn environment.

    Expects the host adapter to define ``self.path`` (the configured binary).
    """

    # --- Windows / Cygwin runtime bootstrap -------------------------------
    @staticmethod
    def _cygwin_roots() -> List[str]:
        """Existing Cygwin/MSYS2 installation roots on this Windows host."""
        if os.name != "nt":
            return []
        out: List[str] = []
        for r in (r"C:\cygwin64", r"C:\cygwin", os.environ.get("CYGWIN_ROOT", "")):
            if r and os.path.isdir(r) and r not in out:
                out.append(r)
        return out

    @staticmethod
    def _cygwin_bin_candidates() -> List[str]:
        """Likely locations of the Cygwin/MSYS2 ``bin`` dir on Windows.

        A Cygwin-built Verilator (``verilator.exe`` + ``cygwin1.dll``) needs
        that ``bin`` dir on PATH so the DLL loads and the g++/make/ar spawned
        by ``--binary`` resolve. We probe a few common roots.
        """
        out: List[str] = []
        for r in VerilatorRuntimeMixin._cygwin_roots():
            out.append(os.path.join(r, "bin"))
            out.append(os.path.join(r, "usr", "local", "bin"))
        seen = set()
        uniq: List[str] = []
        for p in out:
            if p not in seen:
                seen.add(p)
                uniq.append(p)
        return uniq

    @staticmethod
    def ensure_cygwin_dll_shim() -> Optional[str]:
        """Scratch Cygwin root whose ``cygwin1.dll`` has a distinct NT hash.

        Cygwin derives the name of its ``\\BaseNamedObjects\\cygwin1S5-*``
        directory from the path of the loaded ``cygwin1.dll``. When a
        low-integrity Python process starts a Cygwin executable while another
        integrity level already owns that object, startup fails with
        ``NtCreateDirectoryObject(...): 0xC0000022``. Loading byte-identical
        copies of ``cygwin1.dll`` and the Cygwin tools from a distinct scratch
        root produces a different object name that this process can own, so
        Verilator (and fork-based reverse debug) runs normally.

        ``etc/fstab`` in the scratch root mounts the host's ``/usr``, ``/lib``,
        ``/etc`` and ``/home`` so the copied tools still see the real Cygwin
        installation. The files are copied from the host at runtime; the IDE
        never ships Cygwin binaries (license rule ROADMAP §6.3).

        Returns the scratch ``bin`` directory to put first on ``PATH`` (and
        ``None`` when no host Cygwin installation was found).
        """
        if os.name != "nt":
            return None
        src_bin = ""
        for b in VerilatorRuntimeMixin._cygwin_bin_candidates():
            if os.path.isfile(os.path.join(b, "cygwin1.dll")):
                src_bin = b
                break
        if not src_bin:
            return None
        src_root = os.path.dirname(src_bin)
        pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bases = [os.path.join(pkg_dir, ".runtime"),
                 os.path.join(os.environ.get("LOCALAPPDATA") or "", "svstudio")]
        for base in bases:
            if not base:
                continue
            shim = os.path.join(base, "cygroot")
            dst_bin = os.path.join(shim, "bin")
            try:
                os.makedirs(dst_bin, exist_ok=True)
                os.makedirs(os.path.join(shim, "etc"), exist_ok=True)
                os.makedirs(os.path.join(shim, "tmp"), exist_ok=True)
                for fn in os.listdir(src_bin):
                    if (not fn.lower().endswith((".dll", ".exe"))
                            and "." in fn):
                        continue
                    s = os.path.join(src_bin, fn)
                    d = os.path.join(dst_bin, fn)
                    if (not os.path.isfile(d)
                            or os.path.getsize(d) != os.path.getsize(s)):
                        shutil.copy2(s, d)
                fstab_path = os.path.join(shim, "etc", "fstab")
                posix_root = src_root.replace("\\", "/")
                # Cygwin's implicit /usr/lib -> <root>/lib mapping must be
                # redirected explicitly to the host installation, otherwise
                # g++ cannot find cc1plus under /usr/lib/gcc/...
                mounts = [
                    ("usr/include", "/usr/include"),
                    ("usr/share", "/usr/share"),
                    ("usr", "/usr"),
                    ("lib", "/usr/lib"),
                    ("lib", "/lib"),
                    ("etc", "/etc"),
                    ("home", "/home"),
                    ("tmp", "/tmp"),
                ]
                fstab = "\n".join(
                    "%s/%s %s ntfs binary 0 0" % (posix_root, src_sub, dst)
                    for src_sub, dst in mounts
                ) + "\n"
                try:
                    with open(fstab_path, "r", encoding="utf-8") as fh:
                        old = fh.read()
                except OSError:
                    old = ""
                if old != fstab:
                    with open(fstab_path, "w", encoding="utf-8") as fh:
                        fh.write(fstab)
                return dst_bin
            except OSError:
                continue
        return None

    def _may_autodiscover(self) -> bool:
        """Whether the Cygwin scan may stand in for the configured binary.

        Auto-discovery is a convenience for the *unconfigured* default only.
        Once the user pins a binary -- e.g. the SVStudio Verilator fork at
        ``thirdparty/verilator/.../bin/verilator`` -- silently running a
        *different* Verilator instead would be a 空头支票: ``is_available()``
        would say yes about a tool the user never asked for, and the run would
        not exercise their patches. A pinned-but-missing binary must report
        unavailable, loudly and correctly.

        A path that IS SVStudio's own bundled binary (``svstudio/tools/<plat>``,
        as resolved by the provisioner) counts as the default: the bundled
        runtime bootstrap (VERILATOR_ROOT, PATH) still applies to it.
        """
        if os.name != "nt":
            return False
        base = os.path.basename(self.path)
        if base == self.path and os.path.splitext(base)[0] == "verilator":
            return True
        return self._is_own_tools_path(self.path)

    def _is_own_tools_path(self, path: str) -> bool:
        """True when ``path`` lies inside SVStudio's own tools directories."""
        if not path:
            return False
        try:
            ap = os.path.normcase(os.path.abspath(path))
        except (OSError, ValueError):
            return False
        for d in self._own_tools_candidate_dirs():
            try:
                ad = os.path.normcase(os.path.abspath(d))
            except (OSError, ValueError):
                continue
            if ap == ad or ap.startswith(ad + os.sep):
                return True
        return False

    @staticmethod
    def _own_tools_candidate_dirs() -> List[str]:
        """Dirs that may ship a ``verilator_bin.exe``, highest priority first.

        * Frozen (PyInstaller) exe inside the SVStudio checkout (``dist/``):
          the checkout's own ``svstudio/tools/<plat>/`` — the IDE must use the
          tools in *this* directory, not a stale copy unpacked to Temp.
        * Frozen standalone exe: ``sys._MEIPASS/svstudio/tools/<plat>/``.
        * Source / editable checkout: ``<svstudio pkg>/tools/<plat>/`` — the
          very same ``svstudio/tools/win`` tree committed next to the package,
          so a freshly cloned repo elaborates UVM with *its own* Verilator and
          needs no host install. (Driven by the requirement: "SVStudio uses
          its own directory's Verilator from now on.")
        """
        plat = "win" if os.name == "nt" else (
            "mac" if sys.platform == "darwin" else "linux")
        dirs: List[str] = []

        def _add(p: str) -> None:
            ap = os.path.abspath(p)
            if ap not in dirs:
                dirs.append(ap)

        env_root = os.environ.get("SVSTUDIO_TOOLS_DIR")
        if env_root:
            base = os.path.basename(os.path.normpath(env_root)).lower()
            _add(env_root if base == plat else os.path.join(env_root, plat))
        if getattr(sys, "frozen", False):
            exe_dir = os.path.dirname(os.path.abspath(sys.executable))
            # Layout 1: exe in a ``dist/`` subdir of the SVStudio checkout.
            # Layout 2: exe placed next to an ``svstudio/`` directory.
            for base in (exe_dir, os.path.dirname(exe_dir)):
                _add(os.path.join(base, "svstudio", "tools", plat))
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                _add(os.path.join(meipass, "svstudio", "tools", plat))
        # Source / editable install: this module lives at
        # svstudio/adapters/verilator_runtime.py, so the package dir is two
        # levels up; the bundled tools tree is svstudio/tools/<plat>.
        pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        _add(os.path.join(pkg_dir, "tools", plat))
        return dirs

    def _bundled_tools_dir(self) -> Optional[str]:
        """Dir holding a Verilator binary shipped *with* SVStudio.

        Walks :meth:`_own_tools_candidate_dirs` and returns the first
        candidate that actually contains ``verilator_bin.exe``; ``None`` when
        no shipped binary is present (fall back to host/PATH discovery).
        """
        for d in self._own_tools_candidate_dirs():
            if os.path.isfile(os.path.join(d, "verilator_bin.exe")):
                return d
        return None

    def _resolve_binary(self) -> str:
        """Absolute path to the Verilator executable when not on PATH.

        On Windows the *default* ``path`` ("verilator") may not be on PATH;
        fall back to scanning the Cygwin candidate dirs for ``verilator.exe``.
        A user-pinned path is never second-guessed (see ``_may_autodiscover``).

        A Verilator shipped *with* SVStudio (``svstudio/tools/<plat>/``,
        whether from a frozen exe or a source checkout) wins over every
        discovery path **for the default** ``path`` — that is how SVStudio
        uses its own Verilator by default. A user-pinned path is never
        replaced by it (see ``_may_autodiscover``).
        """
        bundled = self._bundled_tools_dir()
        if bundled and self._may_autodiscover():
            return os.path.join(bundled, "verilator_bin.exe")
        if shutil.which(self.path) or os.path.isfile(self.path):
            return self.path
        if not self._may_autodiscover():
            return self.path
        for b in self._cygwin_bin_candidates():
            cand = os.path.join(b, "verilator.exe")
            if os.path.isfile(cand):
                return cand
        return self.path

    def _is_verilator_available(self) -> bool:
        """Truthful probe: the binary must really exist (MEMORY 空头支票 rule)."""
        if self._bundled_tools_dir() and self._may_autodiscover():
            return True
        if shutil.which(self.path) is not None or os.path.isfile(self.path):
            return True
        if self._may_autodiscover():
            for b in self._cygwin_bin_candidates():
                if os.path.isfile(os.path.join(b, "verilator.exe")):
                    return True
        return False

    def _verilator_env(self, argv: Optional[List[str]] = None,
                       opts: Optional[Dict[str, object]] = None,
                       simulate: bool = False) -> Dict[str, str]:
        """Environment for launching Verilator from a plain Windows process.

        Prepends the Cygwin ``bin`` dirs to PATH (so ``cygwin1.dll`` and the
        toolchain are found) and sets ``VERILATOR_ROOT`` when missing.

        Sanitised **last**, so the PATH we just built is never pruned: a
        ``--binary`` build spawns thousands of subprocesses through a ~32 KB
        env+argv block, and one oversized inherited variable kills every one
        of them (see :mod:`svstudio.adapters.procenv`). Passing ``argv`` lets
        the pruning stay as small as this particular command requires.
        """
        env = dict(os.environ)
        # Bundled z3: its directory carries a `z3` wrapper script on Windows
        # (unbuffered stdout + CR stripping for the native z3.exe). Put it on
        # PATH so Cygwin Verilator's `z3 --in` resolves the wrapper.
        try:
            from ..resources import resource_path as _rpath
            _z3dir = _rpath("vendor", "z3")
        except Exception:
            _z3dir = None
        if _z3dir:
            _z3dir = self._runtime_z3_dir(_z3dir)
        if os.name == "nt":
            bins = self._cygwin_bin_candidates()
            # A Verilator bundled inside the frozen exe ships its own
            # cygwin1.dll / include/ next to the binary; prepend that dir
            # so the DLLs load and set VERILATOR_ROOT to it (translated to
            # the Cygwin form the bundled binary expects) when the user has
            # not pinned one explicitly.
            bundled = self._bundled_tools_dir()
            if bundled and self._may_autodiscover():
                # The bundled Cygwin DLLs live in a ``cygwin/`` subdirectory,
                # NOT next to verilator_bin.exe. Windows resolves DLLs from
                # the executable's own directory first, and a cygwin1.dll
                # loaded from there makes Cygwin compute its root as
                # ``svstudio/tools`` -- so system() cannot find /bin/sh and
                # every --binary build dies with "returned unexpected value
                # of 127". Putting the DLL dir later on PATH lets an installed
                # Cygwin provide its own runtime (correct root -> full build)
                # while a clean host still falls back to the bundled DLLs.
                # Order matters: the bundled dir (for scripts/include), then
                # the real Cygwin bins (DLLs win when installed), and only
                # then the bundled DLL fallback dir.
                dll_dir = os.path.join(bundled, "cygwin")
                extra = [bundled] + list(bins)
                if os.path.isdir(dll_dir) and dll_dir not in extra:
                    extra.append(dll_dir)
                bins = extra
                if "VERILATOR_ROOT" not in env:
                    cfg_root = ((opts or {}).get("verilator_root")
                                or getattr(self, "verilator_root", None))
                    if cfg_root:
                        env["VERILATOR_ROOT"] = (
                            self._to_cygwin(str(cfg_root))
                            if self._needs_cygwin_paths() else str(cfg_root))
                    else:
                        env["VERILATOR_ROOT"] = (
                            self._to_cygwin(bundled)
                            if self._needs_cygwin_paths() else bundled)
            if _z3dir and os.path.isdir(_z3dir) and _z3dir not in bins:
                bins = list(bins) + [_z3dir]
            # On Windows with a Cygwin Verilator, point VERILATOR_SOLVER at
            # the bundled `z3` wrapper (Cygwin path) ONLY when running a
            # simulation binary. Never during code generation: Verilator bakes
            # the current VERILATOR_SOLVER into the generated makefile as
            # -DVM_SOLVER_DEFAULT=..., which both breaks g++ quoting and makes
            # the makefile depend on PyInstaller's per-launch _MEIPASS path.
            # A user-supplied solver is preserved; only an unset value or the
            # raw bundled z3.exe (which breaks the pipe protocol) is replaced.
            if _z3dir and simulate:
                _wrap = os.path.join(_z3dir, "z3")
                try:
                    _is_cyg = self._needs_cygwin_paths()
                except Exception:
                    _is_cyg = False
                if os.path.isfile(_wrap) and _is_cyg:
                    _solver = env.get("VERILATOR_SOLVER")
                    _raw = os.path.join(_z3dir, "z3.exe")
                    _replace = not _solver
                    if _solver:
                        try:
                            _replace = os.path.normcase(os.path.abspath(_solver)) == \
                                os.path.normcase(os.path.abspath(_raw))
                        except (OSError, ValueError):
                            _replace = False
                    if _replace:
                        env["VERILATOR_SOLVER"] = self._to_cygwin(_wrap)
            # Also drop a raw bundled z3.exe from VERILATOR_SOLVER during
            # code generation so it is not baked into the generated makefile.
            if not simulate and _z3dir:
                _solver = env.get("VERILATOR_SOLVER")
                if _solver:
                    try:
                        if os.path.normcase(os.path.abspath(_solver)) == os.path.normcase(
                                os.path.join(_z3dir, "z3.exe")):
                            env.pop("VERILATOR_SOLVER", None)
                    except (OSError, ValueError):
                        pass
            # Put managed dirs first in intended priority order. Pre-existing
            # PATH entries (e.g. C:\cygwin64\bin when launched from a Cygwin/
            # MSYS shell) must be moved/removed rather than left in place:
            # otherwise the bundled DLL fallback can end up *ahead* of the
            # real Cygwin bin and hijack cygwin1.dll root detection.
            parts = [p for p in env.get("PATH", "").split(os.pathsep) if p]
            managed = {os.path.normcase(os.path.normpath(b))
                       for b in bins if b}
            parts = [p for p in parts
                     if os.path.normcase(os.path.normpath(p)) not in managed]
            shim = self.ensure_cygwin_dll_shim()
            if shim:
                # Prefer the shim root exclusively for Cygwin executables so
                # no child spawned by make/system() loads the real cygwin1.dll
                # (whose NT object name collides across integrity levels).
                real_bins = {os.path.normcase(os.path.normpath(b))
                             for b in self._cygwin_bin_candidates()
                             if os.path.isfile(os.path.join(b, "cygwin1.dll"))}
                bins = [shim] + [b for b in bins
                                 if os.path.normcase(os.path.normpath(b))
                                 not in real_bins]
                managed = {os.path.normcase(os.path.normpath(b)) for b in bins}
                parts = [p for p in parts
                         if os.path.normcase(os.path.normpath(p)) not in managed
                         and os.path.normcase(os.path.normpath(p)) not in real_bins]
            env["PATH"] = os.pathsep.join(list(bins) + parts)
            if "VERILATOR_ROOT" not in env:
                # A configured verilator_root (tools.toml [simulator.verilator])
                # wins over layout auto-detection. Translate it to the form the
                # resolved binary expects: Cygwin builds need /cygdrive/... .
                cfg_root = ((opts or {}).get("verilator_root")
                            or getattr(self, "verilator_root", None))
                if cfg_root:
                    env["VERILATOR_ROOT"] = (
                        self._to_cygwin(cfg_root)
                        if self._needs_cygwin_paths() else cfg_root
                    )
                else:
                    for b in bins:
                        if b.endswith(os.path.join("usr", "local", "bin")):
                            root = os.path.dirname(os.path.dirname(b))
                        else:
                            root = os.path.dirname(b)
                        share = os.path.join(root, "usr", "local", "share", "verilator")
                        if os.path.isdir(share):
                            env["VERILATOR_ROOT"] = share
                            break
        elif _z3dir and os.path.isdir(_z3dir):
            _parts = env.get("PATH", "").split(os.pathsep)
            if _z3dir not in _parts:
                env["PATH"] = os.pathsep.join([_z3dir] + _parts)
        return sanitized_env(env, argv=argv)

    @staticmethod
    def _runtime_z3_dir(z3dir: str) -> str:
        """Mirror the bundled z3 out of PyInstaller's ``_MEI*`` temp dir.

        PyInstaller unpacks the bundle into a fresh ``_MEIxxxxxx`` directory on
        every launch. Cygwin child processes (Verilator's solver popen / the
        ``z3`` wrapper's ``stdbuf`` invocation) can fail to resolve paths
        inside that directory. Mirroring the two files once into a stable
        per-user directory yields a reliable path, and also avoids re-copying.
        """
        if "_MEI" not in z3dir.upper():
            return z3dir
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        dest = os.path.join(base, "svstudio", "z3-runtime")
        try:
            os.makedirs(dest, exist_ok=True)
            for name in ("z3.exe", "z3"):
                src = os.path.join(z3dir, name)
                dst = os.path.join(dest, name)
                if not os.path.isfile(src):
                    continue
                if (not os.path.isfile(dst)
                        or os.path.getsize(dst) != os.path.getsize(src)):
                    shutil.copy2(src, dst)
            if os.path.isfile(os.path.join(dest, "z3.exe")):
                return dest
        except OSError:
            pass
        return z3dir

    # --- path translation (Windows host <-> Cygwin Verilator) -------------
    _WIN_PATH_RE = _WIN_PATH_RE
    _CYG_PATH_RE = _CYG_PATH_RE

    def _needs_cygwin_paths(self) -> bool:
        """Does the resolved binary speak POSIX paths?

        Only a *Cygwin* build does. Translating unconditionally was wrong in
        both directions: a native Windows Verilator (or the ``.py`` self-test
        emulator) receiving ``/cygdrive/c/...`` treats it as a relative path
        and reports a missing file, while a Cygwin build receiving ``C:\\...``
        does the same. So ask where the binary actually lives.
        """
        if os.name != "nt":
            return False
        binary = self._resolve_binary()
        if binary.endswith(".py"):  # emulator/shim runs on the host Python
            return False
        resolved = binary if os.path.isfile(binary) else (shutil.which(binary) or binary)
        try:
            resolved = os.path.abspath(resolved).lower()
        except (OSError, ValueError):
            return False
        binary_dir = os.path.dirname(resolved)
        return any(
            resolved.startswith(os.path.abspath(r).lower() + os.sep)
            for r in self._cygwin_roots()
        ) or os.path.isfile(os.path.join(binary_dir, "cygwin1.dll")) \
            or os.path.isfile(os.path.join(binary_dir, "cygwin", "cygwin1.dll"))

    def _host_to_tool(self, p: str) -> str:
        """Host path -> the form the resolved Verilator expects."""
        return self._to_cygwin(p) if self._needs_cygwin_paths() else p

    def _tool_to_host(self, p: str) -> str:
        """Inverse of :meth:`_host_to_tool`."""
        return self._to_windows(p) if self._needs_cygwin_paths() else p

    @classmethod
    def _to_cygwin(cls, p: str) -> str:
        """Translate a Windows absolute path to Cygwin POSIX form.

        Verilator is a Cygwin binary and only understands POSIX paths; a
        Windows path like ``C:\\foo`` would be mis-parsed as a relative one.
        POSIX/relative paths (and already-Cygwin ``/cygdrive/...``) pass
        through unchanged.

        Every backslash is normalized to a forward slash first, so a path that
        mixed separators (e.g. a ``C:/...`` uvm_home joined with ``\\src`` by
        ``os.path.join`` on Windows) becomes clean POSIX before the drive
        letter is rewritten.
        """
        if os.name != "nt":
            return p
        p = p.replace("\\", "/")
        m = _WIN_PATH_RE.match(p)
        if m:
            return "/cygdrive/%s%s" % (m.group(1).lower(), p[2:])
        return p

    @classmethod
    def _to_windows(cls, p: str) -> str:
        """Inverse of :meth:`_to_cygwin` for paths Verilator returns."""
        if os.name != "nt":
            return p
        m = _CYG_PATH_RE.match(p)
        if m:
            return "%s:\\%s" % (m.group(1).upper(), m.group(2).replace("/", "\\"))
        if p.startswith("/"):
            root = os.environ.get("CYGWIN_ROOT", r"C:\cygwin64")
            return root + p.replace("/", "\\")
        return p

    @staticmethod
    def _is_abs(p: str) -> bool:
        """True for a path Verilator can use as-is (POSIX or Windows root)."""
        return p.startswith("/") or bool(_WIN_PATH_RE.match(p))

    def _cmd(self, binary: str, *args) -> List[str]:
        """Build a runnable command for ``binary``.

        A ``.py`` binary (e.g. the self-test Verilator emulator) cannot be
        exec'd directly on Windows, so wrap it with the Python interpreter.
        A real Verilator binary is never ``.py`` and runs as-is.
        """
        if binary.endswith(".py"):
            return [sys.executable, binary, *args]
        return [binary, *args]

    @staticmethod
    def _parse_diagnostics(stderr: str) -> List[Dict[str, object]]:
        """Parse Verilator's ``%Error/%Warning`` lines into structured diags."""
        out: List[Dict[str, object]] = []
        for line in stderr.splitlines():
            m = DIAG_RE.match(line)
            if not m:
                continue
            out.append(
                {
                    "severity": SEV_MAP.get(m.group("sev").lower(), "warning"),
                    "file": m.group("file"),
                    "line": int(m.group("line")),
                    "column": int(m.group("col")),
                    "message": m.group("msg"),
                }
            )
        return out
