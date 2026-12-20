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
"""Project-wide semantic symbol index (L2 foundation).

Builds a queryable symbol table from the *tree-sitter* backend (always
available, pure-Python, fast enough for million-line designs). When ``pyslang``
is installed the engine transparently upgrades to higher-precision type
resolution; this index stays the cross-file backbone either way.

Design notes (mapping to roadmap L2 / §4.1 "百万行奠基"):
  * File-level granularity: each ``.sv``/``.svh`` is parsed independently and
    its symbols cached, so a save only re-indexes the touched file.
  * ``build`` is synchronous; ``build_async`` runs it on a worker thread so the
    heavy first scan never blocks the caller (main-thread zero-blocking goal).
  * The index is the source of truth for:
      - cross-file ``pkg::member`` resolution,
      - precise "unknown module/interface/package type" diagnostics,
      - go-to-definition / hover enrichment.
"""

from __future__ import annotations

import os
import threading
from typing import Dict, List, Optional

from .engine import (
    DECL_PARENTS,
    CONTAINER_KINDS,
    SVEngine,
    TreeSitterBackend,
    _is_type_id,
    _is_value_id,
    _text,
    walk,
)
from .symbols import Location, Symbol, SymbolKind
from .util import norm_path

# Declaration node types that can appear *inside* a package body and therefore
# become package members resolvable via ``pkg::name``.
_MEMBER_DECL_KIND = {
    "function_declaration": SymbolKind.FUNCTION,
    "task_declaration": SymbolKind.TASK,
    "parameter_declaration": SymbolKind.PARAMETER,
    "local_parameter_declaration": SymbolKind.LOCALPARAM,
    "type_declaration": SymbolKind.TYPEDEF,
    "net_type_declaration": SymbolKind.TYPEDEF,
    "class_declaration": SymbolKind.CLASS,
    "enum_declaration": SymbolKind.ENUM,
    "struct_declaration": SymbolKind.STRUCT,
    "interface_declaration": SymbolKind.INTERFACE,
    "package_declaration": SymbolKind.PACKAGE,
    "net_declaration": SymbolKind.SIGNAL,
    "variable_declaration": SymbolKind.VARIABLE,
}

# For these declarations the *new* type name is the LAST identifier in the node
# (e.g. ``typedef logic [WIDTH-1:0] bus_t`` -- the alias appears after the
# underlying type). Everything else names itself with its FIRST identifier.
_TRAILING_NAME_DECL = {"type_declaration", "net_type_declaration"}


def _member_name(node):
    """Best-effort declaration name for a package-member node."""
    ids = [c for c in walk(node)
           if c is not node and (_is_value_id(c.type) or _is_type_id(c.type))]
    if not ids:
        return None
    pick = ids[-1] if node.type in _TRAILING_NAME_DECL else ids[0]
    return pick


