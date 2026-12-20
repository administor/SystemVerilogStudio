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
"""Anthropomorphic GUI flows — a human driving the real web IDE.

These simulate a person using the IDE: opening a project from the explorer,
running "Find in Files", and renaming a symbol through the F2 prompt. They need
a real browser (see conftest ``page`` fixture); without one they skip.

The backend/REST layer behind these flows is already covered by
``tests/test_webapp.py`` — here we prove the *frontend* wires those endpoints
into clickable, typeable, confirmable UI.
"""

import pytest


def test_open_project(page, studio_server):
    """User opens the IDE (preloaded with the demo project) and sees the tree."""
    page.goto(studio_server + "/")
    # The demo project must appear in the explorer tree.
    page.wait_for_function(
        "document.querySelector('#explorerTree')?.innerText.includes('top.sv')",
        timeout=15000,
    )
    tree_text = page.inner_text("#explorerTree")
    assert "top.sv" in tree_text
    assert "sub.sv" in tree_text


def test_find_in_files(page, studio_server):
    """User clicks the Search activity, types a query, and gets results."""
    page.goto(studio_server + "/")
    page.click('[data-view="search"]')
    page.wait_for_selector("#view-search:not(.hidden)", timeout=10000)

    page.fill("#searchQuery", "clk")
    page.click("#searchBtn")
    # Results view must populate with at least one match.
    page.wait_for_function(
        "(() => { const el = document.querySelector('#searchResults'); "
        "return el && el.innerText.trim().length > 0; })()",
        timeout=15000,
    )
    results = page.inner_text("#searchResults")
    # 'clk' appears in both top.sv and sub.sv of the demo project.
    assert "top.sv" in results or "sub.sv" in results


def test_rename_flow(page, studio_server):
    """User opens a file, presses F2 on an identifier, and confirms the rename."""
    page.goto(studio_server + "/")
    page.wait_for_function(
        "document.querySelector('#explorerTree')?.innerText.includes('top.sv')",
        timeout=15000,
    )
    # Open top.sv in the editor.
    page.click("#explorerTree >> text=top.sv")
    page.wait_for_selector("#editor:not(.hidden), #editorHost #editor", timeout=10000)
    page.wait_for_function("typeof _ed !== 'undefined' && _ed && _ed.getModel()", timeout=10000)

    # Place the cursor on the 'clk' declaration, then trigger rename as F2
    # would. Locate it by content instead of a hardcoded line number: the demo
    # file carries a 10-line source header, so a fixed line would drift every
    # time the header changes.
    exposed = page.evaluate(
        """() => {
          const m = _ed.getModel();
          const found = m.findMatches('clk', true, false, true, null, true);
          const hit = found.find(x => x.range.startLineNumber > 10) || found[0];
          if (!hit) return false;
          _ed.setPosition({ lineNumber: hit.range.startLineNumber,
                            column: hit.range.startColumn });
          _ed.focus();
          return true;
        }"""
    )
    if not exposed:
        pytest.skip("Monaco editor handle (_ed) not exposed for automation")

    # doRename() prompts via window.prompt -> answer it as a human would.
    page.on("dialog", lambda dialog: dialog.accept("clk_renamed"))
    page.evaluate("doRename()")

    # doRename() now opens a cross-file Refactor Preview; confirm the apply.
    page.wait_for_selector("#refactorPreview:not(.hidden)", timeout=15000)
    page.click("#refactorPreviewApply")

    # The status bar should report a successful cross-file rename (default UI
    # language is English; Chinese is still available via the language switch).
    page.wait_for_function(
        "(() => { const s = document.querySelector('#sbStatus')?.innerText || ''; "
        "return s.includes('Rename complete') || s.includes('重命名完成'); })()",
        timeout=15000,
    )
    status = page.inner_text("#sbStatus")
    assert "Rename complete" in status or "重命名完成" in status


def test_vim_toggle(page, studio_server):
    """User opens a file, toggles Vim mode (Ctrl+Alt+V), and sees it engage."""
    page.goto(studio_server + "/")
    page.wait_for_function(
        "document.querySelector('#explorerTree')?.innerText.includes('top.sv')",
        timeout=15000,
    )
    # Open a file so the editor instance (_ed) exists.
    page.click("#explorerTree >> text=top.sv")
    page.wait_for_function(
        "typeof _ed !== 'undefined' && _ed && _ed.getModel()", timeout=10000
    )

    # Engage Vim mode with the real shortcut (Ctrl+Alt+V). monaco-vim is loaded
    # lazily on first toggle, so we press first, then wait for the status node
    # (which only appears once the bundle has loaded and initVimMode ran).
    page.keyboard.press("Control+Alt+V")
    page.wait_for_function(
        "(() => { const n = document.querySelector('#sbVim'); "
        "return !!n && n.style.display !== 'none'; })()",
        timeout=15000,
    )
    # The vendor bundle must have loaded and exposed initVimMode.
    has_lib = page.evaluate(
        "typeof window.MonacoVim !== 'undefined' && "
        "typeof window.MonacoVim.initVimMode === 'function'"
    )
    assert has_lib, "monaco-vim vendor bundle did not load / expose initVimMode"
    assert page.is_visible("#sbVim")
