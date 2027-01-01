# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for SV Refactor Studio -> a single native binary.

Build (from the project root)::

    # Windows  -> packaging/pyinstaller/out/SystemVerilogStudio.exe
    python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm --distpath packaging/pyinstaller/out

    # macOS    -> packaging/pyinstaller/out/SystemVerilogStudio.app  (needs a macOS build host + pyobjc)
    # Linux    -> packaging/pyinstaller/out/SystemVerilogStudio      (needs python3-gi / WebKit2GTK)

    # (build_studio.ps1 / build_studio.sh already pass --distpath for you)

The correct pywebview platform backend is selected automatically from
``sys.platform``; the same spec therefore builds on all three operating
systems on a matching build host. PyInstaller does NOT support
cross-compilation, so build each target binary on that OS.
"""

import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.getcwd())

datas = []
binaries = []
hiddenimports = []

# --- bundle the svstudio package incl. web/ (Monaco + vis-network) ---
datas += [(os.path.join(ROOT, "svstudio", "web"), os.path.join("svstudio", "web"))]

# --- adapters tool config (tools.toml: resolved binary paths for StudioApp)
# and extension metadata (manifest.json). Without these, the frozen exe drops
# the tools.toml adapter resolution and first/third-party extension manifest. ---
datas += [(os.path.join(ROOT, "svstudio", "adapters", "*.toml"),
           os.path.join("svstudio", "adapters"))]
datas += [(os.path.join(ROOT, "svstudio", "extensions"),
           os.path.join("svstudio", "extensions"))]

# --- bundle the external EDA tools (Verilator/GTKWave) as subprocess binaries.
# These are invoked ONLY as independent subprocesses (ROADMAP 6.3), so shipping
# prebuilt binaries here is license-safe. Populate tools/<platform>/ at
# packaging / CI time via `svstudio install-tools`.
_tools_dir = os.path.join(ROOT, "svstudio", "tools")
if os.path.isdir(_tools_dir):
    datas += [(_tools_dir, os.path.join("svstudio", "tools"))]

# --- vendored Accellera UVM libraries (Apache-2.0, freely redistributable).
# Without these the standalone binary can only run UVM on a machine that
# already has a UVM install; shipping them (~8 MB) is what makes
# `import uvm_pkg::*` resolve out of the box. svstudio.resources normalises
# every flavour under svstudio/vendor/uvm/<name>/src/uvm_pkg.sv and
# StudioApp._adapter_cfg falls back to them when the configured
# [uvm].home is absent. A real user-supplied library still wins.
_uvm_sources = {
    # <bundle name>: <path in the source tree>
    "uvm-1.1d": os.path.join(ROOT, "svstudio", "vendor", "uvm", "uvm-1.1d"),
    "uvm-1.2": os.path.join(ROOT, "svstudio", "vendor", "uvm", "uvm-1.2"),
    # Verilator-elaborable patched 1.2 (uvm_compat/PATCHES.md). Clean upstream
    # 1.2 does not elaborate on Verilator, so this is the default flavour.
    "uvm_compat": os.path.join(ROOT, "svstudio", "selftest", "fixtures",
                               "uart_uvm", "uvm_compat"),
}
for _name, _src in _uvm_sources.items():
    if os.path.isfile(os.path.join(_src, "src", "uvm_pkg.sv")):
        datas += [(_src, os.path.join("svstudio", "vendor", "uvm", _name))]

# --- vendored z3 SMT solver (MIT, redistributable) for Verilator UVM.
# Verilator shells out to `z3 --in` for `randomize()` with constraints; without
# it, UVM testbenches hang silently on the first randomize(). Shipping z3 makes
# constrained-random UVM work out of the box. It is resolved at runtime by
# studio_main._discover_z3 / _inject_z3 (see studio_main.py).
_z3_src = os.path.join(ROOT, "svstudio", "vendor", "z3", "z3.exe")
if os.path.isfile(_z3_src):
    datas += [(_z3_src, os.path.join("svstudio", "vendor", "z3"))]
# Cygwin Verilator needs the `z3` wrapper (unbuffered stdout + CR stripping)
# next to z3.exe; ship it too.
_z3_wrapper = os.path.join(ROOT, "svstudio", "vendor", "z3", "z3")
if os.path.isfile(_z3_wrapper):
    datas += [(_z3_wrapper, os.path.join("svstudio", "vendor", "z3"))]

# --- self-test fixtures (so the frozen binary can run --selftest) ---------
# Only the five small files the acceptance chain needs are bundled as real
# files: ``verilator_emu.py`` is executed as a *script*, and the .sv fixtures
# are read from disk, so PYZ module collection alone is not enough. The large
# UVM fixture trees are deliberately left out of the single-file binary.
_selftest_src = os.path.join(ROOT, "svstudio", "selftest")
for _rel in (
    "verilator_emu.py",
    os.path.join("fixtures", "free_run_countr.sv"),
    os.path.join("fixtures", "free_run_countr_tb.sv"),
    os.path.join("fixtures", "regress.list"),
    os.path.join("fixtures", "hello_rt.sv"),
):
    _src = os.path.join(_selftest_src, _rel)
    if os.path.isfile(_src):
        datas += [(_src, os.path.join("svstudio", "selftest",
                                      os.path.dirname(_rel)))]

# The standalone IDE freezes the *desktop runtime* (engine / core / adapters /
# extensions / sync / ports / webapp / kernel / ...). The cloud gateway
# (``svstudio.cloud`` -> fastapi / uvicorn / pydantic stack) is a SEPARATE
# deployment unit, served by ``svstudio cloud-serve`` in a normal Python env.
# It must NOT be frozen into the desktop binary: that would bloat the exe and
# pull a web-server stack the IDE never runs. The IDE stays cloud-READY via the
# WebSocketCollaborationSession seam in svstudio.ports (which IS bundled) —
# it only needs a cloud SyncTransport/EventBus injected at runtime.
_sv_submodules = collect_submodules("svstudio")
_sv_submodules = [m for m in _sv_submodules if not m.startswith("svstudio.cloud")]
hiddenimports += _sv_submodules

# --- tree-sitter grammar (compiled _binding + queries/) ---
for pkg in ("tree_sitter_systemverilog", "tree_sitter"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# --- pywebview native-window runtime (platform-specific backend) ---
d, b, h = collect_all("webview")
datas += d
binaries += b
hiddenimports += h

plat = sys.platform
if plat.startswith("win"):
    hiddenimports += ["webview.platforms.edgechromium",
                      "webview.platforms.mshtml",
                      "webview.platforms.winforms",
                      "clr"]
elif plat == "darwin":
    hiddenimports += ["webview.platforms.cocoa"]
elif plat.startswith("linux"):
    hiddenimports += ["webview.platforms.gtk"]

block_cipher = None

a = Analysis(
    [os.path.join(ROOT, "packaging", "pyinstaller", "studio_main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["pytest", "pyslang", "svstudio.cloud"],
    cipher=block_cipher,
    noarchive=False,
)

# PyInstaller analyses the bundled Cygwin-built verilator_includer/z3/tools and
# hoists their Cygwin DLL dependencies (cygwin1.dll, ...) to the _MEIPASS ROOT
# next to the PyInstaller-added DLL directory. Windows then loads *that*
# cygwin1.dll into every Cygwin child process we spawn (Verilator, the compiled
# testbench, ...), making those processes resolve their Cygwin root to the
# temporary _MEI* directory -- `system(make)`, popen() and solver spawns then
# fail with exit status 127. Keep only the copies inside
# svstudio/tools/win/cygwin/ (used purely as a DLL fallback via PATH); drop the
# root-level duplicates so launched Cygwin binaries use the host's Cygwin runtime
# when present (and fall back to PATH when not).
_CYGWIN_ROOT_DUPS = {"cygwin1.dll", "cygiconv-2.dll", "cygintl-8.dll"}
a.binaries = [e for e in a.binaries
              if not (os.path.dirname(e[0]) == ""
                      and os.path.basename(e[0]).lower() in _CYGWIN_ROOT_DUPS)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if plat == "darwin":
    # macOS: build an .app bundle (EXE first, then wrap with BUNDLE).
    from PyInstaller.building.api import BUNDLE

    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="SystemVerilogStudio",
        debug=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    app = BUNDLE(
        exe,
        name="SystemVerilogStudio.app",
        icon=None,
        bundle_identifier="com.workbuddy.svstudio",
        info_plist={
            "NSRequiresAquaSystemAppearance": False,
            "CFBundleDocumentTypes": [
                {"CFBundleTypeExtensions": ["sv", "svh"],
                 "CFBundleTypeName": "SystemVerilog",
                 "CFBundleTypeRole": "Editor"}
            ],
        },
    )
else:
    # Windows / Linux: single executable. On Windows a console subsystem is
    # REQUIRED whenever the app drives Cygwin/MSYS toolchains (Verilator's
    # internal make, the Cygwin-built simulator spawning its z3 solver, ...):
    # a GUI-subsystem (console=False) parent cannot drive great-grandchild
    # Cygwin spawns -- `system(make)` / popen fail with exit status 127.
    # The native window still opens as usual; the console window is the
    # price of the toolchain working in the frozen build.
    _exe_name = os.environ.get("SVSTUDIO_EXE_NAME") or "SystemVerilogStudio"
    _console = (sys.platform.startswith("win")
                or os.environ.get("SVSTUDIO_CONSOLE_SUBSYSTEM") == "1")
    # Explicit asInvoker manifest on Windows: the installer is per-user and
    # diagnostics now fall back to %APPDATA%, so the app never needs to elevate
    # and Windows must never show a UAC prompt on launch. Keep the standard OS
    # compatibility, long-path and DPI awareness declarations.
    _win_manifest = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{e2011457-1546-43c5-a5fe-008deee3d3f0}"/>
      <supportedOS Id="{35138b9a-5d96-4fbd-8e2d-a2440225f93a}"/>
      <supportedOS Id="{4a2f28e3-53b9-4441-ba9c-d69d4a4a6e38}"/>
      <supportedOS Id="{1f676c76-80e1-4239-95bb-83d0f6d0da78}"/>
      <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
    </application>
  </compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
      <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
    </windowsSettings>
  </application>
  <dependency>
    <dependentAssembly>
      <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/>
    </dependentAssembly>
  </dependency>
</assembly>
"""
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name=_exe_name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=_console,
        disable_windowed_traceback=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        manifest=_win_manifest if sys.platform.startswith("win") else None,
        # Application icon (generated by packaging/pyinstaller/make_icon.py;
        # regenerate with .venv/Scripts/python.exe packaging/pyinstaller/make_icon.py
        # after changing the design).
        icon=(os.path.join(ROOT, "packaging", "pyinstaller", "svstudio.ico")
              if sys.platform.startswith("win") else None),
        # Proper VERSIONINFO (product name, vendor, version): Windows shows the
        # real product in Task Manager / properties / UAC dialogs instead of a
        # bare "unknown" exe. SmartScreen reputation itself requires a code
        # signing certificate and cannot be fixed by metadata alone.
        # NOTE: PyInstaller resolves this path against the spec directory.
        version=(os.path.join(ROOT, "packaging", "pyinstaller",
                              "version_info.txt")
                 if sys.platform.startswith("win") else None),
        uac_admin=False,
        uac_uiaccess=False,
    )
