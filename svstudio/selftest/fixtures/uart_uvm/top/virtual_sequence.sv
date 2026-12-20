`timescale 1ns / 10ps

// Virtual sequence: runs the base sequence on both agents in parallel.
class uart_virtual_sequence extends uvm_sequence #(uart_transaction);

  `uvm_object_utils(uart_virtual_sequence)
  `uvm_declare_p_sequencer(uart_virtual_sequencer)

  uart_sequence seq0, seq1;

  function new(string name = "uart_virtual_sequence");
    super.new(name);
  endfunction

  virtual task body();
    seq0 = uart_sequence::type_id::create("seq0");
    seq1 = uart_sequence::type_id::create("seq1");
    fork
      seq0.start(p_sequencer.seqr0);
      seq1.start(p_sequencer.seqr1);
    join
  endtask : body

endclass : uart_virtual_sequence
