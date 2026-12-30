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
"""The frozen binary must not be a degraded IDE.

``packaging/pyinstaller/studio_main.py`` is the PyInstaller entry point. It
used to start a bare ``run_webapp`` server, which silently dropped everything
the composition root wires up — extension commands/views, adapters resolved
from ``tools.toml`` (and with them the bundled-UVM fallback), and the sync
seam. Nothing failed loudly; the exe just quietly lacked features that
``svstudio gui`` has.

These tests pin the entry point to the same seam as ``cli.cmd_gui`` so that
regression cannot come back unnoticed. They never bind a socket.
"""

import importlib.util
import os
import sys

import pytest

_PACKAGING = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "packaging", "pyinstaller",
)


def _load_entrypoint():
    """Import studio_main.py by path (it ships outside the package tree)."""
    path = os.path.join(_PACKAGING, "studio_main.py")
    if not os.path.isfile(path):
        pytest.skip("packaging entry point not present in this checkout")
    spec = importlib.util.spec_from_file_location("_svstudio_studio_main", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def entry():
    return _load_entrypoint()


@pytest.fixture
def app(entry):
    built = entry._build_app()
    yield built
    try:
        built.shutdown()
    except Exception:
        pass


def test_entrypoint_builds_a_studioapp(app):
    from svstudio.app import StudioApp

    assert isinstance(app, StudioApp)


def test_entrypoint_registers_adapters(app):
    """Without this the exe cannot resolve a simulator from tools.toml."""
    summary = app.adapter_summary()
    assert summary.get("simulator"), "no simulator adapter resolved in the frozen boot"
    assert summary.get("editor")


def test_entrypoint_loads_extensions(app):
    """The exe used to report zero commands/views on /api/extensions."""
    commands = app.extension_commands()
    assert commands, "frozen entry point loaded no extension commands"
    # the refactor extension is first-party and always present
    assert any("refactor" in cid for cid in commands)


def test_entrypoint_publishes_extensions_to_the_web_backend(app):
    """/api/extensions reads webapp._EXT_CTX, which load_extensions must set."""
    import svstudio.webapp as webapp

    assert webapp._EXT_CTX is not None
    manifest = webapp._extension_manifest()
    assert manifest["commands"], "extension manifest served to the GUI is empty"


def test_entrypoint_resolves_a_uvm_home(app):
    """A standalone build must find UVM even with no UVM installed."""
    from svstudio.adapters import ToolKind
    from svstudio import resources

    sim = app.active_adapter(ToolKind.SIMULATOR)
    assert sim is not None
    configured = getattr(sim, "uvm_home", None)
    if configured is None:
        cfg = getattr(sim, "cfg", None)
        configured = (cfg or {}).get("uvm_home") if isinstance(cfg, dict) else None
    # either a real local install or the library we ship
    assert configured or resources.bundled_uvm_home()


def test_entrypoint_exposes_expected_cli_flags(entry):
    parser_args = entry.main.__doc__ or ""
    # cheap contract check: the flags the docs/launcher scripts rely on
    src = open(os.path.join(_PACKAGING, "studio_main.py"), encoding="utf-8").read()
    for flag in ("--root", "--port", "--no-window", "--version",
                 "--doctor", "--tools-toml", "--write-config"):
        assert flag in src, f"{flag} disappeared from the frozen entry point"
    assert "desktop.open_window" in src, \
        "the frozen build must use the tiered window launcher"


def test_free_port_returns_a_bindable_port(entry):
    port = entry._free_port(0)
    assert isinstance(port, int) and port > 0


# --- --doctor self-check ---------------------------------------------------

def test_doctor_reports_bundled_and_external_state(entry):
    report = entry._doctor_report()
    # what we ship
    assert "web UI assets" in report
    assert "UVM libraries" in report
    # what the host must provide
    for tool in ("iverilog", "verilator", "z3", "gtkwave"):
        assert tool in report
    # resolved wiring
    assert "resolved adapters" in report
    assert "simulator" in report
    assert "commands" in report


def test_doctor_calls_out_missing_z3_because_it_hangs_silently(entry, monkeypatch):
    """Missing z3 must be an explicit ACTION NEEDED, not a silent omission."""
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    report = entry._doctor_report()
    assert "ACTION NEEDED" in report
    assert "HANGS" in report, "the silent-hang failure mode must be spelled out"
    assert "iverilog" in report


def test_doctor_is_clean_when_every_tool_is_present(entry, monkeypatch):
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: f"/usr/bin/{name}")
    report = entry._doctor_report()
    assert "No blocking problems found." in report
    assert "ACTION NEEDED" not in report


