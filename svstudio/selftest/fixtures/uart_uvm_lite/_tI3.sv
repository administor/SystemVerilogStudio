class SB;
  int pass;
  int fail;
  function void compare(input bit[9:0] exp, input bit[9:0] act);
    if (exp == act) pass = pass + 1;
    else begin
      fail = fail + 1;
      $display("[UVM_ERROR] %s | %s", "SB", "frame mismatch");
    end
  endfunction
endclass
module top;
  initial begin
    SB s; bit[9:0] a,b;
    s = new(); a=10'b1010101010; b=10'b1010101010;
    s.compare(a,b);
    $display("pass=%0d fail=%0d", s.pass, s.fail);
  end
endmodule
