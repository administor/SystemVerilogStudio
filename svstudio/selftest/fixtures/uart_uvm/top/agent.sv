`timescale 1ns / 10ps

// UART agent: bundles sequencer + driver + monitor behind a config object.
class uart_agent extends uvm_agent;

  uart_sequencer     seqr;
  uart_driver        drv;
  uart_monitor       mon;
  uart_agent_config  m_cfg;

  `uvm_component_utils(uart_agent)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(uart_agent_config)::get(this, "", "uart_agent_config", m_cfg))
      `uvm_fatal("NOCFG", "uart_agent: agent config not found")
    // Publish the virtual interface to our children (driver/monitor).
    uvm_config_db#(virtual uart_if)::set(this, "*", "vif", m_cfg.vif);
    mon = uart_monitor::type_id::create("mon", this);
    if (m_cfg.is_active == UVM_ACTIVE) begin
      seqr = uart_sequencer::type_id::create("seqr", this);
      drv  = uart_driver::type_id::create("drv", this);
    end
  endfunction

  function void connect_phase(uvm_phase phase);
    super.connect_phase(phase);
    if (m_cfg.is_active == UVM_ACTIVE)
      drv.seq_item_port.connect(seqr.seq_item_export);
  endfunction

endclass : uart_agent
