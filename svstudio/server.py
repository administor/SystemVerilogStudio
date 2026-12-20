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
"""LSP server for svstudio (pygls based).

Exposes:
  * textDocument/rename      -> cross-file type rename / scoped rename
  * textDocument/references  -> list references of the symbol under cursor
  * textDocument/hover       -> symbol kind / scope info
  * textDocument/documentSymbol / workspace/symbol -> definitions

The server loads the whole project into memory once and keeps open documents
in sync, so rename scales to large designs and stays interactive. Every rename
is recorded to a history DB in the workspace root for audit / undo.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import unquote, urlparse

from .util import norm_path


def uri_to_path(uri: str) -> str:
    """Convert a file:// URI to a local filesystem path (cross-platform)."""
    p = urlparse(uri)
    path = unquote(p.path)
    # Windows: urlparse yields '/D:/x.sv' -> strip leading slash
    if path.startswith("/") and len(path) > 2 and path[2] == ":":
        path = path[1:]
    # Windows drive-letter netloc case: file://C:/x or file://C:\x
    if p.netloc and ":" in p.netloc:
        path = p.netloc + path
    return norm_path(path)

try:
    from lsprotocol.types import (
        DocumentSymbol,
        Hover,
        Location,
        MarkupContent,
        MarkupKind,
        Position,
        Range,
        ReferenceParams,
        RenameParams,
        SymbolKind as LspSymbolKind,
        TextEdit,
        WorkspaceEdit,
        WorkspaceSymbol,
        WorkspaceSymbolParams,
    )
    from pygls.server import LanguageServer
    _HAS_LSP = True
except ImportError as _exc:  # pragma: no cover
    _HAS_LSP = False
    _LSP_IMPORT_ERR = str(_exc)  # capture for diagnostics
    # Stubs so the module still loads for non-LSP consumers
    DocumentSymbol = Hover = Location = MarkupContent = MarkupKind = None  # type: ignore
    Position = Range = ReferenceParams = RenameParams = None  # type: ignore
    LspSymbolKind = TextEdit = WorkspaceEdit = WorkspaceSymbol = None  # type: ignore
    WorkspaceSymbolParams = None  # type: ignore
    LanguageServer = None  # type: ignore


def _ensure_lsp():
    """Raise a clear RuntimeError if LSP dependencies are missing."""
    if not _HAS_LSP:
        raise RuntimeError(
            "LSP server requires 'pygls' and 'lsprotocol'. "
            "Install with:  pip install svstudio[lsp]\n"
            f"(original import error: {_LSP_IMPORT_ERR})"
        )

from .engine import RenameKind, SVEngine
from .history import HistoryStore
from .refactor import Project
from .symbols import SymbolKind
from .diagnostics import SEVERITY_ERROR, collect_diagnostics
from .index import SymbolIndex
from .core.services import definition_at

_KIND_MAP = {
    SymbolKind.MODULE: LspSymbolKind.Module,
    SymbolKind.INTERFACE: LspSymbolKind.Interface,
    SymbolKind.PACKAGE: LspSymbolKind.Package,
    SymbolKind.CLASS: LspSymbolKind.Class,
    SymbolKind.PROGRAM: LspSymbolKind.Module,
    SymbolKind.FUNCTION: LspSymbolKind.Function,
    SymbolKind.TASK: LspSymbolKind.Function,
    SymbolKind.PARAMETER: LspSymbolKind.Constant,
    SymbolKind.SIGNAL: LspSymbolKind.Variable,
    SymbolKind.VARIABLE: LspSymbolKind.Variable,
}


def _range(text: str, start: int, end: int) -> Range:
    pref = text.encode("utf-8")[:start]
    s_line = pref.count(b"\n")
    s_last = pref.rfind(b"\n")
    s_col = len(pref) - (s_last + 1)
    pref2 = text.encode("utf-8")[:end]
    e_line = pref2.count(b"\n")
    e_last = pref2.rfind(b"\n")
    e_col = len(pref2) - (e_last + 1)
    return Range(start=Position(line=s_line, character=s_col),
                 end=Position(line=e_line, character=e_col))


