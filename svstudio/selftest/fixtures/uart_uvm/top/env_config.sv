`timescale 1ns / 10ps

// Top-level environment configuration: owns the two agent configs and feature flags.
class uart_env_config extends uvm_object;

  uart_agent_config m_agent_config_0;
  uart_agent_config m_agent_config_1;

  bit has_scoreboard        = 1;
  bit has_virtual_sequencer = 1;
  bit en_rx                 = 1;
  bit en_tx                 = 1;

  `uvm_object_utils_begin(uart_env_config)
    `uvm_field_int(has_scoreboard, UVM_ALL_ON)
    `uvm_field_int(has_virtual_sequencer, UVM_ALL_ON)
    `uvm_field_int(en_rx, UVM_ALL_ON)
    `uvm_field_int(en_tx, UVM_ALL_ON)
  `uvm_object_utils_end

  function new(string name = "uart_env_config");
    super.new(name);
  endfunction

endclass : uart_env_config
