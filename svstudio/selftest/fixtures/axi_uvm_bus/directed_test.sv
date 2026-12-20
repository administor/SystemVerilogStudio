
// Directed (no-z3) UVM test: builds the standard env and starts the directed
// sequence. Selected via +UVM_TESTNAME=directed_test (the top module calls the
// no-argument run_test()).
class directed_test extends uvm_test;
  `uvm_component_utils(directed_test)
  env e;
  directed_seq seq;

  function new(string name = "directed_test", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    e   = env::type_id::create("env", this);
    seq = directed_seq::type_id::create("directed_seq");
  endfunction

  virtual task run_phase(uvm_phase phase);
    phase.raise_objection(this);
    seq.start(e.a.seq);
    #5000;                       // let the last read transaction complete
    phase.drop_objection(this);
  endtask
endclass
