# Counter Module Verification Fixture (iverilog-runnable)

A self-contained **module verification project** used as a test object for
SV Studio's simulation pipeline. It has full run scripts (`Makefile` + `run.py`)
and source code, and **actually runs under Icarus Verilog (iverilog)** — the
only simulator available in this sandbox.

## Structure
```
rtl/counter.sv        DUT: synchronous up/down/load counter (parameterized WIDTH)
tb/tb_pkg.sv          Verification package: trans (stimulus) + scoreboard (ref model)
tb/top.sv             Top testbench: drives DUT, runs 300 randomized commands, checks
sim/Makefile          iverilog compile + run (dumps wave.vcd)
sim/run.py            Python wrapper (same shape as a commercial sim.py)
```

## Run it
```bash
cd sim
make            # compile + run, writes wave.vcd
# or
python run.py
```
Expected output ends with:
```
SCOREBOARD: pass=300 fail=0
VERIFICATION PASSED
```

## Why a "UVM-lite" instead of real UVM?
SV Studio's sandbox only ships **iverilog**, which **does not bundle UVM** and
**cannot compile Accellera UVM 1.2** (hard syntax errors in `uvm_misc.svh` /
`uvm_hdl.svh`). So a full UVM project (e.g. the sibling `../uart_uvm`) cannot
execute here — it needs Questa/VCS/Xcelium/Verilator.

This fixture proves the simulation flow (compile → elaborate → VCD) with a
class-based SystemVerilog environment that iverilog *does* support, and is the
runnable test object for CI / sandbox self-tests.

## Pointing SV Studio at a real UVM library
When you run on a machine with a UVM-capable simulator, set the UVM library
path so projects using `` `import uvm_pkg::* `` resolve:
- `svstudio/adapters/tools.toml`: `iverilog.uvm_home = "C:/path/to/uvm/distrib"`
- or the `UVM_HOME` environment variable.

The iverilog adapter injects `-I<uvm_home>/src` and prepends `uvm_pkg.sv`
automatically.
