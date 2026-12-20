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
"""Configuration for the svstudio cloud (P0 base).

All settings are read from ``SV_CLOUD_*`` environment variables and an
optional ``.env`` file.  The single source of truth is
:func:`svstudio.cloud.config.get_settings`.

Local (``cloud_env=local``) defaults are chosen so that **zero external
services** are required: a filesystem object store, a SQLite metadata DB, an
in-process event bus and a pass-through auth provider.
"""

from __future__ import annotations

import tempfile
from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

# Default on-disk root for the local object store (relative to CWD). Tests
# always pass an explicit, isolated root so this default is only a dev fallback.
DEFAULT_LOCAL_ROOT = ".svcloud_store"


class Settings(BaseSettings):
    """Runtime configuration, populated from ``SV_CLOUD_*`` env vars / ``.env``."""

    model_config = SettingsConfigDict(
        env_prefix="SV_CLOUD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- deployment -------------------------------------------------------
    cloud_env: str = "local"            # local | cloud
    log_level: str = "INFO"

    # --- object store -----------------------------------------------------
    object_store_backend: str = "local"  # local | s3
    object_store_local_root: str = DEFAULT_LOCAL_ROOT
    object_store_bucket: str = "svstudio"
    object_store_s3_endpoint: Optional[str] = None
    object_store_s3_region: str = "us-east-1"
    object_store_s3_access_key: Optional[str] = None
    object_store_s3_secret_key: Optional[str] = None

    # --- metadata db ------------------------------------------------------
    metadata_db_url: str = "sqlite+aiosqlite:///./.svcloud_meta.db"

    # --- event bus --------------------------------------------------------
    event_bus_backend: str = "memory"   # memory | redis | kafka
    event_bus_redis_url: str = "redis://127.0.0.1:6379/0"
    event_bus_kafka_brokers: str = "127.0.0.1:9092"
    event_bus_kafka_topic: str = "svstudio.refactor"

    # --- core rpc ---------------------------------------------------------
    core_rpc_mode: str = "local"        # local | http
    core_worker_url: str = "http://127.0.0.1:8001"  # base url of a remote core worker

    # --- auth -------------------------------------------------------------
    auth_mode: str = "none"             # none | jwt
    auth_jwt_secret: str = "svstudio-dev-secret"
    auth_jwt_algorithm: str = "HS256"

    @property
    def is_local(self) -> bool:
        return self.cloud_env == "local"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide :class:`Settings` (cached)."""
    return Settings()


# Keep a reference so ``tempfile`` is visibly used (future tuning of defaults).
_ = tempfile.gettempdir
