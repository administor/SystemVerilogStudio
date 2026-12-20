`timescale 1ns / 10ps

// Environment: instantiates the two agents, an optional scoreboard and the
// virtual sequencer, then wires analyzer/sequencer connections.
class uart_env extends uvm_env;

  uart_agent              m_agent_0;
  uart_agent              m_agent_1;
  uart_scoreboard         m_scoreboard;
  uart_virtual_sequencer  m_vseqr;

  uart_env_config m_cfg;

  `uvm_component_utils(uart_env)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(uart_env_config)::get(this, "", "uart_env_config", m_cfg))
      `uvm_fatal("NOCFG", "uart_env: env config not found")

    uvm_config_db#(uart_agent_config)::set(this, "m_agent_0*", "uart_agent_config", m_cfg.m_agent_config_0);
    uvm_config_db#(uart_agent_config)::set(this, "m_agent_1*", "uart_agent_config", m_cfg.m_agent_config_1);

    m_agent_0 = uart_agent::type_id::create("m_agent_0", this);
    m_agent_1 = uart_agent::type_id::create("m_agent_1", this);

    if (m_cfg.has_scoreboard)
      m_scoreboard = uart_scoreboard::type_id::create("m_scoreboard", this);

    if (m_cfg.has_virtual_sequencer)
      m_vseqr = uart_virtual_sequencer::type_id::create("m_vseqr", this);
  endfunction

  function void connect_phase(uvm_phase phase);
    super.connect_phase(phase);
    if (m_cfg.has_scoreboard) begin
      m_agent_0.mon.ap.connect(m_scoreboard.analysis_export);
      m_agent_1.mon.ap.connect(m_scoreboard.analysis_export);
    end
    if (m_cfg.has_virtual_sequencer) begin
      m_vseqr.seqr0 = m_agent_0.seqr;
      m_vseqr.seqr1 = m_agent_1.seqr;
    end
  endfunction

endclass : uart_env
