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
"""No-browser GUI structural check (always runs, no Chromium needed).

This is the *graceful-degradation* counterpart to ``test_human_flows.py``: when
Playwright/Chromium can't be downloaded, this test still gives green coverage
by statically verifying the frontend the human-flow tests depend on actually
exists and is wired — the DOM hooks are present in ``index.html`` and the
handlers that drive them are defined in ``app.js``.

It is intentionally dependency-free (stdlib ``html.parser`` only) so it never
fails to import in a bare environment.
"""

import os
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
INDEX = REPO_ROOT / "svstudio" / "web" / "index.html"
APP_JS = REPO_ROOT / "svstudio" / "web" / "app.js"


class _HookCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.data_menus: set[str] = set()
        self.has_webkitdirectory = False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if (eid := d.get("id")):
            self.ids.add(eid)
        if tag == "button" and (menu := d.get("data-menu")):
            self.data_menus.add(menu)
        if tag == "input" and d.get("type") == "file" and "webkitdirectory" in d:
            self.has_webkitdirectory = True


@pytest.mark.skipif(not INDEX.exists(), reason="frontend index.html missing")
def test_index_has_required_dom_hooks():
    collector = _HookCollector()
    collector.feed(INDEX.read_text(encoding="utf-8"))

    required_ids = [
        "menubar", "explorerTree", "searchQuery", "searchBtn",
        "searchResults", "view-search", "editor", "statusbar",
        # Refactor Preview modal (cross-file rename confirm-before-apply)
        "refactorPreview", "refactorPreviewList", "rpSummary",
        "refactorPreviewApply", "refactorPreviewCancel", "refactorPreviewClose",
    ]
    missing = [i for i in required_ids if i not in collector.ids]
    assert not missing, f"missing required DOM hooks: {missing}"

    # The open-folder entry point must NOT rely on a browser <input
    # webkitdirectory> -- modern browsers / WebView2 do not expose an
    # absolute path through it (2026-07-26 fix). The native picker is wired
    # via the pywebview js_api instead (see tests/gui/test_desktop_shell.py).
    assert not collector.has_webkitdirectory, \
        "open-folder must not use a browser <input webkitdirectory> (no absolute path)"

    # Core menus must exist for the human-flow menu clicks (the menubar was
    # reorganized into the scenario-based layout: project/code/understand/
    # verify/debug/collaborate/ui/help).
    for m in ("project", "code", "verify", "help"):
        assert m in collector.data_menus, f"menu '{m}' missing from menubar"


@pytest.mark.skipif(not APP_JS.exists(), reason="frontend app.js missing")
def test_app_js_defines_gui_handlers():
    src = APP_JS.read_text(encoding="utf-8")
    # The flows in test_human_flows.py depend on these being defined.
    required = ["function doRename", "function doSearch", "function switchView",
                "async function openProject",
                # Refactor Preview flow handlers (preview-before-apply rename)
                "function showRenamePreview", "function renderRenamePreview",
                "function applyRenamePreview", "function openRefactorPreview",
                "function closeRenamePreview",
                # Verify menu: compile / simulate / combined run
                "async function doRunCompile", "async function doRunSimulate",
                "async function doRunAll", "function renderSimResult"]
    missing = [fn for fn in required if fn not in src]
    assert not missing, f"app.js missing handlers used by GUI flows: {missing}"

    # The search inputs the flows type into must be referenced.
    assert "searchQuery" in src and "searchBtn" in src, \
        "search controls not referenced in app.js"


# --- batch 2026-11-15: VSCode chrome + detachable panes --------------------

def test_index_has_vscode_command_center_and_sidebar_sections():
    """Command Center, settings gear and collapsible view sections exist."""
    text = INDEX.read_text(encoding="utf-8")
    assert 'id="cmdCenter"' in text
    assert "cmd-center" in text
    assert 'id="activityGear"' in text
    assert 'href="dock.css"' in text
    # VSCode-style sidebar view sections ("Open Editors" was deliberately
    # removed — the explorer shows only the folder tree + outline).
    for section in ("files", "outline"):
        assert 'data-section="%s"' % section in text, "missing section " + section
    assert "open-editors" not in text


def test_index_declares_every_main_pane_as_detachable():
    """Every main workbench pane is declared via data-pane (Dock contract)."""
    text = INDEX.read_text(encoding="utf-8")
    ids = re.findall(r'data-pane="([a-zA-Z0-9_-]+)"', text)
    assert len(ids) >= 8
    for pane in ("sidebar", "editor", "metrics", "recommend",
                 "graph", "search", "waveform", "log", "panel"):
        assert pane in ids, "pane not detachable: " + pane
    assert 'src="app-dock.js"' in text


