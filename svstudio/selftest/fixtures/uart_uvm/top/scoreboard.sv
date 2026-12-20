`timescale 1ns / 10ps

// Scoreboard: receives monitored transactions and logs them (basic checker).
class uart_scoreboard extends uvm_scoreboard;

  uvm_analysis_imp #(uart_transaction, uart_scoreboard) analysis_export;
  int m_count;

  `uvm_component_utils(uart_scoreboard)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    analysis_export = new("analysis_export", this);
  endfunction

  function void write(uart_transaction t);
    m_count++;
    `uvm_info("SCOREBOARD",
      $sformatf("rx txn #%0d addr=0x%0h data=0x%0h we=%0b ack=%0b",
                m_count, t.wb_addr_i, t.wb_dat_i, t.wb_we_i, t.wb_ack_o),
      UVM_MEDIUM)
  endfunction

endclass : uart_scoreboard
