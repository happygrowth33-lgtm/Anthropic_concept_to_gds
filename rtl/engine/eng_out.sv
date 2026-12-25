// eng_out: results of the down matrices -> BF16 -> store.
//
// A row of a group is 32 sums of 58 bits. They are rounded to BF16 (nearest, ties to even), eight per cycle,
// and written as one word of 512 bits to {row number of the token, group}. A word is written once and never read here.
// When all groups of a lot are written, its bit of ev_down is set for a cycle.
`default_nettype none
module eng_out import eng_pkg::*; (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  signed [5:0]   cfg_exp_d,      // sums count times 2**cfg_exp_d
    input  wire  [GD_W:0]       cfg_gd,         // groups of a down part on this channel
    // tokens of a lot and the row number of the first one; told with every part
    input  wire  [1:0]          lt_valid,
    input  wire  [1:0][Q_W-1:0] lt_q,
    input  wire  [1:0][ROW_W:0] lt_tok,
    input  wire  [1:0][ID_W:0]  lt_row,
    // rows of sums; stay until ready
    input  wire                 i_valid,
    output logic                i_ready,
    input  wire  [Q_W-1:0]      i_q,
    input  wire  [GD_W-1:0]     i_grp,
    input  wire  [ROW_W-1:0]    i_row,
    input  wire  [3:0][7:0][57:0] i_data,       // output 8 p + k of the group in [p][k]
    // store
    output logic                pw_valid,
    input  wire                 pw_ready,
    output logic [PS_W-1:0]     pw_addr,
    output logic [511:0]        pw_data,
    output logic [NQ-1:0]       ev_down
);
    typedef struct packed {
        logic                q_last;            // last row of the group
        logic [Q_W-1:0]      q;
        logic [PS_W-1:0]     addr;
    } side_t;
    logic [NQ-1:0][ROW_W:0] tok;
    logic [NQ-1:0][ID_W:0]  row;
    always_ff @(posedge clk)
        for (int k = 0; k < 2; k++) if (lt_valid[k]) begin
            tok[lt_q[k]] <= lt_tok[k];
            row[lt_q[k]] <= lt_row[k];
        end

    logic               room, take, go;
    logic [1:0]         n;                      // quarter of the row
    logic [3:1]         v;
    logic [3:1][1:0]    nn;
    side_t [3:1]        sd;
    logic [7:0][57:0]   a;
    logic signed [5:0]  exp;                    // a copy close by: the constant comes from far away
    logic [7:0][15:0]   y;
    logic [2:0][127:0]  held;
    assign take    = i_valid && n == '0 && room;
    assign go      = take || n != '0;
    assign i_ready = n == '1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n <= '0;
            v <= '0;
        end else begin
            if (go) n <= n + 1'b1;
            v <= {v[2:1], go};
        end
    always_ff @(posedge clk) begin
        nn    <= {nn[2:1], n};
        a     <= i_data[n];
        exp   <= cfg_exp_d;
        sd[1] <= '{q_last: {1'b0, i_row} + 1'b1 == tok[i_q], q: i_q, addr: {row[i_q] + (ID_W+1)'(i_row), i_grp}};
        sd[2] <= sd[1];
        sd[3] <= sd[2];
        if (v[3]) held <= {y, held[2:1]};
    end
    for (genvar k = 0; k < 8; k++) begin : lane
        vec_fix2f #(.IW(58), .FR(20), .MW(8)) u_r (.clk, .exp_i(exp), .a(a[k]), .y(y[k]));
    end

    side_t o_sd;
    vec_queue #(.W(512 + $bits(side_t)), .LG(2)) u_q (.clk, .rst_n, .room, .take, .put(v[3] && nn[3] == '1), .d({sd[3], y, held}),
                                                     .valid(pw_valid), .ready(pw_ready), .q({o_sd, pw_data}));
    assign pw_addr = o_sd.addr;

    logic [NQ-1:0][GD_W:0] grps;                // written completely
    logic                  full;
    assign full = grps[o_sd.q] + 1'b1 == cfg_gd;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            grps    <= '0;
            ev_down <= '0;
        end else begin
            ev_down <= '0;
            if (pw_valid && pw_ready && o_sd.q_last) begin
                grps[o_sd.q]    <= full ? '0 : grps[o_sd.q] + 1'b1;
                ev_down[o_sd.q] <= full;
            end
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) i_valid && !i_ready |=> i_valid && $stable({i_q, i_grp, i_row, i_data}));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