def test_production_index_has_no_debug_inline_script():
    """The old [DBG] harness must never ship in the production page."""
    text = INDEX.read_text(encoding="utf-8")
    assert "[DBG]" not in text
    assert "Attempting manual renderMenuBar" not in text


def test_dock_and_popout_assets_are_linked_and_offline():
    """Detached panes are real windows: no in-page overlay implementation."""
    web = REPO_ROOT / "svstudio" / "web"
    dock = (web / "app-dock.js").read_text(encoding="utf-8")
    assert "window.Dock" in dock and "postMessage" in dock
    assert "open_pane_window" in dock and "/api/pane/snapshot" in dock
    assert "float-window" not in dock and "buildFloat" not in dock
    assert "floating:" not in dock
    css = (web / "dock.css").read_text(encoding="utf-8")
    assert ".pane-placeholder" in css and ".pane-offsite" in css
    assert ".float-window" not in css and ".float-head" not in css
    assert ".sb-icon-btn" not in css and ".sidebar-header-actions" not in css
    pop = (web / "popout.html").read_text(encoding="utf-8")
    assert "svstudio:dock" in pop and "pw-more" in pop
    assert "/api/pane/snapshot" in pop and "/api/pane/event" in pop
    for bad in ("http://", "https://", "@import", "//cdn"):
        assert bad not in pop, "popout leaked external resource: " + bad
    # Local bundled scripts are allowed (i18n.js); external script src is not.
    for src in re.findall(r'<script[^>]+src="([^"]+)"', pop):
        assert not re.match(r"^(https?:)?//", src), "external script: " + src


def test_activity_bar_badges_and_sidebar_icon_buttons_are_gone():
    """The little blue dots / title-bar icon buttons must not come back."""
    web = REPO_ROOT / "svstudio" / "web"
    idx = (web / "index.html").read_text(encoding="utf-8")
    app = (web / "app.js").read_text(encoding="utf-8")
    styles = (web / "styles.css").read_text(encoding="utf-8")
    for gone in ("metricsBadge", "recBadge", 'class="badge"',
                 "sidebar-header-actions", "sb-icon-btn",
                 "sbNewFile", "sbRefresh", "sbCollapse"):
        assert gone not in idx, "still in index.html: " + gone
    assert "metricsBadge" not in app and "recBadge" not in app
    assert "\n.badge {" not in styles


def test_waveform_html_is_interactive_and_offline():
    """render_html now emits a Verdi-style viewer, still zero external refs."""
    from svstudio import waveform
    vcd = ("$timescale 1ns $end\n$scope module top $end\n"
           "$var wire 1 ! clk $end\n$upscope $end\n$enddefinitions $end\n"
           "#0\n0!\n#5\n1!\n")
    page = waveform.render_html(waveform.parse_vcd(vcd), "t.vcd")
    assert "window.__wave" in page and "zoomAt" in page
    assert 'id="wave-data"' in page
    for bad in ("http://", "https://", "<script src=", "@import"):
        assert bad not in page


