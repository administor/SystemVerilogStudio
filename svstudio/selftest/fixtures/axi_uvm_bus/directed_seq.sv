
// Directed (non-randomized) AXI UVM sequence.
//
// Deliberately uses NO `randomize()` -- every transaction field is assigned
// directly. That keeps the simulation free of the external z3 constraint
// solver, which the sandbox's Cygwin-built Verilator cannot drive (it hangs on
// the z3 pipe). Each call drives one WRITE followed by one READ for the same
// ID, with identical addr/len/data, so the scoreboard's ID-keyed compare()
// matches and prints "# Test Passes ID:x #".
class directed_seq extends uvm_sequence #(transaction);
  `uvm_object_utils(directed_seq)
  transaction t;

  function new(string name = "directed_seq");
    super.new(name);
  endfunction

  // Drive a deterministic WRITE then READ pair for a single ID.
  task do_pair(input bit [3:0] id, input bit [31:0] addr, input bit [31:0] w0);
    int len = 3;                       // 4 data beats (len + 1)
    bit [31:0] dw[4];
    dw[0] = w0;
    dw[1] = w0 + 32'h1111_1111;
    dw[2] = w0 + 32'h2222_2222;
    dw[3] = w0 + 32'h3333_3333;

    // ---- WRITE (read == 0) ----
    t = transaction::type_id::create("t");
    t.addr  = addr;
    t.len   = len;
    t.id    = id;
    t.burst = 2'b01;          // INCR
    t.read  = 0;
    t.data  = new[len + 1];
    foreach (dw[i]) t.data[i] = dw[i];
    start_item(t);
    finish_item(t);

    // ---- READ (read == 1, same id / addr / len / data) ----
    t = transaction::type_id::create("t");
    t.addr  = addr;
    t.len   = len;
    t.id    = id;
    t.burst = 2'b01;
    t.read  = 1;
    t.data  = new[len + 1];
    foreach (dw[i]) t.data[i] = dw[i];
    start_item(t);
    finish_item(t);
  endtask

  virtual task body();
    do_pair(4'd1, 32'd16,  32'hDEAD_BEEF);
    do_pair(4'd2, 32'd64,  32'h1234_5678);
    do_pair(4'd3, 32'd128, 32'h00AB_CDEF);
  endtask
endclass
