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
"""Core SystemVerilog refactoring engine.

Design
------
* Backend is pluggable. Default / fallback is tree-sitter
  (``tree-sitter-systemverilog`` grammar via ``tree-sitter-language-pack``),
  which is pure Python and fast enough for million-line projects.
* An optional ``slang`` backend (``pyslang``) provides higher-precision
  semantic type-reference resolution when installed.
* Renaming is done with **node-level token replacement**: we locate the exact
  identifier leaf nodes from the parse tree and splice only those byte spans.
  This makes it impossible to corrupt comments, string literals, or accidentally
  rewrite a substring of an unrelated identifier.

Two rename modes:
* ``TYPE``    - a module / interface / package / class *type* name. We rewrite
  ``type_identifier``-class nodes (and definition names) across the whole
  project -> true cross-file rename.
* ``SCOPED``  - a signal / port / variable / parameter / function / task used
  inside a definition. We rewrite value-identifier nodes whose name matches,
  confined to the declaring scope -> no accidental cross-module clobbering.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Tuple

from .symbols import Location, Symbol, SymbolKind
from .util import norm_path


class RenameKind(str, Enum):
    TYPE = "type"
    SCOPED = "scoped"


@dataclass
class Target:
    kind: RenameKind
    old_name: str
    scope_file: str
    scope_start: int
    scope_end: int
    project_wide: bool
    enclosing_kind: Optional[str] = None


@dataclass
class Edit:
    file: str
    start: int
    end: int
    old: str
    new: str
    line: int
    col: int


@dataclass
class RenameResult:
    edits: List[Edit] = field(default_factory=list)
    changed_files: Dict[str, str] = field(default_factory=dict)  # file -> new text
    target: Optional[Target] = None

    @property
    def file_count(self) -> int:
        return len(self.changed_files)


# --- tree-sitter node-type taxonomy ---------------------------------------
# Type-reference node types denote a *type name* (module/interface/package/
# class/type). Everything else ending in "identifier" is treated as a value
# identifier (signal / port / variable / parameter / function / ...). This
# broad rule is far more robust than an explicit allow-list and survives
# grammar variations.
TYPE_ID_NODES = {
    "type_identifier", "class_identifier", "interface_identifier",
    "package_identifier", "net_type_identifier", "type_reference",
    "modport_identifier",
}
_EXCLUDED_VALUE = {
    "instance_identifier", "module_identifier", "interface_identifier",
    "package_identifier", "class_identifier", "net_type_identifier",
    "type_identifier", "type_reference", "modport_identifier",
}


def _is_type_id(node_type: str) -> bool:
    return node_type in TYPE_ID_NODES


def _is_value_id(node_type: str) -> bool:
    return node_type.endswith("identifier") and node_type not in _EXCLUDED_VALUE


DEF_KINDS = {
    "module_declaration", "interface_declaration", "package_declaration",
    "class_declaration", "function_declaration", "task_declaration",
    "program_declaration",
}
CONTAINER_KINDS = {
    "module_declaration", "interface_declaration", "package_declaration",
    "class_declaration", "program_declaration",
}
DECL_PARENTS = {
    "port_declaration", "net_declaration", "variable_declaration",
    "parameter_declaration", "local_parameter_declaration",
    "type_declaration", "genvar_declaration", "function_declaration",
    "task_declaration", "class_declaration", "let_declaration",
    "net_type_declaration", "specparam_declaration",
}


def _text(node) -> str:
    return node.text.decode("utf-8", "replace")


def walk(node):
    yield node
    for c in node.children:
        yield from walk(c)


def _root(tree_or_node):
    """Accept either a Tree or a Node and return the root Node."""
    return tree_or_node.root_node if hasattr(tree_or_node, "root_node") else tree_or_node


def _innermost(nodes):
    """Return one node per source token.

    A token may be represented by several parse nodes (e.g. an outer
    ``hierarchical_identifier`` wrapping the real ``simple_identifier`` leaf,
    sometimes with an identical span). Collapse identical spans to a single
    node, then drop any node that is strictly nested inside another, so each
    token is rewritten exactly once."""
    uniq = {}
    for n in nodes:
        uniq[(n.start_byte, n.end_byte)] = n
    out = []
    items = list(uniq.values())
    for n in items:
        has_inner = any(
            d is not n and d.start_byte > n.start_byte and d.end_byte < n.end_byte
            for d in items
        )
        if not has_inner:
            out.append(n)
    return out


# ---------------------------------------------------------------------------
class TreeSitterBackend:
    """tree-sitter based analysis backend (always available)."""

    def __init__(self):
        from tree_sitter import Language, Parser

        def _to_language(obj):
            if isinstance(obj, Language):
                return obj
            return Language(obj)  # wrap a raw PyCapsule from a grammar package

        lang = None
        # Preferred: a PyPI package that ships a prebuilt grammar (no network).
        try:
            import tree_sitter_systemverilog as _ts_sv
            lang = _to_language(_ts_sv.language())
        except Exception:
            lang = None
        # Fallback: language-pack (downloads grammar on first use).
        if lang is None:
            from tree_sitter_language_pack import get_language
            lang = _to_language(get_language("systemverilog"))
        self._Parser = Parser
        self._lang = lang
        self._parser = Parser()
        self._parser.language = lang

    def parse(self, text: str):
        return self._parser.parse(text.encode("utf-8"))

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def def_name_node(def_node):
        # The name is the first identifier-like descendant (it always appears
        # right after the definition keyword, before any body / ports).
        for n in walk(def_node):
            if n is def_node:
                continue
            if _is_value_id(n.type) or _is_type_id(n.type):
                return n
        return None

    @staticmethod
    def is_def_name(node) -> bool:
        if not (_is_value_id(node.type) or _is_type_id(node.type)):
            return False
        p = node.parent
        while p is not None:
            if p.type in CONTAINER_KINDS:
                dn = TreeSitterBackend.def_name_node(p)
                return dn is not None and (
                    dn.start_byte == node.start_byte and dn.end_byte == node.end_byte
                )
            p = p.parent
        return False

    @staticmethod
    def is_type_ref(node) -> bool:
        if _is_type_id(node.type):
            return True
        if TreeSitterBackend.is_def_name(node):
            return True
        p = node.parent
        if p is not None and p.type in {
            "module_instantiation", "interface_instantiation",
            "program_instantiation", "checker_instantiation",
        }:
            # the type is the direct identifier child of the instantiation
            return True
        return False

    @staticmethod
    def nearest_def_ancestor(node, kinds=DEF_KINDS):
        p = node.parent
        while p is not None:
            if p.type in kinds:
                yield p
            p = p.parent

    @staticmethod
    def decl_of_name_exists(scope_root, name: str) -> bool:
        for n in walk(scope_root):
            if _text(n) != name:
                continue
            if n.parent is not None and n.parent.type in DECL_PARENTS:
                return True
            if TreeSitterBackend.is_def_name(n):
                return True
        return False

    def classify(self, tree, row: int, col: int) -> Optional[Target]:
        """Given a cursor (0-based row/col), decide what to rename."""
        root = _root(tree)
        node = root.descendant_for_point_range((row, col), (row, col))
        if node is None:
            return None
        # climb to an identifier leaf
        cur = node
        while cur is not None and not _is_value_id(cur.type) and not _is_type_id(cur.type):
            nxt = None
            for c in cur.children:
                if c.start_point <= (row, col) <= c.end_point:
                    nxt = c
                    break
            if nxt is None:
                break
            cur = nxt
        if cur is None or (not _is_value_id(cur.type) and not _is_type_id(cur.type)):
            # try any identifier ancestor
            p = node
            found = None
            while p is not None:
                if _is_value_id(p.type) or _is_type_id(p.type):
                    found = p
                    break
                p = p.parent
            if found is None:
                return None
            cur = found

        name = _text(cur)
        if not name:
            return None

        # TYPE rename?
        if self.is_type_ref(cur):
            return Target(
                kind=RenameKind.TYPE, old_name=name,
                scope_file="", scope_start=0, scope_end=0,
                project_wide=True,
                enclosing_kind="type",
            )

        # SCOPED rename: find the declaring scope (innermost def that declares it)
        scope = None
        for anc in self.nearest_def_ancestor(cur):
            if self.decl_of_name_exists(anc, name):
                scope = anc
                break
        if scope is None:
            # fall back to innermost def ancestor (e.g. rename a top-level signal)
            scope = next(self.nearest_def_ancestor(cur), None)
        if scope is None:
            # truly top-level (no enclosing definition) -> whole file
            return Target(
                kind=RenameKind.SCOPED, old_name=name,
                scope_file="", scope_start=root.start_byte, scope_end=root.end_byte,
                project_wide=False, enclosing_kind=None,
            )
        return Target(
            kind=RenameKind.SCOPED, old_name=name,
            scope_file="", scope_start=scope.start_byte, scope_end=scope.end_byte,
            project_wide=False, enclosing_kind=scope.type,
        )

    # -- collect reference nodes -----------------------------------------
    def type_ref_nodes(self, tree, name: str):
        out = []
        for n in walk(_root(tree)):
            if _text(n) != name:
                continue
            if self.is_type_ref(n):
                out.append(n)
        return _innermost(out)

    def scoped_ref_nodes(self, tree, name: str, scope_start: int, scope_end: int):
        out = []
        for n in walk(_root(tree)):
            if not _is_value_id(n.type):
                continue
            if _text(n) != name:
                continue
            if scope_start <= n.start_byte and n.end_byte <= scope_end:
                out.append(n)
        return _innermost(out)

    def package_qualified_refs(self, tree, pkg: str, name: str):
        """Best-effort: qualified references like ``pkg::name`` in another file."""
        out = []
        for n in walk(_root(tree)):
            if not _is_value_id(n.type) or _text(n) != name:
                continue
            p = n.parent
            if p is not None and p.type in {"select", "class_qualifier", "scoped_identifier"}:
                # one of the siblings should name the package
                for sib in p.children:
                    if _text(sib) == pkg:
                        out.append(n)
                        break
        return out


class SlangBackend:
    """Optional, higher-precision backend using pyslang (if installed).

    Provides a more accurate set of type references by querying slang's
    elaborated symbol table. Falls back to the tree-sitter result when a
    symbol cannot be resolved.
    """

    def __init__(self):
        try:
            import pyslang  # type: ignore
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("pyslang not installed") from exc
        self._pyslang = pyslang

    def type_references(self, project: Dict[str, str], type_name: str):
        """Cross-file references to ``type_name`` via pyslang's elaborated
        symbol table.

        Returns a list of ``(file, start_byte, end_byte)`` tuples. This is the
        L2 "semantic precision" path: pyslang elaborates the whole project so it
        resolves package-scoped types (``pkg::member``), parameterized types and
        typedefs that tree-sitter alone cannot see.

        Best-effort and version-tolerant: pyslang's Python API has shifted
        across releases, so *any* API/version mismatch returns ``[]``. The
        engine then falls back to tree-sitter analysis -- this method must
        never raise into the caller.
        """
        pyslang = self._pyslang
        try:
            comp = pyslang.Compilation()
            for path, text in project.items():
                comp.addSyntaxTree(pyslang.SyntaxTree.fromText(text, path))
            root = comp.getRoot()
            result = root.lookupName(type_name)
        except Exception:
            return []

        if result is None:
            return []
        symbols = result if isinstance(result, (list, tuple)) else [result]

        refs: List[Tuple[str, int, int]] = []
        try:
            for sym in symbols:
                for ref in sym.getReferences():
                    loc = ref.location if hasattr(ref, "location") else ref
                    off = int(loc.offset)
                    refs.append((str(loc.filePath), off, off + len(type_name)))
        except Exception:
            return []
        return refs


class SVEngine:
    def __init__(self, backend: str = "auto"):
        self.ts = TreeSitterBackend()
        self.slang = None
        if backend in ("slang", "auto"):
            try:
                self.slang = SlangBackend()
                self.backend_name = "slang"
            except Exception:
                self.backend_name = "treesitter"
        else:
            self.backend_name = "treesitter"

    # -- public API -------------------------------------------------------
    def parse(self, text: str):
        return self.ts.parse(text)

    def classify(self, tree, row: int, col: int) -> Optional[Target]:
        return self.ts.classify(tree, row, col)

    def rename(
        self,
        project: Dict[str, str],
        cursor_file: str,
        row: int,
        col: int,
        new_name: str,
    ) -> RenameResult:
        # Parse only what is needed: classify on the cursor file, then parse
        # other files lazily. A cheap substring check skips files that don't
        # even mention the symbol, which is what makes million-line / many-file
        # projects scale (only relevant files are ever fully parsed & walked).
        cursor_file = norm_path(cursor_file)
        cursor_tree = self.ts.parse(project[cursor_file])
        target = self.ts.classify(cursor_tree.root_node, row, col)
        if target is None:
            return RenameResult(target=None)

        old = target.old_name
        edits: List[Edit] = []
        if target.kind == RenameKind.TYPE:
            if self.slang is not None:
                # L2 path: pyslang gives precise cross-file references
                # (resolves pkg::member / typedefs), avoiding the substring
                # false-positives the tree-sitter fallback can hit.
                refs = self.semantic_references(old, project)
                # Always rename the declaration name itself (reliable via
                # tree-sitter) so a TYPE rename is never left with a stale
                # definition even if slang's reference set omits the def site.
                decl = self._declaration_span(old, cursor_file, project[cursor_file])
                if decl is not None:
                    refs = refs + [decl]
                seen = set()
                for (f, s, e) in refs:
                    if (f, s, e) in seen:
                        continue
                    seen.add((f, s, e))
                    edits.append(self._mk_edit_bytes(f, project[f], s, e, new_name))
            else:
                for f, text in project.items():
                    if old not in text:
                        continue
                    tree = self.ts.parse(text)
                    for n in self.ts.type_ref_nodes(tree, old):
                        edits.append(self._mk_edit(f, text, n, new_name))
        else:
            text = project[cursor_file]
            tree = self.ts.parse(text)
            for n in self.ts.scoped_ref_nodes(tree, old, target.scope_start, target.scope_end):
                edits.append(self._mk_edit(cursor_file, text, n, new_name))

        # materialise changed files
        by_file: Dict[str, List[Edit]] = {}
        for e in edits:
            by_file.setdefault(e.file, []).append(e)
        changed: Dict[str, str] = {}
        for f, f_edits in by_file.items():
            changed[f] = _apply_edits(project[f], f_edits)

        return RenameResult(edits=edits, changed_files=changed, target=target)

    # -- L2 semantic precision -----------------------------------------
    def semantic_references(
        self, type_name: str, project: Dict[str, str]
    ) -> List[Tuple[str, int, int]]:
        """Precise cross-file references to a *type* name.

        Uses the pyslang backend when available (L2: elaborated, resolves
        ``pkg::member`` and typedefs), otherwise falls back to tree-sitter
        identifier matching. Returns a list of ``(file, start_byte, end_byte)``.

        This is the single source of truth for TYPE-level rename and for any
        future "find references" UI; callers must not re-implement the
        tree-sitter fallback.
        """
        if self.slang is not None:
            try:
                refs = self.slang.type_references(project, type_name)
                if refs:
                    return refs
            except Exception:
                pass
        out: List[Tuple[str, int, int]] = []
        for f, text in project.items():
            if type_name not in text:
                continue
            tree = self.ts.parse(text)
            for n in self.ts.type_ref_nodes(tree, type_name):
                out.append((f, n.start_byte, n.end_byte))
        return out

    def _declaration_span(self, name: str, file: str, text: str):
        """Byte span of the *declaration* name ``name`` in ``text`` (module /
        interface / package / class heading). Tree-sitter based and reliable;
        used to guarantee a TYPE rename never leaves a stale definition.
        """
        container_kinds = {
            "module_declaration",
            "interface_declaration",
            "package_declaration",
            "class_declaration",
            "program_declaration",
        }
        tree = self.ts.parse(text)
        for n in walk(_root(tree)):
            if n.type in container_kinds:
                dn = self.ts.def_name_node(n)
                if dn is not None and _text(dn) == name:
                    return (file, dn.start_byte, dn.end_byte)
        return None

    def extract_variable(
        self,
        project: Dict[str, str],
        file: str,
        start: int,
        end: int,
        new_name: Optional[str] = None,
    ) -> RenameResult:
        file = norm_path(file)
        text = project[file]
        expr = text[start:end]
        tree = self.ts.parse(text)
        # find enclosing module/interface/package/class
        node = _root(tree)
        cur = node.descendant_for_point_range(
            _byte_to_point(text, start), _byte_to_point(text, end)
        )
        scope = None
        p = cur
        while p is not None:
            if p.type in ("module_declaration", "interface_declaration",
                          "package_declaration", "class_declaration"):
                scope = p
                break
            p = p.parent
        if scope is None:
            scope = node
        name = new_name or _gen_name(text, "extracted_sig")
        # insertion point for the new declaration
        items = [c for c in scope.children if c.type == "module_item"]
        if items:
            insert_pos = items[0].start_byte
        else:
            brace = _first_brace(scope)
            insert_pos = brace.end_byte if brace is not None else scope.start_byte
        decl = f"  logic {name};\n  assign {name} = {expr};\n"
        # Build both edits on the ORIGINAL byte coordinates, then apply once.
        edits = [
            Edit(file=file, start=insert_pos, end=insert_pos, old="",
                 new=decl, line=_line_of(text, insert_pos), col=1),
            Edit(file=file, start=start, end=end, old=expr, new=name,
                 line=_line_of(text, start), col=1),
        ]
        new_text = _apply_edits(text, edits)
        return RenameResult(edits=edits, changed_files={file: new_text}, target=None)

    # --- extraction beyond expression level (INTERFACES.md §4.1) ---------
    @staticmethod
    def _enclosing_module(node):
        """Return the innermost module/interface declaration at/above node."""
        cur = node
        while cur is not None:
            if cur.type in ("module_declaration", "interface_declaration"):
                return cur
            cur = cur.parent
        return None

    @staticmethod
    def _declared_names(scope) -> set[str]:
        """Signal names declared as ports or data inside ``scope``."""
        names: set[str] = set()
        for n in walk(scope):
            if n.type in ("ansi_port_declaration", "port_declaration",
                          "data_declaration", "net_declaration",
                          "variable_decl_assignment", "input_declaration",
                          "output_declaration", "inout_declaration"):
                for c in walk(n):
                    if c.type in ("simple_identifier", "identifier"):
                        names.add(_text(c))
        return names

    _DECL_CONTEXTS = frozenset({
        "data_declaration", "net_declaration", "variable_decl_assignment",
        "ansi_port_declaration", "port_declaration", "input_declaration",
        "output_declaration", "inout_declaration", "list_of_ports",
        "module_ansi_header", "module_nonansi_header",
    })

    @classmethod
    def _is_declaration_name(cls, node) -> bool:
        """True when an identifier is a declaration/port name, not a usage."""
        p = node.parent
        while p is not None:
            if p.type in cls._DECL_CONTEXTS:
                return True
            p = p.parent
        return False

    def _signal_roles(self, scope, external: set[str]) -> Dict[str, set[str]]:
        """Best-effort read/write roles for ``external`` signals in ``scope``.

        Declaration/port names are skipped (otherwise every declared signal
        would look like a read). ``output`` when the signal appears inside an
        assignment lvalue, otherwise ``input``.
        """
        roles: Dict[str, set[str]] = {s: set() for s in external}
        for n in walk(scope):
            if n.type not in ("simple_identifier", "identifier"):
                continue
            name = _text(n)
            if name not in roles or self._is_declaration_name(n):
                continue
            is_lvalue = False
            p = n.parent
            while p is not None and p is not scope:
                if p.type in ("net_lvalue", "variable_lvalue", "lvalue"):
                    is_lvalue = True
                    break
                p = p.parent
            roles[name].add("write" if is_lvalue else "read")
        return roles

    def extract_module(
        self,
        project: Dict[str, str],
        file: str,
        start: int,
        end: int,
        new_name: Optional[str] = None,
        ports: Optional[List[Dict[str, str]]] = None,
    ) -> RenameResult:
        """Extract a contiguous statement range into a standalone module.

        ``start``/``end`` are UTF-8 byte offsets (same contract as
        ``extract_variable``). Port directions are inferred best-effort unless
        ``ports`` explicitly provided by the caller (UI-confirmed values).
        Returns a ``RenameResult``; port metadata is attached to ``result.ports``
        for the web layer (see INTERFACES.md §4.1).
        """
        file = norm_path(file)
        text = project[file]
        sb = text.encode("utf-8")
        if not (0 <= start < end <= len(sb)):
            raise ValueError("invalid byte range")
        tree = self.ts.parse(text)
        root = _root(tree)
        cur = root.descendant_for_point_range(
            _byte_to_point(text, start), _byte_to_point(text, end))
        scope = self._enclosing_module(cur)
        if scope is None:
            raise ValueError("no enclosing module/interface for selected range")

        # Expand a partial selection to the smallest complete module_item.
        # Extracting a bare expression would generate an invalid module body
        # (and leave a stray ";" in the original statement).
        # ANSI headers put statements directly under module_declaration;
        # non-ANSI wraps them in module_item. Accept both shapes.
        _STMT_TYPES = frozenset({
            "module_item", "continuous_assign", "always_construct",
            "initial_construct", "data_declaration", "net_declaration",
            "function_declaration", "task_declaration", "generate_region",
        })
        real_start, real_end = start, end
        best = None
        for n in walk(scope):
            if n.type not in _STMT_TYPES:
                continue
            if n.start_byte <= start and end <= n.end_byte:
                if best is None or (n.end_byte - n.start_byte) < (best.end_byte - best.start_byte):
                    best = n
        if best is not None:
            real_start, real_end = best.start_byte, best.end_byte
        selected = sb[real_start:real_end].decode("utf-8", "replace")

        # Collect identifiers FROM THE FULL TREE, not from a standalone parse of
        # the fragment: tree-sitter mis-parses isolated "a & b" (the `b` becomes
        # a level_symbol). Only identifiers whose byte span lies inside the
        # selected statements are boundary signals.
        local_decls = set()
        external = set()
        for n in walk(scope):
            if n.type not in ("simple_identifier", "identifier"):
                continue
            if not (real_start <= n.start_byte and n.end_byte <= real_end):
                continue
            name = _text(n)
            if self._is_declaration_name(n):
                local_decls.add(name)
            else:
                external.add(name)
        external -= local_decls
        roles = self._signal_roles(scope, external)
        port_list = list(ports) if ports is not None else [
            {
                "name": s,
                "direction": "output" if roles[s] == {"write"} else (
                    "inout" if len(roles[s]) > 1 else "input"),
                "reason": "赋值左侧(外部定义)" if roles[s] == {"write"} else (
                    "读写双向" if len(roles[s]) > 1 else "仅读取(外部定义)"),
            }
            for s in sorted(external)
        ]
        # Never let the extracted module name become its own port.
        name = new_name or _gen_name(text, "extracted_mod")
        port_list = [p for p in port_list if p.get("name") != name]

        port_decl = ", ".join(
            f"{p['direction']} {p['name']}" for p in port_list)
        header = f"module {name}({port_decl});" if port_list else f"module {name};"
        conns = ", ".join(f".{p['name']}({p['name']})" for p in port_list)
        instance = f"{name} u_{name}({conns});" if port_list else f"{name} u_{name}();"
        new_mod = header + "\n" + selected.rstrip() + "\nendmodule\n\n"

        # Insert the new module BEFORE the enclosing declaration; replace the
        # selected statements with a named-port instance. Both edits are built
        # on ORIGINAL byte offsets and applied once, back-to-front.
        insert_pos = scope.start_byte
        edits = [
            Edit(file=file, start=insert_pos, end=insert_pos, old="",
                 new=new_mod, line=_line_of(text, insert_pos), col=1),
            Edit(file=file, start=real_start, end=real_end, old=selected,
                 new=instance, line=_line_of(text, real_start), col=1),
        ]
        new_text = _apply_edits(text, edits)
        result = RenameResult(edits=edits, changed_files={file: new_text}, target=None)
        result.ports = port_list  # type: ignore[attr-defined]
        result.module = new_mod   # type: ignore[attr-defined]
        result.instance = instance  # type: ignore[attr-defined]
        return result

    def extract_port(
        self,
        project: Dict[str, str],
        file: str,
        signal: str,
        direction: Optional[str] = None,
    ) -> RenameResult:
        """Promote an internal signal to a module port (idempotent)."""
        file = norm_path(file)
        text = project[file]
        sb = text.encode("utf-8")
        tree = self.ts.parse(text)
        root = _root(tree)
        target = None
        for n in walk(root):
            if n.type in ("simple_identifier", "identifier") and _text(n) == signal:
                target = n
                break
        if target is None:
            raise ValueError(f"signal not found: {signal}")
        scope = self._enclosing_module(target)
        if scope is None:
            raise ValueError("signal is not inside a module/interface")

        header = next((c for c in scope.children
                       if c.type in ("module_ansi_header", "module_nonansi_header",
                                     "interface_ansi_header", "interface_nonansi_header")), None)
        if header is None:
            raise ValueError("module header not found")
        # Already a port? (declarations in ANSI header, or non-ANSI port list)
        for n in walk(header):
            if n.type in ("simple_identifier", "identifier") and _text(n) == signal:
                return RenameResult()
        # Non-ANSI: signal appears in list_of_ports header too.
        for n in walk(header):
            if n.type == "port":
                for c in walk(n):
                    if c.type in ("simple_identifier", "identifier") and _text(c) == signal:
                        return RenameResult()

        roles = self._signal_roles(scope, {signal}).get(signal, set())
        inferred = direction is None
        direction = (direction or (
            "output" if roles == {"write"} else
            "inout" if len(roles) > 1 else "input")).lower()
        if direction not in ("input", "output", "inout"):
            raise ValueError("direction must be input/output/inout")

        # When the signal was declared internally (e.g. "logic tmp;"), remove
        # that declaration so the new ANSI port is the single declaration.
        # Otherwise "output tmp" + "logic tmp;" is a duplicate declaration.
        drop_edits = []
        for n in walk(scope):
            if n.type != "data_declaration":
                continue
            names = [c for c in walk(n)
                     if c.type in ("simple_identifier", "identifier") and _text(c) == signal]
            if not names:
                continue
            list_node = next((c for c in n.children
                              if c.type == "list_of_variable_decl_assignments"), None)
            semis = [c for c in n.children if c.type == ";"]
            if list_node is not None and len(list_node.children) == 1 and semis:
                drop_edits.append(Edit(file=file, start=n.start_byte,
                                       end=semis[0].end_byte,
                                       old=sb[n.start_byte:semis[0].end_byte].decode("utf-8", "replace"),
                                       new="", line=_line_of(text, n.start_byte), col=1))
            break

        decl = f"{direction} logic {signal}"

        plist = next((c for c in header.children
                      if c.type in ("list_of_port_declarations", "list_of_ports")), None)
        sb = text.encode("utf-8")
        if plist is not None and plist.end_byte > plist.start_byte + 2:
            # Insert before the closing ')': "..., <decl>)"
            pos = plist.end_byte - 1
            addition = ", " + decl
        elif plist is not None:
            # Empty port list "()": fill it.
            pos = plist.end_byte - 1
            addition = decl
        else:
            # No port list at all: turn "module m;" into "module m(<decl>);"
            semi = next((c for c in header.children if c.type == ";"), None)
            if semi is None:
                raise ValueError("module header semicolon not found")
            pos = semi.start_byte
            addition = f"({decl})"
        edits = [Edit(file=file, start=pos, end=pos, old="", new=addition,
                      line=_line_of(text, pos), col=1)] + drop_edits
        new_text = _apply_edits(text, edits)
        result = RenameResult(edits=edits, changed_files={file: new_text}, target=None)
        result.signal = signal        # type: ignore[attr-defined]
        result.direction = direction  # type: ignore[attr-defined]
        result.inferred = inferred    # type: ignore[attr-defined]
        return result

    def list_definitions(self, text: str, file: str = "") -> List[Symbol]:
        tree = self.ts.parse(text)
        out: List[Symbol] = []
        for n in walk(_root(tree)):
            if n.type not in CONTAINER_KINDS:
                continue
            dn = self.ts.def_name_node(n)
            if dn is None:
                continue
            kind = {
                "module_declaration": SymbolKind.MODULE,
                "interface_declaration": SymbolKind.INTERFACE,
                "package_declaration": SymbolKind.PACKAGE,
                "class_declaration": SymbolKind.CLASS,
                "program_declaration": SymbolKind.PROGRAM,
            }[n.type]
            loc = Location(
                file=file, line=n.start_point[0] + 1, col=n.start_point[1] + 1,
                start_byte=dn.start_byte, end_byte=dn.end_byte,
            )
            out.append(Symbol(name=_text(dn), kind=kind, decl=loc,
                              scope=None, scope_file=file))
        return out

    # -- internals --------------------------------------------------------
    @staticmethod
    def _mk_edit(file: str, text: str, node, new_name: str) -> Edit:
        start, end = node.start_byte, node.end_byte
        line, col = _line_of(text, start), (node.start_point[1] + 1)
        return Edit(file=file, start=start, end=end, old=_text(node),
                    new=new_name, line=line, col=col)

    @staticmethod
    def _mk_edit_bytes(file: str, text: str, start: int, end: int, new_name: str) -> Edit:
        line = _line_of(text, start)
        col = _byte_to_point(text, start)[1] + 1
        return Edit(file=file, start=start, end=end, old=text[start:end],
                    new=new_name, line=line, col=col)


def _apply_edits(text: str, edits: List[Edit]) -> str:
    sb = text.encode("utf-8")
    # Process edits from the end of the file backwards so earlier byte
    # offsets stay valid; prepend each replacement and the gap before it.
    result = bytearray()
    pos = len(sb)
    for e in sorted(edits, key=lambda x: x.start, reverse=True):
        result[0:0] = sb[e.end:pos]
        result[0:0] = e.new.encode("utf-8")
        pos = e.start
    result[0:0] = sb[0:pos]
    return result.decode("utf-8", "replace")


def _byte_to_point(text: str, byte_off: int):
    prefix = text.encode("utf-8")[:byte_off]
    row = prefix.count(b"\n")
    last = prefix.rfind(b"\n")
    col = len(prefix) - (last + 1)
    return (row, col)


def _line_of(text: str, byte_off: int) -> int:
    return text.encode("utf-8")[:byte_off].count(b"\n") + 1


def _first_brace(node):
    for c in walk(node):
        if c.type == "{" or (c.type == "anonymous" and c.text == b"{"):
            return c
    return None


def _gen_name(text: str, base: str) -> str:
    i = 0
    while True:
        cand = f"{base}_{i}"
        if cand not in text:
            return cand
        i += 1
