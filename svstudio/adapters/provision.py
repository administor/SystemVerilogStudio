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
"""Tool provisioning — make SVStudio a *self-contained* installer.

SVStudio never links GPL/LGPL EDA tools (Verilator LGPL-3.0, GTKWave GPL-2.0);
it invokes them ONLY as independent subprocesses (ROADMAP §6.3). That makes it
license-safe to *ship* their prebuilt binaries next to SVStudio, or to
auto-download them on first run. This module implements the resolution +
provisioning so the end user never has to manually fetch a simulator.

Resolution order (highest priority first) — no manual config required:

1. explicit ``path`` from ``adapters/tools.toml`` (if it exists / is on PATH)
2. the bare tool name resolved via ``PATH`` (``shutil.which``)
3. a **bundled** binary at ``<tools_dir>/<platform>/<name>[.exe]``
4. (optional) an auto-provisioned binary downloaded by :meth:`provision`

The bundled / provisioned binaries are subprocess-invoked, so SVStudio's own
license is unaffected.
"""

from __future__ import annotations

import os
import shutil
import sys
from typing import Dict, List, Optional

# sys.platform -> directory name inside the tools root. Matches
# verilator_runtime._own_tools_candidate_dirs(): SVStudio ships its tools in
# svstudio/tools/win (not "windows").
_PLATFORM_DIR = {"win32": "win", "linux": "linux", "darwin": "darwin"}

# Per-tool download manifest. URLs are filled in at packaging / CI time; on the
# user's machine `svstudio install-tools` pulls the real prebuilt binaries from
# here. Keys: tool name -> {platform: url}. Empty url => skip (user supplies).
TOOL_MANIFEST: Dict[str, Dict[str, str]] = {
    "verilator": {
        "win": "https://mirror.msys2.org/mingw/x86_64/mingw-w64-x86_64-verilator-<ver>-any.pkg.tar.zst",
        "linux": "https://launchpad.net/ubuntu/+archive/primary/+files/verilator_<ver>_amd64.deb",
        "darwin": "https://formulae.brew.sh/api/formula/verilator.json",
    },
    "gtkwave": {
        "win": "https://mirror.msys2.org/mingw/x86_64/mingw-w64-x86_64-gtkwave-<ver>-any.pkg.tar.zst",
        "linux": "https://launchpad.net/ubuntu/+archive/primary/+files/gtkwave_<ver>_amd64.deb",
        "darwin": "https://formulae.brew.sh/api/formula/gtkwave.json",
    },
}


def default_tools_dir() -> str:
    """Default location for bundled / provisioned tools: ``<pkg>/tools``."""
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"
    )


