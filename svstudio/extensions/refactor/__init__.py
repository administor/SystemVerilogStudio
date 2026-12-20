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
"""Smart Refactor — the FIRST first-party extension (proves pluginization).

It depends only on the Core Facade (port), never on engine internals, so the
refactoring engine can evolve or be rewritten without touching this extension.
Disabled -> its commands/views vanish with no residue.

See docs/INTERFACES.md §3 and manifest.json.
"""
from __future__ import annotations

from typing import Optional

from ..api import Command, Extension, ExtensionContext
from ..testing import StubExtensionContext  # available for tests without the IDE


MANIFEST = {
    "id": "svstudio.refactor",
    "name": "Smart Refactor",
    "version": "0.1.0",
    "engines": {"core": ">=0.1.0"},
    "activationEvents": ["onCommand:svstudio.refactor.rename"],
    "contributes": {
        "commands": [
            {"id": "svstudio.refactor.rename", "title": "Smart Refactor: Rename"},
            {"id": "svstudio.refactor.extract", "title": "Smart Refactor: Extract"},
        ],
        "views": [{"id": "svstudio.refactor.preview", "title": "Refactor Preview"}],
    },
}


class RefactorExtension(Extension):
    id = MANIFEST["id"]
    version = MANIFEST["version"]

    def __init__(self) -> None:
        self._ctx: Optional[ExtensionContext] = None

    def activate(self, ctx: ExtensionContext) -> None:
        self._ctx = ctx
        ctx.register_command(Command(
            id="svstudio.refactor.rename",
            title="Smart Refactor: Rename",
            run=self._rename,
        ))
        ctx.register_command(Command(
            id="svstudio.refactor.extract",
            title="Smart Refactor: Extract",
            run=self._extract,
        ))
        # view registration omitted in skeleton; factory returns preview payload

    def deactivate(self) -> None:
        self._ctx = None

    # --- command handlers (delegate to the Core Facade port) -------------
    def _rename(self, *args, **kwargs):
        # Rename is a FEATURE that consumes the SemanticCore facade.
        return self._ctx.get_core().rename(*args, **kwargs)

    def _extract(self, *args, **kwargs):
        return self._ctx.get_core().extract_variable(*args, **kwargs)


def activate(ctx: ExtensionContext) -> None:
    """Entry point used by the extension loader."""
    RefactorExtension().activate(ctx)


# Allow running without the full IDE for quick contract checks.
if __name__ == "__main__":
    ext = RefactorExtension()
    ext.activate(StubExtensionContext())
    print("Smart Refactor extension activated; commands:",
          list(ext._ctx.commands.keys()))
