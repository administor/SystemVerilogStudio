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

# sys.platform -> directory name inside the tools root
_PLATFORM_DIR = {"win32": "windows", "linux": "linux", "darwin": "darwin"}

# Per-tool download manifest. URLs are filled in at packaging / CI time; on the
# user's machine `svstudio install-tools` pulls the real prebuilt binaries from
# here. Keys: tool name -> {platform: url}. Empty url => skip (user supplies).
TOOL_MANIFEST: Dict[str, Dict[str, str]] = {
    "verilator": {
        "windows": "https://mirror.msys2.org/mingw/x86_64/mingw-w64-x86_64-verilator-<ver>-any.pkg.tar.zst",
        "linux": "https://launchpad.net/ubuntu/+archive/primary/+files/verilator_<ver>_amd64.deb",
        "darwin": "https://formulae.brew.sh/api/formula/verilator.json",
    },
    "gtkwave": {
        "windows": "https://mirror.msys2.org/mingw/x86_64/mingw-w64-x86_64-gtkwave-<ver>-any.pkg.tar.zst",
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

    def _bundled_path(self, name: str) -> str:
        cand = os.path.join(self.tools_dir, self.platform_dir(), name)
        if sys.platform == "win32" and not cand.lower().endswith(".exe"):
            cand += ".exe"
        return cand

    def resolve(self, name: str, configured_path: Optional[str] = None) -> Optional[str]:
        """Return an absolute/usable path to ``name``, or ``None`` if absent.

        Order: explicit configured path -> PATH -> bundled binary.
        """
        if configured_path:
            if os.path.exists(configured_path):
                return os.path.abspath(configured_path)
            on_path = shutil.which(configured_path)
            if on_path:
                return on_path
        on_path = shutil.which(name)
        if on_path:
            return on_path
        bundled = self._bundled_path(name)
        if os.path.isfile(bundled):
            return bundled
        return None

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
