"""Icarus Verilog (iverilog) simulation runner for the counter fixture.

Mirrors the structure of a commercial-sim ``sim.py`` (see ../uart_uvm/sim/
for the Questa version) but targets the free iverilog toolchain so it runs in
the SystemVerilogStudio sandbox. Compiles the package + RTL + top, then executes the
generated .vvp and reports pass/fail from the simulation log.

Usage:
    python run.py            # compile + run
    python run.py --clean    # remove generated artifacts
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, "..", "tb", "tb_pkg.sv")
RTL = os.path.join(HERE, "..", "rtl", "counter.sv")
TOP = os.path.join(HERE, "..", "tb", "top.sv")
ARTIFACT = os.path.join(HERE, "sim.vvp")
VCD = os.path.join(HERE, "wave.vcd")


def run(cmd, **kw):
    print("+", " ".join(cmd))
    subprocess.check_call(cmd, **kw)


def sv_cmp():
    if not shutil_which("iverilog"):
        sys.exit("iverilog not found on PATH — install Icarus Verilog first.")
    run(["iverilog", "-g2012", "-I" + os.path.join(HERE, "..", "tb"),
         "-o", ARTIFACT, PKG, RTL, TOP])


def vsim():
    if not shutil_which("vvp"):
        sys.exit("vvp not found on PATH — install Icarus Verilog first.")
    log = subprocess.run(["vvp", ARTIFACT], capture_output=True, text=True)
    print(log.stdout)
    if log.stderr:
        print(log.stderr, file=sys.stderr)
    return log.returncode


def clean():
    for p in (ARTIFACT, VCD):
        if os.path.exists(p):
            os.remove(p)


def shutil_which(name):
    from shutil import which
    return which(name) is not None


def main():
    ap = argparse.ArgumentParser(description="iverilog runner for counter fixture")
    ap.add_argument("--clean", action="store_true", help="remove artifacts and exit")
    args = ap.parse_args()
    if args.clean:
        clean()
        return
    sv_cmp()
    rc = vsim()
    sys.exit(rc)


if __name__ == "__main__":
    main()
