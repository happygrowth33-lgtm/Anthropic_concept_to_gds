// expert_engine: the routed experts of one HBF stack.
//
//   y_t = sum over the experts e that token t has chosen on this stack:  gate * D_e . Q4( SiLU(G_e . x_t) * (U_e . x_t) )
//
//   choices ---> eng_lists --> eng_dispatch ==> chain: activation words, commands ==> eng_channel 0 ==> 1 ==> ... NCH-1
//   activations -> store ----------^   ^                                                  |   |              |
//                                      +<== chain: inputs of down parts, events <=========+<==+<== ... <=====+
//   every channel: flash -> m4_slice (HBM ring) -> eng_gather -> eng_out -> store of down results -> eng_reduce -> sums
//
// Every channel holds 1/NCH of the outputs of gate, up and down of every expert and needs all inputs. The parts of all experts
// are announced to the flash readers layers ahead (ly_*). The activations and choices of a layer may come once the sums of
// the layer before are out; layer_done says that the lists are free again.
//
// Outputs: number j of 32 in down group g of channel c is output 32 (g NCH + c) + j, and index i of 16 in gate+up group g
// is index 16 (g NCH + c) + i of the expert's hidden vector. A token without a choice on this stack gets no sum.
//
// Why it does not lock up. E is the oldest expert with an unfinished part.
//   1. All parts before E have left the ring. E, and what comes between its halves, are two experts at most: they fit, so its weights arrive.
//   2. A lot with its spaces always finishes once its weights are there: its down inputs have a place from the start, a group starts only
//      if its results have one, nothing on the chain waits, commands are counted, and lots of one expert follow each other.
//   3. The background maker follows the order of the flash. The lots that hold its spaces belong to E, to experts before it or to resident ones,
//      whose weights are always there. So it reaches E and gets spaces for every lot of E; the live maker cannot take them.
// What is left are the reader of the sums and the memories.
`default_nettype none
module expert_engine import eng_pkg::*; #(
    parameter int NCH     = 16,                 // 2, 4, 8 or 16
    parameter int ROWS    = 32,                 // tokens of a lot, at most 32; a group must last at least so many cycles
    parameter int BANK_LG = 5,
    parameter int SLOT_LG = 6,
    parameter int XA_W    = 12,
    parameter int PART_LG = 7,                  // 128 parts: a ring of half a layer holds 96 of them
    parameter int HA_W    = 20,
    parameter int FIFO_LG = 9,
    parameter int HAD_W   = HM_W,
    parameter int BUF_LG  = 5,
    parameter int C_LG    = 3                   // lines on their way from the activation store
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // model, constant
    input  wire  [E_W:0]        cfg_nf,         // experts of a layer on this stack: from flash
    input  wire  [E_W:0]        cfg_nr,         // and resident in HBM, numbered after the others
    input  wire  [G_W-1:0]      cfg_first,      // number of this stack's first expert
    input  wire  [K_W-1:0]      cfg_ktop,       // choices per token, less one
    input  wire                 cfg_s32,        // a scale per 32 weights
    input  wire  [1:0][5:0]     cfg_grps,       // [0] gate+up, [1] down: groups on a channel
    input  wire  [1:0][6:0]     cfg_units,      // see weight_stage
    input  wire  [1:0][5:0]     cfg_pad,
    input  wire  [1:0][15:0]    cfg_pages,
    input  wire  signed [5:0]   cfg_exp_i,      // binary points, see swiglu_q4 and eng_out
    input  wire  signed [5:0]   cfg_exp_o,
    input  wire  signed [5:0]   cfg_exp_d,
    // split of the memories, constant
    input  wire  [HA_W:0]       cfg_ring,       // HBM words of the ring; two experts at least
    input  wire  [HM_W-1:0]     cfg_rwords,     // HBM words from one resident expert to the next
    input  wire  [HM_W-1:0]     cfg_rdown,      // and of its gate+up part
    input  wire  [1:0][NQ-1:0]  cfg_qmask,      // spaces for the inputs of down parts: [0] live, [1] background, one each at least
    input  wire  [1:0][NS-1:0]  cfg_smask,      // the same for gate+up parts
    input  wire  [1:0]          cfg_lead,       // an expert is worked on live only if it comes at least so many parts after the one that is arriving
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,     // where they start in the activation RAMs, in lines of 4 words
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,
    // layers to come
    input  wire                 ly_valid,
    output logic                ly_ready,
    input  wire  [PG_W-1:0]     ly_page,        // first flash page on every lane
    input  wire  [HM_W-1:0]     ly_res,         // HBM address of the first resident expert
    // activations of a layer: four words of a token
    input  wire                 xw_valid,
    input  wire  [TOK_W-1:0]    xw_token,
    input  wire  [LN_W-1:0]     xw_line,
    input  wire  [3:0][71:0]    xw_data,
    // then its choices, slot 0 of a token first; a gate is BF16
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [TOK_W-1:0]    c_token,
    input  wire  [K_W-1:0]      c_slot,
    input  wire  [G_W-1:0]      c_expert,
    input  wire  [15:0]         c_gate,
    input  wire                 c_last,
    output logic                layer_done,
    // HBF
    output logic [NCH-1:0][3:0]         ar_valid,
    input  wire  [NCH-1:0][3:0]         ar_ready,
    output logic [NCH-1:0][3:0][13:0]   ar_id,
    output logic [NCH-1:0][3:0][35:0]   ar_addr,
    output logic [NCH-1:0][3:0][7:0]    ar_len,
    output logic [NCH-1:0][3:0][8:0]    ar_user,
    input  wire  [NCH-1:0][3:0]         r_valid,
    output logic [NCH-1:0][3:0]         r_ready,
    input  wire  [NCH-1:0][3:0][13:0]   r_id,
    input  wire  [NCH-1:0][3:0][511:0]  r_data,
    input  wire  [NCH-1:0][3:0][8:0]    r_user,
    // HBM, 256-byte words
    output logic [NCH-1:0]              hw_valid,
    input  wire  [NCH-1:0]              hw_ready,
    output logic [NCH-1:0][HAD_W-1:0]   hw_addr,
    output logic [NCH-1:0][2047:0]      hw_data,
    output logic [NCH-1:0]              hr_valid,
    input  wire  [NCH-1:0]              hr_ready,
    output logic [NCH-1:0][HAD_W-1:0]   hr_addr,
    input  wire  [NCH-1:0]              hd_valid,
    input  wire  [NCH-1:0][2047:0]      hd_data,
    // store of the down results, 64-byte words, in HBM or a RAM
    output logic [NCH-1:0]              pw_valid,
    input  wire  [NCH-1:0]              pw_ready,
    output logic [NCH-1:0][PS_W-1:0]    pw_addr,
    output logic [NCH-1:0][511:0]       pw_data,
    output logic [NCH-1:0]              pr_valid,
    input  wire  [NCH-1:0]              pr_ready,
    output logic [NCH-1:0][PS_W-1:0]    pr_addr,
    input  wire  [NCH-1:0]              pd_valid,
    input  wire  [NCH-1:0][511:0]       pd_data,
    // sums, FP32
    output logic [NCH-1:0]              o_valid,
    input  wire  [NCH-1:0]              o_ready,
    output logic [NCH-1:0][TOK_W-1:0]   o_token,
    output logic [NCH-1:0][GD_W+1:0]    o_index,
    output logic [NCH-1:0]              o_last,
    output logic [NCH-1:0][7:0][31:0]   o_data,
    // for the observer
    output logic [NCH-1:0][3:0]         ev_fatal,
    output logic [NCH-1:0][3:0]         ev_refresh,
    output logic [NCH-1:0][1:0]         ev_tile
);
    localparam int T_W = TOK_W + 1 + ID_W, N_W = 17 + ID_W, M_W = K_W + 1;
    logic [1:0][LN_W:0] cfg_lines;              // inputs / 64
    for (genvar k = 0; k < 2; k++) begin : lines
        assign cfg_lines[k] = cfg_s32 ? {cfg_units[k][5:0], 2'b00} : {cfg_units[k], 1'b0};
    end

    // ------------------------------------------------------------- lists and dispatcher with their RAMs
    logic l_valid, l_bank, l_done, q_tre, q_twe, q_ere, q_ewe, q_mre, q_mwe, rw_we, rr_re, as_valid, ad_valid;
    logic [E_W-1:0] q_tra, q_twa;
    logic [ID_W-1:0] q_era, q_ewa, rw_data, rr_data;
    logic [TOK_W-1:0] q_mra, q_mwa;
    logic [T_W-1:0] q_trd, q_twd;
    logic [N_W-1:0] q_erd, q_ewd;
    logic [M_W-1:0] q_mrd, q_mwd;
    logic [Q_W+ROW_W-1:0] rw_addr, rr_addr;
    logic [TOK_W+LN_W-1:0] as_addr;
    logic [3:0][71:0] ad_data;
    logic [1:0] t_we, t_re, e_we, e_re, m_we, m_re;
    logic [1:0][E_W-1:0] t_wa, t_ra;
    logic [1:0][T_W-1:0] t_wd, t_rd;
    logic [1:0][ID_W-1:0] e_wa, e_ra;
    logic [1:0][N_W-1:0] e_wd, e_rd;
    logic [1:0][TOK_W-1:0] m_wa, m_ra;
    logic [1:0][M_W-1:0] m_wd, m_rd;
    eng_lists u_lists (.cfg_n(cfg_nf + cfg_nr), .*);
    for (genvar b = 0; b < 2; b++) begin : bank
        ram_1r1w #(.AW(E_W),   .DW(T_W)) u_t (.clk, .we(t_we[b]), .waddr(t_wa[b]), .wdata(t_wd[b]), .re(t_re[b]), .raddr(t_ra[b]), .rdata(t_rd[b]));
        ram_1r1w #(.AW(ID_W),  .DW(N_W)) u_e (.clk, .we(e_we[b]), .waddr(e_wa[b]), .wdata(e_wd[b]), .re(e_re[b]), .raddr(e_ra[b]), .rdata(e_rd[b]));
        ram_1r1w #(.AW(TOK_W), .DW(M_W)) u_m (.clk, .we(m_we[b]), .waddr(m_wa[b]), .wdata(m_wd[b]), .re(m_re[b]), .raddr(m_ra[b]), .rdata(m_rd[b]));
    end
    ram_1r1w #(.AW(Q_W+ROW_W), .DW(ID_W)) u_rows (.clk, .we(rw_we), .waddr(rw_addr), .wdata(rw_data), .re(rr_re), .raddr(rr_addr), .rdata(rr_data));
    ram_1r1w #(.AW(TOK_W+LN_W), .DW(288)) u_act (.clk, .we(xw_valid), .waddr({xw_token, xw_line}), .wdata(xw_data), .re(as_valid), .raddr(as_addr), .rdata(ad_data));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ad_valid <= 1'b0;
        else        ad_valid <= as_valid;
    assign layer_done = l_done;

    // ------------------------------------------------------------- chain: [i] is the side of the dispatcher of channel i
    logic [NCH:0][3:0]              dn_v, up_v;
    logic [NCH:0][3:0][ROW_W-1:0]   dn_row, up_row;
    logic [NCH:0][3:0][XB_W-1:0]    dn_addr, up_addr;
    logic [NCH:0][3:0][71:0]        dn_data, up_data;
    logic [NCH:0]                   cm_v;
    op_t  [NCH:0]                   cm_op;
    logic [NCH:0][CM_W-1:0]         cm_d;
    logic [NCH:0][3:0][Q_W-1:0]     up_q;
    logic [NCH:0][EV_W-1:0]         ev;
    eng_dispatch #(.ROWS(ROWS), .C_LG(C_LG)) u_dispatch (.cfg_pitch(PG_W'(cfg_pages[0]) + PG_W'(cfg_pages[1])), .cfg_down(PG_W'(cfg_pages[0])), .as_ready(1'b1),
        .dn_v(dn_v[0]), .dn_row(dn_row[0]), .dn_addr(dn_addr[0]), .dn_data(dn_data[0]), .cm_v(cm_v[0]), .cm_op(cm_op[0]), .cm_d(cm_d[0]),
        .up_v(up_v[0]), .up_q(up_q[0]), .up_row(up_row[0]), .up_addr(up_addr[0]), .up_data(up_data[0]), .ev(ev[0]), .*);
    assign {up_v[NCH], up_q[NCH], up_row[NCH], up_addr[NCH], up_data[NCH], ev[NCH]} = '0;
    for (genvar i = 0; i < NCH; i++) begin : ch
        eng_channel #(.NCH(NCH), .ROWS(ROWS), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .XA_W(XA_W), .PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .HAD_W(HAD_W), .BUF_LG(BUF_LG)) u_ch (
            .clk, .rst_n, .ch(($clog2(NCH))'(i)), .last(1'(i == NCH-1)), .cfg_ring, .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_pages, .cfg_exp_i, .cfg_exp_o, .cfg_exp_d, .cfg_qa,
            .dn_v_i(dn_v[i]), .dn_row_i(dn_row[i]), .dn_addr_i(dn_addr[i]), .dn_data_i(dn_data[i]), .cm_v_i(cm_v[i]), .cm_op_i(cm_op[i]), .cm_d_i(cm_d[i]),
            .up_v_o(up_v[i]), .up_q_o(up_q[i]), .up_row_o(up_row[i]), .up_addr_o(up_addr[i]), .up_data_o(up_data[i]), .ev_o(ev[i]),
            .dn_v_o(dn_v[i+1]), .dn_row_o(dn_row[i+1]), .dn_addr_o(dn_addr[i+1]), .dn_data_o(dn_data[i+1]), .cm_v_o(cm_v[i+1]), .cm_op_o(cm_op[i+1]), .cm_d_o(cm_d[i+1]),
            .up_v_i(up_v[i+1]), .up_q_i(up_q[i+1]), .up_row_i(up_row[i+1]), .up_addr_i(up_addr[i+1]), .up_data_i(up_data[i+1]), .ev_i(ev[i+1]),
            .ar_valid(ar_valid[i]), .ar_ready(ar_ready[i]), .ar_id(ar_id[i]), .ar_addr(ar_addr[i]), .ar_len(ar_len[i]), .ar_user(ar_user[i]),
            .r_valid(r_valid[i]), .r_ready(r_ready[i]), .r_id(r_id[i]), .r_data(r_data[i]), .r_user(r_user[i]),
            .hw_valid(hw_valid[i]), .hw_ready(hw_ready[i]), .hw_addr(hw_addr[i]), .hw_data(hw_data[i]), .hr_valid(hr_valid[i]), .hr_ready(hr_ready[i]), .hr_addr(hr_addr[i]),
            .hd_valid(hd_valid[i]), .hd_data(hd_data[i]), .pw_valid(pw_valid[i]), .pw_ready(pw_ready[i]), .pw_addr(pw_addr[i]), .pw_data(pw_data[i]),
            .pr_valid(pr_valid[i]), .pr_ready(pr_ready[i]), .pr_addr(pr_addr[i]), .pd_valid(pd_valid[i]), .pd_data(pd_data[i]),
            .o_valid(o_valid[i]), .o_ready(o_ready[i]), .o_token(o_token[i]), .o_index(o_index[i]), .o_last(o_last[i]), .o_data(o_data[i]),
            .ev_fatal(ev_fatal[i]), .ev_refresh(ev_refresh[i]), .ev_tile(ev_tile[i]));
    end
    if (NCH < 2 || NCH > 16 || NCH != 1 << $clog2(NCH) || ROWS < 2 || ROWS > 1 << ROW_W || XA_W > XB_W + 2) begin : wrong
        $error("expert_engine: these sizes are not possible");
    end
`ifndef SYNTHESIS
    // Settings that would lock the engine up or let spaces overlap.
    function automatic int words_of(input logic k);     // HBM words of a part on a channel
        return int'(cfg_grps[k]) * int'(cfg_units[k]) * (cfg_s32 ? 17 : 9);
    endfunction
    logic fits;
    always_comb begin
        fits = 1'b1;
        for (int k = 0; k < NQ; k++) if (cfg_qmask[0][k] || cfg_qmask[1][k]) fits &= int'(cfg_qa[k]) + int'(cfg_lines[1]) <= 1 << (XA_W-2);
        for (int k = 0; k < NS; k++) if (cfg_smask[0][k] || cfg_smask[1][k]) fits &= int'(cfg_sa[k]) + int'(cfg_lines[0]) <= 1 << (XA_W-2);
    end
    /* verilator lint_off SYNCASYNCNET */
    a_free: assert property (@(posedge clk) disable iff (!rst_n) cfg_nf != '0 && cfg_qmask[0] != '0 && cfg_qmask[1] != '0 && cfg_smask[0] != '0 && cfg_smask[1] != '0);
    a_many: assert property (@(posedge clk) disable iff (!rst_n) int'(cfg_nf) + int'(cfg_nr) <= 1 << E_W);
    a_down: assert property (@(posedge clk) disable iff (!rst_n) cfg_grps[1] <= 6'(1 << GD_W));
    a_ring: assert property (@(posedge clk) disable iff (!rst_n) int'(cfg_ring) >= 2 * (words_of(1'b0) + words_of(1'b1)));
    a_fits: assert property (@(posedge clk) disable iff (!rst_n) fits);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
