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
"""Tests for the unified application orchestration layer (svstudio.app).

These exercise StudioApp's wiring without a browser (Playwright GUI flows live
in tests/gui). They also verify the *wrap, don't replace* contract: starting a
server through StudioApp and hitting Handler-backed endpoints behaves exactly
like the old direct webapp path, so the rest of the suite stays green.
"""

import json
import os
import tempfile
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

from svstudio.app import StudioApp
from svstudio.adapters import ToolKind, REGISTRY
from svstudio.suite import SVStudio
from svstudio.sync.local import LocalTransport


def _make_project():
    root = tempfile.mkdtemp(prefix="svapp_")
    with open(os.path.join(root, "top.sv"), "w", encoding="utf-8") as f:
        f.write("module top;\n  reg clk;\nendmodule\n")
    with open(os.path.join(root, "sub.sv"), "w", encoding="utf-8") as f:
        f.write("module sub(input clk, output q); assign q=clk; endmodule\n")
    return root


def test_configure_and_register_adapters():
    app = StudioApp().configure().register_adapters()
    # Editor adapter default is "normal" (tools.toml: active = "normal").
    ed = app.active_adapter(ToolKind.EDITOR)
    assert ed is not None
    assert ed.name == "normal"
    # Waveform adapter (gtkwave) is now implemented and configured as active.
    wave = app.active_adapter(ToolKind.WAVEFORM)
    assert wave is not None
    assert wave.name == "gtkwave"
    # Simulator default is whatever tools.toml marks active (currently
    # "verilator"); assert the resolved adapter matches the configuration
    # rather than hardcoding a name, so switching the default stays a
    # one-line config change. Linter/Formatter are configured active
    # ("verible") in adapters/tools.toml, so they resolve to their adapters
    # too (registered even if the binary is absent; availability is checked
    # at call time). No capability crashes the IDE either way.
    sim = app.active_adapter(ToolKind.SIMULATOR)
    assert sim is not None
    assert sim.name == app._tools_cfg["simulator"]["active"]
    lint = app.active_adapter(ToolKind.LINTER)
    assert lint is not None and lint.name == "verible"
    fmt = app.active_adapter(ToolKind.FORMATTER)
    assert fmt is not None and fmt.name == "verible"
    # summary reports every kind, with None where no adapter resolved.
    summary = app.adapter_summary()
    assert summary["editor"] == "normal"
    assert summary["waveform"] == "gtkwave"
    assert summary["simulator"] == app._tools_cfg["simulator"]["active"]


def test_register_adapters_handles_missing_toml():
    # A nonexistent config file must not break boot — just no adapters.
    app = StudioApp(tools_toml="/no/such/tools.toml").configure().register_adapters()
    assert app.adapters == {}


def test_init_sync_defaults_to_local_transport():
    app = StudioApp().configure().init_sync()
    assert isinstance(app.sync, LocalTransport)


def test_load_extensions_activates_builtins():
    app = StudioApp().configure().register_adapters().load_extensions()
    # The first-party RefactorExtension auto-loads and registers its commands.
    cmds = app.extension_commands()
    assert "svstudio.refactor.rename" in cmds
    assert "svstudio.refactor.extract" in cmds
    assert any(getattr(e, "id", "") == "svstudio.refactor" for e in app.extensions)


def test_status_introspection():
    app = (
        StudioApp()
        .configure()
        .register_adapters()
        .load_extensions()
        .init_sync()
    )
    st = app.status()
    assert st["adapters"]["editor"] == "normal"
    assert st["sync"] == "LocalTransport"
    assert "svstudio.refactor.rename" in st["commands"]
    assert st["root"] is None


def test_missing_adapter_does_not_break_status():
    # Force a config that names an adapter that is not registered.
    app = StudioApp().configure()
    app._tools_cfg = {"editor": {"active": "does_not_exist"}}
    app.register_adapters()
    assert app.active_adapter(ToolKind.EDITOR) is None
    assert app.status()["adapters"]["editor"] is None


def test_full_lifecycle_server_serves_endpoints():
    root = _make_project()
    app = (
        StudioApp()
        .configure()
        .register_adapters()
        .load_extensions()
        .init_sync()
    )
    app.load_project(root)
    server = app.start_server("127.0.0.1", 0, open_browser=False)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        def get(p):
            return json.loads(urllib.request.urlopen(base + p).read())

        # status reflects the opened project (normalize drive-letter case on
        # Windows, where abspath may lowercase the drive).
        st = get("/api/status")
        assert st["ok"] is True
        assert os.path.normcase(st["root"]) == os.path.normcase(root)

        # version endpoint still works through the orchestration layer
        ver = get("/api/version")
        assert ver["name"] == "SystemVerilogStudio"

        # tree is served from the loaded project
        tree = get("/api/tree")
        names = {n["name"] for n in _flatten(tree["tree"])}
        assert "top.sv" in names and "sub.sv" in names
    finally:
        server.shutdown()
        app.shutdown()


def _flatten(nodes):
    out = []
    for n in nodes:
        out.append(n)
        if n.get("children"):
            out.extend(_flatten(n["children"]))
    return out


def test_build_suite_injects_resolved_adapters():
    app = StudioApp().configure().register_adapters().build_suite()
    s = app.suite()
    assert isinstance(s, SVStudio)
    # The simulator adapter StudioApp resolved from tools.toml is the exact
    # instance the suite uses -- no second discovery, no binary-path drift.
    assert s._injected.get(ToolKind.SIMULATOR) is app.active_adapter(ToolKind.SIMULATOR)
    # tools.toml "active" simulator becomes the baseline pin (currently
    # "verilator"); read it from config so a default switch needs no test edit.
    assert app.suite().active_simulator() == app._tools_cfg["simulator"]["active"]


def test_load_project_shares_suite_with_webapp():
    import svstudio.webapp as webapp_mod

    root = _make_project()
    app = (
        StudioApp()
        .configure()
        .register_adapters()
        .load_extensions()
        .init_sync()
    )
    app.load_project(root)
    # The exact suite instance is exported to the HTTP backend module global
    # and returned by its lazy accessor -- one source of truth for all surfaces.
    assert webapp_mod._SUITE is app.suite()
    assert webapp_mod._suite() is app.suite()


def test_project_simulator_overrides_tools_toml():
    import json

    root = _make_project()
    # per-project override in .svproject.json
    with open(os.path.join(root, ".svproject.json"), "w", encoding="utf-8") as f:
        json.dump({"version": "0.1.0", "simulator": "verilator"}, f)
    app = StudioApp().configure().register_adapters()
    app.load_project(root)
    # project pin wins over the tools.toml active selection
    assert app.suite().active_simulator() == "verilator"