# --- user-reachable configuration ------------------------------------------
# tools.toml is sealed inside the binary. If the frozen app only ever read that
# copy, the standalone build would be *unconfigurable*: no way to point it at an
# iverilog outside PATH, or at a licensed UVM library. These lock the discovery
# order and the escape hatches.

def _write_toml(path, body='[simulator]\nactive = "iverilog"\n'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
    return path


def test_bundled_config_is_the_last_resort_only(entry, monkeypatch, tmp_path):
    """With nothing on the host, we fall back to the bundled config (None)."""
    monkeypatch.delenv(entry.CONFIG_ENV_VAR, raising=False)
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    assert entry._user_tools_toml() is None


def test_config_beside_the_binary_is_picked_up(entry, monkeypatch, tmp_path):
    """The portable case: drop tools.toml next to the exe and it is used."""
    monkeypatch.delenv(entry.CONFIG_ENV_VAR, raising=False)
    app_dir = tmp_path / "app"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app_dir))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    mine = _write_toml(str(app_dir / "tools.toml"))
    assert entry._user_tools_toml() == mine


def test_portable_config_outranks_the_user_config_dir(entry, monkeypatch, tmp_path):
    """A portable folder must stay self-describing when carried to a new PC."""
    monkeypatch.delenv(entry.CONFIG_ENV_VAR, raising=False)
    app_dir, cfg_dir = tmp_path / "app", tmp_path / "cfg"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app_dir))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(cfg_dir))
    beside = _write_toml(str(app_dir / "tools.toml"))
    _write_toml(str(cfg_dir / "tools.toml"))
    assert entry._user_tools_toml() == beside


def test_env_var_outranks_every_discovered_file(entry, monkeypatch, tmp_path):
    app_dir = tmp_path / "app"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app_dir))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    _write_toml(str(app_dir / "tools.toml"))
    chosen = _write_toml(str(tmp_path / "ci" / "tools.toml"))
    monkeypatch.setenv(entry.CONFIG_ENV_VAR, chosen)
    assert entry._user_tools_toml() == chosen


def test_explicit_flag_wins_and_is_never_silently_dropped(entry, monkeypatch, tmp_path):
    """--tools-toml pointing at a missing file must NOT fall back quietly.

    Honouring the defaults while the user believes their file was loaded is the
    same silent-degradation class this whole file exists to prevent.
    """
    monkeypatch.setenv(entry.CONFIG_ENV_VAR, str(_write_toml(str(tmp_path / "env.toml"))))
    ghost = str(tmp_path / "does-not-exist.toml")
    assert entry._user_tools_toml(ghost) == ghost


def test_build_app_uses_the_discovered_config(entry, monkeypatch, tmp_path):
    """End of the wire: the discovered file reaches StudioApp.tools_toml."""
    monkeypatch.delenv(entry.CONFIG_ENV_VAR, raising=False)
    app_dir = tmp_path / "app"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app_dir))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    mine = _write_toml(str(app_dir / "tools.toml"),
                       '[simulator]\nactive = "iverilog"\niverilog.path = "iverilog"\n')
    built = entry._build_app()
    try:
        assert built.tools_toml == mine
    finally:
        built.shutdown()


def test_write_config_produces_an_editable_copy(entry, monkeypatch, tmp_path):
    from svstudio.app import DEFAULT_TOOLS_TOML

    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    written = entry._write_config()
    assert os.path.isfile(written)
    assert open(written, encoding="utf-8").read() == \
        open(DEFAULT_TOOLS_TOML, encoding="utf-8").read()
    # and it is then discovered on the next launch
    monkeypatch.delenv(entry.CONFIG_ENV_VAR, raising=False)
    assert entry._user_tools_toml() == written


