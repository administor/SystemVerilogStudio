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
"""SVStudio self-test: run a real GitHub-cloned SV project end-to-end.

The fixture under ``fixtures/`` is a free-running counter cloned from
``snbk001/100DaysofRTL`` (day17) on GitHub. SVStudio drives it through the
real Icarus Verilog adapter (compile -> simulate -> real VCD + log) and through
the automated regression runner, and also exercises the Verilator adapter's
contract via a faithful CLI emulator (no real Verilator binary required here).
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

from ..suite import SVStudio
from ..adapters.sim_verilator import VerilatorSimulatorAdapter

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
DESIGN = os.path.join(FIXTURES, "free_run_countr.sv")
TB = os.path.join(FIXTURES, "free_run_countr_tb.sv")
REGLIST = os.path.join(FIXTURES, "regress.list")
EMU = os.path.join(HERE, "verilator_emu.py")
HELLO = os.path.join(FIXTURES, "hello_rt.sv")

# Auto-discovered real Verilator build on this Windows host (Cygwin). If it is
# present together with VERILATOR_ROOT, the self-test exercises the *real*
# Verilator path (elaboration + C++ codegen + g++ link + run) instead of only
# the faithful CLI emulator. Missing either -> the step is reported as skipped
# and does not break ALL GREEN.
_BUNDLED_TOOLS_WIN = os.path.join(os.path.dirname(HERE), "tools", "win")
_BUNDLED_VERILATOR_BIN = os.path.join(_BUNDLED_TOOLS_WIN, "verilator_bin.exe")
_BUNDLED_VERILATOR_ROOT = ("/cygdrive/" + _BUNDLED_TOOLS_WIN[0].lower()
                           + _BUNDLED_TOOLS_WIN[2:].replace("\\", "/"))
if os.path.isfile(_BUNDLED_VERILATOR_BIN):
    _CYGWIN_VERILATOR_BIN = _BUNDLED_VERILATOR_BIN
    _CYGWIN_VERILATOR_ROOT = _BUNDLED_VERILATOR_ROOT
else:
    _CYGWIN_VERILATOR_BIN = "C:/cygwin64/home/AI/verilator/bin/verilator_bin.exe"
    _CYGWIN_VERILATOR_ROOT = "/cygdrive/c/cygwin64/home/AI/verilator"


# A genuine UVM verdict lives in the report summary, not in the mere presence
# of the string "UVM": a testbench prints the banner long before it can fail,
# so `"UVM" in log` would pass a run that died on UVM_FATAL. Match only the
# summary's tally lines (``UVM_ERROR :    0``), never the per-message lines
# (``UVM_ERROR path/to.sv(12) @ 5: ...``), which carry no colon after the tag.
_UVM_TALLY_RE = re.compile(r"^UVM_(ERROR|FATAL)\s*:\s*(\d+)\s*$", re.M)
_UVM_SUMMARY_MARK = "--- UVM Report Summary ---"


def _uvm_verdict(log: str, proc_ok: bool) -> Tuple[bool, str]:
    """Decide PASS/FAIL for a UVM run from its log.

    Three conditions, all required:

    1. the simulator exited cleanly;
    2. the report summary was actually reached -- this is what distinguishes a
       finished run from one that hung (e.g. Verilator blocking forever in
       ``randomize()`` with no z3 solver installed) or was killed on timeout;
    3. the tally reports zero ``UVM_ERROR`` and zero ``UVM_FATAL``.

    Returns ``(ok, reason)`` so the caller can report *why*, pass or fail.
    """
    if not proc_ok:
        return False, "simulator exited non-zero"
    if _UVM_SUMMARY_MARK not in log:
        return False, "no UVM report summary (run hung, timed out, or aborted)"
    counts = {sev: int(n) for sev, n in _UVM_TALLY_RE.findall(log)}
    if "ERROR" not in counts or "FATAL" not in counts:
        return False, "UVM report summary lacks UVM_ERROR/UVM_FATAL tallies"
    if counts["ERROR"] or counts["FATAL"]:
        return False, "UVM_ERROR=%d UVM_FATAL=%d" % (counts["ERROR"],
                                                     counts["FATAL"])
    return True, "UVM_ERROR=0 UVM_FATAL=0"


def _load_tools_toml() -> dict:
    """Best-effort read of ``svstudio/adapters/tools.toml`` (TOML)."""
    p = os.path.join(HERE, "..", "adapters", "tools.toml")
    try:
        import tomllib
        with open(p, "rb") as fh:
            return tomllib.load(fh)
    except Exception:
        return {}


def _real_verilator_target() -> Tuple[Optional[str], Optional[str]]:
    """Resolve a REAL Verilator binary + VERILATOR_ROOT for this host.

    Priority: explicit env override -> ``[simulator.verilator]`` in tools.toml
    -> an auto-discovered Cygwin build -> Verilator on PATH. Shared by the
    real-Verilator step and the main E2E chain so they can never disagree
    about which binary "the real backend" actually is.
    """
    cfg = _load_tools_toml().get("simulator", {})
    ver = cfg.get("verilator", {}) if isinstance(cfg, dict) else {}
    candidates: List[str] = []
    env_bin = os.environ.get("SVSTUDIO_VERILATOR_BIN")
    if env_bin:
        candidates.append(env_bin)
    tp = ver.get("path") if isinstance(ver, dict) else None
    if tp and os.path.isabs(tp) and os.path.isfile(tp):
        candidates.append(tp)
    if os.path.isfile(_CYGWIN_VERILATOR_BIN):
        candidates.append(_CYGWIN_VERILATOR_BIN)
    path_bin = shutil.which("verilator")
    if path_bin and path_bin not in candidates:
        candidates.append(path_bin)
    vroot = os.environ.get("VERILATOR_ROOT")
    if not vroot and isinstance(ver, dict) and ver.get("verilator_root"):
        vroot = ver["verilator_root"]
    if not vroot and os.path.isfile(_CYGWIN_VERILATOR_BIN):
        vroot = _CYGWIN_VERILATOR_ROOT
    return (candidates[0] if candidates else None), vroot


def _probe_backends() -> dict:
    """Honest inventory of simulation backends actually usable on this host.

    A missing backend is a fact to report, never a reason to silently swap the
    label of a failing step. ``active`` names the backend the main E2E chain
    will really use.
    """
    try:
        from ..adapters.sim_iverilog import IverilogSimulatorAdapter
        iverilog = bool(IverilogSimulatorAdapter().is_available())
    except Exception:
        iverilog = bool(shutil.which("iverilog"))

    binary, vroot = _real_verilator_target()
    verilator = False
    full_build = False
    if binary:
        try:
            adp = VerilatorSimulatorAdapter(path=binary,
                                            verilator_root=vroot or None)
            verilator = bool(adp.is_available())
            full_build = bool(adp._cpp_toolchain_present())
        except Exception:
            pass
    if iverilog:
        active = "iverilog"
        note = "Icarus Verilog available; main E2E chain uses it"
    elif verilator:
        active = "verilator"
        note = ("Icarus Verilog unavailable; main E2E chain uses the real "
                "Verilator build instead of silently relabelling the Icarus step")
    else:
        active = ""
        note = "No runnable simulator backend available on this host"
    return {
        "iverilog": iverilog,
        "verilator": verilator,
        "verilator_full_build": full_build,
        "active": active,
        "note": note,
    }


def _skip(reason: str, **extra) -> dict:
    """Canonical SKIP result: explicit, listed, never counted as a failure."""
    out = {
        "status": "SKIP", "ok": False, "backend": "", "reason": reason,
        "log_lines": 0, "waveform": "", "errors": [],
    }
    out.update(extra)
    return out


def _cursor_at(text: str, marker: str, occurrence: int = 0) -> Tuple[int, int]:
    idx = -1
    for _ in range(occurrence + 1):
        idx = text.index(marker, idx + 1)
    row = text.count("\n", 0, idx)
    line_start = text.rfind("\n", 0, idx)
    return row, idx - (line_start + 1)


def _step_status(v: dict) -> str:
    """Normalise legacy result shapes to the PASS/FAIL/SKIP trichotomy."""
    if v.get("status"):
        return v["status"]
    if v.get("attempted") is False:
        return "SKIP"
    return "PASS" if v.get("ok") else "FAIL"


def _env_diag(adp) -> dict:
    """Snapshot of the env actually handed to Verilator.

    A frozen (PyInstaller) build inherits a different process environment
    than a source checkout. When Verilator's internal ``system(make)`` dies
    with 127, this is the only way to see whether PATH / VERILATOR_ROOT still
    point at the real Cygwin toolchain.
    """
    try:
        env = adp._verilator_env(["verilator", "--binary"])
        return {
            "PATH_head": (env.get("PATH") or "")[:900],
            "VERILATOR_ROOT": env.get("VERILATOR_ROOT", ""),
            "frozen": bool(getattr(sys, "frozen", False)),
            "meipass": getattr(sys, "_MEIPASS", ""),
            "bundled_tools_dir": adp._bundled_tools_dir() or "",
            "resolved_binary": adp._resolve_binary(),
            "needs_cygwin_paths": adp._needs_cygwin_paths(),
        }
    except Exception as exc:
        return {"error": repr(exc)}


def _run_e2e(backends: dict, sandbox: str) -> dict:
    """Main chain: real compile -> real simulate -> real VCD, via SVStudio.

    The backend is chosen from ``_probe_backends()``. Injecting the resolved
    *real* Verilator adapter (instead of the bundled stripped-down tree) is
    what makes this a genuine compile+simulate acceptance on a host without
    Icarus. The fixture TB contains ``#delay``, so it also exercises the
    adapter's automatic ``--timing`` handling end-to-end.
    """
    from ..adapters.base import ToolKind

    active = backends["active"]
    if active == "iverilog":
        suite = SVStudio()
        suite.select_simulator("iverilog")
        opts: Dict[str, object] = {}
    elif active == "verilator":
        binary, vroot = _real_verilator_target()
        adp = VerilatorSimulatorAdapter(path=binary,
                                        verilator_root=vroot or None)
        suite = SVStudio(adapters={ToolKind.SIMULATOR: adp})
        suite.select_simulator("verilator")
        mdir = os.path.join(sandbox, "e2e_vobj")
        os.makedirs(mdir, exist_ok=True)
        opts = {"top": "free_run_countr_tb", "prefix": "ctb",
                "mdir": mdir, "trace": True}
    else:
        return _skip("no runnable simulator backend available on this host")

    try:
        res = suite.simulate([DESIGN, TB], opts)
    except Exception as exc:  # a broken backend must still produce a report
        return {"status": "FAIL", "ok": False, "backend": active,
                "reason": "E2E raised %r" % (exc,), "log_lines": 0,
                "waveform": "", "errors": [], "artifact": "",
                "runnable": False, "auto_timing": False}
    finally:
        try:
            suite.shutdown()
        except Exception:
            pass

    d = res.data or {}
    waveform = d.get("waveform", "")
    errors = [x for x in d.get("diagnostics", [])
              if x.get("severity") == "error"]
    ok = bool(res.ok and waveform)
    return {
        "status": "PASS" if ok else "FAIL",
        "ok": ok,
        "backend": d.get("actual_backend") or active,
        "requested_backend": d.get("requested_backend", ""),
        "backend_warning": d.get("backend_warning", ""),
        "log_lines": len((d.get("log") or "").splitlines()),
        "waveform": waveform,
        "artifact": d.get("artifact", ""),
        "runnable": bool(d.get("runnable", False)),
        "auto_timing": bool(d.get("auto_timing", False)),
        "errors": errors,
        "reason": "" if ok else (res.error or "simulate produced no waveform"),
        "stages": [s.get("name", "") for s in d.get("stages", [])],
        "stage_notes": [s.get("note", "") for s in d.get("stages", [])],
        "stderr_tail": (res.stderr or "")[-1200:],
    }


def _run_refactor_chain(sandbox: str) -> dict:
    """Real rename / undo / scoped rename / extract on a throwaway SV project.

    Pure-Python engine, no external tool: this chain is ALWAYS attempted and
    must leave the sandbox byte-identical after undo.
    """
    from ..history import HistoryStore
    from ..refactor import Project, apply_rename_result, undo_run
    from ..util import read_text

    root = os.path.join(sandbox, "refactor")
    os.makedirs(root, exist_ok=True)
    sources = {
        "sub.sv": ("module sub(input clk, input rst, output q);\n"
                   "  assign q = clk;\nendmodule\n"),
        "top.sv": ("module top;\n  reg clk;\n"
                   "  sub u_sub(.clk(clk));\nendmodule\n"),
        "uart.sv": (
            "module uart(input clk, input rst, output reg tx);\n"
            "  // comment about clk should stay\n"
            '  string s = "clk inside string";\n'
            "  wire clk_int = clk;\n"
            "  assign tx = clk_int;\n"
            "endmodule\n"),
        "m.sv": ("module m(input a, input b, input c, output y);\n"
                 "  assign y = a + b * c;\nendmodule\n"),
    }
    for name, text in sources.items():
        with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
            fh.write(text)

    suite = SVStudio()
    history = None
    try:
        project = Project.load(root)
        by_name = {os.path.basename(p): p for p in project.files}
        original = {p: read_text(p).replace("\r\n", "\n")
                    for p in project.files}

        # 1) cross-file TYPE rename
        row, col = _cursor_at(sources["sub.sv"], "sub")
        res = suite.rename(project.texts, by_name["sub.sv"],
                           row, col, "sub_new")
        changed = res.changed_files
        rename_ok = (
            "module sub_new" in changed.get(by_name["sub.sv"], "")
            and "sub_new u_sub" in changed.get(by_name["top.sv"], "")
        )

        # 2) apply to disk, then undo through HistoryStore -> byte-identical
        undo_ok = False
        if rename_ok:
            history = HistoryStore(os.path.join(root, ".svstudio_history.db"))
            apply_rename_result(project, res, history, "sub_new")
            runs = history.list()
            if runs:
                undo_run(history, runs[0].run_id, project)
                undo_ok = all(
                    read_text(p).replace("\r\n", "\n") == original[p]
                    for p in project.files
                )

        # 3) scoped rename must not touch clk_int / comments / string literals
        row, col = _cursor_at(sources["uart.sv"], "clk")
        scoped = suite.rename(project.texts, by_name["uart.sv"],
                              row, col, "clk_new")
        out = scoped.changed_files.get(by_name["uart.sv"], "")
        scoped_ok = ("input clk_new" in out
                     and "clk_new_int" not in out
                     and "comment about clk should stay" in out
                     and '"clk inside string"' in out)

        # 4) expression extraction
        start = sources["m.sv"].index("b * c")
        end = start + len("b * c")
        ex = suite.extract_variable(project.texts, by_name["m.sv"],
                                    start, end, "term")
        exout = ex.changed_files.get(by_name["m.sv"], "")
        extract_ok = ("logic term;" in exout
                      and "assign term = b * c;" in exout
                      and "assign y = a + term;" in exout)

        ok = bool(rename_ok and undo_ok and scoped_ok and extract_ok)
        reason = "; ".join(
            "%s=%s" % (k, v) for k, v in (
                ("rename", rename_ok), ("undo", undo_ok),
                ("scoped", scoped_ok), ("extract", extract_ok)) if not v)
        return {
            "status": "PASS" if ok else "FAIL",
            "ok": ok,
            "backend": "sveengine",
            "rename_ok": rename_ok,
            "undo_ok": undo_ok,
            "scoped_rename_ok": scoped_ok,
            "extract_ok": extract_ok,
            "reason": reason or "rename+undo+scoped+extract verified",
            "files": sorted(os.path.basename(p) for p in project.files),
        }
    except Exception as exc:
        return {"status": "FAIL", "ok": False, "backend": "sveengine",
                "rename_ok": False, "undo_ok": False,
                "scoped_rename_ok": False, "extract_ok": False,
                "reason": "refactor chain error: %r" % (exc,), "files": []}
    finally:
        if history is not None:
            try:
                history.close()
            except Exception:
                pass
        try:
            suite.shutdown()
        except Exception:
            pass


def _run_real_verilator(workdir: Optional[str] = None) -> dict:
    """Attempt a REAL Verilator compile+simulate of :data:`HELLO`.

    Binary + VERILATOR_ROOT resolve in priority order: explicit env override ->
    ``[simulator.verilator]`` in ``tools.toml`` -> an auto-discovered Cygwin
    build on this host. So on a configured machine the self-test runs the real
    path with zero manual environment setup; on an unconfigured one the step
    reports ``attempted=False`` and does not break ALL GREEN.
    """
    binary, vroot = _real_verilator_target()
    if not binary:
        return {
            "attempted": False, "ok": False, "status": "SKIP",
            "detail": "real Verilator not configured "
                      "(set SVSTUDIO_VERILATOR_BIN or install Verilator on PATH; "
                      "VERILATOR_ROOT is optional on a PATH install)",
            "reason": "no real Verilator binary resolved",
        }
    # The adapter translates verilator_root to a Cygwin path when needed and
    # injects it into the spawn env (sanitized so --binary's xargs/ar survive).
    adp = VerilatorSimulatorAdapter(path=binary, verilator_root=vroot or None)
    if not adp.is_available():
        return {
            "attempted": False, "ok": False, "status": "SKIP",
            "detail": "real Verilator binary present but is_available()=False",
            "reason": "real Verilator binary failed its availability probe",
        }

    mdir = tempfile.mkdtemp(prefix="svstudio_real_", dir=workdir)
    cres = adp.compile(
        [HELLO],
        {"top": "hello_rt", "prefix": "hello_rt",
         "mdir": mdir, "trace": False},
    )
    if not cres.ok:
        return {"attempted": True, "ok": False, "status": "FAIL",
                "detail": "real Verilator compile failed",
                "reason": "real Verilator compile failed",
                "backend": "verilator", "stderr": cres.stderr}
    artifact = cres.data.get("artifact", "")
    runnable = cres.data.get("runnable", bool(artifact))
    if not runnable:
        return {"attempted": True, "ok": False, "status": "FAIL",
                "detail": "real Verilator degraded to --lint-only (no runnable artifact)",
                "reason": "C++ toolchain unavailable; --binary build degraded",
                "backend": "verilator", "artifact": "", "runnable": False,
                "auto_timing": bool(cres.data.get("auto_timing", False)),
                "stderr": cres.stderr,
                "stage_notes": [s.get("note", "")
                                for s in cres.data.get("stages", [])],
                "env_diag": _env_diag(adp)}
    sres = adp.simulate(artifact, {"cwd": mdir})
    ok = sres.ok and "[svstudio] real Verilator self-test" in (sres.stdout or "")
    return {
        "attempted": True,
        "ok": ok,
        "status": "PASS" if ok else "FAIL",
        "backend": "verilator",
        "detail": "real Verilator compile+sim (Cygwin build)",
        "reason": "" if ok else "real Verilator simulation produced no expected log",
        "stdout": (sres.stdout or "").strip(),
        "artifact": artifact,
        "runnable": True,
        "auto_timing": bool(cres.data.get("auto_timing", False)),
        "waveform": sres.data.get("waveform", ""),
    }


# UVM fixtures exercised by the opt-in real-Verilator UVM regression.
# Each entry is (fixture_dir, label). New open-source UVM projects are
# added here; the ALL-GREEN gate requires every attempted fixture to pass.
_UVM_FIXTURES: List[Tuple[str, str]] = [
    ("uart_uvm", "UART-UVM"),
    ("antmicro_uvm", "Antmicro-UVM"),
]


def _run_one_uvm_fixture(desc: str, bin_path: str,
                         vroot: Optional[str]) -> dict:
    """Compile + simulate one UVM fixture on real Verilator.

    Returns a result dict with ``attempted`` / ``ok`` / ``detail`` /
    ``stdout``.  Never raises — a UVM hiccup degrades to ``ok=False`` so
    the overall verdict can still report the other fixtures.
    """
    try:
        from ..project_config import ProjectConfig
        pc = ProjectConfig.load_file(desc)
        pc.root = os.path.dirname(desc)
        adp = VerilatorSimulatorAdapter(
            path=bin_path, verilator_root=vroot or None)
        if not adp.is_available():
            return {"attempted": False, "ok": False,
                    "detail": "real Verilator unavailable for UVM"}
        files = [os.path.normpath(os.path.join(pc.root, rel))
                 for rel in pc.filelist]
        opts = dict(pc.sim_params)
        opts["project_root"] = pc.root
        if os.environ.get("SVSTUDIO_SELFTEST_UVM_REUSE"):
            opts["mdir"] = os.path.join(
                pc.root, str(opts.get("mdir") or "_vobj"))
        else:
            opts["mdir"] = tempfile.mkdtemp(prefix="svstudio_uvm_")
        opts.setdefault("trace", False)
        cres = adp.compile(files, opts)
        if not cres.ok:
            return {"attempted": True, "ok": False,
                    "detail": "UVM compile failed on Verilator",
                    "stderr": cres.stderr}
        sim_opts: Dict[str, object] = {"cwd": cres.data["mdir"]}
        test_name = (os.environ.get("SVSTUDIO_SELFTEST_UVM_TEST")
                     or opts.get("uvm_test"))
        if test_name:
            sim_opts["uvm_test"] = test_name
        if opts.get("sim_timeout"):
            sim_opts["timeout"] = opts["sim_timeout"]
        sres = adp.simulate(cres.data["artifact"], sim_opts)
        log = (sres.stdout or "") + (sres.stderr or "")
        ok, why = _uvm_verdict(log, bool(sres.ok))
        return {"attempted": True, "ok": ok,
                "detail": "[%s]: %s" % (test_name or "<default>", why),
                "stdout": log.strip()[-2000:]}
    except Exception as e:
        return {"attempted": True, "ok": False,
                "detail": "UVM self-test error: %r" % (e,)}


def _run_real_verilator_uvm() -> dict:
    """Optional REAL UVM-on-Verilator regression.

    Gated behind ``SVSTUDIO_SELFTEST_UVM=1``: each UVM fixture in
    :data:`_UVM_FIXTURES` is compiled and simulated on the real Verilator
    through the same ``VerilatorSimulatorAdapter`` step [4] uses. The
    ALL-GREEN gate requires every attempted fixture to pass.
    Any problem degrades to SKIPPED so the overall verdict stays green.
    """
    if not os.environ.get("SVSTUDIO_SELFTEST_UVM"):
        return {
            "attempted": False, "ok": False,
            "detail": "disabled (set SVSTUDIO_SELFTEST_UVM=1 to run the "
                      "full UVM-on-Verilator regression)",
            "projects": {},
        }
    cfg = _load_tools_toml().get("simulator", {})
    ver = cfg.get("verilator", {}) if isinstance(cfg, dict) else {}

    # Binary + VERILATOR_ROOT: identical resolution to step [4], plus a
    # Verilator-on-PATH fallback so Linux/macOS CI can run it directly.
    candidates: List[str] = []
    env_bin = os.environ.get("SVSTUDIO_VERILATOR_BIN")
    if env_bin:
        candidates.append(env_bin)
    tp = ver.get("path") if isinstance(ver, dict) else None
    if tp and os.path.isabs(tp) and os.path.isfile(tp):
        candidates.append(tp)
    if os.path.isfile(_CYGWIN_VERILATOR_BIN):
        candidates.append(_CYGWIN_VERILATOR_BIN)
    path_bin = shutil.which("verilator")
    if path_bin and path_bin not in candidates:
        candidates.append(path_bin)
    vroot = os.environ.get("VERILATOR_ROOT")
    if not vroot and isinstance(ver, dict) and ver.get("verilator_root"):
        vroot = ver["verilator_root"]
    if not vroot and os.path.isfile(_CYGWIN_VERILATOR_BIN):
        vroot = _CYGWIN_VERILATOR_ROOT
    if not candidates:
        return {"attempted": False, "ok": False,
                "detail": "real Verilator not configured (set "
                          "SVSTUDIO_VERILATOR_BIN or install Verilator on PATH)",
                "projects": {}}

    projects: dict = {}
    for fixture_dir, _label in _UVM_FIXTURES:
        desc = os.path.join(FIXTURES, fixture_dir,
                            ".svproject.verilator.json")
        if not os.path.isfile(desc):
            projects[fixture_dir] = {"attempted": False, "ok": False,
                                     "detail": "descriptor missing"}
            continue
        projects[fixture_dir] = _run_one_uvm_fixture(
            desc, candidates[0], vroot)

    any_attempted = any(p.get("attempted") for p in projects.values())
    attempted = [p for p in projects.values() if p.get("attempted")]
    all_ok = all(p.get("ok") for p in attempted) if attempted else False
    detail = "; ".join(
        "%s=%s%s" % (
            k, "OK" if v.get("ok") else "FAIL",
            "" if v.get("ok") else
            (" [" + str(v.get("detail") or "") + "]"
             if v.get("detail") else ""))
        for k, v in projects.items())
    return {"attempted": any_attempted, "ok": all_ok,
            "detail": detail, "projects": projects}


_STEPS = ("iverilog", "regress", "verilator_emu", "real_verilator",
          "real_verilator_uvm", "refactor", "e2e")


def _summarise(r: dict) -> dict:
    """Reduce every step to PASS/FAIL/SKIP and prove the three chains.

    ALL GREEN needs BOTH zero FAILs AND real evidence for compile, simulate
    and refactor. A report consisting only of SKIPs is therefore never green.
    """
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    failures = []
    for key in _STEPS:
        v = r.get(key) or {}
        st = _step_status(v)
        if st == "PASS":
            counts["passed"] += 1
        elif st == "SKIP":
            counts["skipped"] += 1
        else:
            counts["failed"] += 1
            failures.append({
                "step": key,
                "reason": (v.get("reason") or v.get("detail")
                           or v.get("error") or "failed"),
            })

    compile_src, simulate_src = [], []
    for key in ("e2e", "iverilog", "real_verilator"):
        v = r.get(key) or {}
        if _step_status(v) != "PASS":
            continue
        if v.get("artifact") or v.get("runnable"):
            compile_src.append(key)
        if v.get("waveform") or v.get("stdout") or v.get("log_lines"):
            simulate_src.append(key)
    refactor_ok = _step_status(r.get("refactor") or {}) == "PASS"
    chains = {
        "compile": {"status": "PASS" if compile_src else "SKIP",
                    "evidence": compile_src},
        "simulate": {"status": "PASS" if simulate_src else "SKIP",
                     "evidence": simulate_src},
        "refactor": {"status": "PASS" if refactor_ok else "FAIL",
                     "evidence": ["refactor"] if refactor_ok else []},
    }
    all_green = (counts["failed"] == 0
                 and all(c["status"] == "PASS" for c in chains.values()))
    return {
        **counts,
        "failures": failures,
        "chains": chains,
        "all_green": all_green,
        "active_backend": (r.get("backends") or {}).get("active", ""),
    }


def run_selftest(verbose: bool = True) -> dict:
    """Run the full commercial acceptance chain. Returns a structured report.

    Truth rules:
    * ``PASS`` = attempted + passed; ``FAIL`` = attempted + failed;
      ``SKIP`` = required backend unavailable (listed, never counted as fail).
    * A step is never labelled with a backend it did not use.
    * ALL GREEN requires zero FAILs AND real evidence for all three chains.
    """
    sandbox = tempfile.mkdtemp(prefix="svstudio_selftest_")
    results: dict = {
        "backends": {}, "iverilog": {}, "regress": {}, "verilator_emu": {},
        "real_verilator": {}, "real_verilator_uvm": {}, "refactor": {},
        "e2e": {}, "summary": {}, "sandbox": sandbox,
    }

    backends = _probe_backends()
    results["backends"] = backends

    # [1] Main E2E chain on the backend that is actually runnable here.
    e2e = _run_e2e(backends, sandbox)
    results["e2e"] = e2e
    # Legacy `iverilog` key is kept for existing callers/tests. When Icarus IS
    # the active backend it shares the E2E result (no duplicate run); otherwise
    # it is an explicit SKIP -- a Verilator failure is never mislabelled Icarus.
    if backends["iverilog"]:
        results["iverilog"] = dict(e2e)
    else:
        results["iverilog"] = _skip(
            "Icarus Verilog (iverilog) is not installed on this host")

    # [2] Regression runner is Icarus-backed; skip honestly when unavailable.
    if backends["iverilog"]:
        suite = SVStudio()
        suite.select_simulator("iverilog")
        try:
            reg = suite.regress(REGLIST, {"root": FIXTURES,
                                          "files": [DESIGN]})
        except Exception as exc:
            reg = {"total": 0, "passed": 0, "failed": 1, "results": [],
                   "reason": "regress raised %r" % (exc,)}
        finally:
            try:
                suite.shutdown()
            except Exception:
                pass
        reg["status"] = "PASS" if reg.get("failed", 1) == 0 else "FAIL"
        reg["reason"] = (reg.get("reason") or
                         ("all %s regression cases passed" % reg.get("total", 0)
                          if reg["status"] == "PASS"
                          else "%s regression case(s) failed" % reg.get("failed", 0)))
        results["regress"] = reg
    else:
        results["regress"] = _skip(
            "regression runner requires Icarus Verilog, which is not installed",
            total=0, passed=0, failed=0, results=[])

    # [3] Verilator CLI emulator (its shim delegates to iverilog/vvp).
    mdir = tempfile.mkdtemp(prefix="svstudio_emu_", dir=sandbox)
    adp = VerilatorSimulatorAdapter(path=EMU)
    comp = adp.compile([DESIGN, TB], {"mdir": mdir, "prefix": "top"})
    artifact = comp.data.get("artifact", "")
    shim = (artifact[:-4] + ".py") if artifact.endswith(".exe") else (artifact + ".py")
    ve: dict = {
        "compile_ok": comp.ok, "artifact": artifact,
        "shim_exists": os.path.isfile(shim), "sim_ok": False,
        "waveform": "", "backend": "verilator_emu",
    }
    if not backends["iverilog"]:
        ve.update(_skip(
            "verilator_emu delegates to iverilog/vvp; Icarus Verilog is not "
            "installed, so the emulator cannot run",
            backend="verilator_emu"))
    elif comp.ok:
        runr = adp.simulate(artifact, {})
        ve["sim_ok"] = runr.ok
        ve["waveform"] = runr.data.get("waveform", "")
        ok = bool(runr.ok and ve["waveform"])
        ve["status"] = "PASS" if ok else "FAIL"
        ve["reason"] = "" if ok else "emulator simulate produced no VCD"
    else:
        ve["status"] = "FAIL"
        ve["reason"] = "emulator compile failed"
    results["verilator_emu"] = ve

    # [4] REAL Verilator: an independent compile+simulate evidence source.
    results["real_verilator"] = _run_real_verilator(workdir=sandbox)
    # [4b] REAL UVM-on-Verilator regression (opt-in, long-running).
    results["real_verilator_uvm"] = _run_real_verilator_uvm()

    # [5] Refactor chain: pure Python, always attempted.
    results["refactor"] = _run_refactor_chain(sandbox)

    results["summary"] = _summarise(results)
    if verbose:
        _report(results)
    return results


def _report(r: dict) -> None:
    b = r["backends"]
    s = r["summary"]
    print("=" * 70)
    print("SVStudio self-test — commercial acceptance (compile / simulate / refactor)")
    print("=" * 70)
    print("Backends: iverilog=%s  verilator=%s  full_build=%s  active=%s" % (
        b["iverilog"], b["verilator"], b["verilator_full_build"],
        b["active"] or "none"))
    print("  note: %s" % b["note"])
    print("-" * 70)

    def line(label: str, v: dict, detail: str = "") -> None:
        st = _step_status(v)
        text = detail or (v.get("reason") or v.get("detail") or "")
        print("%-31s %-5s %s" % (label, st, text))

    e2e = r["e2e"]
    line("[1] E2E compile+simulate", e2e,
         "backend=%s artifact=%s runnable=%s auto_timing=%s vcd=%s" % (
             e2e.get("backend", "-"),
             os.path.basename(e2e.get("artifact", "") or "-"),
             e2e.get("runnable", False), e2e.get("auto_timing", False),
             os.path.basename(e2e.get("waveform", "") or "-")))
    if e2e.get("backend_warning"):
        print("      ! %s" % e2e["backend_warning"])
    if e2e.get("reason"):
        print("      reason: %s" % e2e["reason"])

    line("[2] Icarus (real)", r["iverilog"])
    rg = r["regress"]
    line("[3] Regression", rg,
         "%s/%s passed" % (rg.get("passed", 0), rg.get("total", 0)))
    ve = r["verilator_emu"]
    line("[4] Verilator adapter (emu)", ve,
         "compile=%s shim=%s sim=%s" % (
             ve["compile_ok"], ve["shim_exists"], ve["sim_ok"]))
    rv = r["real_verilator"]
    line("[5] Verilator (REAL)", rv,
         "%s (artifact=%s)" % (
             rv.get("detail", ""),
             os.path.basename(rv.get("artifact", "") or "-")))
    line("[5b] UVM (REAL, opt-in)", r["real_verilator_uvm"],
         r["real_verilator_uvm"].get("detail", ""))
    rf = r["refactor"]
    line("[6] Refactor", rf,
         "rename=%s undo=%s scoped=%s extract=%s" % (
             rf.get("rename_ok"), rf.get("undo_ok"),
             rf.get("scoped_rename_ok"), rf.get("extract_ok")))
    print("-" * 70)
    for name, c in s["chains"].items():
        print("Chain %-9s %-5s evidence=%s" % (
            name, c["status"], ", ".join(c["evidence"]) or "none"))
    print("Summary: %d passed, %d failed, %d skipped" % (
        s["passed"], s["failed"], s["skipped"]))
    for f in s["failures"]:
        print("  FAIL %s: %s" % (f["step"], f["reason"]))
    print("RESULT:", "ALL GREEN" if s["all_green"] else "FAILURES PRESENT")
    print("Sandbox:", r["sandbox"])
    print("=" * 70)


def main() -> int:
    r = run_selftest(verbose=True)
    return 0 if r["summary"]["all_green"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
