module compare(input [3:0] x, output mismatch);
  wire [3:0] src, dst;
  BUFx2_ASAP7_75t_R src__13169_ (.A(x[0]), .Y(src[0]));
  BUFx4_ASAP7_75t_R dst__13169_ (.A(x[0]), .Y(dst[0]));
  BUFx2_ASAP7_75t_R src__13255_ (.A(x[1]), .Y(src[1]));
  BUFx4_ASAP7_75t_R dst__13255_ (.A(x[1]), .Y(dst[1]));
  BUFx2_ASAP7_75t_R src__13262_ (.A(x[2]), .Y(src[2]));
  BUFx4_ASAP7_75t_R dst__13262_ (.A(x[2]), .Y(dst[2]));
  BUFx2_ASAP7_75t_R src__13291_ (.A(x[3]), .Y(src[3]));
  BUFx4_ASAP7_75t_R dst__13291_ (.A(x[3]), .Y(dst[3]));
  assign mismatch = |(src ^ dst);
endmodule
