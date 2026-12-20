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
"""AI Chat backend owned by the AI Chat extension.

Online path: calls an OpenAI-compatible ``/chat/completions`` endpoint when
``SVSTUDIO_LLM_URL`` + ``SVSTUDIO_LLM_KEY`` (or the legacy ``SVREFACTOR_LLM_*``)
are set. Offline path: a deterministic, rule-based assistant that gives
SystemVerilog / RTL-flavoured guidance without any external dependency.

This module lives INSIDE the ``aichat`` extension (not the IDE trunk) so AI
chat is a self-contained, pluggable feature -- the trunk only knows the
extension contributed a ``/api/chat`` route (see INTERFACES.md §3). The
frontend always talks to ``POST /api/chat``; swapping providers is a config
change, not a code change.
"""

from __future__ import annotations

import json
import os
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional

SYSTEM_PROMPT = (
    "你是一名资深 RTL / SystemVerilog 工程师，服务于 SystemVerilogStudio IDE。"
    "用简洁的中文回答，必要时给出可运行的代码片段。聚焦：可综合 RTL 写法、"
    "模块化与接口设计、仿真/波形调试、lint/编译错误定位、重构建议。"
)


def _llm_env() -> Dict[str, Optional[str]]:
    url = os.environ.get("SVSTUDIO_LLM_URL") or os.environ.get("SVREFACTOR_LLM_URL")
    key = os.environ.get("SVSTUDIO_LLM_KEY") or os.environ.get("SVREFACTOR_LLM_KEY")
    model = (
        os.environ.get("SVSTUDIO_LLM_MODEL")
        or os.environ.get("SVREFACTOR_LLM_MODEL")
        or "gpt-4o-mini"
    )
    return {"url": url, "key": key, "model": model}


def _online_chat(url: str, key: str, model: str,
                 messages: List[Dict[str, str]], timeout: int = 30) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages,
        "temperature": 0.3,
    }
    req = urllib.request.Request(
        url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return body["choices"][0]["message"]["content"].strip()


# --- offline rule-based degrade -----------------------------------------
def _offline_reply(user_text: str) -> str:
    t = (user_text or "").lower()
    if any(k in t for k in ("lint", "编译错误", "报错", "error", "语法", "diagnos")):
        return ("离线模式：未连接大模型后端。编译/lint 类问题可先在 IDE 的「问题」面板查看"
                "实时诊断（tree-sitter 语法 + 语义检查），或在 Run 菜单跑 iverilog 编译/仿真获取结构化日志。"
                "接入真实模型（设置 SVSTUDIO_LLM_URL / SVSTUDIO_LLM_KEY）后即可获得自然语言定位建议。")
    if any(k in t for k in ("重构", "refactor", "重命名", "提取", "rename", "extract")):
        return ("离线模式：未连接大模型后端。SystemVerilogStudio 已内置重构能力——Refactor 菜单可做跨文件"
                "重命名、提取变量/模块/端口；另有「智能建议」面板基于规则给出重构模式提示。"
                "接入模型后端可获得更自然的重构说明。")
    if any(k in t for k in ("仿真", "simulat", "波形", "wave", "vcd", "vvp")):
        return ("离线模式：未连接大模型后端。可在 Run 菜单选择 iverilog 编译+仿真（自动生成 VCD），"
                "用波形查看器预览。需要 GTKWave/Surfer 已安装并在 tools.toml 配置。")
    if any(k in t for k in ("解释", "explain", "什么", "怎么", "如何", "why", "how", "说明")):
        return ("离线模式：未连接大模型后端。我可以基于内置规则帮你梳理 RTL 概念与 IDE 用法；"
                "若要深入的设计讨论，请配置 SVSTUDIO_LLM_URL / SVSTUDIO_LLM_KEY 接入大模型。")
    return ("我是 SystemVerilogStudio 的 AI 助手（当前离线模式，未连接大模型后端）。我可以协助：\n"
            "• RTL / SystemVerilog 语法与可综合写法\n"
            "• 重构（重命名 / 提取）、仿真与波形调试\n"
            "• lint / 编译错误定位\n"
            "接入真实模型（设置 SVSTUDIO_LLM_URL + SVSTUDIO_LLM_KEY）后，我将升级为在线对话。")


def chat(messages: Optional[List[Dict[str, str]]] = None,
         message: Optional[str] = None) -> Dict[str, Any]:
    """Return ``{"online": bool, "text": str, "model": str|None}``.

    ``messages`` is a list of ``{"role": "user"|"assistant", "content": ...}``.
    ``message`` is a convenience single-turn string.
    """
    if message:
        messages = [{"role": "user", "content": message}]
    if not messages:
        messages = []
    msgs = [{"role": m.get("role", "user"), "content": m.get("content", "")}
            for m in messages]
    last_user = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")

    env = _llm_env()
    if env["url"] and env["key"]:
        try:
            text = _online_chat(env["url"], env["key"], env["model"], msgs)
            return {"online": True, "text": text, "model": env["model"]}
        except Exception:
            # Degrade gracefully instead of failing the request.
            return {"online": False, "text": _offline_reply(last_user),
                    "model": None, "degraded": True}
    return {"online": False, "text": _offline_reply(last_user), "model": None}
