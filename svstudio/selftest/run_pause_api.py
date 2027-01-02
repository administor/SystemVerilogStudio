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
"""Headless one-click check of the HDL-level pause API (Verilator fork).

    python svstudio/selftest/run_pause_api.py [--workdir DIR] [--keep]

What it proves, for real (no mocks):

1. SVStudio's Verilator fork compiles a ``--binary`` model with
   ``pause_api=True`` (``--vpi --public-flat-rw`` added by the adapter).
2. The compiled model starts with the pause service enabled and *parks at
   HDL time 0* (``SVSTUDIO_PAUSE_START_PAUSED``): the client receives the
   greeting and ``STATUS`` reports ``state=paused time=0``.
3. While frozen at an HDL boundary the model answers ``GET`` with consistent
   signal values through VPI.
4. ``STEP`` advances whole evaluated HDL time slots and pauses again at the
   next settled boundary; ``RUNTO`` runs to an absolute simulation time and
   pauses there; signal values read at each boundary match the RTL.
5. ``RESUME`` lets the simulation run to ``$finish``; the VCD waveform and
   the simulation log are produced by the real run.

Exit code 0 = all checks passed.  The work dir keeps the generated SV, the
Verilator object dir, the VCD and the sim log as delivery evidence.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter  # noqa: E402
from svstudio.selftest import _real_verilator_target  # noqa: E402

TEST_SV = r"""`timescale 1ns/1ps
// Pause-API self-test design: a free-running 8-bit counter clocked every 5 ns.
module pause_tb;
  logic       clk = 1'b0;
  logic       rst_n = 1'b0;
  logic [7:0] counter = 8'd0;

  always #5 clk = ~clk;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) counter <= 8'd0;
    else        counter <= counter + 8'd1;
  end

  initial begin
    $dumpfile("pause.vcd");
    $dumpvars(0, pause_tb);
    #2  rst_n = 1'b1;
    #198;
    $display("PAUSE_TEST_DONE counter=%0d time=%0t", counter, $time);
    $finish;
  end
endmodule
"""


def run(workdir: str, keep: bool = False) -> int:
    os.makedirs(workdir, exist_ok=True)
    sv = os.path.join(workdir, "pause_tb.sv")
    with open(sv, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(TEST_SV)

    binary, vroot = _real_verilator_target()
    print("verilator binary:", binary)
    print("VERILATOR_ROOT  :", vroot)
    if not binary or not os.path.isfile(binary):
        print("FAIL: no real Verilator binary found")
        return 1

    adapter = VerilatorSimulatorAdapter(path=binary, verilator_root=vroot or None,
                                        trace=True)
    mdir = os.path.join(workdir, "obj_pause")
    opts = {
        "top": "pause_tb",
        "prefix": "Vpause_tb",
        "mdir": mdir,
        "cwd": workdir,
        "project_root": workdir,
        "pause_api": True,
        "trace": True,
        "timing": True,
        "force_rebuild": True,
    }
    t0 = time.time()
    cres = adapter.compile([sv], opts)
    print("compile: ok=%s exit=%s artifact=%s (%.1fs)" % (
        cres.ok, cres.exit_code, (cres.data or {}).get("artifact"),
        time.time() - t0))
    if not cres.ok:
        print((cres.stderr or "")[-3000:])
        return 1
    artifact = (cres.data or {}).get("artifact") or ""
    if not artifact or not os.path.isfile(artifact):
        print("FAIL: no runnable artifact")
        return 1

    failures = []

    def check(cond, msg, detail=""):
        print(("PASS: " if cond else "FAIL: ") + msg + ((" | " + detail) if detail else ""))
        if not cond:
            failures.append(msg)

    sim = adapter.launch_live(artifact, {"cwd": workdir, "start_paused": True,
                                         "reverse": True})
    try:
        client = sim.connect(timeout=30.0)
        info = client.info()
        print("INFO:", json.dumps(info, sort_keys=True))
        check(info.get("protocol") == 2, "pause protocol 2")
        check(info.get("vpi") == 1, "model compiled with VPI signal access (vpi=1)")
        check(info.get("reverse") == 1, "fork-based reverse execution available")
        st = client.status()
        print("STATUS@start:", st)
        check(st.get("state") == "paused", "parked at HDL time 0", str(st))
        check(st.get("time") == 0, "initial time is 0", str(st))

        # --- boundary 0: signal values are consistent (reset asserted) ------
        clk = client.signal("TOP.clk")
        rst_n = client.signal("TOP.rst_n")
        counter = client.signal("TOP.counter")
        print("SIG@0: clk=%r rst_n=%r counter=%r" % (clk, rst_n, counter))
        check(counter.get("value") == 0, "counter == 0 at time 0")
        check(clk.get("value") == 0, "clk == 0 at time 0")
        check(rst_n.get("value") == 0, "rst_n == 0 (reset asserted) at time 0")
        check(counter.get("width") == 8, "counter is 8 bits wide")

        # --- single-step one HDL time slot at a time to the first clock -----
        st1 = client.advance(cycles=1)
        print("after STEP 1:", st1, "t_ns=%.3f" % (st1["time"] * 10 ** info["timeprecision"] * 1e9))
        check(st1.get("state") == "paused", "STEP 1 parks at the next boundary")
        check(st1.get("time", 0) > 0, "STEP 1 advanced simulation time", str(st1))

        # --- run to 25 ns: posedges at 5, 15, 25 ns; reset released at 2 ns -
        target = client.ticks(25, "ns")
        st25 = client.advance(ticks=target)
        print("RUNTO 25ns:", st25)
        c25 = client.signal("TOP.counter")
        print("SIG@25ns:", c25)
        check(st25.get("state") == "paused", "RUNTO parks at the target boundary")
        check(st25.get("time") == target, "RUNTO stopped exactly at 25 ns",
              "time=%s target=%s" % (st25.get("time"), target))
        check(c25.get("value") == 3, "counter == 3 at 25 ns (edges 5/15/25 ns)",
              str(c25))

        # --- pause at an arbitrary boundary, read, then introspect ----------
        st35 = client.advance(step_ticks=client.ticks(10, "ns"))
        c35 = client.signal("TOP.counter")
        print("SIG@~35ns:", st35, c35)
        check(c35.get("value") in (3, 4), "counter consistent at 35 ns boundary",
              str(c35))

        tree = client.tree()
        stack = client.stack()
        variables = client.vars("pause_tb")
        check(any(s.get("name") == "pause_tb" for s in tree.get("scopes", [])),
              "TREE exposes SV process/scope hierarchy")
        check(bool(stack.get("chain")), "STACK exposes instance/call chain")
        check(any(v.get("name", "").endswith("counter")
                  for v in variables.get("vars", [])),
              "VARS dumps scope variables at the frozen boundary")

        # --- reverse debug: step back along the fork snapshot chain ---------
        back = client.back(1)
        print("BACK 1:", back)
        check(back.get("time", 0) < st35.get("time", 0),
              "BACK rewinds simulation time", str(back))
        check(client.signal("TOP.counter").get("value") in (3, 4),
              "signal values match the rewound boundary")
        client.advance(cycles=1)  # move past 25 ns so REWIND has a past target
        rewound = client.rewind(target)
        print("REWIND 25ns:", rewound)
        check(rewound.get("time") == target, "REWIND returns to exact 25 ns target",
              str(rewound))
        check(client.signal("TOP.counter").get("value") == 3,
              "counter restored to 3 at rewound 25 ns boundary")

        # --- time breakpoint: resume automatically parks on hit -------------
        bp_ticks = client.ticks(60, "ns")
        check(client.bp_set_time(bp_ticks).get("breakpoints"), "BP SET time")
        check(client.resume().get("state") == "running", "RESUME leaves the paused state")
        hit = client.wait_paused(timeout=15.0)
        print("BP HIT:", hit)
        check(hit.get("time") == bp_ticks, "time breakpoint parked at 60 ns", str(hit))
        check(hit.get("bp") == ("1@%d" % bp_ticks), "STATUS reports breakpoint hit")
        check(client.bp_clear().get("breakpoints") == [], "BP CLEAR")

        r = client.resume()
        check(r.get("state") == "running", "final RESUME leaves the paused state")
        rc = sim.wait(timeout=30.0)
        log = sim.log_tail(4000)
        print("sim exit rc=%s" % rc)
        print("log tail:", log[-500:].replace("\n", " | "))
        check(rc == 0, "simulation ran to $finish (rc=0)")
        check("PAUSE_TEST_DONE counter=20" in log,
              "final counter == 20 as printed by $display")
    except Exception as exc:  # noqa: BLE001
        failures.append("exception: %s" % exc)
        print("EXCEPTION:", exc)
        try:
            print("log tail:", sim.log_tail())
        except Exception:
            pass
    finally:
        if sim.poll() is None:
            sim.terminate()
        sim.cleanup() if not keep else None

    vcd = os.path.join(workdir, "pause.vcd")
    check(os.path.isfile(vcd) and os.path.getsize(vcd) > 0,
          "VCD waveform produced by the real run", vcd)
    log_path = os.path.join(workdir, "pause_api_result.json")
    result = {
        "ok": not failures,
        "failures": failures,
        "artifact": artifact,
        "vcd": vcd if os.path.isfile(vcd) else "",
        "workdir": workdir,
    }
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    if failures:
        print("\nRESULT: FAIL (%d)" % len(failures))
        return 1
    print("\nRESULT: PASS (pause API works end to end)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workdir", default=os.path.join(_HERE, "_pause_api_work"))
    ap.add_argument("--keep", action="store_true",
                    help="keep per-run scratch files (portfile/log)")
    args = ap.parse_args(argv)
    return run(os.path.abspath(args.workdir), keep=args.keep)


if __name__ == "__main__":
    sys.exit(main())
