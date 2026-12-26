// attn_group: eight rows of the attention tile with their operand RAMs and two exponential units, and one step of every bus.
//
// The groups stand one behind the other along the way of the beats. All that comes from the head of the tile or goes there passes
// a register in every group: no wire is longer than a group, however many there are.
//   beats       row to row, one cycle each (fp8_row_core)
//   loads       group g writes a word g + 1 cycles after it left the head (attn_load knows)
//   drain       the order goes down, the word comes back with its valid bit: 2 g cycles more than for the first group (attn_norm knows)
//   sums        come back too; each group holds them for `hold` cycles, so that all groups of a port take equally long
// The RAMs belong to the group, so a row has its place for the sums and none for loads: 512 registers here serve eight rows.
`default_nettype none
module attn_group import attn_pkg::*; #(
    parameter int N       = 8,                  // rows: 4 or 8
    parameter int BANK_LG = 6,                  // operand words per bank, log2
    parameter int R_W     = 7,                  // row number
    parameter int NGP     = 8,                  // groups per result port
    parameter int G_W     = 4                   // number of a group
) (
    input  wire                          clk,
    input  wire                          rst_n,
    // stand still while jobs run, so they pass on without a register: number of the group, attention scale
    input  wire  [G_W-1:0]               num_i,
    output logic [G_W-1:0]               num_o,
    input  wire  [15:0]                  cfg_c_i,
    output logic [15:0]                  cfg_c_o,
    input  wire  [5:0]                   cfg_k_i,
    output logic [5:0]                   cfg_k_o,
    // beats
    input  wire                          v_i,
    input  beat_t                        b_i,
    input  wire  [NM-1:0][UN_W-1:0]      w_i,
    output logic                         v_o,
    output beat_t                        b_o,
    output logic [NM-1:0][UN_W-1:0]      w_o,
    // loads
    input  wire                          ld_v_i,
    input  wire                          ld_bank_i,
    input  wire  [R_W-1:0]               ld_row_i,
    input  wire  [XA_W-1:0]              ld_addr_i,
    input  wire  [NM*8-1:0]              ld_data_i,
    output logic                         ld_v_o,
    output logic                         ld_bank_o,
    output logic [R_W-1:0]               ld_row_o,
    output logic [XA_W-1:0]              ld_addr_o,
    output logic [NM*8-1:0]              ld_data_o,
    // drain: order down, accumulator word back
    input  wire                          dr_v_i,
    input  wire                          dr_bank_i,
    input  wire  [R_W-1:0]               dr_row_i,
    input  wire  [XA_W-1:0]              dr_addr_i,
    output logic                         dr_v_o,
    output logic                         dr_bank_o,
    output logic [R_W-1:0]               dr_row_o,
    output logic [XA_W-1:0]              dr_addr_o,
    input  wire                          da_v_i,
    input  wire  [AW_W-1:0]              da_i,  // zero without da_v_i
    output logic                         da_v_o,
    output logic [AW_W-1:0]              da_o,
    // sums back
    input  wire                          g_v_i,
    input  wire  [Y_W-1:0]               g_y_i, // zero without g_v_i; the last group of a port does not look at them
    output logic                         g_v_o,
    output logic [Y_W-1:0]               g_y_o
);
    localparam int HOLD = 7;
    logic [R_W-1:0] first;                      // number of the first row
    logic [2:0]     hold;                       // groups of this port behind this one
    logic [15:0]    cfg_c;
    logic [5:0]     cfg_k;
    logic           gb_v;
    logic [Y_W-1:0] gb_y;
    assign first = R_W'(int'(num_i) * N);
    assign hold  = 3'(NGP - 1 - int'(num_i) % NGP);
    assign num_o = num_i + 1'b1;
    assign {cfg_c, cfg_k}     = {cfg_c_i, cfg_k_i};
    assign {cfg_c_o, cfg_k_o} = {cfg_c_i, cfg_k_i};
    assign {gb_v, gb_y}       = {g_v_i, g_y_i} & {(Y_W + 1){hold != '0}};
    // ------------------------------------------------------------- one step of the buses
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ld_v_o <= 1'b0;
            dr_v_o <= 1'b0;
        end else begin
            ld_v_o <= ld_v_i;
            dr_v_o <= dr_v_i;
        end
    always_ff @(posedge clk) begin
        if (ld_v_i) {ld_bank_o, ld_row_o, ld_addr_o, ld_data_o} <= {ld_bank_i, ld_row_i, ld_addr_i, ld_data_i};
        if (dr_v_i) {dr_bank_o, dr_row_o, dr_addr_o}            <= {dr_bank_i, dr_row_i, dr_addr_i};
    end

    // ------------------------------------------------------------- rows
    logic  [N:0]                    v;
    beat_t [N:0]                    b;
    logic  [N:0][NM-1:0][UN_W-1:0]  w;
    logic  [N-1:0]                  y_v, y_att, y_j0, y_msk;
    logic  [N-1:0][Y_W-1:0]         y;
    logic  [N-1:0][NT-1:0][P_W-1:0] prob;
    logic  [N-1:0][D_W-1:0]         rise;
    logic  [N-1:0][DEN_W-1:0]       den;
    logic  [N-1:0][1:0]             d_v;        // the word that a RAM shows belongs to the drain
    logic  [N-1:0][1:0][AW_W-1:0]   d_w;
    assign v[0] = v_i;
    assign b[0] = b_i;
    assign w[0] = w_i;
    assign v_o  = v[N];
    assign b_o  = b[N];
    assign w_o  = w[N];
    for (genvar r = 0; r < N; r++) begin : row
        logic                     c_re, c_rbank, c_sel, c_we, c_wbank, ld, dr;
        logic [XA_W-1:0]          c_raddr, c_waddr, waddr;
        logic [NG-1:0][ACC_W-1:0] c_sum;
        logic [1:0][NM*8-1:0]     q;
        logic [AW_W-1:0]          wdata;
        fp8_row_core u_row (
            .clk, .rst_n, .v_i(v[r]), .b_i(b[r]), .w_i(w[r]), .v_o(v[r+1]), .b_o(b[r+1]), .w_o(w[r+1]),
            .m_re(c_re), .m_rbank(c_rbank), .m_raddr(c_raddr), .m_sel(c_sel), .m_rdata(c_sel ? q[1] : q[0]),
            .m_we(c_we), .m_wbank(c_wbank), .m_waddr(c_waddr), .m_sum(c_sum), .p_i(prob[r]), .d_i(rise[r]),
            .y_v(y_v[r]), .y_att(y_att[r]), .y_j0(y_j0[r]), .y_msk(y_msk[r]), .y(y[r]));
        assign ld    = ld_v_o && (ld_row_o ^ first) == R_W'(r);
        assign dr    = dr_v_o && (dr_row_o ^ first) == R_W'(r);
        assign waddr = c_we ? c_waddr : ld_addr_o;
        assign wdata = c_we ? {den[r], c_sum} : ld_data_o[AW_W-1:0];
        for (genvar k = 0; k < 2; k++) begin : bank
            logic dk;
            assign dk = dr && dr_bank_o == 1'(k);
            ram_1r1w #(.AW(BANK_LG), .DW(NM*8)) u_x (
                .clk, .we(c_we ? c_wbank == 1'(k) : ld && ld_bank_o == 1'(k)), .waddr(waddr[BANK_LG-1:0]), .wdata({ld_data_o[NM*8-1:AW_W], wdata}),
                .re(dk || (c_re && c_rbank == 1'(k))), .raddr(dk ? dr_addr_o[BANK_LG-1:0] : c_raddr[BANK_LG-1:0]), .rdata(q[k]));
            always_ff @(posedge clk or negedge rst_n)
                if (!rst_n) d_v[r][k] <= 1'b0;
                else        d_v[r][k] <= dk;
            assign d_w[r][k] = q[k][AW_W-1:0] & {AW_W{d_v[r][k]}};
        end
`ifndef SYNTHESIS
        /* verilator lint_off SYNCASYNCNET */
        // The sums win the write port; a load in the same cycle would be lost.
        a_load:  assert property (@(posedge clk) disable iff (!rst_n) !(c_we && ld));
        // Stream and drain never want the same RAM.
        a_drain: assert property (@(posedge clk) disable iff (!rst_n) !(c_re && dr && c_rbank == dr_bank_o));
        /* verilator lint_on SYNCASYNCNET */
