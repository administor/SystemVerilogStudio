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
"""Desktop entry-point consistency: the frozen Studio must boot through the
single ``StudioApp`` composition root and share its exact ``SVStudio`` with
the HTTP backend (same spine as CLI / LSP). This is the contract that makes
``studio_main.main`` route through ``StudioApp`` — proven here without the exe.
"""
import threading

import svstudio.webapp as _webapp
from svstudio.app import StudioApp


def _free_port():
    import socket

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_desktop_boot_shares_studioapp_suite():
    import svstudio.webapp as w

    # Reset any leaked global suite so we measure the post-boot state only.
    w._SUITE = None
    try:
        app = (
            StudioApp()
            .configure()
            .register_adapters()
            .init_sync()
        )
        server = app.start_server(host="127.0.0.1", port=_free_port())
        # shutdown() waits for serve_forever to finish, so the server has to
        # actually be serving - otherwise the wait never ends.
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            # The HTTP backend must serve the very same suite instance the
            # composition root built -> single source of truth for tool
            # resolution across every delivery surface.
            assert w._SUITE is app._suite
            assert app._suite is not None
            from http.server import ThreadingHTTPServer

            assert isinstance(server, ThreadingHTTPServer)
        finally:
            server.shutdown()
    finally:
        _webapp._SUITE = None
