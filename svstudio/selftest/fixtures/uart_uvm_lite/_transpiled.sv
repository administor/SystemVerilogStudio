`define UVM_INFO(ID, MSG) $display("[UVM_INFO] %s | %s", ID, MSG)
`define UVM_ERROR(ID, MSG) $display("[UVM_ERROR] %s | %s", ID, MSG)

  // >>> uvm_bridge RNG (injected inside module top) >>>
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
  function bit [7:0] __uvm_r8r(input bit [7:0] lo, input bit [7:0] hi);
    bit [31:0] sp;
    bit [31:0] r;
    sp = hi - lo + 1;
    r = __uvm_rng();
    return lo + (r % sp);
  endfunction
  // <<< uvm_bridge RNG (end) <<<

class packet;
    bit[7:0] addr;
    bit[7:0] data;
    bit      parity;

    function void __draw();
      addr = __uvm_r8();
      data = __uvm_r8();
      parity = __uvm_r8() & 1;
    endfunction
    function bit __check();
      return ((addr >= 1) && (addr <= 10) && (data != 0));
    endfunction
    function bit __con_with();
      return 1'b1;
    endfunction
    function bit randomize();
      bit ok; int t;
      t = 0; ok = 0;
      while ((!ok) && (t < 5000)) begin
        __draw(); ok = __check(); t = t + 1;
      end
      return ok;
    endfunction
    function bit randomize_with();
      bit ok; int t;
      t = 0; ok = 0;
      while ((!ok) && (t < 5000)) begin
        __draw(); ok = (__check() && __con_with()); t = t + 1;
      end
      return ok;
    endfunction

endclass
class driver;
    function bit[9:0] compute(input bit[7:0] data);
      bit[9:0] f;
      bit[7:0] d;
      d = data;
      f[0] = 0;
      f[1] = d[0]; f[2] = d[1]; f[3] = d[2]; f[4] = d[3];
      f[5] = d[4]; f[6] = d[5]; f[7] = d[6]; f[8] = d[7];
      f[9] = 1;
      return f;
    endfunction
  endclass
class scoreboard;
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

// ============================================================================
//  UART UVM-lite  --  written in the UVM *subset* the iverilog bridge understands.
//  The bridge (svstudio/tools/uvm_bridge/uvm_bridge.py) lowers this into an
//  iverilog-legal file: rand/constraint/randomize() become a rejection-sampling
//  solver, `uvm_info/`uvm_error become $display, and the RNG is injected as
//  module-level functions. Run `svstudio_ivl_uvm` on this file to verify.
// ============================================================================

module uart_tx(input bit clk, input bit rst, input bit send, input bit[7:0] data,
               output bit tx, output bit busy);
  bit[1:0] st;
  bit[3:0] cnt;
  bit[7:0] shift;
  bit tx_r;
  always @(posedge clk or posedge rst) begin
    if (rst) begin st<=0; tx_r<=1; busy<=0; cnt<=0; end
    else case(st)
      0: begin tx_r<=1; busy<=0; if(send) begin st<=1; shift<=data; cnt<=0; busy<=1; end end
      1: begin tx_r<=0; st<=2; cnt<=0; end
      2: begin tx_r<=shift[0]; shift<={1'b0,shift[7:1]}; if(cnt==7) st<=3; else cnt<=cnt+1; end
      3: begin tx_r<=1; st<=0; busy<=0; end
    endcase
  end
  assign tx = tx_r;
endmodule

module top;
  bit clk, rst, send, tx, busy;
  bit[7:0] data;
  uart_tx dut(.clk(clk),.rst(rst),.send(send),.data(data),.tx(tx),.busy(busy));

  always #10 clk = ~clk;

  // ---- monitor: capture serial tx (negedge sampling) ----
  bit[3:0] rx_bit;
  bit rx_cap;
  bit[9:0] rx_frame;
  bit rx_done;
  always @(negedge clk) begin
    if (rst) begin rx_cap<=0; rx_bit<=0; rx_done<=0; end
    else begin
      rx_done<=0;
      if ((rx_cap==0) && (tx==0)) begin
        rx_cap<=1; rx_bit<=0; rx_frame[0] <= tx;
      end else if (rx_cap==1) begin
        if (rx_bit < 9) begin
          rx_bit <= rx_bit + 1;
          rx_frame[rx_bit+1] <= tx;
        end else begin
          rx_cap<=0; rx_done<=1;
        end
      end
    end
  end

  // ---- packet : a UVM sequence-item, with rand + constraints ----
  // The bridge lowers `rand`/`constraint` into a rejection-sampling solver,
  // so the constraints below actually constrain the drawn values (addr in
  // [1:10], data non-zero). A single-value pin (e.g. `data == 8'hA5`) is also
  // supported but needs more rejection iterations, so it is left to the
  // dedicated `randomize() with` test (see uvm_bridge unit tests).
  

  // ---- driver : computes the expected serial frame ----
  

  // ---- scoreboard : checks DUT output against the predicted frame ----
  

  initial begin
    packet p;
    driver d;
    scoreboard sb;
    bit[9:0] f;
    bit[9:0] rx;
    $display("[UVM_INFO] %s | %s", "TOP", "UART UVM-lite environment starting");
    rst = 1; #20; rst = 0; #20;
    p = new(); d = new(); sb = new();
    sb.pass = 0; sb.fail = 0;
    for (int i=0;i<50;i=i+1) begin
      if (!p.randomize()) begin
        $display("[UVM_ERROR] %s | %s", "TOP", "packet randomize() failed");
      end else begin
        f = d.compute(p.data);
        @(posedge clk); data = p.data; send = 1; @(posedge clk); send = 0;
        wait (rx_done == 1);
        rx = rx_frame;
        sb.compare(f, rx);
      end
    end
    if (sb.fail == 0) $display("UVM TEST PASSED (packets checked=%0d)", sb.pass);
    else $display("UVM TEST FAILED (pass=%0d fail=%0d)", sb.pass, sb.fail);
    $finish;
  end
endmodule
