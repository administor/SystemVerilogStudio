bit [31:0] __uvm_seed;
function bit [31:0] __uvm_rng();
  if (__uvm_seed == 32'd0) __uvm_seed = 32'd99;
  __uvm_seed = __uvm_seed * 32'd1664525 + 32'd1013904223;
  return __uvm_seed;
endfunction
function bit [7:0] __uvm_r8();
  bit [31:0] t;
  t = __uvm_rng();
  return t[7:0];
endfunction
class packet;
  bit [7:0] addr;
  bit [7:0] data;
  function void __draw();
    addr = __uvm_r8();
    data = __uvm_r8();
  endfunction
  function bit __check();
    return ((addr >= 1) && (addr <= 10) && (data != 0));
  endfunction
  function bit randomize();
    bit ok; int t;
    t = 0; ok = 0;
    while ((!ok) && (t < 5000)) begin
      __draw(); ok = __check(); t = t + 1;
    end
    return ok;
  endfunction
endclass
module top;
  initial begin
    packet p; p = new();
    if (p.randomize()) $display("F ok addr=%0d data=%0d", p.addr, p.data);
    else $display("F FAIL");
  end
endmodule
