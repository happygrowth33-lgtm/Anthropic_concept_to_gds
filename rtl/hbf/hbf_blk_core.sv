// hbf_blk_core: the logic of the block management, without its memories: look-ups with a fixed time,
// read counters, and the engine that does the rest. Ports as hbf_blk, and the RAMs.
`default_nettype none
module hbf_blk_core
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int SPARES = 4,
    parameter int ZB_LG  = 1
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            idle,
    input  wire  [1:0]                      cfg_wls,
    input  wire                             cfg_keep,
    input  wire  [RDC_W-1:0]                cfg_rd_limit,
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
    input  wire  [1:0]                      ev_valid,
    output logic [1:0]                      ev_ready,
    input  wire  [1:0][LB_W+PL_LG-1:0]      ev_block,
    input  wire  [1:0][PB_W-1:0]            ev_phys,

    input  wire                             wb_valid,
    output logic                            wb_ready,
    input  wire  [2:0]                      wb_op,
    input  wire  [LB_W+PL_LG-1:0]           wb_block,
    input  wire  [BLK_LG-1:0]               wb_page,
    output logic                            wa_valid,
    output logic [3:0]                      wa_status,
    output logic [2:0]                      wa_info,
    output logic [PB_W-1:0]                 wa_phys,
    output logic                            wa_erase,
    output logic [NEXT_W-1:0]               wa_next,
    output logic                            er_valid,
    input  wire                             er_ready,
    output logic [PL_LG-1:0]                er_plane,
    output logic [PB_W-1:0]                 er_phys,
    input  wire                             ed_valid,
    input  wire  [PL_LG-1:0]                ed_plane,
    input  wire                             ed_fail,
    output logic                            ib_valid,
    input  wire                             ib_ready,
    output logic [LB_W+PL_LG-1:0]           ib_block,

    input  wire                             ad_valid,
    output logic                            ad_ready,
    input  wire  [1:0]                      ad_op,
    input  wire  [ZN_W-1:0]                 ad_a,
    input  wire  [ZN_W-1:0]                 ad_b,
    input  wire  [ZONES-1:0]                ad_zones,
    output logic                            ad_done,
    output logic [1:0]                      ad_dop,
    output logic [3:0]                      ad_status,
    output logic                            ad_busy,
    output logic [15:0]                     ad_left,
    input  wire                             ad_stop,
    input  wire                             bm_req,
    input  wire  [7:0]                      bm_idx,
    output logic                            bm_ack,
    output logic [511:0]                    bm_data,
    input  wire                             bq_req,
    input  wire  [LB_W+PL_LG-1:0]           bq_block,
    output logic                            bq_ack,
    output map_t                            bq_map,
    output phy_t                            bq_phy,

    input  wire                             own,
    input  wire                             tb_valid,
    output logic                            tb_ready,
    input  wire                             tb_we,
    input  wire                             tb_sel,
    input  wire  [LB_W+PL_LG:0]             tb_addr,
    input  wire  [39:0]                     tb_wdata,
    output logic                            tb_rvalid,
    output logic [39:0]                     tb_rdata,
    input  wire                             walk,
    output logic                            walk_done,
    output logic                            tab_dirty,

    output logic                            lv_valid,
    input  wire                             lv_ready,
    output event_t                          lv_event,
    output logic [31:0]                     st_pec_sum,
    output logic [15:0]                     st_pec_max,
    output logic [31:0]                     st_avg,
    output logic [15:0]                     st_retired,
    output logic [15:0]                     st_bad,
    output logic [2:0]                      st_spare_min,

    // memories; every read takes one cycle, a word is never read and written in the same cycle
    output logic                            map_re,         // map_t, {block, plane}; the engine's
    output logic [LB_W+PL_LG-1:0]           map_ra,
    input  wire  map_t                      map_rd,
    output logic                            map_we,         // and, in parts, of the copies fl and mpl
    output logic [LB_W+PL_LG-1:0]           map_wa,
    output map_t                            map_wd,
    output logic                            fl_re,          // {retired, over, blank}
    output logic [LB_W+PL_LG-1:0]           fl_ra,
    input  wire  [2:0]                      fl_rd,
    output logic [1:0]                      mpl_re,         // {keep, next, phys, old}, one per core-die channel
    output logic [1:0][LB_W+PL_LG-2:0]      mpl_ra,
    input  wire  [1:0][25:0]                mpl_rd,
    output logic [1:0]                      ueb_re,         // {not at rest, lost pages}, one per core-die channel
    output logic [1:0][LB_W+PL_LG-2:0]      ueb_ra,
    input  wire  [1:0][2:0]                 ueb_rd,
    output logic                            ue_we,
    output logic [LB_W+PL_LG-1:0]           ue_wa,
    output logic [2:0]                      ue_wd,
    output logic                            pst_re,         // physical blocks, {number, plane}
    output logic [PB_W+PL_LG-1:0]           pst_ra,
    input  wire  [PEC_W+4:0]                pst_rd,
    output logic                            pst_we,
    output logic [PB_W+PL_LG-1:0]           pst_wa,
    output logic [PEC_W+4:0]                pst_wd,
    output logic                            plr_re,         // planes
    output logic [PL_LG-1:0]                plr_ra,
    input  wire  [LB_W+4*PB_W+2:0]          plr_rd,
    output logic                            plr_we,
    output logic [PL_LG-1:0]                plr_wa,
    output logic [LB_W+4*PB_W+2:0]          plr_wd,
    output logic [1:0]                      rdc_re,         // read counters, {number, plane >> 1}, one per core-die channel
    output logic [1:0][PB_W+PL_LG-2:0]      rdc_ra,
    input  wire  [1:0][RDC_W-1:0]           rdc_rd,
    output logic [1:0]                      rdc_we,
    output logic [1:0][PB_W+PL_LG-2:0]      rdc_wa,
    output logic [1:0][RDC_W-1:0]           rdc_wd
);
    localparam int B_W = LB_W + PL_LG;

    logic [1:0]             uq_valid, uq_ready, uq_retire, ov_valid, ov_ready, x_req, x_gnt, c_idle;
    logic [1:0][B_W-1:0]    uq_block, ov_block;
    logic [1:0][BLK_LG-1:0] uq_page;
    logic [1:0][PB_W-1:0]   ov_phys;
    logic [(1<<PL_LG)-1:0]  dry;
    logic                   x_we, e_idle;
    logic [PB_W+PL_LG-2:0]  x_addr;
    logic [RDC_W-1:0]       x_wdata;
    logic [15:0]            st_good;

    hbf_blk_look #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W)) u_look (.*);
    hbf_blk_eng  #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .ZB_LG(ZB_LG)) u_eng (
        .*, .idle(e_idle), .x_rdata(rdc_rd));
    for (genvar c = 0; c < 2; c++) begin : ch
        hbf_blk_rdc #(.PL_LG(PL_LG), .LB_W(LB_W)) u_rdc (
            .clk, .rst_n, .cfg_rd_limit, .idle(c_idle[c]),
            .ev_valid(ev_valid[c]), .ev_ready(ev_ready[c]), .ev_block(ev_block[c]), .ev_phys(ev_phys[c]),
            .ov_valid(ov_valid[c]), .ov_ready(ov_ready[c]), .ov_block(ov_block[c]), .ov_phys(ov_phys[c]),
            .x_req(x_req[c]), .x_we, .x_addr, .x_wdata, .x_gnt(x_gnt[c]),
            .rdc_re(rdc_re[c]), .rdc_ra(rdc_ra[c]), .rdc_rd(rdc_rd[c]),
            .rdc_we(rdc_we[c]), .rdc_wa(rdc_wa[c]), .rdc_wd(rdc_wd[c]));
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) idle <= 1'b0;
        else        idle <= e_idle && (&c_idle);

    // ------------------------------------------------------------ average, one bit of the quotient per cycle
    logic [15:0]    good_q, rem, dn;                    // rem < dn always, so one bit more is enough for the difference
    logic [31:0]    sum_q, quo;
    logic [4:0]     step;
    logic           run_q;
    logic [16:0]    dif;
    assign dif = {rem, quo[31]} - {1'b0, dn};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            run_q  <= 1'b0;
            step   <= '0;
            st_avg <= '0;
            sum_q  <= '0;
            good_q <= '0;
        end else begin
            if (!run_q) begin
                run_q  <= sum_q != st_pec_sum || good_q != st_good;     // something has changed
                sum_q  <= st_pec_sum;
                good_q <= st_good;
                step   <= '0;
            end else begin
                step   <= step + 1'b1;
                if (step == '1) begin
                    run_q  <= 1'b0;
                    st_avg <= good_q == '0 ? '0 : {quo[30:0], !dif[16]};
                end
            end
        end
    always_ff @(posedge clk)
        if (!run_q) begin
            rem <= '0;
            quo <= st_pec_sum;
            dn  <= st_good;
        end else begin
            rem <= dif[16] ? {rem[14:0], quo[31]} : dif[15:0];
            quo <= {quo[30:0], !dif[16]};
        end
endmodule
`default_nettype wire
