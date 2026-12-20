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
"""Tool Adapter base contracts (Strategy + Factory + Port&Adapter).

Defines the frozen interfaces for every adapter kind. Concrete tools subclass
these and self-register into REGISTRY. See docs/INTERFACES.md §2.
"""
from __future__ import annotations

import inspect
import logging
import os
import shlex
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Union


class ToolKind(str, Enum):
    EDITOR = "editor"
    SIMULATOR = "simulator"
    WAVEFORM = "waveform"
    LINTER = "linter"
    FORMATTER = "formatter"


@dataclass
class ToolResult:
    """Uniform result envelope for every adapter call."""

    ok: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    # structured payload (parsed diagnostics / waveform url / formatted text ...)
    data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    @classmethod
    def success(cls, **kw) -> "ToolResult":
        return cls(ok=True, **kw)

    @classmethod
    def failure(cls, error: str, **kw) -> "ToolResult":
        return cls(ok=False, error=error, **kw)


# --- build-log plumbing --------------------------------------------------
# A ToolResult used to carry only the *outcome* (ok + parsed diagnostics), so
# the IDE console could say no more than "compile: success" -- the actual
# toolchain transcript (the command line that ran, its stdout/stderr, exit
# code, wall time) was thrown away inside the adapter. Every adapter that
# shells out now records a "stage" per subprocess into ``ToolResult.data
# ["stages"]``; the web console replays those lines verbatim. Keeping this
# in the shared base means every backend logs in the same shape.

def format_command(cmd: Union[str, Sequence[Any]]) -> str:
    """Render an argv list as a copy-pasteable shell/cmd command string."""
    if isinstance(cmd, str):
        return cmd
    parts = [str(c) for c in cmd]
    if os.name == "nt":
        return subprocess.list2cmdline(parts)
    return " ".join(shlex.quote(p) for p in parts)


def stage_log(
    name: str,
    cmd: Union[str, Sequence[Any]],
    stdout: str = "",
    stderr: str = "",
    exit_code: int = 0,
    started: Optional[float] = None,
    cwd: str = "",
    note: str = "",
) -> Dict[str, Any]:
    """Build one execution-stage record for the IDE build console.

    ``started`` is a ``time.time()`` stamp taken right before the subprocess
    launch; when omitted the duration is reported as 0 rather than guessed.
    ``note`` carries a human explanation for stages that never produced
    output (timeout, binary missing, ...).
    """
    return {
        "name": name,
        "command": format_command(cmd),
        "cwd": cwd or "",
        "exit_code": int(exit_code),
        "duration_ms": int(max(0.0, time.time() - started) * 1000) if started else 0,
        "stdout": stdout or "",
        "stderr": stderr or "",
        "note": note or "",
    }


def merge_stages(*results: Optional["ToolResult"]) -> List[Dict[str, Any]]:
    """Concatenate the ``stages`` of several ToolResults in call order."""
    out: List[Dict[str, Any]] = []
    for res in results:
        if res is None:
            continue
        for st in ((res.data or {}).get("stages") or []):
            out.append(st)
    return out


class ToolAdapter(ABC):
    """Base contract for every external-tool adapter."""

    kind: ToolKind  # set by subclass
    name: str  # stable id, e.g. "verilator"
    display_name: str  # human label

    @abstractmethod
    def is_available(self) -> bool:
        """True if the backing binary is installed and runnable."""

    def run(self, *args, **kwargs) -> ToolResult:
        """Execute the tool.

        Subclasses narrow the signature via wrapper methods (``compile`` /
        ``simulate`` / ``open`` / ...) rather than overriding ``run`` directly,
        so this default simply documents the intended seam.
        """
        raise NotImplementedError(
            "concrete adapters expose wrapper methods (compile/simulate/open/...)"
        )


class AdapterRegistry:
    """Factory + registry (Strategy pattern). Resolves name -> adapter instance."""

    def __init__(self) -> None:
        self._registry: Dict[ToolKind, Dict[str, type]] = {}

    def register(self, kind: ToolKind, name: str, cls: type) -> None:
        self._registry.setdefault(kind, {})[name] = cls

    def create(self, kind: ToolKind, name: str, **cfg) -> ToolAdapter:
        try:
            cls = self._registry[kind][name]
        except KeyError:
            raise KeyError(f"No adapter registered for {kind.value}={name!r}")
        return cls(**self._accepted_cfg(cls, kind, name, cfg))

    @staticmethod
    def _accepted_cfg(cls: type, kind: ToolKind, name: str,
                      cfg: Dict[str, Any]) -> Dict[str, Any]:
        """Keep only the config keys this adapter's constructor accepts.

        ``tools.toml`` is one file shared by every adapter kind, and some keys
        are injected generically -- the binary provisioner adds ``path`` to
        whatever is active, the ``[uvm].home`` fan-out adds ``uvm_home``. A
        built-in adapter that legitimately takes neither (the ``normal`` editor
        wraps no binary) would then die with ``TypeError`` and, because
        ``register_adapters`` walks every kind, take the *whole* tool set down
        with it -- one irrelevant key disabling the simulator.

        Adapters must therefore be insulated from keys meant for someone else:
        unsupported keys are dropped, not fatal. Adapters that declare
        ``**kwargs`` opt out and receive everything.
        """
        if not cfg:
            return cfg
        try:
            params = inspect.signature(cls).parameters
        except (TypeError, ValueError):  # pragma: no cover - exotic callables
            return cfg
        if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return cfg
        accepted = {k: v for k, v in cfg.items() if k in params}
        dropped = sorted(set(cfg) - set(accepted))
        if dropped:
            logging.getLogger(__name__).debug(
                "%s adapter %r ignores unsupported config key(s): %s",
                kind.value, name, ", ".join(dropped),
            )
        return accepted

    def names(self, kind: ToolKind) -> List[str]:
        return list(self._registry.get(kind, {}).keys())


# Shared global registry — adapters self-register on import.
REGISTRY = AdapterRegistry()


# --- Per-kind abstract contracts (frozen method signatures) ---------------
class SimulatorAdapter(ToolAdapter):
    kind = ToolKind.SIMULATOR

    @abstractmethod
    def compile(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        """Compile SV sources; emits executable artifact or error diagnostics."""

    @abstractmethod
    def simulate(self, artifact: str, opts: Dict[str, str]) -> ToolResult:
        """Run the compiled artifact; may produce VCD/FST waveform."""


class WaveformAdapter(ToolAdapter):
    kind = ToolKind.WAVEFORM

    @abstractmethod
    def open(self, path: str) -> str:
        """Return a viewable URL / launch the viewer for a .vcd/.fst file."""


class LinterAdapter(ToolAdapter):
    kind = ToolKind.LINTER

    @abstractmethod
    def lint(self, files: List[str], opts: Dict[str, str]) -> ToolResult:
        """Return diagnostics (severity/message/location) in data['diagnostics']."""


class FormatterAdapter(ToolAdapter):
    kind = ToolKind.FORMATTER

    @abstractmethod
    def format(self, text: str, opts: Dict[str, str]) -> ToolResult:
        """Return formatted source in data['formatted']."""
