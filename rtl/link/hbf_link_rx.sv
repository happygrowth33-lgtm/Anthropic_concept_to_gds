// hbf_link_rx: takes flits apart. Read and write requests go to hbf_link_rxq, write
// data to hbf_link_rxw, credits and activation messages to hbf_link_ctl.
//
// A flit counts only if the adapter does not cancel it in the cycle after it came, so
// it rests in a register for that cycle and is taken apart meanwhile. Only what the other
// end of an HBF link can send is understood: beats of 64 bytes without strobes, no
// read data and no write responses. Anything else is reported (bad).
`default_nettype none
module hbf_link_rx #(
    parameter int RX_AR = 44,                   // requests buffered per port
    parameter int RX_AW = 44,
    parameter int RX_W  = 168,                  // write data, granules, 14 per beat
    parameter int RD_MO = 64                    // reads in service at a port
) (
    input  wire                 clk,
    input  wire                 rst_n,

    input  wire                 pl_valid,
    input  wire  [2047:0]       pl_data,
    input  wire                 pl_flit_cancel, // the flit of the cycle before is broken
    input  wire                 flush,          // so is everything now
    input  wire                 open,           // the other end is one we understand: requests may leave

    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][13:0]    ar_id,
    output logic [3:0][35:0]    ar_addr,
    output logic [3:0][7:0]     ar_len,
    output logic [3:0][8:0]     ar_user,
    output logic [3:0]          aw_valid,
    input  wire  [3:0]          aw_ready,
    output logic [3:0][13:0]    aw_id,
    output logic [3:0][35:0]    aw_addr,
    output logic [3:0][7:0]     aw_len,
    output logic [3:0][8:0]     aw_user,
    output logic [3:0]          w_valid,
    input  wire  [3:0]          w_ready,
    output logic [3:0][511:0]   w_data,
    output logic [3:0]          w_last,
    input  wire  [3:0]          r_done,         // a read, a write has been answered
    input  wire  [3:0]          b_done,

    // hbf_link_ctl
    output logic [3:0]          ar_free,        // places that are free again
    output logic [3:0]          aw_free,
    output logic [3:0]          w_free,
    output logic                idle,           // every request has been answered
    output logic                pending,        // something waits here
    output logic                bad,            // a message that does not belong here
    output logic                mc_valid,       // credits from the header of a flit, as codes
    output logic [1:0]          mc_port,
    output logic [2:0]          mc_r,
    output logic [1:0]          mc_b,
    output logic                grant_valid,    // a CrdtGrant
    output logic [3:0][2:0]     grant_r,
    output logic [3:0][1:0]     grant_b,
    output logic                act_valid,      // an activation message
    output logic [3:0]          act_op,
    output logic                act_prop,
    output logic [3:0][25:0]    act_profile
);
    localparam int G = 48;                      // granules of a flit
    localparam int M = 14;                      // of a beat of write data
    localparam logic [3:0] MISC = 4'd0, WR_REQ = 4'd1, RD_REQ = 4'd2, WRF_DATA = 4'd6;      // types of messages
    localparam logic [2:0] ACTIVATION = 3'b010, CRDT_GRANT = 3'b100;                        // of the type MISC

    logic                 fv, commit;
    logic [2047:0]        f;
    logic [G-1:0][39:0]   g;                    // byte 0 in the low bits
    logic [G-1:0]         s_q, s_w, s_c, odd;   // here starts a request, a beat of write data, a CrdtGrant, something unknown
    logic                 s_a;                  // an activation message: it travels alone, at granule 0
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) fv <= 1'b0;
        else        fv <= pl_valid;
    always_ff @(posedge clk) if (pl_valid) begin
        f <= pl_data;
        for (int i = 0; i < G; i++) begin       // the types are looked at on the way into the register: there is time for it
            automatic logic [7:0] b = pl_data[8 * (2 + 64 * (i / 12) + 5 * (i % 12)) +: 8];
            automatic logic [2:0] k = {b[7:4] == WR_REQ || b[7:4] == RD_REQ, b[7:4] == WRF_DATA && b[1:0] == 2'b01, b[7:4] == MISC && b[3:1] == CRDT_GRANT};
            automatic logic       a = i == 0 && b[7:4] == MISC && b[3:1] == ACTIVATION;
            automatic logic       m = pl_data[1024 * (i / 24) + (i % 24 < 12 ? 500 : 504) + i % 24];
            {s_q[i], s_w[i], s_c[i]} <= k & {3{m}};
            odd[i]                   <= m && k == '0 && !a;
            if (i == 0) s_a          <= m && a;
        end
    end
    assign commit = fv && !pl_flit_cancel && !flush && f[7:6] == 2'b11;     // 0: an empty flit
    always_comb for (int i = 0; i < G; i++) g[i] = f[8 * (2 + 64 * (i / 12) + 5 * (i % 12)) +: 40];

    // --------------------------------------------------------- write data
    logic [3:0]      run;                       // granules at the start of this flit that belong to a beat of the last one
    logic [3:0]      n_run;
    logic [G-1:0]    in_w;
    logic [15:0]     lane_we, lane_two;
    logic [3:0]      at_v;
    logic [3:0][3:0] at;
    logic            w_pend;
    always_comb begin
        in_w = '0;
        at_v = '0;
        at   = '0;
        n_run = '0;
        for (int i = 0; i < G; i++) begin
            for (int m = 0; m < M && m <= i; m++) in_w[i] |= s_w[i - m];
            if (i < M - 1) in_w[i] |= 4'(i) < run;
            at_v[i / M] |= s_w[i];
            at[i / M]   |= {4{s_w[i]}} & 4'(i % M);
            if (i > G - M) n_run |= {4{s_w[i]}} & 4'(i - (G - M));
        end
        for (int l = 0; l < 16; l++) begin
            lane_we[l]  = |in_w[3*l +: 3];
            lane_two[l] = (s_w[3*l+1] && in_w[3*l]) || (s_w[3*l+2] && (in_w[3*l] || in_w[3*l+1]));
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)      run <= '0;
        else if (commit) run <= n_run;

    hbf_link_rxw #(.BEATS(RX_W / M)) u_w (
        .clk, .rst_n, .gran(g), .lane_we, .lane_two, .at_v, .at, .commit,
        .aw_new, .aw_len, .aw_stop, .w_valid, .w_ready, .w_data, .w_last, .w_free, .pending(w_pend));

    // --------------------------------------------------------- requests: three granules, 15 bytes
    logic [1:0]        k_s;                     // starts in the last two granules of the last flit
    logic [1:0][39:0]  k_g;
    logic [G+1:0]      qs;                      // with these two in front
    logic [G+1:0][39:0] qg;
    logic [15:0]       lv, q_valid;
    logic [15:0][69:0] ld, q_data;
    logic [15:0][3:0]  lb, q_before;
    logic [4:0]        ln, q_count;
    logic [3:0]        aw_new, aw_stop;
    logic              q_pend;
    assign qs = {s_q, k_s};
    assign qg = {g, k_g};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)      k_s <= '0;
        else if (commit) k_s <= s_q[G-1 -: 2];
    always_ff @(posedge clk) if (commit) k_g <= g[G-1 -: 2];

    // {write, port, id, addr, len, user}; the upper bits of the ID and the user bits travel in the 16 free bits
    function automatic logic [69:0] request(input logic [14:0][7:0] b);
        return {b[0][7:4] == WR_REQ, b[0][3:2], b[1][4:1], b[3], b[4][7:6],
                b[10][3:0], b[11], b[12], b[13], b[14], b[5], b[1][0], b[2]};
    endfunction
    always_comb
        for (int l = 0; l < 16; l++) begin
            automatic logic [119:0] m = '0;
            for (int i = 0; i < 3; i++) m |= {120{qs[3*l + i]}} & qg[3*l + i +: 3];
            lv[l] = |qs[3*l +: 3];
            ld[l] = request(m);
        end
    // requests in lower lanes: in the lower fours, and in the own four
    logic [3:0][2:0]  four;
    logic [3:0][3:0]  base;
    logic [3:0]       low, high;
    function automatic logic [2:0] ones(input logic [3:0] x);
        return 3'(48'o4332322132212110 >> (6'd3 * x));     // a table: quicker than adders of single bits
    endfunction
    always_comb begin
        for (int q = 0; q < 4; q++) four[q] = ones(lv[4*q +: 4]);
        low  = 4'(four[0]) + 4'(four[1]);
        high = 4'(four[2]) + 4'(four[3]);
        base = {low + 4'(four[2]), low, 4'(four[0]), 4'd0};
        ln   = 5'(low) + 5'(high);
        for (int l = 0; l < 16; l++) lb[l] = base[l / 4] + 4'(ones(lv[4 * (l / 4) +: 4] & 4'((1 << (l % 4)) - 1)));
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            q_valid <= '0;
            q_count <= '0;
        end else begin
            q_valid <= commit ? lv : '0;
            q_count <= commit ? ln : '0;
        end
    always_ff @(posedge clk) if (fv) begin
        q_before <= lb;
        for (int l = 0; l < 16; l++) if (lv[l]) q_data[l] <= ld[l];
    end

    hbf_link_rxq #(.RX_AR(RX_AR), .RX_AW(RX_AW), .RD_MO(RD_MO)) u_q (
        .clk, .rst_n, .open, .i_valid(q_valid), .i_data(q_data), .i_before(q_before), .i_count(q_count),
        .ar_valid, .ar_ready, .ar, .ar_free, .aw_valid, .aw_ready, .aw, .aw_free, .aw_new, .aw_stop,
        .r_done, .b_done, .idle, .pending(q_pend));
    logic [3:0][66:0] ar, aw;
    for (genvar p = 0; p < 4; p++) begin : port
        assign {ar_id[p], ar_addr[p], ar_len[p], ar_user[p]} = ar[p];
        assign {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} = aw[p];
    end

    // --------------------------------------------------------- credits, activation
    // CrdtGrant: 7 bits, then 3 bits for each of 16 credits (write and read requests, write and read data) and
    // 2 bits for each of 4 (write responses), port 0 first, upper bit first; ours are in its second granule
    logic              late;                    // it began in the last granule of the last flit
    logic [19:0]       codes;
    logic [2:0]        wrong;                   // unknown message; more than one CrdtGrant
    always_comb begin
        codes = {20{late}} & grant(g[0]);
        for (int i = 0; i < G - 1; i++) codes |= {20{s_c[i]}} & grant(g[i+1]);
    end
    function automatic logic [19:0] grant(input logic [39:0] x);
        return {x[4:0], x[15:8], x[23:17]};
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {mc_valid, grant_valid, act_valid, late, bad, wrong} <= '0;
        end else begin
            mc_valid    <= commit;
            grant_valid <= commit && (late || |s_c[G-2:0]);
            act_valid   <= commit && s_a;
            if (commit) late <= s_c[G-1];
            wrong <= {3{commit}} & {|odd, |s_c && late, (s_c & (s_c - 1'b1)) != '0};
            if (|wrong) bad <= 1'b1;
        end
    always_ff @(posedge clk) if (fv) begin
        {mc_b, mc_r}  <= {f[1036 +: 2], f[1033 +: 3]};
        mc_port       <= f[1038 +: 2];
        for (int p = 0; p < 4; p++) begin
            grant_r[p] <= codes[17 - 3*p +: 3];
            grant_b[p] <= codes[6 - 2*p +: 2];
        end
        act_op   <= {g[0][0], g[0][15:13]};
        act_prop <= g[0][12];
        for (int i = 0; i < 4; i++) act_profile[i] <= profile(g[i]);
    end
    function automatic logic [25:0] profile(input logic [39:0] x);
        return {x[9:8], x[23:16], x[31:24], x[39:32]};
    endfunction
    // The own activation starts only while nothing waits here. Flits do not count, only messages: the other end sends an empty flit in every
    // cycle until it is ENABLED, and if the first one comes before our FDI is Active, we would never start and it would never be ENABLED
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pending <= 1'b0;
        else        pending <= late || w_pend || q_pend || |run || |k_s;
`ifndef SYNTHESIS
    logic taken;                                // a message has come since the reset
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) taken <= 1'b0;
        else        taken <= taken || (commit && |{s_q, s_w, s_c});
    a_start: assert property (@(posedge clk) disable iff (!rst_n) pending |-> taken);
`endif
endmodule
`default_nettype wire
