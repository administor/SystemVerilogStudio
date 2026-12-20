# Self-contained Icarus Verilog (iverilog) build+run for the counter
# verification fixture. iverilog is the only simulator available in the
# SV Studio sandbox, so this Makefile intentionally does NOT use a UVM
# flow (see ../uart_uvm for a full UVM project that needs Questa/VCS).
#
# Usage:
#   make            # compile + run, dumps wave.vcd
#   make clean      # remove artifacts

SIM      ?= iverilog
VVP      ?= vvp
TOP      := ../tb/top.sv
PKG      := ../tb/tb_pkg.sv
RTL      := ../rtl/counter.sv
ARTIFACT := sim.vvp
VCD      := wave.vcd

.PHONY: all clean

all: $(ARTIFACT)
	$(VVP) $(ARTIFACT)

$(ARTIFACT): $(TOP) $(PKG) $(RTL)
	$(SIM) -g2012 -I../tb -o $(ARTIFACT) $(PKG) $(RTL) $(TOP)

clean:
	rm -f $(ARTIFACT) $(VCD) *.vcd
