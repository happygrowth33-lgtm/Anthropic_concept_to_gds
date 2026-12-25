// eng_maker: cuts the chains of a layer into lots of tokens.
//
// Two makers share one small machine, each with its own spaces for activations:
//   live [0]        takes the next expert whose gate+up part is still far enough away and makes its
//                   first lot, so that the weights can go straight from the link into a tile. It
//                   also reports the parts of experts that nobody wants. Tokens that come late would
//                   do harm twice: the groups before them wait in the ring until the experts before them
//                   are done, and so long the lot holds spaces that the experts after it need.
//   background [1]  follows in the order of the flash and empties the chains that the live one has
//                   left behind; their weights wait in the HBM ring. In between it serves the
//                   experts that stay in HBM.
// The background maker never passes the live one, and neither can take the other one's spaces. That is
// what keeps the ring from locking up: see the design note in expert_engine.sv.
//
// A step: the entry of a token is read, the token goes to the copy engine, and the entry's link is
// replaced by the number of the row that will hold the token's results.
`default_nettype none
module eng_maker import eng_pkg::*; #(
    parameter int ROWS = 32,
    localparam int T_W = TOK_W + 1 + ID_W,
    localparam int N_W = 17 + ID_W
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [E_W:0]        cfg_nf,         // experts of a layer that come from flash
    input  wire  [E_W:0]        cfg_nr,         // and those that stay in HBM; they have the numbers after them
    input  wire  [HM_W-1:0]     cfg_rwords,     // HBM words from one of them to the next
    input  wire  [1:0][NQ-1:0]  cfg_qmask,      // spaces of the two makers: down inputs (one per lot)
    input  wire  [1:0][NS-1:0]  cfg_smask,      // and gate+up inputs
    input  wire  [1:0]          cfg_lead,       // a live part comes at least so many parts after the one that is arriving
    // layer
    input  wire                 l_valid,        // the chains are complete
    input  wire                 l_done,
    input  wire                 l_bank,
    input  wire  [HM_W-1:0]     l_res,          // first resident expert of the layer
    output logic                made,           // all lots of the layer are made
    // chains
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
    // which choice stands in row r of lot q
    output logic                rw_we,
    output logic [Q_W+ROW_W-1:0] rw_addr,
    output logic [ID_W-1:0]     rw_data,
    // new lot
    output logic                op_valid,
    output logic [Q_W-1:0]      op_q,
    output logic [S_W-1:0]      op_s,
    output logic [E_W-1:0]      op_e,
    output logic                op_res,
    output logic [ROW_W:0]      op_tok,
    output logic                op_last,
    output logic [ID_W:0]       op_row,
    output logic [1:0][PN_W-1:0] op_part,       // gate+up, down
    output logic [HM_W-1:0]     op_addr,
    input  wire  [NQ-1:0]       q_free,
    input  wire  [NS-1:0]       s_free,
    // tokens to copy
    output logic [1:0]          jb_valid,
    input  wire  [1:0]          jb_ready,
    output logic [1:0][TOK_W-1:0] jb_token,
    output logic [1:0][Q_W-1:0] jb_q,
    output logic [1:0][S_W-1:0] jb_s,
    output logic [1:0][ROW_W-1:0] jb_row,
    // parts without tokens
    output logic                nk_valid,
    input  wire                 nk_ready,
    output logic [PN_W-1:0]     nk_part,
    // the stream, counted in parts: known to all channels, passed in all channels
    input  wire  [PN_W-1:0]     n_part,
    input  wire  [PN_W-1:0]     n_gone
);
    typedef enum logic [2:0] {C_OFF, C_FIND, C_WAIT, C_ROWS, C_NIL0, C_NIL1, C_DONE} cst_t;
    typedef enum logic [3:0] {M_PICK, M_TAB0, M_TAB1, M_OPEN, M_ENT0, M_ENT1, M_ENT2, M_BACK, M_REST} mst_t;
    cst_t [1:0]                cs;
    mst_t                      ms;
    logic                      c;               // maker in work
    logic [1:0][E_W:0]         e;               // its expert
    logic [1:0][1:0][PN_W-1:0] part;            // and that expert's parts
    logic [E_W:0]              re;              // next resident expert
    logic [HM_W-1:0]           raddr;
    logic                      res;             // the background maker works on it
    logic [1:0][TOK_W:0]       cnt;             // tokens left in the chain
    logic [1:0][ID_W-1:0]      head;
    logic [1:0][Q_W-1:0]       q;
    logic [1:0][S_W-1:0]       s;
    logic [1:0][ROW_W-1:0]     r, r_top;
    logic [1:0][ID_W-1:0]      row;             // number of the token's row in the layer
    logic [ID_W-1:0]           rows;            // given out so far
    logic [PN_W-1:0]           base;            // first part of the layer
    logic [E_W-1:0]            tab;             // expert in the table
    logic [16:0]               keep;            // rest of an entry
    logic [ID_W-1:0]           link;

    function automatic logic below(input logic [PN_W-1:0] a, input logic [PN_W-1:0] b);   // modulo
        logic [PN_W-1:0] d;
        d = a - b;
        return d[PN_W-1];
    endfunction

    // ----------------------------------------------- what could be done, one cycle old
    logic [1:0]                f_row, f_open, f_find;
    logic                      f_gone, f_nil, f_res, f_end0, f_end1;
    logic [1:0][Q_W-1:0]       fq;
    logic [1:0][S_W-1:0]       fs;
    always_ff @(posedge clk) begin
        for (int i = 0; i < 2; i++) begin
            f_row[i]  <= cs[i] == C_ROWS && !jb_valid[i];
            f_open[i] <= cs[i] == C_WAIT && (q_free & cfg_qmask[i]) != '0 && (s_free & cfg_smask[i]) != '0;
            fq[i] <= '0;
            fs[i] <= '0;
            for (int k = NQ-1; k >= 0; k--) if (q_free[k] && cfg_qmask[i][k]) fq[i] <= Q_W'(k);
            for (int k = NS-1; k >= 0; k--) if (s_free[k] && cfg_smask[i][k]) fs[i] <= S_W'(k);
        end
        f_gone    <= below(part[0][0], n_gone + PN_W'(cfg_lead));
        f_nil     <= !nk_valid && ((cs[0] == C_NIL0 && below(part[0][0], n_part)) || (cs[0] == C_NIL1 && below(part[0][1], n_part)));
        f_end0    <= e[0] == cfg_nf;
        f_end1    <= e[1] == cfg_nf && re == cfg_nr;
        f_find[0] <= cs[0] == C_FIND;
        f_find[1] <= cs[1] == C_FIND && (e[1] != e[0] || re != cfg_nr || e[1] == cfg_nf);
        f_res     <= e[1] == e[0];              // nothing left behind: a resident expert, if there is one
    end

    assign made = cs[0] == C_DONE && cs[1] == C_DONE;
    logic all, one;                             // the chain's tokens fit into one lot; last row of the lot
    assign all = cnt[c] <= (TOK_W+1)'(ROWS);
    assign one = r[c] == r_top[c];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cs       <= {C_OFF, C_OFF};
            ms       <= M_PICK;
            jb_valid <= '0;
            nk_valid <= 1'b0;
            base     <= '0;
        end else begin
            for (int i = 0; i < 2; i++) if (jb_ready[i]) jb_valid[i] <= 1'b0;
            if (nk_ready) nk_valid <= 1'b0;
            if (l_done) base <= base + PN_W'({cfg_nf, 1'b0});
            if (l_done) cs <= {C_OFF, C_OFF};
            else if (l_valid && cs[0] == C_OFF) cs <= {C_FIND, C_FIND};
            case (ms)
                M_PICK: begin
                    ms <= M_REST;
                    if (f_row[0] || f_row[1])            ms <= M_ENT0;
                    else if (cs[0] == C_WAIT && f_gone)  cs[0] <= C_FIND;               // too late to be live
                    else if (f_open[0] || f_open[1])     ms <= M_OPEN;
                    else if (f_nil) begin
                        nk_valid <= 1'b1;
                        cs[0]    <= cs[0] == C_NIL0 ? C_NIL1 : C_FIND;
                    end
                    else if (f_find[0] && f_end0)        cs[0] <= C_DONE;
                    else if (f_find[0])                  ms <= M_TAB0;
                    else if (f_find[1] && f_end1)        cs[1] <= C_DONE;
                    else if (f_find[1])                  ms <= M_TAB0;
                    else                                 ms <= M_PICK;
                end
                M_TAB0: ms <= M_TAB1;
                M_TAB1: begin                   // an empty chain: the live maker reports it, the other one goes on
                    ms    <= M_REST;
                    cs[c] <= q_trd[ID_W +: TOK_W+1] != '0 ? C_WAIT : c ? C_FIND : C_NIL0;
                end
                M_OPEN: begin
                    ms    <= M_REST;
                    cs[c] <= C_ROWS;
                end
                M_ENT0: ms <= M_ENT1;
                M_ENT1: ms <= M_ENT2;
                M_ENT2: begin
                    ms          <= one ? M_BACK : M_REST;
                    jb_valid[c] <= 1'b1;
                end
                M_BACK: begin                   // what is left of the chain goes back into the table
                    ms    <= M_REST;
                    cs[c] <= C_FIND;
                end
                default: ms <= M_PICK;          // M_REST: the flags follow
            endcase
        end

    // The live maker moves on after every lot, the other one when it finds the chain empty.
    logic step0, step1;
    assign step0 = (ms == M_BACK && !c) || (ms == M_PICK && !(f_row[0] || f_row[1]) &&
                   ((cs[0] == C_WAIT && f_gone) || (!(f_open[0] || f_open[1]) && f_nil && cs[0] == C_NIL1)));
    assign step1 = ms == M_TAB1 && c && q_trd[ID_W +: TOK_W+1] == '0;
    always_ff @(posedge clk) begin
        if (cs[0] == C_OFF) begin
            e     <= '0;
            for (int i = 0; i < 2; i++) part[i] <= {base + (cfg_nf == (E_W+1)'(1) ? PN_W'(1) : PN_W'(2)), base};
            re    <= '0;
            raddr <= l_res;
            rows  <= '0;
        end
        // GU0 GU1 D0 GU2 D1 ...: two parts further per expert, except at both ends
        for (int i = 0; i < 2; i++)
            if (i == 0 ? step0 : step1 && !res) begin
                e[i]       <= e[i] + 1'b1;
                part[i][0] <= part[i][0] + (e[i] == '0 ? PN_W'(1) : PN_W'(2));
                part[i][1] <= part[i][1] + (e[i] + (E_W+1)'(2) == cfg_nf ? PN_W'(1) : PN_W'(2));
            end
        if (step1 && res) begin
            re    <= re + 1'b1;
            raddr <= raddr + cfg_rwords;
        end
        case (ms)
            M_PICK: begin
                if (f_row[0] || f_row[1])        c <= !f_row[0];
                else if (f_open[0] || f_open[1]) c <= !f_open[0];
                else                             c <= !f_find[0];
                if (f_find[1] && !f_find[0] && !f_row[0] && !f_row[1] && !f_open[0]) res <= f_res;
                if (!nk_valid) nk_part <= cs[0] == C_NIL0 ? part[0][0] : part[0][1];
            end
            M_TAB1: {cnt[c], head[c]} <= q_trd;
            M_OPEN: begin
                q[c]     <= fq[c];
                s[c]     <= fs[c];
                r[c]     <= '0;
                r_top[c] <= all ? ROW_W'(cnt[c] - 1'b1) : ROW_W'(ROWS - 1);
                row[c]   <= rows;
                rows     <= rows + (all ? ID_W'(cnt[c]) : ID_W'(ROWS));
            end
            M_ENT1: {keep, link} <= q_erd;
            M_ENT2: begin
                jb_token[c] <= head[c][ID_W-1:K_W];
                jb_q[c]     <= q[c];
                jb_s[c]     <= s[c];
                jb_row[c]   <= r[c];
                head[c]     <= link;
                cnt[c]      <= cnt[c] - 1'b1;
                r[c]        <= r[c] + 1'b1;
                row[c]      <= row[c] + 1'b1;
            end
            default: ;
        endcase
    end

    assign tab      = c && res ? E_W'(cfg_nf + re) : e[c][E_W-1:0];
    assign q_tre    = ms == M_TAB0;
    assign q_tra    = tab;
    assign q_twe    = ms == M_BACK;
    assign q_twa    = tab;
    assign q_twd    = {cnt[c], head[c]};
    assign q_ere    = ms == M_ENT0;
    assign q_era    = head[c];
    assign q_ewe    = ms == M_ENT2;
    assign q_ewa    = head[c];
    assign q_ewd    = {keep, row[c]};
    assign rw_we    = ms == M_ENT2;
    assign rw_addr  = {q[c], r[c]};
    assign rw_data  = head[c];
    assign op_valid = ms == M_OPEN;
    assign op_q     = fq[c];
    assign op_s     = fs[c];
    assign op_e     = tab;
    assign op_res   = c && res;
    assign op_tok   = all ? (ROW_W+1)'(cnt[c]) : (ROW_W+1)'(ROWS);
    assign op_last  = all;
    assign op_row   = {l_bank, rows};
    assign op_part  = part[c];
    assign op_addr  = raddr;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_split:  assert property (@(posedge clk) disable iff (!rst_n) (cfg_qmask[0] & cfg_qmask[1]) == '0 && (cfg_smask[0] & cfg_smask[1]) == '0);
    a_here:   assert property (@(posedge clk) disable iff (!rst_n) ms == M_ENT2 |-> keep[16]);              // only choices of this stack hang in a chain
    a_free:   assert property (@(posedge clk) disable iff (!rst_n) op_valid |-> q_free[op_q] && s_free[op_s] && cfg_qmask[c][op_q] && cfg_smask[c][op_s]);
    a_behind: assert property (@(posedge clk) disable iff (!rst_n) cs[0] != C_OFF |-> e[1] <= e[0]);
    a_done:   assert property (@(posedge clk) disable iff (!rst_n) l_done |-> made);
    a_nil:    assert property (@(posedge clk) disable iff (!rst_n) nk_valid && !nk_ready |=> nk_valid && $stable(nk_part));
    a_known:  assert property (@(posedge clk) disable iff (!rst_n) nk_valid |-> below(nk_part, n_part));
    for (genvar i = 0; i < 2; i++) begin : chk
        a_job: assert property (@(posedge clk) disable iff (!rst_n) jb_valid[i] && !jb_ready[i] |=> jb_valid[i] && $stable({jb_token[i], jb_q[i], jb_s[i], jb_row[i]}));
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
