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
"""Verdi-style debug workbench data layer (UVM + VCD + RTL source linkage).

Pure Python, stdlib only (+ ``svstudio.waveform`` for VCD parsing). It never
launches a simulator or touches a socket: ``webapp.Handler`` owns the adapter
invocation and this module turns real simulation artifacts (VCD + UVM log +
project RTL) into the structured data a GUI debugger needs:

  * source index (module / interface / class / instance -> file:line)
  * VCD scope -> RTL source resolution ("Get Source" on a waveform double-click)
  * UVM phase / config-DB / transaction / message extraction
  * deterministic time-stepping over VCD + UVM events with breakpoints

For the interactive console, ``compile_option_args`` / ``run_option_args``
translate the user's free-form txt options into adapter-compatible options.
"""

from __future__ import annotations

import bisect
import os
import re
import shlex
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .waveform import VcdTrace

SOURCE_EXTS = (".sv", ".svh", ".v", ".vh")
_SKIP_DIRS = frozenset((".git", ".svn", "node_modules", "__pycache__",
                       "obj_dir", ".pytest-tmp", "sim", "work"))

_MODULE_RE = re.compile(
    r"^\s*(?:virtual\s+)?(?:module|macromodule|interface|program)\s+([A-Za-z_]\w*)",
    re.MULTILINE)
_CLASS_RE = re.compile(r"^\s*(?:virtual\s+)?class\s+([A-Za-z_]\w*)", re.MULTILINE)
_INSTANCE_RE = re.compile(
    r"^\s*([A-Za-z_]\w*)\s*(?:#\s*\([^;]*?\))?\s+([A-Za-z_]\w*)\s*(?:\([^;]*?\))?\s*;",
    re.MULTILINE)
_DECL_RE = re.compile(
    r"\b(?:reg|logic|wire|bit|input|output|inout|localparam|parameter|enum|struct)\b[^;]*?\b([A-Za-z_]\w*)\b")
_UVM_SEVERITY_RE = re.compile(r"\bUVM_(INFO|WARNING|ERROR|FATAL)\b")
_UVM_TIME_RE = re.compile(r"@\s*(\d+)(?:\s*(?:ns|ps|us|ms|s))?\b")
_UVM_COMPONENT_RE = re.compile(r"\[([^\]]+)\]")
_UVM_ERROR_COUNT_RE = re.compile(r"^UVM_(ERROR|FATAL)\s*:\s*(\d+)\s*$", re.MULTILINE)


# --- free-form compile / run options ---------------------------------------
def split_options(text: Any) -> List[str]:
    """Split a user-entered txt option block into argv tokens.

    Supports one option per line, arbitrary whitespace, single/double quotes
    and ``#`` line comments; a missing closing quote degrades to plain split
    instead of crashing the compile/run request.
    """
    raw = str(text or "")
    if not raw.strip():
        return []
    try:
        return [tok for tok in shlex.split(raw, comments=True, posix=True) if tok]
    except ValueError:
        out: List[str] = []
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            out.extend(line.split())
        return out


def compile_option_args(tokens: Iterable[str]) -> Tuple[List[str], List[str]]:
    """Return ``(defines, extra_args)`` for the Verilator adapter.

    ``-DFOO`` / ``+define+FOO`` are routed to ``verilator_defines`` (the
    adapter prepends ``+define+`` itself); everything else is passed verbatim
    as ``verilator_extra_args``.
    """
    defines: List[str] = []
    extra: List[str] = []
    for tok in tokens:
        s = str(tok)
        if s.startswith("+define+"):
            defines.extend(p for p in s[len("+define+"):].split("+") if p)
        elif s.startswith("-D") and len(s) > 2:
            defines.append(s[2:])
        else:
            extra.append(s)
    return defines, extra


def run_option_args(tokens: Iterable[str]) -> List[str]:
    """Verbatim runtime arguments (plusargs / simulator switches)."""
    return [str(t) for t in tokens if str(t)]


