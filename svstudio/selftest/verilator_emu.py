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
"""Faithful Verilator CLI emulator for SVStudio self-tests.

This is NOT a real Verilator build. It is a drop-in stand-in that reproduces
the two CLI surfaces the Verilator adapter depends on, so the adapter's
contract (``--binary`` -> ``<prefix>`` artifact -> run -> log + VCD) can be
exercised end-to-end in environments where a real Verilator binary is not
installed (e.g. the sandbox used to develop SVStudio).

It produces REAL waveforms by delegating to Icarus Verilog (iverilog/vvp),
which is a legitimate, separately-licensed subprocess (GPL-2.0) -- the same
subprocess model SVStudio uses for every external tool (ROADMAP §6.3). The
emulator only stands in for the Verilator *binary*; it does not replace the
Verilator *adapter* or the license boundary.

CLI surface emulated::

    verilator_emu [--version]
    verilator_emu --lint-only [opts] <files...>          -> rc 0 (lint OK)
    verilator_emu --binary --Mdir <d> --prefix <p>
                  [--trace] [--top-module <t>] <files...>
            -> writes <d>/<p>.py (a Python shim) + <d>/<p>.manifest.json
               that, when executed, compiles <files> with iverilog and runs
               them with vvp, dumping the design's $dumpfile VCD into cwd.

Artifact naming follows real Verilator: under ``--binary`` the generated
makefile's link target is ``$(VM_PREFIX)`` -- i.e. exactly ``<prefix>``, with
no ``V`` in front (the familiar ``Vtop`` only appears because ``V<top>`` is
the *default* prefix). The adapter derives the artifact path the same way, so
the emulator must not invent a different name or the two drift apart.

The shim is named ``<p>.py`` so it is runnable cross-platform; the Verilator
adapter's ``simulate()`` resolves script shims via ``_resolve_run_target``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

# Shim written next to the manifest. It re-runs iverilog+vvp so the emulator's
# generated "binary" behaves like a real compiled model (run -> VCD).
_SHIM_SRC = '''import json
import os
import subprocess
import sys

HERE = os.path.abspath(__file__)
BASE = os.path.splitext(HERE)[0]
MANIFEST = BASE + ".manifest.json"


def main():
    with open(MANIFEST, encoding="utf-8") as fh:
        cfg = json.load(fh)
    files = cfg["files"]
    tmp = os.path.join(os.path.dirname(HERE), "_emu_" + os.path.basename(BASE) + ".vvp")
    iverilog = os.environ.get("SVSTUDIO_IVERILOG", "iverilog")
    vvp = os.environ.get("SVSTUDIO_VVP", "vvp")
    cwd = os.getcwd()
    rc = subprocess.call([iverilog, "-g2012", "-o", tmp] + files, cwd=cwd)
    if rc != 0:
        sys.exit(rc)
    sys.exit(subprocess.call([vvp, tmp], cwd=cwd))


if __name__ == "__main__":
    main()
'''


# iverilog reports diagnostics as "file:line: error: msg" (no column field),
# whereas the Verilator adapter's parser expects Verilator's
# "%Error: file:line:col: msg" shape. Translate so the emulator's lint output
# is parseable by VerilatorLinterAdapter._parse.
_IV_DIAG = re.compile(r"^(?P<file>.+):(?P<line>\d+):\s*(?P<rest>.*)$")

# What counts as a source file on the command line.
_HDL_EXTS = (".sv", ".svh", ".v", ".vh", ".vlt", ".sva")


def _to_verilator_diag(line: str):
    m = _IV_DIAG.match(line)
    if not m:
        return None
    rest = m.group("rest")
    low = rest.lower()
    if (
        rest.startswith("error:")
        or rest.startswith("fatal:")
        or "syntax error" in low
        or "fatal" in low
        or "unknown" in low
    ):
        sev = "%Error"
    elif rest.startswith("warning:"):
        sev = "%Warning"
    else:
        # Unrecognised diagnostic from iverilog -> treat as an error for lint safety.
        sev = "%Error"
    msg = rest
    if msg.startswith(("error:", "warning:", "fatal:")):
        msg = msg.split(":", 1)[1].strip()
    return f"{sev}: {m.group('file')}:{m.group('line')}:0: {msg}"


def _emit_binary(mdir: str, prefix: str, files, trace: bool, top) -> None:
    os.makedirs(mdir, exist_ok=True)
    # Real Verilator names the executable after the prefix verbatim; see the
    # module docstring. Keep this identical to the adapter's _artifact_path.
    base = os.path.join(mdir, prefix)
    manifest = base + ".manifest.json"
    shim = base + ".py"
    payload = {
        "files": [os.path.abspath(f) for f in files],
        "trace": bool(trace),
        "top": top or "",
    }
    with open(manifest, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    with open(shim, "w", encoding="utf-8") as fh:
        fh.write(_SHIM_SRC)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("--version", "-V"):
        print("Verilator Emulator (SVStudio self-test) 0.0")
        return 0

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--binary", action="store_true")
    parser.add_argument("--lint-only", action="store_true")
    parser.add_argument("--Mdir", dest="mdir")
    parser.add_argument("--prefix", dest="prefix")
    parser.add_argument("--trace", action="store_true", default=True)
    parser.add_argument("--no-trace", dest="trace", action="store_false")
    parser.add_argument("--top-module", dest="top")
    parser.add_argument("--version", action="store_true")
    # Value-taking flags must be declared even though we ignore them: with
    # parse_known_args an undeclared "--build-jobs 4" leaves a bare "4" behind,
    # which then lands in the *file list*. That is how a stale emulator turns
    # an adapter change into "C:\...\4: No such file or directory".
    parser.add_argument("--build-jobs", dest="_jobs")
    parser.add_argument("-j", dest="_jobs2")
    parser.add_argument("--MAKEFLAGS", dest="_makeflags")
    parser.add_argument("--CFLAGS", dest="_cflags")
    parser.add_argument("--LDFLAGS", dest="_ldflags")
    parser.add_argument("--threads", dest="_threads")
    parser.add_argument("files", nargs="*")
    ns, _ = parser.parse_known_args(argv)

    # Anything positional that is not an HDL source means the adapter grew a
    # flag this stand-in does not know about. Say so instead of passing the
    # garbage down to iverilog, which reports it as a missing file.
    stray = [f for f in ns.files if not f.lower().endswith(_HDL_EXTS)]
    if stray:
        sys.stderr.write(
            "verilator_emu: unrecognised non-source argument(s): %s -- the "
            "emulator's CLI has drifted from the adapter; declare the new "
            "flag in verilator_emu.main()\n" % ", ".join(stray)
        )
        return 2

    if ns.version:
        print("Verilator Emulator (SVStudio self-test) 0.0")
        return 0
    if ns.lint_only:
        # Faithful lint substitute: delegate to Icarus Verilog's compile/elaborate
        # pass so real syntax/elaboration diagnostics surface (and a genuinely
        # broken design returns a non-zero rc). iverilog is a separately-licensed
        # (GPL-2.0) subprocess -- the same model the real Verilator adapter uses.
        if not ns.files:
            sys.stderr.write("verilator_emu: --lint-only requires source files\n")
            return 1
        iverilog = os.environ.get("SVSTUDIO_IVERILOG", "iverilog")
        out = tempfile.mktemp(suffix=".vvp")
        try:
            proc = subprocess.run(
                [iverilog, "-g2012", "-Wall", "-o", out, *ns.files],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            sys.stderr.write("verilator_emu: iverilog not found on PATH\n")
            return 1
        finally:
            try:
                os.remove(out)
            except OSError:
                pass
        # Translate iverilog diagnostics into Verilator's %Error/%Warning shape
        # so VerilatorLinterAdapter._parse can surface them.
        for line in proc.stderr.splitlines():
            converted = _to_verilator_diag(line)
            sys.stderr.write((converted if converted is not None else line) + "\n")
        return proc.returncode
    if ns.binary:
        if not ns.mdir or not ns.prefix:
            sys.stderr.write(
                "verilator_emu: --binary requires --Mdir and --prefix\n"
            )
            return 1
        _emit_binary(ns.mdir, ns.prefix, ns.files, ns.trace, ns.top)
        return 0
    sys.stderr.write("verilator_emu: unsupported invocation\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
