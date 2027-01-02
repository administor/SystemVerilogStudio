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
"""Dependency-free VCD waveform renderer (INTERFACES.md §12.3).

GTKWave is a GPL binary that is not available in this sandbox and must not be
a prerequisite for *viewing* a waveform. This module parses a Value Change
Dump with nothing but the Python standard library and renders it as a plain
SVG / self-contained offline HTML file, so principle 10.1 (standalone startup)
holds on every platform without installing a viewer.

It deliberately imports no IDE trunk module: the renderer is reusable on its
own, e.g. by CI jobs that only have a VCD file and Python.
"""

from __future__ import annotations

import html
import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

__all__ = [
    "Signal", "VcdTrace", "parse_vcd", "render_svg", "render_html",
    "render_file",
]

_TOKEN_RE = re.compile(r"\S+")
_SCALAR_VALUES = frozenset("01xXzZ")
_BUS_PREFIXES = frozenset("bBrR")


@dataclass
class Signal:
    name: str
    width: int
    code: str
    changes: List[Tuple[int, str]] = field(default_factory=list)


@dataclass
class VcdTrace:
    timescale: str
    signals: List[Signal] = field(default_factory=list)
    end_time: int = 0


def _normalise_value(raw: str, width: int) -> str:
    """Canonicalise a VCD value without inventing data for unknown states."""
    if raw.lower() in ("x", "z"):
        return raw.lower()
    bits = raw.lstrip("0") or "0"
    if width > 1 and all(c in "01xXzZ" for c in raw):
        # Keep the declared width for buses; leading zeros are meaningful.
        return raw.lower()
    return bits.lower()


def _record(sig: Signal, time: int, value: str) -> None:
    if sig.changes and sig.changes[-1][0] == time:
        # Several declarations at one timestamp: the last one wins.
        sig.changes[-1] = (time, value)
        return
    if sig.changes and sig.changes[-1][1] == value:
        return  # no actual transition
    sig.changes.append((time, value))


def parse_vcd(text: str) -> VcdTrace:
    """Parse a standard VCD into a :class:`VcdTrace`.

    Handles ``$scope`` / ``$upscope`` / ``$var`` declarations, ``$timescale``,
    ``#<time>`` markers, scalar changes (``0!`` / ``x!`` ...), vector changes
    (``b1010 <code>`` / ``r1.5 <code>``) and the ``$dumpvars`` initial block.
    Unknown states (x/z) are preserved, never silently coerced to 0.
    """
    tokens = _TOKEN_RE.findall(text)
    by_code: Dict[str, Signal] = {}
    signals: List[Signal] = []
    scope: List[str] = []
    timescale = ""
    current_time = 0
    i = 0
    n = len(tokens)

    def skip_to_end(j: int) -> int:
        while j < n and tokens[j] != "$end":
            j += 1
        return min(j + 1, n)

    while i < n:
        tok = tokens[i]
        if tok.startswith("$"):
            if tok == "$var" and i + 4 < n:
                try:
                    width = int(tokens[i + 2])
                except ValueError:
                    i = skip_to_end(i)
                    continue
                code = tokens[i + 3]
                j = i + 4
                ref: List[str] = []
                while j < n and tokens[j] != "$end":
                    ref.append(tokens[j])
                    j += 1
                short = ref[0] if ref else code
                name = ".".join(scope + [short]) if scope else short
                sig = Signal(name=name, width=width, code=code)
                signals.append(sig)
                by_code[code] = sig
                i = min(j + 1, n)
                continue
            if tok == "$scope" and i + 2 < n:
                scope.append(tokens[i + 2])
                i = skip_to_end(i)
                continue
            if tok == "$upscope":
                if scope:
                    scope.pop()
                i = skip_to_end(i)
                continue
            if tok == "$timescale":
                j = i + 1
                parts: List[str] = []
                while j < n and tokens[j] != "$end":
                    parts.append(tokens[j])
                    j += 1
                timescale = "".join(parts)
                i = min(j + 1, n)
                continue
            if tok in ("$dumpvars", "$dumpall", "$dumpon", "$dumpoff"):
                # Values follow on subsequent tokens; do not skip to $end.
                i += 1
                continue
            if tok in ("$date", "$version", "$comment", "$enddefinitions"):
                i = skip_to_end(i)
                continue
            i += 1  # bare "$end" and unknown declarations
            continue
        if tok.startswith("#"):
            try:
                current_time = int(tok[1:])
            except ValueError:
                pass
            i += 1
            continue
        if tok and tok[0] in _SCALAR_VALUES and len(tok) > 1:
            code = tok[1:]
            sig = by_code.get(code)
            if sig is not None:
                _record(sig, current_time, tok[0].lower())
            i += 1
            continue
        if tok and tok[0] in _BUS_PREFIXES and i + 1 < n:
            code = tokens[i + 1]
            sig = by_code.get(code)
            if sig is not None:
                _record(sig, current_time,
                        _normalise_value(tok[1:], sig.width))
            i += 2
            continue
        i += 1

    end_time = current_time
    for sig in signals:
        sig.changes.sort(key=lambda pair: pair[0])
        if sig.changes:
            end_time = max(end_time, sig.changes[-1][0])
    return VcdTrace(timescale=timescale, signals=signals,
                    end_time=max(end_time, 1))


