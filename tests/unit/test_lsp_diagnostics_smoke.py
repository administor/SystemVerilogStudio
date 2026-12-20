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
"""LSP diagnostics smoke test (requires pygls).

Exercises the *real* ``push_diagnostics`` path used by the LSP server's
``textDocument/didOpen|didChange|didSave`` handlers, using a fake language
server that captures ``publish_diagnostics`` calls. Skips cleanly when pygls
is not installed.
"""

import pytest

pytest.importorskip("pygls")

from svstudio import server as srv
from svstudio.index import SymbolIndex


class _FakeDoc:
    def __init__(self, source):
        self.source = source


class _FakeWorkspace:
    def __init__(self, docs):
        self.documents = docs


class _FakeLS:
    def __init__(self, docs=None):
        self.workspace = _FakeWorkspace(docs or {})
        self.sent = []

    def publish_diagnostics(self, uri, diags):
        self.sent.append((uri, diags))


def test_push_diagnostics_publishes_unknown_module():
    ls = _FakeLS({})
    text = "module top;\n  ghost u();\nendmodule\n"
    srv.push_diagnostics(ls, "file:///x.sv", text, SymbolIndex())
    assert ls.sent, "publish_diagnostics was never called"
    uri, diags = ls.sent[0]
    assert uri == "file:///x.sv"
    assert any("Unknown module type 'ghost'" in d.message for d in diags), diags


def test_push_diagnostics_syntax_error():
    ls = _FakeLS({})
    text = "module m;\n  assign a = (1 + 2;\nendmodule\n"
    srv.push_diagnostics(ls, "file:///y.sv", text, SymbolIndex())
    uri, diags = ls.sent[0]
    assert any(d.severity == 1 for d in diags), diags  # severity 1 == Error


def test_build_server_succeeds():
    s = srv._build_server()
    assert s is not None
    assert hasattr(s, "engine")
