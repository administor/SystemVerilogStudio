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
"""AI Chat -- first-party extension (proves AI features are PLUGGABLE, not
hardcoded into the IDE trunk, per docs/INTERFACES.md and the architecture brief).

This extension depends ONLY on the frozen ``ExtensionContext`` contract. It
registers:
  * a command  ``svstudio.aichat.open``  ("AI Chat: Open")
  * a view     ``svstudio.aichat.panel`` ("AI Chat") whose factory returns a
    serializable payload the IDE shell renders.

The actual LLM backend is intentionally OUT OF SCOPE here (no network in this
sandbox). The extension *shell* is the deliverable: it demonstrates that AI
capability is a feature that contributes a command + a view through the
extension port, exactly like Smart Refactor, with zero coupling to engine
internals. Swapping in a real model is a one-line change inside
``_chat_payload`` and touches nothing in the trunk.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from ..api import Command, Extension, ExtensionContext, Route, ViewContribution
from ..testing import StubExtensionContext  # for tests / headless dev
from .backend import chat as _chat_backend


VIEW_ID = "svstudio.aichat.panel"
COMMAND_ID = "svstudio.aichat.open"

MANIFEST = {
    "id": "svstudio.aichat",
    "name": "AI Chat",
    "version": "0.1.0",
    "engines": {"core": ">=0.1.0"},
    "activationEvents": ["onCommand:svstudio.aichat.open"],
    "contributes": {
        "commands": [{"id": COMMAND_ID, "title": "AI Chat: Open"}],
        "views": [{"id": VIEW_ID, "title": "AI Chat"}],
    },
}


def _chat_payload(ctx: ExtensionContext) -> Dict[str, Any]:
    """Build the serializable view payload.

    Kept tiny + offline: the IDE shell renders whatever dict this returns. A
    real deployment replaces ``seeds``/``note`` with a live model call (via
    ``ctx.get_core()`` or an injected client) -- without changing the contract
    the shell depends on.
    """
    return {
        "title": "AI Chat",
        "subtitle": "问答 · 代码解释 · 重构建议",
        "placeholder": "输入你的问题…（离线模式：未连接模型后端）",
        "offline": True,
        "note": (
            "扩展通过 ExtensionContext 接入，未硬编码进 IDE 主干。"
            "接入真实模型后端时只需替换 _chat_payload，不动 trunk。"
        ),
        "seeds": [
            {
                "role": "assistant",
                "text": (
                    "我是 SystemVerilogStudio 的 AI 助手（离线桩）。可以帮你解释 "
                    "SystemVerilog 代码、给出重构建议、回答 HDL 相关问题。"
                ),
            }
        ],
    }


class AIChatExtension(Extension):
    id = MANIFEST["id"]
    version = MANIFEST["version"]

    def __init__(self) -> None:
        self._ctx: Optional[ExtensionContext] = None

    def activate(self, ctx: ExtensionContext) -> None:
        self._ctx = ctx
        ctx.register_command(
            Command(id=COMMAND_ID, title="AI Chat: Open", run=self._open)
        )
        ctx.register_view(
            ViewContribution(
                id=VIEW_ID, title="AI Chat", factory=_chat_payload
            )
        )
        # The chat HTTP endpoint is owned by this extension (not the trunk):
        # the web backend dispatches POST /api/chat to this handler via the
        # frozen register_route port (INTERFACES.md §3). Removing/swapping the
        # extension removes the endpoint with no residue in the IDE trunk.
        ctx.register_route(
            Route(
                method="POST",
                path="/api/chat",
                handler=self._chat_route,
            )
        )

    def deactivate(self) -> None:
        self._ctx = None

    def _open(self, *args, **kwargs):
        # The IDE shell owns the UI; this command just signals "open the panel".
        return {"open": VIEW_ID}

    def _chat_route(self, ctx: ExtensionContext, data: Dict[str, Any]) -> Dict[str, Any]:
        """Handler for ``POST /api/chat`` -- reached through the route port.

        ``data`` is the parsed JSON body sent by the frontend (``messages`` and
        ``message`` are both accepted, matching the legacy contract).
        """
        messages = (data or {}).get("messages") or []
        message = (data or {}).get("message")
        return _chat_backend(messages=messages, message=message)


def activate(ctx: ExtensionContext) -> None:
    """Entry point used by the extension loader."""
    AIChatExtension().activate(ctx)


if __name__ == "__main__":
    ext = AIChatExtension()
    ext.activate(StubExtensionContext())
    print("AI Chat extension activated; commands:", list(ext._ctx.commands.keys()))
    print("views:", list(ext._ctx.views.keys()))
