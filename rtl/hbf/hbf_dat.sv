// hbf_dat: all of a channel that stands at the core dies beside hbf_rd_core, in one core of the layout, 210 x 804 um:
// hbf_wr_dat (data memory of the write path, planes, encoders), hbf_cmd (the only one that talks to the core dies) and
// hbf_boot_dat (the wide end of the narrow link of hbf_boot).
//
// The memories fill the upper 690 um, the logic stands below them. What comes in or leaves at the upper edge therefore goes
// through one register there; pairs of valid and ready through hbf_way_vr. Every output of the lower edge comes out of a
// register but np_idle_o (one gate behind it), every input goes into one but rc_*; nc_ready only decides about the last stage
// of the commands.
//   mp_*, mr_phys   the question goes to hbf_blk one cycle after hbf_cmd has it, the answer to hbf_cmd two cycles after it is
//                   here: MR_WAY = cycles from mp_valid to mr_phys at the pins of this module
//   np_*            one register, as if hbf_pins had one stage more on the way back
//   nc_*            one stage behind hbf_cmd, as if hbf_pins had one stage more for the commands (data may overtake them)
// The registers of the die below the strip get their clock from here: ck_th only passes, pins_rst_n rises with it.
`default_nettype none
module hbf_dat
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6,
    parameter int MR_WAY = 2,
    parameter int WB_WAIT = 13                  // rd_lat answers to wr_busy after so many cycles at most, 13 is the last value for 4 bits per plane
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             ck_th_i,
    output logic [1:0]                      ck_th_o,
    output logic [1:0]                      pins_rst_n,
    input  wire  [7:0]                      cfg_max_prog,
    input  wire  [7:0]                      cfg_max_erase,

    // hbf_wr_ctl, by way of hbf_wr_way
    input  wire  [3:0]                      cd_v,
    input  wire  [511:0]                    cd_data,
    input  wire  [UN_LG+7:0]                cd_bt,
    input  wire  [UN_LG+PL_LG:0]            cd_fq,
    input  wire  [PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go,
    input  wire  [PL_LG-1:0]                cd_rel,
    output logic [3:0]                      dc_v,
    output logic [UN_LG-1:0]                dc_fd,
    output logic [UN_LG+1:0]                dc_rp,

    // hbf_rd_core
    output logic                            fw_valid,
    input  wire                             fw_ready,
    output logic [PL_LG:0]                  fw_tag,
    output logic [4:0]                      fw_pair,
    output logic [1:0]                      fw_there,
    output logic [1:0][511:0]               fw_data,
    output logic [(1<<PL_LG)-1:0]           wr_busy,
    input  wire  [(1<<PL_LG)-1:0]           rd_lat,
    input  wire  [(1<<PL_LG)-1:0]           rd_pend,
    input  wire  [1:0]                      rc_valid,
    output logic [1:0]                      rc_ready,
    input  wire  [1:0][2:0]                 rc_op,
    input  wire  [1:0][2:0]                 rc_lvl,
    input  wire  [1:0][PL_LG-1:0]           rc_plane,
    input  wire  [1:0][PAGE_W-PL_LG-1:0]    rc_row,
    input  wire  [1:0]                      rd_valid,
    input  wire  [1:0]                      rd_free,
    input  wire  [1:0][PL_LG-1:0]           rd_plane,
    input  wire  [1:0][4:0]                 rd_beat,
    output logic [(1<<PL_LG)-1:0]           np_idle_o,
    output logic                            bq_own,     // own, when it counts here: what the core dies send is not for the read path
    output logic [4:0]                      bq_sel,
    input  wire  [71:0]                     bq_data,

    // hbf_blk, hbf_boot, hbf_mgt
    input  wire                             er_valid,
    output logic                            er_ready,
    input  wire  [PL_LG-1:0]                er_plane,
    input  wire  [PB_W-1:0]                 er_phys,
    output logic                            ed_valid,
    output logic                            ed_fail,
    output logic [PL_LG-1:0]                ed_plane,
    output logic [1:0]                      mp_valid,
    output logic [1:0][LB_W+PL_LG-1:0]      mp_block,
    output logic [1:0][BLK_LG-1:0]          mp_page,
    input  wire  [1:0][PB_W-1:0]            mr_phys,
    output logic [1:0]                      ev_valid,
    input  wire  [1:0]                      ev_ready,
    output logic [1:0][LB_W+PL_LG-1:0]      ev_block,
    output logic [1:0][PB_W-1:0]            ev_phys,
    input  wire                             lp_req,
    input  wire  [PL_LG-1:0]                lp_plane,
    output logic                            lp_gnt,
    input  wire                             own,        // 1: the core dies belong to hbf_boot
    input  wire                             bl_v,       // narrow link of hbf_boot, see hbf_boot_pkg and hbf_boot_dat
    input  wire  bl_op_t                    bl_op,
    input  wire  [PC_W-1:0]                 bl_d,
    output logic                            bu_ack,
    output logic [1:0]                      bu_left,
    output logic                            bu_v,
    output logic [PC_W-1:0]                 bu_d,
    output logic [1:0]                      bu_idle,
    output logic [1:0]                      bu_data,
    output logic [1:0]                      bu_fail,
    output logic [1:0]                      bu_rdy,
    output logic                            bu_calm,
    output logic                            idle,       // of hbf_cmd
    output logic                            we_valid,
    input  wire                             we_ready,
    output event_t                          we_event,
    output logic [31:0]                     st_pages,
    output logic [31:0]                     st_erases,

    // core dies
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    input  wire  [1:0]                      nr_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][2:0]                 nc_lvl,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     nc_row,
    output logic [1:0]                      nd_valid,
    output logic [1:0]                      nd_free,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    input  wire  [1:0]                      nq_valid,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    output logic [1:0]                      ni_valid,
    output logic [1:0][PL_LG-1:0]           ni_plane,
    output logic [1:0][4:0]                 ni_beat,
    output logic [2*CW_W-1:0]               ni_data     // the same wires for both core-die channels
);
    localparam int NP = 1 << PL_LG;
    localparam int LP = LB_W + PL_LG;

    assign ck_th_o = {2{ck_th_i}};
    logic               up;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {pins_rst_n, up} <= '0;
        else        {pins_rst_n, up} <= {{2{up}}, 1'b1};

    // ------------------------------------------------------------ registers at the upper edge (t_*: seen from below)
    logic [7:0]         t_prog, t_erase;
    logic               t_lp_req, t_lp_gnt, t_idle, t_ed_valid, t_ed_fail;
    logic [1:0]         t_mp_valid, mp_none;    // the inverse: a register of hbf_cmd gets t_mp_valid as well, and the synthesis would make
                                                // one of the two, 780 um below the pin
    logic [1:0][LP-1:0] t_mp_block;
    logic [1:0][BLK_LG-1:0] t_mp_page;
    logic [1:0][PB_W-1:0] t_mr_phys, m_mr_phys;
    logic [PL_LG-1:0]   t_lp_plane, t_ed_plane, m_lp_plane, q_lp_plane;
    logic               m_lp_req, q_lp_req;
    logic [31:0]        t_pages, t_erases;
    logic               t_own, t_bl_v, t_bu_ack, t_bu_v, t_bu_calm;
    bl_op_t             t_bl_op;
    logic [PC_W-1:0]    t_bl_d, t_bu_d;
    logic [1:0]         t_bu_left, t_bu_idle, t_bu_data, t_bu_fail, t_bu_rdy;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {t_lp_req, m_lp_req, q_lp_req, lp_gnt, idle, ed_valid, mp_none} <= {6'd0, 2'b11};
        else        {t_lp_req, m_lp_req, q_lp_req, lp_gnt, idle, ed_valid, mp_none} <= {lp_req, t_lp_req, m_lp_req, t_lp_gnt, t_idle && nc_valid == '0, t_ed_valid, ~t_mp_valid};
    assign mp_valid = ~mp_none;
    always_ff @(posedge clk) begin
        {t_prog, t_erase}       <= {cfg_max_prog, cfg_max_erase};
        {t_lp_plane, m_lp_plane, q_lp_plane} <= {lp_plane, t_lp_plane, m_lp_plane};
        {ed_plane, ed_fail}     <= {t_ed_plane, t_ed_fail};
        {mp_block, mp_page}     <= {t_mp_block, t_mp_page};
        {t_mr_phys, m_mr_phys}  <= {mr_phys, t_mr_phys};
        {st_pages, st_erases}   <= {t_pages, t_erases};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {t_own, bq_own} <= '1;              // after a reset the core dies belong to hbf_boot
            {t_bl_v, bu_ack, bu_v, bu_left, bu_calm} <= '0;
        end else begin
            {t_own, bq_own} <= {own, t_own};
            {t_bl_v, bu_ack, bu_v, bu_left, bu_calm} <= {bl_v, t_bu_ack, t_bu_v, t_bu_left, t_bu_calm};
        end
    always_ff @(posedge clk) begin
        {t_bl_op, t_bl_d} <= {bl_op, bl_d};
        {bu_d, bu_idle, bu_data, bu_fail, bu_rdy} <= {t_bu_d, t_bu_idle, t_bu_data, t_bu_fail, t_bu_rdy};
    end

    // valid and ready: a stage at the edge and one below
    logic               a_er_valid, a_er_ready, t_er_valid, t_er_ready, t_we_valid, t_we_ready;
    logic [PL_LG+PB_W-1:0] a_er, t_er;
    event_t             t_we_event;
    logic [1:0]         a_ev_valid, a_ev_ready, b_ev_valid, b_ev_ready, t_ev_valid, t_ev_ready;
    logic [1:0][LP-1:0] t_ev_block;
    logic [1:0][PB_W-1:0] t_ev_phys;
    hbf_way_vr #(.W(PL_LG + PB_W)) u_er_t (.clk, .rst_n, .i_valid(er_valid), .i_ready(er_ready), .i_data({er_plane, er_phys}),
                                           .o_valid(a_er_valid), .o_ready(a_er_ready), .o_data(a_er));
    hbf_way_vr #(.W(PL_LG + PB_W)) u_er_b (.clk, .rst_n, .i_valid(a_er_valid), .i_ready(a_er_ready), .i_data(a_er),
                                           .o_valid(t_er_valid), .o_ready(t_er_ready), .o_data(t_er));
    hbf_way_vr #(.W($bits(event_t))) u_we_t (.clk, .rst_n, .i_valid(t_we_valid), .i_ready(t_we_ready), .i_data(t_we_event),
                                             .o_valid(we_valid), .o_ready(we_ready), .o_data(we_event));
    for (genvar c = 0; c < 2; c++) begin : ev
        logic [LP+PB_W-1:0] a, b;               // one beside hbf_cmd, one on the way, one at the edge
        hbf_way_vr #(.W(LP + PB_W)) u_b (.clk, .rst_n, .i_valid(t_ev_valid[c]), .i_ready(t_ev_ready[c]), .i_data({t_ev_block[c], t_ev_phys[c]}),
                                         .o_valid(b_ev_valid[c]), .o_ready(b_ev_ready[c]), .o_data(b));
        hbf_way_vr #(.W(LP + PB_W)) u_m (.clk, .rst_n, .i_valid(b_ev_valid[c]), .i_ready(b_ev_ready[c]), .i_data(b),
                                         .o_valid(a_ev_valid[c]), .o_ready(a_ev_ready[c]), .o_data(a));
        hbf_way_vr #(.W(LP + PB_W)) u_t (.clk, .rst_n, .i_valid(a_ev_valid[c]), .i_ready(a_ev_ready[c]), .i_data(a),
                                         .o_valid(ev_valid[c]), .o_ready(ev_ready[c]), .o_data({ev_block[c], ev_phys[c]}));
    end

    // ------------------------------------------------------------ state of the core dies
    logic [NP-1:0]      b_data, b_idle, b_fail;
    logic [1:0]         b_nr_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {b_data, b_idle, b_nr_ready} <= '0;
        else        {b_data, b_idle, b_nr_ready} <= {np_data, np_idle, nr_ready};
    always_ff @(posedge clk) b_fail <= np_fail;

    // ------------------------------------------------------------ commands: the last stage, at the pins
    typedef struct packed {
        logic [2:0]                 op, lvl;
        logic [PL_LG-1:0]           plane;
        logic [PB_W+BLK_LG-1:0]     row;
    } nc_t;
    logic [1:0]         t_nc_valid, t_nc_ready;
    nc_t [1:0]          t_nc, n_nc;
    for (genvar c = 0; c < 2; c++) begin : nc
        hbf_way_vr #(.W($bits(nc_t))) u_b (.clk, .rst_n, .i_valid(t_nc_valid[c]), .i_ready(t_nc_ready[c]), .i_data(t_nc[c]),
                                           .o_valid(nc_valid[c]), .o_ready(nc_ready[c]), .o_data(n_nc[c]));
        assign {nc_op[c], nc_lvl[c], nc_plane[c], nc_row[c]} = n_nc[c];
    end

    // ------------------------------------------------------------ the three parts
    logic [1:0]                     wc_valid, wc_ready, wi_valid, bc_valid, bc_ready, bd_valid, bd_free, bi_valid, bi_ready;
    logic [1:0][2:0]                wc_op, bc_op, bc_lvl;
    logic [1:0][PL_LG-1:0]          wc_plane, wi_plane, bc_plane, bd_plane, bi_plane;
    logic [1:0][PB_W+BLK_LG-1:0]    wc_row, bc_row;
    logic [1:0][4:0]                wi_beat, bd_beat, bi_beat;
    logic [2*CW_W-1:0]              wi_data, bi_data;
    hbf_wr_dat #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .WB_WAIT(WB_WAIT)) u_wr (
        .clk, .rst_n, .cfg_max_prog(t_prog), .cfg_max_erase(t_erase),
        .cd_v, .cd_data, .cd_bt, .cd_fq, .cd_go, .cd_rel, .dc_v, .dc_fd, .dc_rp,
        .fw_valid, .fw_ready, .fw_tag, .fw_pair, .fw_there, .fw_data, .wr_busy, .rd_lat, .rd_pend,
        .er_valid(t_er_valid), .er_ready(t_er_ready), .er_plane(t_er[PB_W +: PL_LG]), .er_phys(t_er[PB_W-1:0]),
        .ed_valid(t_ed_valid), .ed_plane(t_ed_plane), .ed_fail(t_ed_fail),
        .lp_req(q_lp_req), .lp_plane(q_lp_plane), .lp_gnt(t_lp_gnt),
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data, .np_idle(np_idle_o), .np_fail(b_fail),
        .we_valid(t_we_valid), .we_ready(t_we_ready), .we_event(t_we_event), .st_pages(t_pages), .st_erases(t_erases));

    hbf_boot_dat #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_boot (
        .clk, .rst_n, .bl_v(t_bl_v), .bl_op(t_bl_op), .bl_d(t_bl_d), .bu_ack(t_bu_ack), .bu_left(t_bu_left), .bu_v(t_bu_v), .bu_d(t_bu_d),
        .bu_idle(t_bu_idle), .bu_data(t_bu_data), .bu_fail(t_bu_fail), .bu_rdy(t_bu_rdy), .bu_calm(t_bu_calm),
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl, .bd_valid, .bd_plane, .bd_beat, .bd_free,
        .bi_valid, .bi_ready, .bi_plane, .bi_beat, .bi_data, .bq_sel, .bq_data, .nq_valid,
        .np_idle(np_idle_o), .np_data(b_data), .np_fail(b_fail), .nr_ready(b_nr_ready));

    hbf_cmd #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .MR_LAT(MR_WAY + 3)) u_cmd (
        .clk, .rst_n, .own(bq_own), .idle(t_idle),
        .rc_valid, .rc_ready, .rc_op, .rc_plane, .rc_row, .rc_lvl, .rd_valid, .rd_plane, .rd_beat, .rd_free,
        .wc_valid, .wc_ready, .wc_op, .wc_plane, .wc_row, .wi_valid, .wi_plane, .wi_beat, .wi_data,
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl, .bd_valid, .bd_plane, .bd_beat, .bd_free,
        .bi_valid, .bi_ready, .bi_plane, .bi_beat, .bi_data,
        .mp_valid(t_mp_valid), .mp_block(t_mp_block), .mp_page(t_mp_page), .mr_phys(m_mr_phys),
        .ev_valid(t_ev_valid), .ev_ready(t_ev_ready), .ev_block(t_ev_block), .ev_phys(t_ev_phys),
        .nc_valid(t_nc_valid), .nc_ready(t_nc_ready), .nc_op({t_nc[1].op, t_nc[0].op}), .nc_plane({t_nc[1].plane, t_nc[0].plane}),
        .nc_row({t_nc[1].row, t_nc[0].row}), .nc_lvl({t_nc[1].lvl, t_nc[0].lvl}), .nd_valid, .nd_plane, .nd_beat, .nd_free,
        .ni_valid, .ni_plane, .ni_beat, .ni_data, .np_idle(b_idle), .np_idle_o);
endmodule
`default_nettype wire
