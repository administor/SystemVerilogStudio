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
"""Environment sanitising for spawned tools (``svstudio.adapters.procenv``).

Every case here is a bug that actually happened: a host-injected 380 KB
environment variable made *every* Cygwin toolchain spawn fail, so a 40-minute
Verilator UVM build died at the archive step with
``xargs: environment is too large for exec`` and then an unrelated-looking
``ld: cannot find uart_uvm__ALL.a``.
"""

from __future__ import annotations

import logging
import os

import pytest

from svstudio.adapters.procenv import (
    CYGWIN_EXEC_LIMIT,
    ESSENTIAL_VARS,
    MAX_VAR_BYTES,
    argv_size,
    env_size,
    sanitized_env,
)


def test_oversized_variable_is_dropped_on_every_platform():
    """A >32 KB variable cannot survive execve on Linux either (E2BIG)."""
    env = {"PATH": "/usr/bin", "HUGE": "x" * (MAX_VAR_BYTES + 1)}
    out = sanitized_env(env, total_budget=None)
    assert "HUGE" not in out
    assert out["PATH"] == "/usr/bin"


def test_small_environment_is_left_completely_alone():
    """No silent rewriting when nothing would break."""
    env = {"PATH": "/usr/bin", "MY_PROJECT_FLAG": "1", "NOISE": "y" * 100}
    assert sanitized_env(env, total_budget=None) == env


def test_budget_prunes_largest_non_essentials_first_and_stops_there():
    """Sacrifice the biggest offender, then stop -- pruning past the budget
    would be taking away variables the build might legitimately need."""
    env = {
        "PATH": "/usr/bin",
        "SMALL": "s" * 100,
        "BIG": "b" * 4000,
        "BIGGER": "g" * 8000,
    }
    out = sanitized_env(env, total_budget=5000)
    assert env_size(out) <= 5000
    assert "BIGGER" not in out, "largest non-essential must go first"
    assert out["BIG"] == env["BIG"], "dropping BIGGER already fit the budget"
    assert out["SMALL"] == env["SMALL"]
    assert out["PATH"] == "/usr/bin"


@pytest.mark.parametrize("name", ["PATH", "VERILATOR_ROOT", "LM_LICENSE_FILE"])
def test_essential_variables_are_never_dropped(name):
    """Dropping PATH to fit a budget would help nobody; nor would losing a
    licence variable on a commercial simulator."""
    env = {name: "v" * 20000, "JUNK": "j" * 20000}
    out = sanitized_env(env, total_budget=1000)
    assert name in out and out[name] == "v" * 20000
    assert "JUNK" not in out


def test_essential_names_are_case_insensitive():
    """Windows environments use ``Path``/``SystemRoot`` spellings."""
    env = {"Path": "p" * 20000, "Junk": "j" * 20000}
    out = sanitized_env(env, total_budget=1000)
    assert "Path" in out
    assert "Junk" not in out


def test_pruning_is_reported_loudly(caplog):
    """A silently shrunk environment would be its own debugging nightmare."""
    env = {"PATH": "/usr/bin", "HUGE": "x" * (MAX_VAR_BYTES + 1)}
    with caplog.at_level(logging.WARNING):
        sanitized_env(env, total_budget=None)
    assert "HUGE" in caplog.text, "the culprit must be named"
    assert "dropped" in caplog.text


def test_budget_derived_from_argv_keeps_pruning_minimal(monkeypatch):
    """env and argv share one block, so a long command line costs env room --
    but a short one must not trigger pruning at all."""
    monkeypatch.setattr(os, "name", "nt")
    env = {"PATH": "/usr/bin", "KEEP": "k" * 8000}

    short = sanitized_env(env, argv=["verilator", "--version"])
    assert "KEEP" in short, "a short command line should not cost the user vars"

    long_argv = ["verilator"] + [f"/src/file_{i:04d}.sv" for i in range(1200)]
    assert argv_size(long_argv) > CYGWIN_EXEC_LIMIT // 2
    tight = sanitized_env(env, argv=long_argv)
    assert "KEEP" not in tight
    assert env_size(tight) + argv_size(long_argv) < CYGWIN_EXEC_LIMIT


def test_the_real_environment_is_survivable():
    """Guard for this very machine: whatever the host injected, what we hand a
    tool must fit through exec."""
    out = sanitized_env(argv=["verilator", "--version"])
    assert all(
        len(k) + len(v) + 2 <= MAX_VAR_BYTES
        for k, v in out.items()
        if k.upper() not in ESSENTIAL_VARS
    )
