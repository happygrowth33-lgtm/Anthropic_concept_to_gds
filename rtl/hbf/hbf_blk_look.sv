// hbf_blk_look: the questions to the block table that must be answered after a fixed time.
// Each has a copy of just the bits it needs, in a RAM whose read port is its own; the engine
// writes all copies together with the table. A read and a write of the same word in the
// same cycle: the RAM is not read, the new word goes past it.
//
//   lk  flags of a block for the read path                       next cycle
//   mp  where is this page                                       2 cycles
//   ue  a page is lost: is the block given up for it             next cycle, and noted for the engine
`default_nettype none
module hbf_blk_look
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire  [1:0]                      cfg_lost_limit,

    input  wire                             lk_valid,
    input  wire  [PAGE_W-BLK_LG-1:0]        lk_block,
    output logic                            lk_retired,
    output logic                            lk_over,
    output logic                            lk_blank,
    input  wire  [1:0]                      ue_valid,
    input  wire  [1:0][PAGE_W-1:0]          ue_page,
    output logic [1:0]                      ue_retire,
    input  wire  [1:0]                      mp_valid,
    input  wire  [1:0][LB_W+PL_LG-1:0]      mp_block,
    input  wire  [1:0][BLK_LG-1:0]          mp_page,
    output logic [1:0][PB_W-1:0]            mr_phys,

    // lost pages for the engine
    output logic [1:0]                      uq_valid,
    input  wire  [1:0]                      uq_ready,
    output logic [1:0][LB_W+PL_LG-1:0]      uq_block,
    output logic [1:0][BLK_LG-1:0]          uq_page,
    output logic [1:0]                      uq_retire,  // the host has been told that the block is lost
    input  wire  [(1<<PL_LG)-1:0]           dry,        // plane without a spare block

    // writes of the engine to the table: one entry per cycle, address = {block of the plane, plane}
    input  wire                             map_we,
    input  wire  [LB_W+PL_LG-1:0]           map_wa,
    input  wire  map_t                      map_wd,
    input  wire                             ue_we,
    input  wire  [LB_W+PL_LG-1:0]           ue_wa,
    input  wire  [2:0]                      ue_wd,

    // RAMs: 2**(LB_W+PL_LG) x 3 {retired, over, blank}; per channel 2**(LB_W+PL_LG-1) x 26 {keep, next, phys, old}
    // and x 3 {not at rest, lost pages}
    output logic                            fl_re,
    output logic [LB_W+PL_LG-1:0]           fl_ra,
    input  wire  [2:0]                      fl_rd,
    output logic [1:0]                      mpl_re,
    output logic [1:0][LB_W+PL_LG-2:0]      mpl_ra,
    input  wire  [1:0][25:0]                mpl_rd,
    output logic [1:0]                      ueb_re,
    output logic [1:0][LB_W+PL_LG-2:0]      ueb_ra,
    input  wire  [1:0][2:0]                 ueb_rd
);
    localparam int B_W = LB_W + PL_LG;
    localparam int H_W = PAGE_W - BLK_LG;       // block number of the read path; what is above B_W is outside the capacity

    function automatic logic outside(input logic [H_W-1:0] blk);
        return blk != {{(H_W-B_W){1'b0}}, blk[B_W-1:0]};
    endfunction

    // ------------------------------------------------------------ flags
    logic       lk_hit, lk_byp, lk_out;
    logic [2:0] lk_new, lk_f;
    assign lk_hit = map_we && map_wa == lk_block[B_W-1:0];
    assign fl_re  = lk_valid && !lk_hit;
    assign fl_ra  = lk_block[B_W-1:0];
    always_ff @(posedge clk) if (lk_valid) begin
        lk_byp <= lk_hit;
        lk_new <= {map_wd.retired, map_wd.over, map_wd.blank};
        lk_out <= outside(lk_block);
    end
    assign lk_f       = lk_byp ? lk_new : fl_rd;
    assign lk_retired = lk_f[2] || lk_out;
    assign lk_over    = lk_f[1] && !lk_out;
    assign lk_blank   = lk_f[0] && !lk_out;

    for (genvar c = 0; c < 2; c++) begin : ch
        // -------------------------------------------------------- where is the page
        typedef struct packed {logic keep; logic [NEXT_W-1:0] next; logic [PB_W-1:0] phys, old;} loc_t;
        logic               mp_hit, mp_byp;
        loc_t               mp_new, mp_e;
        logic [BLK_LG-1:0]  pg1, pg2;
        assign mp_hit    = map_we && map_wa == mp_block[c];
        assign mpl_re[c] = mp_valid[c] && !mp_hit;
        assign mpl_ra[c] = {mp_block[c][B_W-1:PL_LG], mp_block[c][PL_LG-1:1]};
        always_ff @(posedge clk) begin
            mp_byp <= mp_hit;
            mp_new <= {map_wd.keep, map_wd.next, map_wd.phys, map_wd.old};
            mp_e   <= mp_byp ? mp_new : mpl_rd[c];
            pg1    <= mp_page[c];
            pg2    <= pg1;
        end
        assign mr_phys[c] = mp_e.keep && NEXT_W'(pg2) >= mp_e.next ? mp_e.old : mp_e.phys;

        // -------------------------------------------------------- lost pages
        logic               ue_v, ue_hit, ue_byp, ue_dry, u_rdy;
        logic [2:0]         ue_new, ue_f;
        logic [H_W-1:0]     ue_blk;
        logic [B_W-1:0]     ue_b;
        logic [BLK_LG-1:0]  ue_pg;
        assign ue_blk    = {ue_page[c][PAGE_W-1:PL_LG+BLK_LG], ue_page[c][PL_LG-1:0]};
        assign ue_hit    = ue_we && ue_wa == ue_blk[B_W-1:0];
        assign ueb_re[c] = ue_valid[c] && !ue_hit;
        assign ueb_ra[c] = {ue_blk[B_W-1:PL_LG], ue_blk[PL_LG-1:1]};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) ue_v <= 1'b0;
            else        ue_v <= ue_valid[c] && !outside(ue_blk);
        always_ff @(posedge clk) begin
            ue_byp <= ue_hit;
            ue_new <= ue_wd;
            ue_dry <= dry[ue_blk[PL_LG-1:0]];
            ue_b   <= ue_blk[B_W-1:0];
            ue_pg  <= ue_page[c][PL_LG +: BLK_LG];
        end
        assign ue_f = ue_byp ? ue_new : ueb_rd[c];
        // Given up only if the engine is sure to hear of it: with its list full the page counts as lost, nothing more.
        assign ue_retire[c] = ue_v && !ue_f[2] && ue_dry && u_rdy && cfg_lost_limit != 2'd0
                              && {1'b0, ue_f[1:0]} + 3'd1 >= {1'b0, cfg_lost_limit};
        hbf_fifo #(.W(B_W + BLK_LG + 1), .LG(3)) u_uq (
            .clk, .rst_n, .i_valid(ue_v), .i_ready(u_rdy), .i_data({ue_retire[c], ue_pg, ue_b}),
            .o_valid(uq_valid[c]), .o_ready(uq_ready[c]), .o_data({uq_retire[c], uq_page[c], uq_block[c]}));
    end
endmodule
`default_nettype wire
