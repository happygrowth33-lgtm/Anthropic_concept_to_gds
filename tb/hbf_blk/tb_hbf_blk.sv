// The block management by itself. Python drives every input (drv) after a falling edge and finds in mon_i and mon_o
// what stood at all pins at the rising edge before. What it needs to know of the inside is the order of the steps.
// CORE is where it looks; with a finished netlist in hbf_blk and the RTL beside it dut.u_rtl.u_core, see run.py
`ifndef CORE
`define CORE dut.u_core
`endif
`default_nettype none
module tb_hbf_blk
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 3,
    parameter int LB_W   = 3,
    parameter int SPARES = 2
) (
    input  wire         rst_n,
    input  wire         misuse,     // 1: the assertions about the write path are off, its mistakes get their answers
    output logic [511:0] bm_data
);
`include "fields.svh"
    logic clk;                                  // driven by Python; as a port it would begin with a random value, a 1 is an edge at time 0
    initial clk = 1'b0;
    always @(posedge misuse) $assertoff;
    always @(negedge misuse) $asserton;

    logic [$bits(in_t)-1:0]  drv, mon_i;
    logic [$bits(out_t)-1:0] mon_o;
    in_t    i;
    out_t   o;
    assign i = in_t'(drv);
    always @(posedge clk) begin
        mon_i <= drv;
        mon_o <= o;
    end
    initial begin
        drv   = '0;
        mon_i = '0;
        mon_o = '0;
    end

    hbf_blk #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES)) dut (
        .clk, .rst_n, .idle(o.idle),
        .cfg_wls(i.cfg_wls), .cfg_keep(i.cfg_keep), .cfg_rd_limit(i.cfg_rd_limit), .cfg_lost_limit(i.cfg_lost_limit),
        .lk_valid(i.lk_valid), .lk_block(i.lk_block), .lk_retired(o.lk_retired), .lk_over(o.lk_over), .lk_blank(o.lk_blank),
        .ue_valid(i.ue_valid), .ue_page(i.ue_page), .ue_retire(o.ue_retire),
        .mp_valid(i.mp_valid), .mp_block(i.mp_block), .mp_page(i.mp_page), .mr_phys(o.mr_phys),
        .ev_valid(i.ev_valid), .ev_ready(o.ev_ready), .ev_block(i.ev_block), .ev_phys(i.ev_phys),
        .wb_valid(i.wb_valid), .wb_ready(o.wb_ready), .wb_op(i.wb_op), .wb_block(i.wb_block), .wb_page(i.wb_page),
        .wa_valid(o.wa_valid), .wa_status(o.wa_status), .wa_info(o.wa_info), .wa_phys(o.wa_phys), .wa_erase(o.wa_erase), .wa_next(o.wa_next),
        .er_valid(o.er_valid), .er_ready(i.er_ready), .er_plane(o.er_plane), .er_phys(o.er_phys),
        .ed_valid(i.ed_valid), .ed_plane(i.ed_plane), .ed_fail(i.ed_fail),
        .ib_valid(o.ib_valid), .ib_ready(i.ib_ready), .ib_block(o.ib_block),
        .ad_valid(i.ad_valid), .ad_ready(o.ad_ready), .ad_op(i.ad_op), .ad_a(i.ad_a), .ad_b(i.ad_b), .ad_zones(i.ad_zones),
        .ad_done(o.ad_done), .ad_dop(o.ad_dop), .ad_status(o.ad_status), .ad_busy(o.ad_busy), .ad_left(o.ad_left), .ad_stop(i.ad_stop),
        .bm_req(i.bm_req), .bm_idx(i.bm_idx), .bm_ack(o.bm_ack), .bm_data,
        .bq_req(i.bq_req), .bq_block(i.bq_block), .bq_ack(o.bq_ack), .bq_map(o.bq_map), .bq_phy(o.bq_phy),
        .own(i.own), .tb_valid(i.tb_valid), .tb_ready(o.tb_ready), .tb_we(i.tb_we), .tb_sel(i.tb_sel), .tb_addr(i.tb_addr),
        .tb_wdata(i.tb_wdata), .tb_rvalid(o.tb_rvalid), .tb_rdata(o.tb_rdata), .walk(i.walk), .walk_done(o.walk_done), .tab_dirty(o.tab_dirty),
        .lv_valid(o.lv_valid), .lv_ready(i.lv_ready), .lv_event(o.lv_event),
        .st_pec_sum(o.st_pec_sum), .st_pec_max(o.st_pec_max), .st_avg(o.st_avg), .st_retired(o.st_retired), .st_bad(o.st_bad),
        .st_spare_min(o.st_spare_min));

    assign o.st       = `CORE.u_eng.st;
    assign o.kind     = `CORE.u_eng.kind;
    assign o.s_b      = `CORE.u_eng.b;
    assign o.s_bo     = `CORE.u_eng.b_o;
    assign o.s_p      = `CORE.u_eng.p;
    assign o.s_pg     = `CORE.u_eng.pg;
    assign o.s_second = `CORE.u_eng.second;
    assign o.s_phys   = `CORE.u_eng.o_phys;
    // the settings as the engine sees them: a decision is judged by those of its own cycle
    assign o.s_cfg    = {`CORE.cfg_wls, `CORE.cfg_keep, `CORE.cfg_lost_limit, `CORE.cfg_rd_limit};

    // The tables have to survive a reset: nothing is written while it lasts.
    // verilator lint_off SYNCASYNCNET
    always @(posedge clk) if (!rst_n) r_still: assert (!(`CORE.map_we || `CORE.pst_we || `CORE.plr_we || `CORE.rdc_we != '0));
    // verilator lint_on SYNCASYNCNET
endmodule
`default_nettype wire
