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
"""svstudio - scalable SystemVerilog refactoring engine."""

__version__ = "0.1.0"

from .engine import SVEngine, Target, RenameKind
from .symbols import SymbolKind, Location, Symbol
from .app import StudioApp

__all__ = [
    "SVEngine",
    "Target",
    "RenameKind",
    "SymbolKind",
    "Location",
    "Symbol",
    "StudioApp",
]
