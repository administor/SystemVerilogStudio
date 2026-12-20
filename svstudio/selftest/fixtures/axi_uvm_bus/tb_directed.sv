
// Top-level testbench for the directed (no-z3) AXI UVM run.
// Includes the full UVM environment via packages.sv, instantiates the AXI
// interface, drives a single clean reset, and calls the no-argument run_test()
// so +UVM_TESTNAME=directed_test selects our test.
`include "packages.sv"

module tb;
  axi_if axi();

  initial begin
    axi.clk    = 0;
    axi.resetn = 0;
    repeat (10) @(posedge axi.clk);
    axi.resetn = 1;
  end
  always #5 axi.clk = ~axi.clk;

  initial begin
    uvm_config_db #(virtual axi_if)::set(null, "*", "axi", axi);
    run_test();                 // +UVM_TESTNAME selects directed_test
  end

  initial begin
    $dumpfile("dump.vcd");
    $dumpvars;
  end
endmodule