# --- rendering -----------------------------------------------------------

_LABEL_W = 250
_PLOT_X0 = 260
_PLOT_X1 = 975
_ROW_H = 30
_HEADER_H = 68
_FOOTER_H = 42
# Dark palette, aligned with the IDE chrome (Monaco vs-dark / #1e1e1e).
# The old light palette rendered a glaring white block inside the dark IDE.
_BG = "#1e1e1e"
_CARD_BG = "#252526"
_CARD_BORDER = "#3c3c3c"
_INK = "#d4d4d4"
_GRID = "#333333"
_HIGH = "#4ec9b0"
_LOW = "#858585"
_UNKNOWN = "#f48771"
_BUS_FILL = "#253636"
_BUS_ALT = "#2b4040"


def _segments(sig: Signal, end_time: int) -> List[Tuple[int, int, str]]:
    out: List[Tuple[int, int, str]] = []
    for idx, (t, value) in enumerate(sig.changes):
        stop = (sig.changes[idx + 1][0]
                if idx + 1 < len(sig.changes) else end_time)
        if stop > t:
            out.append((t, stop, value))
    return out


def render_svg(trace: VcdTrace, title: str = "",
               standalone: bool = False) -> str:
    """Render a trace to a plain SVG string (no scripts, no external links).

    ``standalone=True`` adds the SVG namespace so the string can be saved as a
    standalone ``.svg`` file; the HTML embedder uses the default ``False`` to
    keep the generated HTML free of any URI (INTERFACES.md §12.3).
    """
    rows = max(len(trace.signals), 1)
    height = _HEADER_H + rows * _ROW_H + _FOOTER_H
    width = 1000
    t_end = max(trace.end_time, 1)
    plot_w = _PLOT_X1 - _PLOT_X0

    def x_at(t: int) -> float:
        return _PLOT_X0 + (min(t, t_end) / t_end) * plot_w

    ns = ' xmlns="http://www.w3.org/2000/svg"' if standalone else ""
    parts: List[str] = [
        f'<svg{ns} viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img">',
        f"<title>{html.escape(title or 'VCD waveform')}</title>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{_BG}"/>',
        f'<text x="16" y="28" font-family="sans-serif" font-size="16" '
        f'font-weight="500" fill="{_INK}">{html.escape(title or "VCD waveform")}</text>',
        f'<text x="16" y="48" font-family="sans-serif" font-size="12" '
        f'fill="{_LOW}">timescale: {html.escape(trace.timescale or "unknown")}'
        f' | signals: {len(trace.signals)} | end: {trace.end_time}</text>',
    ]

    # Time grid + axis labels.
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        x = _PLOT_X0 + frac * plot_w
        parts.append(
            f'<line x1="{x:.1f}" y1="{_HEADER_H - 8}" x2="{x:.1f}" '
            f'y2="{_HEADER_H + rows * _ROW_H}" stroke="{_GRID}" '
            f'stroke-width="1" stroke-dasharray="3 4"/>')
        label = int(round(frac * t_end))
        parts.append(
            f'<text x="{x:.1f}" y="{_HEADER_H + rows * _ROW_H + 20}" '
            f'font-family="sans-serif" font-size="11" fill="{_LOW}" '
            f'text-anchor="middle">{label}</text>')

    for idx, sig in enumerate(trace.signals):
        y0 = _HEADER_H + idx * _ROW_H
        y_top = y0 + 7
        y_bot = y0 + _ROW_H - 7
        y_mid = (y_top + y_bot) / 2
        parts.append(
            f'<line x1="0" y1="{y0 + _ROW_H}" x2="{width}" '
            f'y2="{y0 + _ROW_H}" stroke="{_GRID}" stroke-width="1"/>')
        parts.append(
            f'<text x="12" y="{y_mid + 4:.1f}" font-family="monospace" '
            f'font-size="12" fill="{_INK}">{html.escape(sig.name)}'
            f'</text>')
        if not sig.changes:
            parts.append(
                f'<text x="{_PLOT_X0 + 6}" y="{y_mid + 4:.1f}" '
                f'font-family="sans-serif" font-size="11" '
                f'fill="{_LOW}">no transitions</text>')
            continue

        segs = _segments(sig, t_end)
        prev_y = y_mid
        for sidx, (t0, t1, value) in enumerate(segs):
            x0, x1 = x_at(t0), x_at(t1)
            unknown = any(c in "xz" for c in value)
            if sig.width == 1:
                y = (y_top if value == "1" else
                     y_bot if value == "0" else y_mid)
                colour = _UNKNOWN if unknown or value in ("x", "z") else (
                    _HIGH if value == "1" else _LOW)
                if sidx:
                    parts.append(
                        f'<line x1="{x0:.1f}" y1="{prev_y:.1f}" '
                        f'x2="{x0:.1f}" y2="{y:.1f}" stroke="{colour}" '
                        f'stroke-width="1.6"/>')
                parts.append(
                    f'<line x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" '
                    f'y2="{y:.1f}" stroke="{colour}" stroke-width="2"/>')
                prev_y = y
            else:
                fill = _BUS_ALT if sidx % 2 else _BUS_FILL
                parts.append(
                    f'<rect x="{x0:.1f}" y="{y_top:.1f}" '
                    f'width="{max(x1 - x0, 0.5):.1f}" '
                    f'height="{y_bot - y_top:.1f}" fill="{fill}" '
                    f'stroke="{_HIGH}" stroke-width="0.7"/>')
                if x1 - x0 >= 26:
                    parts.append(
                        f'<text x="{(x0 + x1) / 2:.1f}" y="{y_mid + 4:.1f}" '
                        f'font-family="monospace" font-size="11" '
                        f'fill="{_UNKNOWN if unknown else _INK}" '
                        f'text-anchor="middle">{html.escape(value)}</text>')

    parts.append(
        f'<text x="16" y="{height - 8}" font-family="sans-serif" '
        f'font-size="11" fill="{_LOW}">由 svstudio.waveform 离线渲染'
        f'（仅标准库，无需联网）</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _trace_json(trace: VcdTrace) -> str:
    """Project a :class:`VcdTrace` into compact JSON for the inline viewer.

    Pure data projection: it invents no keys and does not import any IDE trunk
    module (INTERFACES.md 12.3 / 12.3.1). ``<`` is escaped so a hostile signal
    name can never terminate the enclosing ``<script>`` element.
    """
    payload = {
        "timescale": trace.timescale,
        "end_time": trace.end_time,
        "signals": [
            {"name": s.name, "width": s.width,
             "changes": [[t, v] for t, v in s.changes]}
            for s in trace.signals
        ],
    }
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            .replace("<", "\\u003c"))


