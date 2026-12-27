// npu_mid_core: the middle of a channel strip, between its two FP4 tiles.
//
// Weights come from the flash end past tile A and from HBM past tile B. The words stay at the weight edges of the tiles,
// in npu_edge_a and npu_edge_b; here is decided what each of them is for (weight_stage_ctl), and here the rows of results
// go on: activation function, rounding of the down results, station on the chain of channels.
//
// All wires to the ends of the strip pass registers in the segments beside the tiles, so nothing on them waits: every sender
// counts the places at the other end (npu_link_tx).
`default_nettype none
module npu_mid_core import eng_pkg::*; #(
    parameter int NCH     = 16,
    parameter int XA_W    = 12,
    parameter int PART_LG = 7,
    parameter int HA_W    = 20,
    parameter int FIFO_LG = 9,
    localparam int CH_W   = $clog2(NCH),
    localparam int TAG_W  = 2 + Q_W,            // {resident, kind, lot}
    localparam int SG_W   = TAG_W + 6 + 7 + XA_W + 7,
    localparam int FC_W   = 1 + 22 + 16,
    localparam int HR_W   = 1 + HM_W,           // {valid, address}
    localparam int RQ_W   = 2 + PS_W + 128,     // {valid, write, address, beat}
    localparam int CF_W   = 2 + HA_W + 1 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [CH_W-1:0]     ch_i,           // number of this strip, one more than that of the strip before it; the dispatcher gives 0
    output logic [CH_W-1:0]     ch_o,
    input  wire                 last_i,         // from the strip behind it: 0; 1 where the chain ends
    output logic                last_o,
    input  wire  [CF_W-1:0]     cfg_i,          // settings, see eng_channel; they walk from strip to strip
    output logic [CF_W-1:0]     cfg_o,
    // chain, side of the dispatcher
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
    input  wire                 gn_i,           // a part has come from flash in all channels; nothing comes in here at the first strip, it makes the event
    // chain, far side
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
    // npu_edge_a, npu_edge_b
    output logic [FC_W-1:0]     fc,             // read this part: {valid, first page, pages per lane}
    input  wire  [3:0]          fc_credit,      // from each lane
    input  wire                 i_valid,        // words of the four lanes stand at the outputs of their FIFOs
    output logic                i_go,
    output logic                a_put,          // this one is for tile A
    input  wire                 a_room,
    output logic                hw_load,        // this one goes into the register for HBM
    input  wire  [2047:0]       by_i,           // these words, on their way from npu_edge_a to npu_edge_b
    output logic [2047:0]       by_o,
    output logic [1:0][3:0]     xw_v,           // activation writes, [0] past npu_edge_a, [1] past npu_edge_b
    output logic [1:0][3:0][4:0] xw_row,
    output logic [1:0][3:0][XA_W-3:0] xw_addr,
    output logic [1:0][3:0][71:0] xw_data,
    output logic [1:0]          sg_valid,       // work for the tiles: [0] A, weights from flash; [1] B, weights from HBM
    input  wire  [1:0]          sg_ready,
    output logic [1:0]          s32,            // format of the scales, for both tiles
    output logic [1:0][SG_W-1:0] sg,            // {tag, group, units, x, tokens}
    input  wire  [1:0]          y_room,
    input  wire  [1:0]          r_valid,        // their results
    output logic [1:0]          r_ready,
    input  yr_t  [1:0]          r_side,
    input  wire  [1:0][3:0][7:0][57:0] r_data,
    input  wire                 wb_pop,
    input  wire                 hd_v,
    // HBM end: words of the ring (their addresses count up from 0 and wrap after 2**HA_W), and requests. A request must wait
    // there for the words that were sent before it.
    output logic                hw_v,
    output logic                hw_c,           // this word belongs to a copy (chan_dma), not to the ring
    output logic [HR_W-1:0]     hr,
    // store of the down results: four beats of a word to write, or a request; one link, so a request never passes a word
    output logic [RQ_W-1:0]     rq,
    input  wire  [2:0]          credit,         // {hw, hr, rq}
    // copies between flash and HBM: orders, addresses and data for the flash on their way up from the HBM end, answers on their way down
    input  wire  [2:0]          cu_k_i,
    input  wire  [127:0]        cu_d_i,
    output logic [2:0]          cu_k_o,
    output logic [127:0]        cu_d_o,
    input  wire  [7:0]          cs_i,
    output logic [7:0]          cs_o,
    // sums, in npu_edge_b
    output logic [GD_W:0]       cfg_gd,
    output logic                rd_valid,
    input  wire                 rd_ready,
    output rd_t                 rd,
    input  wire                 pr_valid,
    output logic                pr_ready,
    input  wire  [PS_W-1:0]     pr_addr
);
    logic [CH_W-1:0]      ch;
    logic                 last;
    always_ff @(posedge clk) {ch, ch_o, last} <= {ch_i, ch_i + 1'b1, last_i};       // all strips are alike; settled long before the reset ends
    assign last_o = 1'b0;
    logic [1:0]           cfg_ahead;
    logic [HA_W:0]        cfg_ring;
    logic                 cfg_s32;
    logic [1:0][5:0]      cfg_grps, cfg_pad;
    logic [1:0][6:0]      cfg_units;
    logic [1:0][15:0]     cfg_pages;
    logic signed [5:0]    cfg_exp_i, cfg_exp_o, cfg_exp_d;
    logic [NQ-1:0][XB_W-1:0] cfg_qa;
    always_ff @(posedge clk) cfg_o <= cfg_i;
    assign {cfg_ahead, cfg_ring, cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages, cfg_exp_i, cfg_exp_o, cfg_exp_d, cfg_qa} = cfg_o;
    assign cfg_gd = cfg_grps[1][GD_W:0];
    assign s32    = {2{cfg_s32}};

    // ------------------------------------------------------------- chain
    logic pt_valid, pt_ready, tk_valid, tk_ready, rj_valid, rj_ready, ev_part;
    pt_t  pt;
    tk_t  tk;
    rj_t  rj;
    logic [NQ-1:0] ev_down;
    logic          g_valid, g_ready;
    logic [1:0]    g_lane;
    logic [Q_W-1:0] g_q;
    logic [ROW_W-1:0] g_row;
    logic [XB_W-1:0] g_addr;
    logic [71:0]   g_data;
    eng_xnet #(.PART_LG(PART_LG)) u_station (.first(ch == '0), .*);
    assign xw_v    = {2{dn_v_o}};
    assign xw_data = {2{dn_data_o}};
    always_comb
        for (int t = 0; t < 2; t++)
            for (int l = 0; l < 4; l++) begin
                xw_row[t][l]  = 5'(dn_row_o[l]);
                xw_addr[t][l] = dn_addr_o[l][XA_W-3:0];
            end

    // ------------------------------------------------------------- weights: what each word is for
    logic       st_rdy, pt_go, i_ready, fc_v;
    logic [3:0] fc_rdy;
    logic       co_v, co_go, fc_c, cg, ch_v, c_go, c_hold, s_load;     // copies: see npu_mid_copy
    logic [21:0] co_page;
    logic [2:0] co_n;
    assign pt_ready = st_rdy && (&fc_rdy) && !co_v;
    assign pt_go    = pt_valid && pt_ready;
    assign co_go    = co_v && (&fc_rdy);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {fc_v, fc_c, cs_o} <= '0;
        else        {fc_v, fc_c, cs_o} <= {pt_go || co_go, co_go, cs_i};
    always_ff @(posedge clk) if (pt_go || co_go) fc[FC_W-2:0] <= co_v ? {co_page, 16'(co_n) + 16'd1} : {pt.page, cfg_pages[pt.kind]};
    assign fc[FC_W-1] = fc_v;
    npu_mid_copy u_copy (.clk, .rst_n, .cu_k_i, .cu_d_i, .cu_k_o, .cu_d_o, .co_v, .co_page, .co_n, .co_go, .fc_v, .fc_c, .fc_n(fc[15:0]), .i_go, .cg);
    for (genvar p = 0; p < 4; p++) begin : lane
        npu_link_tx #(.W(1), .LG(2), .REG(0)) u_fc (.clk, .rst_n, .i_valid(pt_go || co_go), .i_ready(fc_rdy[p]), .i_data(1'b0), .v(), .d(), .credit(fc_credit[p]));
    end

    logic                hw_valid, hw_ready, hr_valid, hr_ready;
    logic [HM_W-1:0]     hw_addr, hr_addr;
    logic [1:0][TAG_W-1:0] sg_tag;
    logic [1:0][5:0]     sg_grp;
    logic [1:0][6:0]     sg_units, sg_tok;
    logic [1:0][XA_W-1:0] sg_x;
    // A word of a copy goes the way of a word for the ring, through the same register, and its mark goes with it. As long as it waits there
    // no other word may move.
    assign c_hold  = ch_v && !hw_ready;
    assign c_go    = i_valid && cg && !c_hold && (!hw_valid || hw_ready);
    assign i_go    = i_valid && i_ready && !cg && !c_hold || c_go;
    assign hw_load = s_load || c_go;
    assign hw_c    = ch_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                 ch_v <= 1'b0;
        else if (!ch_v || hw_ready) ch_v <= c_go;
    assign by_o = by_i;
    always_comb for (int t = 0; t < 2; t++) sg[t] = {sg_tag[t], sg_grp[t], sg_units[t], sg_x[t], sg_tok[t]};
`ifdef HARD_MACROS
    weight_stage_ctl u_stage (                  // its own numbers are those of the product
`else
    weight_stage_ctl #(.PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .XA_W(XA_W), .HM_W(HM_W), .TAG_W(TAG_W-1)) u_stage (
`endif
        .clk, .rst_n, .cfg_stage(1'b1), .cfg_ring, .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad, .cfg_ahead,
        .pt_valid(pt_go), .pt_ready(st_rdy), .pt_kind(pt.kind), .pt_layer(pt.layer), .pt_slot(),
        .tk_valid, .tk_ready, .tk_slot(tk.part[PART_LG-1:0]), .tk_tag({tk.kind, tk.q}), .tk_tok(7'(tk.tok)), .tk_x(XA_W'({tk.x, 2'b00})), .tk_last(tk.last),
        .nx_valid(), .nx_slot(),
        .rj_valid, .rj_ready, .rj_tag({rj.kind, rj.q}), .rj_kind(rj.kind), .rj_layer(rj.layer), .rj_addr(rj.addr), .rj_tok(7'(rj.tok)), .rj_x(XA_W'({rj.x, 2'b00})),
        .i_valid(i_valid && !cg && !c_hold), .i_ready, .ev_part, .ev_all(gn_o), .hw_valid, .hw_ready, .hw_addr, .hw_load(s_load), .hr_valid, .hr_ready, .hr_addr, .hd_valid(hd_v),
        .sg_valid, .sg_ready, .sg_tag, .sg_grp, .sg_units, .sg_x, .sg_tok, .wa_put(a_put), .wa_room(a_room), .wb_pop, .y_room);
    // The word for HBM stands in the register in npu_edge_b, the link adds none.
    npu_link_tx #(.W(1), .LG(4), .REG(0)) u_hw (.clk, .rst_n, .i_valid(hw_valid || ch_v), .i_ready(hw_ready), .i_data(1'b0), .v(hw_v), .d(), .credit(credit[2]));
    npu_link_tx #(.W(HM_W), .LG(4)) u_hr (.clk, .rst_n, .i_valid(hr_valid), .i_ready(hr_ready), .i_data(hr_addr), .v(hr[HR_W-1]), .d(hr[HR_W-2:0]), .credit(credit[1]));

    // ------------------------------------------------------------- results
    logic                   d_valid, d_ready;
    logic [Q_W-1:0]         d_q;
    logic [GD_W-1:0]        d_grp;
    logic [ROW_W-1:0]       d_row;
    logic [3:0][7:0][57:0]  d_data;
    eng_gather #(.NCH(NCH)) u_gather (.*);

    logic            pw_valid, pw_ready;
    logic [PS_W-1:0] pw_addr;
    logic [511:0]    pw_data;
    // Empty lots have no number. A job's results may come before the job is taken, so it counts from the moment it is offered.
    eng_out u_out (.clk, .rst_n, .cfg_exp_d, .cfg_gd(cfg_grps[1][GD_W:0]), .lt_valid({rj_valid, tk_valid && tk_ready && tk.tok != '0}), .lt_q({rj.q, tk.q}), .lt_tok({rj.tok, tk.tok}), .lt_row({rj.row, tk.row}),
        .i_valid(d_valid), .i_ready(d_ready), .i_q(d_q), .i_grp(d_grp), .i_row(d_row), .i_data(d_data), .pw_valid, .pw_ready, .pw_addr, .pw_data, .ev_down);

    // the store has one link: a word in four beats, requests between the words
    logic       rq_rdy;
    logic [1:0] wb;
    logic       rq_word, rq_turn;               // rq_turn: the last one was a request
    assign rq_word  = pw_valid && (wb != '0 || !pr_valid || rq_turn);
    assign pw_ready = rq_word && rq_rdy && wb == '1;
    assign pr_ready = !rq_word && rq_rdy;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wb      <= '0;
            rq_turn <= 1'b0;
        end else if (rq_rdy && (rq_word || pr_valid)) begin
            if (rq_word) wb <= wb + 1'b1;
            rq_turn <= !rq_word;
        end
    npu_link_tx #(.W(RQ_W-1), .LG(4)) u_rq (.clk, .rst_n, .i_valid(rq_word || pr_valid), .i_ready(rq_rdy),
        .i_data({rq_word, rq_word ? pw_addr : pr_addr, pw_data[wb*128 +: 128]}), .v(rq[RQ_W-1]), .d(rq[RQ_W-2:0]), .credit(credit[0]));
endmodule
`default_nettype wire
