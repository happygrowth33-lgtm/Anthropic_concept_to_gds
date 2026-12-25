// eng_retire: ticks off the tokens of a finished lot and calls for the sums that have become complete.
//
// A token may want several experts of this stack. When the last one is done, its rows of results
// are added up: one command per row, in the order of the token's choices, with the row's number and
// its gate. So the sum does not depend on the order in which the experts were done.
`default_nettype none
module eng_retire import eng_pkg::*; #(
    localparam int N_W = 17 + ID_W,
    localparam int M_W = K_W + 1,
    parameter int WAIT_LG = 4                   // complete tokens that can wait for their turn
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [K_W-1:0]      cfg_ktop,       // choices per token, less one
    input  wire                 l_bank,
    // finished lots
    input  wire  [NQ-1:0]       rt_valid,
    input  wire  [NQ-1:0][ROW_W:0] rt_tok,
    output logic                rt_done,
    output logic [Q_W-1:0]      rt_q,
    // which choice stands in row r of lot q
    output logic                rr_re,
    output logic [Q_W+ROW_W-1:0] rr_addr,
    input  wire  [ID_W-1:0]     rr_data,
    // per token: experts of this stack that are not done
    output logic                q_mre,
    output logic [TOK_W-1:0]    q_mra,
    input  wire  [M_W-1:0]      q_mrd,
    output logic                q_mwe,
    output logic [TOK_W-1:0]    q_mwa,
    output logic [M_W-1:0]      q_mwd,
    // entries of the choices, shared with the maker of the lots, who goes first
    output logic                en_req,
    input  wire                 en_gnt,
    output logic [ID_W-1:0]     en_addr,
    input  wire  [N_W-1:0]      en_data,
    // commands
    output logic                rd_valid,
    input  wire                 rd_ready,
    output rd_t                 rd,
    output logic                idle
);
    // ------------------------------------------------------------- lot by lot, row by row
    typedef enum logic [2:0] {R_PICK, R_ROW, R_TOK, R_CNT, R_ACT} rst_t;
    rst_t             rs;
    logic [ROW_W:0]   r, tok;
    logic [TOK_W-1:0] t;
    logic [M_W-1:0]   left;
    logic             w_in, w_in_rdy, w_v, w_rdy, over;
    logic [TOK_W-1:0] w_t;
    assign w_in = rs == R_ACT && left == M_W'(1);                   // that was the last one
    assign over = rs == R_ACT && (!w_in || w_in_rdy);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rs      <= R_PICK;
            rt_done <= 1'b0;
        end else begin
            rt_done <= over && r + 1'b1 == tok;
            case (rs)
                R_PICK:  if (rt_valid != '0 && !rt_done) rs <= R_ROW;
                R_ROW:   rs <= R_TOK;
                R_TOK:   rs <= R_CNT;
                R_CNT:   rs <= R_ACT;
                default: if (over) rs <= r + 1'b1 == tok ? R_PICK : R_ROW;
            endcase
        end
    always_ff @(posedge clk) begin
        if (rs == R_PICK) begin
            r <= '0;
            for (int i = NQ-1; i >= 0; i--) if (rt_valid[i]) begin
                rt_q <= Q_W'(i);
                tok  <= rt_tok[i];
            end
        end else if (over) r <= r + 1'b1;
        if (rs == R_TOK) t    <= rr_data[ID_W-1:K_W];
        if (rs == R_CNT) left <= q_mrd;
    end
    assign rr_re   = rs == R_ROW;
    assign rr_addr = {rt_q, r[ROW_W-1:0]};
    assign q_mre   = rs == R_TOK;
    assign q_mra   = rr_data[ID_W-1:K_W];
    assign q_mwe   = over;
    assign q_mwa   = t;
    assign q_mwd   = left - 1'b1;
    eng_fifo #(.W(TOK_W), .LG(WAIT_LG)) u_wait (.clk, .rst_n, .i_valid(w_in), .i_ready(w_in_rdy), .i_data(t), .o_valid(w_v), .o_ready(w_rdy), .o_data(w_t));

    // ------------------------------------------- the choices of a token that count on this stack
    // A command is sent when the next one is found, or none: only then it is known to be the last.
    typedef enum logic [1:0] {E_ASK, E_GET, E_ACT, E_END} est_t;
    est_t             es;
    logic [K_W-1:0]   k;
    logic             here, held, out;
    logic [15:0]      gate, gate_h;
    logic [ID_W-1:0]  row, row_h;
    assign out     = !rd_valid || rd_ready;
    assign en_req  = es == E_ASK && w_v;
    assign en_addr = {w_t, k};
    assign w_rdy   = es == E_END && out;
    assign idle    = rs == R_PICK && !w_v && !rd_valid;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            es       <= E_ASK;
            k        <= '0;
            held     <= 1'b0;
            rd_valid <= 1'b0;
        end else begin
            if (rd_ready) rd_valid <= 1'b0;
            case (es)
                E_ASK: if (w_v && en_gnt) es <= E_GET;
                E_GET: es <= E_ACT;
                E_ACT: if (!here || !held || out) begin
                    if (here) held     <= 1'b1;
                    if (here && held) rd_valid <= 1'b1;
                    k  <= k + 1'b1;
                    es <= k == cfg_ktop ? E_END : E_ASK;
                end
                default: if (out) begin
                    rd_valid <= 1'b1;
                    held     <= 1'b0;
                    k        <= '0;
                    es       <= E_ASK;
                end
            endcase
        end
    always_ff @(posedge clk) begin
        if (es == E_GET) {here, gate, row} <= en_data;
        if (es == E_ACT && here && (!held || out)) {gate_h, row_h} <= {gate, row};
        if ((es == E_ACT && here && held && out) || (es == E_END && out)) rd <= '{token: w_t, last: es == E_END, gate: gate_h, row: {l_bank, row_h}};
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_left: assert property (@(posedge clk) disable iff (!rst_n) rs == R_ACT |-> left != '0);
    a_held: assert property (@(posedge clk) disable iff (!rst_n) es == E_END |-> held);
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) rd_valid && !rd_ready |=> rd_valid && $stable(rd));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
