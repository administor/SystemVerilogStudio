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
"""Vim mode — auto-enable from the persisted ``vim_default_on`` setting.

Follows the anthropomorphic GUI style of ``test_human_flows.py``: a real browser
drives the real IDE. Without Chromium these skip (see conftest ``page`` fixture),
so the suite stays green in browser-less environments while still proving the
frontend wiring wherever a browser is available.
"""

import pytest


def test_vim_default_on_autoenable(page, studio_server):
    """With ``vim_default_on`` saved true, opening a file auto-engages Vim mode.

    This is the regression guard for the previously-dead settings switch: the
    "默认开启 Vim 模式" checkbox saved the preference, but nothing read it on
    startup. ``applyVimFromSettings()`` now turns Vim on once the editor exists.
    """
    page.goto(studio_server + "/")

    # Persist the opt-in through the real settings endpoint (project is loaded).
    page.evaluate("async () => { await apiPost('/api/settings', { vim_default_on: true }); }")
    try:
        page.reload()
        page.wait_for_function(
            "document.querySelector('#explorerTree')?.innerText.includes('top.sv')",
            timeout=15000,
        )
        # Open a file — setActiveTab creates _ed and applyVimFromSettings() fires.
        page.click("#explorerTree >> text=top.sv")
        page.wait_for_function(
            "typeof _ed !== 'undefined' && _ed && _ed.getModel()", timeout=10000
        )

        has_lib = page.evaluate(
            "typeof window.MonacoVim !== 'undefined' && "
            "typeof window.MonacoVim.initVimMode === 'function'"
        )
        if not has_lib:
            pytest.skip("monaco-vim vendor bundle not present in this build")

        # Vim should be ON automatically — the #sbVim status node is visible.
        page.wait_for_function(
            "(() => { const n = document.querySelector('#sbVim'); "
            "return !!n && n.style.display !== 'none'; })()",
            timeout=15000,
        )
        assert page.is_visible("#sbVim")
    finally:
        # Don't leak the opt-in into other GUI tests.
        page.evaluate(
            "async () => { await apiPost('/api/settings', { vim_default_on: false }); }"
        )
