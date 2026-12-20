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
"""Icarus Verilog (iverilog) lint adapter (GPL-2.0).

iverilog is invoked ONLY as an independent subprocess -- never linked or
inlined (ROADMAP §6.3). It is a lighter-weight lint surface than Verilator:
``iverilog -g<lang> -Wall -o <nul> <files>`` performs a full compile/elaborate
without emitting an artifact, surfacing syntax/elaboration diagnostics that we
parse into structured ``diagnostics``.

This makes Lint work out-of-the-box in environments where Verilator/Verible are
absent, because iverilog is broadly available. The IDE still prefers Verilator/
Verible when installed (see the suite's first-available rule); iverilog is the
graceful fallback.

Diagnostics look like::

    tb.sv:12: error: syntax error
    counter.sv:5: warning: ...

We parse these into structured ``diagnostics`` so the IDE can jump to the
offending ``file:line``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List

from .base import LinterAdapter, ToolKind, ToolResult, REGISTRY

# iverilog reports diagnostics in two shapes:
#   file:line: error: message        (tagged severity, easy)
#   file:line: syntax error          (severity word trails "syntax")
#   file:line: fatal: ... / unknown ... (hard failures)
# We accept both a leading `error|warning` tag and any line containing
# `syntax error` / `fatal` / `unknown`, so a broken design is never reported
# as a clean lint. The path may itself contain colons (Windows drive letters
# "C:\..."), so we match the LAST "<line>:" -- the file portion is everything
# before it.
_DIAG_RE = re.compile(
    r"^(?P<file>.+):(?P<line>\d+):\s*"
    r"(?:(?P<sev>error|warning|fatal)(?::|\s)\s*)?(?P<msg>.*)$"
)
_SYNTAX_HARD = re.compile(r"\b(syntax error|fatal|unknown)\b", re.IGNORECASE)
_SEV_MAP = {"error": "error", "warning": "warning", "fatal": "error"}


class IverilogLinterAdapter(LinterAdapter):
    name = "iverilog"
    display_name = "Icarus Verilog (lint)"

    def __init__(self, path: str = "iverilog", lang: str = "2012") -> None:
        self.path = path
        self.lang = lang

    def is_available(self) -> bool:
        return shutil.which(self.path) is not None or os.path.isfile(self.path)

    def lint(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        if not files:
            return ToolResult.failure("no source files to lint")
        # We only want the diagnostic pass; write the artifact to a temp file
        # (some iverilog builds dislike "-o nul") and discard it afterwards.
        out = tempfile.mktemp(prefix="svstudio_lint_", suffix=".vvp")
        cmd = [
            self.path,
            f"-g{opts.get('lang', self.lang)}",
            "-Wall",
            "-o",
            out,
        ] + list(files)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return ToolResult.failure("iverilog lint timed out")
        except FileNotFoundError:
            return ToolResult.failure("iverilog binary not found")
        finally:
            try:
                os.remove(out)
            except OSError:
                pass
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
            msg = (m.group("msg") or "").strip()
            if sev:
                sev = _SEV_MAP.get(sev.lower(), "error")
            elif _SYNTAX_HARD.search(msg):
                sev = "error"
            else:
                sev = "warning"
            out.append(
                {
                    "severity": sev,
                    "file": m.group("file"),
                    "line": int(m.group("line")),
                    "column": 0,
                    "message": msg,
                }
            )
        return out


REGISTRY.register(ToolKind.LINTER, "iverilog", IverilogLinterAdapter)
