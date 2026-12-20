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
"""Glue-layer + availability-honesty tests (the class of gap that let the
2026-07-26 "open folder -> empty tree" cross-thread crash ship).

Root cause of that incident (recap): the self-test suite exercised the *HTTP
route layer* (``webapp.Handler`` via a test client) and the *pure web server*
(``tests/gui/test_human_flows.py``), but **never the desktop shell**
(``svstudio.desktop`` / ``StudioApp``), where the native-dialog / worker-thread
crash actually lived. The unit tests that existed validated individual units,
not the *wiring* between them — so a broken wiring (the cross-thread
``create_file_dialog`` call) shipped silently.

This file locks the analogous wiring gaps that are still untested:

* The ``tools.toml`` -> adapter-constructor glue (``StudioApp._adapter_cfg`` +
  ``register_adapters``). ``test_sim_iverilog_uvm.py`` builds the adapter
  *directly* with ``uvm_home=`` and therefore never exercises the toml path; if
  that path breaks, nothing catches it. This is the exact same "unit green,
  wiring dark" blind spot.
* The "no 空头支票" iron rule (MEMORY.md): every adapter's ``is_available()``
  must *really probe* the backing binary and never assume True. A lying adapter
  makes ``_r_get_simulators`` report a tool as usable that will fail at runtime
  — a silent degradation of the same family as the original bug.
* ``_r_get_simulators`` must reflect that reality to the frontend.
* The desktop-shell backend must never re-introduce the cross-thread
  ``webview.create_file_dialog`` call (the backend counterpart to the
  frontend contract already locked in ``tests/contract/test_interfaces.py``).
* A malformed / absent ``tools.toml`` must never crash ``StudioApp`` boot.
"""

from __future__ import annotations

import inspect
import os
import shutil
import tempfile
import threading
import json
import urllib.request
from http.server import ThreadingHTTPServer

import svstudio.adapters as adapters_pkg
import svstudio.app as app_mod
import svstudio.webapp as webapp
from svstudio.adapters import REGISTRY, ToolKind
from svstudio.adapters.sim_iverilog import IverilogSimulatorAdapter
from svstudio.webapp import Handler, load_project


# --------------------------------------------------------------------------- #
# 1. _adapter_cfg: pulls the per-adapter sub-table from tools.toml            #
# --------------------------------------------------------------------------- #
def test_adapter_cfg_pulls_subtable():
    """[simulator] active=iverilog with a [simulator.iverilog] sub-table must
    be surfaced as the kwargs passed to the adapter constructor."""
    section = {
        "active": "iverilog",
        "iverilog": {"path": "iverilog", "vvp": "vvp", "uvm_home": "C:/fake/uvm"},
    }
    cfg = app_mod.StudioApp._adapter_cfg("simulator", "iverilog", section)
    assert cfg == {"path": "iverilog", "vvp": "vvp", "uvm_home": "C:/fake/uvm"}


def test_adapter_cfg_no_subtable_returns_empty():
    """A missing sub-table (or missing active) must yield {} — never raise,
    never pick up stray sibling keys. register_adapters() skips on {}."""
    assert app_mod.StudioApp._adapter_cfg("simulator", "iverilog", {"active": "iverilog"}) == {}
    assert app_mod.StudioApp._adapter_cfg("simulator", "iverilog", {}) == {}
    # a section that is not a dict at all is handled by the caller (skip), but
    # _adapter_cfg itself must stay safe.
    assert app_mod.StudioApp._adapter_cfg("simulator", "iverilog", {"iverilog": "not-a-dict"}) == {}


