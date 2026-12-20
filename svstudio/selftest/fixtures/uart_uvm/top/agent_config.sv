`timescale 1ns / 10ps

// Per-agent configuration: carries the virtual interface and active/passive mode.
class uart_agent_config extends uvm_object;

  virtual uart_if vif;
  uvm_active_passive_enum is_active = UVM_ACTIVE;

  `uvm_object_utils(uart_agent_config)

  function new(string name = "uart_agent_config");
    super.new(name);
  endfunction

endclass : uart_agent_config
