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
"""Standalone web IDE backend for svstudio.

A small, dependency-free HTTP server (stdlib only) that exposes the engine,
metrics, graph and recommendation features over a REST API and serves the
static frontend from ``svstudio/web``. Launch it via ``svstudio gui``
(see :mod:`svstudio.desktop` for the native-window wrapper).

Endpoints
---------
* ``POST /api/open``     ``{root}``                         load a project
* ``GET  /api/tree``                                            file tree
* ``GET  /api/file?path=``                                      file content
* ``POST /api/rename``   ``{file, line, col, newName}``         rename (records history)
* ``POST /api/rename_preview`` ``{file, line, col, newName}``    rename diff preview (no write)
* ``POST /api/extract``  ``{file, start, end, newName}``        extract variable
* ``GET  /api/metrics``                                          complexity report
* ``GET  /api/graph``                                            design graph (before)
* ``POST /api/recommend``                                        refactoring recommendations
* ``GET  /api/history?db=``                                      refactor history
* ``POST /api/undo``    ``{db, run}``                            undo a run
* ``GET  /api/search?q=&ext=&case=&max=``                       full-text search across project
* ``GET/POST /api/pane/snapshot``                                   detached-pane content
* ``GET/POST /api/pane/event``, ``GET /api/pane/events``             main <-> pane window bus
"""

from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse, parse_qs

from . import debug as svdebug
from . import pane_bus
from .analysis import analyze_project, summarize
from .engine import SVEngine
from .graph import build_graph, graph_diff
from .history import HistoryStore
from .index import SymbolIndex
from .core.services import definition_at
from .diagnostics import collect_diagnostics
from .project_config import ProjectConfig
from .user_settings import UserSettings
from .refactor import Project, rename_at, undo_run
from .recommend import recommend_project, recommend_to_json
from .util import norm_path, read_text, write_text
from .waveform import parse_vcd, render_html


def _web_dir() -> str:
    # When frozen by PyInstaller the web assets are unpacked under sys._MEIPASS.
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cand = os.path.join(base, "svstudio", "web")
        if os.path.isdir(cand):
            return cand
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


WEB_DIR = _web_dir()

# in-memory project state (single-user local tool)
STATE: Dict[str, Any] = {"root": None, "project": None, "db": None, "config": None, "index": None}
# The running server, so /api/shutdown can stop it, and whether stopping it
# should also end the process (desktop launchers say yes; tests say no).
STATE["server"] = None
STATE["exit_on_shutdown"] = False
# Regression run jobs (async, cancellable). Keyed by job_id; enables the
# "停止回归" menu action to actually interrupt a running regression instead
# of being a silent no-op.
REGRESS_JOBS: Dict[str, Any] = {}


def _run_regress_job(job_id, list_path, reg_opts):
    """Run a regression in a background thread; honor a cancel request."""
    job = REGRESS_JOBS.get(job_id)
    try:
        rep = _suite().regress(list_path, reg_opts)
        rep["mode"] = reg_opts.get("mode", "local")
        try:
            from .regress_report import write_report

            rep["report_path"] = write_report(rep, STATE["root"])
            rep["report_url"] = "/api/regress_report"
        except Exception:
            pass
        if job is not None:
            if job["cancel"].is_set():
                rep["cancelled"] = True
                job["status"] = "cancelled"
            else:
                job["status"] = "done"
            job["result"] = rep
    except Exception as exc:
        if job is not None:
            job["status"] = "error"
            job["result"] = {"error": str(exc)}

# Lazy suite spine (shared across delivery surfaces). Built once so the
# Simulator/Waveform adapters are discovered from the REGISTRY.
_SUITE = None
# Optional composition-root hook (set by StudioApp.start_server): builds the
# suite with tools.toml-resolved adapters even when a project is opened later
# through POST /api/open (not only via `--root` at startup).
_SUITE_FACTORY = None


def set_suite_factory(fn) -> None:
    global _SUITE_FACTORY
    _SUITE_FACTORY = fn


def _suite():
    global _SUITE
    if _SUITE is None:
        if _SUITE_FACTORY is not None:
            _SUITE = _SUITE_FACTORY(STATE.get("root"))
        else:
            from .suite import SVStudio

            _SUITE = SVStudio(root=STATE.get("root"))
    return _SUITE


def _toolresult(res):
    """Serialize a ToolResult to a JSON-friendly dict."""
    return {
        "ok": res.ok,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "exit_code": res.exit_code,
        "data": res.data,
        "error": res.error,
    }


