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
"""Command-line interface for SVStudio.

Examples
--------
# Cross-file rename of a module type
SystemVerilogStudio rename --root ./design --file top.sv --line 3 --col 8 --to top_new

# Rename a signal inside a module (scoped)
SystemVerilogStudio rename --root ./design --file uart.sv --line 12 --col 10 --to tx_busy

# Preview only (no writes)
SystemVerilogStudio rename --root ./design --file uart.sv --line 12 --col 10 --to tx_busy --dry-run

# History & undo
SystemVerilogStudio history --db .svstudio_history.db
SystemVerilogStudio undo   --db .svstudio_history.db --run 1

# Extract a sub-expression into a new signal
SystemVerilogStudio extract --root ./design --file uart.sv --start 120 --end 160 --to calc

# List top-level definitions
SystemVerilogStudio symbols --file top.sv

# Show what the suite can do on this machine
SystemVerilogStudio capabilities

# Batch test-case regression (parallel, timeout, pass gate, HTML report)
SystemVerilogStudio regress --root ./proj --list regress.list --jobs 4 --gate 1.0
"""

from __future__ import annotations

import argparse
import os
import sys

from .history import HistoryStore
from .refactor import Project, apply_rename_result, summarise, undo_run
from .suite import SVStudio
from .app import StudioApp
from .util import make_diff, norm_path, write_text


def _resolve(root: str, file: str) -> str:
    if os.path.isabs(file):
        return norm_path(file)
    return norm_path(os.path.join(root, file))


def cmd_rename(args):
    root = os.path.abspath(args.root)
    db = args.db or os.path.join(root, ".svstudio_history.db")
    # Route through the single composition root so tools.toml resolution and
    # the active simulator selection are honored identically to the IDE.
    app = StudioApp().configure().register_adapters()
    app._root = root
    suite = app.build_suite(root=root, backend=args.backend).suite()
    project = Project.load(root)
    cursor_file = _resolve(root, args.file)
    if cursor_file not in project.texts:
        project.texts[cursor_file] = open(cursor_file, encoding="utf-8").read()
        project.files.append(cursor_file)
    history = HistoryStore(db) if not args.dry_run else None
    # 1-based -> 0-based
    row = args.line - 1
    col = args.col - 1
    # The suite owns the pure rename; the CLI owns apply + undo history.
    result = suite.rename(project.texts, cursor_file, row, col, args.to)
    print(summarise(result))
    if args.dry_run and result.changed_files:
        for f, new in result.changed_files.items():
            old = project.texts[f]
            print(make_diff(old, new, os.path.relpath(f, root)))
    else:
        apply_rename_result(project, result, history, args.to)
    return 0


def cmd_extract(args):
    root = os.path.abspath(args.root)
    db = args.db or os.path.join(root, ".svstudio_history.db")
    app = StudioApp().configure().register_adapters()
    app._root = root
    suite = app.build_suite(root=root, backend=args.backend).suite()
    project = Project.load(root)
    file = _resolve(root, args.file)
    if file not in project.texts:
        project.texts[file] = open(file, encoding="utf-8").read()
        project.files.append(file)
    history = HistoryStore(db)
    old_snapshot = {file: project.texts[file]}
    # The suite owns the pure extract; the CLI owns apply + undo history.
    result = suite.extract_variable(project.texts, file, args.start, args.end, args.to)
    if result.changed_files:
        for f, new in result.changed_files.items():
            write_text(f, new)
            project.texts[f] = new
            history.record(
                "extract",
                f"extract -> {args.to} in {os.path.basename(f)}",
                {f: (old_snapshot[f], new)},
            )
        print(f"Extracted expression as '{args.to}' in {os.path.relpath(file, root)}")
    else:
        print("Extract produced no changes.")
    return 0


def cmd_history(args):
    history = HistoryStore(args.db)
    runs = history.list(args.limit)
    if not runs:
        print("No refactoring history.")
        return 0
    for r in runs:
        files = ", ".join(os.path.basename(c.file) for c in r.changes)
        print(f"#{r.run_id}  {r.op_type:8s}  {r.summary}")
        print(f"      files: {files}")
    return 0


