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
"""Native desktop launcher for the standalone SystemVerilogStudio.

This is a *thin* shell: it takes a running ``ThreadingHTTPServer`` (built by
``StudioApp.start_server``) and opens it in the best window the machine can
offer. There are three tiers, tried in this order:

1. **native** - a real ``pywebview`` window (no browser at all). This needs
   pythonnet, i.e. a .NET runtime on the host.
2. **app** - a chromeless Chromium *app window* (``msedge --app=URL``): a real
   OS window without an address bar, so the IDE still looks and behaves like a
   desktop app. It needs nothing but Windows.
3. **browser** - the system's default browser.

Tier 2 exists because of a concrete failure: a frozen one-file build cannot
count on the host having the .NET runtime that pythonnet needs, and when it is
missing the native window dies with it - the classic "double-click, nothing
happens". The app window keeps the frozen build usable everywhere.

The orchestration (adapter registration, extension loading, sync, project
loading) lives in :class:`svstudio.app.StudioApp`; ``cli.cmd_gui`` builds the
server and hands it here.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer
from typing import Optional

#: Window tiers, best first.
WINDOW_NATIVE = "native"
WINDOW_APP = "app"
WINDOW_BROWSER = "browser"

# Only same-origin pages of our own local server may be opened in a detached
# window. The js_api surface is reachable from frontend JS, so never let it
# become a generic "open arbitrary URL" primitive.
_SAME_ORIGIN_PREFIXES = ("http://127.0.0.1:", "http://localhost:")


class StudioApi:
    """js_api object exposed to the frontend inside the pywebview shell.

    Offers native desktop capabilities that MUST run in the .NET/WinForms
    context. ``pick_folder`` shows the Windows folder picker.

    Why not ``webview.windows[0].create_file_dialog``? That path (pywebview
    platforms/winforms.py ``create_file_dialog``) accesses the form's
    ``parent.Handle`` from the calling thread. When invoked from a worker
    thread (which is how every HTTP handler *and* every js_api method runs in
    pywebview), that raises a cross-thread exception that is silently swallowed,
    so it always returns ``None`` and the UI falls back to a manual path prompt.
    ``FolderBrowserDialog`` shown *without* an owner is cross-thread safe, so we
    use it directly via pythonnet (clr), which pywebview already loads.

    Detached panes use the same object: ``open_pane_window`` creates a REAL,
    independent OS window (``webview.create_window``) and
    ``close_pane_window`` destroys it when the pane is docked back.  See
    ``docs/INTERFACES.md`` §12.4.
    """

    def __init__(self):
        self._pane_windows: dict[str, object] = {}
        self._pane_lock = threading.Lock()
        self._maximized = False
        self._pane_maximized: dict[str, bool] = {}

    # --- window caption buttons (frameless titlebar, VS Code-style) -------
    def window_minimize(self):
        try:
            import webview  # type: ignore

            webview.windows[0].minimize()
            return True
        except Exception:
            return False

    def window_toggle_maximize(self):
        try:
            import webview  # type: ignore

            window = webview.windows[0]
            if self._maximized:
                window.restore()
                self._maximized = False
            else:
                window.maximize()
                self._maximized = True
            return True
        except Exception:
            return False

    def window_close(self):
        try:
            import webview  # type: ignore

            webview.windows[0].destroy()
            return True
        except Exception:
            return False

    def pick_folder(self):
        try:
            import clr  # pythonnet, loaded by pywebview on Windows
            clr.AddReference("System.Windows.Forms")
            import System.Windows.Forms as WinForms

            dlg = WinForms.FolderBrowserDialog()
            dlg.Description = "选择项目根目录 (SystemVerilog Studio)"
            dlg.ShowNewStyle = True
            dlg.UseDescriptionForTitle = True
            if dlg.ShowDialog() == WinForms.DialogResult.OK:
                return dlg.SelectedPath
        except Exception:
            # Any failure (e.g. non-Windows, clr missing) -> caller falls back
            # to the HTTP endpoint / manual prompt.
            return None
        return None

    def open_pane_window(self, pane, url, title, width=1100, height=720):
        """Open a detached pane in a genuinely separate native window.

        pywebview's EdgeChromium backend rewrites ``window.open`` into a
        navigation *inside the same window*, so the frontend cannot create a
        separate window on its own. ``webview.create_window`` called from a
        js_api worker thread (i.e. NOT MainThread) after ``webview.start()``
        is explicitly supported: pywebview immediately calls
        ``guilib.create_window``; the WinForms backend marshals it onto the UI
        thread with ``Invoke``. No in-page DOM overlay is used.

        The pane window is frameless like the main window: its flat VS
        Code-style title bar (min/max/close + drag region) lives in
        popout.html. ``js_api=self`` exposes the pane_window_* helpers (and
        pick dialogs) to that page.

        Returns ``True`` on success so the frontend can report a real failure
        instead of silently degrading to a fake floating div.
        """
        try:
            import webview  # type: ignore

            pane, url, title = str(pane), str(url), str(title)
            if not pane or not url.startswith(_SAME_ORIGIN_PREFIXES):
                return False
            with self._pane_lock:
                previous = self._pane_windows.pop(pane, None)
            if previous is not None:
                try:
                    previous.destroy()
                except Exception:
                    pass
            window = webview.create_window(
                f"{title} — SystemVerilogStudio", url,
                width=int(width), height=int(height),
                min_size=(560, 360), text_select=True,
                js_api=self, frameless=True, easy_drag=False,
            )
            with self._pane_lock:
                self._pane_windows[pane] = window
                self._pane_maximized[pane] = False
            return True
        except Exception:
            return False

    # --- detached-pane caption buttons (frameless pane windows) ----------
    # The pane page calls these with the pane id so we can target the right
    # window (window.pywebview inside the child resolves to this same object).
    def pane_window_minimize(self, pane):
        try:
            with self._pane_lock:
                window = self._pane_windows.get(str(pane))
            if window is None:
                return False
            window.minimize()
            return True
        except Exception:
            return False

    def pane_window_toggle_maximize(self, pane):
        try:
            key = str(pane)
            with self._pane_lock:
                window = self._pane_windows.get(key)
                maximized = self._pane_maximized.get(key, False)
            if window is None:
                return False
            if maximized:
                window.restore()
                now = False
            else:
                window.maximize()
                now = True
            with self._pane_lock:
                self._pane_maximized[key] = now
            return True
        except Exception:
            return False

    def pane_window_close(self, pane):
        """Close a detached pane window from its own caption button.

        ``window.close()`` inside a pywebview/WebView2 page does not destroy
        the native form, so the popout page calls this js_api method directly
        before notifying the main window to dock the pane back.
        """
        return self.close_pane_window(pane)

    def pick_project_file(self):
        """Native open dialog filtered on *.svstudio project files.

        Same cross-thread reasoning as ``pick_folder``: an owner-less
        ``OpenFileDialog`` is safe to call from a js_api worker thread.
        Returns the absolute path or None (cancelled / no native shell).
        """
        try:
            import clr  # pythonnet, loaded by pywebview on Windows
            clr.AddReference("System.Windows.Forms")
            import System.Windows.Forms as WinForms

            dlg = WinForms.OpenFileDialog()
            dlg.Title = "打开项目 (SystemVerilogStudio .svstudio)"
            dlg.Filter = "SVStudio 项目 (*.svstudio)|*.svstudio|所有文件 (*.*)|*."
            if dlg.ShowDialog() == WinForms.DialogResult.OK:
                return dlg.FileName
        except Exception:
            return None
        return None

    def close_pane_window(self, pane):
        """Destroy the detached native window when its pane is docked back."""
        try:
            with self._pane_lock:
                window = self._pane_windows.pop(str(pane), None)
                self._pane_maximized.pop(str(pane), None)
            if window is None:
                return False
            window.destroy()
            return True
        except Exception:
            return False


def chromium_executable() -> str:
    """Path of a Chromium browser that can host a chromeless app window.

    Edge first (it ships with Windows 10/11), then Chrome. An empty string
    means this machine has neither.
    """
    for var, parts in (
        ("ProgramFiles(x86)", ("Microsoft", "Edge", "Application", "msedge.exe")),
        ("ProgramFiles", ("Microsoft", "Edge", "Application", "msedge.exe")),
        ("LocalAppData", ("Microsoft", "Edge", "Application", "msedge.exe")),
        ("ProgramFiles(x86)", ("Google", "Chrome", "Application", "chrome.exe")),
        ("ProgramFiles", ("Google", "Chrome", "Application", "chrome.exe")),
        ("LocalAppData", ("Google", "Chrome", "Application", "chrome.exe")),
    ):
        base = os.environ.get(var)
        if not base:
            continue
        # Join component by component: a single "a\\b" string is a valid path
        # on Windows but one filename with backslashes on POSIX.
        cand = os.path.join(base, *parts)
        if os.path.isfile(cand):
            return cand
    return ""


def app_profile_dir() -> str:
    """Per-user profile directory for the app window.

    A *dedicated* profile keeps our window in a browser process of its own.
    That matters twice: the window is independent of whatever the user has
    open in their normal browser, and we can notice when the window is closed
    and quit instead of leaving a headless server behind.
    """
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "SVStudio", "app-window-profile")


def launch_app_window(
    url: str,
    *,
    width: int = 1440,
    height: int = 880,
    profile_dir: str = "",
    settle: float = 1.5,
) -> Optional[subprocess.Popen]:
    """Open *url* in a chromeless Chromium app window.

    Returns the browser process (so the caller can wait for the window to be
    closed), or ``None`` when no browser could host it. A browser that dies
    within *settle* seconds never showed a window, so that counts as failure
    and the caller falls back to the default browser.
    """
    exe = chromium_executable()
    if not exe:
        return None
    cmd = [
        exe,
        f"--app={url}",
        f"--window-size={int(width)},{int(height)}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--disable-background-mode",
    ]
    if profile_dir:
        cmd.append(f"--user-data-dir={profile_dir}")
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except OSError:
        return None
    deadline = time.time() + settle
    while time.time() < deadline:
        if proc.poll() is not None:
            return None
        time.sleep(0.1)
    return proc


def open_native_window(
    url: str,
    *,
    title: str = "SystemVerilogStudio",
    width: int = 1440,
    height: int = 880,
) -> bool:
    """Open a real native window through pywebview.

    Raises whatever the shell raises (a missing .NET runtime, for instance) so
    the caller can log it and fall back to another tier.
    """
    import webview  # type: ignore

    # Frameless + in-page caption buttons = a VS Code-style custom titlebar:
    # min/max/close live in the web menubar row instead of an OS strip ABOVE
    # the GUI. The #menubar element carries the `pywebview-drag-region` class,
    # so the window is moved by dragging the menu bar; caption buttons call
    # StudioApi.window_* via the js_api bridge.
    webview.create_window(
        title, url, width=width, height=height, min_size=(1024, 720),
        js_api=StudioApi(), frameless=True, easy_drag=False,
    )
    webview.start()
    return True


def open_window(
    url: str,
    *,
    title: str = "SystemVerilogStudio",
    width: int = 1440,
    height: int = 880,
    profile_dir: str = "",
    prefer_native: bool = True,
) -> tuple[str, Optional[BaseException], Optional[subprocess.Popen]]:
    """Open *url* in the best window this machine can offer.

    Returns ``(mode, native_error, browser_proc)`` where *mode* is one of
    :data:`WINDOW_NATIVE`, :data:`WINDOW_APP`, :data:`WINDOW_BROWSER`;
    *native_error* carries the native-window failure when we degraded (for
    diagnostics), and *browser_proc* is the app-window process, if any.
    """
    native_error: Optional[BaseException] = None
    if prefer_native:
        try:
            if open_native_window(url, title=title, width=width, height=height):
                return WINDOW_NATIVE, None, None
        except Exception as exc:  # no .NET runtime, no pywebview, ...
            native_error = exc
    try:
        proc = launch_app_window(url, width=width, height=height,
                                 profile_dir=profile_dir)
    except Exception:
        proc = None
    if proc is not None:
        return WINDOW_APP, native_error, proc
    try:
        webbrowser.open(url)
    except Exception:
        pass
    return WINDOW_BROWSER, native_error, None


def wait_for_window(proc: Optional[subprocess.Popen]) -> None:
    """Block until the app window is closed (or until Ctrl+C)."""
    if proc is None:
        while True:
            time.sleep(0.5)
    while proc.poll() is None:
        time.sleep(0.5)


def launch(
    server: ThreadingHTTPServer | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    title: str = "SystemVerilogStudio",
    width: int = 1440,
    height: int = 880,
) -> None:
    """Open ``server`` in a window and serve until the window is closed.

    If ``server`` is None, one is created from ``host``/``port`` for backward
    compatibility with any legacy callers.
    """
    if server is None:
        from .webapp import run_webapp

        server = run_webapp(host, port, open_browser=False)
    else:
        # Trust the socket the server is ACTUALLY bound to over the defaults:
        # callers hand us a server built with their own --port, and pointing
        # the window at the default port would open a dead URL.
        try:
            bound_host, bound_port = server.server_address[:2]
            host = "127.0.0.1" if bound_host in ("", "0.0.0.0", "::") else str(bound_host)
            port = int(bound_port)
        except Exception:  # pragma: no cover - exotic server objects
            pass

    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    url = f"http://{host}:{port}/"
    mode, native_error, proc = open_window(
        url, title=title, width=width, height=height,
        profile_dir=app_profile_dir(),
    )
    if native_error is not None:
        print(f"[info] native window unavailable ({native_error}); using {mode} window.")
    if mode == WINDOW_NATIVE:
        # The shell returned, which means its window was closed.
        server.shutdown()
        return
    if mode == WINDOW_BROWSER:
        print(f"SystemVerilogStudio 已在浏览器打开：{url}  (Ctrl+C 退出)")
    try:
        if proc is not None:
            wait_for_window(proc)
        else:
            while True:
                t.join(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