# --------------------------------------------------------------------------- #
# 2. register_adapters: END-TO-END glue (toml -> adapter instance)            #
# --------------------------------------------------------------------------- #
def test_register_adapters_wires_uvm_home_from_toml():
    """The real wiring: a [simulator.iverilog] uvm_home in tools.toml must flow
    into the resolved IverilogSimulatorAdapter.uvm_home. This is the test that
    would have caught a broken _adapter_cfg / REGISTRY.create glue — the same
    'unit green, wiring dark' class as the original bug."""
    root = tempfile.mkdtemp(prefix="svglue_")
    toml_path = os.path.join(root, "tools.toml")
    with open(toml_path, "w", encoding="utf-8") as fh:
        fh.write(
            '[simulator]\n'
            'active = "iverilog"\n'
            'iverilog.path = "iverilog"\n'
            'iverilog.uvm_home = "C:/fake/uvm"\n'
        )
    app = app_mod.StudioApp().configure(toml_path).register_adapters()
    sim = app.adapters.get(ToolKind.SIMULATOR)
    assert isinstance(sim, IverilogSimulatorAdapter), \
        "active simulator adapter must be the iverilog adapter resolved from toml"
    assert sim.uvm_home == "C:/fake/uvm", \
        "tools.toml [simulator.iverilog] uvm_home must reach the adapter constructor"


def test_register_adapters_skips_unknown_and_missing():
    """A section naming an adapter that is not (yet) registered, or with no
    active tool, must be skipped gracefully — the IDE still boots."""
    root = tempfile.mkdtemp(prefix="svglue2_")
    toml_path = os.path.join(root, "tools.toml")
    with open(toml_path, "w", encoding="utf-8") as fh:
        fh.write(
            '[simulator]\n'
            'active = "nonexistent_adapter_xyz"\n'   # not registered -> skip
            '[waveform]\n'                            # no active key -> skip
        )
    app = app_mod.StudioApp().configure(toml_path).register_adapters()
    # nothing should have crashed; adapters dict reflects only resolvable tools
    assert ToolKind.SIMULATOR not in app.adapters


# --------------------------------------------------------------------------- #
# 3. Malformed / absent tools.toml must not crash boot                        #
# --------------------------------------------------------------------------- #
def test_read_tools_toml_absent_returns_empty():
    missing = os.path.join(tempfile.mkdtemp(prefix="svglue3_"), "does_not_exist.toml")
    assert app_mod.StudioApp._read_tools_toml(missing) == {}


def test_read_tools_toml_malformed_returns_empty():
    root = tempfile.mkdtemp(prefix="svglue4_")
    bad = os.path.join(root, "tools.toml")
    with open(bad, "w", encoding="utf-8") as fh:
        fh.write("this is = = not valid toml [[[")
    assert app_mod.StudioApp._read_tools_toml(bad) == {}


def test_malformed_tools_toml_is_loud_not_silent(caplog):
    """Degrading to "no tools" without saying why is the worst failure mode.

    A config syntax error looks identical to "the tools are not installed",
    which cost a full debugging cycle once (a duplicated ``[uvm]`` table header
    silently disabled *every* adapter). Booting must still succeed, but it must
    complain.
    """
    root = tempfile.mkdtemp(prefix="svglue5_")
    bad = os.path.join(root, "tools.toml")
    with open(bad, "w", encoding="utf-8") as fh:
        fh.write("[uvm]\nhome = 'a'\n[uvm]\nhome = 'b'\n")  # duplicate table
    with caplog.at_level("ERROR"):
        assert app_mod.StudioApp._read_tools_toml(bad) == {}
    assert any("invalid" in r.message.lower() or "invalid" in r.getMessage().lower()
               for r in caplog.records), caplog.text


def test_shipped_tools_toml_is_parseable_and_complete():
    """The config we actually ship must parse -- otherwise every adapter dies.

    ``_read_tools_toml`` is deliberately non-fatal, so a broken shipped config
    would not raise anywhere; it would just make the whole IDE tool-less. Assert
    on the real file, not a fixture.
    """
    shipped = app_mod.DEFAULT_TOOLS_TOML
    assert os.path.isfile(shipped), shipped
    cfg = app_mod.StudioApp._read_tools_toml(shipped)
    assert cfg, f"shipped {shipped} failed to parse (syntax error?)"
    # The sections the IDE relies on must all survive the round-trip.
    for section in ("editor", "simulator", "waveform", "linter", "formatter"):
        assert section in cfg, f"[{section}] missing from shipped tools.toml"
        assert cfg[section].get("active"), f"[{section}].active must be set"


