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
"""IDE platform ExtensionContext — the real implementation of the extension
contract (svstudio.extensions.api.ExtensionContext).

This is the concrete context the running IDE hands to every extension. It is
deliberately small and dependency-light: an extension talks ONLY to this
context, never to engine internals, so the engine can evolve freely (ROADMAP
§3.3 / §8, INTERFACES.md §3). The first-party ``RefactorExtension`` and any
third-party extension activate against this same object.

The reference fake (``StubExtensionContext`` in ``.testing``) exists for
extension teams to develop against without the IDE running; this class is the
production counterpart. Both satisfy the identical frozen ``ExtensionContext``
interface, which is exactly what the contract test pins down.
"""

from __future__ import annotations

from typing import Any, Dict

from .api import Command, ExtensionContext, Route, ViewContribution
from ..core import SemanticCore


class IDEExtensionContext(ExtensionContext):
    """Production ExtensionContext for the running SystemVerilogStudio IDE."""

    def __init__(self, core: SemanticCore | None = None) -> None:
        # The Core Facade (SemanticCore) is the single port extensions use to
        # reach language intelligence. Holding it here (not the raw engine) is
        # what keeps the engine substitutable (Python -> Rust, treesitter ->
        # slang, ...). Refactoring is a feature that consumes this core.
        self._core = core or SemanticCore(backend="auto")
        self._commands: Dict[str, Command] = {}
        self._views: Dict[str, ViewContribution] = {}
        self._routes: Dict[str, Route] = {}
        self._settings: Dict[str, Any] = {}

    # --- ExtensionContext contract --------------------------------------
    def register_command(self, command: Command) -> None:
        self._commands[command.id] = command

    def register_view(self, view: ViewContribution) -> None:
        self._views[view.id] = view

    def register_route(self, route: Route) -> None:
        self._routes[(route.method.upper(), route.path)] = route

    def get_route(self, method: str, path: str) -> Optional[Route]:
        return self._routes.get((method.upper(), path))

    def get_core(self) -> SemanticCore:
        return self._core

    def settings(self, key: str, default: Any = None) -> Any:
        return self._settings.get(key, default)

    # --- Platform introspection (used by the IDE shell / command bus) --
    @property
    def commands(self) -> Dict[str, Command]:
        return dict(self._commands)

    @property
    def views(self) -> Dict[str, ViewContribution]:
        return dict(self._views)

    @property
    def routes(self) -> Dict[str, Route]:
        return dict(self._routes)

    def set_setting(self, key: str, value: Any) -> None:
        self._settings[key] = value
