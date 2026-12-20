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
"""Contract tests for the Verdi-style interactive waveform viewer.

Covers INTERFACES.md 12.3 / 12.3.1: fully offline (inline CSS/JS/data only),
structured VCD data projection, viewer hooks, and render_svg stability.
Pure in-memory fixtures — no EDA binary, no network, no system Temp.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from svstudio import waveform


VCD = """$date
   2026-11-15
$end
$timescale 1ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 1 " rst $end
$var wire 4 % o_count [3:0] $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
1"
b0000 %
$end
#5
1!
b0001 %
#10
0!
x"
b0010 %
#15
1!
z!
b0011 %
#20
0!
b1111 %
"""


FORBIDDEN = ("http://", "https://", "<script src=", "@import", "url(http")


def _page(**kwargs):
    return waveform.render_html(waveform.parse_vcd(VCD), **kwargs)


def _data(page):
    m = re.search(
        r'<script id="wave-data" type="application/json">(.*?)</script>',
        page, re.S)
    assert m, "inline wave-data script missing"
    return json.loads(m.group(1))


# --- offline contract (principle 10.1 / 12.3) ------------------------------

def test_interactive_page_is_fully_offline():
    page = _page(title="demo.vcd")
    assert page.startswith("<!DOCTYPE html>")
    for bad in FORBIDDEN:
        assert bad not in page, "external resource leaked: " + bad
    # Inline script/style/data are explicitly allowed.
    assert "<style>" in page
    assert '<script id="wave-data" type="application/json">' in page
    assert "<script>" in page          # inline runtime, no src=
    assert "<noscript>" in page        # static SVG fallback


def test_interactive_page_keeps_static_svg_guarantees():
    page = _page(title="demo.vcd")
    assert "<svg" in page and "top.clk" in page and "1111" in page
    # Title is escaped (hostile file name cannot inject markup).
    hostile = _page(title='<img src=x onerror="alert(1)">')
    assert "<img src=x" not in hostile
    assert "&lt;img" in hostile


def test_render_svg_signature_and_behaviour_unchanged():
    tr = waveform.parse_vcd(VCD)
    svg = waveform.render_svg(tr, "delivery waveform")
    assert "<svg" in svg and "top.clk" in svg and "0001" in svg
    assert "http" not in svg and "<script" not in svg
    standalone = waveform.render_svg(tr, "delivery waveform", standalone=True)
    assert "xmlns=" in standalone
    assert "xmlns=" not in svg


# --- 12.3.1 data projection -------------------------------------------------

def test_inline_trace_data_projection():
    d = _data(_page())
    assert d["timescale"] == "1ns"
    assert d["end_time"] == 20
    assert [s["name"] for s in d["signals"]] == [
        "top.clk", "top.rst", "top.o_count"]
    assert [s["width"] for s in d["signals"]] == [1, 1, 4]
    clk = d["signals"][0]
    assert clk["changes"][0] == [0, "0"]
    assert [15, "z"] in clk["changes"]
    # Unknown states are preserved, never coerced to 0.
    rst = d["signals"][1]
    assert [10, "x"] in rst["changes"]
    bus = d["signals"][2]
    assert bus["changes"][-1] == [20, "1111"]


def test_signal_names_cannot_break_out_of_script_element():
    # A VCD signal name containing "</script>" must be JSON-escaped.
    injected = VCD.replace("$var wire 1 ! clk $end",
                           '$var wire 1 ! </script><script>bad()</script> $end')
    page = waveform.render_html(waveform.parse_vcd(injected))
    assert "</script><script>bad()" not in page
    assert "\\u003c/script" in page
    # Still fully offline.
    for bad in FORBIDDEN:
        assert bad not in page


def test_trace_json_is_pure_projection():
    # _trace_json invents no keys and keeps the exact VcdTrace shape.
    tr = waveform.parse_vcd(VCD)
    raw = waveform._trace_json(tr)
    d = json.loads(raw)
    assert set(d) == {"timescale", "end_time", "signals"}
    assert set(d["signals"][0]) == {"name", "width", "changes"}
    assert len(d["signals"]) == len(tr.signals)
    assert all(len(s["changes"]) == len(t.changes)
               for s, t in zip(d["signals"], tr.signals))


# --- 12.3.1 viewer hooks / time-window math --------------------------------

def test_viewer_exposes_test_hooks_and_controls():
    page = _page()
    for hook in ("window.__wave", "setWindow", "fit", "zoomAt", "panBy",
                 "setCursor", "valueAt", "getState"):
        assert hook in page, "missing viewer hook: " + hook
    # Verdi-style toolbar + measurement readouts.
    for token in ("tb-in", "tb-out", "tb-fit", "tb-100", "tb-clear",
                  "tb-all", "filter", "Δt", "wave-svg"):
        assert token in page, "missing control: " + token


def test_time_window_and_cursor_math_is_inline():
    # The maths live in the inline runtime; assert the algorithm markers exist
    # and are wired to the exposed hooks (CDP exercises them for real).
    page = _page()
    for marker in ("function clampWin", "function niceStep", "function xAt",
                   "function startIdx", "function valAt", "function zoomAt",
                   "function panBy", "function setCursor", "Math.abs(st.A-st.B)"):
        assert marker in page, "missing runtime algorithm: " + marker


def test_viewport_clipping_is_implemented():
    # Only segments overlapping [t0,t1] are drawn (P1-5 perf requirement).
    page = _page()
    assert "if(tb<st.t0||ta>st.t1)continue" in page
    assert "startIdx(c,st.t0)" in page


def test_render_file_produces_interactive_standalone_html(tmp_path):
    vcd = tmp_path / "case.vcd"
    vcd.write_text(VCD, encoding="utf-8")
    out = tmp_path / "wave.html"
    waveform.render_file(str(vcd), str(out))
    page = out.read_text(encoding="utf-8")
    assert "window.__wave" in page
    for bad in FORBIDDEN:
        assert bad not in page


# --- review P1-2: full HTML escaping in app.js ------------------------------

def test_app_js_esc_covers_quotes():
    src = (Path(__file__).resolve().parents[2] / "svstudio" / "web" / "app.js")
    text = src.read_text(encoding="utf-8")
    # Quotes must be escaped because file names go into attribute values.
    assert "&quot;" in text and "&#39;" in text
    assert "/[&<>" in text, "esc() must include quotes in its character class"


# --- review P0-B2: no debug script in production index.html -----------------

def test_index_has_no_debug_inline_script():
    idx = (Path(__file__).resolve().parents[2] / "svstudio" / "web" / "index.html")
    text = idx.read_text(encoding="utf-8")
    assert "[DBG]" not in text
    assert "menuDropdowns children" not in text


# --- review P0-C1: declarative pane contract -------------------------------

def test_index_declares_detachable_panes():
    idx = (Path(__file__).resolve().parents[2] / "svstudio" / "web" / "index.html")
    text = idx.read_text(encoding="utf-8")
    ids = re.findall(r'data-pane="([a-zA-Z0-9_-]+)"', text)
    assert len(ids) >= 8, "not every main pane is detachable"
    for required in ("sidebar", "editor", "metrics", "recommend",
                     "graph", "search", "waveform", "log", "panel"):
        assert required in ids, "pane not declared: " + required
    assert 'src="app-dock.js"' in text
    assert 'href="dock.css"' in text


def test_popout_page_is_offline_and_self_contained():
    web = Path(__file__).resolve().parents[2] / "svstudio" / "web"
    text = (web / "popout.html").read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in text
    assert "svstudio:pane-ready" in text
    assert "svstudio:dock" in text
    assert "pw-dock" in text
    assert "/api/pane/snapshot" in text and "/api/pane/event" in text
    # No CDN / external script (local bundled i18n.js is allowed).
    for bad in ("http://", "https://", "@import", "url(http"):
        assert bad not in text
    for src in re.findall(r'<script[^>]+src="([^"]+)"', text):
        assert not re.match(r"^(https?:)?//", src), "external script: " + src


def test_dock_module_exposes_public_contract():
    web = Path(__file__).resolve().parents[2] / "svstudio" / "web"
    text = (web / "app-dock.js").read_text(encoding="utf-8")
    for api in ("window.Dock", "pop:", "dock:", "dockAll:",
                "isPopped:", "windows:", "lastWindow:", "popped:"):
        assert api in text, "missing Dock API: " + api
    assert "postMessage" in text
    assert "localStorage" in text
    assert "open_pane_window" in text
    assert "float-window" not in text and "floating:" not in text
