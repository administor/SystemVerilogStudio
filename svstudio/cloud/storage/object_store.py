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
"""Object-store abstraction (data plane).

A *project* in P0 is materialised in the object store as a set of files under
the key ``projects/{pid}/files/{rel_path}``.  The gateway treats the object
store as the working-copy cache (ADR-003 placeholder for a real VCS gateway).

Two implementations:

* :class:`LocalObjectStore` — direct filesystem reads/writes (zero deps,
  the default for ``cloud_env=local``).
* :class:`S3ObjectStore` — ``boto3`` (S3 / MinIO compatible); **boto3 is
  imported lazily** inside the client factory so a local run never touches it.

The interface follows the :class:`ObjectStore` Protocol.  All keys are
normalised with :func:`svstudio.util.norm_path` and guarded against path
traversal.
"""

from __future__ import annotations

import os
from typing import List, Optional, Protocol, runtime_checkable

from svstudio.util import norm_path

from ..config import Settings


@runtime_checkable
class ObjectStore(Protocol):
    """Minimal blob store for project file contents."""

    def put_text(self, bucket: str, key: str, text: str) -> str: ...

    def get_text(self, bucket: str, key: str) -> str: ...

    def list_objects(self, bucket: str, prefix: str) -> List[str]: ...

    def delete(self, bucket: str, key: str) -> None: ...


class LocalObjectStore:
    """Filesystem-backed object store.

    Layout: ``<root>/<bucket>/<key>`` where ``key`` may contain ``/``
    (e.g. ``projects/abc/files/top.sv``).  Listings return keys relative to
    the bucket, using ``/`` separators regardless of OS.
    """

    def __init__(self, root: str, bucket: str = "svstudio"):
        self._root = os.path.abspath(root)
        self._default_bucket = bucket
        os.makedirs(self._root, exist_ok=True)

    # -- internal helpers --------------------------------------------------
    def _resolve(self, bucket: str, key: str) -> str:
        # Normalise, then ensure the resolved path stays inside ``_root``.
        safe_key = norm_path(key).lstrip("/")
        path = os.path.abspath(os.path.join(self._root, bucket, safe_key))
        root = os.path.abspath(self._root)
        if os.path.commonpath([root, path]) != root:
            raise ValueError(f"unsafe object key (path traversal): {key!r}")
        return path

    # -- ObjectStore interface ---------------------------------------------
    def put_text(self, bucket: str, key: str, text: str) -> str:
        path = self._resolve(bucket, key)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return key

    def get_text(self, bucket: str, key: str) -> str:
        path = self._resolve(bucket, key)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"object not found: {bucket}/{key}")
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def list_objects(self, bucket: str, prefix: str) -> List[str]:
        base = os.path.join(self._root, bucket)
        scan = os.path.join(base, prefix) if prefix else base
        if not os.path.isdir(scan):
            return []
        out: List[str] = []
        for dirpath, _dirs, files in os.walk(scan):
            for fn in files:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, base).replace(os.sep, "/")
                out.append(rel)
        return sorted(out)

    def delete(self, bucket: str, key: str) -> None:
        path = self._resolve(bucket, key)
        if os.path.isfile(path):
            os.remove(path)


class S3ObjectStore:
    """boto3-backed object store (S3 / MinIO compatible).

    ``boto3`` is imported lazily inside :meth:`_client` so importing this
    module never requires boto3 to be installed.
    """

    def __init__(
        self,
        bucket: str,
        endpoint: Optional[str] = None,
        region: str = "us-east-1",
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
    ):
        self._bucket = bucket
        self._endpoint = endpoint
        self._region = region
        self._access_key = access_key
        self._secret_key = secret_key
        self._client = None

    def _get_client(self):
        if self._client is None:
            import boto3  # lazy import

            kwargs: dict = {}
            if self._endpoint:
                kwargs["endpoint_url"] = self._endpoint
            if self._access_key:
                kwargs["aws_access_key_id"] = self._access_key
            if self._secret_key:
                kwargs["aws_secret_access_key"] = self._secret_key
            if self._region:
                kwargs["region_name"] = self._region
            self._client = boto3.client("s3", **kwargs)
        return self._client

    def put_text(self, bucket: str, key: str, text: str) -> str:
        self._get_client().put_object(
            Bucket=bucket, Key=key, Body=text.encode("utf-8")
        )
        return key

    def get_text(self, bucket: str, key: str) -> str:
        obj = self._get_client().get_object(Bucket=bucket, Key=key)
        return obj["Body"].read().decode("utf-8")

    def list_objects(self, bucket: str, prefix: str) -> List[str]:
        client = self._get_client()
        keys: List[str] = []
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                keys.append(obj["Key"])
        return sorted(keys)

    def delete(self, bucket: str, key: str) -> None:
        self._get_client().delete_object(Bucket=bucket, Key=key)


def create_object_store(settings: Settings) -> ObjectStore:
    """Factory: pick an implementation from :class:`Settings`."""
    if settings.object_store_backend == "s3":
        return S3ObjectStore(
            bucket=settings.object_store_bucket,
            endpoint=settings.object_store_s3_endpoint,
            region=settings.object_store_s3_region,
            access_key=settings.object_store_s3_access_key,
            secret_key=settings.object_store_s3_secret_key,
        )
    return LocalObjectStore(
        root=settings.object_store_local_root or ".svcloud_store",
        bucket=settings.object_store_bucket,
    )


__all__ = [
    "ObjectStore",
    "LocalObjectStore",
    "S3ObjectStore",
    "create_object_store",
]
