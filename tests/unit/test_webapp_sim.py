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
"""Web-level end-to-end test for the simulation endpoints using REAL iverilog.

Proves the Batch2 web chain (/api/compile, /api/simulate) works against the
only simulator actually installed in this sandbox (iverilog). The Verilator
side is covered separately by mocked / emulated unit tests.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# This is a REAL iverilog end-to-end test; skip honestly when it is absent.
pytestmark = pytest.mark.skipif(
    shutil.which("iverilog") is None or shutil.which("vvp") is None,
    reason="Icarus Verilog (iverilog/vvp) is not installed on this host",
)

from svstudio.webapp import Handler, load_project

DUT = """\
module counter(input clk, input rst, output reg [7:0] q);
  always @(posedge clk or posedge rst) begin
    if (rst) q <= 8'd0; else q <= q + 8'd1;
  end
endmodule
"""

TB = """\
module tb;
  reg clk;
  reg rst;
  wire [7:0] q;
  counter u(.clk(clk), .rst(rst), .q(q));
  initial begin
    $dumpfile("dump.vcd");
    $dumpvars(0, tb);
    clk = 0; rst = 1;
    #10 rst = 0;
    repeat (20) #5 clk = ~clk;
    $finish;
  end
endmodule
"""


def _make_project():
    root = tempfile.mkdtemp(prefix="svweb_sim_")
    with open(os.path.join(root, "counter.sv"), "w") as f:
        f.write(DUT)
    with open(os.path.join(root, "tb.sv"), "w") as f:
        f.write(TB)
    return root


def test_web_compile_and_simulate_real():
    root = _make_project()
    load_project(root)
    out = os.path.join(root, "web.vvp")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def post(p, body):
        req = urllib.request.Request(
            base + p, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())

    try:
        comp = post("/api/compile", {"opts": {"out": out}})
        assert comp["ok"] is True, comp.get("error") or comp.get("stderr")
        assert comp["data"]["artifact"]
        sim = post("/api/simulate", {"opts": {"out": out}})
        assert sim["ok"] is True, sim.get("error") or sim.get("stderr")
        assert sim["data"]["waveform"], "no waveform produced"
    finally:
        server.shutdown()
