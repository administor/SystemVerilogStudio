`timescale 1ns / 10ps

// Wishbone driver: pulls items from the sequencer and drives them onto uart_if.
class uart_driver extends uvm_driver #(uart_transaction);

  virtual uart_if vif;

  `uvm_component_utils(uart_driver)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual uart_if)::get(this, "", "vif", vif))
      `uvm_fatal("NOVIF", "uart_driver: virtual interface not found")
  endfunction

  task run_phase(uvm_phase phase);
    forever begin
      seq_item_port.get_next_item(req);
      drive(req);
      seq_item_port.item_done();
    end
  endtask

  task drive(uart_transaction req);
    @(posedge vif.clock);
    vif.wb_addr_i <= req.wb_addr_i;
    vif.wb_dat_i  <= req.wb_dat_i;
    vif.wb_we_i   <= req.wb_we_i;
    vif.wb_stb_i  <= req.wb_stb_i;
    vif.wb_cyc_i  <= req.wb_cyc_i;
    vif.wb_sel_i  <= req.wb_sel_i;
    vif.wb_rst_i  <= req.wb_rst_i;
    @(posedge vif.clock);
    vif.wb_stb_i  <= 1'b0;
    vif.wb_cyc_i  <= 1'b0;
    @(posedge vif.clock);
    while (vif.wb_ack_o == 1'b0) @(posedge vif.clock);
    req.wb_dat_o = vif.wb_dat_o;
    req.wb_ack_o = vif.wb_ack_o;
    req.int_o    = vif.int_o;
  endtask

endclass : uart_driver
