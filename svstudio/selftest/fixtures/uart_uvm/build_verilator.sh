#!/bin/bash
# Build the UART-UVM testbench with Verilator (Cygwin), two explicit phases so
# the C++ step can be parallelised and its optimisation level lowered -- a real
# UVM package expands to ~3.7k generated C++ translation units, and the default
# serial `-Os` build takes many hours on a 4-core box.
#
#   phase 1  verilator --cc --main --exe --timing  -> generate C++ only
#            (this is exactly what --binary does, minus its implicit --build)
#   phase 2  make -j<N> OPT_*=-O0                  -> compile + link the binary
#
# Usage:  ./build_verilator.sh [-c]      (-c = clean rebuild)
set -u
cd "$(dirname "$0")"

MDIR="$PWD/_vobj"
DPI="$PWD/uvm_compat/src/dpi"
JOBS="$(nproc 2>/dev/null || echo 4)"
[ "${1:-}" = "-c" ] && rm -rf "$MDIR"
mkdir -p "$MDIR"

# Some CI/desktop hosts inject megabyte-sized environment variables. Cygwin's
# spawn caps env+argv at ~32 KB, and blowing that limit kills the archive step
# (`xargs: environment is too large for exec`) so the link then fails with a
# baffling `cannot find uart_uvm__ALL.a`. Drop anything oversized up front.
for _v in $(env | awk -F= '{ if (length($0) > 16384) print $1 }'); do
  case "$_v" in
    PATH|HOME|SHELL|TMP|TEMP|VERILATOR_ROOT) ;;   # never drop the essentials
    *) echo "note: unsetting oversized env var \$$_v (Cygwin exec limit)"
       unset "$_v" ;;
  esac
done

SRCS="uvm_compat/src/uvm_pkg.sv
rtl/uart_defines.v rtl/timescale.v rtl/uart_debug_if.v rtl/raminfr.v
rtl/uart_sync_flops.v rtl/uart_rfifo.v rtl/uart_tfifo.v rtl/uart_receiver.v
rtl/uart_transmitter.v rtl/uart_regs.v rtl/uart_wb.v rtl/uart_top.v rtl/if.sv
top/UART_pkg.sv top/top.sv"

# UVM's DPI-C layer: uvm_pkg declares ~14 `import "DPI-C"` functions whose
# bodies are C, all funnelled through the single TU src/dpi/uvm_dpi.cc.
#   -DVERILATOR        selects our Verilator HDL backdoor backend
#                      (stock UVM ships VCS/Questa/INCA only and #errors)
#   -D*_DLLISPEC=      strips __declspec(dllimport) from svdpi.h/vpi_user.h,
#                      which on Windows would demand __imp_* symbols
#   --vpi              links Verilator's VPI runtime (vpi_get_vlog_info etc.)
DPI_CFLAGS="-DVERILATOR -DDPI_DLLISPEC= -DPLI_DLLISPEC= -I$DPI"

echo "=== phase 1/2: verilate (generate C++) ==="
verilator --cc --main --exe --timing --Mdir "$MDIR" --prefix uart_uvm --trace \
  --top-module top -Wno-fatal --vpi \
  -CFLAGS "$DPI_CFLAGS" "$DPI/uvm_dpi.cc" \
  -Iuvm_compat/src -Itop -Irtl \
  $SRCS > "$MDIR/vlog.txt" 2>&1
rc=$?
errs=$(grep -c '^%Error' "$MDIR/vlog.txt")
echo "verilate exit=$rc errors=$errs warnings=$(grep -c '^%Warning' "$MDIR/vlog.txt")"
if [ "$rc" -ne 0 ] || [ "$errs" -ne 0 ]; then
  grep '^%Error' "$MDIR/vlog.txt" | head -20
  exit 2
fi
echo "generated $(ls "$MDIR"/*.cpp 2>/dev/null | wc -l) C++ files"

echo "=== phase 2/2: compile + link (-j$JOBS, -O0) ==="
make -C "$MDIR" -f uart_uvm.mk -j"$JOBS" OPT_FAST=-O0 OPT_SLOW=-O0 \
  > "$MDIR/build.log" 2>&1
rc=$?
echo "make exit=$rc"
if [ "$rc" -ne 0 ]; then
  grep -i -m20 'error' "$MDIR/build.log"
  exit 3
fi
ls -la "$MDIR"/uart_uvm.exe "$MDIR"/uart_uvm 2>/dev/null
echo "BUILD OK"
