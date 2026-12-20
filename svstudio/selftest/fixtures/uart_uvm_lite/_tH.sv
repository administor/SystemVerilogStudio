function void rep(input string id, input string msg);
  $display("[RPT] %s | %s", id, msg);
endfunction
class P;
  function void good();
    rep("P", "hello via wrapper");
  endfunction
endclass
module top;
  initial begin P p; p = new(); p.good(); end
endmodule
