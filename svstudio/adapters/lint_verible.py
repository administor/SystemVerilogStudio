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
"""Verible lint adapter (Apache-2.0).

Verible is invoked ONLY as an independent subprocess -- never linked or
inlined (ROADMAP §6.3). ``verible-verilog-lint <files>`` emits diagnostics to
stderr. Verible is not bundled with SVStudio; this adapter degrades gracefully
(``is_available`` -> False) when the binary is absent, so the IDE falls back to
another registered linter (e.g. iverilog) via the suite's first-available rule.

Verible diagnostic lines look like::

    path/to/file.sv:12:3: error: syntax error, unexpected ...
    path/to/file.sv:5: Use of undeclared identifier ...

The path may itself contain colons (Windows drive letters), so we match the
LAST ``<line>:`` as the line anchor.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any, Dict, List

from .base import LinterAdapter, ToolKind, ToolResult, REGISTRY

_DIAG_RE = re.compile(
    r"^(?P<file>.+):(?P<line>\d+):(?:(?P<col>\d+):)?\s*"
    r"(?:(?P<sev>error|warning|info|fatal)[-:]?\s*)?(?P<msg>.*)$"
)
_SEV_MAP = {
    "error": "error",
    "warning": "warning",
    "info": "info",
    "fatal": "error",
}


class VeribleLinterAdapter(LinterAdapter):
    name = "verible"
    display_name = "Verible"

    def __init__(self, path: str = "verible-verilog-lint") -> None:
        self.path = path

    def is_available(self) -> bool:
        return shutil.which(self.path) is not None or os.path.isfile(self.path)

    def lint(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        if not files:
            return ToolResult.failure("no source files to lint")
        cmd = [self.path, "--format=tty"] + list(files)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return ToolResult.failure("verible lint timed out")
        except FileNotFoundError:
            return ToolResult.failure("verible binary not found")
        diags = self._parse(proc.stderr)
        ok = proc.returncode == 0 and not any(
            d["severity"] == "error" for d in diags
        )
        return ToolResult(
            ok=ok,
            stdout=proc.stdout,
            stderr=proc.stderr,
            exit_code=proc.returncode,
            data={"diagnostics": diags},
            error=None if ok else "lint found issues",
        )

    def _parse(self, stderr: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for line in stderr.splitlines():
            m = _DIAG_RE.match(line)
            if not m:
                continue
            sev = m.group("sev")
            sev = _SEV_MAP.get(sev.lower(), "error") if sev else "error"
            try:
                line_no = int(m.group("line"))
            except (TypeError, ValueError):
                continue
            out.append(
                {
                    "severity": sev,
                    "file": m.group("file"),
                    "line": line_no,
                    "column": int(m.group("col")) if m.group("col") else 0,
                    "message": (m.group("msg") or "").strip(),
                }
            )
        return out


REGISTRY.register(ToolKind.LINTER, "verible", VeribleLinterAdapter)
