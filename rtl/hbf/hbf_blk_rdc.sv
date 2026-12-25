// hbf_blk_rdc: read counters of the physical blocks of one core-die channel. One counter per
// block in a RAM outside: read, add one, write back, one event per cycle, as long as events
// that are close to each other belong to different blocks (they do: a plane senses one page at a time).
//
// A counter that passes the limit is reported to the engine; so is every 64th read after that,
// in case the report was lost or the limit has been lowered. At the end of the scale it goes round
// in its last 64 values, so that these reports go on.
// The engine gets the RAM for one access when nothing is under way in here.
`default_nettype none
module hbf_blk_rdc
    import hbf_mgt_pkg::*;
#(
    parameter int PL_LG = 7,
    parameter int LB_W  = 6
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire  [RDC_W-1:0]            cfg_rd_limit,
    output logic                        idle,

    input  wire                         ev_valid,
    output logic                        ev_ready,
    input  wire  [LB_W+PL_LG-1:0]       ev_block,
    input  wire  [PB_W-1:0]             ev_phys,

    // too many reads: block of the host, physical block
    output logic                        ov_valid,
    input  wire                         ov_ready,
    output logic [LB_W+PL_LG-1:0]       ov_block,
    output logic [PB_W-1:0]             ov_phys,

    // engine: one access, the RAM is its own in the cycle of x_gnt
    input  wire                         x_req,
    input  wire                         x_we,
    input  wire  [PB_W+PL_LG-2:0]       x_addr,         // {physical block, plane >> 1}
    input  wire  [RDC_W-1:0]            x_wdata,
    output logic                        x_gnt,

    output logic                        rdc_re,
    output logic [PB_W+PL_LG-2:0]       rdc_ra,
    input  wire  [RDC_W-1:0]            rdc_rd,
    output logic                        rdc_we,
    output logic [PB_W+PL_LG-2:0]       rdc_wa,
    output logic [RDC_W-1:0]            rdc_wd
);
    localparam int B_W = LB_W + PL_LG;
    localparam int A_W = PB_W + PL_LG - 1;

    logic               h_v, h_go;
    logic [B_W-1:0]     h_blk, r_blk, w_blk;
    logic [PB_W-1:0]    h_phys;
    logic               r_v, w_v;               // counter comes out of the RAM; goes back in
    logic [A_W-1:0]     h_a, r_a, w_a;
    logic [RDC_W-1:0]   cnt;
    logic               o_v, o_rdy;

    hbf_fifo #(.W(B_W + PB_W), .LG(2)) u_in (
        .clk, .rst_n, .i_valid(ev_valid), .i_ready(ev_ready), .i_data({ev_block, ev_phys}),
        .o_valid(h_v), .o_ready(h_go), .o_data({h_blk, h_phys}));
    assign h_a   = {h_phys, h_blk[PL_LG-1:1]};
    assign h_go  = h_v && !x_req && !(r_v && r_a == h_a) && !(w_v && w_a == h_a);
    assign x_gnt = x_req && !r_v && !w_v;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {r_v, w_v} <= '0;
        else        {r_v, w_v} <= {h_go, r_v};
    always_ff @(posedge clk) begin
        r_a   <= h_a;
        r_blk <= h_blk;
        w_a   <= r_a;
        w_blk <= r_blk;
        cnt   <= rdc_rd;
    end

    assign rdc_re = h_go || (x_gnt && !x_we);
    assign rdc_ra = x_gnt ? x_addr : h_a;
    assign rdc_we = w_v || (x_gnt && x_we);
    assign rdc_wa = w_v ? w_a : x_addr;
    assign rdc_wd = w_v ? (&cnt ? {cnt[RDC_W-1:6], 6'd0} : cnt + 1'b1) : x_wdata;

    // cnt is the count before this read
    assign o_v = w_v && (cnt == cfg_rd_limit || (cnt > cfg_rd_limit && cnt[5:0] == '0));
    hbf_fifo #(.W(B_W + PB_W), .LG(1)) u_out (
        .clk, .rst_n, .i_valid(o_v), .i_ready(o_rdy), .i_data({w_blk, w_a[A_W-1 -: PB_W]}),
        .o_valid(ov_valid), .o_ready(ov_ready), .o_data({ov_block, ov_phys}));

    assign idle = !h_v && !r_v && !w_v && !ov_valid;
endmodule
`default_nettype wire
