interface sig_if (
    input logic clk,
    reset
);
  logic sig;

  clocking driver_cb @(posedge clk);
    default input #1 output #1;
    output sig;
  endclocking

  clocking monitor_cb @(posedge clk);
    default input #1 output #1;
    input sig;
  endclocking

endinterface
