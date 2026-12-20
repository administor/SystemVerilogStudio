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
"""Tests for the async metadata DB (SQLite default; Postgres factory)."""

import asyncio
import os
import tempfile

from svstudio.cloud.config import Settings
from svstudio.cloud.db.metadata import (
    PostgresMetadataDB,
    SqliteMetadataDB,
    create_metadata_db,
)


def _run(coro):
    return asyncio.run(coro)


def test_sqlite_metadata_crud():
    dbfile = os.path.join(tempfile.mkdtemp(prefix="svmeta_"), "meta.db")
    url = f"sqlite+aiosqlite:///{dbfile}"
    db = SqliteMetadataDB(url)

    async def run():
        await db.init()
        row = await db.create_project("proj", "alice")
        assert row.id
        assert row.owner == "alice"

        got = await db.get_project(row.id)
        assert got is not None and got.name == "proj"

        rows = await db.list_projects()
        assert any(r.id == row.id for r in rows)

        sid = await db.save_edit_session(
            row.id, "alice", [{"file": "a.sv", "old": "x", "new": "y"}]
        )
        assert isinstance(sid, int)

        missing = await db.get_project("does-not-exist")
        assert missing is None

    _run(run())


def test_factory_sqlite():
    db = create_metadata_db(
        Settings(metadata_db_url="sqlite+aiosqlite:///./_x_meta.db")
    )
    assert isinstance(db, SqliteMetadataDB)


def test_factory_postgres():
    db = create_metadata_db(
        Settings(metadata_db_url="postgresql+asyncpg://u:p@localhost/db")
    )
    assert isinstance(db, PostgresMetadataDB)
