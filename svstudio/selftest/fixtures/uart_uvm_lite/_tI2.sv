class P;
  int pass;
  int fail;
  function void cmp(input bit a, input bit b);
    if (a == b) pass = pass + 1;
    else begin fail = fail + 1; $display("[UVM_ERROR] %s | %s", "SB", "mismatch"); end
  endfunction
endclass
module top;
  initial begin P p; p = new(); p.cmp(1,1); p.cmp(1,0); $display("pass=%0d fail=%0d", p.pass, p.fail); end
endmodule
