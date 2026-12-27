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
"""End-to-end test of the standalone web IDE backend (svstudio.webapp)."""

import json
import os
import sys
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from svstudio.webapp import Handler, load_project, WEB_DIR

HIGHCC = """
module h;
  always_ff @(posedge clk) begin
    if (a) x <= 1; else y <= 2;
    case (s)
      1: a<=1; 2: a<=2; default: a<=0;
    endcase
    for (i=0;i<3;i++) a=a+1;
    while(b) c=c+1;
    repeat(2) d=d+1;
    forever e=e+1;
    z <= p ? 1 : 0;
    w <= (a && b) || c;
  end
endmodule
"""


def _make_project():
    root = tempfile.mkdtemp(prefix="svweb_")
    with open(os.path.join(root, "sub.sv"), "w") as f:
        f.write("module sub(input clk, output q); assign q=clk; endmodule\n")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write("module top;\n  reg clk;\n  sub u0(.clk(clk));\n"
                "  sub u1(.clk(clk));\n  sub u2(.clk(clk));\nendmodule\n")
    with open(os.path.join(root, "h.sv"), "w") as f:
        f.write(HIGHCC)
    return root


def test_webapp_endpoints():
    root = _make_project()
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def get(p):
        return json.loads(urllib.request.urlopen(base + p).read())

    def post(p, body):
        req = urllib.request.Request(
            base + p, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())

    try:
        # index page served
        html = urllib.request.urlopen(base + "/").read().decode()
        assert "SystemVerilogStudio" in html

        # open already done via load_project; tree
        tree = get("/api/tree")
        assert any(t["name"] == "sub.sv" for t in _flatten(tree["tree"]))

        # metrics
        m = get("/api/metrics")
        assert m["summary"]["files"] == 3
        assert m["summary"]["total_cc"] > 0

        # graph
        g = get("/api/graph")
        assert g["stats"]["nodes"] >= 3
        assert any(e["kind"] == "instantiation" for e in g["edges"])

        # recommendations (R1 high CC + R8 repeated instantiation expected)
        r = post("/api/recommend", {})
        rules = {rec["rule"] for rec in r["recommendations"]}
        assert "R1" in rules
        assert "R8" in rules

        # cross-file rename via API
        res = post("/api/rename", {"file": "sub.sv", "line": 1, "col": 8,
                                   "newName": "sub_new"})
        assert "sub.sv" in res["changed"] and "top.sv" in res["changed"]

        # history recorded
        h = get("/api/history")
        assert len(h["runs"]) >= 1
        assert h["runs"][0]["op_type"] == "rename"
    finally:
        server.shutdown()


def test_webapp_search():
    """Project-wide full-text search (在项目中查找 / Find in Files)."""
    import urllib.parse

    root = tempfile.mkdtemp(prefix="svsearch_")
    with open(os.path.join(root, "sub.sv"), "w") as f:
        f.write("module sub(input clk, output q); assign q=clk; endmodule\n")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write("module top;\n  reg clk;\n  sub u0(.clk(clk));\n"
                "  sub u1(.clk(clk));\n  sub u2(.clk(clk));\nendmodule\n")
    with open(os.path.join(root, "params.svh"), "w") as f:
        f.write("`ifndef PARAMS\n`define PARAMS\nlocalparam WIDTH = 8;\n`endif\n")

    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        def get(p):
            return json.loads(urllib.request.urlopen(base + p).read())

        # Case-insensitive substring match across files.
        data = get("/api/search?q=" + urllib.parse.quote("sub"))
        assert data["query"] == "sub"
        assert data["count"] > 0
        paths = {r["path"] for r in data["results"]}
        assert "top.sv" in paths and "sub.sv" in paths
        for r in data["results"]:
            assert r["line"] >= 1 and r["col"] >= 1
            assert "sub" in r["text"].lower()
            assert r["text"][r["col"] - 1:r["col"] - 1 + 3].lower() == "sub"

        # Case-sensitive search should miss the lowercase occurrences.
        data_cs = get("/api/search?q=" + urllib.parse.quote("SUB") + "&case=1")
        assert data_cs["count"] == 0

        # Extension filter restricts to matching files.
        data_ext = get("/api/search?q=" + urllib.parse.quote("WIDTH") + "&ext=.svh")
        assert data_ext["count"] >= 1
        assert all(r["path"].endswith(".svh") for r in data_ext["results"])

        # Empty query yields no results (not an error).
        data_empty = get("/api/search?q=")
        assert data_empty["count"] == 0
    finally:
        server.shutdown()


def _flatten(nodes):
    out = []
    for n in nodes:
        out.append(n)
        if n.get("children"):
            out.extend(_flatten(n["children"]))
    return out