def cmd_undo(args):
    history = HistoryStore(args.db)
    restored = undo_run(history, args.run)
    for f in restored:
        print(f"Restored {f}")
    if not restored:
        print(f"No run #{args.run} found.")
    return 0


def cmd_symbols(args):
    app = StudioApp().configure().register_adapters()
    suite = app.build_suite(backend=args.backend).suite()
    with open(args.file, encoding="utf-8") as fh:
        text = fh.read()
    for s in suite.list_definitions(text, args.file):
        print(f"{s.kind.value:10s} {s.name:30s} {os.path.basename(s.decl.file)}:{s.decl.line}")
    return 0


def cmd_capabilities(args):
    """Print the SVStudio capability table for this machine (suite spine)."""
    app = StudioApp().configure().register_adapters()
    suite = app.build_suite(root=args.root).suite()
    print("SVStudio capability table:")
    for c in suite.capabilities():
        extra = f"  ({c.backed_by})" if c.backed_by else ""
        note = f"  -- {c.note}" if c.note else ""
        print(f"  {c.id:18s} {c.status:16s}{extra}{note}")
    return 0


def cmd_doctor(args):
    """Report which external EDA tools are resolvable (PATH / bundled)."""
    app = StudioApp().configure()
    print("SVStudio tool doctor:")
    report = app.check_tools()
    if not report:
        print("  (no tools configured)")
    for key, path in report.items():
        status = path if path else "MISSING — run `SystemVerilogStudio install-tools`"
        print(f"  {key:22s} {status}")
    return 0


def cmd_selftest(args):
    """Run the end-to-end self-test chain (compile / simulate / refactor)."""
    from .selftest import run_selftest

    r = run_selftest(verbose=not args.json)
    if args.json:
        import json
        print(json.dumps(r, indent=2, default=str))
    return 0 if r["summary"]["all_green"] else 1


def cmd_regress(args):
    """Run batch test-case regression from a regress.list file."""
    import json
    from .project_config import ProjectConfig
    from .regress import RegressionRunner
    from .regress_report import write_report

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"project root not found: {root}", file=sys.stderr)
        return 2
    cfg = ProjectConfig.load(root)
    rcfg = dict(cfg.regress or {})
    list_rel = args.list or rcfg.get("list") or "regress.list"
    list_path = list_rel if os.path.isabs(list_rel) else os.path.join(root, list_rel)
    if not os.path.isfile(list_path):
        print(f"regress list not found: {list_path}", file=sys.stderr)
        return 2
    jobs = args.jobs if args.jobs is not None else rcfg.get("jobs", 1)
    timeout = args.timeout if args.timeout is not None else rcfg.get("timeout")
    gate = args.gate if args.gate is not None else rcfg.get("gate")

    app = StudioApp().configure().register_adapters()
    suite = app.build_suite(root=root).suite()
    sim_name = args.simulator or cfg.simulator
    if sim_name:
        suite.select_simulator(sim_name)
    files = None
    if args.files:
        files = [
            f if os.path.isabs(f) else os.path.normpath(os.path.join(root, f))
            for f in args.files
        ]
    elif cfg.filelist:
        files = [
            rel if os.path.isabs(rel) else
            os.path.normpath(os.path.join(root, rel))
            for rel in cfg.filelist
        ]
    rep = RegressionRunner(suite, root).run(list_path, {
        "root": root,
        "files": files,
        "jobs": int(jobs) if jobs else 1,
        "timeout": timeout,
        "gate": gate,
    })
    report_path = args.report or os.path.join(root, "regress_report.html")
    if not os.path.isabs(report_path):
        report_path = os.path.join(root, report_path)
    try:
        report_path = write_report(rep, root, report_path)
    except Exception as exc:  # report failure must not hide the result
        print(f"[warn] could not write report: {exc}", file=sys.stderr)
    out = dict(rep)
    out["list"] = list_path
    out["report"] = report_path
    out["simulator"] = sim_name or ""
    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    else:
        for r in rep.get("results", []):
            status = "PASS" if r.get("ok") else "FAIL"
            line = f"  [{status}] {r.get('name', '')}  ({r.get('tb', '')})"
            if r.get("error"):
                line += f"  -- {r['error']}"
            print(line)
        gate_txt = ""
        if rep.get("gate") is not None:
            gate_txt = (f"  gate≥{rep.get('gate')}: "
                        f"{'PASS' if rep.get('gate_pass') else 'FAIL'}")
        print(f"passed {rep.get('passed', 0)}/{rep.get('total', 0)}  "
              f"failed {rep.get('failed', 0)}{gate_txt}")
        print(f"report: {report_path}")
    ok = rep.get("failed", 0) == 0 and rep.get("gate_pass", True)
    return 0 if ok else 1


