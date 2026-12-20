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

This is now a *thin* shell: it takes a running ``ThreadingHTTPServer`` (built by
``StudioApp.start_server``) and opens it either in a **pywebview** native window
(preferred -- no browser chrome, feels like a real desktop app) or, if pywebview
is not installed, in the system's default browser.

The orchestration (adapter registration, extension loading, sync, project
loading) lives in :class:`svstudio.app.StudioApp`; ``cli.cmd_gui`` builds the
server and hands it here.
"""

from __future__ import annotations

import threading
import webbrowser
from http.server import ThreadingHTTPServer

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
            )
            with self._pane_lock:
                self._pane_windows[pane] = window
            return True
        except Exception:
            return False

    def close_pane_window(self, pane):
        """Destroy the detached native window when its pane is docked back."""
        try:
            with self._pane_lock:
                window = self._pane_windows.pop(str(pane), None)
            if window is None:
                return False
            window.destroy()
            return True
        except Exception:
            return False


def launch(
    server: ThreadingHTTPServer | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    title: str = "SystemVerilogStudio",
    width: int = 1440,
    height: int = 880,
) -> None:
    """Open ``server`` in a native window (or browser fallback).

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
    try:
        import webview  # type: ignore

        webview.create_window(
            title, url, width=width, height=height, min_size=(1024, 720),
            js_api=StudioApi(),
        )
        webview.start()
    except ImportError:
        webbrowser.open(url)
        print(f"SystemVerilogStudio 已在浏览器打开：{url}  (Ctrl+C 退出)")
        try:
            while True:
                t.join(1)
        except KeyboardInterrupt:
            pass
    finally:
        server.shutdown()