def _build_server(app=None) -> "LanguageServer":
    _ensure_lsp()
    server = LanguageServer("svstudio", "0.1.0")
    # Reuse the engine from the shared composition root when one is supplied
    # (CLI `serve` passes a StudioApp); otherwise fall back to a standalone
    # SVEngine. Either way the LSP stays fully functional.
    engine = None
    if app is not None:
        try:
            engine = app.suite().kernel.refactoring._core.engine
        except Exception:
            engine = None
    if engine is None:
        engine = SVEngine(backend="auto")
    server.engine = engine
    server.project: Optional[Project] = None
    server.history: Optional[HistoryStore] = None
    server.index: Optional[SymbolIndex] = None

    def project_texts() -> Dict[str, str]:
        texts = dict(server.project.texts) if server.project else {}
        for uri, doc in server.workspace.documents.items():
            texts[uri_to_path(uri)] = doc.source
        return texts

    @server.feature("initialized")
    def initialized(ls, params):
        root = ls.workspace.root_path or ls.workspace.root_uri
        if root:
            # pygls gives us a filesystem path when available, otherwise a URI
            if not ls.workspace.root_path:
                root = uri_to_path(root)
            try:
                server.project = Project.load(root)
            except Exception:
                server.project = Project(root, [])
            server.history = HistoryStore(os.path.join(root, ".svstudio_history.db"))
            # Build the cross-file semantic index for diagnostics + hover.
            try:
                server.index = SymbolIndex()
                server.index.build(root)
            except Exception:
                server.index = None

    @server.feature("textDocument/rename")
    def rename(ls: LanguageServer, params: "RenameParams") -> Optional["WorkspaceEdit"]:
        if server.project is None:
            return None
        path = uri_to_path(params.text_document.uri)
        texts = project_texts()
        if path not in texts:
            return None
        row = params.position.line
        col = params.position.character
        result = server.engine.rename(texts, path, row, col, params.new_name)
        if not result.changed_files:
            return None
        changes: Dict[str, List["TextEdit"]] = {}
        for f, new in result.changed_files.items():
            edits = []
            for e in result.edits:
                if e.file != f:
                    continue
                edits.append(TextEdit(range=_range(texts[f], e.start, e.end),
                                      new_text=e.new))
            changes[Path(f).as_uri()] = edits
        # record history (old/new of affected files)
        if server.history is not None:
            old_snap = {f: texts[f] for f in result.changed_files}
            server.history.record(
                "rename",
                f"rename {result.target.old_name} -> {params.new_name} "
                f"({result.file_count} file(s))",
                {f: (old_snap[f], new) for f, new in result.changed_files.items()},
            )
        return WorkspaceEdit(changes=changes)

    @server.feature("textDocument/references")
    def references(ls: LanguageServer, params: "ReferenceParams"):
        if server.project is None:
            return []
        path = uri_to_path(params.text_document.uri)
        texts = project_texts()
        if path not in texts:
            return []
        target = server.engine.classify(
            server.engine.parse(texts[path]).root_node,
            params.position.line, params.position.character,
        )
        if target is None:
            return []
        locs = []
        if target.kind == RenameKind.TYPE:
            for f, t in texts.items():
                tree = server.engine.parse(t)
                for n in server.engine.ts.type_ref_nodes(tree, target.old_name):
                    locs.append(Location(uri=Path(f).as_uri(),
                                         range=_range(t, n.start_byte, n.end_byte)))
        else:
            tree = server.engine.parse(texts[path])
            for n in server.engine.ts.scoped_ref_nodes(
                tree, target.old_name, target.scope_start, target.scope_end
            ):
                locs.append(Location(uri=Path(path).as_uri(),
                                     range=_range(texts[path], n.start_byte, n.end_byte)))
        return locs

    @server.feature("textDocument/hover")
    def hover(ls: LanguageServer, params):
        if server.project is None:
            return None
        path = uri_to_path(params.text_document.uri)
        texts = project_texts()
        if path not in texts:
            return None

        # Semantic enrichment via the project symbol index (L2).
        if server.index is not None:
            word = _word_at(texts[path], params.position)
            if word and "::" in word:
                pkg, _, member = word.partition("::")
                sym = server.index.lookup_package_member(pkg, member)
                if sym is not None:
                    text = (f"**{pkg}::{member}**\n\n"
                            f"Kind: `{sym.kind.value}`\n\n"
                            f"Defined in `{os.path.basename(sym.decl.file)}`"
                            f":{sym.decl.line}")
                    return Hover(contents=MarkupContent(
                        kind=MarkupKind.Markdown, value=text))
            # For a type reference, show the definition site.
            target0 = server.engine.classify(
                server.engine.parse(texts[path]).root_node,
                params.position.line, params.position.character,
            )
            if target0 is not None and target0.kind == RenameKind.TYPE:
                defn = server.index.lookup_type(target0.old_name)
                if defn is not None:
                    text = (f"**{target0.old_name}**\n\n"
                            f"Kind: `{defn.kind.value}`\n\n"
                            f"Defined in `{os.path.basename(defn.decl.file)}`"
                            f":{defn.decl.line}")
                    return Hover(contents=MarkupContent(
                        kind=MarkupKind.Markdown, value=text))

        target = server.engine.classify(
            server.engine.parse(texts[path]).root_node,
            params.position.line, params.position.character,
        )
        if target is None:
            return None
        kind = "type (cross-file)" if target.kind == RenameKind.TYPE else "scoped"
        text = f"**{target.old_name}**\n\nKind: `{kind}`"
        return Hover(contents=MarkupContent(kind=MarkupKind.Markdown, value=text))

    @server.feature("textDocument/documentSymbol")
    def document_symbol(ls: LanguageServer, params):
        path = uri_to_path(params.text_document.uri)
        texts = project_texts()
        if path not in texts:
            return []
        syms = server.engine.list_definitions(texts[path], path)
        out = []
        for s in syms:
            rng = Range(Position(s.decl.line - 1, s.decl.col - 1),
                        Position(s.decl.line - 1, s.decl.col - 1))
            out.append(DocumentSymbol(
                name=s.name, kind=_KIND_MAP.get(s.kind, LspSymbolKind.Variable),
                range=rng, selection_range=rng,
            ))
        return out

    @server.feature("textDocument/definition")
    def definition(ls: LanguageServer, params):
        """ctags-style go-to-definition (reuses core.definition_at)."""
        if server.project is None:
            return None
        path = uri_to_path(params.text_document.uri)
        texts = project_texts()
        if path not in texts:
            return None
        loc = definition_at(
            server.engine, server.index, texts[path], path,
            params.position.line + 1, params.position.character + 1,
        )
        if loc is None:
            return None
        tgt_text = texts.get(loc.file)
        if tgt_text is None:
            try:
                with open(loc.file, "r", encoding="utf-8", errors="replace") as fh:
                    tgt_text = fh.read()
            except OSError:
                tgt_text = ""
        return Location(uri=Path(loc.file).as_uri(),
                        range=_range(tgt_text, loc.start_byte, loc.end_byte))

    @server.feature("workspace/symbol")
    def workspace_symbol(ls: LanguageServer, params: "WorkspaceSymbolParams"):
        if server.project is None:
            return []
        q = (params.query or "").lower()
        out = []
        for path, text in project_texts().items():
            for s in server.engine.list_definitions(text, path):
                if q and q not in s.name.lower():
                    continue
                loc = Location(uri=Path(path).as_uri(),
                               range=Range(Position(s.decl.line - 1, s.decl.col - 1),
                                           Position(s.decl.line - 1, s.decl.col - 1)))
                out.append(WorkspaceSymbol(name=s.name,
                                           kind=_KIND_MAP.get(s.kind, LspSymbolKind.Variable),
                                           location=loc))
        return out[:500]

    @server.feature("textDocument/didOpen")
    def did_open(ls, params):
        push_diagnostics(ls, params.text_document.uri,
                         _doc_text(ls, params.text_document.uri), server.index)

    @server.feature("textDocument/didChange")
    def did_change(ls, params):
        uri = params.text_document.uri
        push_diagnostics(ls, uri, _doc_text(ls, uri), server.index)

    @server.feature("textDocument/didSave")
    def did_save(ls, params):
        uri = params.text_document.uri
        push_diagnostics(ls, uri, _doc_text(ls, uri), server.index)
        # Re-index the saved file so cross-file diagnostics stay accurate.
        if server.index is not None:
            p = uri_to_path(uri)
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    server.index.add_file(p, fh.read())
            except OSError:
                pass

    return server