def _persist_sim_log(root, res, opts):
    """Write the simulation transcript into the project for the log viewer.

    Prefers ``sim/logs/`` when the project already uses it, then ``logs/``,
    else the project root. The file name is stable per test/top so reruns
    overwrite the previous log instead of piling up files. Returns the
    project-relative path (forward slashes) or ``""``.
    """
    if not root:
        return ""
    data = getattr(res, "data", None) or {}
    sim_out = data.get("log") or ""
    err_out = getattr(res, "stderr", "") or ""
    if not sim_out and not err_out:
        # Some adapters only populate stage transcripts; use the simulate stage.
        for st in reversed(data.get("stages") or []):
            if st.get("name") == "simulate":
                sim_out = st.get("stdout") or ""
                err_out = st.get("stderr") or ""
                break
    if not sim_out and not err_out:
        return ""
    text = sim_out
    if err_out.strip():
        if text and not text.endswith("\n"):
            text += "\n"
        text += err_out
    subdir = ""
    for cand in (os.path.join("sim", "logs"), "logs"):
        if os.path.isdir(os.path.join(root, cand)):
            subdir = cand
            break
    stem = str(opts.get("uvm_test") or opts.get("test") or opts.get("top")
               or opts.get("prefix") or "simulate")
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem).strip("._") or "simulate"
    name = "%s_sim.log" % stem
    try:
        dest_dir = os.path.join(root, subdir) if subdir else root
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, name)
        with open(dest, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return os.path.relpath(dest, root).replace(os.sep, "/")
    except OSError:
        return ""


def _build_log_envelope(res, suite, files, opts):
    """``_toolresult`` plus the context the build console needs to show a log.

    A clean ``iverilog`` compile prints nothing at all, so a transcript built
    purely from stdout/stderr would still read as a bare "success". The
    envelope therefore also carries *what* was run: the resolved simulator and
    the exact source list handed to it — one line per file in the console.
    """
    payload = _toolresult(res)
    root = STATE.get("root") or ""
    rels = []
    for f in files or []:
        try:
            rels.append(os.path.relpath(f, root) if root else f)
        except ValueError:  # different drive on Windows -- keep it absolute
            rels.append(f)
    data = dict(payload.get("data") or {})
    data.setdefault("files", rels)
    data.setdefault("simulator", _simulator_label(suite))
    data.setdefault("verbose", bool(opts.get("verbose")))
    payload["data"] = data
    return payload


def _simulator_label(suite):
    """Human name of the simulator that actually ran (not just the pin)."""
    try:
        sim = suite.resolved_simulator()
    except Exception:  # pragma: no cover - defensive; never break a build log
        sim = None
    return sim or ""


# --- extension context bridge -------------------------------------------
# The running IDE (`StudioApp.load_extensions`) injects its ExtensionContext
# here so the HTTP backend can expose registered commands/views to the
# frontend. Extensions NEVER reach the web layer directly; they contribute
# through this frozen port -- keeping the trunk decoupled (INTERFACES.md §3).
_EXT_CTX = None


def set_extension_context(ctx) -> None:
    global _EXT_CTX
    _EXT_CTX = ctx


def _extension_route(method: str, path: str):
    """Return the extension-contributed Route for ``(method, path)`` or None.

    Extensions own their HTTP endpoints through the frozen ``register_route``
    port (INTERFACES.md §3); the trunk holds no hardcoded backend import. The
    web handler dispatches to a registered route before the built-in ones, so a
    feature (e.g. AI Chat) plugs in -- or overrides -- a route with zero trunk
    changes.
    """
    if _EXT_CTX is None:
        return None
    return _EXT_CTX.get_route(method, path)


def _extension_manifest():
    """Serialize registered extension commands/views for the frontend.

    Command ``run`` callables and view ``factory`` callables are NOT sent over
    the wire; only their metadata + the (JSON-serializable) view payload are,
    so the IDE shell can render extension-contributed views generically.
    """
    if _EXT_CTX is None:
        return {"commands": [], "views": {}}
    commands = [
        {"id": c.id, "title": c.title}
        for c in (_EXT_CTX.commands or {}).values()
    ]
    views = {}
    for v in (_EXT_CTX.views or {}).values():
        payload = None
        try:
            payload = v.factory(_EXT_CTX)
        except Exception:
            payload = None
        views[v.id] = {"id": v.id, "title": v.title, "payload": payload}
    return {"commands": commands, "views": views}


def load_project(root: str) -> Dict[str, Any]:
    global _SUITE
    # Drop any previously-shared suite so the next _suite() call rebinds to
    # this project's root. Prevents cross-project / cross-test leakage when a
    # StudioApp had exported its suite into this module global.
    _SUITE = None
    root = norm_path(os.path.abspath(root))
    project = Project.load(root)
    project.engine = SVEngine(backend="auto")
    db = os.path.join(root, ".svstudio_history.db")
    STATE["root"] = root
    STATE["project"] = project
    STATE["db"] = db
    STATE["config"] = ProjectConfig.load(root)
    # Build the cross-file semantic index (L2) for diagnostics / hover.
    try:
        index = SymbolIndex()
        index.build(root)
        STATE["index"] = index
    except Exception:
        STATE["index"] = None
    # When a composition root installed a suite factory, honor the project's
    # pinned simulator immediately (same behaviour as StudioApp.load_project).
    if _SUITE_FACTORY is not None and STATE["config"].simulator:
        try:
            _suite().select_simulator(STATE["config"].simulator)
        except Exception:
            pass
    # Index top-level .svstudio project descriptors so the IDE can associate
    # the folder with its project file automatically on open.
    project_files = []
    try:
        for name in sorted(os.listdir(root)):
            full = os.path.join(root, name)
            if os.path.isfile(full) and name.lower().endswith(".svstudio"):
                project_files.append(name)
    except OSError:
        pass
    return {"root": root, "files": len(project.files),
            "project_files": project_files}


def _tree(root: str, base: str, depth: int = 0):
    out = []
    try:
        entries = sorted(os.listdir(root))
    except OSError:
        return out
    for name in entries:
        if name.startswith(".") and name != ".":
            if name in (".svstudio_history.db",):
                continue
        full = os.path.join(root, name)
        rel = os.path.relpath(full, base)
        if os.path.isdir(full):
            out.append({"name": name, "path": rel, "type": "dir",
                        "children": _tree(full, base, depth + 1)})
        elif name.lower().endswith((".sv", ".svh", ".v", ".vh")):
            out.append({"name": name, "path": rel, "type": "file"})
        elif depth == 0 and name.lower().endswith(".svstudio"):
            # Top-level project descriptor files are indexed alongside sources.
            out.append({"name": name, "path": rel, "type": "file",
                        "kind": "project"})
    return out


def _safe_path(root: str, rel: str) -> Optional[str]:
    full = norm_path(os.path.abspath(os.path.join(root, rel)))
    if os.path.commonpath([norm_path(os.path.abspath(root)), full]) != norm_path(os.path.abspath(root)):
        return None
    return full


# ---- project config helpers (Option 1: real config persistence) ----
def _resolve_files(cfg):
    """Files to compile/simulate: configured filelist, else whole project."""
    if cfg and cfg.filelist:
        root = STATE.get("root") or ""
        out = []
        for rel in cfg.filelist:
            full = norm_path(os.path.join(root, rel)) if not os.path.isabs(rel) else norm_path(rel)
            out.append(full)
        if out:
            return out
    return list(STATE["project"].files)


def _merge_sim_opts(cfg, opts):
    """Merge persisted simulator params under the caller-supplied opts."""
    merged = dict((cfg.sim_params if cfg and cfg.sim_params else {}))
    merged.update(opts or {})
    return merged


def _apply_free_options(data, opts):
    """Merge free-form compile_options / run_options txt into adapter opts."""
    data = data or {}
    compile_options = data.get("compile_options")
    if compile_options:
        defines, extra = svdebug.compile_option_args(
            svdebug.split_options(compile_options))
        opts["verilator_defines"] = list(opts.get("verilator_defines") or []) + defines
        opts["verilator_extra_args"] = list(opts.get("verilator_extra_args") or []) + extra
    run_options = data.get("run_options")
    if run_options:
        opts["run_args"] = list(opts.get("run_args") or []) + svdebug.run_option_args(
            svdebug.split_options(run_options))
    return opts


# --- Git helpers (used by /api/git/diff) ----------------------------------
def _git(args):
    """Run a git subcommand, return stdout (empty string on failure)."""
    try:
        proc = subprocess.run(
            ["git", *args], capture_output=True, text=True, timeout=30
        )
        return proc.stdout
    except Exception:
        return ""


_GIT_STATUS_LABELS = {
    "M": "修改", "A": "新增", "D": "删除", "R": "重命名",
    "C": "复制", "U": "冲突", "??": "未跟踪",
}


def _status_label(xy: str) -> str:
    return _GIT_STATUS_LABELS.get(xy.strip(), xy.strip() or "修改")


def _count_diff(diff: str):
    """Count added/removed lines in a unified diff body (ignores the +/-++/--- headers)."""
    add = dele = 0
    for line in diff.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            add += 1
        elif line.startswith("-"):
            dele += 1
    return add, dele


# File types scanned by the project-wide search ("在项目中查找").
SEARCH_EXTS = (".sv", ".svh", ".v", ".vh")


def _walk_sources(root: str):
    """Yield relative paths of source files, skipping hidden directories.

    Mirrors the file filter used by :func:`_tree` but returns a flat list of
    relative paths rather than a nested tree.
    """
    for dirpath, dirnames, filenames in os.walk(root):
        # Never descend into hidden dirs (e.g. .git, .svn).
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.lower().endswith(SEARCH_EXTS):
                yield os.path.relpath(os.path.join(dirpath, name), root)


def _search(root: str, query: str, case_sensitive: bool = False,
            ext_filter: Optional[str] = None, max_results: int = 2000):
    """Case-insensitive (default) substring search across project sources.

    Returns a list of ``{path, line, col, text}`` dicts. ``col`` is the
    1-based column of the first match on that line. Results are capped at
    ``max_results`` to keep the payload bounded for large designs.
    """
    if not query:
        return []
    exts = tuple(e.strip().lower() for e in ext_filter.split(",") if e.strip()) \
        if ext_filter else SEARCH_EXTS
    needle = query if case_sensitive else query.lower()
    results = []
    for rel in _walk_sources(root):
        if not rel.lower().endswith(exts):
            continue
        full = os.path.join(root, rel)
        try:
            with open(full, encoding="utf-8", errors="replace") as fh:
                for lineno, line in enumerate(fh, 1):
                    haystack = line if case_sensitive else line.lower()
                    idx = haystack.find(needle)
                    if idx != -1:
                        results.append({
                            "path": rel,
                            "line": lineno,
                            "col": idx + 1,
                            "text": line.rstrip("\n").rstrip("\r"),
                        })
                        if len(results) >= max_results:
                            return results
        except (OSError, UnicodeDecodeError):
            continue
    return results


def _do_replace(text: str, query: str, replacement: str,
                case_sensitive: bool) -> Tuple[str, int]:
    """Replace occurrences of ``query`` in ``text``.

    Returns ``(new_text, count)``. Case-sensitive mode uses a plain substring
    replace; case-insensitive mode uses a regex with ``IGNORECASE`` and a
    literal replacement callback so back-reference sequences in the user's
    replacement text are treated verbatim.
    """
    if case_sensitive:
        count = text.count(query)
        if count == 0:
            return text, 0
        return text.replace(query, replacement), count
    needle = re.escape(query)
    matches = re.findall(needle, text, flags=re.IGNORECASE)
    if not matches:
        return text, 0
    new_text = re.sub(needle, lambda _m: replacement, text, flags=re.IGNORECASE)
    return new_text, len(matches)


def _replace_in_files(root: str, query: str, replacement: str,
                      case_sensitive: bool = False,
                      ext_filter: Optional[str] = None):
    """Replace every occurrence of ``query`` with ``replacement`` across the
    project's source files.

    Returns ``(changed_rel_paths, total_count, old_text_by_rel)``. Only files
    that actually mention the query are touched, and only their previous
    content (for undo history) is captured. Mirrors :func:`_search`'s file
    filter and hidden-directory skipping.
    """
    if not query:
        return [], 0, {}
    exts = tuple(e.strip().lower() for e in ext_filter.split(",") if e.strip()) \
        if ext_filter else SEARCH_EXTS
    changed, total, old_map = [], 0, {}
    for rel in _walk_sources(root):
        if not rel.lower().endswith(exts):
            continue
        full = os.path.join(root, rel)
        try:
            text = read_text(full)
        except (OSError, UnicodeDecodeError):
            continue
        new_text, count = _do_replace(text, query, replacement, case_sensitive)
        if count and new_text != text:
            write_text(full, new_text)
            changed.append(rel)
            total += count
            old_map[rel] = text
    return changed, total, old_map


def _diff_file(old_text: str, new_text: str, name: str) -> Tuple[list, int, int]:
    """Return (diff_lines, added, removed) for one file using unified diff.

    ``diff_lines`` are stripped of the ``---``/``+++`` file headers but keep the
    ``@@`` hunk headers and every context/added/removed line (prefix `` ``,
    ``-``, ``+``). The frontend colors them directly.
    """
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    out, added, removed = [], 0, 0
    for ln in difflib.unified_diff(old_lines, new_lines, fromfile=name, tofile=name):
        if ln.startswith(("--- ", "+++ ")):
            continue
        out.append(ln.rstrip("\n"))
        if ln.startswith("+") and not ln.startswith("+++"):
            added += 1
        elif ln.startswith("-") and not ln.startswith("---"):
            removed += 1
    return out, added, removed


def _rename_preview(engine, project, cursor_file: str, row: int, col: int,
                    new_name: str) -> dict:
    """Cross-file rename *preview* — no disk write (``apply=False``).

    Returns a structured diff the UI can render before the user confirms:
    ``{changed:[{path, added, removed, diff}], summary}``.
    """
    result = rename_at(engine, project, cursor_file, row, col, new_name, apply=False)
    changed = []
    for f, new_text in result.changed_files.items():
        rel = os.path.relpath(f, project.root)
        old_text = project.texts.get(f, "")
        diff, added, removed = _diff_file(old_text, new_text, rel)
        changed.append({"path": rel, "added": added, "removed": removed, "diff": diff})
    old = result.target.old_name if result.target else new_name
    summary = (f"重命名 {old} → {new_name} 将影响 {len(changed)} 个文件、"
               f"{sum(c['added'] + c['removed'] for c in changed)} 处变更")
    return {"changed": changed, "summary": summary}


class Handler(BaseHTTPRequestHandler):
    # HTTP/1.1 so keep-alive clients (browsers, VSCode webview, curl) can
    # rely on Content-Length to know when the body ends.
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # silence default logging
        pass

    def _send(self, code: int, payload: Any, ctype: str = "application/json"):
        body = payload if isinstance(payload, (bytes, str)) else json.dumps(payload, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0) or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        p = urlparse(self.path)
        route = p.path
        qs = parse_qs(p.query)
        if route == "/" or route == "/index.html":
            return self._serve_static("index.html")
        if route.startswith("/api/"):
            return self._api_get(route, qs)
        # static asset
        return self._serve_static(route.lstrip("/"))

    def do_POST(self):
        p = urlparse(self.path)
        route = p.path
        data = self._json_body()
        return self._api_post(route, data)

    def do_PUT(self):
        p = urlparse(self.path)
        route = p.path
        data = self._json_body()
        return self._api_put(route, data)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    # ---- static ----
    def _serve_static(self, name: str):
        # prevent path traversal
        path = os.path.normpath(os.path.join(WEB_DIR, name))
        if not path.startswith(os.path.normpath(WEB_DIR)):
            return self._send(403, {"error": "forbidden"})
        if not os.path.isfile(path):
            return self._send(404, {"error": "not found"})
        ctype = "text/html" if name.endswith(".html") else (
            "application/javascript" if name.endswith(".js") else (
                "text/css" if name.endswith(".css") else "application/octet-stream"))
        with open(path, "rb") as fh:
            self._send(200, fh.read(), ctype)

    # ---- API (thin route-table dispatch) -------------------------------
    # Every built-in endpoint is registered in ``_GET_ROUTES`` / ``_POST_ROUTES``
    # / ``_PUT_ROUTES`` below. The dispatch logic is identical across methods:
    #   1. an extension-contributed route wins (pluggable features),
    #   2. else look up the built-in route table,
    #   3. apply the route's guard (None / "root" / "project"),
    #   4. invoke the ``_r_*`` handler which returns (status, body[, ctype]).
    # This replaces the previous 35+ ``if route ==`` god-handler chain so the
    # web backend stays decoupled from individual endpoints (ARCHITECTURE-CORE
    # step 5).
    def _dispatch(self, routes, method, route, payload):
        ext_route = _extension_route(method, route)
        if ext_route is not None:
            return self._send(200, ext_route.handler(_EXT_CTX, payload))
        entry = routes.get(route)
        if entry is None:
            return self._send(404, {"error": "unknown route"})
        require, handler = entry
        if self._guard_failed(require):
            return self._send(400, {"error": "project not opened"})
        result = getattr(self, handler)(payload)
        if len(result) == 3:
            return self._send(result[0], result[1], result[2])
        return self._send(result[0], result[1])

    def _guard_failed(self, require):
        """Mirror the old if-chain guards: a route that needs a project/root
        must not run before one is opened."""
        if require is None:
            return False
        if require == "root" and not STATE.get("root"):
            return True
        if require == "project" and not STATE.get("project"):
            return True
        return False

    def _api_get(self, route, qs):
        return self._dispatch(_GET_ROUTES, "GET", route, qs)

    def _api_post(self, route, data):
        # Chat (and other extension routes) are dispatched before everything
        # else, including the project-open guard, because they must be
        # reachable without an open project. The aichat extension owns
        # /api/chat through the register_route port -- no hardcoded backend.
        return self._dispatch(_POST_ROUTES, "POST", route, data)

    def _api_put(self, route, data):
        return self._dispatch(_PUT_ROUTES, "PUT", route, data)

    # ---- built-in GET route handlers (return (status, body[, ctype])) ----
    def _r_get_status(self, qs):
        return (200, {"ok": True, "root": STATE.get("root")})

    def _r_get_pick_folder(self, qs):
        # The native folder picker is owned by the desktop shell and exposed to
        # the frontend via the js_api object (svstudio.desktop.StudioApi.pick_folder);
        # the frontend calls window.pywebview.api.pick_folder() directly and only
        # falls back here when no native shell is present (pure `svstudio web`
        # server, VSCode/CI, headless). In that context there is no native picker
        # to invoke, so we return root=null and the frontend shows a manual path
        # prompt. We deliberately do NOT call webview.create_file_dialog here:
        # invoked from a worker thread it touches the form's parent.Handle and
        # crashes cross-thread -- exactly the silent-null bug fixed 2026-07-26.
        return (200, {"root": None})

    def _r_get_tree(self, qs):
        if not STATE.get("root"):
            return (400, {"error": "project not opened"})
        return (200, {"tree": _tree(STATE["root"], STATE["root"])})

    def _r_get_file(self, qs):
        rel = qs.get("path", [""])[0]
        full = _safe_path(STATE["root"], rel)
        if not full or not os.path.isfile(full):
            return (404, {"error": "file not found"})
        with open(full, encoding="utf-8", errors="replace") as fh:
            return (200, {"path": rel, "content": fh.read()})

    # ---- waveform + simulation-log viewer (no GTKWave dependency) ----------
    # The standalone GUI cannot shell out to GTKWave (not bundled / sandbox),
    # so these endpoints render a VCD to an inline, self-contained HTML page
    # (svstudio.waveform) and list/read the project's simulation logs. This is
    # the "open waveform library like Verdi -ssf" experience inside the IDE.
    def _resolve_in_root(self, root: str, raw: str):
        """Resolve an absolute or project-relative path, refusing escapes."""
        try:
            if os.path.isabs(raw):
                full = norm_path(os.path.abspath(raw))
            else:
                full = norm_path(os.path.abspath(os.path.join(root, raw)))
            root_abs = norm_path(os.path.abspath(root))
            if os.path.commonpath([root_abs, full]) != root_abs:
                return None
            return full
        except (ValueError, OSError):
            return None

    def _r_get_coverage(self, qs):
        """Verification coverage evidence for the opened project."""
        root = STATE.get("root") or ""
        if not root:
            return (400, {"error": "project not opened"})
        from .coverage import collect_project_coverage
        return (200, collect_project_coverage(root))

    def _r_get_waveform_view(self, qs):
        root = STATE.get("root") or ""
        raw = qs.get("path", [""])[0]
        if not raw:
            return (400, {"error": "missing path"})
        full = self._resolve_in_root(root, raw)
        if not full or not os.path.isfile(full):
            return (404, {"error": "waveform not found: %s" % raw})
        try:
            with open(full, "r", encoding="utf-8", errors="replace") as fh:
                trace = parse_vcd(fh.read())
            html = render_html(trace, title=os.path.basename(full))
            return (200, html, "text/html")
        except Exception as e:  # noqa: BLE001 - surface render failures to client
            return (500, {"error": "failed to render waveform: %s" % e})

    def _r_get_waveform_source(self, qs):
        """Resolve a double-clicked VCD signal to its RTL source file:line."""
        root = STATE.get("root") or ""
        if not root:
            return (400, {"error": "project not opened"})
        signal = qs.get("signal", [""])[0]
        idx = svdebug.index_sources(root)
        hit = svdebug.resolve_signal_source(root, signal, idx)
        if not hit:
            return (404, {"error": "source not found for: " + signal})
        return (200, {"ok": True, "signal": signal, **hit})

    def _r_get_debug_state(self, qs):
        """Time-stepping / breakpoint state of the current debug session."""
        sess = STATE.get("debug")
        if not sess:
            return (400, {"error": "no active debug session"})
        dbg = sess["state"]
        return (200, dbg.step(
            qs.get("action", ["next_event"])[0],
            int(qs.get("time", ["0"])[0] or 0),
            sess["breakpoints"],
            target=int(qs["target"][0]) if qs.get("target") else None,
        ))

    def _r_post_debug_breakpoints(self, data):
        sess = STATE.get("debug")
        if not sess:
            return (400, {"error": "no active debug session"})
        bps = (data or {}).get("breakpoints") or []
        if not isinstance(bps, list):
            return (400, {"error": "breakpoints must be a list"})
        sess["breakpoints"] = [b for b in bps if isinstance(b, dict)]
        return (200, {"ok": True, "count": len(sess["breakpoints"]),
                      "state": sess["state"].state_at(0, sess["breakpoints"])})

    def _r_post_debug_start(self, data):
        """Compile + run with debug/UVM trace flags and build the debug DB."""
        cfg = STATE.get("config")
        root = STATE.get("root") or ""
        if not root:
            return (400, {"error": "project not opened"})
        data = data or {}
        # debug_compile_opts / debug_run_opts own the free-form txt translation
        # here; do NOT pre-merge via _apply_free_options or flags duplicate.
        opts = _merge_sim_opts(cfg, data.get("opts") or {})
        opts.setdefault("project_root", root)
        cwd = opts.get("cwd")
        if not cwd:
            opts["cwd"] = root
        elif not os.path.isabs(cwd):
            opts["cwd"] = norm_path(os.path.join(root, cwd))
        files = _resolve_files(cfg)
        suite = _suite()
        c_opts = svdebug.debug_compile_opts(opts, data.get("compile_options"))
        cres = suite.compile(files, c_opts)
        if not cres.ok:
            return (200, {"ok": False, "stage": "compile",
                          "error": getattr(cres, "stderr", "") or getattr(cres, "stdout", ""),
                          "compile": _toolresult(cres)})
        r_opts = svdebug.debug_run_opts(opts, data.get("run_options"))
        rres = suite.simulate(files, r_opts)
        log_text = ((getattr(rres, "stdout", "") or "")
                    + "\n" + (getattr(rres, "stderr", "") or ""))
        log_rel = _persist_sim_log(root, rres, r_opts)
        log_file = ""
        if log_rel:
            full = os.path.join(root, log_rel)
            if os.path.isfile(full):
                try:
                    with open(full, "r", encoding="utf-8", errors="replace") as fh:
                        log_text = fh.read()
                except OSError:
                    pass
                log_file = full
        wave = (getattr(rres, "data", None) or {}).get("waveform") or ""
        if not wave:
            for st in reversed((getattr(rres, "data", None) or {}).get("stages") or []):
                if st.get("waveform"):
                    wave = st["waveform"]
                    break
        if wave and not os.path.isabs(wave):
            wave = norm_path(os.path.join(root, wave))
        if not wave or not os.path.isfile(wave):
            found = self._scan_ext(root, ".vcd")
            if found:
                def _mt(rel):
                    try:
                        return os.path.getmtime(os.path.join(root, rel))
                    except OSError:
                        return 0.0
                found.sort(key=lambda rel: -_mt(rel))
                wave = norm_path(os.path.join(root, found[0]))
        trace = parse_vcd("")
        if wave and os.path.isfile(wave):
            try:
                with open(wave, "r", encoding="utf-8", errors="replace") as fh:
                    trace = parse_vcd(fh.read())
            except Exception:
                trace = parse_vcd("")
        uvm = svdebug.parse_uvm_log(log_text)
        dbg = svdebug.DebugState(trace, uvm, svdebug.index_sources(root), root)
        STATE["debug"] = {"state": dbg, "breakpoints": [],
                          "waveform": wave, "log_file": log_file}
        wave_rel = (os.path.relpath(wave, root).replace("\\", "/")
                    if wave and os.path.isabs(wave) and root else wave)
        return (200, {
            "ok": rres.ok,
            "stage": "simulate",
            "waveform": wave_rel,
            "log_file": log_rel,
            "log": log_text[-40000:],
            "artifact": (getattr(cres, "data", None) or {}).get("artifact", ""),
            "compile_cmd": (getattr(cres, "data", None) or {}).get("command", ""),
            "sim_cmd": (getattr(rres, "data", None) or {}).get("command", ""),
            "summary": dbg.summary(),
            "state": dbg.state_at(0),
            "error": getattr(rres, "stderr", "") if not rres.ok else "",
        })

    def _r_get_waveform_list(self, qs):
        root = STATE.get("root") or ""
        if not root:
            return (400, {"error": "project not opened"})
        files = self._scan_ext(root, ".vcd")
        return (200, {"waveforms": files})

    def _r_get_logs_list(self, qs):
        root = STATE.get("root") or ""
        if not root:
            return (400, {"error": "project not opened"})
        files = self._scan_ext(root, ".log")
        # Newest first: after a simulation the freshly written log is what the
        # user expects to see in the log viewer, not an old archived run.
        def _mtime(rel):
            try:
                return os.path.getmtime(os.path.join(root, rel))
            except OSError:
                return 0.0
        files.sort(key=lambda rel: (-_mtime(rel), rel))
        return (200, {"logs": files})

    def _r_get_logs_read(self, qs):
        root = STATE.get("root") or ""
        raw = qs.get("path", [""])[0]
        full = self._resolve_in_root(root, raw)
        if not full or not os.path.isfile(full):
            return (404, {"error": "log not found: %s" % raw})
        try:
            with open(full, "r", encoding="utf-8", errors="replace") as fh:
                content = fh.read()
            return (200, {"path": raw, "content": content})
        except Exception as e:  # noqa: BLE001
            return (500, {"error": str(e)})

    @staticmethod
    def _scan_ext(root: str, ext: str):
        skip = {".venv", "node_modules", "_vobj", "_vobj_trace", "_vgen",
                "_vgen_trace", "work", "dist", "build", ".git", "__pycache__"}
        out = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames
                           if d not in skip and not d.endswith(".egg-info")]
            for fn in filenames:
                if fn.lower().endswith(ext):
                    rel = os.path.relpath(os.path.join(dirpath, fn), root)
                    out.append(rel.replace(os.sep, "/"))
        out.sort()
        return out

    def _r_get_definition(self, qs):
        """ctags-style go-to-definition.

        Query: ``?file=<rel>&line=<1-based>&col=<1-based>``.
        Returns ``{found:false}`` or ``{found:true, file:<rel>, line, col}``.
        """
        root = STATE.get("root")
        index = STATE.get("index")
        project = STATE.get("project")
        if not root or index is None or project is None:
            return (400, {"error": "project not opened"})
        rel = qs.get("file", [""])[0]
        fpath = _safe_path(root, rel)
        if not fpath or not os.path.isfile(fpath):
            return (400, {"error": "file required"})
        try:
            line = int(qs.get("line", ["1"])[0])
            col = int(qs.get("col", ["1"])[0])
        except (TypeError, ValueError):
            return (400, {"error": "invalid line/col"})
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            return (404, {"error": "file not found"})
        loc = definition_at(project.engine, index, text, fpath, line, col)
        if loc is None:
            return (200, {"found": False})
        # Project-relative path so the frontend openFile() round-trips through
        # /api/file (_safe_path) like every other navigation in the IDE.
        rel_found = os.path.relpath(loc.file, root)
        return (200, {"found": True, "file": rel_found,
                      "line": loc.line, "col": loc.col})

    def _r_get_metrics(self, qs):
        if not STATE.get("project"):
            return (400, {"error": "project not opened"})
        metrics = analyze_project(STATE["project"].texts)
        out = {}
        for f, fm in metrics.items():
            out[f] = {
                "scopes": [s.__dict__ for s in fm.scopes],
                "file_cc": fm.file_cc, "file_nloc": fm.file_nloc,
            }
        return (200, {"files": out, "summary": summarize(metrics)})

    def _r_get_graph(self, qs):
        if not STATE.get("project"):
            return (400, {"error": "project not opened"})
        g = build_graph(STATE["project"].texts)
        return (200, g.to_json())

    def _r_get_history(self, qs):
        db = qs.get("db", [STATE.get("db") or ""])[0]
        if not db or not os.path.isfile(db):
            return (200, {"runs": []})
        h = HistoryStore(db)
        runs = [{"run_id": r.run_id, "op_type": r.op_type,
                 "summary": r.summary} for r in h.list()]
        h.close()
        return (200, {"runs": runs})

    def _r_get_tools(self, qs):
        """Honest tool inventory: probe through the real adapters so a bundled
        Verilator (``svstudio/tools/<platform>/``) counts as found, not only a
        binary that happens to sit on PATH."""
        import shutil

        tools = {"verilator": False, "iverilog": False, "vcs": False, "xrun": False}
        paths = {}
        try:
            from .adapters.sim_verilator import VerilatorSimulatorAdapter

            vadp = VerilatorSimulatorAdapter()
            tools["verilator"] = bool(vadp.is_available())
            try:
                paths["verilator"] = vadp._resolve_binary() or ""
            except Exception:
                paths["verilator"] = ""
        except Exception:
            pass
        try:
            from .adapters.sim_iverilog import IverilogSimulatorAdapter

            ivadp = IverilogSimulatorAdapter()
            tools["iverilog"] = bool(ivadp.is_available())
            paths["iverilog"] = ivadp.path if ivadp.is_available() else ""
        except Exception:
            pass
        tools["vcs"] = shutil.which("vcs") is not None
        tools["xrun"] = shutil.which("xrun") is not None
        return (200, {"tools": tools, "paths": paths})

    def _r_get_git_status(self, qs):
        root = STATE.get("root")
        if not root:
            return (200, {"git": False, "branch": "", "changes": 0})
        git_dir = os.path.join(root, ".git")
        if not os.path.isdir(git_dir):
            return (200, {"git": False, "branch": "", "changes": 0})
        try:
            import subprocess as _sp

            branch = _sp.run(["git", "-C", root, "branch", "--show-current"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
            changes = _sp.run(["git", "-C", root, "status", "--porcelain"],
                              capture_output=True, text=True, timeout=5).stdout
            change_count = len([l for l in changes.splitlines() if l.strip()])
            return (200, {"git": True, "branch": branch, "changes": change_count})
        except Exception:
            return (200, {"git": True, "branch": "unknown", "changes": 0})

    def _r_get_git_diff(self, qs):
        root = STATE.get("root")
        if not root:
            return (200, {"git": False, "branch": "", "files": []})
        git_dir = os.path.join(root, ".git")
        if not os.path.isdir(git_dir):
            return (200, {"git": False, "branch": "", "files": []})
        try:
            branch = _git(["-C", root, "branch", "--show-current"]).strip() or "unknown"
            porcelain = _git(["-C", root, "status", "--porcelain", "-b"])
            files = []
            for line in porcelain.splitlines():
                if line.startswith("##") or len(line) < 4:
                    continue
                xy = line[:2]
                path = line[3:].strip()
                # Renames render as "R  old -> new"; keep the new path.
                if " -> " in path:
                    path = path.split(" -> ", 1)[1]
                diff = _git(["-C", root, "diff", "HEAD", "--", path])
                add, dele = _count_diff(diff)
                files.append(
                    {
                        "path": path,
                        "xy": xy.strip(),
                        "status": _status_label(xy),
                        "additions": add,
                        "deletions": dele,
                        "diff": diff,
                    }
                )
            return (200, {"git": True, "branch": branch, "files": files})
        except Exception as e:
            return (200, {"git": True, "branch": "unknown", "files": [], "error": str(e)})

    def _r_get_version(self, qs):
        # Single source of truth: the package version, so the About dialog can
        # never drift away from what is actually installed.
        from svstudio import __version__ as _ver

        return (200, {"version": _ver, "name": "SystemVerilogStudio"})

    def _r_get_settings(self, qs):
        # Global IDE preferences -- available without an open project so the
        # frontend can apply them on first paint.
        return (200, UserSettings.load().to_dict())

    def _r_get_config(self, qs):
        cfg = STATE.get("config")
        if cfg is None:
            return (400, {"error": "project not opened"})
        return (200, asdict(cfg))

    def _r_get_simulators(self, qs):
        from .adapters.base import REGISTRY, ToolKind

        names = REGISTRY.names(ToolKind.SIMULATOR)
        sims = []
        for n in names:
            inst = None
            try:
                inst = REGISTRY.create(ToolKind.SIMULATOR, n)
            except Exception:
                inst = None
            sims.append({
                "name": n,
                "display": getattr(inst, "display_name", n),
                "available": inst.is_available() if inst else False,
            })
        active = STATE.get("config").simulator if STATE.get("config") else ""
        return (200, {"simulators": sims, "active": active})

    def _r_get_extensions(self, qs):
        # Registered extension commands/views (pluggable features). The
        # frontend renders contributed views (e.g. AI Chat) from this.
        return (200, _extension_manifest())

    def _r_get_regress_report(self, qs):
        root = STATE.get("root")
        if not root:
            return (400, {"error": "project not opened"})
        rpath = os.path.join(root, "regress_report.html")
        exists = os.path.isfile(rpath)
        # ``?check=1`` is a lightweight existence probe: it always answers 200
        # so the frontend can ask "is there a report yet?" without provoking a
        # 404 network error (a 404 shows up as a console error in the IDE and
        # breaks the zero-console-error acceptance gate).
        if (qs.get("check", [""])[0] or "").strip().lower() in ("1", "true", "yes"):
            return (200, {"exists": exists,
                          "path": "regress_report.html" if exists else ""})
        if not exists:
            return (404, {"error": "no report yet; run a regression first"})
        with open(rpath, encoding="utf-8") as fh:
            return (200, fh.read(), "text/html")

    def _r_get_search(self, qs):
        if not STATE.get("root"):
            return (400, {"error": "project not opened"})
        q = qs.get("q", [""])[0]
        if not q:
            return (200, {"query": q, "count": 0, "results": []})
        case = qs.get("case", ["0"])[0] == "1"
        ext = qs.get("ext", [""])[0].strip() or None
        try:
            maxr = int(qs.get("max", ["2000"])[0])
        except ValueError:
            maxr = 2000
        results = _search(STATE["root"], q, case_sensitive=case,
                          ext_filter=ext, max_results=maxr)
        return (200, {"query": q, "count": len(results), "results": results})

    # ---- built-in POST route handlers (return (status, body[, ctype])) ----
    def _r_post_shutdown(self, data):
        """Stop the local server so the desktop app can exit.

        The IDE's "Exit" command is a *desktop* action: in the native shell it
        closes the window, but in a browser or app window there is no shell to
        close - the tab would just vanish and the server would keep running in
        the background. This endpoint is that missing half: the frontend asks
        us to stop, and the app exits.

        The reply has to reach the browser before the process dies, so the stop
        happens from a short-lived thread after a beat.
        """
        def _stop():
            threading.Event().wait(0.4)
            server = STATE.get("server")
            if server is not None:
                # shutdown() waits for serve_forever to finish. If the server
                # was never served, that wait would never end, so it runs on
                # its own thread and we only give it a moment.
                closer = threading.Thread(target=server.shutdown, daemon=True)
                closer.start()
                closer.join(1.0)
            # Only a desktop launcher ends the process. A test (or any other
            # embedder) must survive calling this endpoint.
            if STATE.get("exit_on_shutdown"):
                os._exit(0)

        threading.Thread(target=_stop, daemon=True).start()
        return (200, {"ok": True, "stopping": True})

    def _r_post_open(self, data):
        try:
            STATE["debug"] = None
            info = load_project(data["root"])
            return (200, info)
        except Exception as e:
            return (500, {"error": str(e)})

    def _r_post_settings(self, data):
        try:
            settings = UserSettings.load()
            settings.apply_update(data or {})
            saved = settings.save()
            return (200, settings.to_dict())
        except Exception as e:
            return (500, {"error": str(e)})

    def _r_post_config(self, data):
        cfg = STATE.get("config")
        if cfg is None:
            return (400, {"error": "project not opened"})
        cfg.apply_update(data or {})
        try:
            saved = cfg.save(STATE["root"])
        except Exception as e:
            return (500, {"error": str(e)})
        if cfg.simulator:
            try:
                _suite().select_simulator(cfg.simulator)
            except Exception:
                pass
        return (200, {"saved": saved, "config": asdict(cfg)})

    def _r_post_rename(self, data):
        engine = SVEngine(backend="auto")
        res = rename_at(
            engine,
            STATE["project"], norm_path(os.path.join(STATE["root"], data["file"]))
            if not os.path.isabs(data["file"]) else norm_path(data["file"]),
            int(data["line"]) - 1, int(data["col"]) - 1, data["newName"],
            history=HistoryStore(STATE["db"]),
        )
        return (200, {
            "changed": [os.path.relpath(f, STATE["root"]) for f in res.changed_files.keys()],
            "summary": f"Renamed in {res.file_count} file(s)",
        })

    def _r_post_rename_preview(self, data):
        engine = SVEngine(backend="auto")
        preview = _rename_preview(
            engine,
            STATE["project"], norm_path(os.path.join(STATE["root"], data["file"]))
            if not os.path.isabs(data["file"]) else norm_path(data["file"]),
            int(data["line"]) - 1, int(data["col"]) - 1, data["newName"],
        )
        return (200, preview)

    def _r_post_replace(self, data):
        q = (data.get("q") or "").strip()
        replacement = data.get("replacement") or ""
        if not q:
            return (400, {"error": "missing query"})
        case = str(data.get("case", 0)) == "1"
        ext = (data.get("ext") or "").strip() or None
        changed, total, old_map = _replace_in_files(
            STATE["root"], q, replacement, case_sensitive=case, ext_filter=ext)
        if changed:
            # Snapshot the post-replace content so undo can restore both
            # directions consistently with rename/extract history.
            changes = {
                os.path.join(STATE["root"], f): (old_map[f], read_text(os.path.join(STATE["root"], f)))
                for f in changed
            }
            HistoryStore(STATE["db"]).record(
                "replace",
                f"replace '{q}' -> '{replacement}' ({len(changed)} file(s))",
                changes,
            )
        return (200, {"changed": changed, "count": total})

    def _r_post_diagnostics(self, data):
        rel = data.get("path") or ""
        full = _safe_path(STATE["root"], rel) if rel else None
        if full is None or not os.path.isfile(full):
            return (400, {"error": "invalid path"})
        try:
            text = read_text(full)
        except OSError as e:
            return (500, {"error": str(e)})
        diags = collect_diagnostics(text, STATE.get("index"))
        return (200, {
            "path": rel,
            "diagnostics": [
                {"line": d.line, "col": d.col, "end_line": d.end_line,
                 "end_col": d.end_col, "severity": d.severity,
                 "message": d.message}
                for d in diags
            ],
        })

    def _r_post_extract(self, data):
        res = STATE["project"].engine.extract_variable(
            STATE["project"].texts,
            norm_path(os.path.join(STATE["root"], data["file"]))
            if not os.path.isabs(data["file"]) else norm_path(data["file"]),
            int(data["start"]), int(data["end"]), data.get("newName"))
        if res.changed_files:
            for f, new in res.changed_files.items():
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(new)
                STATE["project"].texts[f] = new
            h = HistoryStore(STATE["db"])
            h.record("extract", f"extract -> {data.get('newName')}",
                     {f: (STATE["project"].texts[f], new) for f, new in res.changed_files.items()})
            h.close()
        return (200, {"changed": [os.path.relpath(f, STATE["root"])
                                    for f in res.changed_files.keys()]})

    def _extract_response(self, res, extra: dict):
        """Persist an extraction result (write + history + in-memory refresh)."""
        from .refactor import _apply_extract_result
        from .history import HistoryStore

        if res.changed_files:
            # Snapshot the OLD text before _apply_extract_result refreshes
            # project.texts, otherwise undo would record (new, new).
            changes = {
                f: (STATE["project"].texts[f], new)
                for f, new in res.changed_files.items()
            }
            _apply_extract_result(
                STATE["project"], res, None, "extract", "extract")
            h = HistoryStore(STATE["db"])
            h.record("extract", "extract granularity", changes)
            h.close()
        out = {"changed": [os.path.relpath(f, STATE["root"])
                           for f in res.changed_files.keys()]}
        out.update(extra)
        return (200, out)

    def _abs_file(self, value):
        return norm_path(os.path.join(STATE["root"], value)) if not os.path.isabs(value) else norm_path(value)

    def _r_post_extract_module(self, data):
        res = STATE["project"].engine.extract_module(
            STATE["project"].texts,
            self._abs_file(data["file"]),
            int(data["start"]), int(data["end"]),
            data.get("newName"), data.get("ports"))
        return self._extract_response(res, {
            "ports": getattr(res, "ports", []),
            "module": getattr(res, "module", ""),
            "instance": getattr(res, "instance", ""),
        })

    def _r_post_extract_port(self, data):
        res = STATE["project"].engine.extract_port(
            STATE["project"].texts,
            self._abs_file(data["file"]),
            data["signal"], data.get("direction"))
        return self._extract_response(res, {
            "signal": getattr(res, "signal", data["signal"]),
            "direction": getattr(res, "direction", "input"),
            "inferred": getattr(res, "inferred", False),
        })

    def _r_post_compile(self, data):
        cfg = STATE.get("config")
        files = _resolve_files(cfg)
        opts = _apply_free_options(data, _merge_sim_opts(cfg, data.get("opts") or {}))
        # Expose the project root so adapters that drive a project-native flow
        # (e.g. the Makefile runner) know where the Makefile lives.
        opts.setdefault("project_root", STATE.get("root") or "")
        suite = _suite()
        res = suite.compile(files, opts)
        return (200, _build_log_envelope(res, suite, files, opts))

    def _r_post_simulate(self, data):
        cfg = STATE.get("config")
        root = STATE.get("root") or ""
        files = _resolve_files(cfg)
        opts = _apply_free_options(data, _merge_sim_opts(cfg, data.get("opts") or {}))
        opts.setdefault("project_root", root)
        # Run the simulator from the project root by default: testbenches
        # commonly write $dumpfile("sim/logs/...") relative to the CWD. A
        # relative cwd in .svproject.json is resolved against the project root.
        cwd = opts.get("cwd")
        if not cwd:
            opts["cwd"] = root
        elif not os.path.isabs(cwd):
            opts["cwd"] = norm_path(os.path.join(root, cwd))
        suite = _suite()
        res = suite.simulate(files, opts)
        payload = _build_log_envelope(res, suite, files, opts)
        log_rel = _persist_sim_log(root, res, opts)
        if log_rel:
            payload["data"]["log_file"] = log_rel
        return (200, payload)

    def _r_post_lint(self, data):
        cfg = STATE.get("config")
        files = _resolve_files(cfg)
        opts = _merge_sim_opts(cfg, data.get("opts") or {})
        res = _suite().lint(files, opts)
        return (200, _toolresult(res))

    def _r_post_format(self, data):
        # Document formatting: the frontend sends the active editor text; the
        # formatter adapter returns the formatted text (or diagnostics).
        text = data.get("text", "")
        opts = data.get("opts") or {}
        res = _suite().format(text, opts)
        return (200, _toolresult(res))

    def _r_post_regress(self, data):
        cfg = STATE.get("config")
        rcfg = (cfg.regress if cfg else None) or {}
        list_rel = data.get("list") or rcfg.get("list") or "regress.list"
        list_path = norm_path(os.path.join(STATE["root"], list_rel)) \
            if not os.path.isabs(list_rel) else norm_path(list_rel)
        if not os.path.isfile(list_path):
            return (400, {"error": f"regress list not found: {list_path}"})
        reg_opts = {
            "root": STATE["root"],
            "files": _resolve_files(cfg),
            "timeout": rcfg.get("timeout"),
            "jobs": rcfg.get("jobs") or data.get("jobs") or 1,
            "gate": rcfg.get("gate"),
            "mode": rcfg.get("mode", "local"),
        }
        # Async mode: start a cancellable background job and return immediately
        # so the frontend "停止回归" action can interrupt it. Synchronous mode
        # (default) keeps the original blocking contract for callers/tests
        # that expect the full report inline.
        if data.get("async"):
            job_id = uuid.uuid4().hex
            REGRESS_JOBS[job_id] = {
                "status": "running",
                "cancel": threading.Event(),
                "result": None,
            }
            t = threading.Thread(
                target=_run_regress_job, args=(job_id, list_path, reg_opts),
                daemon=True,
            )
            t.start()
            REGRESS_JOBS[job_id]["thread"] = t
            return (200, {"job_id": job_id, "status": "running"})
        rep = _suite().regress(list_path, reg_opts)
        rep["mode"] = rcfg.get("mode", "local")
        # Persist a self-contained HTML report next to the project so the run
        # can be shared / archived without the IDE. Failure to write must never
        # break the regression result itself.
        try:
            from .regress_report import write_report

            rep["report_path"] = write_report(rep, STATE["root"])
            rep["report_url"] = "/api/regress_report"
        except Exception:
            pass
        return (200, rep)

    def _r_post_regress_stop(self, data):
        job_id = data.get("job_id")
        if not job_id or job_id not in REGRESS_JOBS:
            return (200, {"ok": False, "error": "no running regression"})
        REGRESS_JOBS[job_id]["cancel"].set()
        return (200, {"ok": True, "job_id": job_id,
                      "status": REGRESS_JOBS[job_id]["status"]})

    def _r_get_regress_status(self, qs):
        job_id = qs.get("job", [""])[0]
        if not job_id or job_id not in REGRESS_JOBS:
            return (404, {"error": "unknown job"})
        job = REGRESS_JOBS[job_id]
        return (200, {"job_id": job_id, "status": job["status"],
                      "result": job["result"]})

    def _r_post_waveform(self, data):
        res = _suite().open_waveform(data.get("path", ""))
        if hasattr(res, "ok"):  # ToolResult (adapter missing / error)
            return (200, _toolresult(res))
        return (200, {"opened": res})

    def _r_post_git_commit(self, data):
        root = STATE.get("root")
        if not root:
            return (400, {"error": "project not opened"})
        msg = (data.get("message") or "").strip()
        if not msg:
            return (400, {"error": "commit message is required"})
        import subprocess as _sp

        # Safety: commit ONLY already-staged changes (no -a); the message is
        # passed as a separate argv element (no shell), so it cannot inject
        # flags. No --no-verify / --amend -- a deliberate safe boundary.
        try:
            proc = _sp.run(
                ["git", "-C", root, "commit", "-m", msg],
                capture_output=True, text=True, timeout=30,
            )
        except Exception as exc:
            return (500, {"ok": False, "error": str(exc)})
        if proc.returncode != 0:
            return (200, {
                "ok": False,
                "error": (proc.stderr or proc.stdout).strip() or "git commit failed",
            })
        return (200, {"ok": True, "output": (proc.stdout or "").strip()})

    def _r_post_git_push(self, data):
        root = STATE.get("root")
        if not root:
            return (400, {"error": "project not opened"})
        remote = (data.get("remote") or "origin").strip()
        branch = (data.get("branch") or "").strip()
        args = ["git", "-C", root, "push", remote]
        if branch:
            args.append(branch)
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=60)
        except Exception as exc:
            return (500, {"ok": False, "error": str(exc)})
        if proc.returncode != 0:
            return (200, {"ok": False,
                          "error": (proc.stderr or proc.stdout).strip() or "git push failed"})
        return (200, {"ok": True, "output": (proc.stdout or "").strip()})

    def _r_post_git_pull(self, data):
        root = STATE.get("root")
        if not root:
            return (400, {"error": "project not opened"})
        remote = (data.get("remote") or "origin").strip()
        branch = (data.get("branch") or "").strip()
        args = ["git", "-C", root, "pull", remote]
        if branch:
            args.append(branch)
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=60)
        except Exception as exc:
            return (500, {"ok": False, "error": str(exc)})
        if proc.returncode != 0:
            return (200, {"ok": False,
                          "error": (proc.stderr or proc.stdout).strip() or "git pull failed"})
        return (200, {"ok": True, "output": (proc.stdout or "").strip()})

    def _r_post_git_branch(self, data):
        root = STATE.get("root")
        if not root:
            return (400, {"error": "project not opened"})
        action = (data.get("action") or "list")
        if action == "list":
            branches = [b for b in _git(["-C", root, "branch",
                                        "--format=%(refname:short)"]).splitlines() if b.strip()]
            cur = _git(["-C", root, "branch", "--show-current"]).strip()
            return (200, {"branches": branches, "current": cur})
        if action in ("create", "checkout"):
            name = (data.get("name") or "").strip()
            if not name:
                return (400, {"error": "branch name required"})
            verb = "branch" if action == "create" else "checkout"
            proc = subprocess.run(["git", "-C", root, verb, name],
                                  capture_output=True, text=True, timeout=30)
            if proc.returncode != 0:
                return (200, {"ok": False, "error": (proc.stderr or proc.stdout).strip()
                              or f"git {verb} failed"})
            return (200, {"ok": True, "branch": name})
        return (400, {"error": f"unknown git branch action: {action}"})

    def _r_get_git_branch(self, qs):
        """GET /api/git_branch?action=list

        The branch dialog reads the branch list with a plain GET before it can
        offer "switch/create". Only the read-only ``list`` action is exposed
        over GET; mutating actions (create/checkout) stay POST-only so they are
        never triggered by a prefetch or a stray link.
        """
        action = (qs.get("action", ["list"])[0] or "list")
        if action != "list":
            return (405, {"error": f"'{action}' must be sent as POST"})
        return self._r_post_git_branch({"action": "list"})

    def _r_post_sync_snapshot(self, data):
        import io, zipfile

        root = STATE.get("root")
        if not root:
            return (400, {"error": "project not opened"})
        # ".svregress" holds per-test simulation scratch (binaries + VCD dumps);
        # it is regenerated on every run and would bloat the sync snapshot.
        skip = {".git", ".pytest-tmp", "__pycache__", ".svn", "node_modules",
                ".svregress"}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in skip]
                for name in filenames:
                    full = os.path.join(dirpath, name)
                    rel = os.path.relpath(full, root)
                    if rel.split(os.sep, 1)[0] in skip:
                        continue
                    try:
                        zf.write(full, rel)
                    except Exception:
                        continue
        return (200, buf.getvalue(), "application/zip")

    def _r_post_recommend(self, data):
        recs = recommend_project(STATE["project"].texts)
        return (200, recommend_to_json(recs))

    def _r_post_graph_after(self, data):
        # rebuild graph from current on-disk state (after edits)
        g = build_graph(STATE["project"].texts)
        return (200, g.to_json())

    def _r_post_undo(self, data):
        db = data.get("db") or STATE["db"]
        h = HistoryStore(db)
        restored = undo_run(h, int(data["run"]), STATE["project"])
        h.close()
        return (200, {"restored": restored})

    def _r_post_project_save(self, data):
        root = STATE.get("root")
        if not root:
            return (400, {"error": "no project"})
        cfg = STATE.get("config")
        if cfg is None:
            return (400, {"error": "project not opened"})
        import json as _json

        # "Save project as" must never *destroy* the project settings: the
        # previous implementation rewrote a minimal skeleton and silently
        # dropped simulator / sim_params / filelist / regress. We now persist
        # the live configuration, and only write a copy elsewhere when an
        # explicit target path is supplied.
        payload = asdict(cfg)
        payload["root"] = root
        payload["name"] = cfg.name or os.path.basename(root)
        target = (data or {}).get("path")
        if target:
            dest = norm_path(target if os.path.isabs(target)
                             else os.path.join(root, target))
            if not dest.endswith(".json"):
                dest += ".json"
        else:
            dest = os.path.join(root, ".svproject.json")
        try:
            with open(dest, "w", encoding="utf-8") as f:
                _json.dump(payload, f, indent=2, ensure_ascii=False)
        except Exception as e:
            return (500, {"error": str(e)})
        return (200, {"saved": dest, "config": payload})

    def _r_post_project_file(self, data):
        """Read a .svstudio project file (JSON) from an arbitrary location.

        Opening a project must work even when the project file lives OUTSIDE
        the workspace it points to, so unlike /api/file this handler accepts
        absolute paths — but ONLY for files with the .svstudio suffix and only
        as a JSON reader, which keeps the surface tiny.
        """
        import json as _json

        raw = str((data or {}).get("path") or "").strip()
        if not raw.lower().endswith(".svstudio"):
            return (400, {"error": "not a .svstudio project file"})
        if os.path.isabs(raw):
            full = norm_path(os.path.abspath(raw))
        elif STATE.get("root"):
            full = norm_path(os.path.abspath(os.path.join(STATE["root"], raw)))
        else:
            return (400, {"error": "no project open and path is not absolute"})
        if not os.path.isfile(full):
            return (404, {"error": "project file not found"})
        try:
            with open(full, encoding="utf-8") as fh:
                payload = _json.load(fh)
        except Exception as e:
            return (500, {"error": "invalid project file: " + str(e)})
        if not isinstance(payload, dict) or not payload.get("root"):
            return (400, {"error": "project file missing root"})
        return (200, {"ok": True, "path": full, "data": payload})

    # ---- built-in PUT route handlers (return (status, body[, ctype])) ----
    def _r_put_project_save_file(self, data):
        """Write a .svstudio project file (may live outside the project root)."""
        import json as _json

        raw = str((data or {}).get("path") or "").strip()
        if not raw.lower().endswith(".svstudio"):
            return (400, {"error": "not a .svstudio project file"})
        if os.path.isabs(raw):
            full = norm_path(os.path.abspath(raw))
        elif STATE.get("root"):
            full = norm_path(os.path.abspath(os.path.join(STATE["root"], raw)))
        else:
            return (400, {"error": "no project open and path is not absolute"})
        try:
            payload = _json.loads(data.get("content") or "{}")
            if not isinstance(payload, dict):
                return (400, {"error": "project content must be a JSON object"})
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                _json.dump(payload, fh, ensure_ascii=False, indent=2)
            return (200, {"ok": True, "path": full})
        except Exception as e:
            return (500, {"error": str(e)})

    def _r_put_save(self, data):
        root = STATE.get("root")
        if not root:
            return (400, {"error": "project not opened"})
        rel_path = data.get("path", "")
        full = _safe_path(root, rel_path)
        if not full:
            return (403, {"error": "forbidden"})
        try:
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(data.get("content", ""))
            return (200, {"saved": rel_path, "path": rel_path})
        except Exception as e:
            return (500, {"error": str(e)})

    # ---- detached-pane bus (docs/INTERFACES.md §12.4) -------------------
    # A detached pane lives in a real independent window that has NO JS
    # opener. Both windows are same-origin clients of this server, so the bus
    # is the only cross-platform transport. No project guard: it must work
    # before a project is opened too.
    def _r_get_pane_snapshot(self, qs):
        rec = pane_bus.get_snapshot(_q(qs, "pane"), _q(qs, "token"))
        if rec is None:
            return (404, {"ok": False, "error": "snapshot not ready"})
        return (200, {"ok": True, "data": rec["data"], "version": rec["ts"]})

    def _r_post_pane_snapshot(self, data):
        rec = pane_bus.put_snapshot(
            str(data.get("pane") or ""), str(data.get("token") or ""),
            data.get("data"))
        if rec is None:
            return (400, {"ok": False, "error": "invalid pane/token/data"})
        return (200, {"ok": True, "version": rec["ts"]})

    def _r_get_pane_events(self, qs):
        try:
            since = int(float(_q(qs, "since", "0")))
        except (TypeError, ValueError):
            since = 0
        return (200, pane_bus.poll(since, _q(qs, "pane") or None,
                                  _q(qs, "token") or None))

    def _r_post_pane_event(self, data):
        try:
            seq = pane_bus.emit(str(data.get("type") or ""),
                                str(data.get("pane") or ""),
                                str(data.get("token") or ""))
        except ValueError as exc:
            return (400, {"ok": False, "error": str(exc)})
        return (200, {"ok": True, "seq": seq})