def cmd_install_tools(args):
    """Best-effort download of prebuilt EDA tools into the bundled tools dir.

    On a machine with network access this fetches the real Verilator/GTKWave
    binaries (subprocess-invoked, license-safe). Offline / unreachable -> it
    reports what it could not fetch and SVStudio stays usable without them.
    """
    from .adapters.provision import ToolProvisioner

    prov = ToolProvisioner()
    wanted = [n for names in prov.manifest.values() for n in []]  # noop; below
    wanted = list(prov.manifest.keys())
    print(f"Provisioning tools into: {prov.tools_dir}")
    ok = False
    for name in wanted:
        print(f"  {name}: ", end="")
        resolved = prov.provision(name)
        if resolved:
            print(f"installed -> {resolved}")
            ok = True
        else:
            print("skipped (no download URL configured or offline)")
    if not ok:
        print("Nothing downloaded. Provide binaries via tools.toml `path`, "
              "or bundle them under tools/<platform>/ for a self-contained install.")
    return 0


def cmd_serve(args):
    # TCP LSP server (handy for debugging / non-stdio clients). Root through
    # StudioApp so the LSP reuses the same composition root (and engine).
    from . import server as srv
    app = StudioApp().configure().register_adapters().build_suite()
    srv.start_tcp(args.port, app=app)
    return 0


def cmd_gui(args):
    from . import desktop
    from .app import StudioApp
    import svstudio.webapp as _webapp

    app = StudioApp()
    app.configure().register_adapters().load_extensions().init_sync()
    if args.root:
        app.load_project(args.root)
    server = app.start_server("127.0.0.1", args.port, open_browser=False)
    # "Exit" in the IDE menu must end the desktop app, not just close a tab.
    _webapp.STATE["exit_on_shutdown"] = True
    desktop.launch(server)
    return 0


def cmd_web(args):
    from .app import StudioApp

    app = StudioApp()
    app.configure().register_adapters().load_extensions().init_sync()
    if args.root:
        app.load_project(args.root)
    server = app.start_server("127.0.0.1", args.port, open_browser=False)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


