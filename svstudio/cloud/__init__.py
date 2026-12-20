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
"""svstudio cloud — P0 collaboration base.

This package provides the P0 base of the svstudio cloud platform:

* ``config``     — settings read from ``SV_CLOUD_*`` env vars + ``.env``
* ``schemas``    — pydantic request/response models + unified envelope
* ``core``       — :class:`RefactoringCore` (leaf, no cloud deps) + ``RpcClient``
* ``storage``    — object-store abstraction (Local / S3)
* ``db``         — async metadata DB abstraction (SQLite / Postgres)
* ``bus``        — event-bus abstraction (InMemory / Redis / Kafka)
* ``gateway``    — FastAPI API gateway / BFF + auth (None / JWT placeholder)
* ``run``        — ``SystemVerilogStudio-cloud-serve`` entry point

Dependency direction (hard constraint):
``gateway`` -> ``core`` + ``storage`` + ``db`` + ``bus`` + ``auth``;
``core`` MUST NOT import any other ``cloud`` submodule so it stays a
dependency-graph leaf (independently testable, identical on laptop & cloud).
"""

from __future__ import annotations
