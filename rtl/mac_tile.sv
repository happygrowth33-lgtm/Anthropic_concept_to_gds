// mac_tile: the matrix unit behind one HBF channel.
//
// Four lanes x ROWS rows x 64 INT8 MACs. All four lanes advance together, so
// one activation read per row serves the whole tile. Row t works t cycles after
// row 0; results leave one row per cycle, which needs groups of at least ROWS
// blocks (inputs >= 16*ROWS).
`default_nettype none
module mac_tile #(
    parameter int ROWS  = 64,
    parameter int XA_W  = 10,                   // activation words of 16 bytes per row
    parameter int ACC_W = 28
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // job configuration, stable while weights flow
    input  wire                 cfg_int4,
    input  wire  [9:0]          cfg_din_blk,    // inputs / 16
    input  wire  [3:0]          cfg_unit_grps,  // output groups per replay unit
    input  wire  [7:0]          cfg_replay,     // passes, one token batch each
    input  wire  [6:0]          cfg_tok,        // tokens per pass, 1..ROWS
    // activations
    input  wire                 x_we,
    input  wire  [$clog2(ROWS)-1:0] x_row,
    input  wire  [XA_W-1:0]     x_addr,
    input  wire  [127:0]        x_data,
    // weights: 4 lanes x 64 bytes
    input  wire                 w_valid,
    input  wire  [3:0][511:0]   w_data,
    // results: 4 lanes x (4 INT8-weight or 8 INT4-weight outputs)
    output logic                y_valid,
    output logic [3:0][7:0][31:0] y_data
);
    // ---------------------------------------------------------------- sequencer
    logic [9:0]      blk;
    logic [3:0]      grp;
    logic [7:0]      pass;
    logic [XA_W-1:0] xa, x_base;
    logic            blk_end, grp_end, pass_end;
    assign blk_end  = blk  == cfg_din_blk - 1'b1;
    assign grp_end  = grp  == cfg_unit_grps - 1'b1;
    assign pass_end = pass == cfg_replay - 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            blk    <= '0;
            grp    <= '0;
            pass   <= '0;
            xa     <= '0;
            x_base <= '0;
        end else if (w_valid) begin
            blk <= blk_end ? '0 : blk + 1'b1;
            xa  <= xa + 1'b1;
            if (blk_end) begin
                grp <= grp_end ? '0 : grp + 1'b1;
                if (!grp_end) xa <= x_base;             // same tokens, next outputs
                else begin                              // next token batch, or wrap
                    pass   <= pass_end ? '0 : pass + 1'b1;
                    x_base <= pass_end ? '0 : xa + 1'b1;
                    xa     <= pass_end ? '0 : xa + 1'b1;
                end
            end
        end

    // --------------------------------------------------------------------- rows
    // The address runs one cycle ahead of the weights: the RAM output and the
    // weights reach a row together and are registered there.
    logic [ROWS-1:0]           ev;                      // early valid at row t
    logic [ROWS-1:0][XA_W-1:0] ea;                      // activation address at row t
    logic [ROWS-1:0][6:0]      et;
    logic [ROWS-1:1]           ev_q;
    logic [ROWS-1:1][XA_W-1:0] ea_q;
    logic [ROWS-1:1][6:0]      et_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ev_q <= '0;
        else for (int t = 1; t < ROWS; t++) ev_q[t] <= ev[t-1] && et[t-1] > 7'd1;
    always_ff @(posedge clk)
        for (int t = 1; t < ROWS; t++)
            if (ev[t-1]) begin
                ea_q[t] <= ea[t-1];
                et_q[t] <= et[t-1] - 1'b1;
            end
    assign ev = {ev_q, w_valid};
    assign ea = {ea_q, xa};
    assign et = {et_q, cfg_tok};

    logic [ROWS:0]             cv;                      // valid into row t
    logic [ROWS-1:0][3:0][3:0][ACC_W-1:0] yh, yl;
    logic [ROWS-1:0]           yv;

    logic [ROWS:0][3:0][511:0] cw;
    logic [ROWS:0]             cf, cl, c4;
    logic [ROWS:0][6:0]        ct;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cv[0] <= 1'b0;
        else        cv[0] <= w_valid;
    always_ff @(posedge clk)
        if (w_valid) begin
            cw[0] <= w_data;
            cf[0] <= blk == '0;
            cl[0] <= blk_end;
            c4[0] <= cfg_int4;
            ct[0] <= cfg_tok;
        end

    for (genvar t = 0; t < ROWS; t++) begin : row
        logic [127:0] x;
        ram_1r1w #(.AW(XA_W), .DW(128)) u_x (
            .clk, .we(x_we && x_row == ($clog2(ROWS))'(t)), .waddr(x_addr), .wdata(x_data),
            .re(ev[t]), .raddr(ea[t]), .rdata(x));
        for (genvar p = 0; p < 4; p++) begin : lane
            logic v, f, l, m, yvp;
            logic [6:0] k;
            pe_row #(.ACC_W(ACC_W)) u_pe (
                .clk, .rst_n,
                .v_i(cv[t]), .first_i(cf[t]), .last_i(cl[t]), .int4_i(c4[t]), .tok_i(ct[t]), .w_i(cw[t][p]),
                .v_o(v), .first_o(f), .last_o(l), .int4_o(m), .tok_o(k), .w_o(cw[t+1][p]),
                .x_i(x), .y_v(yvp), .y_hi(yh[t][p]), .y_lo(yl[t][p]));
            if (p == 0) begin : g_ctl
                assign cv[t+1] = v;
                assign cf[t+1] = f;
                assign cl[t+1] = l;
                assign c4[t+1] = m;
                assign ct[t+1] = k;
                assign yv[t]   = yvp;
            end
        end
    end

    // ------------------------------------------------- collect: one row per cycle
    localparam int NG = (ROWS + 7) / 8;
    logic [NG-1:0]                     g_v;
    logic [NG-1:0][3:0][3:0][ACC_W-1:0] g_h, g_l;
    logic                              t_v;
    logic [3:0][3:0][ACC_W-1:0]        t_h, t_l;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            g_v     <= '0;
            t_v     <= 1'b0;
            y_valid <= 1'b0;
        end else begin
            for (int g = 0; g < NG; g++) begin
                automatic logic any = 1'b0;
                for (int i = g*8; i < g*8+8 && i < ROWS; i++) any |= yv[i];
                g_v[g] <= any;
            end
            t_v     <= |g_v;
            y_valid <= t_v;
        end
    always_ff @(posedge clk) begin
        for (int g = 0; g < NG; g++) begin
            automatic logic [3:0][3:0][ACC_W-1:0] h = '0, l = '0;
            for (int i = g*8; i < g*8+8 && i < ROWS; i++) begin
                h |= yh[i] & {16*ACC_W{yv[i]}};
                l |= yl[i] & {16*ACC_W{yv[i]}};
            end
            g_h[g] <= h;
            g_l[g] <= l;
        end
        begin
            automatic logic [3:0][3:0][ACC_W-1:0] h = '0, l = '0;
            for (int g = 0; g < NG; g++) begin
                h |= g_h[g] & {16*ACC_W{g_v[g]}};
                l |= g_l[g] & {16*ACC_W{g_v[g]}};
            end
            t_h <= h;
            t_l <= l;
        end
        for (int p = 0; p < 4; p++)
            for (int o = 0; o < 4; o++) begin
                automatic logic signed [31:0] h = 32'($signed(t_h[p][o])), l = 32'($signed(t_l[p][o]));
                y_data[p][o]   <= cfg_int4 ? l : (h <<< 4) + l;
                y_data[p][o+4] <= cfg_int4 ? h : '0;
            end
    end
`ifndef SYNTHESIS
    // Two rows must never finish in the same cycle.
    /* verilator lint_off SYNCASYNCNET */
    a_one_row: assert property (@(posedge clk) disable iff (!rst_n) $onehot0(yv));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
