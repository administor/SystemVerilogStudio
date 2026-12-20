`timescale 1ns / 10ps

// Default sequence: generate and push N randomized wishbone transactions.
class uart_sequence extends uvm_sequence #(uart_transaction);

  `uvm_object_utils(uart_sequence)

  function new(string name = "uart_sequence");
    super.new(name);
  endfunction

  virtual task body();
    uart_transaction req;
    repeat (20) begin
      req = uart_transaction::type_id::create("req");
      start_item(req);
      if (!req.randomize()) begin
        `uvm_error("RAND", "uart_transaction randomization failed")
      end
      finish_item(req);
    end
  endtask : body

endclass : uart_sequence