def _q(qs, key, default=""):
    """First value of a ``parse_qs`` entry (query values are lists)."""
    value = qs.get(key, default)
    if isinstance(value, list):
        return value[0] if value else default
    return default if value in (None, "") else str(value)


# ---- built-in route tables (thin dispatch surface) ----------------------
# Each entry: ``route_path -> (require, handler_name)``.
#   require: None | "root" | "project"  (guard enforced before the handler)
#   handler_name: a ``Handler._r_*`` method returning (status, body[, ctype])
_GET_ROUTES = {
    "/api/status": (None, "_r_get_status"),
    "/api/pick_folder": (None, "_r_get_pick_folder"),
    "/api/tree": ("root", "_r_get_tree"),
    "/api/file": (None, "_r_get_file"),
    "/api/definition": ("project", "_r_get_definition"),
    "/api/metrics": ("project", "_r_get_metrics"),
    "/api/graph": ("project", "_r_get_graph"),
    "/api/history": (None, "_r_get_history"),
    "/api/tools": (None, "_r_get_tools"),
    "/api/git_status": (None, "_r_get_git_status"),
    "/api/git/diff": (None, "_r_get_git_diff"),
    "/api/git_branch": ("project", "_r_get_git_branch"),
    "/api/version": (None, "_r_get_version"),
    "/api/settings": (None, "_r_get_settings"),
    "/api/config": ("project", "_r_get_config"),
    "/api/simulators": (None, "_r_get_simulators"),
    "/api/extensions": (None, "_r_get_extensions"),
    "/api/regress_report": ("root", "_r_get_regress_report"),
    "/api/regress_status": ("root", "_r_get_regress_status"),
    "/api/search": ("root", "_r_get_search"),
    "/api/waveform/view": ("root", "_r_get_waveform_view"),
    "/api/waveform/source": ("root", "_r_get_waveform_source"),
    "/api/debug/state": ("root", "_r_get_debug_state"),
    "/api/waveform/list": ("root", "_r_get_waveform_list"),
    "/api/logs/list": ("root", "_r_get_logs_list"),
    "/api/logs/read": ("root", "_r_get_logs_read"),
    "/api/coverage": ("root", "_r_get_coverage"),
    "/api/pane/snapshot": (None, "_r_get_pane_snapshot"),
    "/api/pane/events": (None, "_r_get_pane_events"),
}

