`timescale 1ns / 10ps

// Virtual sequencer: fans a virtual sequence out to the two agent sequencers.
class uart_virtual_sequencer extends uvm_sequencer#(uvm_sequence_item);
  uart_sequencer seqr0;
  uart_sequencer seqr1;

  `uvm_component_utils(uart_virtual_sequencer)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

endclass : uart_virtual_sequencer
