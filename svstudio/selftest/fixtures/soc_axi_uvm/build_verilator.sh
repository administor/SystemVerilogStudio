#!/bin/bash
# Build the gopro AXI4 Interconnect UVM (SOC fabric) testbench for Verilator.
# Project source is NOT modified; only this build script + SVStudio descriptor are added.
export PATH="/c/cygwin64/bin:$PATH"
cd "$(dirname "$0")"
echo "=== Verilating gopro AXI4 UVM (SOC interconnect) for Verilator ==="
verilator --cc --main --exe --timing --Mdir _vobj --prefix soc_axi_uvm --top-module tb_top \
  --vpi -DDPI_DLLISPEC= -DPLI_DLLISPEC= -Iuvm_compat/src/dpi \
  -Wno-fatal -Wno-lint -Wno-UNUSED -Wno-INSECURE -Wno-DECLFILENAME \
  +define+UVM_NO_DEPRECATED +define+UVM_OBJECT_MUST_HAVE_CONSTRUCTOR \
  +incdir+uvm_compat/src +incdir+rtl +incdir+tb \
  uvm_compat/src/uvm_pkg.sv \
  uvm_compat/src/dpi/uvm_dpi.cc \
  rtl/axi_types_pkg.sv rtl/rr_arbiter.sv rtl/wrr_arbiter.sv rtl/skid_buffer.sv rtl/axi_interconnect.sv \
  tb/axi_if.sv tb/axi_slave_mem.sv tb/axi_uvm_pkg.sv tb/tb_top.sv \
  --build -j $(nproc) 2>&1 | tail -40
echo "BUILD_EXIT=${PIPESTATUS[0]}"
ls -la _vobj/soc_axi_uvm.exe 2>/dev/null && echo "EXE_OK" || echo "EXE_MISSING"
