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
"""Symbol data model for the SystemVerilog refactoring engine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class SymbolKind(str, Enum):
    MODULE = "module"
    INTERFACE = "interface"
    PACKAGE = "package"
    CLASS = "class"
    PROGRAM = "program"
    PORT = "port"
    SIGNAL = "signal"          # wire / reg / logic / net
    VARIABLE = "variable"      # var / automatic var / function-local
    PARAMETER = "parameter"
    LOCALPARAM = "localparam"
    TYPEDEF = "typedef"
    ENUM_MEMBER = "enum_member"
    STRUCT = "struct"
    ENUM = "enum"
    FUNCTION = "function"
    TASK = "task"
    INSTANCE = "instance"
    MACRO = "macro"
    OTHER = "other"


@dataclass
class Location:
    file: str
    line: int        # 1-based
    col: int         # 1-based (byte column as reported by tree-sitter)
    start_byte: int  # 0-based byte offset
    end_byte: int

    def contains(self, byte: int) -> bool:
        return self.start_byte <= byte < self.end_byte

    def as_range(self) -> "tuple[int, int, int, int]":
        # (start_line, start_col, end_line, end_col) 1-based, for LSP
        return (self.line, self.col, self.line, self.col + (self.end_byte - self.start_byte))


@dataclass
class Symbol:
    name: str
    kind: SymbolKind
    decl: Location
    scope: Optional[str] = None          # enclosing definition name
    scope_file: Optional[str] = None
    references: int = 0
