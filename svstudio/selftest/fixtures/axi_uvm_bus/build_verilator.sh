#!/bin/bash
# Build the directed AXI-UVM testbench with Verilator (Cygwin), two explicit
# phases so the C++ step can be parallelised and built at -O0 (a UVM package
# expands to thousands of C++ translation units; -Os serial build is slow).
#
#   phase 1  verilator --cc --main --exe --timing  -> generate C++ only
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

# Drop oversized env vars (Cygwin spawn caps env+argv; blowing it kills the
# archive/link step with a baffling "cannot find axi_uvm__ALL.a").
for _v in $(env | awk -F= '{ if (length($0) > 16384) print $1 }'); do
  case "$_v" in
    PATH|HOME|SHELL|TMP|TEMP|VERILATOR_ROOT) ;;   # never drop the essentials
    *) unset "$_v" ;;
  esac
done

# uvm_pkg.sv is listed explicitly here (the manual build does NOT auto-inject
# it the way SVStudio's Verilator adapter does). tb_directed.sv pulls in every
# UVM class via packages.sv.
SRCS="uvm_compat/src/uvm_pkg.sv design.sv tb_directed.sv"

# UVM's DPI-C layer: single TU src/dpi/uvm_dpi.cc funnelled through Verilator.
DPI_CFLAGS="-DVERILATOR -DDPI_DLLISPEC= -DPLI_DLLISPEC= -I$DPI"

echo "=== phase 1/2: verilate (generate C++) ==="
verilator --cc --main --exe --timing --Mdir "$MDIR" --prefix axi_uvm --trace \
  --top-module tb -Wno-fatal --vpi \
  -CFLAGS "$DPI_CFLAGS" "$DPI/uvm_dpi.cc" \
  -Iuvm_compat/src -I. \
  $SRCS > "$MDIR/vlog.txt" 2>&1
rc=$?
errs=$(grep -c '^%Error' "$MDIR/vlog.txt")
echo "verilate exit=$rc errors=$errs warnings=$(grep -c '^%Warning' "$MDIR/vlog.txt")"
if [ "$rc" -ne 0 ] || [ "$errs" -ne 0 ]; then
  grep '^%Error' "$MDIR/vlog.txt" | head -30
  exit 2
fi
echo "generated $(ls "$MDIR"/*.cpp 2>/dev/null | wc -l) C++ files"

echo "=== phase 2/2: compile + link (-j$JOBS, -O0) ==="
make -C "$MDIR" -f axi_uvm.mk -j"$JOBS" OPT_FAST=-O0 OPT_SLOW=-O0 \
  > "$MDIR/build.log" 2>&1
rc=$?
echo "make exit=$rc"
if [ "$rc" -ne 0 ]; then
  grep -i -m20 'error' "$MDIR/build.log"
  exit 3
fi
ls -la "$MDIR"/axi_uvm.exe 2>/dev/null
echo "BUILD OK"
