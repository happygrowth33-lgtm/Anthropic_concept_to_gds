// eng_adapter_cho: the choices of the tokens, from packets of up to eight to one per cycle for eng_lists.
//
//   - Packets wait in a RAM of 64 places; every sender has four of them. A place goes back when all of the packet has been taken.
//   - Every sender marks the last packet of a layer. Packets behind the mark number `lasts` belong to the next layer and wait until that one is in work.
//   - The engine wants to know its last choice, but the mark may come in a packet without a choice. So one choice is held back until the next one or the last
//     mark has come. It is always the last one of a token, because a packet holds whole tokens.
//   - A layer without any choice gets one token whose experts lie outside this stack, so that the engine ends it like all others.
//   - Tokens that have a choice on this stack are counted: so many sums will come.
`default_nettype none
module eng_adapter_cho import eng_pkg::*, soc_rec_pkg::*; #(
    parameter int LG = 6,                       // log2 of the places for packets
    localparam int CI = 1 + 1 + TOK_W + K_W + G_W + 16,       // {valid, no weights, token, slot, expert, gate}
    localparam int PK = 1 + 8 * CI              // {mark, choices}
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [E_W:0]        cfg_n,          // experts of this stack
    input  wire  [G_W-1:0]      cfg_first,
    input  wire  [K_W-1:0]      cfg_ktop,
    // packets from the network, always taken
    input  wire                 i_valid,
    input  wire  [511:0]        i_d,
    output logic                er_full,
    // the layer whose choices are taken
    input  wire                 on,
    input  wire  [7:0]          lasts,
    output logic                done,           // pulse: all of them are in the engine
    output logic [TOK_W:0]      due,            // with done: tokens that have one here
    // a packet has been emptied
    output logic                back_valid,
    input  wire                 back_ready,
    output logic [TOK_W-1:0]    back,           // token of choice 0: it names the sender, also if this choice is not valid
    // expert_engine
    output logic                c_valid,
    input  wire                 c_ready,
    output logic [TOK_W-1:0]    c_token,
    output logic [K_W-1:0]      c_slot,
    output logic [G_W-1:0]      c_expert,
    output logic [15:0]         c_gate,
    output logic                c_last,
    // observer
    output logic                ev_choice, ev_mine,
    output logic                er_cut          // the choices of a token do not come as slot 0 .. ktop in a row
);
    typedef struct packed {
        logic [TOK_W-1:0]    token;
        logic [K_W-1:0]      slot;
        logic [G_W-1:0]      expert;
        logic [15:0]         gate;
    } choice_t;
    typedef struct packed {
        logic                valid;
        logic                away;              // not for any expert that the engine could have
        choice_t             c;
    } item_t;
    // ------------------------------------------------------------ packets
    logic [PK-1:0]     w_d, r_d;
    logic              w_mark, p_v, p_pop, re, put;
    item_t [7:0]       w_i, p_i;
    logic [LG-1:0]     wa, ra;
    logic [LG:0]       n;
    always_comb begin
        w_mark = 1'b0;
        for (int i = 0; i < 8; i++) begin
            automatic logic [63:0] f = i_d[64*i +: 64];
            w_mark       |= f[F_CHO_CHOICE_LAST_LSB];
            w_i[i].valid  = f[F_CHO_CHOICE_VALID_LSB];
            w_i[i].away   = f[F_CHO_CHOICE_NOWEIGHT_LSB] || (F_CHO_CHOICE_EXPERT_W-G_W)'(f[F_CHO_CHOICE_EXPERT_LSB +: F_CHO_CHOICE_EXPERT_W] >> G_W) != '0;
            w_i[i].c      = '{token: TOK_W'(f[F_CHO_CHOICE_TOKEN_LSB +: F_CHO_CHOICE_TOKEN_W]), slot: K_W'(f[F_CHO_CHOICE_SLOT_LSB +: F_CHO_CHOICE_SLOT_W]),
                              expert: G_W'(f[F_CHO_CHOICE_EXPERT_LSB +: F_CHO_CHOICE_EXPERT_W]), gate: f[F_CHO_CHOICE_GATE_LSB +: F_CHO_CHOICE_GATE_W]};
        end
    end
    assign w_d = {w_mark, w_i};
    assign put = i_valid && !n[LG];
    npu_ramfifo #(.LG(LG)) u_q (.clk, .rst_n, .put, .waddr(wa), .re, .raddr(ra), .valid(p_v), .ready(p_pop));
    ram_1r1w #(.AW(LG), .DW(PK)) u_ram (.clk, .we(put), .waddr(wa), .wdata(w_d), .re, .raddr(ra), .rdata(r_d));
    logic              p_mark;
    assign {p_mark, p_i} = r_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n       <= '0;
            er_full <= 1'b0;
        end else begin
            n       <= n + (LG+1)'(put) - (LG+1)'(p_pop);
            er_full <= i_valid && n[LG];
        end

    // ------------------------------------------------------------ one choice per cycle: packet -> held one -> register at the engine
    logic [7:0]        seen, rest;              // choices of this packet that have left; that have not
    logic [2:0]        idx;
    logic              any, room, step, h_v, h_away, fin, empty, mine, counts;
    choice_t           h;
    logic [7:0]        marks;
    logic [K_W-1:0]    es, ns;                  // slot of the token that stands for "nothing"; the slot that should come next
    logic [G_W:0]      off;
    logic [G_W-1:0]    ex;
    logic              c_move, go;
    always_comb begin
        for (int i = 0; i < 8; i++) rest[i] = p_i[i].valid && !seen[i];
        idx = '0;
        for (int i = 7; i >= 0; i--) if (rest[i]) idx = 3'(i);
    end
    assign any    = rest != '0;
    assign room   = !c_valid || c_ready;
    assign go     = p_v && on && !fin && !done && lasts != '0;            // the packet belongs to this layer
    assign step   = go && any && (!h_v || room);
    assign p_pop  = go && (back_ready || !back_valid) && (!any || step && (rest & (rest - 1'b1)) == '0);
    assign c_move = h_v && room && (fin || step);                         // the held one goes on
    // number of the expert as eng_lists looks at it; one below the first is never here, because a stack has at most 2^E_W of 2^G_W experts
    assign ex     = h_away ? cfg_first - 1'b1 : h.expert;
    assign off    = {1'b0, ex} - {1'b0, cfg_first};
    assign mine   = !off[G_W] && off[G_W-1:0] < G_W'(cfg_n);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {c_valid, h_v, fin, empty, counts, done, back_valid} <= '0;
            {seen, marks, es} <= '0;
            due               <= '0;
            {ev_choice, ev_mine, er_cut} <= '0;
            ns                <= '0;
        end else begin
            done      <= 1'b0;
            ev_choice <= 1'b0;
            ev_mine   <= 1'b0;
            er_cut    <= 1'b0;
            if (back_ready) back_valid <= 1'b0;
            if (step) seen[idx] <= 1'b1;
            if (p_pop) begin
                seen       <= '0;
                back_valid <= 1'b1;
                if (p_mark) begin
                    marks <= marks + 1'b1;
                    if (marks + 1'b1 == lasts) begin
                        fin   <= 1'b1;
                        empty <= !h_v && !step;
                    end
                end
            end
            if (on && lasts == '0 && !fin && !done) {fin, empty} <= 2'b11;    // nobody sends anything
            if (step)        h_v <= 1'b1;
            else if (c_move) h_v <= 1'b0;
            if (room) c_valid <= 1'b0;
            if (c_move) begin
                c_valid   <= 1'b1;
                ev_choice <= 1'b1;
                ev_mine   <= mine;
                er_cut    <= h.slot != ns || ns != '0 && h.token != c_token;
                ns        <= h.slot == cfg_ktop ? '0 : h.slot + 1'b1;
                counts    <= h.slot != cfg_ktop && (counts || mine);
                if (h.slot == cfg_ktop && (counts || mine)) due <= due + 1'b1;
            end
            if (fin && empty && room) begin
                c_valid <= 1'b1;
                es      <= es + 1'b1;
                if (es == cfg_ktop) empty <= 1'b0;
            end
            if (fin && !empty && !h_v && !done) begin                       // everything has been handed over
                done  <= 1'b1;
                fin   <= 1'b0;
                marks <= '0;
                es    <= '0;
            end
            if (done) due <= '0;
        end
    always_ff @(posedge clk) begin
        if (p_pop) back <= p_i[0].c.token;
        if (step) {h_away, h} <= {p_i[idx].away, p_i[idx].c};
        if (c_move || fin && empty && room) begin
            c_token  <= empty ? '0 : h.token;
            c_slot   <= empty ? es : h.slot;
            c_expert <= empty ? cfg_first - 1'b1 : ex;
            c_gate   <= h.gate;
            c_last   <= fin && (!empty || es == cfg_ktop);
        end
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_stay: assert property (@(posedge clk) disable iff (!rst_n) c_valid && !c_ready |=> c_valid && $stable({c_token, c_slot, c_expert, c_gate, c_last}));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
