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
"""StudioKernel — 稳定组合根（IDE 与云端共用的内核）。

``StudioKernel`` 是「架构接口」的实体化：它只依赖 ``svstudio.ports`` 里的冻结
端口，把 ProjectPort / LanguageServicePort / RefactoringPort / AdapterRegistry /
ExtensionContext / SyncTransport / CollaborationSessionPort / EventBus 组装起来。
IDE 的 ``StudioApp`` 在其上叠加 HTTP/webapp 层；云端网关可直接复用同一内核——
这正是"可被别的工具复用 + 云端协同就绪 + 高内聚"的落点。

设计铁律（呼应架构总纲）：
* 组合根只依赖端口，不依赖任何引擎 / 适配器内部 → 换实现零改动。
* 缺失能力优雅降级：工具 / 扩展 / 协同缺失不崩，IDE 照常跑。
* 内核本身无 I/O 绑定，可在进程内、线程、或云端 worker 中同等运行。
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from .adapters.base import REGISTRY
from .core import SemanticCore
from .extensions.context import IDEExtensionContext
from .ports.collaboration import (
    CollaborationSessionPort,
    LocalCollaborationSession,
)
from .ports.eventbus import EventBus, InProcessEventBus
from .ports.language import LanguageServicePort, TreeSitterLanguageService
from .ports.project import FileSystemProject, ProjectPort
from .ports.refactoring import EngineRefactoringAdapter, RefactoringPort
from .sync.base import SyncTransport
from .sync.local import LocalTransport


class CapabilityRegistry:
    """能力注册表：记录当前内核激活了哪些能力（端口实现）。

    这是「可插拔 / 可被别的工具发现」的集中点——其它工具 / 云端只需查这张表即可
    知道本实例能做什么，而不必 import 任何具体实现。
    """

    def __init__(self) -> None:
        self._caps: Dict[str, Any] = {}

    def register(self, name: str, impl: Any) -> None:
        self._caps[name] = impl

    def get(self, name: str) -> Optional[Any]:
        return self._caps.get(name)

    def has(self, name: str) -> bool:
        return name in self._caps

    def snapshot(self) -> Dict[str, str]:
        return {k: type(v).__name__ for k, v in self._caps.items()}


class StudioKernel:
    """Composition root shared by the IDE shell and the cloud gateway."""

    def __init__(
        self,
        root: Optional[str] = None,
        project: Optional[ProjectPort] = None,
        language: Optional[LanguageServicePort] = None,
        refactoring: Optional[RefactoringPort] = None,
        sync: Optional[SyncTransport] = None,
        collaboration: Optional[CollaborationSessionPort] = None,
        bus: Optional[EventBus] = None,
        tools_toml: Optional[str] = None,
    ) -> None:
        self.project = project or FileSystemProject()
        if root and isinstance(self.project, FileSystemProject):
            self.project.open(root)
        self.language = language or TreeSitterLanguageService()
        self.refactoring = refactoring or EngineRefactoringAdapter()
        self.sync = sync or LocalTransport()
        self.bus = bus or InProcessEventBus()
        self.collaboration = collaboration or LocalCollaborationSession(
            transport=self.sync, bus=self.bus
        )
        self.registry = REGISTRY
        self.tools_toml = tools_toml
        self.ext_ctx: Optional[IDEExtensionContext] = None
        self.extensions: List[Any] = []
        self.caps = CapabilityRegistry()
        self._wire_capabilities()

    def _wire_capabilities(self) -> None:
        self.caps.register("project", self.project)
        self.caps.register("language", self.language)
        self.caps.register("refactoring", self.refactoring)
        self.caps.register("sync", self.sync)
        self.caps.register("bus", self.bus)
        self.caps.register("collaboration", self.collaboration)

    # --- extensions (pluggable features) -----------------------------------
    def load_extensions(self, extensions: Optional[List[Any]] = None) -> "StudioKernel":
        """Activate the refactoring extension + any caller-supplied ones."""
        core = getattr(self.refactoring, "_core", None)
        if not isinstance(core, SemanticCore):
            core = SemanticCore(backend="auto")
        self.ext_ctx = IDEExtensionContext(core=core)
        self.extensions = []

        builtins: List[Any] = []
        try:
            from .extensions.refactor import RefactorExtension

            builtins.append(RefactorExtension())
        except Exception:
            pass

        for ext in builtins + list(extensions or []):
            try:
                ext.activate(self.ext_ctx)
            except Exception:
                # a broken extension must not take down the kernel
                continue
            self.extensions.append(ext)
        return self

    # --- introspection -----------------------------------------------------
    def status(self) -> Dict[str, Any]:
        return {
            "root": getattr(self.project, "_root", None),
            "capabilities": self.caps.snapshot(),
            "sync": type(self.sync).__name__,
            "collaboration": type(self.collaboration).__name__,
            "extensions": [getattr(e, "id", repr(e)) for e in self.extensions],
            "tools_registered": {
                k.value: self.registry.names(k) for k in self.registry._registry
            },
        }

    def shutdown(self) -> None:
        try:
            self.collaboration.close()
        except Exception:
            pass
        # EventBus.stop() is an async coroutine (cloud buses). Await it safely
        # even though the kernel runs synchronously (no running loop here).
        try:
            res = self.bus.stop()
            if asyncio.iscoroutine(res):
                asyncio.run(res)
        except Exception:
            pass
