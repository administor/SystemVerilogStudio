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
"""Bundled-resource resolution (svstudio.resources) + the UVM home fallback.

These guard the property that makes the standalone binary usable on a machine
with no UVM installation: a configured library wins when it is real, and an
absent/bogus one silently degrades to the library shipped inside the build
instead of pointing the simulator at nothing.
"""

import os

from svstudio import resources
from svstudio.app import StudioApp


def _make_uvm_home(root, name="uvm-x"):
    """Create a minimal but *valid* UVM home (src/uvm_pkg.sv must exist)."""
    home = os.path.join(str(root), name)
    os.makedirs(os.path.join(home, "src"), exist_ok=True)
    with open(os.path.join(home, "src", "uvm_pkg.sv"), "w", encoding="utf-8") as f:
        f.write("package uvm_pkg;\nendpackage\n")
    return home


# --- resource_path / flavour discovery ------------------------------------

def test_resource_path_finds_shipped_package_data():
    web = resources.resource_path("web")
    assert web is not None and os.path.isdir(web)


def test_resource_path_returns_none_for_absent_resource():
    assert resources.resource_path("definitely", "not", "shipped") is None
    assert resources.resource_path() is None


def test_bundled_uvm_flavors_are_all_real_homes():
    """Every advertised flavour must actually carry src/uvm_pkg.sv."""
    flavors = resources.bundled_uvm_flavors()
    assert flavors, "the repo should ship at least one UVM library"
    for name in flavors:
        home = resources.bundled_uvm_home(name)
        assert home is not None
        assert os.path.isfile(os.path.join(home, "src", "uvm_pkg.sv"))


def test_bundled_uvm_home_prefers_verilator_patched_flavor():
    """uvm_compat must come first: plain 1.2 does not elaborate on Verilator."""
    flavors = resources.bundled_uvm_flavors()
    if "uvm_compat" in flavors:
        assert resources.bundled_uvm_home() == resources.bundled_uvm_home("uvm_compat")


def test_bundled_uvm_home_unknown_flavor_is_none():
    assert resources.bundled_uvm_home("uvm-9.9") is None


# --- resolve_uvm_home priority --------------------------------------------

def test_configured_real_library_wins_over_bundled(tmp_path):
    mine = _make_uvm_home(tmp_path)
    assert resources.resolve_uvm_home(mine) == mine


def test_bogus_configured_path_falls_back_to_bundled():
    resolved = resources.resolve_uvm_home(os.path.join("Z:", "no", "such", "uvm"))
    assert resolved == resources.bundled_uvm_home()


def test_directory_without_uvm_pkg_is_not_accepted(tmp_path):
    """A path that exists but is not a UVM home must not be trusted."""
    empty = tmp_path / "looks-like-uvm"
    (empty / "src").mkdir(parents=True)
    assert resources.resolve_uvm_home(str(empty)) == resources.bundled_uvm_home()


def test_none_configured_resolves_to_bundled():
    assert resources.resolve_uvm_home(None) == resources.bundled_uvm_home()


# --- StudioApp wiring ------------------------------------------------------

def test_adapter_cfg_injects_bundled_uvm_home_when_config_is_stale():
    cfg = StudioApp._adapter_cfg(
        "simulator", "verilator",
        {"verilator": {"path": "verilator"}},
        {"uvm": {"home": "Z:/gone/uvm-1.2"}},
    )
    assert cfg["path"] == "verilator"
    assert cfg["uvm_home"] == resources.bundled_uvm_home()


def test_adapter_cfg_treats_an_empty_home_as_use_whatever_ships():
    """``home = ""`` is the portable build's documented "use the bundled UVM".

    It must stay distinguishable from "no [uvm] table at all" (which adds
    nothing), because that is how the shipped portable tools.toml opts into
    the library inside the binary without naming a machine-specific path.
    """
    cfg = StudioApp._adapter_cfg(
        "simulator", "verilator",
        {"verilator": {"path": "verilator"}},
        {"uvm": {"home": ""}},
    )
    assert cfg["uvm_home"] == resources.bundled_uvm_home()


def test_adapter_cfg_keeps_a_valid_configured_uvm_home(tmp_path):
    mine = _make_uvm_home(tmp_path)
    cfg = StudioApp._adapter_cfg(
        "simulator", "verilator",
        {"verilator": {"path": "verilator"}},
        {"uvm": {"home": mine}},
    )
    assert cfg["uvm_home"] == mine


def test_adapter_cfg_per_simulator_override_still_wins(tmp_path):
    mine = _make_uvm_home(tmp_path, "per-sim")
    cfg = StudioApp._adapter_cfg(
        "simulator", "verilator",
        {"verilator": {"path": "verilator", "uvm_home": mine}},
        {"uvm": {"home": "Z:/gone/uvm-1.2"}},
    )
    assert cfg["uvm_home"] == mine


def test_adapter_cfg_passes_an_explicit_per_simulator_home_through_verbatim():
    """The bundled-library fallback applies to the *shared default* only.

    A path spelled out under ``[simulator.<name>].uvm_home`` is a deliberate
    choice: if it is wrong the user must see their own path in the compile
    error, not a library we quietly substituted. Silently "fixing" explicit
    config is the same class of dishonesty as an adapter claiming it is
    available when its binary is missing.
    """
    cfg = StudioApp._adapter_cfg(
        "simulator", "iverilog",
        {"iverilog": {"path": "iverilog", "uvm_home": "C:/fake/uvm"}},
        {"uvm": {"home": "Z:/gone/uvm-1.2"}},
    )
    assert cfg["uvm_home"] == "C:/fake/uvm"


def test_adapter_cfg_invents_nothing_when_uvm_is_unconfigured():
    """No [uvm] table and no per-simulator key -> no uvm_home key at all.

    ``_adapter_cfg`` stays a pure projection of the config; register_adapters
    treats an empty dict as "nothing to configure", so inventing a key here
    would change adapter construction behind the user's back.
    """
    assert StudioApp._adapter_cfg("simulator", "iverilog", {"active": "iverilog"}) == {}
    cfg = StudioApp._adapter_cfg(
        "simulator", "verilator", {"verilator": {"path": "verilator"}}, {},
    )
    assert cfg == {"path": "verilator"}


def test_adapter_cfg_survives_a_malformed_uvm_section():
    """[uvm] present but not a table must not crash the composition root."""
    cfg = StudioApp._adapter_cfg(
        "simulator", "verilator", {"verilator": {"path": "verilator"}},
        {"uvm": "not-a-table"},
    )
    assert cfg == {"path": "verilator"}


def test_adapter_cfg_leaves_non_simulator_kinds_alone():
    cfg = StudioApp._adapter_cfg(
        "editor", "normal", {"normal": {}}, {"uvm": {"home": "Z:/gone"}},
    )
    assert "uvm_home" not in cfg
