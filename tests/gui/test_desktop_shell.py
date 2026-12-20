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
"""Desktop shell (pywebview) tests — the slice the human-flow GUI tests can't reach.

``tests/gui/test_human_flows.py`` drives a *real browser* against
``svstudio web --root <demo>`` (pure web-server mode). That never launches the
pywebview native shell, so the folder-picker path
(``StudioApi.pick_folder`` + the ``js_api`` wiring in ``desktop.launch``) was
completely uncovered — which is exactly why the 2026-07-26 cross-thread dialog
bug (silent None -> manual path prompt) shipped in the first place.

These tests pin the desktop shell *without* a real display:
* we mock the ``webview`` module so ``launch()`` runs headless and we can assert
  the window is created with ``js_api=StudioApi()`` (a regression here silently
  breaks the native 'Open Folder' dialog again);
* we inject a fake ``clr`` / ``System.Windows.Forms`` so ``StudioApi.pick_folder``
  can be exercised deterministically on any OS — proving it returns a real
  absolute path on OK and None on cancel / missing runtime, instead of silently
  swallowing a cross-thread exception and returning null.
"""
from __future__ import annotations

import builtins
import sys
import types
from unittest import mock

import pytest

import svstudio.desktop as desktop
from svstudio.desktop import StudioApi

# The whole module runs headless: webview/clr are mocked, so no display is
# needed. Marker lets CI run just this regression guard via `-m gui_shell`.
pytestmark = pytest.mark.gui_shell


# --------------------------------------------------------------------------- #
# launch() must wire the native picker into the pywebview window              #
# --------------------------------------------------------------------------- #
def test_launch_wires_studio_api_into_window():
    """Dropping js_api= from create_window would silently break the native
    'Open Folder' dialog and fall back to manual path entry again."""
    captured: dict = {}

    def fake_create_window(*a, **k):
        captured.update(k)
        if a:
            captured["title"] = a[0]

    fake_webview = types.SimpleNamespace(
        windows=[],
        FOLDER_DIALOG=2,
        create_window=fake_create_window,
        start=lambda *a, **k: None,
    )

    class _FakeServer:
        def serve_forever(self):
            pass

        def shutdown(self):
            pass

    with mock.patch.dict(sys.modules, {"webview": fake_webview}):
        desktop.launch(_FakeServer(), host="127.0.0.1", port=1, width=10, height=10)

    assert "js_api" in captured, "desktop.launch must pass js_api to create_window"
    assert isinstance(captured["js_api"], StudioApi), \
        "js_api must be a StudioApi instance (owns the native folder picker)"
    assert captured.get("title") == "SystemVerilogStudio"


# --------------------------------------------------------------------------- #
# StudioApi.pick_folder: real path on OK, None otherwise                      #
# --------------------------------------------------------------------------- #
def _inject_fake_winforms(show_dialog_result, selected_path="C:\\Users\\me\\project"):
    """Install fake ``clr`` + ``System.Windows.Forms`` so pick_folder runs the
    Windows branch even on a non-Windows sandbox."""
    sys.modules["clr"] = types.SimpleNamespace(AddReference=lambda *a, **k: None)
    forms = types.ModuleType("System.Windows.Forms")
    dlg = mock.MagicMock()
    dlg.ShowDialog.return_value = show_dialog_result
    dlg.SelectedPath = selected_path
    forms.FolderBrowserDialog = lambda: dlg
    forms.DialogResult = types.SimpleNamespace(OK="OK")
    sys.modules["System"] = types.ModuleType("System")
    sys.modules["System.Windows"] = types.ModuleType("System.Windows")
    sys.modules["System.Windows.Forms"] = forms
    return dlg


def _clear_fake_modules():
    for m in ("clr", "System", "System.Windows", "System.Windows.Forms"):
        sys.modules.pop(m, None)


def test_pick_folder_returns_absolute_path_on_ok():
    _inject_fake_winforms("OK", selected_path="C:\\repo\\my_sv_project")
    try:
        got = StudioApi().pick_folder()
    finally:
        _clear_fake_modules()
    assert got == "C:\\repo\\my_sv_project"
    assert got.startswith("C:\\"), "must return a real absolute path, not None / a name"


def test_pick_folder_returns_none_on_cancel():
    _inject_fake_winforms("Cancel")  # anything != DialogResult.OK
    try:
        got = StudioApi().pick_folder()
    finally:
        _clear_fake_modules()
    assert got is None


def test_pick_folder_returns_none_when_clr_missing():
    """On a machine without pythonnet/WinForms (Linux, broken install),
    pick_folder must fail *gracefully* to None — never raise — so the frontend
    can fall back to a manual prompt instead of crashing."""
    real_import = builtins.__import__

    def _blocked_import(name, *a, **k):
        if name == "clr" or name.startswith("clr."):
            raise ImportError("no pythonnet in this environment")
        return real_import(name, *a, **k)

    with mock.patch.object(builtins, "__import__", side_effect=_blocked_import):
        got = StudioApi().pick_folder()
    assert got is None
