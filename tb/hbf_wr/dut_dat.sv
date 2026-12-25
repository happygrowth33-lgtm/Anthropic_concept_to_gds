// The write path as the layout has it, hbf_wr_ctl, hbf_wr_way and hbf_dat, for the bench of hbf_wr_core: ports of hbf_wr_core and hbf_cmd
// together. The commands that the bench gives for hbf_boot (bc_*) go over its narrow link to hbf_boot_dat.
`default_nettype none
module dut_dat
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG = 7, parameter int BLK_LG = 10, parameter int LB_W = 6, parameter int UN_LG = 6, parameter int CM_LG = 10, parameter int OID_W = 12,
    parameter int WAY = 1
) (
    input  wire         clk, rst_n,
    output logic        wr_idle, idle,
    input  wire  [7:0]  cfg_max_units, cfg_max_prog, cfg_max_erase,
    input  wire  [31:0] cfg_t_collect,
    input  wire         cfg_severe, stop, flush,
    input  wire  [3:0]  aw_valid, w_valid, b_ready,
    output logic [3:0]  aw_ready, w_ready, b_valid,
    input  wire  [3:0][ID_W-1:0] aw_id,
    input  wire  [3:0][ADDR_W-1:0] aw_addr,
    input  wire  [3:0][7:0] aw_len,
    input  wire  [3:0][USER_W-1:0] aw_user,
    input  wire  [3:0][511:0] w_data,
    output logic [3:0][ID_W-1:0] b_id,
    output logic [3:0][2:0] b_resp,
    output logic [3:0][USER_W-1:0] b_user,
    input  wire         pw_valid,
    input  wire  [PAGE_W-1:0] pw_page,
    input  wire  [PL_LG:0] pw_tag,
    output logic        pw_hit, pw_part, inv_valid, inv_block,
    output logic [PAGE_W-1:0] inv_page,
    output logic        wb_valid,
    input  wire         wb_ready,
    output logic [2:0]  wb_op,
    output logic [LB_W+PL_LG-1:0] wb_block,
    output logic [BLK_LG-1:0] wb_page,
    input  wire         wa_valid, wa_erase,
    input  wire  [3:0]  wa_status,
    input  wire  [2:0]  wa_info,
    input  wire  [PB_W-1:0] wa_phys,
    input  wire  [NEXT_W-1:0] wa_next,
    input  wire         ib_valid,
    output logic        ib_ready,
    input  wire  [LB_W+PL_LG-1:0] ib_block,
    output logic [31:0] st_units, st_pages, st_erases,
    // hbf_dat
    output logic        fw_valid,
    input  wire         fw_ready,
    output logic [PL_LG:0] fw_tag,
    output logic [4:0]  fw_pair,
    output logic [1:0]  fw_there,
    output logic [1:0][511:0] fw_data,
    output logic [(1<<PL_LG)-1:0] wr_busy, np_idle_o,
    input  wire  [(1<<PL_LG)-1:0] rd_lat, rd_pend, np_data, np_idle, np_fail,
    input  wire         er_valid,
    output logic        er_ready, ed_valid, ed_fail,
    input  wire  [PL_LG-1:0] er_plane, lp_plane,
    input  wire  [PB_W-1:0] er_phys,
    output logic [PL_LG-1:0] ed_plane,
    input  wire         lp_req,
    output logic        lp_gnt, we_valid,
    input  wire         we_ready,
    output event_t      we_event,
    input  wire  [1:0]  rc_valid, rd_valid, rd_free, bc_valid,
    output logic [1:0]  rc_ready, bc_ready,
    input  wire  [1:0][2:0] rc_op, rc_lvl, bc_op,
    input  wire  [1:0][PL_LG-1:0] rc_plane, rd_plane, bc_plane,
    input  wire  [1:0][PAGE_W-PL_LG-1:0] rc_row,
    input  wire  [1:0][4:0] rd_beat,
    input  wire  [1:0][PB_W+BLK_LG-1:0] bc_row,
    output logic [1:0]  mp_valid, ev_valid,
    output logic [1:0][LB_W+PL_LG-1:0] mp_block, ev_block,
    output logic [1:0][BLK_LG-1:0] mp_page,
    input  wire  [1:0][PB_W-1:0] mr_phys,
    output logic [1:0][PB_W-1:0] ev_phys,
    output logic [1:0]  nc_valid, nd_valid, nd_free, ni_valid,
    input  wire  [1:0]  nc_ready, nr_ready, nq_valid, ev_ready,
    output logic [1:0][2:0] nc_op, nc_lvl,
    output logic [1:0][PL_LG-1:0] nc_plane, nd_plane, ni_plane,
    output logic [1:0][PB_W+BLK_LG-1:0] nc_row,
    output logic [1:0][4:0] nd_beat, ni_beat,
    output logic [2*CW_W-1:0] ni_data
);
    logic [WAY:0][3:0]  cd_v, dc_v;
    logic [WAY:0][511:0] cd_data;
    logic [WAY:0][UN_LG+7:0] cd_bt;
    logic [WAY:0][UN_LG+PL_LG:0] cd_fq;
    logic [WAY:0][PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go;
    logic [WAY:0][PL_LG-1:0] cd_rel;
    logic [WAY:0][UN_LG-1:0] dc_fd;
    logic [WAY:0][UN_LG+1:0] dc_rp;
    hbf_wr_ctl #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .CM_LG(CM_LG), .OID_W(OID_W)) u_ctl (
        .cd_v(cd_v[0]), .cd_data(cd_data[0]), .cd_bt(cd_bt[0]), .cd_fq(cd_fq[0]), .cd_go(cd_go[0]), .cd_rel(cd_rel[0]),
        .dc_v(dc_v[0]), .dc_fd(dc_fd[0]), .dc_rp(dc_rp[0]), .*);
    for (genvar i = 0; i < WAY; i++) begin : way
        hbf_wr_way #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_way (.clk, .rst_n,
            .cd_v_i(cd_v[i]), .cd_data_i(cd_data[i]), .cd_bt_i(cd_bt[i]), .cd_fq_i(cd_fq[i]), .cd_go_i(cd_go[i]), .cd_rel_i(cd_rel[i]),
            .dc_v_o(dc_v[i]), .dc_fd_o(dc_fd[i]), .dc_rp_o(dc_rp[i]),
            .cd_v_o(cd_v[i+1]), .cd_data_o(cd_data[i+1]), .cd_bt_o(cd_bt[i+1]), .cd_fq_o(cd_fq[i+1]), .cd_go_o(cd_go[i+1]), .cd_rel_o(cd_rel[i+1]),
            .dc_v_i(dc_v[i+1]), .dc_fd_i(dc_fd[i+1]), .dc_rp_i(dc_rp[i+1]));
    end

    // a command of hbf_boot: first the planes (BL_LOOK), then the command, each with its answer
    typedef enum logic [2:0] {K_IDLE, K_LOOK, K_CMD, K_END, K_GAP} k_t;
    k_t                 k;
    logic               bl_v, bu_ack;
    bl_op_t             bl_op;
    logic [PC_W-1:0]    bl_d;
    bl_msg_t            m;
    wire                s = bc_valid[1];
    always_comb begin
        m      = '0;
        m.side = bc_valid;
        m.pair = 7'(bc_plane[s] >> 1);
        m.op   = bc_op[s];
        m.blk  = bc_row[s][BLK_LG +: PB_W];
        m.page = 10'(bc_row[s][BLK_LG-1:0]);
    end
    assign bc_ready = k == K_END && bu_ack ? bc_valid : '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            k    <= K_IDLE;
            bl_v <= 1'b0;
        end else begin
            bl_v  <= 1'b0;
            bl_d  <= PC_W'(m);
            bl_op <= k == K_IDLE ? BL_LOOK : BL_CMD;
            case (k)
                K_IDLE: if (bc_valid != '0) begin k <= K_LOOK; bl_v <= 1'b1; end
                K_LOOK: if (bu_ack) k <= K_CMD;
                K_CMD:  begin k <= K_END; bl_v <= 1'b1; end
                K_END:  if (bu_ack) k <= K_GAP;
                default: k <= K_IDLE;
            endcase
        end

    hbf_dat #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG)) u_dat (
        .ck_th_i(clk), .ck_th_o(), .pins_rst_n(), .own(1'b0), .bu_left(), .bu_v(), .bu_d(), .bu_idle(), .bu_data(), .bu_fail(), .bu_rdy(), .bu_calm(),
        .bq_own(), .bq_sel(), .bq_data('0),
        .cd_v(cd_v[WAY]), .cd_data(cd_data[WAY]), .cd_bt(cd_bt[WAY]), .cd_fq(cd_fq[WAY]), .cd_go(cd_go[WAY]), .cd_rel(cd_rel[WAY]),
        .dc_v(dc_v[WAY]), .dc_fd(dc_fd[WAY]), .dc_rp(dc_rp[WAY]), .*);
endmodule
`default_nettype wire
