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
"""Frozen-app entry point for the standalone SystemVerilogStudio binary.

This is what PyInstaller turns into ``SystemVerilogStudio.exe``. It must behave
*exactly* like ``svstudio gui`` — same composition root, same features. So it
builds a real :class:`~svstudio.app.StudioApp` (adapter registration,
extension loading, sync init) and hands the resulting server to
``svstudio.desktop.launch``, rather than starting a bare web server.

Booting the bare server instead would silently ship a degraded IDE: no
extension commands/views (AI Chat, refactor contributions), no adapter
resolution from ``tools.toml`` (so no bundled-UVM fallback), no collaboration
seam, and no native folder picker. Every one of those is invisible until a
user hits it, which is exactly why the frozen entry point goes through the
same seam as the CLI.

The tool configuration needs the same care. ``tools.toml`` is sealed inside
the binary, so a build that only ever read the bundled copy would be
*unconfigurable*: a user whose iverilog lives outside PATH, or who owns a
licensed UVM library, would have no way in. So the effective config is
discovered from the host first (see :func:`_user_tools_toml`) and the bundled
file is only the last-resort default.

Usage (built binary)::

    SystemVerilogStudio.exe                 # open the Studio, pick a project in-app
    SystemVerilogStudio.exe --root C:\\proj  # open a project immediately
    SystemVerilogStudio.exe --port 8888     # force a port
    SystemVerilogStudio.exe --no-window     # serve only (browser / headless / CI)
    SystemVerilogStudio.exe --doctor        # what is bundled / missing / resolved
    SystemVerilogStudio.exe --write-config  # drop an editable tools.toml to disk
    SystemVerilogStudio.exe --tools-toml X  # use a specific config file
    SystemVerilogStudio.exe --selftest      # end-to-end acceptance chain, then exit
    SystemVerilogStudio.exe --selftest-json # same, as JSON (for CI / automation)
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import sys
import threading
import webbrowser
from typing import Optional

#: Env var escape hatch, for CI and for launchers that cannot pass argv.
CONFIG_ENV_VAR = "SVSTUDIO_TOOLS_TOML"


# ---------------------------------------------------------------------------
# z3 SMT solver discovery (Verilator's constrained-random UVM backend)
# ---------------------------------------------------------------------------
# Verilator shells out to ``z3 --in`` for SystemVerilog ``randomize()`` with
# constraints. Without z3 the simulation does not error — it *hangs* on the
# first randomize(), which is the worst possible failure mode for a user who
# has no idea why their testbench froze. So we ship a z3 and make it findable
# automatically. z3 is MIT-licensed and may be redistributed (unlike the
# GPL/LGPL EDA tools we only ever call as subprocesses).
def _is_bundled_z3(path: str) -> bool:
    """True when *path* points at a z3 we shipped, not a user install."""
    if not path:
        return False
    p = os.path.abspath(path).lower()
    app = os.path.abspath(_app_dir()).lower()
    meipass = getattr(sys, "_MEIPASS", "")
    meipass = os.path.abspath(meipass).lower() if meipass else ""
    return p.startswith(app) or (meipass and p.startswith(meipass))


def _discover_z3() -> Optional[str]:
    """Locate the z3 solver for Verilator's constrained-random UVM.

    Search order:
      1. a z3 we shipped (portable dir ``tools/z3.exe`` or ``z3.exe`` beside
         the app, or the one frozen into the single-file binary) — so a user
         with no z3 install still gets UVM randomization out of the box;
      2. a z3 already on the host PATH (the user installed their own).
    """
    here = _app_dir()
    meipass = getattr(sys, "_MEIPASS", "")
    candidates = [
        os.path.join(here, "tools", "z3.exe"),
        os.path.join(here, "z3.exe"),
    ]
    if meipass:
        candidates.append(os.path.join(meipass, "svstudio", "vendor", "z3", "z3.exe"))
    for cand in candidates:
        if os.path.isfile(cand):
            return os.path.abspath(cand)
    on_path = shutil.which("z3")
    return on_path


def _inject_z3() -> Optional[str]:
    """Make the discovered z3 reachable by Verilator.

    Prepends the z3 directory to ``PATH`` (Verilator runs ``z3 --in`` and
    resolves it through PATH) and, for a *bundled* copy, pins
    ``VERILATOR_SOLVER`` so the IDE's own z3 wins over anything else on the
    host. Called once at startup, before any tool subprocess is spawned, so
    every Verilator compile/run inherits the corrected environment.

    Returns the path actually used, or ``None`` when no z3 is available.
    """
    z3 = _discover_z3()
    if not z3:
        return None
    z3 = os.path.abspath(z3)
    z3dir = os.path.dirname(z3)
    parts = os.environ.get("PATH", "").split(os.pathsep)
    if z3dir not in parts:
        os.environ["PATH"] = z3dir + os.pathsep + os.environ.get("PATH", "")
    if _is_bundled_z3(z3):
        # Windows: prefer the `z3` wrapper script next to z3.exe (unbuffered
        # stdout + CR stripping for Cygwin Verilator's pipe protocol). Pinning
        # VERILATOR_SOLVER to the raw .exe bypasses the wrapper and fails.
        wrapper = os.path.join(z3dir, "z3") if os.name == "nt" else ""
        if wrapper and os.path.isfile(wrapper):
            cur = os.environ.get("VERILATOR_SOLVER", "")
            try:
                if cur and os.path.normcase(os.path.abspath(cur)) == os.path.normcase(z3):
                    os.environ.pop("VERILATOR_SOLVER", None)
            except (OSError, ValueError):
                pass
        else:
            os.environ["VERILATOR_SOLVER"] = z3
    return z3


def _free_port(preferred: int = 8765) -> int:
    """Return *preferred* if bindable, else an OS-assigned free port."""
    for candidate in (preferred, 0):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", candidate))
            port = s.getsockname()[1]
            s.close()
            return port
        except OSError:
            continue
    return preferred


def _app_dir() -> str:
    """Directory the user launched us from — beside the .exe when frozen."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _write_report(filename: str, content: str,
                  primary_dir: Optional[str] = None) -> str:
    """Write a diagnostic report to *primary_dir*, falling back to the user dir.

    A per-user install under ``%LOCALAPPDATA%`` is writable, but a machine-wide
    install (or a protected CWD) is not: a plain ``open()`` there would fail
    with PermissionError and silently lose the report. Try the primary location
    first so portable/double-click behavior and the smoke suite are unchanged,
    then fall back to ``_user_config_dir()`` (``%APPDATA%\\SVStudio``), creating
    it as needed.

    Returns the absolute path actually written, or ``""`` when neither worked.
    """
    candidates = [primary_dir, _user_config_dir()]
    seen = set()
    for directory in candidates:
        if not directory:
            continue
        try:
            directory = os.path.abspath(directory)
        except (OSError, ValueError):
            continue
        key = os.path.normcase(directory)
        if key in seen:
            continue
        seen.add(key)
        path = os.path.join(directory, filename)
        try:
            os.makedirs(directory, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
            return path
        except OSError:
            continue
    return ""


def _report_fatal(exc: BaseException, context: str = "startup",
                  show_dialog: bool = True) -> str:
    """Make a startup failure *visible* to a double-click user.

    A windowed (console-less) PyInstaller build has nowhere to print: an
    exception during boot silently ends the process and the user only sees
    "nothing happens". So we (1) write a log next to the executable (or to the
    per-user config dir when that directory is read-only), (2) pop a native
    message box naming the actual path, and (3) still print for console launches.
    """
    import traceback

    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_path = _write_report(
        "SystemVerilogStudio-error.log",
        f"SystemVerilogStudio {context} failure\n" + detail,
        _app_dir(),
    )
    try:
        print(f"[error] {context} failed: {exc}\n{detail}")
    except Exception:
        pass
    if os.name == "nt" and show_dialog:
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                None,
                f"SystemVerilogStudio could not start.\n\n"
                f"{exc}\n\n"
                + (f"Details were written to:\n{log_path}" if log_path else ""),
                "SystemVerilogStudio - startup error",
                0x10,  # MB_ICONERROR
            )
        except Exception:
            pass
    return log_path


