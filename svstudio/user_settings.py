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
"""Global IDE preferences persisted to a user-level JSON file.

``ProjectConfig`` owns *per-project* settings (``.svproject.json``: active
simulator, filelist, regress params). This module owns *global* IDE
preferences that must survive across projects and restarts: editor theme,
font size, whether Vim keybindings default on, and the global default
simulator.

Storage is resolved without third-party dependencies::

    Windows : %APPDATA%/svstudio/settings.json
    macOS   : ~/Library/Application Support/svstudio/settings.json
    Linux   : $XDG_CONFIG_HOME/svstudio/settings.json (fallback ~/.config/...)

The frontend reads/writes this through ``GET/POST /api/settings``; the
desktop/CLI surfaces can load it directly via :meth:`UserSettings.load`.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from typing import Any, Dict


def config_dir() -> str:
    """Return the platform-appropriate directory for global IDE settings."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "svstudio")
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return os.path.join(xdg, "svstudio")
    return os.path.join(os.path.expanduser("~"), ".config", "svstudio")


@dataclass
class UserSettings:
    version: str = "0.1.0"
    # Monaco editor theme id (e.g. "vs-dark", "vs", "hc-black", "hc-light").
    theme: str = "vs-dark"
    # Editor font size in px.
    font_size: int = 13
    # Whether Vim keybindings should be enabled by default on editor open.
    vim_default_on: bool = False
    # Global default simulator adapter id ("" -> per-project / auto-pick).
    default_simulator: str = ""
    # UI language: en (default) | de | zh.
    language: str = "en"

    SUPPORTED_LANGUAGES = ("en", "de", "zh")

    @staticmethod
    def path_for() -> str:
        return os.path.join(config_dir(), "settings.json")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def save(self) -> str:
        os.makedirs(config_dir(), exist_ok=True)
        path = self.path_for()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2, ensure_ascii=False)
        return path

    @classmethod
    def load(cls) -> "UserSettings":
        path = cls.path_for()
        if not os.path.isfile(path):
            return cls()
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return cls()
        lang = str(data.get("language", "en") or "en").lower()
        if lang not in cls.SUPPORTED_LANGUAGES:
            lang = "en"
        return cls(
            version=data.get("version", "0.1.0"),
            theme=data.get("theme", "vs-dark"),
            font_size=int(data.get("font_size", 13)),
            vim_default_on=bool(data.get("vim_default_on", False)),
            default_simulator=data.get("default_simulator", ""),
            language=lang,
        )

    def apply_update(self, patch: Dict[str, Any]) -> None:
        """Merge a partial client update into this settings object in place."""
        for key in ("theme", "default_simulator"):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        if patch.get("language") is not None:
            lang = str(patch["language"]).strip().lower()
            if lang in self.SUPPORTED_LANGUAGES:
                self.language = lang
        if patch.get("font_size") is not None:
            try:
                self.font_size = int(patch["font_size"])
            except (TypeError, ValueError):
                pass
        if patch.get("vim_default_on") is not None:
            self.vim_default_on = bool(patch["vim_default_on"])