_POST_ROUTES = {
    "/api/open": (None, "_r_post_open"),
    "/api/settings": (None, "_r_post_settings"),
    "/api/config": ("project", "_r_post_config"),
    "/api/rename": ("project", "_r_post_rename"),
    "/api/rename_preview": ("project", "_r_post_rename_preview"),
    "/api/replace": ("project", "_r_post_replace"),
    "/api/diagnostics": ("project", "_r_post_diagnostics"),
    "/api/extract": ("project", "_r_post_extract"),
    "/api/extract_module": ("project", "_r_post_extract_module"),
    "/api/extract_port": ("project", "_r_post_extract_port"),
    "/api/compile": ("project", "_r_post_compile"),
    "/api/simulate": ("project", "_r_post_simulate"),
    "/api/lint": ("project", "_r_post_lint"),
    "/api/format": ("project", "_r_post_format"),
    "/api/regress": ("project", "_r_post_regress"),
    "/api/regress_stop": ("root", "_r_post_regress_stop"),
    "/api/waveform": ("project", "_r_post_waveform"),
    "/api/git_commit": ("project", "_r_post_git_commit"),
    "/api/git_push": ("project", "_r_post_git_push"),
    "/api/git_pull": ("project", "_r_post_git_pull"),
    "/api/git_branch": ("project", "_r_post_git_branch"),
    "/api/recommend": ("project", "_r_post_recommend"),
    "/api/graph_after": ("project", "_r_post_graph_after"),
    "/api/undo": ("project", "_r_post_undo"),
    "/api/project_save": ("project", "_r_post_project_save"),
    "/api/project_file": (None, "_r_post_project_file"),
    "/api/debug/start": (None, "_r_post_debug_start"),
    "/api/debug/breakpoints": (None, "_r_post_debug_breakpoints"),
    "/api/sync_snapshot": ("root", "_r_post_sync_snapshot"),
    "/api/pane/snapshot": (None, "_r_post_pane_snapshot"),
    "/api/pane/event": (None, "_r_post_pane_event"),
    "/api/shutdown": (None, "_r_post_shutdown"),
}

_PUT_ROUTES = {
    "/api/save": ("root", "_r_put_save"),
    "/api/project_save_file": ("root", "_r_put_project_save_file"),
}


def run_webapp(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    # Remember the server so /api/shutdown can stop it: the IDE's Exit command
    # has to end the desktop app, and only the app knows its own server.
    STATE["server"] = server
    if open_browser:
        import webbrowser

        webbrowser.open(f"http://{host}:{port}/")
    return server
