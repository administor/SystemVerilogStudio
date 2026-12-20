class P;
  function void rep();
    $display("[UVM_ERROR] %s | %s", "SB", "frame mismatch");
  endfunction
endclass
module top;
  initial begin P p; p = new(); p.rep(); end
endmodule
