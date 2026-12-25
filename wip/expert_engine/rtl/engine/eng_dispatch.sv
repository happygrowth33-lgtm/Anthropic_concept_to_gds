// eng_dispatch: runs the experts of a stack, layer after layer.
//
//   eng_announce   parts of the coming layers -> flash readers of all channels
//   eng_maker      chains of eng_lists -> lots of at most ROWS tokens
//   eng_root       activations of a lot -> all channels; inputs of down parts from one channel -> all channels
//   eng_lots       tells the channels to start on a part as soon as everything it needs has been sent
//   eng_retire     finished lots -> tokens whose sums are complete -> all channels
//
// Every queue that a command can meet in a channel has a counter here (EV_*), so commands never wait on the chain.
`default_nettype none
module eng_dispatch import eng_pkg::*; #(
    parameter int ROWS = 32,
    parameter int C_LG = 3,
    localparam int T_W = TOK_W + 1 + ID_W,
    localparam int N_W = 17 + ID_W,
    localparam int M_W = K_W + 1
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // constants of the model and of the split of the activation RAM
    input  wire  [E_W:0]        cfg_nf,         // experts of a layer on this stack: from flash
    input  wire  [E_W:0]        cfg_nr,         // and resident in HBM, numbered after the others
    input  wire  [K_W-1:0]      cfg_ktop,       // choices per token, less one
    input  wire  [PG_W-1:0]     cfg_pitch,      // flash pages per lane from one expert to the next
    input  wire  [PG_W-1:0]     cfg_down,       // and of a gate+up part
    input  wire  [HM_W-1:0]     cfg_rwords,     // HBM words from one resident expert to the next
    input  wire  [HM_W-1:0]     cfg_rdown,      // and of a gate+up part
    input  wire  [1:0][LN_W:0]  cfg_lines,      // inputs / 64 of a gate+up and of a down part
    input  wire  [1:0][NQ-1:0]  cfg_qmask,      // spaces for the inputs of down parts: [0] live, [1] background
    input  wire  [1:0][NS-1:0]  cfg_smask,      // the same for gate+up parts
    input  wire  [1:0]          cfg_lead,       // see eng_maker
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,     // where they start in the activation RAMs, in lines of 4 words
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,
    // layers to come
    input  wire                 ly_valid,
    output logic                ly_ready,
    input  wire  [PG_W-1:0]     ly_page,        // first flash page
    input  wire  [HM_W-1:0]     ly_res,         // HBM address of the first resident expert
    // choices of a layer, see eng_lists
    input  wire                 l_valid,
    input  wire                 l_bank,
    output logic                l_done,
    output logic                q_tre,
    output logic [E_W-1:0]      q_tra,
    input  wire  [T_W-1:0]      q_trd,
    output logic                q_twe,
    output logic [E_W-1:0]      q_twa,
    output logic [T_W-1:0]      q_twd,
    output logic                q_ere,
    output logic [ID_W-1:0]     q_era,
    input  wire  [N_W-1:0]      q_erd,
    output logic                q_ewe,
    output logic [ID_W-1:0]     q_ewa,
    output logic [N_W-1:0]      q_ewd,
    output logic                q_mre,
    output logic [TOK_W-1:0]    q_mra,
    input  wire  [M_W-1:0]      q_mrd,
    output logic                q_mwe,
    output logic [TOK_W-1:0]    q_mwa,
    output logic [M_W-1:0]      q_mwd,
    // RAM: which choice stands in row r of lot q
    output logic                rw_we,
    output logic [Q_W+ROW_W-1:0] rw_addr,
    output logic [ID_W-1:0]     rw_data,
    output logic                rr_re,
    output logic [Q_W+ROW_W-1:0] rr_addr,
    input  wire  [ID_W-1:0]     rr_data,
    // activation store, 4 words of a token per read, in order
    output logic                as_valid,
    input  wire                 as_ready,
    output logic [TOK_W+LN_W-1:0] as_addr,
    input  wire                 ad_valid,
    input  wire  [3:0][71:0]    ad_data,
    // chain to the channels
    output logic [3:0]          dn_v,
    output logic [3:0][ROW_W-1:0] dn_row,
    output logic [3:0][XB_W-1:0] dn_addr,
    output logic [3:0][71:0]    dn_data,
    output logic                cm_v,
    output op_t                 cm_op,
    output logic [CM_W-1:0]     cm_d,
    // chain from the channels
    input  wire  [3:0]          up_v,
    input  wire  [3:0][Q_W-1:0] up_q,
    input  wire  [3:0][ROW_W-1:0] up_row,
    input  wire  [3:0][XB_W-1:0] up_addr,
    input  wire  [3:0][71:0]    up_data,
    input  wire  [EV_W-1:0]     ev
);
    logic [PN_W-1:0]        n_part, n_gone;     // parts known to all channels, passed in all channels
    logic [TK_LG:0]         tk_room;
    logic [RD_LG:0]         rd_room;
    logic [1:0]             layer;
    logic                   made, idle, res_v, res_rdy, an_rdy;
    logic [HM_W-1:0]        l_res;
    logic [NQ-1:0]          q_free, rt_valid;
    logic [NS-1:0]          s_free;
    logic [NQ-1:0][ROW_W:0] rt_tok;
    logic                   rt_done;
    logic [Q_W-1:0]         rt_q;
    logic                   op_valid, op_res, op_last;
    logic [Q_W-1:0]         op_q;
    logic [S_W-1:0]         op_s;
    logic [E_W-1:0]         op_e;
    logic [ROW_W:0]         op_tok;
    logic [ID_W:0]          op_row;
    logic [1:0][PN_W-1:0]   op_part;
    logic [HM_W-1:0]        op_addr;
    logic [1:0]             jb_valid, jb_ready;
    logic [1:0][TOK_W-1:0]  jb_token;
    logic [1:0][Q_W-1:0]    jb_q;
    logic [1:0][S_W-1:0]    jb_s;
    logic [1:0][ROW_W-1:0]  jb_row;
    logic                   mk_ere, en_req;
    logic [ID_W-1:0]        mk_era, en_addr;
    logic [3:0]             c_valid, c_ready;
    logic                   lc_valid, lc_job, nk_valid, rd_valid, pt_valid, tk_go, rd_go;
    tk_t                    lc_tk;
    rj_t                    lc_rj;
    rd_t                    rd;
    pt_t                    pt;
    logic [PN_W-1:0]        nk_part;
    logic [3:0][Q_W-1:0]    dn_q;

    // ------------------------------------------------------------- layers and counters
    assign ly_ready = an_rdy && res_rdy;
    eng_fifo #(.W(HM_W), .LG(2)) u_res (.clk, .rst_n, .i_valid(ly_valid && an_rdy), .i_ready(res_rdy), .i_data(ly_res), .o_valid(res_v), .o_ready(l_done), .o_data(l_res));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            l_done  <= 1'b0;
            layer   <= '0;
            n_part  <= '0;
            n_gone  <= '0;
            tk_room <= (TK_LG+1)'(1 << TK_LG);
            rd_room <= (RD_LG+1)'(1 << RD_LG);
        end else begin
            l_done  <= made && &q_free && idle && rd_room[RD_LG] && !l_done;   // the store of the down results holds two layers
            layer   <= layer + 2'(l_done);
            n_part  <= n_part + PN_W'(ev[EV_PT]);
            n_gone  <= n_gone + PN_W'(ev[EV_PART]);
            tk_room <= tk_room + (TK_LG+1)'(ev[EV_TK]) - (TK_LG+1)'(tk_go);
            rd_room <= rd_room + (RD_LG+1)'(ev[EV_RD]) - (RD_LG+1)'(rd_go);
        end

    // -------------------------------------------------- commands, most urgent first
    assign c_valid = {pt_valid, rd_valid && rd_room != '0, nk_valid && tk_room != '0, lc_valid && (lc_job || tk_room != '0)};
    assign tk_go   = (c_valid[0] && c_ready[0] && !lc_job) || (c_valid[1] && c_ready[1]);
    assign rd_go   = c_valid[2] && c_ready[2];
    tk_t nk;
    assign nk = '{kind: 1'b0, q: '0, tok: '0, last: 1'b1, x: '0, row: '0, part: nk_part};

    eng_announce u_announce (.clk, .rst_n, .cfg_nf, .cfg_pitch, .cfg_down, .ly_valid(ly_valid && res_rdy), .ly_ready(an_rdy), .ly_page,
        .pt_valid, .pt_ready(c_ready[3]), .pt, .ev_pt(ev[EV_PT]));
    eng_maker #(.ROWS(ROWS)) u_maker (.clk, .rst_n, .cfg_nf, .cfg_nr, .cfg_rwords, .cfg_qmask, .cfg_smask, .cfg_lead,
        .l_valid(l_valid && res_v), .l_done, .l_bank, .l_res, .made, .q_tre, .q_tra, .q_trd, .q_twe, .q_twa, .q_twd,
        .q_ere(mk_ere), .q_era(mk_era), .q_erd, .q_ewe, .q_ewa, .q_ewd, .rw_we, .rw_addr, .rw_data,
        .op_valid, .op_q, .op_s, .op_e, .op_res, .op_tok, .op_last, .op_row, .op_part, .op_addr, .q_free, .s_free,
        .jb_valid, .jb_ready, .jb_token, .jb_q, .jb_s, .jb_row, .nk_valid, .nk_ready(c_valid[1] && c_ready[1]), .nk_part, .n_part, .n_gone);
    eng_lots u_lots (.clk, .rst_n, .cfg_lines, .cfg_sa, .cfg_qa, .cfg_rdown,
        .op_valid, .op_q, .op_s, .op_e, .op_res, .op_tok, .op_last, .op_row, .op_part, .op_addr, .q_free, .s_free, .layer,
        .w_valid(dn_v), .w_q(dn_q), .n_part, .ev_down(ev[EV_DOWN +: NQ]), .lc_valid, .lc_ready(c_valid[0] && c_ready[0]), .lc_job, .lc_tk, .lc_rj,
        .rt_valid, .rt_tok, .rt_done, .rt_q);
    eng_retire u_retire (.clk, .rst_n, .cfg_ktop, .l_bank, .rt_valid, .rt_tok, .rt_done, .rt_q, .rr_re, .rr_addr, .rr_data,
        .q_mre, .q_mra, .q_mrd, .q_mwe, .q_mwa, .q_mwd, .en_req, .en_gnt(!mk_ere), .en_addr, .en_data(q_erd),
        .rd_valid, .rd_ready(rd_go), .rd, .idle);
    assign q_ere = mk_ere || en_req;
    assign q_era = mk_ere ? mk_era : en_addr;
    eng_root #(.C_LG(C_LG)) u_root (.clk, .rst_n, .cfg_lines(cfg_lines[0]), .cfg_sa, .jb_valid, .jb_ready, .jb_token, .jb_q, .jb_s, .jb_row,
        .as_valid, .as_ready, .as_addr, .ad_valid, .ad_data, .up_v, .up_q, .up_row, .up_addr, .up_data,
        .dn_v, .dn_q, .dn_row, .dn_addr, .dn_data, .c_valid, .c_ready, .c_op({PT, RD, TK, lc_job ? RJ : TK}),
        .c_d({CM_W'(pt), CM_W'(rd), CM_W'(nk), lc_job ? CM_W'(lc_rj) : CM_W'(lc_tk)}), .cm_v, .cm_op, .cm_d);
endmodule
`default_nettype wire
