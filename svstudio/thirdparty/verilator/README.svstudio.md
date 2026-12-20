# Verilator 5.030 — SVStudio fork

This directory is a **forked, modifiable Verilator 5.030** that SVStudio can
build from source (project strategy **B**: *"Verilator is a component of
SVStudio; for unsupported SystemVerilog features we patch Verilator's source
and build it from source"*).

## Provenance
- Upstream: `github.com/verilator/verilator`, tag **v5.030** (== the binary
  already used by the `verilator` adapter, `Verilator 5.030 2024-10-27`).
- Cloned shallow into `svstudio/thirdparty/verilator/`.
- This is the stock source tree plus SVStudio-specific patches under `patches/`.

## Why a fork at all?
The UART-UVM example **already verilates at 0 errors** on stock Verilator 5.030
once the UVM source carries a handful of minimal, semantics-preserving
workarounds (`svstudio/selftest/fixtures/uart_uvm/uvm_compat/`, see its
`PATCHES.md`). So today there is **no hard, UVM-blocking SV feature** that
requires a Verilator source change to get a clean run.

The fork exists so that, when a *genuine* unsupported SV feature does appear, we
have a reproducible, in-repo path to:
1. patch Verilator's C++ source,
2. build a custom `verilator` binary,
3. point SVStudio's `verilator` adapter at it (see "Using the fork" below).

It also lets us ship a **branded binary** (`verilator --version` →
`5.030.svstudio …`) so it is unambiguous which binary ran a given simulation.

## Patches

These are the **long-term-maintained, independent** patches against upstream
`verilator/verilator` tag **v5.030**. Each applies cleanly to a *pristine*
`v5.030` checkout (`git apply patches/000N-*.patch`) and they are ordered
`0001 → 0005`. `0001` is already applied to this fork's working tree; `0002`–
`0005` are kept here so the fork can be re-derived from a clean upstream tag at
any time.

| File | Status | What |
|------|--------|------|
| `patches/0001-svstudio-fork-version.patch` | **applied** to this fork | Brands the version string `5.030.svstudio` so the custom-built binary is identifiable via `verilator --version`. |
| `patches/0002-modport-clocking.patch` | **maintained** | Supports `modport (clocking <id>)` (IEEE 1800-2017 §25.7) — upstream rejected this at parse time, blocking the clocking-block UVM interface idiom. |
| `patches/0003-default-disable-iff.patch` | **maintained** | Supports `default disable iff (expr)` (IEEE 1800-2023 §16.15) so a module-scope assertion default elaborates instead of erroring. |
| `patches/0004-covergroup-stub-lowering.patch` | **maintained** | Lowers `covergroup … endgroup` to an inert stub class so UVM coverage collectors no longer block elaboration (functional coverage is not modelled). |
| `patches/0005-sformatf-concatenated-format.patch` | **maintained** | Folds a concatenated string literal (`{"a","b"}`) into the `$display`/`$sformatf` format string, fixing silently-corrupt UVM report text. |
| `relax-UVM-warnings` (documented below) | optional / example | Turns UVM-noise warnings (`UNSIGNED`, `IMPLICIT`, `WIDTHTRUNC`, `MISINDENT`, …) off *by default in the source* so the example needs fewer external `-Wno-*` waivers. |

### Example of a real source-level warning relaxation
Verilator exposes `FileLine::globalWarnOff(V3ErrorCode code, bool off)` (used
internally by `-Wno-*` handling in `src/V3Config.cpp`). A fork can call it once
during startup to change a warning's default for *all* compilations:

```cpp
// src/Verilator.cpp  (early in Verilator::Verilator(), after statics init)
#include "V3FileLine.h"
#include "V3Error.h"
...
// Make UVM-common noise non-fatal by default in the SVStudio fork.
FileLine::globalWarnOff(V3ErrorCode::UNSIGNED, true);
FileLine::globalWarnOff(V3ErrorCode::IMPLICIT, true);
FileLine::globalWarnOff(V3ErrorCode::WIDTHTRUNC, true);
FileLine::globalWarnOff(V3ErrorCode::MISINDENT, true);
```

Applying such a change shrinks the waiver list the adapter must pass
(`sim_verilator.py` → `waivers`) and is the concrete meaning of "modify
Verilator source for unsupported/mis-warned SV features". It is intentionally
left as a documented, ready-to-apply change (not forced on) because the
example currently runs fine without it.

## Building
`configure` is already generated and committed (only `autoconf` ran once;
`automake` is **not** required because Verilator commits `Makefile.in`).

```bash
cd svstudio/thirdparty/verilator
./build_svstudio.sh                 # configure + make -j<N>
# or, to install to a prefix:
PREFIX=/opt/svstudio/verilator ./build_svstudio.sh
```

The built binary lands at `bin/verilator` (wrapper) / `bin/verilator_bin`
(actual). Verify with `./bin/verilator --version` → `5.030.svstudio …`.

### Prebuilt binary — `svstudio/tools/win/`
A prebuilt, patched `verilator_bin.exe` (Cygwin) is shipped at
`svstudio/tools/win/` so SVStudio uses *its own* Verilator without a host
install (see `svstudio/adapters/verilator_runtime.py`, which resolves this
dir in both frozen and source checkouts). It carries the four SV-feature
patches `0002`–`0005` and runs the UART‑UVM self‑test at 0 errors. Rebuilding
the fork from this source yields a binary reporting `5.030.svstudio`
(`0001` branding).

## Using the fork with SVStudio
The `verilator` adapter (`svstudio/adapters/sim_verilator.py`) invokes the
`verilator` on `PATH`. To run the UVM example through the fork instead of the
system binary:

```bash
# Option A — prepend the fork's bin to PATH for the SVStudio run:
export PATH="$PWD/svstudio/thirdparty/verilator/bin:$PATH"
python -m svstudio.selftest.run_verilator_uvm

# Option B — point the adapter at the fork binary explicitly via sim_params
#            ("binary": "<path>/bin/verilator") in the project descriptor.
```

## License
Verilator is LGPL-3.0-only OR Artistic-2.0 (see upstream `LICENSE`). This fork
retains that license; patches here are trivial branding/config changes and
impose no additional restrictions.
