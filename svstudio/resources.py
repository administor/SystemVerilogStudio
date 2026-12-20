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
"""Bundled-resource resolution — one place that knows where our data lives.

The IDE ships data files (web assets, the vendored Accellera UVM libraries,
demo projects). Those live *next to the package* in a source checkout, but
PyInstaller unpacks them under ``sys._MEIPASS`` in the frozen single-file
build. Every consumer that needs a shipped file goes through this module so
the "source checkout vs. frozen exe" difference is solved exactly once
(高内聚), and callers never branch on ``sys.frozen`` themselves (低耦合).

Adding a new bundled resource = add a lookup helper here + a ``datas`` entry
in ``packaging/pyinstaller/studio.spec``. No trunk code changes.
"""

from __future__ import annotations

import os
import sys
from typing import Iterable, List, Optional

__all__ = [
    "is_frozen",
    "resource_path",
    "bundled_uvm_home",
    "bundled_uvm_flavors",
    "bundled_demo_root",
    "dev_root",
    "platform_key",
    "tools_dir",
    "dependency_manifest",
]

# Accellera library flavours we vendor, in preference order. ``uvm_compat`` is
# the Verilator-elaborable patched 1.2 (see uvm_compat/PATCHES.md); plain
# upstream 1.2 does not elaborate on Verilator, so it must come first for a
# self-contained build to be useful out of the box.
_UVM_PREFERENCE = ("uvm_compat", "uvm-1.2", "uvm-1.1d")


def is_frozen() -> bool:
    """True when running from a PyInstaller-built binary."""
    return bool(getattr(sys, "frozen", False)) or hasattr(sys, "_MEIPASS")


def _roots() -> List[str]:
    """Candidate roots that may hold ``svstudio/<resource>``, best first."""
    roots: List[str] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(meipass)
    # source checkout / installed package: parent of the svstudio package dir
    roots.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return roots


def resource_path(*parts: str) -> Optional[str]:
    """Absolute path of a bundled resource, or None when it is not shipped.

    ``parts`` are relative to the *package* directory, e.g.
    ``resource_path("vendor", "uvm")`` -> ``.../svstudio/vendor/uvm``.
    """
    if not parts:
        return None
    for root in _roots():
        cand = os.path.join(root, "svstudio", *parts)
        if os.path.exists(cand):
            return os.path.abspath(cand)
    return None


def _is_uvm_home(path: Optional[str]) -> bool:
    """A UVM home is valid only if ``src/uvm_pkg.sv`` is actually there.

    Mirrors the adapters' real requirement (``-I<home>/src`` +
    ``<home>/src/uvm_pkg.sv``) instead of trusting that a directory exists —
    a stale/empty path must not silently pass as a working library.
    """
    return bool(path) and os.path.isfile(os.path.join(path, "src", "uvm_pkg.sv"))


def bundled_uvm_flavors() -> List[str]:
    """Names of the UVM libraries actually present in this build."""
    return [name for name in _UVM_PREFERENCE if _is_uvm_home(_uvm_dir(name))]


# In the frozen build every flavour is normalised under vendor/uvm/. In a
# source checkout the Verilator-patched copy still lives beside the UART-UVM
# fixture it was produced for, so look there too rather than duplicating 3 MB
# of library into the tree.
_SOURCE_FALLBACKS = {
    "uvm_compat": ("selftest", "fixtures", "uart_uvm", "uvm_compat"),
}


def _uvm_dir(name: str) -> Optional[str]:
    hit = resource_path("vendor", "uvm", name)
    if hit is None and name in _SOURCE_FALLBACKS:
        hit = resource_path(*_SOURCE_FALLBACKS[name])
    return hit


def bundled_uvm_home(flavor: Optional[str] = None) -> Optional[str]:
    """Path to a shipped UVM library root (the dir that contains ``src/``).

    With no *flavor*, returns the most broadly usable one we ship. Returns
    None when this build carries no UVM library, so callers can fall back to
    a user-configured path rather than pointing a simulator at nothing.
    """
    names: Iterable[str] = (flavor,) if flavor else _UVM_PREFERENCE
    for name in names:
        if not name:
            continue
        cand = _uvm_dir(name)
        if _is_uvm_home(cand):
            return cand
    return None


def bundled_demo_root() -> Optional[str]:
    """Path to the shipped demo/example projects, if this build ships them."""
    return resource_path("examples")