def test_write_config_falls_back_when_the_app_dir_is_read_only(entry, monkeypatch, tmp_path):
    """Program Files / /Applications installs must still get a config."""
    import shutil as _shutil

    real_copy = _shutil.copyfile
    blocked = os.path.join(str(tmp_path / "app"), "tools.toml")

    def picky_copy(src, dst, **kw):
        if os.path.abspath(dst) == os.path.abspath(blocked):
            raise OSError("read-only location")
        return real_copy(src, dst, **kw)

    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    monkeypatch.setattr(_shutil, "copyfile", picky_copy)
    written = entry._write_config()
    assert os.path.abspath(written) == os.path.abspath(
        os.path.join(str(tmp_path / "cfg"), "tools.toml"))


def test_doctor_names_the_config_actually_in_use(entry, monkeypatch, tmp_path):
    monkeypatch.delenv(entry.CONFIG_ENV_VAR, raising=False)
    app_dir = tmp_path / "app"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app_dir))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    mine = _write_toml(str(app_dir / "tools.toml"))
    assert mine in entry._doctor_report()


def test_doctor_explains_how_to_get_a_config_when_there_is_none(entry, monkeypatch, tmp_path):
    monkeypatch.delenv(entry.CONFIG_ENV_VAR, raising=False)
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(tmp_path / "cfg"))
    report = entry._doctor_report()
    assert "--write-config" in report, "a read-only config must come with a way out"


# --- z3 SMT solver (Verilator constrained-random UVM backend) -------------
# Verilator shells out to `z3 --in` for `randomize()` with constraints. The
# standalone build ships a z3 so UVM randomization works without the user
# installing one. These lock the discovery order and the PATH/SOLVER injection
# that makes the bundled z3 actually reachable by the Verilator subprocess.

def _touch_z3(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("fake z3")  # content irrelevant; discovery only checks existence
    return path


def test_discover_z3_prefers_the_portable_copy(entry, monkeypatch, tmp_path):
    app = tmp_path / "app"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app))
    mine = _touch_z3(str(app / "tools" / "z3.exe"))
    assert entry._discover_z3() == mine


def test_discover_z3_falls_back_to_a_host_z3_on_path(entry, monkeypatch, tmp_path):
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(entry.shutil, "which", lambda name: "/usr/bin/z3" if name == "z3" else None)
    assert entry._discover_z3() == "/usr/bin/z3"


def test_discover_z3_returns_none_when_truly_absent(entry, monkeypatch, tmp_path):
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(entry.shutil, "which", lambda name: None)
    assert entry._discover_z3() is None


def test_inject_z3_prepends_its_dir_to_path_and_pins_bundled_solver(
    entry, monkeypatch, tmp_path
):
    app = tmp_path / "app"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app))
    mine = _touch_z3(str(app / "tools" / "z3.exe"))
    monkeypatch.setenv("PATH", r"C:\windows\system32")
    monkeypatch.delenv("VERILATOR_SOLVER", raising=False)
    used = entry._inject_z3()
    assert used == mine
    parts = os.environ["PATH"].split(os.pathsep)
    assert os.path.dirname(mine) == parts[0], "bundled z3 dir must be first on PATH"
    assert os.environ["VERILATOR_SOLVER"] == mine, "bundled z3 must be pinned"


def test_inject_z3_leaves_a_host_z3_unpinned(entry, monkeypatch, tmp_path):
    # A user-installed z3 on PATH should stay the default; we must not force a
    # probably-worse explicit VERILATOR_SOLVER over it.
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    host_z3 = r"D:\z3\z3.exe" if os.name == "nt" else "/usr/bin/z3"
    monkeypatch.setattr(entry.shutil, "which", lambda name: host_z3 if name == "z3" else None)
    monkeypatch.setenv("PATH", r"C:\windows\system32" if os.name == "nt" else "/usr/bin")
    monkeypatch.delenv("VERILATOR_SOLVER", raising=False)
    used = entry._inject_z3()
    assert used == host_z3
    assert "VERILATOR_SOLVER" not in os.environ, "host z3 must not be pinned"


def test_inject_z3_is_a_noop_without_any_z3(entry, monkeypatch, tmp_path):
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(entry.shutil, "which", lambda name: None)
    assert entry._inject_z3() is None


def test_doctor_reports_a_bundled_z3(entry, monkeypatch, tmp_path):
    app = tmp_path / "app"
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app))
    _touch_z3(str(app / "tools" / "z3.exe"))
    assert "z3 SMT solver (bundled)" in entry._doctor_report()