def cmd_cloud_serve(args):
    """Start the SystemVerilogStudio cloud P0 gateway server."""
    from .cloud.run import main as cloud_main

    argv = []
    if args.host != "127.0.0.1":
        argv.append(f"--host={args.host}")
    if args.port != 8000:
        argv.append(f"--port={args.port}")
    cloud_main(argv)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog=os.path.basename(sys.argv[0]),
        description=__doc__.splitlines()[0],
    )
    sub = p.add_subparsers(dest="command", required=True)

    def add_common(sp):
        sp.add_argument("--backend", default="auto",
                        choices=["auto", "treesitter", "slang"],
                        help="parser backend (default: auto)")

    sp = sub.add_parser("rename", help="rename a symbol at a location")
    sp.add_argument("--root", required=True, help="project root directory")
    sp.add_argument("--file", required=True, help="file containing the cursor")
    sp.add_argument("--line", type=int, required=True, help="1-based line")
    sp.add_argument("--col", type=int, required=True, help="1-based column")
    sp.add_argument("--to", required=True, help="new name")
    sp.add_argument("--db", default=None, help="history DB (default: <root>/.svstudio_history.db)")
    sp.add_argument("--dry-run", action="store_true")
    add_common(sp)
    sp.set_defaults(func=cmd_rename)

    sp = sub.add_parser("extract", help="extract a sub-expression into a new signal")
    sp.add_argument("--root", required=True)
    sp.add_argument("--file", required=True)
    sp.add_argument("--start", type=int, required=True, help="byte offset start")
    sp.add_argument("--end", type=int, required=True, help="byte offset end")
    sp.add_argument("--to", required=True)
    sp.add_argument("--db", default=None, help="history DB (default: <root>/.svstudio_history.db)")
    add_common(sp)
    sp.set_defaults(func=cmd_extract)

    sp = sub.add_parser("history", help="list refactoring history")
    sp.add_argument("--db", default=".svstudio_history.db")
    sp.add_argument("--limit", type=int, default=50)
    sp.set_defaults(func=cmd_history)

    sp = sub.add_parser("undo", help="undo a refactoring run by id")
    sp.add_argument("--db", default=".svstudio_history.db")
    sp.add_argument("--run", type=int, required=True)
    sp.set_defaults(func=cmd_undo)

    sp = sub.add_parser("symbols", help="list top-level definitions in a file")
    sp.add_argument("--file", required=True)
    add_common(sp)
    sp.set_defaults(func=cmd_symbols)

    sp = sub.add_parser("capabilities", help="list the SVStudio capabilities available on this machine")
    sp.add_argument("--root", default=None, help="project root to probe (optional)")
    sp.set_defaults(func=cmd_capabilities)

    sp = sub.add_parser("serve", help="start LSP server over TCP (debug)")
    sp.add_argument("--port", type=int, default=2087)
    sp.set_defaults(func=cmd_serve)

    sp = sub.add_parser("gui", help="launch the standalone GUI IDE (web + native window)")
    sp.add_argument("--root", default=None, help="project root to open on start")
    sp.add_argument("--port", type=int, default=8765)
    sp.set_defaults(func=cmd_gui)

    sp = sub.add_parser("web", help="start the web IDE backend only (HTTP server)")
    sp.add_argument("--root", default=None, help="project root to open on start")
    sp.add_argument("--port", type=int, default=8765)
    sp.set_defaults(func=cmd_web)

    sp = sub.add_parser("cloud-serve", help="start the SystemVerilogStudio cloud P0 gateway server")
    sp.add_argument("--host", default="127.0.0.1", help="bind host")
    sp.add_argument("--port", type=int, default=8000, help="bind port")
    sp.set_defaults(func=cmd_cloud_serve)

    sp = sub.add_parser("doctor", help="report which external EDA tools are resolvable")
    sp.set_defaults(func=cmd_doctor)

    sp = sub.add_parser("install-tools", help="best-effort download of prebuilt EDA tools")
    sp.set_defaults(func=cmd_install_tools)

    sp = sub.add_parser("selftest",
                        help="run the end-to-end self-test (compile / simulate / refactor)")
    sp.add_argument("--json", action="store_true",
                    help="emit the structured result as JSON instead of a text report")
    sp.set_defaults(func=cmd_selftest)

    sp = sub.add_parser("regress",
                        help="run batch test-case regression from a regress.list file")
    sp.add_argument("--root", required=True, help="project root directory")
    sp.add_argument("--list", default=None,
                    help="regress.list path (relative to root, default regress.list)")
    sp.add_argument("--jobs", type=int, default=None,
                    help="parallel test jobs (default: project config or 1)")
    sp.add_argument("--timeout", type=int, default=None,
                    help="per-test timeout in seconds (default: config or none)")
    sp.add_argument("--gate", type=float, default=None,
                    help="minimum pass ratio 0..1 (default: config or none)")
    sp.add_argument("--simulator", default=None,
                    help="simulator adapter id override (e.g. verilator/iverilog)")
    sp.add_argument("--files", nargs="*", default=None,
                    help="optional source file list overriding .svproject.json filelist")
    sp.add_argument("--report", default=None,
                    help="HTML report path (default: <root>/regress_report.html)")
    sp.add_argument("--json", action="store_true", help="emit JSON result")
    sp.set_defaults(func=cmd_regress)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