def test_webapp_config_persistence():
    """Option 1: /api/config reads + writes the project .svproject.json."""
    root = tempfile.mkdtemp(prefix="svcfg_")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write("module top; endmodule\n")
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        def get(p):
            return json.loads(urllib.request.urlopen(base + p).read())

        def post(p, body):
            req = urllib.request.Request(
                base + p, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            return json.loads(urllib.request.urlopen(req).read())

        cfg0 = get("/api/config")
        assert cfg0["root"].lower() == root.lower()

        sims = get("/api/simulators")
        assert any(s["name"] == "iverilog" for s in sims["simulators"])

        upd = post("/api/config", {
            "simulator": "iverilog",
            "sim_params": {"lang": "2005", "top": "top"},
            "regress": {"jobs": 4, "timeout": 30, "gate": 1.0,
                        "list": "regress.list", "mode": "local"},
        })
        assert upd["config"]["simulator"] == "iverilog"
        assert upd["config"]["sim_params"]["lang"] == "2005"
        assert upd["config"]["regress"]["jobs"] == 4

        cfg1 = get("/api/config")
        assert cfg1["regress"]["gate"] == 1.0

        # persisted to disk
        svproj = os.path.join(root, ".svproject.json")
        assert os.path.isfile(svproj)
        with open(svproj) as fh:
            on_disk = json.load(fh)
        assert on_disk["simulator"] == "iverilog"
        assert on_disk["regress"]["jobs"] == 4
    finally:
        server.shutdown()


def test_webapp_project_save_preserves_config():
    """"Save project as" must not wipe the live project configuration.

    The previous implementation rewrote a minimal skeleton
    (``version``/``root``/``name``) over ``.svproject.json`` and silently
    dropped ``simulator`` / ``sim_params`` / ``filelist`` / ``regress``.
    """
    root = tempfile.mkdtemp(prefix="svsave_")
    with open(os.path.join(root, "top.sv"), "w") as f:
        f.write("module top; endmodule\n")
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        def post(p, body):
            req = urllib.request.Request(
                base + p, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            return json.loads(urllib.request.urlopen(req).read())

        post("/api/config", {
            "simulator": "iverilog",
            "sim_params": {"lang": "2005"},
            "filelist": ["top.sv"],
            "regress": {"jobs": 2, "list": "regress.list"},
        })

        # A "save as" to an explicit target writes a copy and keeps the
        # original descriptor intact.
        rep = post("/api/project_save", {"path": ".svproject.copy.json"})
        assert rep["saved"].endswith(".svproject.copy.json")
        assert rep["config"]["simulator"] == "iverilog"
        assert rep["config"]["filelist"] == ["top.sv"]
        assert rep["config"]["regress"]["jobs"] == 2

        with open(os.path.join(root, ".svproject.copy.json")) as fh:
            copy = json.load(fh)
        assert copy["sim_params"]["lang"] == "2005"

        # The live descriptor still carries every setting.
        with open(os.path.join(root, ".svproject.json")) as fh:
            live = json.load(fh)
        assert live["simulator"] == "iverilog"
        assert live["filelist"] == ["top.sv"]
        assert live["regress"]["jobs"] == 2
    finally:
        server.shutdown()


def test_webapp_static_assets_exist():
    assert os.path.isfile(os.path.join(WEB_DIR, "index.html"))
    assert os.path.isfile(os.path.join(WEB_DIR, "app.js"))
    assert os.path.isfile(os.path.join(WEB_DIR, "styles.css"))


def test_webapp_shutdown_answers_without_killing_the_process():
    """"Exit" must be able to end the desktop app - but never a test runner.

    In a browser or app window there is no desktop shell to close, so the IDE
    asks the server to stop. The reply has to arrive first, and the process
    may only be ended by a desktop launcher (which opts in), never by an
    embedder such as this test.
    """
    import svstudio.webapp as webapp

    root = _make_project()
    load_project(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    # Not a desktop app: the endpoint must not end this process.
    previous = webapp.STATE.get("exit_on_shutdown")
    webapp.STATE["exit_on_shutdown"] = False
    try:
        req = urllib.request.Request(
            base + "/api/shutdown", data=b"{}",
            headers={"Content-Type": "application/json"}, method="POST")
        answer = json.loads(urllib.request.urlopen(req).read())
        assert answer["ok"] is True
        assert answer["stopping"] is True
        # still alive: the endpoint only ends the process for a desktop app
        assert webapp.STATE.get("exit_on_shutdown") is False
    finally:
        webapp.STATE["exit_on_shutdown"] = previous
        server.shutdown()
