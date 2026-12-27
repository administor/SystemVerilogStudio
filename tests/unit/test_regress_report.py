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
"""Tests for the standalone regression HTML report + webapp serving."""

import json
import os
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

from svstudio.regress_report import render_html, write_report


REPORT = {
    "total": 2,
    "passed": 1,
    "failed": 1,
    "gate": 0.5,
    "gate_pass": True,
    "results": [
        {"name": "tb_a", "tb": "tests/tb_a.sv", "ok": True, "waveform": "/p/wave_a.fst", "error": ""},
        {"name": "tb_b", "tb": "tests/tb_b.sv", "ok": False, "waveform": "", "error": "timeout exceeded"},
    ],
}


def test_render_html_contains_rows_and_gate():
    out = render_html(REPORT, root="/proj")
    assert "tb_a" in out and "tb_b" in out
    assert "PASS" in out and "FAIL" in out
    assert "timeout exceeded" in out
    assert "Gate (pass ratio" in out and "0.5" in out
    assert "/proj" in out


def test_write_report_creates_file():
    d = tempfile.mkdtemp()
    p = write_report(REPORT, d)
    assert p.endswith("regress_report.html")
    assert os.path.isfile(p)
    with open(p, encoding="utf-8") as fh:
        content = fh.read()
    assert "tb_a" in content and "FAIL" in content


def test_regress_report_probe_never_404s():
    """``?check=1`` is an existence probe that always answers 200.

    The frontend uses it before fetching the HTML report so an empty state
    never triggers a 404 network error (the browser logs those as console
    errors, which breaks the zero-console-error IDE acceptance gate).
    """
    from svstudio.app import StudioApp

    root = tempfile.mkdtemp()
    with open(os.path.join(root, "top.sv"), "w", encoding="utf-8") as f:
        f.write("module top; endmodule\n")

    app = (
        StudioApp()
        .configure()
        .register_adapters()
        .load_extensions()
        .init_sync()
    )
    app.load_project(root)
    server = app.start_server("127.0.0.1", 0, open_browser=False)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        probe = json.loads(
            urllib.request.urlopen(base + "/api/regress_report?check=1").read()
        )
        assert probe["exists"] is False and probe["path"] == ""

        # The plain GET keeps its documented 404 semantics.
        try:
            urllib.request.urlopen(base + "/api/regress_report")
            raise AssertionError("expected HTTP 404 for a missing report")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404

        # Once the report exists the probe flips to True.
        write_report(REPORT, root)
        probe = json.loads(
            urllib.request.urlopen(base + "/api/regress_report?check=1").read()
        )
        assert probe["exists"] is True
        assert probe["path"] == "regress_report.html"
    finally:
        server.shutdown()
        app.shutdown()


def test_webapp_serves_regression_report():
    import svstudio.webapp as webapp_mod
    from svstudio.app import StudioApp

    root = tempfile.mkdtemp()
    with open(os.path.join(root, "top.sv"), "w", encoding="utf-8") as f:
        f.write("module top; endmodule\n")
    # dummy regress list so the route proceeds to the (patched) runner
    with open(os.path.join(root, "regress.list"), "w", encoding="utf-8") as f:
        f.write("tb_top tests/tb_top.sv\n")

    app = (
        StudioApp()
        .configure()
        .register_adapters()
        .load_extensions()
        .init_sync()
    )
    app.load_project(root)
    # patch the suite's regress to return a canned report
    webapp_mod._suite().regress = lambda *a, **k: dict(REPORT)

    server = app.start_server("127.0.0.1", 0, open_browser=False)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        req = urllib.request.Request(
            base + "/api/regress",
            data=json.dumps({"list": "regress.list"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        rep = json.loads(urllib.request.urlopen(req).read())
        assert rep["report_url"] == "/api/regress_report"
        assert os.path.isfile(rep["report_path"])

        html = urllib.request.urlopen(base + "/api/regress_report").read().decode()
        assert "tb_a" in html and "FAIL" in html
    finally:
        server.shutdown()
        app.shutdown()
