// Tiny self-contained design for the real Verilator self-test step.
// Its own testbench (an initial block with $display + $finish), so Verilator
// --binary can emit a runnable executable without a separate C++ wrapper.
module hello_rt;
  initial begin
    $display("[svstudio] real Verilator self-test: 2 + 3 = %0d", 2 + 3);
    $finish;
  end
endmodule
