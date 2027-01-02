# Verilator — SVStudio fork

This directory is a **forked, modifiable Verilator** that SVStudio builds from
source (project strategy **B**: *"Verilator is a component of SVStudio; for
unsupported SystemVerilog features we patch Verilator's source and build it
from source"*).

## Provenance & git layout

- Upstream: `github.com/verilator/verilator`, base tag **v5.054**
  (`bbb60a403932a9f695cb6ff001ceb73de6ad9234`).
- `svstudio/thirdparty/verilator/` is a **real git fork** of upstream
  (the directory is git-ignored by the main SVStudio repo; only this README
  and `patches/` are force-tracked there):
  - remote `upstream` → `https://github.com/verilator/verilator.git`
  - branch `svstudio` = upstream release tag commit + one commit per patch
  - the base tag is recorded in git config `svstudio.basetag`
  - `patches/NNNN-*.patch` is the **canonical patch queue** (tracked in the main
    repo, so the fork is reproducible even if this directory is recreated).
- Current patches (2):
  - `0001-brand-the-version-as-5-054-svstudio.patch` — version string `5.054.svstudio`.
  - `0002-hdl-pause-and-reverse-debug-api.patch` — **HDL-level pause /
    reverse debug API** (`VerilatedPause`, protocol 2).
- Older v5.030 fork patches for `modport (clocking <id>)` and `covergroup`
  lowering were **dropped on sync**: upstream v5.054 implements both natively.

## Getting a newer upstream version (`sync`)

`scripts/verilator_fork.py` replays the patch queue on top of any upstream
tag/branch:

```bash
python scripts/verilator_fork.py status               # base tag, fork commits, queue
python scripts/verilator_fork.py sync --ref v5.054    # fetch upstream + replay patches
python scripts/verilator_fork.py continue             # after resolving a conflict
python scripts/verilator_fork.py export-patches       # fork commits -> patches/*.patch
```

`sync` fetches the requested ref shallowly from `upstream`, creates the fork
branch from it and applies every patch with `git apply --3way`.  On a conflict
it leaves git conflict markers, saves pending base/ref in fork git config and
keeps the old tip at `backup/<old-base>`.  Resolve conflicts, `git add` the
resolved files, then run `continue` to commit the resolved patch and replay
the remaining ones.  Delete obsolete `.patch` files whose functionality is now
upstream, then `export-patches` to refresh the queue.

`SVSTUDIO_VERILATOR_UPSTREAM` overrides the upstream URL (mirror / local clone).

## Patch 0002 — HDL-level pause & reverse debug API (protocol 2)

`--binary` models call `VerilatedPause::checkpoint(contextp.get())` right after
each `eval()` in `V3EmitCMain.cpp`, i.e. once per **settled HDL time slot**.
Runtime `include/verilated_pause.{h,cpp}` is linked into every model via
`V3Global::verilatedCppFiles()` (v5.054 replaced the old `V3EmitCMake.cpp`
hook); `V3EmitMk.cpp` / `verilated.mk.in` propagate `-DVM_PAUSE_VPI`.

Out-of-process control channel (enabled purely by environment variables — no
extra command line switch):

| Env var | Meaning |
|---------|---------|
| `SVSTUDIO_PAUSE_PORT` | TCP port on 127.0.0.1; `0` = ephemeral. Unset ⇒ service disabled (checkpoint is a single predicted-not-taken branch). |
| `SVSTUDIO_PAUSE_PORTFILE` | File the model writes the bound port into; breakpoints / rewind state live alongside it. |
| `SVSTUDIO_PAUSE_START_PAUSED=1` | Park at the first HDL boundary (time 0) before running. |
| `SVSTUDIO_PAUSE_REVERSE=1` | Enable fork()-based reverse execution (POSIX / Cygwin only). |

Line protocol (`\n`-terminated, greeting `SVSTUDIO_PAUSE 2`):

```
C: PAUSE / RESUME / STEP n / RUNTO t / STEPTIME t
C: BACK n | PREV n | STEPBACK n      S: OK rewinding to=<t> state=paused time=<t> ...
C: REWIND t | RUNBACK t | GOTO t     S: OK rewinding to=<t> ...
C: TREE                              S: OK {"scopes":[...]}   (SV hierarchy / process tree)
C: STACK [focus]                     S: OK {"chain":[...],"bp":...,"depth":...}
C: VARS <scope>                      S: OK {"scope":...,"vars":[...]}
C: BP SET time <t>                   S: OK {"breakpoints":[...]}
C: BP SET <sig> eq <bits>|ne <bits>|changed
C: BP LIST | BP DEL <id> | BP CLEAR
C: GET <sig>                         S: OK name=... width=... format=bin value=...
C: STATUS / INFO / PING / QUIT / STOP
errors:                              S: ERR <code> <detail>
```

### Reverse execution design

Upstream `--savable` cannot be combined with `--timing` in v5.054, so reverse
execution uses a **fork() snapshot chain**: forward commands fork a child to
run the model while the parent stays frozen at its HDL boundary; `BACK/REWIND`
exits the active process with code `99` and each ancestor cascades until a
frozen snapshot at `time <= target` is reached, optionally replaying forward
to the exact target. This preserves all C++ state (`--timing` coroutines, VPI,
queues, heap). `INFO reverse=1` reports real availability; on native Windows
(where `fork()` is absent) reverse commands return `ERR reverse_unavailable`
and the IDE falls back to offline VCD/UVM debugging.

### v5.054 / Windows / Cygwin pitfalls

- v5.054's `--vpi` linker passes `-U_vlog_startup_routines` for VPI plugins.
  Standalone `--binary` models have no plugin object; `verilated_pause.cpp`
  provides an empty `vlog_startup_routines[]` bootstrap table when
  `VM_PAUSE_VPI=1`.
- `VerilatedContext::scopeNameMap()` iteration and VPI symbol visibility
  (`--vpi --public-flat-rw`) are used for `TREE/VARS/STACK/BP`. Verilator
  names the top scope after the top module (e.g. `pause_tb`), not `TOP`;
  `vlVpiLookup()` accepts bare/`TOP.` aliases and reports the resolved `name=`.
- Stock VPI/SVDPI headers mark entry points `__declspec(dllimport)` on
  Cygwin/MinGW; `verilated_pause.cpp` blanks `DPI_DLLISPEC`/`PLI_DLLISPEC`
  before including `verilated_vpi.h` so calls bind to the model's own VPI.
- Low-integrity Windows sandboxes cannot create Cygwin's global
  `\BaseNamedObjects\cygwin1S5-*` directory (`0xC0000022`). The SVStudio
  runtime creates a scratch Cygwin root with copied tools/DLLs and an
  `etc/fstab` pointing at the host installation, giving a distinct DLL hash;
  no Cygwin binaries are shipped by the IDE.

## Building

`configure` is not committed; `build_svstudio.sh` runs `autoconf` when needed.
`automake` is **not** required. Build with a Cygwin **login shell**:

```bash
cd svstudio/thirdparty/verilator
TARGET=opt BUILD_DIR=/cygdrive/c/cygwin64/home/AI/verilator54 ./build_svstudio.sh
./bin/verilator --version   # Verilator 5.054.svstudio ...
```

`TARGET=opt` builds only `bin/verilator_bin.exe` (avoids `help2man` and
coverage-binary races).

### Prebuilt binary — `svstudio/tools/win/`

The patched `verilator_bin.exe` (Cygwin, 5.054.svstudio) plus its full runtime
`include/` tree are shipped at `svstudio/tools/win/` so SVStudio uses *its own*
Verilator without a host install (`svstudio/adapters/verilator_runtime.py`
resolves this dir in both frozen and source checkouts). Rebuilding from this
fork refreshes it.

## Using the fork with SVStudio

`debug.debug_compile_opts()` enables `pause_api=True` (adds `--vpi
--public-flat-rw`), and `/api/debug/start` returns the compiled `artifact` so
GUI Debug can attach a live session:

```python
from svstudio.pause_api import LiveSimulation

sim = LiveSimulation([artifact], cwd=workdir, start_paused=True, reverse=True)
client = sim.connect()
client.info()                       # protocol=2, reverse=1, vpi=1
client.tree(); client.stack(); client.vars("pause_tb")
client.advance(cycles=2); client.back(1)
client.bp_set_time(client.ticks(60, "ns")); client.resume(); client.wait_paused()
client.bp_clear(); client.resume()
```

One-command end-to-end check (real compile, real run, reverse + breakpoints):

```bash
python svstudio/selftest/run_pause_api.py
```

HTTP API (pluggable extension `svstudio/extensions/livepause`):
`POST /api/pause/start | control | signal | inspect | breakpoints | status | stop`.
Full contract: `docs/INTERFACES.md §14`.

## License

Verilator is LGPL-3.0-only OR Artistic-2.0 (see upstream `LICENSE`). This fork
retains that license; the patches here are local modifications under the same
terms. Cygwin runtime files are never distributed by SVStudio.
