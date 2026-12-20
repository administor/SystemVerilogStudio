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
"""Tool Adapter package (ROADMAP §6 — 解耦核心).

Every external tool (editor kernel, simulator, waveform, linter, formatter) is
wrapped by an adapter conforming to a frozen interface. The IDE depends only on
these interfaces, never on a concrete tool. Replacing/upgrading a tool means
adding one adapter file + a `tools.toml` entry — the IDE trunk is untouched.

License rule (ROADMAP §6.3): GPL/LGPL tools are invoked ONLY as independent
subprocesses; never statically linked or inlined. This keeps the IDE itself
commercially distributable (closed-source) regardless of the tool's license.
"""
from .base import (
    ToolAdapter,
    ToolKind,
    ToolResult,
    AdapterRegistry,
    REGISTRY,
    SimulatorAdapter,
    WaveformAdapter,
    LinterAdapter,
    FormatterAdapter,
)
from .editor import (
    EditorAdapter,
    EditorMode,
    NormalEditorAdapter,
    VimEditorAdapter,
)
from .sim_verilator import VerilatorSimulatorAdapter
from .sim_iverilog import IverilogSimulatorAdapter
from .sim_ivl_uvm import IvlUvmSimulatorAdapter
from .sim_questa import QuestaSimulatorAdapter
from .run_make import MakeRunnerAdapter
from .wave_gtkwave import GtkWaveWaveformAdapter
from .lint_verible import VeribleLinterAdapter
from .lint_verilator import VerilatorLinterAdapter
from .lint_iverilog import IverilogLinterAdapter
from .format_verible import VeribleFormatterAdapter

__all__ = [
    "ToolAdapter", "ToolKind", "ToolResult", "AdapterRegistry", "REGISTRY",
    "SimulatorAdapter", "WaveformAdapter", "LinterAdapter", "FormatterAdapter",
    "EditorAdapter", "EditorMode", "NormalEditorAdapter", "VimEditorAdapter",
    "VerilatorSimulatorAdapter", "IverilogSimulatorAdapter",
    "IvlUvmSimulatorAdapter", "QuestaSimulatorAdapter",
    "MakeRunnerAdapter", "GtkWaveWaveformAdapter",
    "VeribleLinterAdapter", "VerilatorLinterAdapter", "IverilogLinterAdapter",
    "VeribleFormatterAdapter",
]
