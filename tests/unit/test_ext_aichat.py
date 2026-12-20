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
"""AI Chat extension contract test (pluggable feature, no IDE running).

Proves the extension depends ONLY on the frozen ExtensionContext contract
(VS Code-style: registerCommand / registerView). It must not import engine
internals. The StubExtensionContext lets us activate it headless.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.extensions.aichat import AIChatExtension, VIEW_ID, COMMAND_ID
from svstudio.extensions.testing import StubExtensionContext


def test_activate_registers_command_and_view():
    ext = AIChatExtension()
    ctx = StubExtensionContext()
    ext.activate(ctx)
    assert COMMAND_ID in ctx.commands
    assert VIEW_ID in ctx.views
    ext.deactivate()
    assert ext._ctx is None


def test_view_payload_is_serializable_dict():
    ext = AIChatExtension()
    ctx = StubExtensionContext()
    ext.activate(ctx)
    payload = ctx.views[VIEW_ID].factory(ctx)
    # The IDE shell renders whatever dict the extension returns.
    assert isinstance(payload, dict)
    assert payload.get("title") == "AI Chat"
    assert "seeds" in payload
    # No hardcoded LLM wiring: offline stub is explicit.
    assert payload.get("offline") is True


def test_registers_chat_http_route():
    """AI Chat owns its HTTP endpoint via the route-contribution port.

    The trunk must NOT hardcode a chat backend; the webapp dispatches POST
    /api/chat to this extension-registered route (INTERFACES.md §3).
    """
    ext = AIChatExtension()
    ctx = StubExtensionContext()
    ext.activate(ctx)
    route = ctx.get_route("POST", "/api/chat")
    assert route is not None
    # The handler talks to the extension's own backend, not the trunk.
    out = route.handler(ctx, {"message": "解释一下 always_ff"})
    assert isinstance(out, dict)
    assert out.get("online") is False
    assert out.get("text")
