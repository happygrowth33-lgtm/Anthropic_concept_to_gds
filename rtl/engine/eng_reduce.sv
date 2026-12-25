// eng_reduce: the sum over the experts of a token.
//
//   y = ((g0 * d0) + g1 * d1) + ...     d: down results from the store (BF16), g: gates (BF16)
//
// The terms come in the order of the token's choices, the last one marked. A product of two BF16 numbers fits
// into FP32 as it is, the sums are rounded to FP32 after every step (eng_fadd). So the result does not depend on
// the order in which the experts were done.
//
// One group after the other: its word of 32 numbers for every term, eight numbers per cycle. A
// number is back from the adder after four cycles, when the same place of the next term comes.
`default_nettype none
module eng_reduce import eng_pkg::*; #(
    parameter int BUF_LG = 5                    // words asked for or waiting; latency / 4 for full speed
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [GD_W:0]       cfg_gd,         // groups of a down part on this channel
    // terms
    input  wire                 rd_valid,
    output logic                rd_ready,
    input  rd_t                 rd,
    // store, words come back in order
    output logic                pr_valid,
    input  wire                 pr_ready,
    output logic [PS_W-1:0]     pr_addr,
    input  wire                 pd_valid,       // goes straight into the RAM of the buffer
    // buffer: RAM of 2**BUF_LG words
    output logic [BUF_LG-1:0]   b_waddr,
    output logic                b_re,
    output logic [BUF_LG-1:0]   b_raddr,
    input  wire  [3:0][7:0][15:0] b_data,
    // sums of this channel's outputs: number 8 o_index + k of its share
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [TOK_W-1:0]    o_token,
    output logic [GD_W+1:0]     o_index,
    output logic                o_last,
    output logic [7:0][31:0]    o_data
);
    // Two tokens: words of one are added while those of the next are asked for.
    logic [1:0]                     loaded, asked;
    logic [1:0][TOK_W-1:0]          token;
    logic [1:0][K_W-1:0]            top;        // last term
    logic [1:0][7:0][15:0]          gate;
    logic [1:0][7:0][ID_W:0]        row;
    logic                           lb, qb, db; // token being loaded, asked for, added
    logic [K_W-1:0]                 ln, qi, di; // term
    logic [GD_W-1:0]                qg, dg;     // group
    logic [1:0]                     n;          // quarter of a word
    logic                           q_go, q_end, d_go, d_end, w_v;
    logic [BUF_LG:0]                free;
    assign rd_ready = !loaded[lb];
    assign pr_valid = loaded[qb] && !asked[qb] && free != '0;
    assign pr_addr  = {row[qb][qi], qg};
    assign q_go     = pr_valid && pr_ready;
    assign q_end    = qi == top[qb] && (GD_W+1)'(qg) + 1'b1 == cfg_gd;
    eng_ramq #(.LG(BUF_LG)) u_buf (.clk, .rst_n, .take(q_go), .take_n((BUF_LG+1)'(1)), .free, .put(pd_valid), .waddr(b_waddr),
                                   .re(b_re), .raddr(b_raddr), .valid(w_v), .ready(d_go && n == '1));

    logic o_room, sum_end;
    assign sum_end = di == top[db];
    assign d_go    = w_v && (!sum_end || o_room);
    assign d_end   = d_go && n == '1 && sum_end && (GD_W+1)'(dg) + 1'b1 == cfg_gd;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {lb, qb, db}    <= '0;
            {ln, qi, di}    <= '0;
            {qg, dg}        <= '0;
            {loaded, asked} <= '0;
            n               <= '0;
        end else begin
            if (rd_valid && rd_ready) begin
                ln <= rd.last ? '0 : ln + 1'b1;
                if (rd.last) begin
                    loaded[lb] <= 1'b1;
                    lb         <= !lb;
                end
            end
            if (q_go) begin
                qi <= qi == top[qb] ? '0 : qi + 1'b1;
                if (qi == top[qb]) qg <= q_end ? '0 : qg + 1'b1;
                if (q_end) begin
                    asked[qb] <= 1'b1;
                    qb        <= !qb;
                end
            end
            if (d_go) n <= n + 1'b1;
            if (d_go && n == '1) begin
                di <= sum_end ? '0 : di + 1'b1;
                if (sum_end) dg <= d_end ? '0 : dg + 1'b1;
            end
            if (d_end) begin
                loaded[db] <= 1'b0;
                asked[db]  <= 1'b0;
                db         <= !db;
            end
        end
    always_ff @(posedge clk)
        if (rd_valid && rd_ready) begin
            token[lb]    <= rd.token;
            top[lb]      <= ln;
            gate[lb][ln] <= rd.gate;
            row[lb][ln]  <= rd.row;
        end

    // ------------------------------------------------- 1: numbers  2: product  3: as FP32  then the adder, 4 cycles  7: a sum is out
    typedef struct packed {
        logic                first, last;       // term
        logic [1:0]          n;
        logic                end_;
        logic [TOK_W-1:0]    token;
        logic [GD_W-1:0]     grp;
    } side_t;
    logic [7:1]         v;
    side_t [7:1]        sd;
    logic [15:0]        g1;
    logic [7:0][15:0]   x1;
    logic [7:0][31:0]   y;
    logic [3:0][7:0][31:0] acc;                 // sums so far
    // The sum a term is added to stands in a register in front of the adder. It is chosen a cycle earlier, when the sum of
    // the term before may just be leaving the adder: then it is taken from there (the same place is always four terms apart).
    logic [7:0][31:0]   a3;
    logic               fresh;                  // the number in cycle 6 belongs to the same place as the one in cycle 2
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= {v[6:1], d_go};
    always_ff @(posedge clk) begin
        sd[1] <= '{first: di == '0, last: sum_end, n: n, end_: (GD_W+1)'(dg) + 1'b1 == cfg_gd && n == '1, token: token[db], grp: dg};
        for (int i = 2; i <= 7; i++) sd[i] <= sd[i-1];
        g1 <= gate[db][di];
        x1 <= b_data[n];
        if (v[6]) acc[sd[6].n] <= y;
        fresh <= v[5] && sd[5].n == sd[1].n;
        a3    <= sd[2].first ? '0 : fresh ? y : acc[sd[2].n];
    end
    for (genvar k = 0; k < 8; k++) begin : lane
        logic        s2, z2;
        logic [9:0]  e2, e3;                    // two's complement
        logic [15:0] m2;
        logic [31:0] p3;
        assign e3 = e2 + 10'(m2[15]);
        always_ff @(posedge clk) begin
            s2 <= g1[15] ^ x1[k][15];
            z2 <= g1[14:7] == '0 || x1[k][14:7] == '0;
            e2 <= 10'(g1[14:7]) + 10'(x1[k][14:7]) - 10'd127;
            m2 <= 16'({1'b1, g1[6:0]}) * 16'({1'b1, x1[k][6:0]});
            p3 <= z2 || e3[9] || e3 == '0 ? '0 : e3 >= 10'd255 ? {s2, 8'hFE, 23'h7FFFFF} : {s2, e3[7:0], m2[15] ? {m2[14:0], 8'd0} : {m2[13:0], 9'd0}};
        end
        eng_fadd u_add (.clk, .a(a3[k]), .b(p3), .y(y[k]));
    end
    vec_queue #(.W(256 + TOK_W + GD_W + 3), .LG(3)) u_q (.clk, .rst_n, .room(o_room), .take(d_go && sum_end), .put(v[7] && sd[7].last),
        .d({sd[7].end_, sd[7].token, sd[7].grp, sd[7].n, acc[sd[7].n]}), .valid(o_valid), .ready(o_ready), .q({o_last, o_token, o_index, o_data}));
endmodule
`default_nettype wire
