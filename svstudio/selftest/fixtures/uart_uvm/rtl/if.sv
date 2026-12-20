
`include "timescale.v"

interface uart_if (
    input bit clock
);

  logic [4:0] wb_addr_i;  // Wishbone address input
  logic [7:0] wb_dat_i, wb_dat_o;  // Wishbone data input/output
  bit [3:0] wb_sel_i;  // Wishbone select input
  bit wb_we_i, wb_stb_i, wb_cyc_i;  // Wishbone control signals
  bit   wb_ack_o;  // Wishbone acknowledge output
  logic wb_rst_i;  // Wishbone reset input
  bit   wb_clk_i;  // Wishbone clock input

  bit   int_o;  // Interrupt output
  bit   baud_o;  // Baud rate clock output
  bit   stx_pad_o;  // Serial transmit pad output
  bit   srx_pad_i;  // Serial receive pad input
  bit rts_pad_o, cts_pad_i;  // Request-to-send, Clear-to-send
  bit dtr_pad_o, dsr_pad_i;  // Data-terminal-ready, Data-set-ready
  bit ri_pad_i, dcd_pad_i;  // Ring indicator, Data carrier detect

  // Modport for the Wishbone driver: drives request-side signals, samples responses.
  // (Verilator 5.030 has no clocking-block support, so we expose plain signal
  //  directions instead of a `modport (clocking ...)`.)
  modport WR_DR(
    output wb_addr_i, wb_dat_i, wb_we_i, wb_sel_i, wb_rst_i, wb_cyc_i, wb_stb_i,
    input  wb_ack_o, int_o, wb_dat_o
  );

  // Modport for the monitor: samples all signals.
  modport WR_MON(
    input wb_addr_i, wb_dat_i, wb_we_i, wb_sel_i, wb_rst_i, wb_cyc_i, wb_stb_i,
          wb_ack_o, int_o, wb_dat_o
  );

endinterface
