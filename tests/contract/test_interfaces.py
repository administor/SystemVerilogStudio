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
"""Contract test — locks the public API surface documented in docs/INTERFACES.md.

This is the CI "契约测试" gate (ROADMAP §3.5). If a documented public symbol
or one of its key methods is removed/renamed without updating INTERFACES.md,
this test fails. Conversely, if INTERFACES.md drops a locked symbol, the
``test_doc_mentions_contract_symbols`` case fails — keeping docs and code in
sync (contract-first discipline).
"""
from __future__ import annotations

import importlib
import os

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC = os.path.join(REPO, "docs", "INTERFACES.md")

# fqn -> expected contracted methods (empty list = presence only).
CONTRACT = {
    "svstudio.engine.SVEngine": ["parse", "classify", "rename", "extract_variable", "list_definitions"],
    "svstudio.core.RefactoringCore": ["rename", "extract_variable", "list_definitions", "classify"],
    "svstudio.core.SemanticCore": [
        "parse", "list_definitions", "rename", "extract_variable",
        "build_index", "lookup_type", "diagnostics",
    ],
    "svstudio.adapters.base.ToolAdapter": [],
    "svstudio.adapters.base.AdapterRegistry": ["register"],
    "svstudio.index.SymbolIndex": [
        "add_file", "remove_file", "build",
        "lookup_type", "lookup_package_member",
        "definitions_in", "all_definitions", "package_names",
    ],
    "svstudio.diagnostics.collect_diagnostics": [],
    "svstudio.user_settings.UserSettings": ["load", "save", "apply_update", "to_dict", "path_for"],
    "svstudio.extensions.api.Route": [],
    "svstudio.extensions.api.ExtensionContext": [
        "register_command", "register_view", "register_route",
        "get_route", "get_core", "settings",
    ],
    "svstudio.server.main": [],
}


def _resolve(fqn: str):
    modpath, _, sym = fqn.rpartition(".")
    mod = importlib.import_module(modpath)
    return getattr(mod, sym)


def test_interfaces_doc_exists():
    assert os.path.isfile(DOC), "docs/INTERFACES.md (contract SSOT) is missing"


@pytest.mark.parametrize("fqn, methods", CONTRACT.items(), ids=list(CONTRACT))
def test_contract_symbol_present(fqn, methods):
    obj = _resolve(fqn)
    assert obj is not None, f"{fqn} is not importable"
    for m in methods:
        assert hasattr(obj, m), f"{fqn} is missing contracted method '{m}'"


# Entry-point callables whose *presence* is a valid contract check but which
# need not be named verbatim in the prose doc.
DOC_EXEMPT = {"svstudio.server.main"}


def test_doc_mentions_contract_symbols():
    text = open(DOC, encoding="utf-8").read()
    for fqn in CONTRACT:
        if fqn in DOC_EXEMPT:
            continue
        sym = fqn.rpartition(".")[-1]
        assert sym in text, f"INTERFACES.md does not mention contracted symbol '{sym}'"


# --- Project root path resolution contract (frozen 2026-07-26) -------------
# Frontend MUST obtain the project root's absolute path only via
# `GET /api/pick_folder` (native dialog in the desktop shell). The browser
# file-input / showDirectoryPicker path is forbidden because modern browsers
# and WebView2 no longer expose an absolute path, which left the explorer tree
# empty. This test locks that discipline so it cannot silently regress.
WEBAPP = os.path.join(REPO, "svstudio", "webapp.py")
APPJS = os.path.join(REPO, "svstudio", "web", "app.js")


def test_pick_folder_is_get_only():
    import svstudio.webapp as wa
    assert "/api/pick_folder" in wa._GET_ROUTES, \
        "/api/pick_folder must be registered as GET (native dialog contract)"
    assert "/api/pick_folder" not in wa._POST_ROUTES, \
        "/api/pick_folder must NOT be POST — frontend uses apiGet, a POST would 404 and break the native dialog"


def test_doc_records_pick_folder_and_absolute_path_law():
    text = open(DOC, encoding="utf-8").read()
    assert "/api/pick_folder" in text, "INTERFACES.md must document /api/pick_folder"
    assert "绝对路径" in text and "webkitdirectory" in text, \
        "INTERFACES.md must record the 'absolute path only via native dialog' law (no browser file input)"


def test_frontend_uses_native_dialog_not_browser_input():
    app = open(APPJS, encoding="utf-8").read()
    # chooseProject() must obtain the absolute path via the native dialog
    # (pywebview js_api `pick_folder`) OR the GET endpoint — never the browser
    # file input. At least one native-dialog path must be present.
    uses_native = (
        "pywebview.api.pick_folder" in app
        or 'apiGet("/api/pick_folder")' in app
    )
    assert uses_native, \
        "chooseProject() must use the native dialog (window.pywebview.api.pick_folder or apiGet('/api/pick_folder'))"
    # The desktop shell must prefer the native js_api picker (StudioApi) over the
    # HTTP fallback -- that is the actual 2026-07-26 fix for the empty-tree bug.
    assert "window.pywebview.api.pick_folder" in app, \
        "chooseProject() must prefer the native pywebview js_api picker (desktop shell)"
    assert 'apiPost("/api/pick_folder"' not in app, \
        "chooseProject() must NOT apiPost to /api/pick_folder (POST would 404)"
    # doPickFolder() must delegate to chooseProject(); the broken browser-input
    # branch (window.showDirectoryPicker / hiddenFolderInput wiring) must be gone.
    assert "function doPickFolder()" in app
    assert "showDirectoryPicker" not in app, \
        "doPickFolder must not use window.showDirectoryPicker (no absolute path in WebView2)"
    # No functional wiring of the browser folder input may remain (a mention in a
    # comment is fine, but onchange / $('#hiddenFolderInput') / .click() is not).
    assert "$('#hiddenFolderInput')" not in app, \
        "doPickFolder must not wire the browser <input webkitdirectory> (no absolute path)"
    assert "hiddenFolderInput').click" not in app and "hiddenFolderInput').onchange" not in app, \
        "doPickFolder must not trigger or handle the browser folder input"
