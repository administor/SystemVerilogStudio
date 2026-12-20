// Verification package for the counter DUT.
//
// This is a deliberately lightweight, iverilog-compatible "UVM-lite"
// environment: it uses SystemVerilog classes for the stimulus transaction and
// the scoreboard reference model, but avoids constructs iverilog does not
// support well (virtual interfaces, mailboxes, fork/join, queues, `rand`
// randomization, or class-member initializers). DUT signal driving lives in
// the top module; the classes here are pure verification logic.
//
// Compare with ../uart_uvm (a full UVM project) which requires a
// UVM-capable simulator (Questa/VCS/Verilator). That project cannot run under
// iverilog; this fixture is the runnable stand-in for THIS sandbox.
package tb_pkg;
    parameter int WIDTH = 8;

    // ---- Stimulus transaction (LCG-based, no std::randomize) -------------
    class trans;
        bit [1:0]       cmd;
        bit [WIDTH-1:0] data;
        bit [31:0]      seed;

        function new();
            seed = 32'd987654321;
        endfunction

        function bit [31:0] lcg();
            seed = seed * 32'd1103515245 + 32'd12345;
            return seed;
        endfunction

        function void randomize();
            bit [31:0] r;
            r = lcg();
            cmd = r[1:0];
            r = lcg();
            data = r[WIDTH-1:0];
        endfunction
    endclass

    // ---- Scoreboard: reference model + checker --------------------------
    class scoreboard;
        bit [WIDTH-1:0] model;
        int             pass;
        int             fail;

        function new();
            model = 0;
            pass  = 0;
            fail  = 0;
        endfunction

        function void reset();
            model = 0;
            pass  = 0;
            fail  = 0;
        endfunction

        // Apply the command to the reference model, then compare with the
        // DUT output captured one cycle later.
        function void update(
            input bit [1:0]       cmd,
            input bit [WIDTH-1:0] data,
            input bit [WIDTH-1:0] actual
        );
            bit [WIDTH-1:0] expected;
            case (cmd)
                2'd1:    expected = data;
                2'd2:    expected = model + 1'b1;
                2'd3:    expected = model - 1'b1;
                default: expected = model;
            endcase
            if (expected !== actual) begin
                $display("FAIL @ cmd=%0d data=%0h expected=%0h actual=%0h",
                         cmd, data, expected, actual);
                fail = fail + 1;
            end else begin
                pass = pass + 1;
            end
            model = expected;
        endfunction

        function void report();
            $display("SCOREBOARD: pass=%0d fail=%0d", pass, fail);
            if (fail == 0) $display("VERIFICATION PASSED");
            else           $display("VERIFICATION FAILED");
        endfunction
    endclass
endpackage