def debug_compile_opts(opts: Dict[str, Any], compile_options: Any = "") -> Dict[str, Any]:
    """Merge user compile txt into adapter opts and enable debug tracing."""
    out = dict(opts or {})
    defines, extra = compile_option_args(split_options(compile_options))
    out["verilator_defines"] = list(out.get("verilator_defines") or []) + defines
    # Use tracing + timing elaboration (needed for VCD + UVM phase/config
    # trace). Deliberately NOT Verilator's internal `--debug` build: that
    # switches to verilator_bin_dbg with AST dumps and stricter warnings,
    # which breaks normal projects without adding HDL debug visibility.
    debug_flags = ["--trace", "--timing"]
    cur = [str(a) for a in (out.get("verilator_extra_args") or [])]
    for flag in debug_flags:
        if flag not in cur and flag not in extra:
            cur.append(flag)
    out["verilator_extra_args"] = cur + extra
    out["trace"] = True
    out["timing"] = True
    # Compile the SVStudio Verilator fork's HDL pause/reverse API into the
    # debug binary (--vpi --public-flat-rw via the adapter), so GUI Debug can
    # attach a real interactive live session on this exact artifact.
    out["pause_api"] = True
    return out


def debug_run_opts(opts: Dict[str, Any], run_options: Any = "") -> Dict[str, Any]:
    """Merge user run txt into adapter opts and enable UVM trace plusargs."""
    out = dict(opts or {})
    user = run_option_args(split_options(run_options))
    trace = ["+UVM_PHASE_TRACE", "+UVM_CONFIG_DB_TRACE"]
    args = [a for a in trace if a not in user] + user
    out["run_args"] = list(out.get("run_args") or []) + args
    return out


# --- RTL source index -------------------------------------------------------
def _iter_sources(root: str) -> List[Tuple[str, str]]:
    """Return ``(rel_path, text)`` for every readable RTL file under root."""
    out: List[Tuple[str, str]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS
                             and not d.startswith("."))
        for name in sorted(filenames):
            if not name.lower().endswith(SOURCE_EXTS):
                continue
            full = os.path.join(dirpath, name)
            try:
                if os.path.getsize(full) > 2 * 1024 * 1024:
                    continue
                with open(full, "r", encoding="utf-8", errors="replace") as fh:
                    out.append((os.path.relpath(full, root).replace("\\", "/"),
                                fh.read()))
            except OSError:
                continue
    return out


def index_sources(root: str) -> Dict[str, Any]:
    """Build module / class / instance -> ``file:line`` index for a project."""
    modules: Dict[str, Dict[str, Any]] = {}
    instances: Dict[str, str] = {}
    decls: Dict[str, List[Dict[str, Any]]] = {}
    if not root or not os.path.isdir(root):
        return {"modules": modules, "instances": instances, "decls": decls,
                "files": []}
    files = _iter_sources(root)
    for rel, text in files:
        for m in _MODULE_RE.finditer(text):
            name = m.group(1)
            if name not in modules:
                modules[name] = {"file": rel,
                                 "line": text.count("\n", 0, m.start(1)) + 1}
        for m in _CLASS_RE.finditer(text):
            name = m.group(1)
            if name not in modules:
                modules[name] = {"file": rel,
                                 "line": text.count("\n", 0, m.start(1)) + 1}
        for m in _INSTANCE_RE.finditer(text):
            typ, inst = m.group(1), m.group(2)
            if typ not in ("endmodule", "endclass", "endinterface", "begin", "end"):
                instances.setdefault(inst, typ)
        for m in _DECL_RE.finditer(text):
            name = m.group(1)
            if name in ("begin", "end", "else", "return"):
                continue
            decls.setdefault(name, []).append({
                "file": rel, "line": text.count("\n", 0, m.start(1)) + 1})
    return {"modules": modules, "instances": instances, "decls": decls,
            "files": [rel for rel, _ in files]}


