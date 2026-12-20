bit [31:0] seed;
function bit [31:0] rng();
  if (seed == 32'd0) seed = 32'd7;
  seed = seed * 32'd1664525 + 32'd1013904223;
  return seed;
endfunction
function bit [7:0] r8();
  return rng()[7:0];
endfunction
class P;
  bit [7:0] a;
  function void draw();
    a = r8();
  endfunction
  function bit [7:0] get();
    return a;
  endfunction
endclass
module top;
  initial begin
    P p; p = new();
    p.draw();
    $display("C a=%0d", p.get());
    p.draw();
    $display("C a=%0d", p.get());
  end
endmodule
