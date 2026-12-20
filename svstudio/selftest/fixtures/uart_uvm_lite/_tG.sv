class P;
  function void bad();
    $display("hello from method");
  endfunction
endclass
module top;
  initial begin P p; p = new(); p.bad(); end
endmodule