# --- self-contained interactive viewer (inline CSS/JS only, no external ref) --
# INTERFACES.md 12.3: <script> WITHOUT src=, inline <style> and inline JSON
# data are all legal; http(s), <script src=, @import and url(http are NOT.
_VIEWER_CSS = r"""
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:#1e1e1e;color:#d4d4d4;
  font-family:system-ui,-apple-system,sans-serif}
#app{display:flex;flex-direction:column;height:100%}
#toolbar{display:flex;gap:7px;align-items:center;padding:7px 12px;
  background:#252526;border-bottom:1px solid #3c3c3c;flex-wrap:wrap;font-size:12px}
#toolbar button{background:#0e639c;color:#fff;border:1px solid #1177bb;
  border-radius:3px;cursor:pointer;padding:3px 9px;font-size:12px;line-height:18px}
#toolbar button:hover{background:#1177bb}
#toolbar button.ghost{background:#3a3d41;border-color:#555}
#filter{background:#1e1e1e;color:#d4d4d4;border:1px solid #3c3c3c;
  border-radius:3px;padding:3px 8px;font-size:12px;width:170px}
#win,#cursors{font-family:monospace;color:#9cdcfe;white-space:nowrap}
#cursors b{color:#d4d4d4}
#stage{flex:1;overflow:auto;min-height:0;position:relative;
  scrollbar-color:#4a4a4a #1e1e1e;scrollbar-width:thin}
#stage::-webkit-scrollbar{width:10px;height:10px}
#stage::-webkit-scrollbar-track{background:#1e1e1e}
#stage::-webkit-scrollbar-thumb{background:#4a4a4a;border:2px solid #1e1e1e;border-radius:5px}
#stage::-webkit-scrollbar-thumb:hover{background:#5a5a5a}
#wave-svg{display:block;width:100%;height:auto}
#hint{padding:5px 12px;font-size:11px;color:#858585;
  border-top:1px solid #3c3c3c;flex:0 0 auto}
#tip{position:absolute;pointer-events:none;background:#252526;
  border:1px solid #555;border-radius:3px;padding:4px 8px;
  font:11px monospace;color:#d4d4d4;display:none;z-index:9;white-space:pre}
.sig-name{fill:#d4d4d4;font:12px monospace}
.sig-name:hover{fill:#fff;cursor:pointer}
.sig-name.off{fill:#5a5a5a}
.wave-high{stroke:#4ec9b0;stroke-width:1.7;fill:none}
.wave-low{stroke:#858585;stroke-width:1.7;fill:none}
.wave-unk{stroke:#f48771;stroke-width:1.7;fill:none}
.bus{fill:#253636;stroke:#4ec9b0;stroke-width:.7}
.bus-alt{fill:#2b4040;stroke:#4ec9b0;stroke-width:.7}
.bus-val{fill:#d4d4d4;font:10px monospace;text-anchor:middle}
.grid{stroke:#333;stroke-width:1;stroke-dasharray:3 4}
.axis{fill:#858585;font:10px monospace;text-anchor:middle}
.cur-a{stroke:#4ec9b0;stroke-width:1.2}
.cur-b{stroke:#f48771;stroke-width:1.2}
.cur-live{stroke:#ffd700;stroke-width:1.8}
.cur-lab{font:10px monospace}
.sel{fill:rgba(0,122,204,.20);stroke:#007acc;stroke-width:1}
.rowline{stroke:#2a2a2a;stroke-width:1}
.axisbg{fill:#252526}
.nambg{fill:#252526}
"""

