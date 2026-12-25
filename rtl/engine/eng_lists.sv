// eng_lists: for every expert of a stack the choices that fell on it.
//
// The router sends the choices of a layer, one per cycle, all choices of a token together. A
// choice for an expert of this stack goes to the front of that expert's chain. The number of an
// entry is {token, slot}, so an entry only has to say what comes next:
//
//   entry {token, slot}   {counts here, gate, link}     link: next entry of the chain
//   expert                {length of the chain, first entry}
//   token                 number of its choices that count here
//
// Choices for other stacks leave an entry, too: who reads the entries of a token must see which count.
// There are two banks, one is filled while the dispatcher takes the chains of the other one apart.
// It leaves all lengths at zero, so only a sweep after reset clears the table of experts.
`default_nettype none
module eng_lists import eng_pkg::*; #(
    localparam int T_W = TOK_W + 1 + ID_W,
    localparam int N_W = 17 + ID_W,
    localparam int M_W = K_W + 1
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [G_W-1:0]      cfg_first,      // the experts of this stack: number of the first one, and how many
    input  wire  [E_W:0]        cfg_n,
    input  wire  [K_W-1:0]      cfg_ktop,       // choices per token, less one
    // choices, slot 0 of a token first
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [TOK_W-1:0]    c_token,
    input  wire  [K_W-1:0]      c_slot,
    input  wire  [G_W-1:0]      c_expert,
    input  wire  [15:0]         c_gate,         // BF16
    input  wire                 c_last,         // last one of the layer
    // the dispatcher's side: a layer is complete, its bank, and "done with it"
    output logic                l_valid,
    output logic                l_bank,
    input  wire                 l_done,
    input  wire                 q_tre,          // experts
    input  wire  [E_W-1:0]      q_tra,
    output logic [T_W-1:0]      q_trd,
    input  wire                 q_twe,
    input  wire  [E_W-1:0]      q_twa,
    input  wire  [T_W-1:0]      q_twd,
    input  wire                 q_ere,          // entries
    input  wire  [ID_W-1:0]     q_era,
    output logic [N_W-1:0]      q_erd,
    input  wire                 q_ewe,
    input  wire  [ID_W-1:0]     q_ewa,
    input  wire  [N_W-1:0]      q_ewd,
    input  wire                 q_mre,          // tokens
    input  wire  [TOK_W-1:0]    q_mra,
    output logic [M_W-1:0]      q_mrd,
    input  wire                 q_mwe,
    input  wire  [TOK_W-1:0]    q_mwa,
    input  wire  [M_W-1:0]      q_mwd,
    // RAMs, one per bank
    output logic [1:0]          t_we, t_re, e_we, e_re, m_we, m_re,
    output logic [1:0][E_W-1:0] t_wa, t_ra,
    output logic [1:0][T_W-1:0] t_wd,
    input  wire  [1:0][T_W-1:0] t_rd,
    output logic [1:0][ID_W-1:0] e_wa, e_ra,
    output logic [1:0][N_W-1:0] e_wd,
    input  wire  [1:0][N_W-1:0] e_rd,
    output logic [1:0][TOK_W-1:0] m_wa, m_ra,
    output logic [1:0][M_W-1:0] m_wd,
    input  wire  [1:0][M_W-1:0] m_rd
);
    logic [1:0]         full;                   // bank belongs to the dispatcher
    logic               fb, closing;            // bank being filled; its last choice is on the way
    logic [E_W:0]       sweep;
    assign l_valid = full[l_bank];
    assign c_ready = sweep[E_W] && !full[fb] && !closing;

    // 1: expert of this stack?  2: read its chain  3: new head
    logic [3:1]         v;
    logic [3:1][ID_W-1:0] id;
    logic [3:1][15:0]   gate;
    logic [3:1]         last;
    logic [G_W-1:0]     ex;
    logic [3:2]         mine;
    logic [3:2][E_W-1:0] le;
    logic [G_W:0]       off;
    logic               in, fw, again;
    logic [T_W-1:0]     w_d, w_q, cur;
    logic [M_W-1:0]     have, have_n;
    assign in  = c_valid && c_ready;
    assign off = {1'b0, ex} - {1'b0, cfg_first};
    assign fw  = v[3] && mine[3];
    assign cur = again ? w_q : t_rd[fb];
    assign w_d = {cur[ID_W +: TOK_W+1] + 1'b1, id[3]};
    assign have_n = (id[3][K_W-1:0] == '0 ? '0 : have) + M_W'(mine[3]);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v       <= '0;
            full    <= '0;
            fb      <= 1'b0;
            closing <= 1'b0;
            l_bank  <= 1'b0;
            sweep   <= '0;
        end else begin
            v <= {v[2:1], in};
            if (!sweep[E_W]) sweep <= sweep + 1'b1;
            if (in && c_last) closing <= 1'b1;
            if (v[3] && last[3]) begin
                closing  <= 1'b0;
                full[fb] <= 1'b1;
                fb       <= !fb;
            end
            if (l_done) begin
                full[l_bank] <= 1'b0;
                l_bank       <= !l_bank;
            end
        end
    always_ff @(posedge clk) begin
        id      <= {id[2:1], {c_token, c_slot}};
        gate    <= {gate[2:1], c_gate};
        last    <= {last[2:1], c_last};
        ex      <= c_expert;
        mine    <= {mine[2], !off[G_W] && off[G_W-1:0] < G_W'(cfg_n)};
        le      <= {le[2], off[E_W-1:0]};
        again   <= fw && mine[2] && le[2] == le[3];     // the choice before went to the same expert
        w_q     <= w_d;
        if (v[3]) have <= have_n;
    end

    // A full bank belongs to the reader, but if both are full, it still works on the older one.
    always_comb
        for (int b = 0; b < 2; b++) begin
            automatic logic fill = fb == 1'(b), read = l_bank == 1'(b);
            t_re[b] = full[b] ? q_tre : v[2] && fill;
            t_ra[b] = full[b] ? q_tra : le[2];
            t_we[b] = full[b] ? q_twe && read : !sweep[E_W] || (fw && fill);
            t_wa[b] = full[b] ? q_twa : !sweep[E_W] ? sweep[E_W-1:0] : le[3];
            t_wd[b] = full[b] ? q_twd : !sweep[E_W] ? '0 : w_d;
            e_re[b] = q_ere && read;
            e_ra[b] = q_era;
            e_we[b] = full[b] ? q_ewe && read : v[3] && fill;
            e_wa[b] = full[b] ? q_ewa : id[3];
            e_wd[b] = full[b] ? q_ewd : {mine[3], gate[3], cur[ID_W-1:0]};
            m_re[b] = q_mre && read;
            m_ra[b] = q_mra;
            m_we[b] = full[b] ? q_mwe && read : v[3] && fill && id[3][K_W-1:0] == cfg_ktop;
            m_wa[b] = full[b] ? q_mwa : id[3][ID_W-1:K_W];
            m_wd[b] = full[b] ? q_mwd : have_n;
        end
    assign q_trd = t_rd[l_bank];
    assign q_erd = e_rd[l_bank];
    assign q_mrd = m_rd[l_bank];

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic [K_W-1:0] slot_due;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)  slot_due <= '0;
        else if (in) slot_due <= c_slot == cfg_ktop ? '0 : c_slot + 1'b1;
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) c_valid && !c_ready |=> c_valid && $stable({c_token, c_slot, c_expert, c_gate, c_last}));
    a_slot: assert property (@(posedge clk) disable iff (!rst_n) in |-> c_slot == slot_due && (!c_last || c_slot == cfg_ktop));
    a_done: assert property (@(posedge clk) disable iff (!rst_n) l_done |-> l_valid);
    a_many: assert property (@(posedge clk) disable iff (!rst_n) cfg_n <= (E_W+1)'(1 << E_W));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
