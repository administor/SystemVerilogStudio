function bit [7:0] r8();
  return 8'd42;
endfunction
class P;
  bit [7:0] a;
  function bit [7:0] draw();
    a = r8();
    return a;
  endfunction
endclass
module top;
  initial begin
    P p;
    p = new();
    $display("A a=%0d", p.draw());
  end
endmodule
