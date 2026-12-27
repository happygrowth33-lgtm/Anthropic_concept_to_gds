// eng_adapter: between the network and the expert engine of one flash stack (docs/design/soc.md, 5.5, 8 and 11.1).
//
//   network -> r --+- ACT -> activation store (one packet of 128 numbers per cycle)
//                  +- CHO -> eng_adapter_cho -> choices, one per cycle
//                  +- REC -> eng_adapter_rec -> layers, constants, copies
//                  +- ADD -> 64 counters      ACK -> places      REG -> registers
//   engine -> eng_sum_tap of every channel -> eng_adapter_sum -> HWQ --+-> register -> network
//   ACK and ADD packets, answers of registers, events ----------------+
//
// Every packet but an ACT is taken in the cycle in which it comes: records, choices and ACKs have a place here before they are sent. So nothing that comes out
// of the network waits for anything that goes into it, and with an activation store that takes a word per cycle so_ready is 1 for ever.
`default_nettype none
module eng_adapter import eng_pkg::*, eng_adapter_pkg::*, soc_rec_pkg::*; #(
    parameter int NCH      = 16,
    parameter int HA_W     = 20,
    parameter int PORT_LG  = 4,                 // memory ports of a half
    parameter int COL_LG   = 3,                 // of a row, at x = 1 upwards
    parameter logic [3:0][4:0] ROW_Y = {5'd12, 5'd7, 5'd0, 5'd5},       // [{half, upper half of the port numbers}]
    parameter int CTL_X    = 0,                 // controller of the die
    parameter int CTL_Y    = 6,
    parameter int VEC_Y    = 6,                 // row of the vector tiles
    parameter int LOW      = 2,                 // fields of a token number, see eng_adapter_sum
    parameter int HALF     = 1,
    parameter int VT       = 3,
    parameter int DIE      = 1,
    parameter int CFG_WAIT = 64,
    parameter int EV_PLACE = 4                  // places for events at the controller
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire  [3:0]                  my_x,       // straps
    input  wire  [4:0]                  my_y,
    input  wire                         my_die,
    input  wire                         my_half,
    input  wire  [NCH-1:0]              links_up,   // from any clock; see register LINKS
    // network, second plane: si into it, so out of it
    output logic                        si_valid,
    input  wire                         si_ready,
    output logic [633:0]                si_d,       // {header 58, extra 64, data 512}
    input  wire                         so_valid,
    output logic                        so_ready,
    input  wire  [633:0]                so_d,
    // constants of the engine
    output logic [E_W:0]                cfg_nf, cfg_nr,
    output logic [G_W-1:0]              cfg_first,
    output logic [K_W-1:0]              cfg_ktop,
    output logic                        cfg_s32,
    output logic [1:0][5:0]             cfg_grps,
    output logic [1:0][6:0]             cfg_units,
    output logic [1:0][5:0]             cfg_pad,
    output logic [1:0][15:0]            cfg_pages,
    output logic signed [5:0]           cfg_exp_i, cfg_exp_o, cfg_exp_d,
    output logic [HA_W:0]               cfg_ring,
    output logic [HM_W-1:0]             cfg_rwords, cfg_rdown,
    output logic [1:0][NQ-1:0]          cfg_qmask,
    output logic [1:0][NS-1:0]          cfg_smask,
    output logic [1:0]                  cfg_lead, cfg_ahead,
    output logic [NQ-1:0][XB_W-1:0]     cfg_qa,
    output logic [NS-1:0][XB_W-1:0]     cfg_sa,
    input  wire                         eng_idle,   // no page is on its way for a layer that is over; only asked before constants change
    // layers, activations, choices
    output logic                        ly_valid,
    input  wire                         ly_ready,
    output logic [PG_W-1:0]             ly_page,
    output logic [HM_W-1:0]             ly_res,
    output logic                        x_valid,
    input  wire                         x_ready,
    output logic [16:0]                 x_word,
    output logic [575:0]                x_data,     // 8 words of {scale 8, 16 codes of 4}, lowest inputs first
    output logic                        c_valid,
    input  wire                         c_ready,
    output logic [TOK_W-1:0]            c_token,
    output logic [K_W-1:0]              c_slot,
    output logic [G_W-1:0]              c_expert,
    output logic [15:0]                 c_gate,
    output logic                        c_last,
    input  wire                         layer_done,
    // sums of the channels
    input  wire  [NCH-1:0]              o_valid,
    output logic [NCH-1:0]              o_ready,
    input  wire  [NCH-1:0][TOK_W-1:0]   o_token,
    input  wire  [NCH-1:0][GD_W+1:0]    o_index,
    input  wire  [NCH-1:0]              o_last,
    input  wire  [NCH-1:0][7:0][31:0]   o_data,
    // pages that were lost, wishes for a refresh, per lane: {lost, code 4, page 22}
    input  wire  [NCH-1:0][3:0]         ev_valid,
    input  wire  [NCH-1:0][3:0][26:0]   ev_d,
    // copies between flash and HBM, see chan_port
    output logic [NCH-1:0]              cp_valid,
    input  wire  [NCH-1:0]              cp_ready,
    output logic [75:0]                 cp_d,
    input  wire  [NCH-1:0]              dn_valid,
    input  wire  [NCH-1:0][7:0]         dn_tag,
    input  wire  [NCH-1:0][3:0]         dn_err,
    input  wire  [NCH-1:0]              er_valid,
    input  wire  [NCH-1:0][21:0]        er_page,
    input  wire  [NCH-1:0][1:0]         er_lane,
    input  wire  [NCH-1:0][3:0]         er_code,
    output logic [24:0]                 store_base  // first word of the store of the down results in every port, for chan_store
);
    localparam int C_LG = $clog2(NCH);
    function automatic logic [57:0] header(input logic [9:0] xm, input logic [16:0] ym, input logic other, input logic [24:0] addr, input int kind);
        header = '0;
        header[HDR_XM_LSB +: HDR_XM_W]     = xm;
        header[HDR_YM_LSB +: HDR_YM_W]     = ym;
        header[HDR_FAR_LSB]                = other;
        header[HDR_ADDR_LSB +: HDR_ADDR_W] = addr;
        header[HDR_KIND_LSB +: HDR_KIND_W] = HDR_KIND_W'(kind);
    endfunction

    // ------------------------------------------------------------ what comes in
    logic              r_v, r_act;
    logic [633:0]      r;
    logic [3:0]        r_kind;
    logic [24:0]       r_a;
    logic [63:0]       r_e;
    logic [511:0]      r_d;
    logic              r_add, r_ack, r_rec, r_reg, r_cho, r_bad;
    assign {r_kind, r_a} = {r[576 + HDR_KIND_LSB +: 4], r[576 + HDR_ADDR_LSB +: 25]};
    assign {r_e, r_d}    = r[575:0];
    assign r_act    = r_kind == 4'(KIND_ACT);
    assign r_add    = r_v && r_kind == 4'(KIND_ADD);
    assign r_ack    = r_v && r_kind == 4'(KIND_ACK);
    assign r_rec    = r_v && r_kind == 4'(KIND_REC);
    assign r_reg    = r_v && r_kind == 4'(KIND_REG);
    assign r_cho    = r_v && r_kind == 4'(KIND_CHO);
    assign r_bad    = r_v && !(r_act || r_add || r_ack || r_rec || r_reg || r_cho);
    assign x_valid  = r_v && r_act;
    assign x_word   = r_a[16:0];
    assign x_data   = r[575:0];
    assign so_ready = !(x_valid && !x_ready);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)        r_v <= 1'b0;
        else if (so_ready) r_v <= so_valid;
    always_ff @(posedge clk) if (so_valid && so_ready) r <= so_d;

    // ------------------------------------------------------------ counters
    logic [63:0][15:0] cnt;                     // 0 is always 0
    logic [2:0][5:0]   w_cnt;
    logic [2:0][15:0]  w_now;
    logic              g_we, g_cnt;             // a register is written; it is a counter
    logic [17:0]       g_a;                     // word
    logic [31:0]       g_d;
    logic [5:0]        r_cn;
    assign r_cn = r_a[A_ADD_COUNTER_LSB +: 6];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cnt <= '0;
        else begin
            if (r_add)         cnt[r_cn] <= cnt[r_cn] + 16'(r_a[A_ADD_VALUE_LSB +: 8]);
            if (g_we && g_cnt) cnt[g_a[5:0]] <= g_d[15:0];
            cnt[0] <= '0;
        end
    for (genvar q = 0; q < 3; q++) begin : g_now
        assign w_now[q] = cnt[w_cnt[q]];
    end

    // ------------------------------------------------------------ records
    logic [2:0]        hold, rec_back;
    logic [NCH-1:0]    links, links_s, links_w;
    logic              tick;
    logic [9:0]        tick_n;
    logic [15:0]       link_wait, rec_state;
    const_t            cfg;
    logic              cho_on, cho_done, sum_on, sum_idle, sum_next, busy;
    logic [7:0]        cho_lasts, label_tag;
    logic [TOK_W:0]    cho_due, sum_due;
    logic [30:0]       sum_base;
    logic [15:0]       sum_sstep, sum_kstep;
    logic [25:0]       label_v;
    logic [NCH-1:0]    cp_open;
    logic              ad_v, ad_rdy, lev_v, lev_rdy;
    add_t              ad;
    lev_t              lev;
    logic [N_ERR-1:0]  er;                      // pulses, see eng_adapter_pkg
    logic              er_kind, er_rec, er_cho, er_event, er_const, er_refused, er_copy, er_ack, er_reg, er_bad, er_order, er_cut;
    always_comb begin
        er             = '0;
        er[ER_KIND]    = er_kind;
        er[ER_REC]     = er_rec;
        er[ER_CHO]     = er_cho;
        er[ER_EVENT]   = er_event;
        er[ER_CONST]   = er_const;
        er[ER_REFUSED] = er_refused;
        er[ER_COPY]    = er_copy;
        er[ER_ACK]     = er_ack;
        er[ER_REG]     = er_reg;
        er[ER_BAD]     = er_bad;
        er[ER_ORDER]   = er_order;
        er[ER_CUT]     = er_cut;
    end
    soc_sync3 #(.W(NCH)) u_links (.clk, .rst_n, .d(links_up), .q(links_s));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            links  <= '0;
            tick_n <= '0;
            tick   <= 1'b0;
        end else begin
            links  <= links_s | links_w;
            tick_n <= tick_n + 1'b1;
            tick   <= tick_n == '1;
        end
    eng_adapter_rec #(.NCH(NCH), .HA_W(HA_W), .CFG_WAIT(CFG_WAIT)) u_rec (
        .clk, .rst_n, .i_valid(r_rec), .i_queue(r_a[A_REC_QUEUE_LSB +: 3]), .i_d(r_d), .back(rec_back), .er_full(er_rec), .er_const, .w_cnt, .w_now, .hold, .links, .tick, .link_wait,
        .cfg, .eng_idle, .ly_valid, .ly_ready, .ly_page, .ly_res, .layer_done, .cho_on, .cho_lasts, .cho_done, .cho_due, .sum_on, .sum_due, .sum_base, .sum_sstep, .sum_kstep, .sum_idle, .sum_next,
        .label_o(label_v), .label_tag, .busy, .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .cp_open, .er_refused, .er_copy,
        .add_valid(ad_v), .add_ready(ad_rdy), .add(ad), .lev_valid(lev_v), .lev_ready(lev_rdy), .lev, .state(rec_state));
    assign {cfg_nf, cfg_nr, cfg_first, cfg_ktop, cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages} = {cfg.nf, cfg.nr, cfg.first, cfg.ktop, cfg.s32, cfg.grps, cfg.units, cfg.pad, cfg.pages};
    assign {cfg_exp_i, cfg_exp_o, cfg_exp_d, cfg_rwords, cfg_rdown, cfg_qmask, cfg_smask, cfg_lead, cfg_ahead, cfg_qa, cfg_sa}
         = {cfg.exp_i, cfg.exp_o, cfg.exp_d, cfg.rwords, cfg.rdown, cfg.qmask, cfg.smask, cfg.lead, cfg.ahead, cfg.qa, cfg.sa};
    assign cfg_ring = cfg.ring[HA_W:0];

    // ------------------------------------------------------------ choices
    logic              cb_v, cb_rdy, ev_choice, ev_mine;
    logic [TOK_W-1:0]  cb;                      // token of the sender
    logic              cb_other;
    logic [3:0]        cb_x;
    logic [E_W:0]      cfg_n;
    always_ff @(posedge clk) cfg_n <= cfg.nf + cfg.nr;
    eng_adapter_cho u_cho (.clk, .rst_n, .cfg_n, .cfg_first(cfg.first), .cfg_ktop(cfg.ktop), .i_valid(r_cho), .i_d(r_d), .er_full(er_cho), .on(cho_on), .lasts(cho_lasts),
        .done(cho_done), .due(cho_due), .back_valid(cb_v), .back_ready(cb_rdy), .back(cb), .c_valid, .c_ready, .c_token, .c_slot, .c_expert, .c_gate, .c_last, .ev_choice, .ev_mine, .er_cut);
    assign cb_other = DIE != 0 && cb[LOW + HALF + VT] != my_die;
    assign cb_x     = 4'(VT'(cb >> (LOW + HALF))) + 4'd1;

    // ------------------------------------------------------------ sums
    localparam int CW = 1 + TOK_W + 256;
    logic [NCH:0]         t_have, t_go, t_v;
    logic [NCH:0][CW-1:0] t_d;
    logic                 q_v, q_rdy, ev_wait;
    logic [57:0]          q_h;
    logic [63:0]          q_e;
    logic [511:0]         q_d;
    assign {t_have[NCH], t_v[NCH], t_d[NCH]} = '0;
    for (genvar i = 0; i < NCH; i++) begin : tap
        eng_sum_tap u_t (.clk, .rst_n, .last_i(i == NCH-1), .i_valid(o_valid[i]), .i_ready(o_ready[i]), .i_token(o_token[i]), .i_last(o_last[i]), .i_data(o_data[i]),
            .have_i(t_have[i+1]), .have_o(t_have[i]), .go_i(t_go[i]), .go_o(t_go[i+1]), .d_v_i(t_v[i+1]), .d_i(t_d[i+1]), .d_v_o(t_v[i]), .d_o(t_d[i]));
    end
    eng_adapter_sum #(.NCH(NCH), .PORT_LG(PORT_LG), .COL_LG(COL_LG), .ROW_Y(ROW_Y), .LOW(LOW), .HALF(HALF), .VT(VT), .DIE(DIE)) u_sum (
        .clk, .rst_n, .my_x, .my_y, .my_die, .my_half, .cfg_gd(cfg.grps[1][GD_W:0]), .s_on(sum_on), .s_due(sum_due), .s_base(sum_base), .s_sstep(sum_sstep), .s_kstep(sum_kstep), .s_idle(sum_idle), .s_next(sum_next),
        .have(t_have[0]), .go(t_go[0]), .b_v(t_v[0]), .b_d(t_d[0]),
        .ak_v(r_ack && r_a[A_ACK_WHAT_LSB +: 2] == 2'd0), .ak_far(r_a[A_ACK_QUEUE_LSB]), .ak_x(r_a[A_ACK_X_LSB +: 4]), .ak_y(r_a[A_ACK_Y_LSB +: 5]), .ak_place(r_a[A_ACK_PLACE_LSB +: 4]),
        .w_valid(q_v), .w_ready(q_rdy), .w_h(q_h), .w_e(q_e), .w_d(q_d), .ev_wait, .er_ack, .er_order);

    // ------------------------------------------------------------ events: a place per lane, one that goes round takes them away; the controller has EV_PLACE places
    typedef struct packed {
        logic            lost;
        logic [3:0]      code;
        logic [PG_W-1:0] page;
    } page_t;
    logic [NCH-1:0][3:0]  p_v, p_new, p_late;
    page_t [NCH-1:0][3:0] p_d, p_nd;
    logic [C_LG+1:0]      p_i;
    logic                 e_v, e_go, p_take, lev_take;
    logic [95:0]          e_d;
    logic [2:0]           e_free;
    logic                 e_back;
    always_comb
        for (int i = 0; i < NCH; i++)
            for (int k = 0; k < 4; k++) begin
                automatic logic er_here = er_valid[i] && cp_open[i] && er_lane[i] == 2'(k);
                p_new[i][k]  = ev_valid[i][k] || er_here;
                p_nd[i][k]   = ev_valid[i][k] ? page_t'(ev_d[i][k]) : '{lost: 1'b1, code: er_code[i], page: er_page[i]};
                p_late[i][k] = p_new[i][k] && p_v[i][k] || ev_valid[i][k] && er_here;
            end
    assign lev_take = lev_v && !e_v;
    assign p_take   = !lev_v && !e_v && p_v[p_i[2 +: C_LG]][p_i[1:0]];
    assign lev_rdy  = !e_v;
    assign e_back   = r_ack && r_a[A_ACK_WHAT_LSB +: 2] == 2'd2;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            p_v          <= '0;
            p_i          <= '0;
            e_v          <= 1'b0;
            e_free       <= 3'(EV_PLACE);
            er_event     <= 1'b0;
        end else begin
            p_i <= p_i + 1'b1;
            for (int i = 0; i < NCH; i++) for (int k = 0; k < 4; k++) if (p_new[i][k]) p_v[i][k] <= 1'b1;
            if (p_take) p_v[p_i[2 +: C_LG]][p_i[1:0]] <= 1'b0;
            if (lev_take || p_take) e_v <= 1'b1;
            else if (e_go)          e_v <= 1'b0;
            e_free       <= e_free + 3'(e_back) - 3'(e_go);
            er_event     <= p_late != '0;
        end
    always_ff @(posedge clk) begin
        for (int i = 0; i < NCH; i++) for (int k = 0; k < 4; k++) if (p_new[i][k] && !p_v[i][k]) p_d[i][k] <= p_nd[i][k];
        if (!e_v) begin
            e_d <= '0;
            e_d[EV_X_LSB +: EV_X_W] <= my_x;
            e_d[EV_Y_LSB +: EV_Y_W] <= my_y;
            e_d[EV_DIE_LSB]         <= my_die;
            if (lev_v) begin
                e_d[EV_TYPE_LSB +: EV_TYPE_W]       <= 4'd3;
                e_d[EV_TAG_LSB +: EV_TAG_W]         <= lev.tag;
                e_d[EV_CHANNEL_LSB +: EV_CHANNEL_W] <= lev.channel;
                e_d[EV_CODE_LSB +: EV_CODE_W]       <= 4'(lev.copy);
                {e_d[EV_STEP_LSB +: EV_STEP_W], e_d[EV_LAYER_LSB +: EV_LAYER_W]} <= {lev.step, lev.layer};
            end else begin
                e_d[EV_TYPE_LSB +: EV_TYPE_W]       <= p_d[p_i[2 +: C_LG]][p_i[1:0]].lost ? 4'd1 : 4'd5;
                e_d[EV_TAG_LSB +: EV_TAG_W]         <= label_tag;
                e_d[EV_PAGE_LSB +: EV_PAGE_W]       <= p_d[p_i[2 +: C_LG]][p_i[1:0]].page;
                e_d[EV_LANE_LSB +: EV_LANE_W]       <= p_i[1:0];
                e_d[EV_CHANNEL_LSB +: EV_CHANNEL_W] <= 4'(p_i[2 +: C_LG]);
                e_d[EV_CODE_LSB +: EV_CODE_W]       <= p_d[p_i[2 +: C_LG]][p_i[1:0]].code;
                {e_d[EV_STEP_LSB +: EV_STEP_W], e_d[EV_LAYER_LSB +: EV_LAYER_W]} <= label_v;
            end
        end
    end

    // ------------------------------------------------------------ registers: taken in one cycle, answered in the next
    logic              g_v, g_rd, g_wr, a_v, a_go, g_hit;
    logic [4:0]        g_tag;
    logic [9:0]        g_from, a_from;          // {far, y, x} of who asks
    logic [24:0]       a_addr;
    logic [31:0]       g_q, a_d;
    logic [N_ERR-1:0]  errors, er_new;
    logic [18:0]       er_add;                  // {-, y 5, x 4, -, counter 6}: written as it stands
    logic              er_want;
    logic [7:0][31:0]  speed;
    logic              f_reg;
    assign f_reg    = r_reg && r_a[A_REG_OP_LSB +: 2] != 2'd2;
    assign g_we     = g_v && g_wr;
    assign g_cnt    = g_a[17:6] == '0;
    assign er_kind  = r_bad || r_reg && r_a[A_REG_OP_LSB +: 2] == 2'd2 || r_rec && r_a[A_REC_QUEUE_LSB +: 3] > 3'd2;
    assign er_bad   = r_v && r[576 + HDR_BAD_LSB];
    always_comb begin
        g_hit = 1'b1;
        g_q   = '0;
        if (g_cnt) g_q = 32'(cnt[g_a[5:0]]);
        else case (g_a)
            18'(REG_ID >> 2):       g_q = {8'd1, 8'd0, 4'(C_LG), 3'd0, my_half, 3'd0, my_die, 4'd2};     // kind 2: adapter of an expert engine
            18'(REG_ERRORS >> 2):   g_q = 32'(errors);
            18'(REG_HOLD >> 2):     g_q = 32'(hold);
            18'(REG_ERR_ADD >> 2):  g_q = 32'(er_add);
            18'(REG_NODE >> 2):     g_q = 32'(links_w);
            18'(REG_NODE >> 2) + 18'd1: g_q = 32'(link_wait);
            18'(REG_NODE >> 2) + 18'd2: g_q = 32'(store_base);
            18'(REG_NODE >> 2) + 18'd3: g_q = {16'(links), rec_state};
            default: begin
                g_hit = g_a >= 18'(REG_PERF >> 2) && g_a < 18'(REG_PERF >> 2) + 18'd8;
                g_q   = g_hit ? speed[3'(g_a - 18'(REG_PERF >> 2))] : '0;
            end
        endcase
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {g_v, a_v}  <= '0;
            hold        <= '0;
            er_add      <= '0;
            links_w     <= '0;
            link_wait   <= 16'd1000;
            store_base  <= '0;
            errors      <= '0;
            er_want     <= 1'b0;
            er_reg      <= 1'b0;
        end else begin
            g_v <= f_reg;
            if (g_v && g_rd) a_v <= 1'b1;
            else if (a_go)   a_v <= 1'b0;
            if (g_we) case (g_a)
                18'(REG_HOLD >> 2):     hold      <= g_d[2:0];
                18'(REG_ERR_ADD >> 2):  er_add    <= g_d[18:0];
                18'(REG_NODE >> 2):     links_w   <= g_d[NCH-1:0];
                18'(REG_NODE >> 2) + 18'd1: link_wait  <= g_d[15:0];
                18'(REG_NODE >> 2) + 18'd2: store_base <= g_d[24:0];
                default: ;
            endcase
            er_reg     <= g_v && (!g_hit || g_rd && a_v && !a_go);
            errors     <= (errors & ~(g_we && g_a == 18'(REG_ERRORS >> 2) ? g_d[N_ERR-1:0] : '0)) | er;
            if (er_new != '0 && er_add[5:0] != '0) er_want <= 1'b1;
            else if (er_go)                        er_want <= 1'b0;
        end
    assign er_new = er & ~errors;
    always_ff @(posedge clk) begin
        if (f_reg) begin
            {g_rd, g_wr} <= {r_a[A_REG_OP_LSB +: 2] == 2'd0, r_a[A_REG_OP_LSB +: 2] == 2'd1};
            g_a    <= r_a[A_REG_OFFSET_LSB +: 18];
            g_tag  <= r_a[A_REG_TAG_LSB +: 5];
            g_d    <= r_d[31:0];
            g_from <= {r_e[X_REG_FAR_LSB], r_e[X_REG_Y_LSB +: 5], r_e[X_REG_X_LSB +: 4]};
        end
        if (g_v && g_rd) begin
            a_d    <= g_q;
            a_from <= g_from;
            a_addr <= {g_tag, 2'd2, g_a};
        end
    end
    // speed: cycles with a layer in work, packets of sums, cycles without a place, cycles without the network, activations, choices, those of this stack, layers
    logic [7:0] sp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            sp    <= '0;
            speed <= '0;
        end else begin
            sp <= {sum_next, ev_mine, ev_choice, x_valid && x_ready, si_valid && !si_ready, ev_wait, q_v && q_rdy, busy};
            for (int i = 0; i < 8; i++) speed[i] <= g_we && g_a == 18'(REG_PERF >> 2) + 18'(i) ? g_d : speed[i] + 32'(sp[i]);
        end

    // ------------------------------------------------------------ what goes out: one register; small packets first, they are rare
    // ACK: records, choices
    logic [2:0][2:0]   rb;                      // records whose place has not gone back yet
    logic              k_v, k_go, k_cho, er_go, d_go, o_take;
    logic [1:0]        k_q;
    logic [57:0]       k_h;
    logic              d_two;                   // ADD: the second packet, for the other die
    logic              d_v, d_drop;
    logic [57:0]       d_h;
    typedef enum logic [2:0] {S_ACK, S_ADD, S_REG, S_EV, S_SUM} src_t;
    src_t              s;
    logic              s_v;
    assign k_q    = rb[0] != '0 ? 2'd0 : rb[1] != '0 ? 2'd1 : 2'd2;
    assign k_cho  = rb == '0;
    assign k_v    = !k_cho || cb_v;
    assign k_h    = k_cho ? header(10'd1 << cb_x, 17'(1 << VEC_Y), cb_other, {3'd0, 3'd3, my_x, my_y, 2'd2, 7'd0, cb_other}, KIND_ACK)
                          : header(10'(1 << CTL_X), 17'(1 << CTL_Y), 1'b0, {3'd0, 1'b0, k_q, my_x, my_y, 2'd2, 8'd0}, KIND_ACK);
    assign d_drop = ad_v && ad.val == '0;
    assign d_v    = er_want || ad_v && !d_drop;
    assign d_h    = er_want ? header(10'd1 << er_add[11:8], 17'd1 << er_add[16:12], 1'b0, 25'({er_add[5:0], 8'd1}), KIND_ADD)
                            : header(ad.xm, ad.ym, ad.other == 2'd1 || d_two, 25'({ad.cnt, ad.val}), KIND_ADD);
    assign o_take = !si_valid || si_ready;
    always_comb begin
        s   = k_v ? S_ACK : d_v ? S_ADD : a_v ? S_REG : e_v && e_free != '0 ? S_EV : S_SUM;
        s_v = s != S_SUM || q_v;
    end
    assign k_go   = o_take && s == S_ACK;
    assign cb_rdy = k_go && k_cho;
    assign d_go   = o_take && s == S_ADD;
    assign er_go  = d_go && er_want;
    assign ad_rdy = d_drop || d_go && !er_want && (ad.other != 2'd2 || d_two);
    assign a_go   = o_take && s == S_REG;
    assign e_go   = o_take && s == S_EV;
    assign q_rdy  = o_take && s == S_SUM;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rb       <= '0;
            d_two    <= 1'b0;
            si_valid <= 1'b0;
        end else begin
            for (int q = 0; q < 3; q++) rb[q] <= rb[q] + 3'(rec_back[q]) - 3'(k_go && !k_cho && k_q == 2'(q));
            if (d_go && !er_want) d_two <= ad.other == 2'd2 && !d_two;
            if (o_take) si_valid <= s_v;
        end
    always_ff @(posedge clk) if (o_take) begin
        si_d[511:0] <= s == S_SUM ? q_d : 512'(s == S_EV ? e_d : 96'(a_d));
        si_d[575:512] <= s == S_SUM ? q_e : '0;
        case (s)
            S_ACK:   si_d[633:576] <= k_h;
            S_ADD:   si_d[633:576] <= d_h;
            S_REG:   si_d[633:576] <= header(10'd1 << a_from[3:0], 17'd1 << a_from[8:4], a_from[9], a_addr, KIND_REG);
            S_EV:    si_d[633:576] <= header(10'(1 << CTL_X), 17'(1 << CTL_Y), 1'b0, '0, KIND_REC);
            default: si_d[633:576] <= q_h;
        endcase
    end
    if (NCH < 2 || NCH > 16 || NCH != 1 << C_LG || COL_LG > 3 || PORT_LG > COL_LG + 1 || HA_W > 20) begin : wrong
        $error("eng_adapter: these sizes are not possible");
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_hold:  assert property (@(posedge clk) disable iff (!rst_n) si_valid && !si_ready |=> si_valid && $stable(si_d)) else $error("eng_adapter: a packet changes while it waits");
    a_event: assert property (@(posedge clk) disable iff (!rst_n) !(e_back && e_free == 3'(EV_PLACE))) else $error("eng_adapter: an event place comes back that was never taken");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

// eng_act_half: a packet of 128 activations in two halves for today's expert_engine, which takes 64 per cycle and wants word = {token, line / 2}.
module eng_act_half import eng_pkg::*; (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 x_valid,
    output logic                x_ready,
    input  wire  [16:0]         x_word,
    input  wire  [575:0]        x_data,
    output logic                xw_valid,
    output logic [TOK_W-1:0]    xw_token,
    output logic [LN_W-1:0]     xw_line,
    output logic [3:0][71:0]    xw_data
);
    logic second;                               // the upper half stands here and goes in this cycle
    logic [3:0][71:0] up;
    logic [16:0]      at;
    assign x_ready  = !second;
    assign xw_valid = second || x_valid;
    assign {xw_token, xw_line} = {(TOK_W+LN_W-1)'(second ? at : x_word), second};
    assign xw_data = second ? up : x_data[287:0];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) second <= 1'b0;
        else        second <= x_valid && !second;
    always_ff @(posedge clk) if (!second) begin
        at <= x_word;
        up <= x_data[575:288];
    end
endmodule
`default_nettype wire