def _notify(title: str, message: str, icon: int = 0x40, enabled: bool = True) -> None:
    """Tell the user something a console-less build would otherwise swallow.

    ``--no-dialog`` (or ``SVSTUDIO_NO_DIALOG=1``) turns this off for
    automation: a modal message box would block a headless test run.
    """
    if not enabled or os.environ.get("SVSTUDIO_NO_DIALOG") == "1":
        return
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, title, icon)
    except Exception:
        pass


def _user_config_dir() -> str:
    """Per-user config location, for installs where the app dir is read-only."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "SVStudio")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return os.path.join(base, "svstudio")


def _config_candidates() -> list:
    """Editable config locations, highest priority first.

    Beside-the-binary comes before the per-user directory so a portable copy
    on a USB stick stays self-describing: whoever holds the folder holds the
    config. Both beat the bundled default, which no user can reach.
    """
    out = []
    env = os.environ.get(CONFIG_ENV_VAR)
    if env:
        out.append(env)
    out.append(os.path.join(_app_dir(), "tools.toml"))
    out.append(os.path.join(_user_config_dir(), "tools.toml"))
    return out


def _user_tools_toml(explicit=None):
    """The config file to hand ``StudioApp``, or None to use the bundled one.

    An *explicit* ``--tools-toml`` is returned even when it does not exist:
    the app then reports an unreadable config loudly rather than pretending
    the user's flag was honoured while quietly running the defaults.
    """
    if explicit:
        return explicit
    for cand in _config_candidates():
        if os.path.isfile(cand):
            return cand
    return None


def _write_config(dest=None) -> str:
    """Copy the bundled tools.toml somewhere the user can actually edit it.

    Falls back to the per-user config dir when the app dir is read-only
    (Program Files, /Applications, a mounted image ...).
    """
    import shutil

    from svstudio.app import DEFAULT_TOOLS_TOML

    targets = [dest] if dest else [
        os.path.join(_app_dir(), "tools.toml"),
        os.path.join(_user_config_dir(), "tools.toml"),
    ]
    last_err = None
    for target in targets:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
            shutil.copyfile(DEFAULT_TOOLS_TOML, target)
            return os.path.abspath(target)
        except OSError as exc:
            last_err = exc
            continue
    raise OSError(f"could not write a config file: {last_err}")


def _doctor_report(tools_toml=None) -> str:
    """Environment self-check: what this build carries vs. what the host needs.

    A standalone binary lands on machines we know nothing about, and the
    failure modes are quiet (no simulator on PATH -> "compile does nothing";
    no z3 -> UVM randomization hangs instead of erroring). This turns all of
    that into one readable page.
    """
    import shutil

    from svstudio import __version__ as ver
    from svstudio import resources
    from svstudio.adapters import ToolKind

    lines = [f"SystemVerilogStudio {ver} - environment self-check", "=" * 46, ""]
    lines.append(f"running from : {'frozen binary' if resources.is_frozen() else 'source checkout'}")
    lines.append(f"python       : {sys.version.split()[0]}")
    lines.append("")

    lines.append("bundled with this build")
    lines.append("-" * 46)
    web = resources.resource_path("web")
    lines.append(f"  {'OK ' if web else 'MISS'}  web UI assets")
    flavors = resources.bundled_uvm_flavors()
    lines.append(f"  {'OK ' if flavors else 'MISS'}  UVM libraries: {', '.join(flavors) or 'none'}")
    lines.append(f"        default UVM home -> {resources.bundled_uvm_home() or 'n/a'}")
    z3 = _discover_z3()
    if z3:
        tag = "bundled" if _is_bundled_z3(z3) else "host PATH"
        lines.append(f"  OK   z3 SMT solver ({tag}): {z3}")
    else:
        lines.append("  MISS  z3 SMT solver: none found (UVM constrained-random needs it)")
    lines.append("")

    lines.append("tool configuration")
    lines.append("-" * 46)
    effective = _user_tools_toml(tools_toml)
    if effective is None:
        lines.append("  using the config bundled in this build (read-only)")
        lines.append("  run --write-config to get an editable copy, e.g. to point")
        lines.append("  SystemVerilogStudio at your own simulator or UVM library.")
        for cand in _config_candidates():
            lines.append(f"    looked in: {cand}")
    else:
        state = "OK " if os.path.isfile(effective) else "MISS"
        lines.append(f"  {state}  {effective}")
        if state == "MISS":
            lines.append("        (requested but not found -> bundled defaults are in use)")
    lines.append("")

    lines.append("external tools on this machine (not shipped, license-bound)")
    lines.append("-" * 46)
    needed = [
        ("iverilog", "compile + simulate (easiest route)"),
        ("verilator", "fast simulation / lint / real UVM"),
        ("vvp", "iverilog runtime"),
        ("gtkwave", "waveform viewer"),
        ("z3", "REQUIRED for UVM constrained randomization"),
        ("verible-verilog-lint", "lint"),
        ("verible-verilog-format", "format"),
    ]
    missing_critical = []
    for exe, why in needed:
        found = shutil.which(exe)
        lines.append(f"  {'OK ' if found else '-- '}  {exe:<24} {why}")
        if found:
            lines.append(f"        {found}")
        elif exe in ("iverilog", "z3"):
            missing_critical.append(exe)
    lines.append("")

    lines.append("resolved adapters")
    lines.append("-" * 46)
    try:
        app = _build_app(tools_toml=tools_toml)
        for kind, name in app.adapter_summary().items():
            lines.append(f"  {kind:<12} {name or '(none)'}")
        sim = app.active_adapter(ToolKind.SIMULATOR)
        home = getattr(sim, "uvm_home", None) if sim else None
        lines.append(f"  {'uvm_home':<12} {home or '(unresolved)'}")
        lines.append(f"  {'extensions':<12} {len(app.extension_commands())} commands, "
                     f"{len(app.extension_views())} views")
        app.shutdown()
    except Exception as exc:  # pragma: no cover - defensive
        lines.append(f"  [error] {exc}")
    lines.append("")

    if missing_critical:
        lines.append("ACTION NEEDED")
        lines.append("-" * 46)
        if "iverilog" in missing_critical:
            lines.append("  * No iverilog on PATH -> compile/simulate will fail.")
            lines.append("    Install Icarus Verilog and add it to PATH.")
        if "z3" in missing_critical:
            lines.append("  * No z3 found -> UVM randomize() HANGS (it does not error).")
            lines.append("    A z3 is bundled with SystemVerilogStudio; if it is missing, reinstall,")
            lines.append("    or put your own z3 on PATH, then re-run --doctor.")
    else:
        lines.append("No blocking problems found.")
    return "\n".join(lines)


def _build_app(root=None, tools_toml=None):
    """The one composition root, shared with ``svstudio gui`` (cli.cmd_gui)."""
    from svstudio.app import StudioApp

    app = StudioApp(_user_tools_toml(tools_toml))
    app.configure().register_adapters().load_extensions().init_sync()
    if root:
        try:
            app.load_project(root)
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[warn] could not open project {root!r}: {exc}")
    return app


def _hide_auto_allocated_console() -> None:
    """Hide the console window Windows allocates for a double-click launch.

    The frozen exe stays a CONSOLE-subsystem binary on purpose: a GUI-subsystem
    parent cannot drive Cygwin toolchain spawns (Verilator's internal ``make``
    and its z3 solver fail with exit status 127 when no console exists). But a
    console exe launched from Explorer pops a black terminal behind the IDE —
    exactly what users complain about.

    Distinguish the two launch styles with ``GetConsoleProcessList``:
      - only our own process is attached -> Explorer auto-allocated the console
        -> hide it (SW_HIDE). Stdio is untouched, so CLI output via pipes
        (subprocess capture) still works.
      - several processes attached -> the console was inherited from a real
        terminal (cmd / PowerShell), keep it visible so CLI output shows.
    """
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        buf = (ctypes.c_uint32 * 2)()
        n = k32.GetConsoleProcessList(buf, 2)
        if n > 1:
            return  # shared with a terminal -> keep the console visible
        hwnd = k32.GetConsoleWindow()
        if hwnd:
            k32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="SystemVerilogStudio",
        description="SystemVerilogStudio - standalone SystemVerilog development suite",
    )
    ap.add_argument("--root", default=None, help="project directory to open on launch")
    ap.add_argument("--port", type=int, default=0, help="HTTP port (0 = auto)")
    ap.add_argument("--no-window", action="store_true",
                    help="serve only; open no window at all (CI / headless)")
    ap.add_argument("--no-dialog", action="store_true",
                    help="never pop a message box (automation / CI)")
    ap.add_argument("--version", action="store_true", help="print version and exit")
    ap.add_argument("--doctor", action="store_true",
                    help="check this machine for the tools SystemVerilogStudio needs, then exit")
    ap.add_argument("--tools-toml", default=None, metavar="FILE",
                    help="tool configuration to use (default: tools.toml beside "
                         "the app, else your user config dir, else the bundled one)")
    ap.add_argument("--write-config", nargs="?", const="", default=None, metavar="FILE",
                    help="write an editable copy of the bundled tools.toml and exit")
    ap.add_argument("--selftest", action="store_true",
                    help="run the compile/simulate/refactor self-test and exit")
    ap.add_argument("--selftest-json", action="store_true",
                    help="emit the self-test report as JSON (implies --selftest)")
    args = ap.parse_args(argv)

    # Hide the black terminal Windows allocates behind a double-click launch
    # (kept visible for real terminal launches, see the docstring).
    _hide_auto_allocated_console()

    # Make the bundled (or host) z3 reachable by Verilator before any tool
    # subprocess is spawned. Harmless when absent; essential for UVM
    # constrained-random on a machine with no z3 install of its own.
    _inject_z3()

    if args.selftest or args.selftest_json:
        import json

        from svstudio.selftest import run_selftest

        report = run_selftest(verbose=not args.selftest_json)
        payload = json.dumps(report, indent=2, default=str)
        if args.selftest_json:
            print(payload)
        # A windowed build has no console attached on every launcher, so also
        # leave the machine-readable report beside where it was launched (or
        # in the per-user config dir when CWD is read-only).
        _write_report("svstudio-selftest.json", payload + "\n", os.getcwd())
        return 0 if report["summary"]["all_green"] else 1

    if args.version:
        from svstudio import __version__ as ver  # type: ignore[attr-defined]
        print(f"SystemVerilogStudio {ver}")
        return 0

    if args.write_config is not None:
        try:
            written = _write_config(args.write_config or None)
        except OSError as exc:
            print(f"[error] {exc}")
            return 1
        print(f"Wrote {written}\nEdit it and restart SystemVerilogStudio; --doctor shows which "
              f"config is in use.")
        return 0

    if args.doctor:
        report = _doctor_report(args.tools_toml)
        print(report)
        # A windowed (console=False) build has nowhere to print, so always
        # leave the report on disk next to wherever it was launched from (or
        # in the per-user config dir when CWD is read-only).
        out = _write_report("svstudio-doctor.txt", report + "\n", os.getcwd())
        if out:
            print(f"\n(report also written to {out})")
        return 0

    host = "127.0.0.1"
    port = args.port or _free_port(8765)

    try:
        app = _build_app(args.root, tools_toml=args.tools_toml)
        server = app.start_server(host, port, open_browser=False)
    except Exception as exc:
        # A windowed build must not die silently on a double-click.
        _report_fatal(exc, "startup")
        return 1

    # The IDE's "Exit" command has to end this process, not just close a tab.
    try:
        import svstudio.webapp as _webapp

        _webapp.STATE["exit_on_shutdown"] = True
    except Exception:
        pass

    url = f"http://{host}:{port}/"
    # The server has to be serving before any window points at it - and
    # serve_forever must be running for shutdown() to ever return.
    threading.Thread(target=server.serve_forever, daemon=True).start()

    if args.no_window:
        print(f"SystemVerilogStudio is running at {url}  (Ctrl+C to quit)")
        try:
            while True:
                threading.Event().wait(1)
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
        return 0

    # The native (pywebview) shell needs a .NET runtime on the host, and a
    # frozen build cannot count on one being there - when it is missing the
    # shell dies with it and the user sees "nothing happened". So the window
    # tiers are: native shell -> chromeless Chromium app window -> default
    # browser. See svstudio.desktop.open_window.
    try:
        from svstudio import desktop

        mode, native_error, proc = desktop.open_window(
            url, title="SystemVerilogStudio", width=1440, height=880,
            profile_dir=desktop.app_profile_dir(),
        )
    except Exception as exc:
        _report_fatal(exc, "native window")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        mode, native_error, proc = "browser", None, None
    if native_error is not None:
        # A degraded window is a graceful fallback, not a crash: keep it in
        # the log for support, but do not block the user with an error box.
        _report_fatal(native_error, "native window", show_dialog=False)
    if mode == "native":
        # The shell returned, which means its window was closed.
        server.shutdown()
        return 0
    if mode == "app":
        _notify(
            "SystemVerilogStudio",
            "原生窗口不可用，已改用无边框应用窗口打开。\n\n"
            f"原因：{native_error}\n\n地址：{url}",
            enabled=not args.no_dialog,
        )
    else:
        _notify(
            "SystemVerilogStudio",
            f"已在默认浏览器中打开：\n{url}",
            enabled=not args.no_dialog,
        )
    try:
        if proc is not None:
            # Quit when the user closes the app window.
            desktop.wait_for_window(proc)
        else:
            while True:
                threading.Event().wait(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
