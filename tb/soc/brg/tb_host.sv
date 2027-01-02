// The host link alone, between the AXI4 master and the model of the network in host.cpp. Here only the rules of the interfaces, which the program cannot
// see between two clock edges.
`default_nettype none
module tb_host (
    input  wire          clk, rst_n, die, cut,
    input  wire          aw_valid, w_valid, b_ready, ar_valid, r_ready, si_ready, so_valid, w_last,
    input  wire  [7:0]   aw_id, ar_id, aw_len, ar_len,
    input  wire  [47:0]  aw_addr, ar_addr,
    input  wire  [2:0]   aw_size, ar_size,
    input  wire  [1:0]   aw_burst, ar_burst,
    input  wire  [511:0] w_data,
    input  wire  [63:0]  w_strb,
    input  wire  [639:0] so_d,
    output logic         aw_ready, w_ready, b_valid, ar_ready, r_valid, r_last, si_valid, so_ready, err, idle,
    output logic [7:0]   b_id, r_id,
    output logic [1:0]   b_resp, r_resp,
    output logic [511:0] r_data,
    output logic [639:0] si_d
);
    logic [633:0] s;
    assign si_d = 640'(s);
    host_link u_dut (.clk, .rst_n, .die, .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_size, .aw_burst, .w_valid, .w_ready, .w_data, .w_strb, .w_last, .b_valid, .b_ready, .b_id, .b_resp,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_size, .ar_burst, .r_valid, .r_ready, .r_id, .r_data, .r_resp, .r_last, .si_valid, .si_d(s), .si_ready, .so_valid, .so_d(so_d[633:0]), .so_ready, .err, .cut, .idle, .link(32'h1234_5678), .again());

    logic [1:0] was;
    initial was = '0;
    always @(posedge clk) was <= {was[0], rst_n};
    wire live = rst_n && was == '1;
    a_b:    assert property (@(posedge clk) disable iff (!live) b_valid && !b_ready && !cut |=> cut || b_valid && $stable({b_id, b_resp}));
    a_r:    assert property (@(posedge clk) disable iff (!live) r_valid && !r_ready && !cut |=> cut || r_valid && $stable({r_id, r_resp, r_last, r_data}));
    a_si:   assert property (@(posedge clk) disable iff (!live) si_valid && !si_ready |=> si_valid && $stable(s));
    a_rst:  assert property (@(posedge clk) !rst_n && !was[0] |-> !b_valid && !r_valid && !si_valid && !aw_ready && !w_ready && !ar_ready);      // AXI4 A3.1.2: valid low in reset
    a_so:   assert property (@(posedge clk) disable iff (!live) so_ready);                              // packets for the host link always have their place
    a_okay: assert property (@(posedge clk) disable iff (!live) (b_valid |-> b_resp == 2'b00 || b_resp == 2'b10) and (r_valid |-> r_resp == 2'b00 || r_resp == 2'b10));
endmodule
`default_nettype wire
