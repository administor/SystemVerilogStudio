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
import os

from svstudio.extensions.aichat.backend import chat, _offline_reply, _llm_env


def _clear_llm_env():
    for k in ("SVSTUDIO_LLM_URL", "SVSTUDIO_LLM_KEY", "SVSTUDIO_LLM_MODEL",
              "SVREFACTOR_LLM_URL", "SVREFACTOR_LLM_KEY", "SVREFACTOR_LLM_MODEL"):
        os.environ.pop(k, None)


def test_offline_chat_returns_text():
    _clear_llm_env()
    res = chat(message="如何做跨文件重命名？")
    assert res["online"] is False
    assert res["text"]
    # offline degrade should mention it is offline OR the relevant capability
    assert ("离线" in res["text"]) or ("重构" in res["text"])


def test_offline_intent_lint():
    _clear_llm_env()
    res = chat(message="编译报错了怎么办")
    assert res["online"] is False
    assert "离线" in res["text"]


def test_offline_intent_simulate():
    _clear_llm_env()
    res = chat(message="怎么跑仿真看波形")
    assert res["online"] is False
    assert "离线" in res["text"]


def test_messages_shape():
    _clear_llm_env()
    res = chat(messages=[{"role": "user", "content": "解释一下 always_ff"}])
    assert res["online"] is False and res["text"]


def test_llm_env_absent_by_default():
    _clear_llm_env()
    env = _llm_env()
    assert env["url"] is None and env["key"] is None


def test_api_chat_offline_route():
    """POST /api/chat is served by the aichat extension's contributed route.

    The trunk no longer hardcodes a chat backend: the route is dispatched
    through the frozen register_route port (INTERFACES.md §3).
    """
    _clear_llm_env()
    import json
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    from svstudio.webapp import Handler, set_extension_context
    from svstudio.extensions.aichat import AIChatExtension
    from svstudio.extensions.context import IDEExtensionContext

    ctx = IDEExtensionContext()
    AIChatExtension().activate(ctx)
    set_extension_context(ctx)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"

        req = urllib.request.Request(
            base + "/api/chat",
            data=json.dumps({"message": "解释一下 always_ff"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        res = json.loads(urllib.request.urlopen(req).read())
        assert res["online"] is False
        assert res["text"]
    finally:
        set_extension_context(None)
