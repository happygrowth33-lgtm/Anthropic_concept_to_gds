module compare(input [1:0] x, output mismatch);
  wire [1:0] src, dst;
  BUFx3_ASAP7_75t_R src_place21200 (.A(x[0]), .Y(src[0]));
  BUFx6f_ASAP7_75t_R dst_place21200 (.A(x[0]), .Y(dst[0]));
  BUFx3_ASAP7_75t_R src_place21218 (.A(x[1]), .Y(src[1]));
  BUFx6f_ASAP7_75t_R dst_place21218 (.A(x[1]), .Y(dst[1]));
  assign mismatch = |(src ^ dst);
endmodule
