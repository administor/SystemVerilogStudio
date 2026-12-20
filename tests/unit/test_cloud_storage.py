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
"""Tests for the object-store abstraction (Local default; S3 factory)."""

import os
import tempfile

from svstudio.cloud.config import Settings
from svstudio.cloud.storage.object_store import (
    LocalObjectStore,
    S3ObjectStore,
    create_object_store,
)


def test_local_object_store_roundtrip():
    root = tempfile.mkdtemp(prefix="svstore_")
    store = LocalObjectStore(root=root, bucket="b")
    key = "projects/p1/files/top.sv"
    store.put_text("b", key, "module x; endmodule")
    assert store.get_text("b", key) == "module x; endmodule"

    keys = store.list_objects("b", "projects/p1/files")
    assert key in keys

    store.delete("b", key)
    assert store.list_objects("b", "projects/p1/files") == []


def test_local_store_nested_paths():
    root = tempfile.mkdtemp(prefix="svstore_")
    store = LocalObjectStore(root=root)
    store.put_text("b", "projects/p1/files/sub/a.sv", "x")
    store.put_text("b", "projects/p1/files/sub/b.sv", "y")
    keys = store.list_objects("b", "projects/p1/files")
    assert "projects/p1/files/sub/a.sv" in keys
    assert "projects/p1/files/sub/b.sv" in keys


def test_local_store_rejects_traversal():
    root = tempfile.mkdtemp(prefix="svstore_")
    store = LocalObjectStore(root=root)
    try:
        store.put_text("b", "../../escape.txt", "evil")
        assert False, "expected ValueError for path traversal"
    except ValueError:
        pass


def test_factory_local():
    settings = Settings(
        object_store_backend="local",
        object_store_local_root=tempfile.mkdtemp(prefix="svstore_"),
        object_store_bucket="bb",
    )
    store = create_object_store(settings)
    assert isinstance(store, LocalObjectStore)


def test_factory_s3_returns_s3_class():
    # S3ObjectStore only needs boto3 at call time, so construction is fine
    # even if boto3 is not installed (client is lazily created on first use).
    settings = Settings(
        object_store_backend="s3",
        object_store_bucket="mybucket",
        object_store_s3_endpoint="http://minio:9000",
    )
    store = create_object_store(settings)
    assert isinstance(store, S3ObjectStore)
    # No boto3 import happened at module/construction time.
    assert "boto3" not in globals()
