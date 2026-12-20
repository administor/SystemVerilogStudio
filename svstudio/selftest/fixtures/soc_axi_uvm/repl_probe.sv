module repl #(parameter N=4) (input logic clk, input logic [N-1:0] gnt, output logic [N-1:0] mask);
  always_ff @(posedge clk) begin
    for (int i=0;i<N;i++) if (gnt[i]) begin
      mask <= {N{i{1'b1}}} >> i;
      break;
    end
  end
endmodule
