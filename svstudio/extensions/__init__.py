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
"""Extensions package (ROADMAP §8 — 首部功能插件化、可独立发布).

First-party features (smart refactor, metrics, graph, recommend) and third-party
extensions implement the SAME `Extension` contract. The IDE platform provides an
`ExtensionContext` (command bus, view registry, core facade, settings). Features
are decoupled from the platform; disabling an extension removes its commands and
views with no residue — proving the boundary holds.

Reference models: VS Code Extension API (registerCommand / window /
TreeDataProvider / Webview), Theia extension points, Zed WASM host, IntelliJ
extension points.
"""
from .api import (
    Extension,
    ExtensionContext,
    Command,
    ViewContribution,
    Route,
)
from .context import IDEExtensionContext

__all__ = [
    "Extension", "ExtensionContext", "Command", "ViewContribution", "Route",
    "IDEExtensionContext",
]