# --------------------------------------------------------------------------- #
# 4. Availability honesty audit (iron rule: is_available() must really probe) #
# --------------------------------------------------------------------------- #
def test_no_adapter_lies_about_availability():
    """Every adapter that wraps an external binary must report False when given
    a bogus path — it must *probe*, never assume True (the 空头支票 anti-pattern
    from MEMORY.md).

    Adapters that wrap a binary declare a ``path`` constructor arg, so feeding a
    bogus one is meaningful. Built-in adapters (e.g. ``editor:normal``) take no
    ``path`` at all — their ``is_available()`` is a constant *truthful* answer
    (the editor is always present), so for them we only require a bool, never a
    false-positive guard. ``REGISTRY.create`` silently drops config keys an
    adapter doesn't accept (tools.toml is shared across all kinds), so we
    classify by inspecting the constructor signature rather than relying on a
    TypeError that the key-dropping now suppresses."""
    for kind in ToolKind:
        for name in REGISTRY.names(kind):
            cls = REGISTRY._registry[kind][name]
            params = inspect.signature(cls).parameters
            accepts_path = "path" in params or any(
                p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
            if not accepts_path:
                # built-in (wraps no binary) -> just require a truthful bool
                inst = REGISTRY.create(kind, name)
                assert isinstance(inst.is_available(), bool), \
                    f"{kind.value}:{name} is_available() must return bool"
                continue
            inst = REGISTRY.create(kind, name, path="definitely_not_a_real_binary_xyz")
            assert inst.is_available() is False, \
                f"{kind.value}:{name} reported available for a non-existent binary " \
                "(is_available must really probe, not assume True)"


def test_all_registered_adapters_report_bool_availability():
    """Defensive: is_available() must return a real bool for every adapter,
    never None / never raise — so _r_get_simulators can't be fed garbage."""
    for kind in ToolKind:
        for name in REGISTRY.names(kind):
            inst = REGISTRY.create(kind, name)
            avail = inst.is_available()
            assert isinstance(avail, bool), \
                f"{kind.value}:{name} is_available() returned {avail!r}, expected bool"


# --------------------------------------------------------------------------- #
# 5. _r_get_simulators reflects real availability to the frontend            #
# --------------------------------------------------------------------------- #
def _start_server():
    proj = tempfile.mkdtemp(prefix="svsims_")
    with open(os.path.join(proj, "top.sv"), "w") as f:
        f.write("module top; endmodule\n")
    load_project(proj)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{port}"


def test_simulators_endpoint_reflects_reality():
    """The frontend picker must show a tool as available only when it actually
    is.

    The endpoint's flag is compared against an *independent* probe rather than
    a hardcoded expectation: which simulators exist depends on the machine
    (Verilator, for instance, may or may not be installed), and a test that
    bakes in one machine's inventory starts lying the moment that changes.
    What must hold everywhere is agreement between what the UI is told and
    what the adapter actually finds.
    """
    server, base = _start_server()
    try:
        raw = urllib.request.urlopen(base + "/api/simulators").read()
        data = json.loads(raw)
        by_name = {s["name"]: s for s in data["simulators"]}
        # No backend is guaranteed to be installed on a given host: the only
        # invariant is that the endpoint agrees with an independent probe.
        for name, entry in by_name.items():
            truth = REGISTRY.create(ToolKind.SIMULATOR, name).is_available()
            assert entry["available"] is truth, (
                f"/api/simulators says {name} available={entry['available']} but "
                f"the adapter probes {truth} -- the picker must not misreport"
            )
    finally:
        server.shutdown()


# --------------------------------------------------------------------------- #
# 6. Backend source lock: never re-introduce the cross-thread dialog call     #
# --------------------------------------------------------------------------- #
def test_webapp_pick_folder_never_calls_create_file_dialog():
    """The 2026-07-26 crash was caused by invoking the pywebview WinForms
    ``create_file_dialog`` from a worker thread (it touches parent.Handle and
    crashes silently). The pure-web fallback in webapp.py must never call it.
    The frontend side of this is already locked in test_interfaces.py; this
    guards the backend."""
    src = open(webapp.__file__, encoding="utf-8").read()
    # An *actual call* (parenthesised) must not appear; a prose comment about
    # why we avoid it is fine.
    assert "webview.create_file_dialog(" not in src, \
        "webapp must not call webview.create_file_dialog (cross-thread crash)"