def resolve_uvm_home(configured: Optional[str]) -> Optional[str]:
    """Pick the UVM library behind the *shared default* ``[uvm].home``.

    A *configured* path wins whenever it really holds ``src/uvm_pkg.sv`` — the
    user's own (possibly licensed/vendor) library must always take priority.
    Otherwise we fall back to the library bundled with this build, which is
    what makes a standalone binary work on a machine that has no UVM install.

    Scope note: callers apply this to the shared ``[uvm].home`` default only.
    A path pinned per-simulator (``[simulator.<name>].uvm_home``) is passed to
    the adapter untouched, so a wrong explicit path fails loudly instead of
    being swapped for a different library (see ``StudioApp._adapter_cfg``).
    """
    if _is_uvm_home(configured):
        return configured
    return bundled_uvm_home() or (configured or None)


# --- Principle 10: standalone runtime & dependency locality -------------
# INTERFACES.md §12.2. Every build / self-test / acceptance dependency must
# resolve INSIDE the development root: ``svstudio/`` in a source checkout
# (the project root holds .venv, tools/, fixtures/) or ``sys._MEIPASS`` in a
# frozen build. These helpers are pure projections -- they never create files,
# never mutate config, and never import IDE trunk modules.


def dev_root() -> str:
    """Root that owns every bundled dependency (source checkout or _MEIPASS)."""
    return os.path.abspath(_roots()[0])


def platform_key() -> str:
    """Canonical platform directory name: ``win`` | ``linux`` | ``darwin``."""
    p = sys.platform
    if p.startswith(("win", "cygwin")):
        return "win"
    if p == "darwin":
        return "darwin"
    return "linux"


def tools_dir(platform: Optional[str] = None) -> str:
    """Directory holding OPTIONAL external EDA tools for this platform.

    ``svstudio/tools/<platform>/`` is the only sanctioned location. A missing
    tool there is reported, never silently substituted from the global PATH in
    an acceptance run (INTERFACES.md §12.1 clause 10.2).
    """
    return os.path.join(dev_root(), "svstudio", "tools",
                        platform or platform_key())


def _inside_dev_root(path: str) -> bool:
    """True only when *path* really lives under the development root."""
    try:
        # normcase: on Windows ``sys.prefix`` may carry a drive letter with a
        # different case ("C:\\...") than the path derived from __file__
        # ("c:\\..."); a raw commonpath comparison treats those as unequal.
        root = os.path.normcase(dev_root())
        target = os.path.normcase(os.path.abspath(path))
        return os.path.commonpath([target, root]) == root
    except (ValueError, OSError):
        # Different drives on Windows, or a relative/empty path: not contained.
        return False


def dependency_manifest() -> dict:
    """Honest inventory of every dependency used to build / test / deliver.

    ``kind`` is ``bundled`` (must ship with the product), ``runtime-package``
    (Python dependency; in a source checkout it lives in the project-local
    .venv, in a frozen build inside _MEIPASS/PYZ), or ``optional-tool`` (an
    external EDA binary that may legitimately be absent -- adapters degrade).
    Nothing here is invented: a missing path is reported with present=False.
    """
    root = dev_root()
    pkg = os.path.join(root, "svstudio")

    def item(name: str, path: Optional[str], kind: str,
             required: bool) -> dict:
        p = os.path.abspath(path) if path else ""
        return {
            "name": name,
            "path": p,
            "inside_dev_root": _inside_dev_root(p) if p else False,
            "present": bool(p) and os.path.exists(p),
            "kind": kind,
            "required": required,
        }

    items = [
        item("web_assets", resource_path("web"), "bundled", True),
        item("adapter_config", resource_path("adapters", "tools.toml"),
             "bundled", True),
        item("extensions", resource_path("extensions"), "bundled", True),
        item("selftest_fixtures", os.path.join(pkg, "selftest", "fixtures"),
             "bundled", True),
        item("uvm_library", bundled_uvm_home(), "bundled", False),
        item("platform_tools", tools_dir(), "optional-tool", False),
        item("python_runtime", sys.prefix, "runtime-package", True),
    ]
    return {
        "dev_root": root,
        "platform": platform_key(),
        "tools_dir": tools_dir(),
        "items": items,
        "all_required_inside": all(
            i["inside_dev_root"] for i in items if i["required"]),
    }