def resolve_signal_source(root: str, signal: str,
                          source_index: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Resolve a VCD scope path (e.g. ``tb.u_dut.clk``) to RTL ``file:line``.

    Scope names in Verilator/Verdi VCDs are either module names or instance
    names; we try both from the most specific scope down to the root, then
    refine to the leaf signal's declaration when available.
    """
    idx = source_index if source_index is not None else index_sources(root)
    parts = [p for p in str(signal or "").split(".") if p]
    if not parts:
        return None
    leaf = parts[-1]
    scopes = parts[:-1] or parts
    hit: Optional[Dict[str, Any]] = None
    for i in range(len(scopes), 0, -1):
        name = scopes[i - 1]
        mod = idx["instances"].get(name) or name
        if mod in idx["modules"]:
            hit = dict(idx["modules"][mod])
            hit["module"] = mod
            hit["instance"] = name
            break
    decls = idx["decls"].get(leaf) or []
    if decls:
        # Prefer a declaration in the file of the resolved scope.
        chosen = next((d for d in decls if hit and d["file"] == hit["file"]), decls[0])
        return {"file": chosen["file"], "line": chosen["line"],
                "module": hit.get("module", "") if hit else "",
                "instance": hit.get("instance", "") if hit else "",
                "signal": leaf}
    if hit:
        hit["signal"] = leaf
        return hit
    return None


def build_hierarchy(trace: VcdTrace,
                    source_index: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Build a nested instance tree from the VCD signal scope names."""
    idx = source_index or {}
    roots: Dict[str, Dict[str, Any]] = {}
    for sig in trace.signals:
        parts = [p for p in sig.name.split(".") if p]
        if not parts:
            continue
        level = roots
        path: List[str] = []
        for part in parts[:-1]:
            path.append(part)
            key = ".".join(path)
            node = level.get(part)
            if node is None:
                mod = idx.get("instances", {}).get(part) or part
                src = idx.get("modules", {}).get(mod, {})
                node = {"name": part, "path": key, "module": mod,
                        "file": src.get("file", ""), "line": src.get("line", 0),
                        "signals": [], "children": {}}
                level[part] = node
            level = node["children"]
        leaf = parts[-1]
        parent_path = ".".join(parts[:-1])
        level.setdefault("__signals__", {"path": parent_path, "names": []})
        level["__signals__"]["names"].append(sig.name)

    def finalise(nodes: Dict[str, Any]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        holder = nodes.get("__signals__")
        for node in nodes.values():
            if not isinstance(node, dict) or "children" not in node:
                continue
            children = finalise(node.pop("children"))
            if holder:
                node["signals"] = holder["names"]
            node["children"] = children
            out.append(node)
        return out

    return finalise(roots)


# --- UVM log analysis -------------------------------------------------------
def parse_uvm_log(text: str) -> Dict[str, Any]:
    """Extract UVM test, phases, config DB, transactions and messages."""
    phases: List[Dict[str, Any]] = []
    config: List[Dict[str, Any]] = []
    messages: List[Dict[str, Any]] = []
    transactions: List[Dict[str, Any]] = []
    test = ""
    last_time = 0
    summary_line = False
    errors = fatals = 0

    for line in str(text or "").splitlines():
        tm = _UVM_TIME_RE.search(line)
        t = int(tm.group(1)) if tm else last_time
        if tm:
            last_time = t
        sev = _UVM_SEVERITY_RE.search(line)
        comp = _UVM_COMPONENT_RE.search(line)
        comp_name = comp.group(1) if comp else ""
        if not test:
            mt = re.search(r"\+UVM_TESTNAME=([A-Za-z_]\w*)", line)
            if mt:
                test = mt.group(1)
            else:
                mt = re.search(r"Running test\s*:?\s*([A-Za-z_]\w*)", line)
                if mt and mt.group(1) != "test":
                    test = mt.group(1)
        if line.startswith("--- UVM Report Summary ---"):
            summary_line = True
        if summary_line:
            mc = _UVM_ERROR_COUNT_RE.match(line.strip())
            if mc:
                if mc.group(1) == "ERROR":
                    errors = int(mc.group(2))
                else:
                    fatals = int(mc.group(2))
            continue
        if "UVM/PHASE" in line or "[PHASE]" in line or "phase started" in line.lower():
            phases.append({"time": t, "text": line.strip(), "component": comp_name})
        if "UVM/CONFIGDB" in line or "config_db" in line.lower():
            config.append({"time": t, "text": line.strip()})
        if re.search(r"\b(start_item|finish_item|get_next_item|item_done|uvm_transaction)\b", line):
            transactions.append({"time": t, "text": line.strip()})
        if sev:
            level = sev.group(1)
            messages.append({"time": t, "severity": level,
                             "component": comp_name, "text": line.strip()})
            if level == "ERROR":
                errors += 1
            elif level == "FATAL":
                fatals += 1
    return {
        "test": test,
        "phases": phases[:4000],
        "config": config[:4000],
        "transactions": transactions[:4000],
        "messages": messages[:8000],
        "errors": errors,
        "fatals": fatals,
        "verdict": (errors == 0 and fatals == 0 and bool(summary_line)),
    }


# --- interactive time-stepping state ----------------------------------------
class DebugState:
    """Deterministic replay/step engine over VCD + UVM events."""

    def __init__(self, trace: VcdTrace, uvm: Dict[str, Any],
                 source_index: Optional[Dict[str, Any]] = None,
                 root: str = ""):
        self.trace = trace
        self.uvm = uvm
        self.root = root
        self.source_index = source_index if source_index is not None else index_sources(root)
        self.hierarchy = build_hierarchy(trace, self.source_index)
        self.signals = trace.signals
        self.times = [s.changes[0][0] for s in self.signals if s.changes]
        all_t = set(self.times)
        for key in ("phases", "config", "transactions", "messages"):
            for ev in uvm.get(key) or []:
                all_t.add(int(ev.get("time") or 0))
        self.events = sorted(all_t)[:20000]
        self.end_time = max(trace.end_time, self.events[-1] if self.events else 1, 1)

    def _value_at(self, sig, t: int) -> str:
        changes = sig.changes
        if not changes:
            return "x"
        i = bisect.bisect_right([c[0] for c in changes], t) - 1
        return changes[max(0, i)][1] if i >= 0 else changes[0][1]

    def _hit(self, b: Dict[str, Any], t: int, values: Dict[str, str]) -> Optional[Dict[str, Any]]:
        kind = str(b.get("kind") or "time")
        if kind == "time":
            return b if int(b.get("time", -1)) == t else None
        if kind == "signal":
            name = str(b.get("signal") or "")
            want = str(b.get("value") or "")
            if values.get(name) == want and any(c[0] == t for c in
                                                next((s.changes for s in self.signals
                                                      if s.name == name), [])):
                return b
            return None
        if kind == "severity":
            sev = str(b.get("severity") or "ERROR")
            hits = [m for m in self.uvm.get("messages", [])
                    if m["time"] == t and m.get("severity") == sev]
            return dict(b, messages=hits[:5]) if hits else None
        if kind == "phase":
            want = str(b.get("phase") or "").lower()
            hits = [p for p in self.uvm.get("phases", [])
                    if p["time"] == t and want in p.get("text", "").lower()]
            return dict(b, phases=hits[:5]) if hits else None
        return None

    def state_at(self, t: int, breakpoints: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        t = max(0, min(self.end_time, int(t)))
        values = {s.name: self._value_at(s, t) for s in self.signals}
        phases = [p for p in self.uvm.get("phases", []) if p["time"] <= t]
        messages = [m for m in self.uvm.get("messages", []) if m["time"] <= t]
        errors = sum(1 for m in messages if m.get("severity") in ("ERROR", "FATAL"))
        hits = [h for h in (self._hit(b, t, values) for b in (breakpoints or [])) if h]
        return {
            "time": t,
            "end_time": self.end_time,
            "signals": values,
            "phase": phases[-1]["text"] if phases else "",
            "messages": messages[-120:],
            "errors": errors,
            "hits": hits,
        }

    def step(self, action: str, current: int,
             breakpoints: Optional[List[Dict[str, Any]]] = None,
             target: Optional[int] = None) -> Dict[str, Any]:
        ev = self.events
        t = max(0, min(self.end_time, int(current)))
        a = str(action or "next_event")
        if a == "first" or a == "restart":
            t = 0
        elif a == "last" or a == "finish":
            t = self.end_time
        elif a == "run_to" and target is not None:
            t = max(0, min(self.end_time, int(target)))
        elif a == "next_event":
            nxt = [x for x in ev if x > t]
            t = nxt[0] if nxt else self.end_time
        elif a == "prev_event":
            prv = [x for x in ev if x < t]
            t = prv[-1] if prv else 0
        elif a == "next_change":
            nxt = [x for x in self.times if x > t]
            t = nxt[0] if nxt else self.end_time
        elif a == "continue":
            bps = breakpoints or []
            nxt = [x for x in ev if x > t]
            hit_at = None
            for x in nxt:
                vals = {s.name: self._value_at(s, x) for s in self.signals}
                if any(self._hit(b, x, vals) for b in bps):
                    hit_at = x
                    break
            t = hit_at if hit_at is not None else self.end_time
        else:
            t = max(0, min(self.end_time, t))
        out = self.state_at(t, breakpoints)
        out["action"] = a
        return out

    def summary(self) -> Dict[str, Any]:
        return {
            "end_time": self.end_time,
            "events": len(self.events),
            "signal_count": len(self.signals),
            "hierarchy": self.hierarchy,
            "uvm": self.uvm,
            "source_index": {
                "modules": self.source_index.get("modules", {}),
                "instances": self.source_index.get("instances", {}),
            },
            "signals": [s.name for s in self.signals][:4000],
        }
