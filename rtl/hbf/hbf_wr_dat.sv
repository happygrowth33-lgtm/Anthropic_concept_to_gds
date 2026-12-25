// hbf_wr_dat: the half of the write path at the core dies: data memory, planes, encoders, and reads of pages that wait.
// See hbf_wr_core, and hbf_wr_ctl for the other half.
//
// The data memory is 700 um long: a beat goes through one register on its way in, an address and the data that are read
// through one each. Everything else from hbf_wr_ctl comes a cycle behind the beats, so a page is in the memory before
// anybody hears of it.
`default_nettype none
module hbf_wr_dat
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6,
    parameter int WB_WAIT = 5                   // see hbf_wr_pln: all registers between wr_busy and rd_lat count
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire  [7:0]                      cfg_max_prog,
    input  wire  [7:0]                      cfg_max_erase,

    // hbf_wr_ctl, see there
    input  wire  [3:0]                      cd_v,
    input  wire  [511:0]                    cd_data,
    input  wire  [UN_LG+7:0]                cd_bt,
    input  wire  [UN_LG+PL_LG:0]            cd_fq,
    input  wire  [PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go,
    input  wire  [PL_LG-1:0]                cd_rel,
    output logic [3:0]                      dc_v,
    output logic [UN_LG-1:0]                dc_fd,
    output logic [UN_LG+1:0]                dc_rp,

    // read path
    output logic                            fw_valid,
    input  wire                             fw_ready,
    output logic [PL_LG:0]                  fw_tag,
    output logic [4:0]                      fw_pair,
    output logic [1:0]                      fw_there,
    output logic [1:0][511:0]               fw_data,
    output logic [(1<<PL_LG)-1:0]           wr_busy,
    input  wire  [(1<<PL_LG)-1:0]           rd_lat,
    input  wire  [(1<<PL_LG)-1:0]           rd_pend,

    // hbf_blk, hbf_boot
    input  wire                             er_valid,
    output logic                            er_ready,
    input  wire  [PL_LG-1:0]                er_plane,
    input  wire  [PB_W-1:0]                 er_phys,
    output logic                            ed_valid,
    output logic [PL_LG-1:0]                ed_plane,
    output logic                            ed_fail,
    input  wire                             lp_req,
    input  wire  [PL_LG-1:0]                lp_plane,
    output logic                            lp_gnt,

    // core dies, by way of hbf_cmd. A pair of beats belongs to one of the channels, wi_data is the same for both
    output logic [1:0]                      wc_valid,
    input  wire  [1:0]                      wc_ready,
    output logic [1:0][2:0]                 wc_op,
    output logic [1:0][PL_LG-1:0]           wc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     wc_row,
    output logic [1:0]                      wi_valid,
    output logic [1:0][PL_LG-1:0]           wi_plane,
    output logic [1:0][4:0]                 wi_beat,
    output logic [2*CW_W-1:0]               wi_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,

    // hbf_log, hbf_csr
    output logic                            we_valid,
    input  wire                             we_ready,
    output event_t                          we_event,
    output logic [31:0]                     st_pages,
    output logic [31:0]                     st_erases
);
    localparam int A_W  = UN_LG + 5;            // {page, pair of beats}
    localparam int IF_W = UN_LG + PB_W + LB_W + BLK_LG;
    localparam int RL   = 3;                    // cycles from the address to the data

    // ------------------------------------------------------------ from and to hbf_wr_ctl
    logic                       pln_idle, ld_idle, fw_idle, pl_room, fd_valid, rp_valid, go_valid, go_erase, rel_valid;
    logic [UN_LG-1:0]           fd_unit, rp_unit, go_unit;
    logic [1:0]                 rp_kind, dm_we;
    logic [LB_W+BLK_LG+PL_LG-1:0] go_page;
    logic [PB_W-1:0]            go_phys;
    logic [PL_LG-1:0]           rel_plane;
    logic [511:0]               dm_wdata;
    logic [A_W-1:0]             dm_waddr;
    logic [1:0][3:0]            cv;                         // two registers, for the data memory one
    logic [1:0][UN_LG+7:0]      bt;
    logic [1:0][UN_LG+PL_LG:0]  fq;
    logic [1:0][PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] go;
    logic [1:0][PL_LG-1:0]      rel;
    logic [3:0]                 dv;
    logic [UN_LG-1:0]           d_fd;
    logic [UN_LG+1:0]           d_rp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {cv, dm_we, dv, dc_v} <= '0;
        else begin
            cv    <= {cv[0], cd_v};
            dm_we <= {2{cd_v[0]}} & {cd_bt[0], !cd_bt[0]};
            dv    <= {rp_valid, fd_valid, pl_room, pln_idle && ld_idle && fw_idle && cv == '0};
            dc_v  <= dv;
        end
    always_ff @(posedge clk) begin
        if (cd_v[0]) dm_wdata <= cd_data;
        bt            <= {bt[0], cd_bt};
        fq            <= {fq[0], cd_fq};
        go            <= {go[0], cd_go};
        rel           <= {rel[0], cd_rel};
        {d_fd, d_rp}  <= {fd_unit, rp_unit, rp_kind};
        {dc_fd, dc_rp} <= {d_fd, d_rp};
    end
    assign dm_waddr = bt[0][A_W:1];
    assign {rel_valid, rel_plane} = {cv[1][3], rel[1]};
    assign {go_valid, go_erase, go_phys, go_unit, go_page} = {cv[1][2], go[1]};

    // ------------------------------------------------------------ planes
    logic                       ld_valid, ld_ready, ec_valid, ec_ready, if_we, if_re;
    logic [1:0]                 ld_room, ec_room;
    logic [UN_LG-1:0]           ld_unit;
    logic [PL_LG-1:0]           ld_plane, ec_plane;
    logic [BLK_LG-1:0]          ld_pg;
    logic [PB_W-1:0]            ld_phys, ec_phys;
    logic [PL_LG:0]             if_waddr, if_raddr;
    logic [IF_W-1:0]            if_wdata, if_rdata;
    hbf_wr_pln #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .WB_WAIT(WB_WAIT)) u_pln (
        .clk, .rst_n, .idle(pln_idle), .cfg_max_prog, .cfg_max_erase,
        .pl_room, .go_valid, .go_unit, .go_page, .go_phys, .go_erase, .rel_valid, .rel_plane,
        .rp_valid, .rp_unit, .rp_kind,
        .er_valid, .er_ready, .er_plane, .er_phys, .ed_valid, .ed_plane, .ed_fail, .lp_req, .lp_plane, .lp_gnt,
        .wr_busy, .rd_lat, .rd_pend, .np_idle, .np_fail,
        .ld_room, .ec_room, .ld_valid, .ld_ready, .ld_unit, .ld_plane, .ld_pg, .ld_phys, .ec_valid, .ec_ready, .ec_plane, .ec_phys,
        .wc_taken(wc_valid & wc_ready), .wc_plane,
        .in_we(if_we), .in_waddr(if_waddr), .in_wdata(if_wdata), .in_re(if_re), .in_raddr(if_raddr), .in_rdata(if_rdata),
        .we_valid, .we_ready, .we_event, .st_pages, .st_erases);
    ram_1r1w #(.AW(PL_LG+1), .DW(IF_W)) u_info (.clk, .we(if_we), .waddr(if_waddr), .wdata(if_wdata),
                                                .re(if_re), .raddr(if_raddr), .rdata(if_rdata));

    // ------------------------------------------------------------ data memory: written by the host, read page by page
    logic                       lm_re, fm_re, dr_re, dr_v;
    logic [A_W-1:0]             lm_raddr, fm_raddr, dr_a;
    logic [1:0][511:0]          dr_q, dm_rdata;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {dr_re, dr_v} <= '0;
        else        {dr_re, dr_v} <= {lm_re || fm_re, dr_re};
    always_ff @(posedge clk) begin
        if (lm_re || fm_re) dr_a <= lm_re ? lm_raddr : fm_raddr;
        if (dr_v)           dm_rdata <= dr_q;
    end
    for (genvar b = 0; b < 2; b++) begin : bank
        ram_1r1w #(.AW(A_W), .DW(512)) u_data (.clk, .we(dm_we[b]), .waddr(dm_waddr), .wdata(dm_wdata),
                                               .re(dr_re), .raddr(dr_a), .rdata(dr_q[b]));
    end
    hbf_wr_ld #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .UN_LG(UN_LG), .RL(RL)) u_ld (
        .clk, .rst_n, .idle(ld_idle), .ld_valid, .ld_ready, .ld_unit, .ld_plane, .ld_pg, .ld_phys, .ld_room,
        .ec_valid, .ec_ready, .ec_plane, .ec_phys, .ec_room, .dm_re(lm_re), .dm_raddr(lm_raddr), .dm_rdata,
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data);

    // ------------------------------------------------------------ reads of pages that wait
    logic                       fl_we, fl_re, ar_re, ar_we, bt_junk, bt_first;
    logic [PL_LG:0]             fl_waddr, fl_raddr;
    logic [UN_LG+PL_LG:0]       fl_wdata, fl_rdata;
    logic [UN_LG-1:0]           ar_raddr, ar_waddr;
    logic [5:0]                 bt_beat;
    logic [63:0]                ar_rdata, ar_bit;
    assign {bt_first, bt_junk, ar_waddr, bt_beat} = bt[1];
    assign ar_we  = cv[1][0];
    assign ar_bit = 64'd1 << bt_beat;
    hbf_wr_fw #(.PL_LG(PL_LG), .UN_LG(UN_LG), .RL(RL)) u_fw (
        .clk, .rst_n, .idle(fw_idle), .fq_valid(cv[1][1]), .fq_unit(fq[1][PL_LG+1 +: UN_LG]), .fq_tag(fq[1][PL_LG:0]), .fd_valid, .fd_unit,
        .fr_we(fl_we), .fr_waddr(fl_waddr), .fr_wdata(fl_wdata), .fr_re(fl_re), .fr_raddr(fl_raddr), .fr_rdata(fl_rdata),
        .ar_re, .ar_raddr, .ar_rdata, .ar_wr(ar_we), .ar_wunit(ar_waddr), .dm_busy(lm_re), .dm_re(fm_re), .dm_raddr(fm_raddr), .dm_rdata,
        .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data);
    ram_1r1w #(.AW(PL_LG+1), .DW(UN_LG+PL_LG+1)) u_flist (.clk, .we(fl_we), .waddr(fl_waddr), .wdata(fl_wdata),
                                                          .re(fl_re), .raddr(fl_raddr), .rdata(fl_rdata));
    hbf_ram_bw #(.AW(UN_LG), .DW(64)) u_there (.clk, .we(ar_we), .waddr(ar_waddr), .wmask(bt_first ? '1 : ar_bit), .wdata(bt_junk ? '0 : ar_bit),
                                               .re(ar_re), .raddr(ar_raddr), .rdata(ar_rdata));
endmodule
`default_nettype wire
