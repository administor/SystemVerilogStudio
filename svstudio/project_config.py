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
"""Project-level configuration persisted to ``.svproject.json``.

This is the per-project source of truth for IDE settings that the global
``adapters/tools.toml`` does not cover: which simulator is *active* for this
project, simulator parameters (language standard, timeout), an explicit
filelist, and the regression settings (list path, per-test timeout,
concurrency, pass gate, run mode).

The web IDE reads/writes this through ``/api/config``; the desktop/CLI
delivery surfaces can load it directly via :meth:`ProjectConfig.load`.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ProjectConfig:
    version: str = "0.1.0"
    root: str = ""
    name: str = ""
    # Active simulator adapter id (matches REGISTRY name); "" -> auto-pick.
    simulator: str = ""
    # Free-form simulator parameters merged into compile/simulate opts.
    sim_params: Dict[str, Any] = field(default_factory=dict)
    # Explicit filelist (relative paths). Empty -> whole project source set.
    filelist: List[str] = field(default_factory=list)
    # Regression settings: {list, timeout, jobs, gate, mode}.
    regress: Dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def path_for(root: str) -> str:
        return os.path.join(root, ".svproject.json")

    def save(self, root: Optional[str] = None) -> str:
        root = root or self.root
        cfg = asdict(self)
        cfg["root"] = root
        cfg["name"] = self.name or os.path.basename(root)
        path = self.path_for(root)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
        return path

    @classmethod
    def load(cls, root: str) -> "ProjectConfig":
        path = cls.path_for(root)
        if not os.path.isfile(path):
            return cls(root=root, name=os.path.basename(root))
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return cls(root=root, name=os.path.basename(root))
        return cls(
            version=data.get("version", "0.1.0"),
            root=data.get("root", root),
            name=data.get("name", "") or os.path.basename(root),
            simulator=data.get("simulator", ""),
            sim_params=dict(data.get("sim_params") or {}),
            filelist=list(data.get("filelist") or []),
            regress=dict(data.get("regress") or {}),
        )

    @classmethod
    def load_file(cls, path: str) -> "ProjectConfig":
        """Load a project descriptor from an explicit JSON path.

        Supports per-project descriptor *variants* (e.g. ``.svproject.verilator.json``
        vs ``.svproject.questa.json``) so a single project can ship multiple
        one-click run configs and the caller picks which simulator to fuse in.
        """
        if not os.path.isfile(path):
            return cls()
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return cls()
        return cls(
            version=data.get("version", "0.1.0"),
            root=data.get("root", "") or os.path.dirname(os.path.abspath(path)),
            name=data.get("name", "") or os.path.splitext(os.path.basename(path))[0],
            simulator=data.get("simulator", ""),
            sim_params=dict(data.get("sim_params") or {}),
            filelist=list(data.get("filelist") or []),
            regress=dict(data.get("regress") or {}),
        )

    def apply_update(self, patch: Dict[str, Any]) -> None:
        """Merge a partial client update into this config in place."""
        for key in ("simulator", "name"):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        if isinstance(patch.get("sim_params"), dict):
            self.sim_params.update(patch["sim_params"])
        if isinstance(patch.get("filelist"), (list, tuple)):
            self.filelist = list(patch["filelist"])
        if isinstance(patch.get("regress"), dict):
            self.regress.update(patch["regress"])