def test_startup_failure_is_reported_instead_of_being_silent(
    entry, monkeypatch, tmp_path
):
    """A windowed (console-less) build must not die without a trace.

    Double-clicking the exe used to end the process silently whenever the
    boot chain raised: the user only saw "nothing happens". Now the failure
    is written next to the binary and surfaced through a message box.
    """
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    (tmp_path / "app").mkdir(parents=True, exist_ok=True)

    def boom(*args, **kwargs):
        raise RuntimeError("adapter registry exploded")

    monkeypatch.setattr(entry, "_build_app", boom)

    shown = {}

    class _FakeUser32:
        @staticmethod
        def MessageBoxW(_hwnd, text, caption, flags):  # noqa: N802 - Win32 API
            shown["text"] = text
            shown["caption"] = caption
            shown["flags"] = flags
            return 1

    class _FakeCtypes:
        windll = type("_W", (), {"user32": _FakeUser32})()

    monkeypatch.setitem(sys.modules, "ctypes", _FakeCtypes)

    rc = entry.main(["--no-window"])
    assert rc == 1
    log = tmp_path / "app" / "SystemVerilogStudio-error.log"
    assert log.is_file()
    assert "adapter registry exploded" in log.read_text(encoding="utf-8")
    if os.name == "nt":
        # A windowed build has no console, so the message box is the only way
        # the user learns about it. Off Windows there is no message box and
        # the log file is the whole contract.
        assert "adapter registry exploded" in shown.get("text", "")
        assert shown.get("caption") == "SystemVerilogStudio - startup error"


def test_entrypoint_opens_a_window_even_when_the_native_shell_is_broken(
    entry, monkeypatch, tmp_path
):
    """A missing .NET runtime must degrade to a window, not to a dead exe.

    This is the exact failure that made the shipped binary unopenable: the
    native shell needs pythonnet, a frozen build cannot count on the host
    having the .NET runtime for it, and the old code simply died. The app
    must now fall through to the next window tier and stay alive.
    """
    monkeypatch.setattr(entry, "_app_dir", lambda: str(tmp_path / "app"))
    (tmp_path / "app").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SVSTUDIO_NO_DIALOG", "1")

    import svstudio.webapp as webapp

    # main() marks the process as a desktop app (Exit must end it). Record the
    # previous value so the flag cannot leak into the next test.
    monkeypatch.setitem(webapp.STATE, "exit_on_shutdown", False)

    from svstudio import desktop

    class _FakeProc:
        def poll(self):
            return 0

    def broken_native(*args, **kwargs):
        raise RuntimeError("no .NET runtime")

    monkeypatch.setattr(desktop, "open_native_window", broken_native)
    monkeypatch.setattr(desktop, "launch_app_window", lambda *a, **k: _FakeProc())
    monkeypatch.setattr(desktop, "wait_for_window", lambda proc: None)

    rc = entry.main([])
    assert rc == 0, "the frozen build must not exit with an error"
    log = tmp_path / "app" / "SystemVerilogStudio-error.log"
    assert log.is_file(), "the native failure must be logged for support"
    assert "no .NET runtime" in log.read_text(encoding="utf-8")


# --- non-admin launch: manifest, installer, read-only diagnostics ---------
# A normal user must be able to install and launch the exe without UAC. Both
# the embedded PE manifest and the Inno Setup scripts are part of that contract,
# and diagnostics must survive a read-only app directory / CWD.

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_windows_exe_manifest_requests_as_invoker():
    """The frozen exe must never request elevation (no UAC prompt)."""
    import xml.etree.ElementTree as ET

    with open(os.path.join(_PACKAGING, "studio.spec"), encoding="utf-8") as fh:
        spec = fh.read()
    assert "manifest=" in spec, "Windows EXE must embed an explicit manifest"
    start = spec.index("<?xml")
    end = spec.index("</assembly>") + len("</assembly>")
    root = ET.fromstring(spec[start:end])
    level = next(e for e in root.iter() if e.tag.endswith("requestedExecutionLevel"))
    assert level.get("level") == "asInvoker"
    assert level.get("uiAccess") == "false"
    assert "requireAdministrator" not in spec
    assert "uac_admin=False" in spec
    assert "console=_console" in spec, "the console subsystem contract must stay intact"
    # Windows integration declarations kept from PyInstaller's default manifest
    for marker in ("longPathAware", "supportedOS", "dpiAware", "dpiAwareness"):
        assert marker in spec, f"manifest lost {marker}"


