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
"""Environment sanitising for spawned tool subprocesses.

Why this module exists
----------------------
A host application can inject arbitrarily large variables into the environment
SVStudio inherits. Observed in the wild: a **380 KB** JSON blob in a single
variable, pushing the whole environment to ~400 KB. Every child process
inherits that, and ``exec`` has hard limits:

* **Cygwin / Windows** — the environment *and* argv must fit in one ~32 KB
  block, so an oversized environment makes **every** toolchain spawn fail.
  Verilator's ``--binary`` build shells out thousands of times; the observed
  symptom was ``xargs: environment is too large for exec`` followed by
  ``ld: cannot find <prefix>__ALL.a`` — a link error that says nothing about
  the actual cause, after a 40-minute compile.
* **Linux** — ``execve`` rejects any single argv/env string longer than
  ``MAX_ARG_STRLEN`` (128 KB) with ``E2BIG``, so one huge variable is fatal
  there too.

So: drop what cannot survive ``exec``, never touch what a build actually needs,
and say out loud what was dropped. We do *not* silently rewrite the user's
environment when it is harmless — pruning only kicks in when the environment
would otherwise break the tool.
"""

from __future__ import annotations

import logging
import os
from typing import Dict, Iterable, Mapping, Optional

_LOG = logging.getLogger(__name__)

# Variables a build toolchain genuinely needs. Never dropped, whatever their
# size -- if PATH alone blew the budget, dropping it would not help anyone.
# EDA licence variables are included on purpose: a commercial simulator that
# loses LM_LICENSE_FILE fails in an equally cryptic way.
ESSENTIAL_VARS = frozenset(
    v.upper()
    for v in (
        # process basics
        "PATH", "HOME", "SHELL", "TERM", "LANG", "LC_ALL", "USER", "USERNAME",
        "TMP", "TEMP", "TMPDIR",
        # Windows basics (a Cygwin process still needs these)
        "SYSTEMROOT", "WINDIR", "COMSPEC", "USERPROFILE", "OS",
        "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
        "CYGWIN", "CYGWIN_ROOT",
        # toolchain
        "CC", "CXX", "AR", "LD", "MAKE", "MAKEFLAGS", "PERL", "PYTHON3",
        "VERILATOR_ROOT", "SYSTEMC_INCLUDE", "SYSTEMC_LIBDIR",
        # SMT solver Verilator shells out to for constrained-random UVM
        # (z3). SystemVerilogStudio pins it when it ships its own, so it must survive
        # the env pruning instead of being silently dropped.
        "VERILATOR_SOLVER",
        # SVStudio's own knobs
        "UVM_HOME", "SVSTUDIO_IVERILOG", "SVSTUDIO_VVP",
        # EDA licences
        "LM_LICENSE_FILE", "MGLS_LICENSE_FILE", "SNPSLMD_LICENSE_FILE",
        "CDS_LIC_FILE",
    )
)

# One variable this big cannot survive execve on Linux (MAX_ARG_STRLEN) and
# single-handedly blows the Cygwin block. Dropped on every platform.
MAX_VAR_BYTES = 32 * 1024

# Cygwin passes env+argv through one ~32 KB block.
CYGWIN_EXEC_LIMIT = 32 * 1024

# Headroom for the argv we cannot see (the tool re-spawns g++/make/ar itself)
# plus block overhead.
_ARGV_HEADROOM = 4 * 1024

# Used when the caller does not tell us the command line.
CYGWIN_TOTAL_BUDGET = 16 * 1024


def argv_size(argv: Iterable[str]) -> int:
    """Bytes an argument vector occupies (``arg\\0`` per entry)."""
    return sum(len(a) + 1 for a in argv)


def env_size(env: Mapping[str, str]) -> int:
    """Bytes the environment block occupies (``KEY=VALUE\\0`` per entry)."""
    return sum(len(k) + len(v) + 2 for k, v in env.items())


def _droppable(env: Mapping[str, str]) -> Iterable[str]:
    """Non-essential names, largest first — the order we sacrifice them in."""
    names = [k for k in env if k.upper() not in ESSENTIAL_VARS]
    names.sort(key=lambda k: len(k) + len(env[k]), reverse=True)
    return names


def sanitized_env(
    env: Optional[Mapping[str, str]] = None,
    *,
    argv: Optional[Iterable[str]] = None,
    total_budget: Optional[int] = None,
    logger: Optional[logging.Logger] = None,
) -> Dict[str, str]:
    """Return a copy of *env* that can actually survive ``exec``.

    Pass ``argv`` (the command about to run) and the budget is derived from it
    — we then prune only as much as this particular spawn requires, instead of
    hacking the user's environment down to a fixed size. Without ``argv`` the
    budget falls back to :data:`CYGWIN_TOTAL_BUDGET` on Windows and to *no*
    total budget elsewhere, so a POSIX host keeps its environment intact apart
    from individually impossible variables.
    """
    src = os.environ if env is None else env
    out: Dict[str, str] = {str(k): str(v) for k, v in src.items()}
    log = logger or _LOG
    dropped: list = []

    for name in list(out):
        size = len(name) + len(out[name]) + 2
        if size > MAX_VAR_BYTES and name.upper() not in ESSENTIAL_VARS:
            del out[name]
            dropped.append((name, size))

    if total_budget is None and os.name == "nt":
        if argv is not None:
            total_budget = max(
                2048, CYGWIN_EXEC_LIMIT - argv_size(argv) - _ARGV_HEADROOM
            )
        else:
            total_budget = CYGWIN_TOTAL_BUDGET
    if total_budget is not None:
        for name in _droppable(out):
            if env_size(out) <= total_budget:
                break
            size = len(name) + len(out[name]) + 2
            del out[name]
            dropped.append((name, size))

    if dropped:
        freed = sum(s for _, s in dropped)
        worst = ", ".join(f"{n} ({s // 1024} KB)" if s >= 1024 else f"{n} ({s} B)"
                          for n, s in sorted(dropped, key=lambda p: -p[1])[:5])
        log.warning(
            "environment too large for the tool subprocess: dropped %d "
            "variable(s) totalling %d bytes (largest: %s). Build tools spawn "
            "through a ~32 KB env+argv block; oversized variables make every "
            "spawn fail with unrelated-looking errors.",
            len(dropped), freed, worst,
        )
    if total_budget is not None and env_size(out) > total_budget:
        log.error(
            "environment is still %d bytes after pruning (budget %d) because "
            "the remainder is essential (PATH etc.); tool spawns may fail",
            env_size(out), total_budget,
        )
    return out
