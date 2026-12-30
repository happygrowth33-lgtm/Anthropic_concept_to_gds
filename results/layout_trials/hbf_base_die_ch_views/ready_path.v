// Timing-only harness. Two point-to-point connections from the placed channel.
// Other ports intentionally omitted. No behavioral change to either child.
module ready_path(input clk);
  wire own, tb_ready;
  hbf_boot launch(.clk(clk),.own(own),.tb_ready(tb_ready));
  hbf_blk response(.clk(clk),.own(own),.tb_ready(tb_ready));
endmodule
