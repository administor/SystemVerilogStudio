// Top-level testbench for the counter DUT.
//
// Driving strategy (race-free under iverilog):
//   * apply a command on posedge i
//   * sample the DUT output on posedge i+1  (NBA settles q by then)
// The counter's always_ff latches cmd via NBA, so the output for command i is
// observable exactly one edge later — matching the scoreboard's reference
// model stepping.
module top;
    logic             clk = 0;
    logic             rst_n = 0;
    logic [1:0]       cmd = 0;
    logic [7:0]       load_val = 0;
    logic [7:0]       q;

    counter #(.WIDTH(8)) dut (
        .clk(clk), .rst_n(rst_n), .cmd(cmd),
        .load_val(load_val), .q(q)
    );

    import tb_pkg::*;

    // VCD waveform for the waveform viewer (gtkwave/surfer).
    initial begin
        $dumpfile("wave.vcd");
        $dumpvars(0, top);
    end

    // Clock generation.
    always #5 clk = ~clk;

    initial begin
        trans      t;
        scoreboard sb;
        int        n;
        t  = new();
        sb = new();
        n  = 300;

        // Reset.
        rst_n = 0;
        repeat (2) @(posedge clk);
        rst_n = 1;
        @(posedge clk);
        sb.reset();

        // Stimulus + checking loop.
        // Each command is applied via NBA and latched by the DUT on the next
        // rising edge; we sample q one edge later (#1 lets the DUT's NBA-
        // updated q settle). We then revert cmd to HOLD so the DUT does not
        // re-process the same command on the following edge.
        for (int i = 0; i < n; i++) begin
            t.randomize();
            @(posedge clk);
            cmd     <= t.cmd;
            load_val <= t.data;
            @(posedge clk);
            #1;
            sb.update(t.cmd, t.data, q);
            cmd <= 0;
        end

        sb.report();
        $finish;
    end
endmodule
