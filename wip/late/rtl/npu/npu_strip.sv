// npu_strip: one HBF channel on the compute die behind its flash end, 648 um wide. Blocks and wires, no logic of its own.
//
//   npu_flash_end (npu_rd_core in the benches of the engine): read lanes, page buffers
//                tile A (turned over) | 4 segments with its activations and the wires to the middle
//                npu_edge_a                        weights and results of tile A
//                npu_mid_core                      staging, activation function, station on the chain
//                npu_edge_b                        weights and results of tile B, sums
//                tile B               | 4 segments with its activations and the wires to HBM
//                                     | npu_hbm_end
//   npu_spine, at the left over the whole height: clock and reset
// Both tiles show their weight edge to the middle. The chain of channels passes from strip to strip through the middle.
`default_nettype none
// in the layout the blocks are macros of the size of the product and have no parameters
`ifdef HARD_MACROS
 `define NPU_P(p)
`else
 `define NPU_P(p) #p
`endif
module npu_strip import eng_pkg::*; #(
    parameter int NCH     = 16,
    parameter int ROWS    = 32,                 // a multiple of 4
    parameter int XA_W    = 12,
    parameter int PART_LG = 7,
    parameter int HA_W    = 20,
    parameter int HAD_W   = HM_W,
    parameter int FIFO_LG = 9,
    parameter int BUF_LG  = 5,
    localparam int CH_W   = $clog2(NCH),
    localparam int CF_W   = 2 + HA_W + 1 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W,
    localparam int UM_W   = 136,
    localparam int DM_W   = 328
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [CH_W-1:0]     ch_i,           // number of this strip, one more than that of the strip before it; the dispatcher gives 0
    output logic [CH_W-1:0]     ch_o,
    input  wire                 last_i,         // from the strip behind it: 0; 1 where the chain ends
    output logic                last_o,
    output logic                clk_f,          // clock and reset of the flash end
    output logic                rst_f_n,
    input  wire  [CF_W-1:0]     cfg_i,          // settings, see eng_channel
    output logic [CF_W-1:0]     cfg_o,
    // chain
    input  wire  [3:0]          dn_v_i,
    input  wire  [3:0][ROW_W-1:0] dn_row_i,
    input  wire  [3:0][XB_W-1:0] dn_addr_i,
    input  wire  [3:0][71:0]    dn_data_i,
    input  wire                 cm_v_i,
    input  wire  [1:0]          cm_op_i,        // op_t; a macro has no types
    input  wire  [CM_W-1:0]     cm_d_i,
    output logic [3:0]          up_v_o,
    output logic [3:0][Q_W-1:0] up_q_o,
    output logic [3:0][ROW_W-1:0] up_row_o,
    output logic [3:0][XB_W-1:0] up_addr_o,
    output logic [3:0][71:0]    up_data_o,
    output logic [EV_W-1:0]     ev_o,
    input  wire                 gn_i,           // a part has come from flash in all channels; the first strip makes the event itself
    output logic [3:0]          dn_v_o,
    output logic [3:0][ROW_W-1:0] dn_row_o,
    output logic [3:0][XB_W-1:0] dn_addr_o,
    output logic [3:0][71:0]    dn_data_o,
    output logic                cm_v_o,
    output logic [1:0]          cm_op_o,
    output logic [CM_W-1:0]     cm_d_o,
    input  wire  [3:0]          up_v_i,
    input  wire  [3:0][Q_W-1:0] up_q_i,
    input  wire  [3:0][ROW_W-1:0] up_row_i,
    input  wire  [3:0][XB_W-1:0] up_addr_i,
    input  wire  [3:0][71:0]    up_data_i,
    input  wire  [EV_W-1:0]     ev_i,
    output logic                gn_o,
    // joint with the flash end, the same wires as between two segments of activations
    input  wire  [3:0]          ul_v_i,         // words from flash, one valid bit per lane
    input  wire  [2047:0]       ul_d_i,
    input  wire  [UM_W-1:0]     um_i,           // [3:0] places for orders given back by the lanes, [11:4] answers for copies
    output logic                dl_v_o,         // free: the writes to flash need only the narrow wires
    output logic [2047:0]       dl_d_o,
    output logic [DM_W-1:0]     dm_o,           // [39:0] {word taken, order valid, first page, pages of a lane}, [170:40] for copies {data, kind}
    // copies between flash and HBM, see npu_hbm_end and chan_port
    output logic                fw_valid,       // the word stands at hw_data
    input  wire                 fw_ready,
    input  wire  [2:0]          cu_k,
    input  wire  [127:0]        cu_d,
    output logic                cu_ready,
    output logic [7:0]          cs,
    // HBM and store, see npu_hbm_end
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HAD_W-1:0]    hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HAD_W-1:0]    hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data,
    output logic                pw_valid,
    input  wire                 pw_ready,
    output logic [PS_W-1:0]     pw_addr,
    output logic [511:0]        pw_data,
    output logic                pr_valid,
    input  wire                 pr_ready,
    output logic [PS_W-1:0]     pr_addr,
    input  wire                 pd_valid,
    input  wire  [511:0]        pd_data,
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [TOK_W-1:0]    o_token,
    output logic [GD_W+1:0]     o_index,
    output logic                o_last,
    output logic [7:0][31:0]    o_data,
    // events
    output logic [1:0]          ev_tile
);
    localparam int NS_ = 4, R = ROWS / NS_;
    localparam int TAG_W = 2 + Q_W, SG_W = TAG_W + 6 + 7 + XA_W + 7, FC_W = 1 + 22 + 16, HR_W = 1 + HM_W, RQ_W = 2 + PS_W + 128;
    // between the segments: [t] tile, [s] on the side of the middle of segment s
    logic [1:0][NS_:0][3:0]             xw_v;
    logic [1:0][NS_:0][3:0][4:0]        xw_row;
    logic [1:0][NS_:0][3:0][XA_W-3:0]   xw_addr;
    logic [1:0][NS_:0][3:0][71:0]       xw_data;
    logic [1:0][NS_:0][3:0]             ul_v;
    logic [1:0][NS_:0][3:0][511:0]      ul_d;
    logic [1:0][NS_:0][UM_W-1:0]        um;
    logic [1:0][NS_:0]                  dl_v;
    logic [1:0][NS_:0][2047:0]          dl_d;
    logic [1:0][NS_:0][DM_W-1:0]        dm;
    logic [1:0][ROWS-1:0]               x_re;
    logic [1:0][ROWS-1:0][XA_W-1:0]     x_raddr;
    logic [1:0][ROWS-1:0][71:0]         x_rdata;

    // tiles and the cores at their weight edges
    logic [1:0]             sv, sr, w_valid, w_ready, y_valid;
    logic [1:0]             s32, t_s32, t_gnt, t_rst_n;    // stand still, from the core at the weight edge of each tile
    logic [1:0][5:0]        t_groups;
    logic [1:0][SG_W-1:0]   sd;                 // {tag, group, units, x, tokens}
    logic [1:0][2047:0]     w_data;
    logic [1:0][3:0][7:0][57:0] y_data;
    yr_t  [1:0]             y_side;
    // these cores and the middle
    logic [1:0]             sg_valid, sg_ready, y_room, rv, rr;
    logic [1:0][SG_W-1:0]   sg;
    yr_t  [1:0]             rs;
    logic [1:0][3:0][7:0][57:0] rows;
    logic [1:0][3:0]        m_xw_v;
    logic [1:0][3:0][4:0]   m_xw_row;
    logic [1:0][3:0][XA_W-3:0] m_xw_addr;
    logic [1:0][3:0][71:0]  m_xw_data;

    // ------------------------------------------------------------- clock and reset
    logic [1:0][3:0]      ck_s, rn_s;
    logic [1:0]           ck_t;
    logic                 ck_a, rn_a, ck_b, rn_b, ck_m, rn_m, ck_h, rn_h;
    logic [1:0][3:0][1:0] grp;
    npu_spine u_spine (.ck_f(clk_f), .rn_f(rst_f_n), .*);

    // ------------------------------------------------------------- both ends
    logic [11:0]     a_um;                      // {answers for copies, places for orders given back}
    assign ul_v[0][NS_] = ul_v_i;
    assign ul_d[0][NS_] = ul_d_i;
    assign um[0][NS_]   = um_i;
    assign dl_v_o       = dl_v[0][NS_];
    assign dl_d_o       = dl_d[0][NS_];
    assign dm_o         = dm[0][NS_];
    npu_hbm_end `NPU_P((.HA_W(HA_W), .HAD_W(HAD_W), .BUF_LG(BUF_LG))) u_end (
        .hw_v(dl_v[1][NS_]), .hw_d(dl_d[1][NS_]), .dm(dm[1][NS_]), .ul_v(ul_v[1][NS_]), .hd_d(ul_d[1][NS_]), .um(um[1][NS_]), .clk(ck_h), .rst_n(rn_h), .*);

    // ------------------------------------------------------------- tiles and the segments beside them
    for (genvar t = 0; t < 2; t++) begin : tile
        for (genvar s = 0; s < NS_; s++) begin : seg
            npu_act_seg `NPU_P((.ROWS(R), .XA_W(XA_W), .UM_W(UM_W), .DM_W(DM_W))) u_act (.clk(ck_s[t][s]), .rst_n(rn_s[t][s]), .grp(grp[t][s]),
                .xw_v_i(xw_v[t][s]), .xw_row_i(xw_row[t][s]), .xw_addr_i(xw_addr[t][s]), .xw_data_i(xw_data[t][s]),
                .xw_v_o(xw_v[t][s+1]), .xw_row_o(xw_row[t][s+1]), .xw_addr_o(xw_addr[t][s+1]), .xw_data_o(xw_data[t][s+1]),
                .ul_v_i(ul_v[t][s+1]), .ul_d_i(ul_d[t][s+1]), .um_i(um[t][s+1]), .ul_v_o(ul_v[t][s]), .ul_d_o(ul_d[t][s]), .um_o(um[t][s]),
                .dl_v_i(dl_v[t][s]), .dl_d_i(dl_d[t][s]), .dm_i(dm[t][s]), .dl_v_o(dl_v[t][s+1]), .dl_d_o(dl_d[t][s+1]), .dm_o(dm[t][s+1]),
                .x_re(x_re[t][s*R +: R]), .x_raddr(x_raddr[t][s*R +: R]), .x_rdata(x_rdata[t][s*R +: R]));
        end
        logic [TAG_W-1:0] s_tag, y_tag;
        logic [5:0]       s_grp, y_grp;
        logic [6:0]       s_units, s_tok, y_row;
        logic [XA_W-1:0]  s_x;
        assign {s_tag, s_grp, s_units, s_x, s_tok} = sd[t];
        assign y_side[t] = {y_tag[Q_W:0], y_grp, y_row[ROW_W-1:0]};
        mac_tile_fp4_core `NPU_P((.ROWS(ROWS), .XA_W(XA_W), .TAG_W(TAG_W))) u_mac (
            .clk(ck_t[t]), .rst_n(t_rst_n[t]), .cfg_s32(t_s32[t]), .seg_valid(sv[t]), .seg_ready(sr[t]), .seg_tag(s_tag), .seg_first(s_grp), .seg_groups(t_groups[t]),
            .seg_units(s_units), .seg_x(s_x), .seg_tok(s_tok),
            .x_req(), .x_gnt(t_gnt[t]), .x_re(x_re[t]), .x_raddr(x_raddr[t]), .x_rdata(x_rdata[t]),
            .w_valid(w_valid[t]), .w_ready(w_ready[t]), .w_data(w_data[t]),
            .y_valid(y_valid[t]), .y_tag, .y_grp, .y_row, .y_data(y_data[t]));
    end

    // ------------------------------------------------------------- middle
    logic [2:0]    cb_k, cm_k;                  // copies, on their way up: behind npu_edge_b, behind npu_mid_core
    logic [127:0]  cb_d, cm_d;
    logic [7:0]    cs_m;                        // and down, behind npu_mid_core
    logic          hw_mark;
    logic          i_valid, i_go, a_put, a_room, hw_load, hw_go, wb_pop, hd_seen, rd_valid, rd_ready, er_valid, er_ready;
    logic [2047:0] by_i, by_o;
    logic [FC_W-1:0] fc;
    logic [HR_W-1:0] hr;
    logic [RQ_W-1:0] rq;
    logic [2:0]    credit;
    logic [GD_W:0] cfg_gd;
    rd_t           rd;
    logic [PS_W-1:0] er_addr;                    // what the sums ask of the store
    npu_edge_a `NPU_P((.ROWS(ROWS), .XA_W(XA_W))) u_a (.clk(ck_a), .rst_n(rn_a),
        .f_v(ul_v[0][0]), .f_d(ul_d[0][0]), .dl_v_o(dl_v[0][0]), .dl_d_o(dl_d[0][0]), .dm_o(dm[0][0]), .um_i(um[0][0][11:0]), .xw_v_o(xw_v[0][0]), .xw_row_o(xw_row[0][0]), .xw_addr_o(xw_addr[0][0]), .xw_data_o(xw_data[0][0]),
        .sg_valid_o(sv[0]), .sg_ready_i(sr[0]), .sg_o(sd[0]), .w_valid(w_valid[0]), .w_ready(w_ready[0]), .w_data(w_data[0]), .y_valid(y_valid[0]), .y_side(y_side[0]), .y_data(y_data[0]),
        .s32_i(s32[0]), .cfg_s32(t_s32[0]), .seg_groups(t_groups[0]), .x_gnt(t_gnt[0]), .t_rst_n(t_rst_n[0]),
        .i_valid, .i_go, .i_data(by_i), .a_put, .a_room, .sg_valid_i(sg_valid[0]), .sg_ready_o(sg_ready[0]), .sg_i(sg[0]), .y_room(y_room[0]),
        .r_valid(rv[0]), .r_ready(rr[0]), .r_side(rs[0]), .r_data(rows[0]), .fc_i(fc), .cu_k_i(cm_k), .cu_d_i(cm_d), .um_o(a_um),
        .xw_v_i(m_xw_v[0]), .xw_row_i(m_xw_row[0]), .xw_addr_i(m_xw_addr[0]), .xw_data_i(m_xw_data[0]), .ev_tile(ev_tile[0]));
    npu_mid_core `NPU_P((.NCH(NCH), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG))) u_mid (
        .xw_v(m_xw_v), .xw_row(m_xw_row), .xw_addr(m_xw_addr), .xw_data(m_xw_data), .hw_v(hw_go), .hw_c(hw_mark), .hd_v(hd_seen),
        .fc_credit(a_um[3:0]), .cs_i(a_um[11:4]), .cs_o(cs_m), .cu_k_i(cb_k), .cu_d_i(cb_d), .cu_k_o(cm_k), .cu_d_o(cm_d),
        .r_valid(rv), .r_ready(rr), .r_side(rs), .r_data(rows), .pr_valid(er_valid), .pr_ready(er_ready), .pr_addr(er_addr), .clk(ck_m), .rst_n(rn_m), .*);
    npu_edge_b `NPU_P((.ROWS(ROWS), .XA_W(XA_W), .FIFO_LG(FIFO_LG), .BUF_LG(BUF_LG))) u_b (.clk(ck_b), .rst_n(rn_b), .cfg_gd,
        .hw_v_o(dl_v[1][0]), .hw_d(dl_d[1][0]), .hd_v(ul_v[1][0][0]), .hd_d(ul_d[1][0]), .dm_o(dm[1][0]), .cr_i(um[1][0][132:130]), .so_credit(um[1][0][129]), .pd_v(um[1][0][128]), .pd_d(um[1][0][127:0]), .cu_k_i(um[1][0][135:133]),
        .xw_v_o(xw_v[1][0]), .xw_row_o(xw_row[1][0]), .xw_addr_o(xw_addr[1][0]), .xw_data_o(xw_data[1][0]),
        .sg_valid_o(sv[1]), .sg_ready_i(sr[1]), .sg_o(sd[1]), .w_valid(w_valid[1]), .w_ready(w_ready[1]), .w_data(w_data[1]), .y_valid(y_valid[1]), .y_side(y_side[1]), .y_data(y_data[1]),
        .s32_i(s32[1]), .cfg_s32(t_s32[1]), .seg_groups(t_groups[1]), .x_gnt(t_gnt[1]), .t_rst_n(t_rst_n[1]),
        .i_data(by_o), .hw_load, .hw_v_i(hw_go), .hw_c_i(hw_mark), .cu_k_o(cb_k), .cu_d_o(cb_d), .cs_i(cs_m), .wb_pop, .hd_v_o(hd_seen), .sg_valid_i(sg_valid[1]), .sg_ready_o(sg_ready[1]), .sg_i(sg[1]), .y_room(y_room[1]),
        .r_valid(rv[1]), .r_ready(rr[1]), .r_side(rs[1]), .r_data(rows[1]), .hr_i(hr), .rq_i(rq), .cr_o(credit),
        .xw_v_i(m_xw_v[1]), .xw_row_i(m_xw_row[1]), .xw_addr_i(m_xw_addr[1]), .xw_data_i(m_xw_data[1]), .rd_valid, .rd_ready, .rd, .pr_valid(er_valid), .pr_ready(er_ready), .pr_addr(er_addr), .ev_tile(ev_tile[1]));

`ifndef SYNTHESIS
    // The writes pass up to six registers on their way to a memory. No tile may ask for a word that is still among them.
    /* verilator lint_off SYNCASYNCNET */
    for (genvar t = 0; t < 2; t++) begin : fresh
        for (genvar r = 0; r < ROWS; r++) begin : row
            logic late;
            always_comb begin
                late = 1'b0;
                for (int b = 0; b < 4; b++) begin
                    late |= m_xw_v[t][b] && int'(m_xw_row[t][b]) == r && {m_xw_addr[t][b], 2'(b)} == x_raddr[t][r];
                    for (int s = 0; s <= r / R + 1; s++) late |= xw_v[t][s][b] && int'(xw_row[t][s][b]) == r && {xw_addr[t][s][b], 2'(b)} == x_raddr[t][r];
                end
            end
            a_there: assert property (@(posedge clk) disable iff (!rst_n) !(x_re[t][r] && late));
        end
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`undef NPU_P
`default_nettype wire
