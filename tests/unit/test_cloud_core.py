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
"""Tests for the RefactoringCore wrapper and its RpcClient transports.

These tests must NOT require any cloud dependency (object store / db / bus):
the core is a dependency-graph leaf and is tested in isolation.
"""

import asyncio

from svstudio.cloud.config import Settings, get_settings
from svstudio.cloud.core.rpc import (
    HttpCoreClient,
    LocalCoreClient,
    create_rpc_client,
)
from svstudio.cloud.core.worker import (
    RefactoringCore,
    create_core_app,
    default_core,
    rename_result_from_dict,
    rename_result_to_dict,
)

# A tiny 2-file project: renaming the ``sub`` module type must propagate to
# ``top`` (cross-file rename).
SUB = "module sub(input clk, output q); assign q=clk; endmodule\n"
TOP = "module top;\n  reg clk;\n  sub u0(.clk(clk));\nendmodule\n"
PROJECT = {"sub.sv": SUB, "top.sv": TOP}


def _core(backend: str = "treesitter") -> RefactoringCore:
    return RefactoringCore(backend=backend)


def test_core_rename_cross_file():
    res = _core().rename(PROJECT, "sub.sv", 0, 7, "sub_new")
    assert res.target is not None
    assert res.target.kind.value == "type"
    assert "sub_new" in res.changed_files["sub.sv"]
    assert "sub_new" in res.changed_files["top.sv"]


def test_core_metrics_graph_recommend():
    core = _core()
    metrics = core.metrics(PROJECT)
    assert metrics["summary"]["files"] == 2
    graph = core.graph(PROJECT)
    assert graph["stats"]["nodes"] >= 2
    rec = core.recommend(PROJECT)
    assert "recommendations" in rec


def test_core_extract_is_pure():
    core = _core()
    res = core.extract(PROJECT, "top.sv", 0, 0, "extracted")
    # pure computation never mutates the input project
    assert PROJECT["top.sv"] == TOP
    assert res.changed_files  # produced new text


def test_local_core_client():
    async def run():
        client = LocalCoreClient(_core())
        return await client.rename(PROJECT, "sub.sv", 0, 7, "sub_new")

    res = asyncio.run(run())
    assert "sub_new" in res.changed_files["top.sv"]


def test_rename_result_roundtrip():
    res = _core().rename(PROJECT, "sub.sv", 0, 7, "sub_new")
    back = rename_result_from_dict(rename_result_to_dict(res))
    assert back.changed_files == res.changed_files
    assert len(back.edits) == len(res.edits)
    if res.target is None:
        assert back.target is None
    else:
        assert back.target.old_name == res.target.old_name


def test_create_rpc_client_factory():
    settings = get_settings()
    client = create_rpc_client(settings)
    assert isinstance(client, LocalCoreClient)


def test_http_core_client_serialization():
    # Spin up the core worker in-process and verify the HTTP endpoint emits a
    # payload that an HttpCoreClient can reconstruct into a RenameResult.
    from fastapi.testclient import TestClient

    app = create_core_app()
    with TestClient(app) as c:
        resp = c.post(
            "/rename",
            json={
                "project": PROJECT,
                "cursor_file": "sub.sv",
                "row": 0,
                "col": 7,
                "new_name": "sub_new",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        # Same reconstruction path used by HttpCoreClient (httpx transport).
        rebuilt = rename_result_from_dict(body["data"])
        assert "sub_new" in rebuilt.changed_files["top.sv"]

    # The HttpCoreClient reconstructs identically from that dict.
    rebuilt = rename_result_from_dict(
        rename_result_to_dict(
            _core().rename(PROJECT, "sub.sv", 0, 7, "sub_new")
        )
    )
    assert "sub_new" in rebuilt.changed_files["top.sv"]
    # Sanity: factory recognises the http mode (fresh Settings, no cache mutation).
    assert isinstance(create_rpc_client(Settings(core_rpc_mode="http")), HttpCoreClient)


def test_default_core_singleton():
    assert isinstance(default_core, RefactoringCore)