@pytest.mark.parametrize("rel", (
    "dist/SystemVerilogStudio.iss",
    "packaging/pyinstaller/installer/SystemVerilogStudio.iss",
))
def test_inno_installer_uses_per_user_install_without_admin(rel):
    """The installer must not require elevation or write machine-wide state."""
    with open(os.path.join(_ROOT, *rel.split("/")), encoding="utf-8") as fh:
        text = fh.read()
    assert "PrivilegesRequired=lowest" in text
    assert "PrivilegesRequired=admin" not in text
    assert r"DefaultDirName={localappdata}\Programs\{#MyAppName}" in text
    assert "{autopf}" not in text and "{pf}" not in text
    assert "[Registry]" not in text and "HKLM" not in text
    # Per-user shortcuts + uninstall entry are preserved.
    assert "[Icons]" in text and "{uninstallexe}" in text
    assert "{group}" in text and "{autodesktop}" in text


def _block_path_open(monkeypatch, blocked_dir):
    """Make *blocked_dir* behave like a read-only install/CWD location."""
    import builtins

    blocked = os.path.normcase(os.path.abspath(str(blocked_dir)))
    real_open = builtins.open

    def picky_open(file, *args, **kwargs):
        try:
            path = os.fspath(file)
        except TypeError:
            return real_open(file, *args, **kwargs)
        if os.path.isabs(path) and os.path.normcase(os.path.normpath(path)).startswith(blocked):
            raise PermissionError(f"read-only location: {path}")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", picky_open)


def test_fatal_log_falls_back_to_user_dir_when_app_dir_is_read_only(
    entry, monkeypatch, tmp_path
):
    """A Program Files install must still surface the error and its real path."""
    app_dir = tmp_path / "app"
    cfg_dir = tmp_path / "cfg"  # deliberately does not exist yet
    app_dir.mkdir()
    monkeypatch.setattr(entry, "_app_dir", lambda: str(app_dir))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(cfg_dir))
    _block_path_open(monkeypatch, app_dir)

    shown = {}

    class _FakeUser32:
        @staticmethod
        def MessageBoxW(_hwnd, text, caption, flags):  # noqa: N802 - Win32 API
            shown["text"] = text
            shown["caption"] = caption
            return 1

    class _FakeCtypes:
        windll = type("_W", (), {"user32": _FakeUser32})()

    monkeypatch.setitem(sys.modules, "ctypes", _FakeCtypes)

    log_path = entry._report_fatal(RuntimeError("startup exploded"), "startup",
                                   show_dialog=True)
    expected = cfg_dir / "SystemVerilogStudio-error.log"
    assert os.path.normcase(os.path.abspath(log_path)) == os.path.normcase(str(expected))
    assert "startup exploded" in expected.read_text(encoding="utf-8")
    if os.name == "nt":
        assert str(expected) in shown.get("text", ""), \
            "the message box must name the path actually written"


def test_doctor_and_selftest_reports_fall_back_when_cwd_is_read_only(
    entry, monkeypatch, tmp_path, capsys
):
    """--doctor / --selftest must not silently lose their reports."""
    import json

    from svstudio import selftest as selftest_mod

    blocked = tmp_path / "protected"
    blocked.mkdir()
    cfg_dir = tmp_path / "cfg"  # deliberately does not exist yet
    _block_path_open(monkeypatch, blocked)
    monkeypatch.setattr(os, "getcwd", lambda: str(blocked))
    monkeypatch.setattr(entry, "_user_config_dir", lambda: str(cfg_dir))
    monkeypatch.setattr(selftest_mod, "run_selftest",
                        lambda verbose=True: {"summary": {"all_green": True}})

    assert entry.main(["--doctor"]) == 0
    doctor = cfg_dir / "svstudio-doctor.txt"
    assert doctor.is_file()
    assert "web UI assets" in doctor.read_text(encoding="utf-8")
    assert str(doctor) in capsys.readouterr().out

    assert entry.main(["--selftest-json"]) == 0
    selftest = cfg_dir / "svstudio-selftest.json"
    assert selftest.is_file()
    assert json.loads(selftest.read_text(encoding="utf-8"))["summary"]["all_green"] is True
