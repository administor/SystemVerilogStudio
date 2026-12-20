package p;
  class item;
    bit [7:0] a;
    function new(); a=0; endfunction
    function void set_a(bit [7:0] v); a = v; endfunction   // NON-virtual
    function bit [7:0] get_a(); return a; endfunction
  endclass
  class env;
    item it;                       // member handle
    function new(); it = new(); endfunction
    function void go();
      it.set_a(8'h5a);            // call NON-virtual method via member handle
      $display("got=%0h", it.get_a());
    endfunction
  endclass
endpackage
module top;
  import p::*;
  env e;
  initial begin
    e = new();
    e.go();
  end
endmodule
