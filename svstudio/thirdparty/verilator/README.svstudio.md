# Verilator — SVStudio fork

This directory is a **forked, modifiable Verilator** that SVStudio builds from
source (project strategy **B**: *"Verilator is a component of SVStudio; for
unsupported SystemVerilog features we patch Verilator's source and build it
from source"*).

## Provenance & git layout

- Upstream: `github.com/verilator/verilator`, tag **v5.030**.
- `svstudio/thirdparty/verilator/` is a **real git fork** of upstream
  (the directory is git-ignored by the main SVStudio repo; only this README
  and `patches/` are force-tracked there):
  - remote `upstream` → `https://github.com/verilator/verilator.git`
  - branch `svstudio` = upstream release tag commit **+ one commit per patch**
  - the base tag is recorded in git config `svstudio.basetag`
  - `patches/NNNN-*.patch` is the **canonical patch queue** (also tracked in
    the main repo, so the fork is reproducible even if this directory is
    recreated from scratch)
- Current base: **v5.030**, 6 fork patches (`0001`–`0006`).

## Getting a newer upstream version (`sync`)

`scripts/verilator_fork.py` (in the SVStudio repo) replays the patch queue on
top of any upstream tag/branch:

```bash
python scripts/verilator_fork.py status              # base tag, fork commits, queue
python scripts/verilator_fork.py sync --ref v5.034   # fetch upstream + replay patches
python scripts/verilator_fork.py sync --ref v5.034 --build
python scripts/verilator_fork.py export-patches      # fork commits -> patches/*.patch
```

`sync` fetches the requested ref shallowly from `upstream`, creates the fork
branch from it and applies every patch with `git apply --3way`.  If an
upstream change collides with one of our patches the script stops with
`SYNC CONFLICT`, leaves git conflict markers in the tree and keeps the old
fork tip at branch `backup/<old-base>`.  Resolve, `git add`, `git commit`,
then `export-patches` to refresh the patch queue.

`SVSTUDIO_VERILATOR_UPSTREAM` overrides the upstream URL (mirror / local clone).

## Patches

Long-term-maintained, independent patches against upstream
`verilator/verilator`.  Each applies cleanly to a *pristine* `v5.030`
checkout in order (`git apply patches/000N-*.patch`).

| File | What |
|------|------|
| `patches/0001-svstudio-fork-version.patch` | Brands the version `5.030.svstudio` so a custom binary is identifiable via `verilator --version`. |
| `patches/0002-modport-clocking.patch` | Supports `modport (clocking <id>)` (IEEE 1800-2017 §25.7) — upstream rejected this at parse time. |
| `patches/0003-default-disable-iff.patch` | Supports `default disable iff (expr)` (IEEE 1800-2023 §16.15). |
| `patches/0004-covergroup-stub-lowering.patch` | Lowers `covergroup … endgroup` to an inert stub class (functional coverage is not modelled). |
| `patches/0005-sformatf-concatenated-format.patch` | Folds a concatenated string literal into the `$display`/`$sformatf` format string. |
| `patches/0006-hdl-pause-api.patch` | **HDL-level pause API** (`VerilatedPause`): pause / resume / single-step / run-to-time at settled HDL time-slot boundaries + VPI signal read while paused, reachable in-process and over a loopback control socket. |

### Patch 0006 — HDL-level pause API

`--binary` models used to be opaque native executables with no way to stop
them mid-run.  With this patch the generated main loop
(`src/V3EmitCMain.cpp`) calls `VerilatedPause::checkpoint()` right after each
`eval()`, i.e. once per **settled HDL time slot**, before time advances.

- New runtime module: `include/verilated_pause.h` / `verilated_pause.cpp`,
  linked into every model (`V3EmitMk.cpp` adds `verilated_pause.cpp` to
  `VM_GLOBAL_FAST`; `V3EmitCMake.cpp` for CMake flows; `verilated.mk.in`
  defines `-DVM_PAUSE_VPI`).
- In-process C++ API (`namespace VerilatedPause`): `requestPause()`,
  `resume()`, `step(n)`, `runTo(ticks)`, `isPaused()`, `isEnabled()`, `stop()`,
  and the `checkpoint(contextp)` hook called by the generated main.  Requests
  from other threads are picked up at the next HDL boundary.
- Out-of-process control channel (what SVStudio calls), enabled purely by
  environment variables — no extra command line switch:

  | Env var | Meaning |
  |---------|---------|
  | `SVSTUDIO_PAUSE_PORT` | TCP port on 127.0.0.1; `0` = ephemeral. Unset ⇒ service disabled (checkpoint is a single predicted-not-taken branch). |
  | `SVSTUDIO_PAUSE_PORTFILE` | File the model writes the bound port number into. |
  | `SVSTUDIO_PAUSE_START_PAUSED=1` | Park at the first HDL boundary (time 0) before running. |

  Line protocol (one command/reply per line, `\n`):

  ```
  S: SVSTUDIO_PAUSE 1                       greeting on connect
  C: PAUSE                S: OK state=paused time=120 step=0 stop=-1
  C: RESUME               S: OK state=running time=120 step=0 stop=-1
  C: STEP 5               S: OK state=running time=120 step=0 stop=-1
  C: RUNTO 1000           S: OK state=running time=120 step=0 stop=1000
  C: STEPTIME 500         S: OK state=running time=120 step=0 stop=620
  C: STATUS               S: OK state=paused time=120 step=0 stop=-1
  C: INFO                 S: OK state=… time=… step=… stop=… timeunit=… timeprecision=… vpi=1 port=… pid=… protocol=1
  C: GET TOP.dut.counter  S: OK name=pause_tb.dut.counter width=8 format=bin value=00000101
  C: PING                 S: OK pong
  C: STOP                 S: OK stopped=1   (service off, simulation continues)
  C: QUIT                 S: OK bye         (disconnect; implicit RESUME if paused)
  errors:                 S: ERR <code> <detail>
  ```

  Semantics: `PAUSE`/`STEP`/`RUNTO`/`STEPTIME` take effect at the next HDL
  boundary.  `STEP n` advances exactly `n` evaluated time slots and freezes at
  the n-th settled boundary; `RUNTO t` freezes at the first settled boundary
  with `time >= t` (event-driven time may jump over `t`); `GET` reads the
  frozen HDL state through VPI.  Closing the control socket while paused
  resumes the simulation (never leaves a model parked forever).
- `GET <signal>` needs VPI signal visibility, i.e. verilate with
  `--vpi --public-flat-rw` (both stock Verilator flags; the SVStudio adapter's
  `pause_api=True` compile option adds them).  Without `--vpi`, pause/resume/
  step/run-to still work and `GET` answers `ERR vpi_unavailable`.
- Signal names: Verilator names the top VPI scope after the top module (e.g.
  `pause_tb`), not `TOP`.  For convenience `GET` tries the exact name first and
  then retries `TOP.<sig>` / bare names under every top-level scope, so
  `counter`, `dut.counter` and `TOP.dut.counter` (or `TOP.counter`) all resolve;
  the reply's `name=` is the resolved name.  Only `--public-flat-rw` signals
  are visible through VPI.
- Windows note: the stock VPI/SVDPI headers mark the VPI entry points
  `__declspec(dllimport)` on Cygwin/MinGW; `verilated_pause.cpp` blanks
  `DPI_DLLISPEC`/`PLI_DLLISPEC` before including `verilated_vpi.h` so the calls
  bind to the model's own VPI runtime instead of `__imp_*` imports (which fail
  to link).
