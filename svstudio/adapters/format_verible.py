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
"""Verible Verilog formatter adapter.

Backend: ``verible-verilog-format`` (Apache-2.0). SystemVerilogStudio invokes it as a
separate subprocess -- never statically linked -- so the GPL/LGPL licensing of
other EDA tools is never a concern for the formatter path (Verible itself is
permissively licensed).

The adapter writes the incoming source to a scratch ``.sv`` file, asks Verible
to format in place, then reads the result back. Formatters rarely emit
diagnostics, but if Verible complains we surface them through the shared
diagnostic shape rather than silently dropping the text.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List

from .base import FormatterAdapter, ToolKind, ToolResult, REGISTRY


# Verible diagnostic lines look like:  <file>:<line>:<col>: <msg>
_DIAG_RE = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<msg>.*)$"
)


class VeribleFormatterAdapter(FormatterAdapter):
    kind = ToolKind.FORMATTER
    name = "verible"
    display_name = "Verible Formatter"

    def __init__(self, path: str = "verible-verilog-format", **kwargs):
        self.path = path
        self._extra = kwargs

    def is_available(self) -> bool:
        return shutil.which(self.path) is not None

    def format(self, text: str, opts: Dict[str, str]) -> ToolResult:
        if not self.is_available():
            return ToolResult.failure(
                f"{self.display_name} not available ({self.path} not on PATH)"
            )
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src.sv")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(text)
            cmd = [self.path, "--inplace", src]
            indent = opts.get("indent")
            if indent:
                cmd += ["--indentation_spaces", str(indent)]
            try:
                proc = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=120
                )
            except subprocess.TimeoutExpired:
                return ToolResult.failure("verible format timed out")
            except FileNotFoundError:
                return ToolResult.failure("verible-verilog-format not found")
            try:
                with open(src, "r", encoding="utf-8") as fh:
                    formatted = fh.read()
            except OSError as e:
                return ToolResult.failure(
                    f"cannot read formatted output: {e}"
                )
        diagnostics = self._parse(proc.stderr)
        if proc.returncode != 0 and diagnostics:
            return ToolResult.failure(
                "verible reported formatting errors",
                data={"diagnostics": diagnostics},
            )
        return ToolResult.success(
            data={"formatted": formatted, "changed": formatted != text}
        )

    def _parse(self, stderr: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for line in stderr.splitlines():
            m = _DIAG_RE.match(line)
            if not m:
                continue
            out.append(
                {
                    "severity": "error",
                    "file": m.group("file"),
                    "line": int(m.group("line")),
                    "column": int(m.group("col")) if m.group("col") else 0,
                    "message": m.group("msg"),
                }
            )
        return out


REGISTRY.register(ToolKind.FORMATTER, "verible", VeribleFormatterAdapter)
