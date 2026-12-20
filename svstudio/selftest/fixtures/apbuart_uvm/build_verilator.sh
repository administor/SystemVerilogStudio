#!/bin/bash
# Build the 10x-Engineers APB-UART "Verilator-compliant UVM" testbench.
#
# NO PROJECT SOURCE IS MODIFIED.  design/, uvm_tb/ and sim/ are byte-identical
# to the upstream tarball; everything needed to make Verilator swallow this
# testbench lives in the toolchain:
#
#   * uvm_compat/  -- SVStudio's Accellera UVM-1.2 + DPI tree (the same one that
#     drives uart_uvm under Verilator 5.030) replaces the project's own broken
#     uvm-verilator submodule.  It carries two Verilator patches, both commented
#     in place: uvm_dpi.h skips the Cadence-only veriuser.h, and uvm_sequencer
#     parameterises seq_item_export on uvm_sequencer_param_base #(REQ,RSP) so
#     that the 0-, 1- and 2-parameter spellings of `extends uvm_sequencer` used
#     by this project all resolve to one stable class specialisation.
#   * z3 on PATH -- Verilator runs its constrained-random solver as a
#     subprocess; uart_transaction carries five constraints.
#
# Build-option choices (options only -- not source):
#   * --coverage / --trace dropped: the project has no covergroup and the VCD is
#     irrelevant to pass/fail, while instrumenting the whole UVM class tree
#     multiplies C++ compile time.  $dumpvars then degrades to a warning.
#   * --output-split 500000: Verilator otherwise emits ~4.8k tiny .cpp files,
#     and per-file compiler start-up dominates the build on Cygwin.
#   * -O2 for the generated C++ FAST path (the per-cycle eval loop that runs
#     on every PCLK edge): this is where ~99% of simulation runtime lives.  The
#     earlier -O0 build made the long UART-bit-bang tests (rec_readreg /
#     data_compare) take hours; -O2 cuts that to minutes.  SLOW path stays -O0
#     (it is never exercised in a run) to bound C++ compile memory.  OPT_GLOBAL
#     is -O2 so whole-module optimisation also applies.  This is a toolchain /
#     build-option change only -- no project source is touched.
#
# NOTE: must be executed inside Cygwin bash (verilator is a perl wrapper that
# only understands Cygwin paths):  C:/cygwin64/bin/bash.exe -lc "bash <this>"
#
# The build is wrapped in `env -i` with a curated, *tiny* environment.  This is
# not cosmetic: Verilator's internal `make` archives the ~4.4k generated objects
# through `xargs ar`, and under a login shell the inherited environment block is
# large enough to trip Cygwin's E2BIG ("environment is too large for exec"),
# which makes `ar` fail and the final link die with a missing __ALL.a.  A
# minimal environment makes the archive step succeed.
export PATH="/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")"
P="$(pwd)"                                   # absolute Cygwin path of this dir
UVM_HOME="$P/uvm_compat"
JOBS="$(nproc)"

echo "=== Verilating APB-UART UVM (APB SOC subsystem) for Verilator ==="
env -i PATH="/usr/local/bin:/usr/bin:/bin" \
        VERILATOR_ROOT="/usr/local/share/verilator" \
        HOME="$HOME" TMPDIR="/tmp" \
verilator --binary --build --cc -sv \
  --timescale 1ns/100ps \
  --j "$JOBS" --build-jobs "$JOBS" \
  --timing --assert --x-assign unique \
  --output-split 500000 \
  -MAKEFLAGS "OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O2" \
  -Wno-fatal -Wno-lint -Wno-style -Wno-SIDEEFFECT \
  --vpi -CFLAGS "-DVERILATOR -DDPI_DLLISPEC= -DPLI_DLLISPEC= -I$UVM_HOME/src/dpi" \
  --top-module testbench_top \
  --Mdir "$P/apb_uart_obj_dir" -o apb_uart_simv \
  +incdir+"$P/design" +incdir+"$P/uvm_tb" +incdir+"$UVM_HOME/src" \
  "$UVM_HOME/src/uvm_pkg.sv" "$UVM_HOME/src/dpi/uvm_dpi.cc" \
  "$P/design/apb_uart_top.sv" "$P/uvm_tb/testbench.sv" \
  2>&1 | tail -45
echo "BUILD_EXIT=${PIPESTATUS[0]}"
ls -la "$P/apb_uart_obj_dir/apb_uart_simv"* 2>/dev/null && echo "EXE_OK" || echo "EXE_MISSING"
