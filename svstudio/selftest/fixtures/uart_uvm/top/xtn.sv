`timescale 1ns / 10ps

// UART wishbone transaction: the randomized stimulus item driven to the DUT.
class uart_transaction extends uvm_sequence_item;

  // ---- randomized (driven) fields ----
  rand bit [4:0] wb_addr_i;
  rand bit [7:0] wb_dat_i;
  rand bit       wb_we_i;
  rand bit       wb_stb_i;
  rand bit       wb_cyc_i;
  rand bit [3:0] wb_sel_i;
  rand bit       wb_rst_i;

  // ---- observed (sampled) fields ----
  bit [7:0] wb_dat_o;
  bit       wb_ack_o;
  bit       int_o;

  `uvm_object_utils_begin(uart_transaction)
    `uvm_field_int(wb_addr_i, UVM_ALL_ON)
    `uvm_field_int(wb_dat_i, UVM_ALL_ON)
    `uvm_field_int(wb_we_i,  UVM_ALL_ON)
    `uvm_field_int(wb_stb_i, UVM_ALL_ON)
    `uvm_field_int(wb_cyc_i, UVM_ALL_ON)
    `uvm_field_int(wb_sel_i, UVM_ALL_ON)
    `uvm_field_int(wb_rst_i, UVM_ALL_ON)
    `uvm_field_int(wb_dat_o, UVM_ALL_ON)
    `uvm_field_int(wb_ack_o, UVM_ALL_ON)
    `uvm_field_int(int_o,    UVM_ALL_ON)
  `uvm_object_utils_end

  function new(string name = "uart_transaction");
    super.new(name);
  endfunction

  // Keep traffic out of reset and inside the register map.
  constraint c_addr { wb_addr_i inside {[0:4]}; }
  constraint c_sel  { wb_sel_i  == 4'b0001; }
  constraint c_wb   { wb_stb_i == wb_cyc_i; }
  constraint c_rst  { wb_rst_i == 1'b0; }

endclass : uart_transaction
