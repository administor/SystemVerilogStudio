`timescale 1ns / 10ps

// Top-level test: builds the env, pulls the two virtual interfaces from the
// config DB (published by module top), and runs the virtual sequence.
class uart_test_base extends uvm_test;

  uart_env             env;
  uart_env_config      env_cfg;
  uart_agent_config    agent_cfg0;
  uart_agent_config    agent_cfg1;

  `uvm_component_utils(uart_test_base)

  function new(string name = "uart_test_base", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);

    env_cfg    = uart_env_config::type_id::create("env_cfg");
    agent_cfg0 = uart_agent_config::type_id::create("agent_cfg0");
    agent_cfg1 = uart_agent_config::type_id::create("agent_cfg1");

    if (!uvm_config_db#(virtual uart_if)::get(this, "", "vif_0", agent_cfg0.vif))
      `uvm_fatal("NOVIF", "uart_test_base: vif_0 not found in config DB")
    if (!uvm_config_db#(virtual uart_if)::get(this, "", "vif_1", agent_cfg1.vif))
      `uvm_fatal("NOVIF", "uart_test_base: vif_1 not found in config DB")

    agent_cfg0.is_active = UVM_ACTIVE;
    agent_cfg1.is_active = UVM_ACTIVE;

    env_cfg.m_agent_config_0 = agent_cfg0;
    env_cfg.m_agent_config_1 = agent_cfg1;

    uvm_config_db#(uart_env_config)::set(this, "env*", "uart_env_config", env_cfg);

    env = uart_env::type_id::create("env", this);
  endfunction

  task run_phase(uvm_phase phase);
    uart_virtual_sequence vseq;
    phase.raise_objection(this, "starting UART virtual sequence");
    vseq = uart_virtual_sequence::type_id::create("vseq");
    vseq.start(env.m_vseqr);
    phase.drop_objection(this, "UART virtual sequence done");
  endtask

endclass : uart_test_base
