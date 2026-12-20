`timescale 1ns / 10ps

// Wishbone monitor: samples every accepted cycle and broadcasts on an analysis port.
class uart_monitor extends uvm_monitor;

  virtual uart_if vif;
  uvm_analysis_port #(uart_transaction) ap;

  `uvm_component_utils(uart_monitor)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    ap = new("ap", this);
    if (!uvm_config_db#(virtual uart_if)::get(this, "", "vif", vif))
      `uvm_fatal("NOVIF", "uart_monitor: virtual interface not found")
  endfunction

  task run_phase(uvm_phase phase);
    uart_transaction tx;
    forever begin
      @(posedge vif.clock);
      if (vif.wb_stb_i && vif.wb_cyc_i) begin
        tx = uart_transaction::type_id::create("tx");
        tx.wb_addr_i = vif.wb_addr_i;
        tx.wb_dat_i  = vif.wb_dat_i;
        tx.wb_we_i   = vif.wb_we_i;
        tx.wb_stb_i  = vif.wb_stb_i;
        tx.wb_cyc_i  = vif.wb_cyc_i;
        tx.wb_sel_i  = vif.wb_sel_i;
        tx.wb_rst_i  = vif.wb_rst_i;
        tx.wb_dat_o  = vif.wb_dat_o;
        tx.wb_ack_o  = vif.wb_ack_o;
        tx.int_o     = vif.int_o;
        ap.write(tx);
      end
    end
  endtask

endclass : uart_monitor
