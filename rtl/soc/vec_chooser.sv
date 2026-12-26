// vec_chooser: router_top4 for one token at a time: scores (BF16) and biases (32 bits, 22 fraction bits) from the RAM of a cluster, the four choices back into it.
//
// The unit always looks at EXPERTS experts. If the model has fewer, the others get the smallest score and the smallest bias there is, so they never win.
// It wants the biases of a beat eight cycles after the scores: they are read together and go through eight registers.
// Result: four words of 32 bits, the best first, {gate 0+16, expert 16+11, slot 27+5} as in the lower half of a choice.
`default_nettype none
module vec_chooser
    import vec_pkg::*;
#(
    parameter int EXPERTS = 384
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // command: {result 48+11, experts less one 32+11, bias 16+11, scores 0+11}, places in units of 64 bytes
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [63:0]         c_d,
    output logic [1:0]          open,
    output logic                e_route,
    // RAM: data one cycle after a grant
    output logic                r_req,
    input  wire                 r_gnt,
    output logic [RAM_LG-1:0]   r_addr,
    input  wire  [2047:0]       r_data,
    output logic                w_req,
    input  wire                 w_gnt,
    output logic [14:0]         w_addr,         // word of 32 bits
    output logic [31:0]         w_data
);
    localparam int E_W = $clog2(EXPERTS);
    localparam int LAST = EXPERTS / 8 - 1;
    typedef struct packed {
        logic [10:0] res, n1, bias, sc;
    } cmd_t;
    // ------------------------------------------------------------ commands: one works, one waits; the places of the results in their order
    cmd_t                   ci, c0, c1;
    logic                   v0, v1, take, bad, fed;     // fed: all scores of c0 are in the unit
    logic [1:0][10:0]       rs;
    logic                   rs_w, rs_r;
    logic                   l_v, l_r, res_end, r_v;
    assign ci      = '{res: c_d[58:48], n1: c_d[42:32], bias: c_d[26:16], sc: c_d[10:0]};
    assign bad     = 12'(ci.n1) >= 12'(EXPERTS) || 13'(ci.sc) + 13'(ci.n1[10:5]) > 13'd2047 || 13'(ci.bias) + 13'(ci.n1[10:4]) > 13'd2047 || c_d[59 +: 5] != '0 || c_d[43 +: 5] != '0
                     || c_d[27 +: 5] != '0 || c_d[11 +: 5] != '0;
    assign c_ready = !open[1] && !v1;
    assign take    = c_valid && c_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            open    <= '0;
            v0      <= 1'b0;
            v1      <= 1'b0;
            rs_w    <= 1'b0;
            rs_r    <= 1'b0;
            e_route <= 1'b0;
        end else begin
            e_route <= take && bad;
            open    <= open + 2'(take && !bad) - 2'(res_end);
            if (take && !bad) rs_w <= !rs_w;
            if (res_end)      rs_r <= !rs_r;
            if (!v0 || fed) begin
                v0 <= v1 || (take && !bad);
                v1 <= 1'b0;
            end else if (take && !bad) v1 <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (!v0 || fed) c0 <= v1 ? c1 : ci;
        if (take)       c1 <= ci;
        if (take && !bad) rs[rs_w] <= ci.res;
    end

    // ------------------------------------------------------------ lines of 128 scores and 64 biases, one each
    logic                   s_ok, b_ok, s_gq, b_gq, s_ask, b_ask;
    logic [2047:0]          s_l, b_l;
    logic [7:0]             beat;                       // of the token
    logic [8:0]             s_n;                        // place of the beat: units of 16 bytes from the start of the first line
    logic [9:0]             b_n;                        // and units of 32 bytes
    logic                   real_b;                     // the model has experts in this beat
    logic [7:0]             pad;                        // lanes without an expert
    logic [7:0][15:0]       sc;
    logic [7:0][23:0]       bi;
    assign s_n    = 9'(c0.sc[1:0]) * 9'd4 + 9'(beat);
    assign b_n    = 10'(c0.bias[1:0]) * 10'd2 + 10'(beat);
    assign real_b = beat <= c0.n1[10:3];
    assign s_ask  = v0 && real_b && !s_ok && !s_gq;
    assign b_ask  = v0 && real_b && !b_ok && !b_gq && !s_ask;
    assign r_req  = s_ask || b_ask;
    assign r_addr = s_ask ? c0.sc[10:2] + 9'(s_n[8:4]) : c0.bias[10:2] + 9'(b_n[9:3]);
    assign l_v    = v0 && ((s_ok && b_ok) || !real_b);
    assign fed    = l_v && l_r && beat == 8'(LAST);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {s_ok, b_ok, s_gq, b_gq} <= '0;
            beat <= '0;
        end else begin
            s_gq <= r_gnt && s_ask;
            b_gq <= r_gnt && b_ask;
            if (s_gq) s_ok <= 1'b1;
            if (b_gq) b_ok <= 1'b1;
            if (l_v && l_r) begin
                beat <= beat == 8'(LAST) ? '0 : beat + 1'b1;
                if (s_n[3:0] == '1 || beat == 8'(LAST)) s_ok <= 1'b0;
                if (b_n[2:0] == '1 || beat == 8'(LAST)) b_ok <= 1'b0;
            end
        end
    always_ff @(posedge clk) begin
        if (s_gq) s_l <= r_data;
        if (b_gq) b_l <= r_data;
    end
    always_comb
        for (int i = 0; i < 8; i++) begin
            pad[i] = !real_b || (beat == c0.n1[10:3] && 3'(i) > c0.n1[2:0]);
            sc[i]  = pad[i] ? 16'hC700 : s_l[{s_n[3:0], 3'(i), 4'd0} +: 16];            // -32,768: s is zero
            bi[i]  = pad[i] ? 24'h800000 : b_l[{b_n[2:0], 3'(i), 5'd0} +: 24];          // -2
        end

    // ------------------------------------------------------------ the unit
    logic [8:1][7:0][23:0]  bq;
    logic [7:0][51:0]       ld;
    logic [E_W-1:0]         r_e;
    logic [15:0]            r_gate;
    logic [1:0]             r_slot;
    always_comb for (int i = 0; i < 8; i++) ld[i] = 52'(sc[i]);
    always_ff @(posedge clk) bq <= {bq[7:1], bi};
    router_top4 #(.EXPERTS(EXPERTS), .TOK_W(1), .Q_LG(4)) u_top (.clk, .rst_n, .cfg_exp_i(6'sd0), .cfg_bf16(1'b1), .l_valid(l_v), .l_ready(l_r), .l_data(ld), .l_last(1'b1),
        .b_re(), .b_raddr(), .b_rdata(bq[8]), .r_valid(r_v), .r_ready(w_gnt), .r_token(), .r_slot, .r_expert(r_e), .r_gate, .r_last());
    assign w_req   = r_v;
    assign w_addr  = {rs[rs_r], 2'b00, r_slot};
    assign w_data  = {3'd0, r_slot, 11'(r_e), r_gate};
    assign res_end = r_v && w_gnt && r_slot == 2'd3;
endmodule
`default_nettype wire