class ToolProvisioner:
    """Resolve, report, and (best-effort) install external EDA tool binaries."""

    def __init__(
        self,
        tools_dir: Optional[str] = None,
        manifest: Optional[Dict[str, Dict[str, str]]] = None,
    ) -> None:
        self.tools_dir = os.path.abspath(tools_dir or default_tools_dir())
        self.manifest = manifest or TOOL_MANIFEST

    # --- resolution -------------------------------------------------------
    def platform_dir(self) -> str:
        return _PLATFORM_DIR.get(sys.platform, "linux")

    def _tool_roots(self) -> List[str]:
        """Candidate roots that may hold SVStudio's own ``<plat>/<tool>`` files.

        A frozen exe may sit inside the SVStudio checkout (``dist/``) or be
        copied somewhere standalone; prefer the checkout's own tools tree so
        the IDE uses the tools in *this* directory, then the bundle unpacked
        by PyInstaller, then the package-relative tools dir.
        """
        plat = self.platform_dir()
        roots: List[str] = []
        if getattr(sys, "frozen", False):
            exe_dir = os.path.dirname(os.path.abspath(sys.executable))
            for base in (exe_dir, os.path.dirname(exe_dir)):
                roots.append(os.path.join(base, "svstudio", "tools"))
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                roots.append(os.path.join(meipass, "svstudio", "tools"))
        roots.append(self.tools_dir)
        out: List[str] = []
        for r in roots:
            rp = os.path.abspath(r)
            if rp not in out:
                out.append(rp)
        return out

    def _bundled_candidates(self, name: str) -> List[str]:
        """Paths SVStudio may have shipped for ``name`` in its own tools dir."""
        names = [name]
        if sys.platform == "win32" and not name.lower().endswith(".exe"):
            names.append(name + ".exe")
        if name == "verilator":
            # SVStudio ships the fork binary as verilator_bin.exe.
            names.append("verilator_bin.exe")
        cands: List[str] = []
        for root in self._tool_roots():
            pdir = os.path.join(root, self.platform_dir())
            for n in names:
                c = os.path.join(pdir, n)
                if c not in cands:
                    cands.append(c)
        return cands

    def _bundled_path(self, name: str) -> str:
        cand = os.path.join(self.tools_dir, self.platform_dir(), name)
        if sys.platform == "win32" and not cand.lower().endswith(".exe"):
            cand += ".exe"
        return cand

    def _bundled_existing(self, name: str) -> Optional[str]:
        for cand in self._bundled_candidates(name):
            if os.path.isfile(cand):
                return os.path.abspath(cand)
        return None

    def resolve(self, name: str, configured_path: Optional[str] = None) -> Optional[str]:
        """Return an absolute/usable path to ``name``, or ``None`` if absent.

        Resolution order (standalone-first):
          1. explicit configured path that actually names a file (user override)
          2. SVStudio's own bundled binary in svstudio/tools/<plat>/ — the
             shipped default ``path = "verilator"`` must never silently run a
             different Verilator that happens to sit on the host PATH
          3. the configured name / bare tool name via ``PATH``
        """
        explicit = bool(configured_path) and (
            os.path.sep in configured_path or "/" in configured_path
        )
        if explicit:
            # A pinned path is taken literally: use it when present, otherwise
            # report missing (never silently swap in a different binary).
            return os.path.abspath(configured_path) if os.path.exists(configured_path) else None
        if configured_path and configured_path != name:
            # A bare alternate command name is the user's explicit choice.
            on_path = shutil.which(configured_path)
            if on_path:
                return on_path
        bundled = self._bundled_existing(name)
        if bundled:
            return bundled
        if configured_path:
            on_path = shutil.which(configured_path)
            if on_path:
                return on_path
        return shutil.which(name)

    def is_resolved(self, name: str, configured_path: Optional[str] = None) -> bool:
        return self.resolve(name, configured_path) is not None

    def missing(self, names: List[str]) -> List[str]:
        """Which of ``names`` are not currently resolvable."""
        return [n for n in names if not self.is_resolved(n)]

    # --- provisioning (runs on the user / CI machine, needs network) ------
    def provision(self, name: str, dest: Optional[str] = None) -> Optional[str]:
        """Download the prebuilt binary for ``name`` into the tools dir.

        Best-effort: returns the local path on success, ``None`` if no URL is
        configured or the download fails (e.g. offline). Callers must degrade
        gracefully — SVStudio stays usable without any tool.
        """
        entry = self.manifest.get(name, {})
        url = entry.get(self.platform_dir())
        if not url or "<ver>" in url:  # placeholder not filled at packaging time
            return None
        target = dest or self._bundled_path(name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            import urllib.request

            urllib.request.urlretrieve(url, target)  # noqa: S310 (packaging-time)
        except Exception:
            return None
        return target if os.path.isfile(target) else None

    def ensure(self, names: List[str]) -> Dict[str, Optional[str]]:
        """Resolve each name; if missing, attempt to provision it."""
        out: Dict[str, Optional[str]] = {}
        for n in names:
            resolved = self.resolve(n)
            if resolved is None:
                resolved = self.provision(n)
            out[n] = resolved
        return out
