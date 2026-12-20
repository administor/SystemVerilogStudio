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
"""Extension API — the frozen contract between the IDE platform and extensions.

See docs/INTERFACES.md §3. An extension depends ONLY on `ExtensionContext`,
never on engine internals; it obtains the refactoring engine through
`ctx.get_core()` which returns the `SemanticCore` Facade (the canonical core). This keeps
the engine free to evolve or be rewritten without touching extensions.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..core import SemanticCore


@dataclass
class Command:
    id: str
    title: str
    run: Callable[..., Any]


@dataclass
class ViewContribution:
    id: str
    title: str
    # factory: (context) -> render payload (dict / html). IDE owns the webview.
    factory: Callable[["ExtensionContext"], Any]


@dataclass
class Route:
    """An HTTP route an extension contributes to the IDE's web backend.

    ``method`` is one of GET / POST / PUT (compared case-insensitively). ``path``
    is the exact route string (e.g. ``"/api/chat"``). ``handler`` is
    ``(ctx, data) -> payload`` where ``data`` is the parsed request body (POST /
    PUT) or the query dict (GET), and ``payload`` is whatever JSON-serializable
    object the IDE sends back.

    This is the *route contribution* port (INTERFACES.md §3): it lets a feature
    such as AI Chat own its HTTP endpoint without the trunk hardcoding a backend
    import. The web handler dispatches to registered routes before falling back
    to the built-in ones, so extensions can plug in -- or even override -- routes.
    """

    method: str
    path: str
    handler: Callable[["ExtensionContext", Any], Any]


class ExtensionContext:
    """Services the IDE platform exposes to an extension."""

    @abstractmethod
    def register_command(self, command: Command) -> None: ...

    @abstractmethod
    def register_view(self, view: ViewContribution) -> None: ...

    @abstractmethod
    def get_core(self) -> SemanticCore: ...

    @abstractmethod
    def settings(self, key: str, default: Any = None) -> Any: ...

    @abstractmethod
    def register_route(self, route: "Route") -> None: ...

    @abstractmethod
    def get_route(self, method: str, path: str) -> Optional["Route"]: ...


class Extension(ABC):
    """Every extension (first-party or third-party) implements this."""

    id: str
    version: str

    @abstractmethod
    def activate(self, ctx: ExtensionContext) -> None: ...

    @abstractmethod
    def deactivate(self) -> None: ...
