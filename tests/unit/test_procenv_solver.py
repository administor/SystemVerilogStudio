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
"""VERILATOR_SOLVER must survive environment sanitising.

SystemVerilogStudio pins VERILATOR_SOLVER when it ships its own z3. The adapter spawns
Verilator through ``procenv.sanitized_env``, which prunes non-essential
variables so the spawn survives exec's ~32 KB env+argv block. If VERILATOR_SOLVER
were pruned, the pin would silently vanish and the bundled z3 would be ignored.
"""

import os

from svstudio.adapters.procenv import sanitized_env


def test_verilator_solver_survives_sanitising():
    env = {
        "PATH": "C:\\windows\\system32",
        "VERILATOR_SOLVER": "C:\\svstudio\\tools\\z3.exe",
    }
    out = sanitized_env(env, argv=["verilator", "--binary"])
    assert out.get("VERILATOR_SOLVER") == "C:\\svstudio\\tools\\z3.exe"


def test_verilator_solver_survives_even_when_env_is_oversized():
    # An oversized inherited variable must not cost us VERILATOR_SOLVER.
    big = {f"VAR_{i}": "x" * 1024 for i in range(40)}
    # One variable above MAX_VAR_BYTES (32 KB) must be dropped on every platform;
    # Linux has no equivalent of Cygwin's whole-block 32 KB exec limit.
    big["VAR_HUGE"] = "x" * (40 * 1024)
    big["PATH"] = "C:\\windows\\system32"
    big["VERILATOR_SOLVER"] = "C:\\svstudio\\tools\\z3.exe"
    out = sanitized_env(big, argv=["verilator", "--binary"])
    assert out.get("VERILATOR_SOLVER") == "C:\\svstudio\\tools\\z3.exe"
    assert "VAR_HUGE" not in out
    if os.name == "nt":
        # sanity: Cygwin total-budget pruning also dropped some 1 KB vars
        assert sum(1 for k in out if k.startswith("VAR_")) < 40


def test_verilator_solver_absent_is_passed_through():
    out = sanitized_env({"PATH": "x"})
    assert "VERILATOR_SOLVER" not in out