- Times are integer ticks of the model's time precision (`INFO` reports
  `timeprecision`, e.g. `-12` for ps); the SVStudio client
  (`svstudio/pause_api.py`) converts real times with `PauseClient.ticks()`.

## Building

`configure` is not committed (upstream does not commit it); the build script
runs `autoconf` when `configure` is missing or older than `configure.ac`.
`automake` is **not** required because Verilator commits `Makefile.in`.

```bash
cd svstudio/thirdparty/verilator
./build_svstudio.sh                                         # in-place
BUILD_DIR=/c/cygwin64/home/AI/verilator ./build_svstudio.sh # out-of-tree
PREFIX=/opt/svstudio/verilator ./build_svstudio.sh          # install too
```

The built binaries land in `bin/` (`verilator_bin` + wrapper `verilator`);
`./bin/verilator --version` → `Verilator 5.030.svstudio …`.

### Prebuilt binary — `svstudio/tools/win/`

A prebuilt, patched `verilator_bin.exe` (Cygwin) plus its runtime headers are
shipped at `svstudio/tools/win/` so SVStudio uses *its own* Verilator without
a host install (`svstudio/adapters/verilator_runtime.py` resolves this dir in
both frozen and source checkouts).  It carries patches `0001`–`0006`
(including the pause API runtime `include/verilated_pause.{h,cpp}` and the
matching `include/verilated.mk`).  Rebuilding from this fork refreshes it.

## Using the fork with SVStudio

The `verilator` adapter (`svstudio/adapters/sim_verilator.py`) uses the
bundled/binary configured in `tools.toml`.

```bash
# Option A — point the adapter at a fork binary via tools.toml / sim_params
#            ("binary": "<path>/bin/verilator", "verilator_root": "<root>")
# Option B — prepend the fork's bin to PATH for a selftest run
export PATH="$PWD/svstudio/thirdparty/verilator/bin:$PATH"
python -m svstudio.selftest.run_verilator_uvm
```

### HDL pause API from SVStudio

```python
from svstudio.adapters.sim_verilator import VerilatorSimulatorAdapter

adapter = VerilatorSimulatorAdapter(path="<fork>/bin/verilator_bin.exe",
                                     verilator_root="<fork>")
res = adapter.compile(["tb.sv"], {"top": "tb", "pause_api": True,   # adds --vpi --public-flat-rw
                                  "trace": True, "timing": True})
sim = adapter.launch_live(res.data["artifact"], {"cwd": workdir})
client = sim.connect()                  # parked at HDL time 0
client.signal("TOP.counter")            # {"value": 0, "bits": "00000000", ...}
client.step(1)                          # advance one evaluated time slot
client.wait_paused()                    # frozen again at the next boundary
client.run_to(client.ticks(25, "ns"))   # run to 25 ns and freeze there
client.resume()                         # run to $finish
```

One-command end-to-end check (real compile, real run, VCD + log):

```bash
python svstudio/selftest/run_pause_api.py
```

HTTP API (pluggable extension `svstudio/extensions/livepause`, no IDE trunk
changes): `POST /api/pause/start | control | signal | status | stop` — see the
extension docstring.

## License

Verilator is LGPL-3.0-only OR Artistic-2.0 (see upstream `LICENSE`).  This fork
retains that license; the patches here are local modifications under the same
terms.
