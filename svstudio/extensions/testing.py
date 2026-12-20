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
"""In-memory ExtensionContext — lets extensions be developed/tested WITHOUT
the IDE running (consumer-first development, ROADMAP §3.4).

This is the Mock/Fake strategy: an extension team can build and run their
feature against this stub while the IDE platform team builds the real
`ExtensionContext`, then both meet at the contract test.
"""
from __future__ import annotations

from typing import Any, Dict

from .api import Command, ExtensionContext, Route, ViewContribution
from ..core import SemanticCore


class StubExtensionContext(ExtensionContext):
    def __init__(self, core: SemanticCore | None = None):
        self._commands: Dict[str, Command] = {}
        self._views: Dict[str, ViewContribution] = {}
        self._routes: Dict[str, Route] = {}
        self._core = core or SemanticCore()
        self._settings: Dict[str, Any] = {}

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

    @property
    def commands(self) -> Dict[str, Command]:
        return self._commands

    @property
    def views(self) -> Dict[str, ViewContribution]:
        return self._views

    @property
    def routes(self) -> Dict[str, Route]:
        return self._routes