def test_i18n_default_english_supports_german_and_chinese():
    """UI language defaults to English, switchable between en/de/zh."""
    web = REPO_ROOT / "svstudio" / "web"
    js = (web / "i18n.js").read_text(encoding="utf-8")
    assert 'SUPPORTED = ["en", "de", "zh"]' in js
    assert 'DEFAULT_LANG = "en"' in js
    assert '"menu.project": ["File", "Datei", "文件"]' in js
    assert '"menu.code": ["Edit", "Bearbeiten", "编辑"]' in js
    idx = (web / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in idx
    assert 'src="i18n.js"' in idx
    assert 'id="sbLangQuick"' in idx
    assert 'href="theme.css"' in idx


def test_bottom_debug_buttons_appear_only_in_verilog_debug():
    """Status-bar quick buttons are hidden until GUI Debug is entered."""
    web = REPO_ROOT / "svstudio" / "web"
    idx = (web / "index.html").read_text(encoding="utf-8")
    app = (web / "app.js").read_text(encoding="utf-8")
    theme = (web / "theme.css").read_text(encoding="utf-8")
    assert 'class="sb-quick hidden" id="sbQuick"' in idx
    for btn in ("sbCompile", "sbSimulate", "sbWaveform",
                "sbDbgBack", "sbDbgStep", "sbDbgResume", "sbDbgBp"):
        assert 'id="%s"' % btn in idx
    assert ".sb-quick.hidden, .dbg-live-only.hidden { display: none; }" in theme
    assert "quick.classList.toggle('hidden', !on)" in app
    assert "$$('.dbg-live-only').forEach" in app
    for btn in ("debugBack", "debugRewind", "debugStack", "debugAddTimeBp",
                "tbBack", "tbRewind"):
        assert 'id="%s"' % btn in idx


def test_waveform_live_cursor_sync_and_rewind():
    """Waveform renders a live vertical NOW line and follows reverse time."""
    from svstudio import waveform
    vcd = ("$timescale 1ns $end\n$scope module top $end\n"
           "$var wire 1 ! clk $end\n$upscope $end\n$enddefinitions $end\n"
           "#0\n0!\n#5\n1!\n")
    page = waveform.render_html(waveform.parse_vcd(vcd), "t.vcd")
    for token in (".cur-live", "NOW ", "st.LIVE", "svstudio:cursor",
                  "svstudio:cursor-moved", "setLive", "follow!==false"):
        assert token in page
    app = (REPO_ROOT / "svstudio" / "web" / "app.js").read_text(encoding="utf-8")
    assert "type: 'svstudio:cursor'" in app and "live, follow: true" in app
    assert "svstudio:cursor-moved" in app and "liveControl('rewind'" in app


def test_language_setting_backend_default_english():
    from svstudio.user_settings import UserSettings
    assert UserSettings().language == "en"
    s = UserSettings()
    for lang in ("de", "zh", "en"):
        s.apply_update({"language": lang})
        assert s.language == lang
    s.apply_update({"language": "nope"})
    assert s.language == "en"


# --- batch 2027-01-02: menu cleanup, tabbed waveform/log, pane window controls ---

def test_refactor_submenu_lives_in_edit_and_logs_in_debug():
    """Refactoring is a code edit; compile/sim logs open from the Debug menu."""
    app = APP_JS.read_text(encoding="utf-8")
    code_block = app.split("code: [", 1)[1].split("understand: [", 1)[0]
    assert "label: '重构'" in code_block
    for action in ("renameSymbol", "extractModule", "extractPort"):
        assert action in code_block
    assert "智能重构" not in app.split("understand: [", 1)[1].split("verify: [", 1)[0]
    debug_block = app.split("debug: [", 1)[1].split("collaborate: [", 1)[0]
    assert "label: '日志'" in debug_block
    assert "showCompileLog" in debug_block and "showSimLog" in debug_block
    verify_block = app.split("verify: [", 1)[1].split("debug: [", 1)[0]
    assert "Autorun (编译并运行)" in verify_block and "仿真选项…" in verify_block


def test_compile_and_run_options_dialogs_open_separately():
    """One dialog edits exactly one options kind (#optValue), never both."""
    app = APP_JS.read_text(encoding="utf-8")
    assert 'id="optValue"' in app
    assert "optCompile" not in app and "optRun" not in app
    assert "showOptionsDialog('compile')" in app and "showOptionsDialog('run')" in app


def test_autorun_finds_verilator_and_runs_compile_plus_sim():
    """Autorun probes /api/tools and runs compile+simulate in one shot."""
    app = APP_JS.read_text(encoding="utf-8")
    body = app.split("async function doAutorun()", 1)[1].split("\nfunction ", 1)[0]
    assert "/api/tools" in body and "tools.verilator" in body
    assert "doRunAll(true)" in body
    run = app.split("async function doRunAll(", 1)[1].split("\nfunction ", 1)[0]
    assert "/api/compile" in run and "/api/simulate" in run


def test_waveform_and_logs_are_bottom_panel_tabs_and_editable_tabs_close():
    idx = INDEX.read_text(encoding="utf-8")
    app = APP_JS.read_text(encoding="utf-8")
    assert 'id="view-waveform"' not in idx
    for tab in ("wave", "clog", "slog"):
        assert 'data-ptab="%s"' % tab in idx
    for el in ("waveformFrame", "compileLog", "logContent"):
        assert 'id="%s"' % el in idx
    assert 'tabclose codicon codicon-close' in app
    assert "closeTab(path)" in app


def test_pane_toolbar_has_min_max_close_and_boundary_hover_resize():
    dock = (REPO_ROOT / "svstudio" / "web" / "app-dock.js").read_text(encoding="utf-8")
    css = (REPO_ROOT / "svstudio" / "web" / "dock.css").read_text(encoding="utf-8")
    styles = (REPO_ROOT / "svstudio" / "web" / "styles.css").read_text(encoding="utf-8")
    for cls in ("pane-min", "pane-max", "pane-close"):
        assert cls in dock, "missing toolbar button: " + cls
    for fn in ("toggleMinimize", "toggleMaximize", "closePane", "restore: restore"):
        assert fn in dock
    assert "pane-minimized" in css and "pane-maximized" in css and "pane-closed" in css
    assert ".resizer.col:hover::after" in styles and ".resizer.row:hover::after" in styles
    assert "cursor: col-resize" in styles and "cursor: row-resize" in styles
