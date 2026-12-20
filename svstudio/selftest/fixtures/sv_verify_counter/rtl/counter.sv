// Synchronous up/down/load counter — DUT for the SV Studio self-test
// verification fixture. Pure synthesizable RTL (no UVM dependency) so it
// compiles and runs under Icarus Verilog (iverilog), the only simulator
// available in this sandbox.
//
//   cmd = 0 -> hold      q <= q
//   cmd = 1 -> load      q <= load_val
//   cmd = 2 -> increment q <= q + 1
//   cmd = 3 -> decrement q <= q - 1
module counter #(
    parameter int WIDTH = 8
) (
    input  logic             clk,
    input  logic             rst_n,
    input  logic [1:0]       cmd,
    input  logic [WIDTH-1:0] load_val,
    output logic [WIDTH-1:0] q
);
    logic [WIDTH-1:0] q_r;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            q_r <= {WIDTH{1'b0}};
        end else begin
            case (cmd)
                2'd1:    q_r <= load_val;
                2'd2:    q_r <= q_r + 1'b1;
                2'd3:    q_r <= q_r - 1'b1;
                default: q_r <= q_r;
            endcase
        end
    end

    assign q = q_r;
endmodule