_VIEWER_JS = r"""
(function(){
"use strict";
var D = JSON.parse(document.getElementById('wave-data').textContent);
var S = D.signals || [], END = Math.max(D.end_time || 1, 1);
var LABEL = 260, VBW = 1000, PLOT = VBW - LABEL, RULER = 28, ROW = 28;
var st = {t0:0, t1:END, A:null, B:null, LIVE:null, hidden:{}, filter:'', segs:0};
var svg = document.getElementById('wave-svg');
var gRuler=document.getElementById('g-ruler'), gNames=document.getElementById('g-names');
var gWaves=document.getElementById('g-waves'), gCur=document.getElementById('g-cursors');
var gSel=document.getElementById('g-select');
var winEl=document.getElementById('win'), curEl=document.getElementById('cursors');
var hint=document.getElementById('hint'), tip=document.getElementById('tip');
function e(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function visible(){
  var f=st.filter.toLowerCase();
  return S.filter(function(s){return !st.hidden[s.name] && (!f || s.name.toLowerCase().indexOf(f)>=0);});
}
function span(){return st.t1-st.t0;}
function xAt(t){return LABEL + (t-st.t0)/span()*PLOT;}
function tAtX(clientX){
  var r=svg.getBoundingClientRect();
  var vx=(clientX-r.left)/r.width*VBW;
  return st.t0 + (vx-LABEL)/PLOT*span();
}
function clampWin(){
  if(span()<1){st.t1=Math.min(END,st.t0+1);}
  if(st.t0<0){st.t1-=st.t0;st.t0=0;}
  if(st.t1>END){st.t0-=st.t1-END;st.t1=END;}
  if(st.t0<0)st.t0=0;
  if(st.t1>END)st.t1=END;
  if(st.t1-st.t0<1){st.t1=Math.min(END,st.t0+1);st.t0=Math.max(0,st.t1-1);}
}
function niceStep(raw){
  if(!(raw>0))return 1;
  var mag=Math.pow(10,Math.floor(Math.log(raw)/Math.LN10)), n=raw/mag;
  var m=(n<1.5?1:n<3.5?2:n<7.5?5:10);
  return Math.max(1,m*mag);
}
function valAt(sig,t){
  var c=sig.changes; if(!c.length)return 'x';
  var lo=0,hi=c.length-1,ans=0;
  while(lo<=hi){var m=(lo+hi)>>1; if(c[m][0]<=t){ans=m;lo=m+1;}else hi=m-1;}
  return c[ans][1];
}
function startIdx(c,t){
  var lo=0,hi=c.length-1,ans=0;
  while(lo<=hi){var m=(lo+hi)>>1; if(c[m][0]<=t){ans=m;lo=m+1;}else hi=m-1;}
  return ans;
}
function render(){
  var vs=visible(), H=RULER+Math.max(vs.length,1)*ROW+8;
  svg.setAttribute('viewBox','0 0 '+VBW+' '+H);
  svg.setAttribute('height',H);
  var p=[], i, j, seg=0;
  p.push('<rect x="0" y="0" width="'+VBW+'" height="'+H+'" fill="#1e1e1e"/>');
  p.push('<rect class="axisbg" x="0" y="0" width="'+VBW+'" height="'+RULER+'"/>');
  p.push('<rect class="nambg" x="0" y="'+RULER+'" width="'+LABEL+'" height="'+(H-RULER)+'"/>');
  p.push('<rect class="axisbg" x="0" y="0" width="'+LABEL+'" height="'+RULER+'"/>');
  p.push('<line x1="'+LABEL+'" y1="0" x2="'+LABEL+'" y2="'+H+'" stroke="#3c3c3c" stroke-width="1"/>');
  // ruler + grid (viewport clipped, adaptive 1/2/5x10^n ticks)
  var step=niceStep(span()/8), first=Math.ceil(st.t0/step)*step;
  var ticks=[];
  for(var t=first;t<=st.t1;t+=step){
    var x=xAt(t);
    ticks.push('<line class="grid" x1="'+x.toFixed(1)+'" y1="'+RULER+'" x2="'+x.toFixed(1)+'" y2="'+H+'"/>');
    ticks.push('<text class="axis" x="'+x.toFixed(1)+'" y="18">'+t+'</text>');
  }
  gRuler.innerHTML=ticks.join('');
  // signals
  var names=[], waves=[];
  for(i=0;i<vs.length;i++){
    var sig=vs[i], y0=RULER+i*ROW, yt=y0+6, yb=y0+ROW-6, ym=(yt+yb)/2;
    names.push('<text class="sig-name" x="10" y="'+(ym+4)+'" data-name="'+e(sig.name)+'">'+e(sig.name)+'</text>');
    names.push('<line class="rowline" x1="0" y1="'+(y0+ROW)+'" x2="'+VBW+'" y2="'+(y0+ROW)+'"/>');
    waves.push('<line class="rowline" x1="'+LABEL+'" y1="'+(y0+ROW)+'" x2="'+VBW+'" y2="'+(y0+ROW)+'"/>');
    var c=sig.changes; if(!c.length){
      waves.push('<text class="axis" x="'+(LABEL+8)+'" y="'+(ym+4)+'" style="text-anchor:start">no transitions</text>');
      continue;
    }
    var si=startIdx(c,st.t0), prevY=null, prevVal=null;
    // value that is in effect at t0
    var v0=c[si][1];
    if(sig.width===1){
      prevY=(v0==='1')?yt:(v0==='0')?yb:ym;
      prevVal=v0;
    }
    for(j=si;j<c.length;j++){
      var ta=c[j][0], val=c[j][1];
      var tb=(j+1<c.length)?c[j+1][0]:END;
      if(tb<st.t0||ta>st.t1)continue;
      var xa=Math.max(LABEL,xAt(ta)), xb=Math.min(VBW,xAt(tb));
      if(xb<xa)xb=xa;
      var unk=val==='x'||val==='z';
      if(sig.width===1){
        var y=(val==='1')?yt:(val==='0')?yb:ym;
        var cls=unk?'wave-unk':(val==='1'?'wave-high':'wave-low');
        if(j>si)waves.push('<line class="'+cls+'" x1="'+xa.toFixed(1)+'" y1="'+(prevVal==='1'?yt:(prevVal==='0'?yb:ym)).toFixed(1)+'" x2="'+xa.toFixed(1)+'" y2="'+y+'"/>');
        waves.push('<line class="'+cls+'" x1="'+xa.toFixed(1)+'" y1="'+y+'" x2="'+xb.toFixed(1)+'" y2="'+y+'"/>');
        prevY=y;prevVal=val;
      }else{
        var cl=(j-si)%2?'bus-alt':'bus';
        waves.push('<rect class="'+cl+'" x="'+xa.toFixed(1)+'" y="'+yt+'" width="'+Math.max(xb-xa,.6).toFixed(1)+'" height="'+(yb-yt)+'"/>');
        if(xb-xa>=26)waves.push('<text class="bus-val" x="'+((xa+xb)/2).toFixed(1)+'" y="'+(ym+4)+'">'+e(val)+'</text>');
      }
      seg++;
    }
  }
  gNames.innerHTML=names.join('');
  gWaves.innerHTML=waves.join('');
  st.segs=seg;
  // cursors
  var cp=[];
  function cursor(t,cls,lab,col){
    if(t==null||t<st.t0||t>st.t1)return;
    var x=xAt(t);
    cp.push('<line class="'+cls+'" x1="'+x.toFixed(1)+'" y1="'+RULER+'" x2="'+x.toFixed(1)+'" y2="'+H+'"/>');
    cp.push('<text class="cur-lab" x="'+(x+3).toFixed(1)+'" y="'+(RULER+11)+'" fill="'+col+'">'+lab+' '+t+'</text>');
  }
  cursor(st.A,'cur-a','A','#4ec9b0'); cursor(st.B,'cur-b','B','#f48771');
  if(st.LIVE!=null && st.LIVE>=st.t0 && st.LIVE<=st.t1){
    var lx=xAt(st.LIVE);
    cp.push('<line class="cur-live" x1="'+lx.toFixed(1)+'" y1="'+RULER+'" x2="'+lx.toFixed(1)+'" y2="'+H+'"/>');
    cp.push('<text class="cur-lab" x="'+(lx+3).toFixed(1)+'" y="'+(RULER+22)+'" fill="#ffd700">NOW '+st.LIVE+'</text>');
  }
  gCur.innerHTML=cp.join('');
  winEl.textContent='t: '+Math.round(st.t0)+' – '+Math.round(st.t1)+'  /  '+END+
    '  ['+(D.timescale||'')+']  zoom ×'+(END/span()).toFixed(1);
  curEl.innerHTML=(st.LIVE!=null?'<b>LIVE</b> '+st.LIVE+'  ':'')+
    '<b>A</b> '+(st.A==null?'—':st.A)+'  <b>B</b> '+(st.B==null?'—':st.B)+
    '  <b>Δt</b> '+((st.A!=null&&st.B!=null)?Math.abs(st.A-st.B):'—');
  // signal-name toggle
  Array.prototype.forEach.call(gNames.querySelectorAll('.sig-name'),function(el){
    el.addEventListener('click',function(){
      var n=el.getAttribute('data-name');
      st.hidden[n]=!st.hidden[n]; render();
    });
    el.addEventListener('dblclick',function(ev){
      ev.preventDefault(); ev.stopPropagation();
      gotoSource(el.getAttribute('data-name'));
    });
    el.addEventListener('mousemove',function(ev){
      var sig=S.filter(function(s){return s.name===n;})[0]; if(!sig)return;
      var t=(st.A!=null)?st.A:tAtX(ev.clientX);
      tip.style.display='block';
      tip.style.left=(ev.clientX+14)+'px'; tip.style.top=(ev.clientY+14)+'px';
      tip.textContent=n+' @ t='+Math.round(t)+'  = '+valAt(sig,t)+(sig.width>1?' ('+sig.width+'b)':'');
    });
    el.addEventListener('mouseleave',function(){tip.style.display='none';});
  });
}
function gotoSource(name){
  if(!name)return;
  window.parent.postMessage({type:'svstudio:goto-source',signal:name,time:st.A},'*');
}
function setWindow(a,b){var lo=Math.min(a,b),hi=Math.max(a,b);
  if(hi-lo<1)hi=lo+1; st.t0=lo;st.t1=hi;clampWin();render();}
function fit(){st.t0=0;st.t1=END;render();}
function reset(){fit();}
function zoomAt(f,anchor){
  var sp=Math.min(END,Math.max(1,span()*f)), r=(anchor-st.t0)/span();
  var n0=anchor-r*sp; setWindow(n0,n0+sp);
}
function panBy(dt){var sp=span();setWindow(st.t0+dt,st.t1+dt);}
function setCursor(w,t){t=Math.max(0,Math.min(END,Math.round(t)));
  if(w==='B')st.B=t;else{st.A=t;window.parent.postMessage({type:'svstudio:cursor-moved',time:st.A},'*');}
  render();}
function bind(){
  document.getElementById('tb-in').onclick=function(){zoomAt(0.5,(st.t0+st.t1)/2);};
  document.getElementById('tb-out').onclick=function(){zoomAt(2,(st.t0+st.t1)/2);};
  document.getElementById('tb-fit').onclick=fit;
  document.getElementById('tb-100').onclick=reset;
  document.getElementById('tb-left').onclick=function(){panBy(-span()*0.25);};
  document.getElementById('tb-right').onclick=function(){panBy(span()*0.25);};
  document.getElementById('tb-clear').onclick=function(){st.A=null;st.B=null;render();};
  document.getElementById('tb-all').onclick=function(){st.hidden={};render();};
  var srcBtn=document.getElementById('tb-src');
  if(srcBtn)srcBtn.onclick=function(){gotoSource((visible()[0]||{}).name);};
  var f=document.getElementById('filter');
  f.oninput=function(){st.filter=f.value;render();};
  svg.addEventListener('wheel',function(ev){
    ev.preventDefault();
    if(ev.shiftKey){panBy((ev.deltaY>0?1:-1)*span()*0.1);}
    else{zoomAt(ev.deltaY>0?1.25:0.8,Math.max(st.t0,Math.min(st.t1,tAtX(ev.clientX))));}
  },{passive:false});
  var drag=null;
  svg.addEventListener('mousedown',function(ev){
    if(ev.clientX-svg.getBoundingClientRect().left < LABEL/ (VBW/svg.getBoundingClientRect().width))return;
    drag={x:ev.clientX,t:st.t0,sel:ev.shiftKey,moved:false};
    if(drag.sel)gSel.dataset.on='1';
  });
  window.addEventListener('mousemove',function(ev){
    if(!drag)return;
    var r=svg.getBoundingClientRect(), dx=ev.clientX-drag.x;
    if(Math.abs(dx)>3)drag.moved=true;
    if(drag.sel){
      var xa=Math.min(drag.x,ev.clientX),xb=Math.max(drag.x,ev.clientX);
      var x1=(xa-r.left)/r.width*VBW,x2=(xb-r.left)/r.width*VBW;
      gSel.innerHTML='<rect class="sel" x="'+x1.toFixed(1)+'" y="'+RULER+'" width="'+Math.max(1,x2-x1).toFixed(1)+'" height="2000"/>';
    }else if(drag.moved){
      var sp=span(), dt=-dx/r.width*VBW/PLOT*sp;
      st.t0=drag.t+dt;st.t1=drag.t+dt+sp;clampWin();render();
    }
  });
  window.addEventListener('mouseup',function(ev){
    if(!drag)return;
    if(drag.sel&&drag.moved){
      var a=tAtX(drag.x),b=tAtX(ev.clientX);
      if(Math.abs(b-a)>=1)setWindow(a,b);
      gSel.innerHTML='';
    }else if(!drag.moved){
      setCursor(ev.shiftKey?'B':'A',tAtX(ev.clientX));
    }
    drag=null;
  });
  svg.addEventListener('dblclick',fit);
  window.addEventListener('keydown',function(ev){
    if(ev.target===f)return;
    if(ev.key==='+'||ev.key==='=')zoomAt(0.5,(st.t0+st.t1)/2);
    else if(ev.key==='-')zoomAt(2,(st.t0+st.t1)/2);
    else if(ev.key==='0'||ev.key==='f'||ev.key==='F')fit();
    else if(ev.key==='ArrowLeft')panBy(-span()*0.1);
    else if(ev.key==='ArrowRight')panBy(span()*0.1);
  });
  window.addEventListener('resize',function(){render();});
  window.addEventListener('message',function(ev){
    var d=ev.data;
    if(d&&d.type==='svstudio:cursor'&&d.time!=null){
      var v=Math.max(0,Math.min(END,Math.round(d.time)));
      st.A=v;
      if(d.live){
        st.LIVE=v;
        if(d.follow!==false){
          var sp=span(), pad=sp*0.08;
          if(v<st.t0+pad || v>st.t1-pad){
            var n0=Math.max(0,Math.min(END-sp,v-sp/2));
            st.t0=n0; st.t1=n0+sp;
          }
        }
      }
      render();
    } else if(d&&d.type==='svstudio:cursor-clear'){st.LIVE=null;render();}
  });
}
bind();render();
// Test/seatbelt hook (INTERFACES.md 12.3.1) — callable from CDP acceptance.
window.__wave={
  setWindow:setWindow,fit:fit,reset:reset,zoomAt:zoomAt,panBy:panBy,
  setCursor:setCursor,
  setLive:function(t){st.LIVE=(t==null)?null:Math.max(0,Math.min(END,Math.round(t)));render();},
  valueAt:function(idx,t){return S[idx]?valAt(S[idx],t):null;},
  getState:function(){return {t0:st.t0,t1:st.t1,end:END,A:st.A,B:st.B,LIVE:st.LIVE,
    dt:(st.A!=null&&st.B!=null)?Math.abs(st.A-st.B):null,
    segs:st.segs,signals:S.length,visible:visible().length,
    zoom:END/span()};}
};
})();
"""


