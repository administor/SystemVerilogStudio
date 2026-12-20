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
"""Automated regression runner (ROADMAP §L3/L4).

Reads a ``regress.list`` file (one test per line) and runs each test through
the suite's simulation backend, collecting pass/fail + waveform artifacts.

``regress.list`` format (one test per line, ``#`` = comment)::

    # top_module  testbench.sv
    top_a        tests/tb_a.sv
    tb_b.sv                      # no explicit top -> auto-detect

Each test compiles the FULL project source set (full-chip simulation) together
with its testbench, then simulates. A test passes when the simulator returns
success and emits no error diagnostics.
"""

from __future__ import annotations

import concurrent.futures
import os
import time
from typing import Any, Dict, List, Optional

from .suite import SVStudio

#: Per-test scratch directory (relative to the project root). Dot-prefixed so
#: the explorer/indexer skip it, and each test gets its own subfolder there.
_SCRATCH_DIR = ".svregress"


class RegressionRunner:
    def __init__(
        self,
        suite: Optional[SVStudio] = None,
        root: Optional[str] = None,
    ) -> None:
        self.suite = suite
        self.root = root

    def parse_list(self, path: str) -> List[Dict[str, str]]:
        tests: List[Dict[str, str]] = []
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                # strip an inline comment (format supports "tb.sv   # note")
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) >= 2:
                    top, tb = parts[0], parts[1]
                else:
                    top, tb = "", parts[0]
                tests.append(
                    {
                        "top": top,
                        "tb": tb,
                        "name": os.path.splitext(os.path.basename(tb))[0],
                    }
                )
        return tests

    def run(
        self, regress_list: str, opts: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        opts = dict(opts or {})
        if self.root:
            opts.setdefault("root", self.root)
        if self.suite is None:
            self.suite = SVStudio(root=opts.get("root"))
        tests = self.parse_list(regress_list)
        root = opts.get("root", "")
        files = opts.get("files") or self._project_files(root)

        # Regression knobs (driven from the project config via /api/config).
        timeout = opts.get("timeout")  # per-test wall-clock seconds; None = off
        jobs = max(1, int(opts.get("jobs") or 1))  # concurrency
        gate = opts.get("gate")  # min pass ratio 0..1; None = off

        # Testbenches belonging to *other* tests must not be compiled into this
        # run. They are part of the project source set, so a naive "all sources
        # + my tb" build elaborates every testbench at once: their ``initial``
        # blocks all execute, competing ``$dumpfile`` calls clobber each other,
        # and a ``$finish`` in an unrelated TB can end the simulation early.
        all_tbs = {
            os.path.normcase(os.path.normpath(
                os.path.join(root, t["tb"]) if root else t["tb"]))
            for t in tests
        }

        def run_one(idx_test):
            i, t = idx_test
            tb_path = os.path.join(root, t["tb"]) if root else t["tb"]
            sim_opts = dict(opts)
            if t["top"]:
                sim_opts["top"] = t["top"]
            # Every test gets its own scratch dir. Sharing one (the system temp
            # dir by default) makes the tests fight over waveform names: each
            # ``$dumpfile`` lands in the same folder, so test A can be handed
            # test B's VCD -- and with jobs>1 they also overwrite each other.
            if root:
                scratch = os.path.join(root, _SCRATCH_DIR, t["name"] or f"test{i}")
                try:
                    os.makedirs(scratch, exist_ok=True)
                    sim_opts["cwd"] = scratch
                except OSError:
                    pass  # fall back to the adapter default
            mine = os.path.normcase(os.path.normpath(tb_path))
            sim_files = list(
                dict.fromkeys(
                    [
                        os.path.normpath(f) for f in files
                        if os.path.normcase(os.path.normpath(f)) not in all_tbs
                        or os.path.normcase(os.path.normpath(f)) == mine
                    ]
                    + [os.path.normpath(tb_path)]
                )
            )
            try:
                res = self.suite.simulate(sim_files, sim_opts)
            except Exception as exc:  # a broken test must not abort the suite
                return {
                    "name": t["name"], "tb": t["tb"], "ok": False,
                    "waveform": "", "error": f"exception: {exc}",
                }
            ok = res.ok and not any(
                d.get("severity") == "error"
                for d in res.data.get("diagnostics", [])
            )
            return {
                "name": t["name"],
                "tb": t["tb"],
                "ok": ok,
                "waveform": res.data.get("waveform", ""),
                "error": res.error or "",
            }

        results: List[Optional[Dict[str, Any]]] = [None] * len(tests)
        if jobs > 1 and len(tests) > 1:
            submit_time = time.monotonic()
            with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
                futs = {ex.submit(run_one, (i, t)): i for i, t in enumerate(tests)}
                for fut in concurrent.futures.as_completed(futs):
                    i = futs[fut]
                    # Timeout is measured from submission, not from poll time,
                    # so a test that finishes *after* the deadline is still a
                    # timeout even though the future has technically completed.
                    if timeout is not None and (time.monotonic() - submit_time) > timeout:
                        results[i] = {
                            "name": tests[i]["name"], "tb": tests[i]["tb"],
                            "ok": False, "waveform": "", "error": "timeout exceeded",
                        }
                        continue
                    try:
                        results[i] = fut.result()
                    except Exception as e:
                        results[i] = {
                            "name": tests[i]["name"], "tb": tests[i]["tb"],
                            "ok": False, "waveform": "", "error": str(e),
                        }
        else:
            for i, t in enumerate(tests):
                results[i] = run_one((i, t))

        results = [r for r in results if r is not None]
        passed = sum(1 for r in results if r["ok"])
        total = len(results)
        gate_pass = True
        if gate is not None and total:
            try:
                gate_ratio = float(gate)
            except (TypeError, ValueError):
                gate_ratio = 1.0
            gate_pass = (passed / total) >= gate_ratio
        return {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "gate": gate,
            "gate_pass": gate_pass,
            "results": results,
        }

    def _project_files(self, root: str) -> List[str]:
        if not root or not os.path.isdir(root):
            return []
        out: List[str] = []
        for dp, _, fns in os.walk(root):
            if os.path.basename(dp).startswith("."):
                continue
            for fn in fns:
                if fn.lower().endswith((".sv", ".svh", ".v", ".vh")):
                    out.append(os.path.join(dp, fn))
        return out
