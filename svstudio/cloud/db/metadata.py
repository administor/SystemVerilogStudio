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
"""Async metadata database abstraction (data plane).

A single SQLAlchemy 2.0 *async* core is shared by both implementations, so
the schema lives in exactly one place and only the dialect/driver differs:

* :class:`SqliteMetadataDB` — ``sqlite+aiosqlite://`` (P0 local default).
* :class:`PostgresMetadataDB` — ``postgresql+asyncpg://`` (cloud).

``asyncpg`` is imported lazily by SQLAlchemy only when a Postgres URL is used,
so a local SQLite run never imports it.

Tables
------
* ``projects(id, name, owner, created_at)``
* ``edit_sessions(id, pid, user, edits_json, created_at)``

Events are intentionally **not** stored here — they travel through the
:class:`~svstudio.cloud.bus.event_bus.EventBus` (event-sourcing ready, P2).
"""

from __future__ import annotations

import datetime as _dt
import json
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol, runtime_checkable

from sqlalchemy import DateTime, Integer, String, Text, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, mapped_column

from ..config import Settings


def _utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


@dataclass
class ProjectRow:
    id: str
    name: str
    owner: str
    created_at: str


@dataclass
class EditSessionRow:
    id: int
    pid: str
    user: str
    edits: List[dict]
    created_at: str


class Base(DeclarativeBase):
    """Declarative base shared by both backends (single schema)."""


class ProjectModel(Base):
    __tablename__ = "projects"

    id = mapped_column(String, primary_key=True)
    name = mapped_column(String, nullable=False)
    owner = mapped_column(String, nullable=False, default="anonymous")
    created_at = mapped_column(DateTime, nullable=False)


class EditSessionModel(Base):
    __tablename__ = "edit_sessions"

    id = mapped_column(Integer, primary_key=True, autoincrement=True)
    pid = mapped_column(String, nullable=False, index=True)
    user = mapped_column(String, nullable=False, default="anonymous")
    edits_json = mapped_column(Text, nullable=False, default="[]")
    created_at = mapped_column(DateTime, nullable=False)


@runtime_checkable
class MetadataDB(Protocol):
    """Async metadata store for projects and edit sessions."""

    async def create_project(self, name: str, owner: str) -> ProjectRow: ...

    async def get_project(self, pid: str) -> Optional[ProjectRow]: ...

    async def list_projects(self) -> List[ProjectRow]: ...

    async def save_edit_session(self, pid: str, user: str, edits: List[dict]) -> int: ...

    async def init(self) -> None:
        """Create tables if missing (idempotent)."""


class _AsyncMetadataDB:
    """Common async implementation shared by both backends.

    The async engine (and therefore the dialect driver — ``aiosqlite`` /
    ``asyncpg``) is created **lazily** on first use, so merely constructing a
    :class:`PostgresMetadataDB` in a local run never imports ``asyncpg``.
    """

    def __init__(self, url: str):
        self._url = url
        self._engine = None
        self._sessionmaker = None

    def _ensure(self) -> None:
        if self._engine is None:
            # create_async_engine imports the dialect driver (aiosqlite /
            # asyncpg) only here, at first use — never at module import.
            self._engine = create_async_engine(self._url)
            self._sessionmaker = async_sessionmaker(self._engine, expire_on_commit=False)

    async def init(self) -> None:
        self._ensure()
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def create_project(self, name: str, owner: str) -> ProjectRow:
        self._ensure()
        pid = uuid.uuid4().hex
        now = _utcnow()
        async with self._sessionmaker() as session:
            session.add(
                ProjectModel(id=pid, name=name, owner=owner, created_at=now)
            )
            await session.commit()
        return ProjectRow(id=pid, name=name, owner=owner, created_at=now.isoformat())

    async def get_project(self, pid: str) -> Optional[ProjectRow]:
        self._ensure()
        async with self._sessionmaker() as session:
            res = await session.execute(
                select(ProjectModel).where(ProjectModel.id == pid)
            )
            m = res.scalar_one_or_none()
            if m is None:
                return None
            return ProjectRow(
                id=m.id, name=m.name, owner=m.owner, created_at=m.created_at.isoformat()
            )

    async def list_projects(self) -> List[ProjectRow]:
        self._ensure()
        async with self._sessionmaker() as session:
            res = await session.execute(select(ProjectModel))
            return [
                ProjectRow(
                    id=m.id,
                    name=m.name,
                    owner=m.owner,
                    created_at=m.created_at.isoformat(),
                )
                for m in res.scalars().all()
            ]

    async def save_edit_session(self, pid: str, user: str, edits: List[dict]) -> int:
        self._ensure()
        now = _utcnow()
        async with self._sessionmaker() as session:
            obj = EditSessionModel(
                pid=pid,
                user=user,
                edits_json=json.dumps(edits, ensure_ascii=False),
                created_at=now,
            )
            session.add(obj)
            await session.commit()
            await session.refresh(obj)
            return obj.id


class SqliteMetadataDB(_AsyncMetadataDB):
    """SQLite metadata DB (``sqlite+aiosqlite://``)."""


class PostgresMetadataDB(_AsyncMetadataDB):
    """PostgreSQL metadata DB (``postgresql+asyncpg://``)."""


def create_metadata_db(settings: Settings) -> MetadataDB:
    """Factory: pick an implementation from :class:`Settings`."""
    url = settings.metadata_db_url
    if url.startswith("postgresql"):
        return PostgresMetadataDB(url)
    return SqliteMetadataDB(url)


__all__ = [
    "MetadataDB",
    "ProjectRow",
    "EditSessionRow",
    "SqliteMetadataDB",
    "PostgresMetadataDB",
    "create_metadata_db",
]
