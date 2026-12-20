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
"""Entry point for ``SystemVerilogStudio-cloud-serve``.

Starts a single-process P0 deployment: the API gateway (which already mounts
the in-process Refactoring Core at ``/core``) served by uvicorn.  With
``SV_CLOUD_CORE_RPC_MODE=http`` the gateway would talk to a *remote* core
worker, but the local mount is still present for development.

Default behaviour requires **no external services** (LocalObjectStore +
SQLite + InMemoryEventBus + NoneAuthProvider).
"""

from __future__ import annotations

import argparse

from .config import get_settings
from .gateway.api import create_gateway_app


def run_server(host: str = "127.0.0.1", port: int = 8000, log_level: str | None = None) -> None:
    """Build the gateway app and serve it with uvicorn."""
    import uvicorn

    settings = get_settings()
    app = create_gateway_app(settings)
    effective_level = (log_level or settings.log_level).lower()
    uvicorn.run(app, host=host, port=port, log_level=effective_level)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="SystemVerilogStudio-cloud-serve",
        description="Start the SystemVerilogStudio-cloud-serve P0 gateway server.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind host")
    parser.add_argument("--port", type=int, default=8000, help="bind port")
    parser.add_argument("--log-level", default=None, help="uvicorn log level")
    args = parser.parse_args(argv)
    run_server(host=args.host, port=args.port, log_level=args.log_level)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
