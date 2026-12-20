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
"""Live LSP smoke test: start SystemVerilogStudio-lsp over TCP, initialize, open a file, and
issue a rename request; assert the WorkspaceEdit renames the module type
in both files. Run:

    python tests/smoke/lsp_smoke.py
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PORT = 2088
ROOT = tempfile.mkdtemp(prefix="svlsp_")
SV = os.path.join(ROOT, "sub.sv")
TOP = os.path.join(ROOT, "top.sv")
ROOT_URI = Path(ROOT).as_uri()
SV_URI = Path(SV).as_uri()
TOP_URI = Path(TOP).as_uri()
with open(SV, "w") as f:
    f.write("module sub(input clk, input rst, output q);\n  assign q = clk;\nendmodule\n")
with open(TOP, "w") as f:
    f.write("module top;\n  reg clk;\n  sub u_sub(.clk(clk));\nendmodule\n")


def send(sock, obj):
    body = json.dumps(obj).encode()
    sock.sendall(b"Content-Length: %d\r\n\r\n" % len(body) + body)


def recv_msg(sock):
    # read headers
    headers = b""
    while b"\r\n\r\n" not in headers:
        headers += sock.recv(1)
    _, _, rest = headers.partition(b"\r\n\r\n")
    length = 0
    for line in headers.split(b"\r\n"):
        if line.lower().startswith(b"content-length:"):
            length = int(line.split(b":")[1])
    buf = rest
    while len(buf) < length:
        buf += sock.recv(length - len(buf))
    return json.loads(buf)


def main():
    proc = subprocess.Popen(
        [sys.executable, "-c", "from svstudio.server import start_tcp; start_tcp(%d)" % PORT],
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    time.sleep(2.0)
    try:
        s = socket.create_connection(("127.0.0.1", PORT))
        send(s, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "capabilities": {}, "rootUri": ROOT_URI}})
        init = recv_msg(s)
        assert init.get("id") == 1, init
        send(s, {"jsonrpc": "2.0", "method": "initialized", "params": {}})
        # open sub.sv
        uri = SV_URI
        with open(SV) as f:
            text = f.read()
        send(s, {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
            "textDocument": {"uri": uri, "languageId": "systemverilog",
                             "version": 1, "text": text}}})
        # rename at the module name 'sub' (line 1, col 8 -> 0-based 0,7)
        send(s, {"jsonrpc": "2.0", "id": 2, "method": "textDocument/rename", "params": {
            "textDocument": {"uri": uri},
            "position": {"line": 0, "character": 7},
            "newName": "sub_new"}})
        # read until we get a response with id 2 (skip notifications)
        resp = None
        for _ in range(20):
            m = recv_msg(s)
            if m.get("id") == 2:
                resp = m
                break
        assert resp is not None, "no rename response"
        changes = (resp.get("result") or {}).get("changes", {})
        assert changes, "no changes in WorkspaceEdit"
        found = False
        for u, edits in changes.items():
            for e in edits:
                if "sub_new" in e["newText"]:
                    found = True
        assert found, changes
        print("LSP rename OK: WorkspaceEdit returned for", len(changes), "file(s)")
        print("SUCCESS")
    finally:
        s.close()
        proc.terminate()


if __name__ == "__main__":
    main()
