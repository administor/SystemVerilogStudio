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
"""svstudio.ports — 架构的「单一稳定接口面」（Single Frozen Surface）。

本模块是 SystemVerilogStudio 全部**接口端口（Port）**的**权威导入点**。IDE、CLI、GUI、
云端网关、以及任何第三方工具都只从这里 import 接口，绝不依赖具体实现。这把
"接口稳定 / 高内聚低耦合 / 可演进 / 可被别的工具复用 / 云端协同就绪"这五条约束
收敛到一个文件边界上：

* 既有端口在此**重新导出**（不重复定义）：ToolAdapter 家族、EditorAdapter、
  Extension/ExtensionContext、SyncTransport/DocumentOperation。
* 既有端口在此**定义权威副本**：EventBus（Protocol）。
* 新增端口在此定义：ProjectPort、LanguageServicePort、RefactoringPort、
  CollaborationSessionPort（+ UserPresence）。

依赖方向（铁律）：**ports 是叶子，绝不依赖 kernel / ide / cloud / cli 任何上层**。
组合根 ``StudioKernel`` / ``CapabilityRegistry`` 属于"实现装配"层，住在
``svstudio.kernel``，由 ports 的上层（IDE / 云端 / 套件门面）导入。这样 ports
永远可以被任意工具安全 import，而不会触发 kernel 的导入链，避免循环依赖。
"""

from __future__ import annotations

# --- 重新导出既有冻结端口（单一真相源，禁止在别处另起定义） -----------------
from ..adapters.base import (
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
from ..adapters.editor import (
    EditorAdapter,
    EditorMode,
    NormalEditorAdapter,
    VimEditorAdapter,
)
from ..extensions.api import (
    Extension,
    ExtensionContext,
    Command,
    ViewContribution,
)
from ..sync.base import DocumentOperation, OpType, SyncTransport

# --- 本模块定义的新端口（含既有 EventBus 权威副本） -------------------------
from .eventbus import EventBus, InProcessEventBus
from .project import ProjectPort, FileSystemProject
from .language import LanguageServicePort, TreeSitterLanguageService
from .refactoring import RefactoringPort, EngineRefactoringAdapter
from .collaboration import (
    UserPresence,
    CollaborationSessionPort,
    LocalCollaborationSession,
    WebSocketCollaborationSession,
)

# 注意：组合根 StudioKernel / CapabilityRegistry 不在此重新导出（见模块文档）。
# 上层从 ``svstudio.kernel`` 导入它们，保持本模块为无环的纯接口叶子。

__all__ = [
    # adapters
    "ToolAdapter", "ToolKind", "ToolResult", "AdapterRegistry", "REGISTRY",
    "SimulatorAdapter", "WaveformAdapter", "LinterAdapter", "FormatterAdapter",
    "EditorAdapter", "EditorMode", "NormalEditorAdapter", "VimEditorAdapter",
    # extensions
    "Extension", "ExtensionContext", "Command", "ViewContribution",
    # sync
    "DocumentOperation", "OpType", "SyncTransport",
    # event bus
    "EventBus", "InProcessEventBus",
    # new ports
    "ProjectPort", "FileSystemProject",
    "LanguageServicePort", "TreeSitterLanguageService",
    "RefactoringPort", "EngineRefactoringAdapter",
    "UserPresence", "CollaborationSessionPort",
    "LocalCollaborationSession", "WebSocketCollaborationSession",
]
