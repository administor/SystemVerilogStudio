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
"""Root pytest configuration for the svstudio test suite.

Isolation note — GUI E2E ordering
----------------------------------
``tests/gui`` holds the anthropomorphic, real-browser tests. They are driven
through Playwright's *sync* API, which leaves a *running* ``asyncio`` event
loop bound to the main thread for the lifetime of its session-scoped browser
fixture. Any later test that calls ``asyncio.run()`` (most of the cloud
suite) then dies with::

    RuntimeError: asyncio.run() cannot be called from a running event loop

Playwright owns that loop and clears the marker itself when its browser
fixture tears down, so we must *not* clear it ourselves (doing so breaks
``Browser.close``). The clean fix is ordering: keep the GUI tests at the very
end of the run so the ``asyncio.run()`` suites execute *before* any loop leak
exists. Nothing runs after the GUI suite, and Playwright's teardown handles
its own loop.
"""
import pytest


def pytest_collection_modifyitems(items):
    """Move the GUI (real-browser) tests to the end of the run.

    This prevents Playwright's sync-API event-loop leak from poisoning the
    ``asyncio.run()``-based cloud/unit suites that would otherwise run after
    ``tests/gui`` (pytest collects ``tests/gui`` before ``tests/unit``).
    """
    gui_items = [item for item in items if "tests/gui/" in item.nodeid]
    other_items = [item for item in items if "tests/gui/" not in item.nodeid]
    items[:] = other_items + gui_items
