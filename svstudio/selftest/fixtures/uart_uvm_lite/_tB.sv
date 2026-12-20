module top;
  class P;
    bit [7:0] a;
  endclass
  initial begin
    P p; p = new();
    $display("ok");
  end
endmodule