def render_html(trace: VcdTrace, title: str = "") -> str:
    """Render a **self-contained interactive** waveform page (Verdi-style).

    All CSS/JS/data are inline so the page still honours INTERFACES.md 12.3
    (no external resource of any kind). ``render_svg`` is intentionally left
    untouched for contract tests and standalone reuse; the static SVG is kept
    as a ``<noscript>`` fallback so a script-disabled viewer still shows data.
    """
    safe_title = html.escape(title or "SystemVerilogStudio 波形")
    data = _trace_json(trace)
    fallback = render_svg(trace, title=title, standalone=False)
    ts = html.escape(trace.timescale or "unknown")
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">'
        f"<title>{safe_title}</title><style>{_VIEWER_CSS}</style></head><body>"
        '<div id="app">'
        '<div id="toolbar">'
        '<button id="tb-in" title="放大 (滚轮上 / +)">＋ 放大</button>'
        '<button id="tb-out" title="缩小 (滚轮下 / -)">－ 缩小</button>'
        '<button id="tb-fit" class="ghost" title="全览 (F / 双击)">Fit 全览</button>'
        '<button id="tb-100" class="ghost" title="复位 100% (0)">100%</button>'
        '<button id="tb-left" class="ghost" title="左移">◀</button>'
        '<button id="tb-right" class="ghost" title="右移">▶</button>'
        '<button id="tb-clear" class="ghost" title="清除游标">清游标</button>'
        '<button id="tb-all" class="ghost" title="展开全部信号">展开全部</button>'
        '<button id="tb-src" class="ghost" title="双击信号名跳转到 RTL 源码 (Get Source)">⌗ 源码</button>'
        '<input id="filter" type="text" placeholder="过滤信号名…" />'
        '<span id="win"></span><span id="cursors"></span>'
        "</div>"
        '<div id="stage">'
        '<svg id="wave-svg" viewBox="0 0 1000 60" width="1000" height="60" '
        'preserveAspectRatio="none" role="img">'
        f"<title>{safe_title}</title>"
        '<g id="g-ruler"></g><g id="g-names"></g><g id="g-waves"></g>'
        '<g id="g-select"></g><g id="g-cursors"></g>'
        "</svg>"
        '<div id="tip"></div>'
        "</div>"
        '<div id="hint">滚轮缩放（Shift+滚轮平移）· 拖拽平移 · Shift+拖拽框选放大 · '
        '点击放游标 A / Shift+点击放游标 B · 点击信号名折叠 · 双击信号名跳 RTL 源码 · 悬停信号名读值 · '
        '双击波形/F 全览 · 离线渲染（timescale: ' + ts + '）</div>'
        "</div>"
        f'<script id="wave-data" type="application/json">{data}</script>'
        f"<noscript>{fallback}</noscript>"
        f"<script>{_VIEWER_JS}</script>"
        "</body></html>\n"
    )


def render_file(vcd_path: str, out_html: str,
                title: str = "") -> str:
    """Parse a VCD on disk and write a standalone HTML waveform next to it."""
    with open(vcd_path, "r", encoding="utf-8", errors="replace") as fh:
        trace = parse_vcd(fh.read())
    parent = os.path.dirname(os.path.abspath(out_html))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_html, "w", encoding="utf-8") as fh:
        fh.write(render_html(trace, title=title or
                             os.path.basename(vcd_path)))
    return out_html