class SymbolIndex:
    """In-memory index of a SystemVerilog project's definitions."""

    def __init__(self) -> None:
        self._engine = SVEngine(backend="treesitter")
        self._by_name: Dict[str, List[Symbol]] = {}        # def name -> [Symbol]
        self._by_file: Dict[str, List[Symbol]] = {}        # file -> top-level defs
        self._pkg_members: Dict[str, Dict[str, Symbol]] = {}  # pkg -> {member -> Symbol}
        self._pkg_file: Dict[str, str] = {}                # pkg -> owning file
        self._file_texts: Dict[str, str] = {}
        self._lock = threading.RLock()
        self._built_root: Optional[str] = None

    # -- mutation --------------------------------------------------------
    def add_file(self, path: str, text: str) -> None:
        path = norm_path(path)
        with self._lock:
            self._file_texts[path] = text
            self._reindex_file(path, text)

    def remove_file(self, path: str) -> None:
        path = norm_path(path)
        with self._lock:
            self._file_texts.pop(path, None)
            self._by_file.pop(path, None)
            # drop package ownership if this file owned it
            for pkg, f in list(self._pkg_file.items()):
                if f == path:
                    self._pkg_file.pop(pkg, None)
                    self._pkg_members.pop(pkg, None)
            # drop top-level defs originating from this file
            for name, syms in list(self._by_name.items()):
                kept = [s for s in syms if s.scope_file != path]
                if kept:
                    self._by_name[name] = kept
                else:
                    self._by_name.pop(name, None)

    def _reindex_file(self, path: str, text: str) -> None:
        # Top-level definitions (module/interface/package/class/program).
        top = self._engine.list_definitions(text, file=path)
        self._by_file[path] = top
        for s in top:
            self._by_name.setdefault(s.name, []).append(s)
            if s.kind == SymbolKind.PACKAGE:
                self._pkg_file[s.name] = path
                self._pkg_members.setdefault(s.name, {})
        # Package members (functions/tasks/params/typedefs/...).
        self._index_package_members(path, text)

    def _index_package_members(self, path: str, text: str) -> None:
        tree = self._engine.parse(text)
        for n in walk(tree.root_node):
            if n.type not in _MEMBER_DECL_KIND:
                continue
            # Determine the enclosing package, if any.
            pkg = None
            p = n.parent
            while p is not None:
                if p.type == "package_declaration":
                    dn = TreeSitterBackend.def_name_node(p)
                    pkg = _text(dn) if dn is not None else None
                    break
                p = p.parent
            if pkg is None:
                continue
            dn = _member_name(n)
            if dn is None:
                continue
            name = _text(dn)
            loc = Location(
                file=path,
                line=n.start_point[0] + 1,
                col=n.start_point[1] + 1,
                start_byte=dn.start_byte,
                end_byte=dn.end_byte,
            )
            sym = Symbol(
                name=name, kind=_MEMBER_DECL_KIND[n.type], decl=loc,
                scope=pkg, scope_file=path,
            )
            self._pkg_members.setdefault(pkg, {})[name] = sym
            self._pkg_file.setdefault(pkg, path)

    # -- bulk build ------------------------------------------------------
    def build(self, root: str, exts=(".sv", ".svh")) -> int:
        """Index every source file under ``root``. Returns file count."""
        root = norm_path(root)
        count = 0
        for dirpath, _dirs, files in os.walk(root):
            for fn in files:
                if fn.lower().endswith(exts):
                    full = os.path.join(dirpath, fn)
                    try:
                        with open(full, "r", encoding="utf-8", errors="replace") as fh:
                            self.add_file(full, fh.read())
                        count += 1
                    except OSError:
                        continue
        with self._lock:
            self._built_root = root
        return count

    def build_async(self, root: str, exts=(".sv", ".svh"),
                    on_done=None) -> threading.Thread:
        """Build on a worker thread so the caller never blocks."""
        t = threading.Thread(
            target=lambda: (self.build(root, exts), on_done() if on_done else None),
            name="svstudio-index", daemon=True,
        )
        t.start()
        return t

    # -- queries ---------------------------------------------------------
    def lookup_type(self, name: str) -> Optional[Symbol]:
        """Top-level definition (module/interface/package/class/program)."""
        with self._lock:
            syms = self._by_name.get(name)
        if not syms:
            return None
        # Prefer a container kind if several share the name.
        for s in syms:
            if s.kind in (
                SymbolKind.MODULE, SymbolKind.INTERFACE, SymbolKind.PACKAGE,
                SymbolKind.CLASS, SymbolKind.PROGRAM,
            ):
                return s
        return syms[0]

    def lookup_package_member(self, pkg: str, member: str) -> Optional[Symbol]:
        with self._lock:
            members = self._pkg_members.get(pkg)
        if not members:
            return None
        return members.get(member)

    def definitions_in(self, path: str) -> List[Symbol]:
        with self._lock:
            return list(self._by_file.get(norm_path(path), []))

    def all_definitions(self) -> List[Symbol]:
        with self._lock:
            return [s for syms in self._by_name.values() for s in syms]

    def package_names(self) -> List[str]:
        with self._lock:
            return list(self._pkg_members.keys())

    def is_known_package(self, pkg: str) -> bool:
        with self._lock:
            return pkg in self._pkg_members