`endif
    end
    for (genvar g = 0; g < N / 4; g++) begin : g_exp
        logic [3:0][N_W-1:0] n;
        always_comb for (int i = 0; i < 4; i++) n[i] = y[4*g + i][N_W-1:0];
        attn_exp u_exp (
            .clk, .rst_n, .cfg_c, .cfg_k, .n_v(y_v[4*g +: 4] & y_att[4*g +: 4]), .n, .n_j0(y_j0[4*g]), .n_msk(y_msk[4*g]),
            .p(prob[4*g +: 4]), .d(rise[4*g +: 4]), .den(den[4*g +: 4]));
    end

    // ------------------------------------------------------------- words of the drain and sums on their way back
    logic [AW_W-1:0]          da;
    logic                     da_v, own_v;
    logic [Y_W-1:0]           own;
    logic [HOLD:1]            s_v;
    logic [HOLD:1][Y_W-1:0]   s;
    always_comb begin
        da    = '0;
        own   = '0;
        for (int r = 0; r < N; r++) begin
            da  |= d_w[r][0] | d_w[r][1];
            own |= y[r] & {Y_W{y_v[r] && !y_att[r]}};
        end
    end
    assign da_v        = |d_v;
    assign own_v       = |(y_v & ~y_att);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            da_v_o      <= 1'b0;
            g_v_o       <= 1'b0;
            s_v[HOLD:1] <= '0;
        end else begin
            da_v_o <= da_v || da_v_i;
            g_v_o  <= (hold == '0 ? own_v : s_v[1]) || gb_v;
            for (int k = 1; k <= HOLD; k++) s_v[k] <= hold == 3'(k) ? own_v : k != HOLD && s_v[k % HOLD + 1];
        end
    // Without a word there is zero on these buses, so they are clocked in every cycle.
    always_ff @(posedge clk) begin
        da_o  <= da | da_i;
        g_y_o <= (hold == '0 ? own : s[1]) | gb_y;
        for (int k = 1; k <= HOLD; k++) s[k] <= hold == 3'(k) ? own : k != HOLD ? s[k % HOLD + 1] : '0;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_one:   assert property (@(posedge clk) disable iff (!rst_n) $onehot0(y_v & ~y_att));
    a_sum:   assert property (@(posedge clk) disable iff (!rst_n) !((hold == '0 ? own_v : s_v[1]) && gb_v));
    a_word:  assert property (@(posedge clk) disable iff (!rst_n) !(da_v && da_v_i));
    /* verilator lint_on SYNCASYNCNET */
    // When a row takes its probabilities, those of exactly this block must be complete, and
    // the exponential unit must not have begun with the next block.
    for (genvar r = 0; r < N; r++) begin : chk
        logic [5:0] n_take, n_begun, n_done;
        logic       t1, take;                   // as in the row: two cycles after the beat came
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                {take, t1} <= '0;
                n_take     <= '0;
                n_begun    <= '0;
                n_done     <= '0;
            end else begin
                {take, t1} <= {t1, v[r] && b[r].vp && b[r].first};
                if (take) n_take <= n_take + 1'b1;
                if (g_exp[r/4].u_exp.e_v && g_exp[r/4].u_exp.e_r == 2'(r % 4)) n_begun <= n_begun + 1'b1;
                // the unit also works for rows that are not in use
                if (g_exp[r/4].u_exp.q_v[r%4] && !g_exp[r/4].u_exp.w_v[r%4] && n_begun != n_done) n_done <= n_done + 1'b1;
            end
        /* verilator lint_off SYNCASYNCNET */
        a_prob: assert property (@(posedge clk) disable iff (!rst_n) take |-> n_done == n_take + 1'b1 && n_begun == n_done);
        /* verilator lint_on SYNCASYNCNET */
    end
`endif
endmodule
`default_nettype wire