def push_diagnostics(ls, uri: str, text: str, index) -> None:
    """Compute and publish diagnostics for ``text`` (pure, testable)."""
    from lsprotocol.types import Diagnostic as LspDiagnostic
    from lsprotocol.types import DiagnosticSeverity
    diags = collect_diagnostics(text, index)
    out = []
    for d in diags:
        out.append(LspDiagnostic(
            range=_range(text, _byte_of(text, d.line, d.col),
                         _byte_of(text, d.end_line, d.end_col)),
            severity=(DiagnosticSeverity.Error if d.severity == SEVERITY_ERROR
                      else DiagnosticSeverity.Warning),
            source=d.source,
            message=d.message,
        ))
    ls.publish_diagnostics(uri, out)


def _doc_text(ls, uri: str) -> str:
    doc = ls.workspace.documents.get(uri)
    if doc is not None:
        return doc.source
    p = uri_to_path(uri)
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _byte_of(text: str, line: int, col: int) -> int:
    """Convert 1-based (line, col) to a 0-based byte offset."""
    sb = text.encode("utf-8")
    pos = 0
    cur_line = 1
    cur_col = 1
    i = 0
    while i < len(sb):
        if cur_line == line and cur_col == col:
            return pos
        if sb[i] == 0x0A:  # '\n'
            cur_line += 1
            cur_col = 1
        else:
            cur_col += 1
        pos += 1
        i += 1
    return pos


def _word_at(text: str, position) -> Optional[str]:
    """Identifier word under an LSP (0-based line/character) position."""
    try:
        line_no = position.line
        col = position.character
    except AttributeError:
        return None
    lines = text.split("\n")
    if line_no < 0 or line_no >= len(lines):
        return None
    line = lines[line_no]
    if col < 0 or col > len(line):
        return None
    lo = col
    while lo > 0 and (line[lo - 1].isalnum() or line[lo - 1] in "_$:"):
        lo -= 1
    hi = col
    while hi < len(line) and (line[hi].isalnum() or line[hi] in "_$:"):
        hi += 1
    word = line[lo:hi]
    return word or None


def start_tcp(port: int = 2087, app=None):
    _ensure_lsp()
    server = _build_server(app=app)
    server.start_tcp("127.0.0.1", port)


def main():
    _ensure_lsp()
    server = _build_server()
    server.start_io()


if __name__ == "__main__":
    main()
