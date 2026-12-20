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
"""GTKWave waveform viewer adapter (GPL-2.0).

Launches GTKWave as an independent subprocess to view a VCD/FST waveform.
The IDE never embeds or distributes GTKWave — only shells out (ROADMAP §6.3).
On headless/remote setups the launch may be unavailable; ``is_available``
probes the binary so callers can degrade gracefully.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Optional

from .base import WaveformAdapter, ToolKind, ToolResult, REGISTRY


class GtkWaveWaveformAdapter(WaveformAdapter):
    name = "gtkwave"
    display_name = "GTKWave"

    def __init__(self, path: str = "gtkwave") -> None:
        self.path = path

    def is_available(self) -> bool:
        # accept both a PATH-resident name and a bundled absolute path
        return shutil.which(self.path) is not None or os.path.isfile(self.path)

    def open(self, path: str) -> str:
        """Launch GTKWave on ``path``; return a human-readable status string."""
        if not self.is_available():
            return "gtkwave not installed"
        # Detached, non-blocking launch so the IDE keeps running.
        try:
            subprocess.Popen([self.path, path], start_new_session=True)
        except Exception as exc:  # pragma: no cover - environment dependent
            return f"failed to launch gtkwave: {exc}"
        return f"opened {path} in GTKWave"


REGISTRY.register(ToolKind.WAVEFORM, "gtkwave", GtkWaveWaveformAdapter)
