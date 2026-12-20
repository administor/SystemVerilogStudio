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
import os, json, tempfile, threading, urllib.request
from http.server import ThreadingHTTPServer
from svstudio.webapp import Handler, load_project


def test_repro_compile_under_pytest():
    DUT = "module counter(input clk, input rst, output reg [7:0] q); always @(posedge clk or posedge rst) begin if (rst) q<=8'd0; else q<=q+8'd1; end endmodule"
    TB = 'module tb; reg clk; reg rst; wire [7:0] q; counter u(.clk(clk),.rst(rst),.q(q)); initial begin $dumpfile("dump.vcd"); $dumpvars(0,tb); clk=0; rst=1; #10 rst=0; repeat(20) #5 clk=~clk; $finish; end endmodule'
    root = tempfile.mkdtemp(prefix="svweb_sim_")
    open(os.path.join(root, "counter.sv"), "w").write(DUT)
    open(os.path.join(root, "tb.sv"), "w").write(TB)
    load_project(root)
    out = os.path.join(root, "web.vvp")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def post(p, body):
        req = urllib.request.Request(base + p, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())

    try:
        comp = post("/api/compile", {"opts": {"out": out}})
        print("ENV TMP/TEMP/TMPDIR:", os.environ.get("TMP"), os.environ.get("TEMP"), os.environ.get("TMPDIR"))
        print("COMPILE:", json.dumps(comp, ensure_ascii=False)[:800])
    finally:
        server.shutdown()
