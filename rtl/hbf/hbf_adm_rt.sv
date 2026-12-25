// hbf_adm_rt: the end in hbf_route of the serial link to hbf_csr. Everything that is not a flash command (ADMIN commands,
// registers) passes here: rare, short, and the two blocks stand 0.5 mm apart, so 97 wires in place of 4,888.
//
//   dn, to hbf_csr    kind 0 AR, 1 AW: 3 words with {user, len, addr, id}, lowest first     kind 2 W: 16 words, one beat
//   up, to the ports  kind 0 R: a word {user, last, resp, id}, then 16 words of data        kind 1 B: one word {user, resp, id}
// The words of a message follow each other without a gap, and none has to wait on its way: a message is sent only when its place on
// the other side is free. There is a place per port and kind, so a port that takes no answers holds up nobody else:
//   m_ar_free, m_aw_free, m_r_free, m_b_free    pulses, the place can be used again; after a reset all are free
//   m_w_new    pulse: a beat of write data for a command that hbf_csr has got stands in the FIFO of the port
//   m_w_go     pulse: send it. It leaves the FIFO with its last word
// Any number of registers may stand in the wires, the same number in all of one direction (flushing and ad_wait among them:
// hbf_csr has to know of a flush before data come that were made up for it).
//
// The ports stand along 0.6 mm: a counter beside every source brings its words, nothing goes both ways within a cycle.
`default_nettype none
module hbf_adm_rt
    import hbf_pkg::*;
#(
    parameter int C_W = ID_W + ADDR_W + 8 + USER_W,     // a command
    parameter int R_W = ID_W + 3 + 1 + USER_W,          // the first word of a beat of read data
    parameter int B_W = ID_W + 3 + USER_W
) (
    input  wire                     clk,
    input  wire                     rst_n,
    // hbf_route, one place per port; valid stands until ready
    input  wire  [3:0]              ar_valid,
    output logic [3:0]              ar_ready,
    input  wire  [3:0][C_W-1:0]     ar,
    input  wire  [3:0]              aw_valid,
    output logic [3:0]              aw_ready,
    input  wire  [3:0][C_W-1:0]     aw,
    input  wire  [3:0]              w_valid,
    output logic [3:0]              w_ready,
    input  wire  [3:0][511:0]       w_data,
    output logic [3:0]              r_valid,
    input  wire  [3:0]              r_ready,
    output logic [3:0][R_W-1:0]     r_head,
    output logic [3:0][511:0]       r_data,
    output logic [3:0]              b_valid,
    input  wire  [3:0]              b_ready,
    output logic [3:0][B_W-1:0]     b,
    // link
    output logic                    m_dn_v,
    output logic [1:0]              m_dn_kind,
    output logic [1:0]              m_dn_port,
    output logic [31:0]             m_dn_d,
    output logic [3:0]              m_w_new,
    output logic [3:0]              m_r_free,
    output logic [3:0]              m_b_free,
    input  wire                     m_up_v,
    input  wire                     m_up_kind,
    input  wire  [1:0]              m_up_port,
    input  wire  [31:0]             m_up_d,
    input  wire  [3:0]              m_ar_free,
    input  wire  [3:0]              m_aw_free,
    input  wire  [3:0]              m_w_go
);
    // ------------------------------------------------------------ to hbf_csr: kind, port
    logic [2:0][3:0]        some, ok, want, go, last;
    logic [2:0][3:0][31:0]  word;               // of the source that sends
    logic [3:0]             w_new, n;
    logic                   busy, act;
    logic [1:0]             kind, port, kind_n, port_n, kind_a, port_a;
    // `some` may be one message old: `ok` is 0 by then, until hbf_csr has dealt with that message
    assign want = some & ok;
    assign {w_ready, aw_ready, ar_ready} = last;
    always_comb begin                           // the order does not matter: nobody can send twice without an answer
        {kind_n, port_n} = '0;
        for (int k = 0; k < 3; k++)
            for (int p = 0; p < 4; p++) if (want[k][p]) {kind_n, port_n} = {2'(k), 2'(p)};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            some    <= '0;
            ok      <= {4'h0, 4'hF, 4'hF};
            go      <= '0;
            busy    <= 1'b0;
            act     <= 1'b0;
            m_dn_v  <= 1'b0;
            m_w_new <= '0;
        end else begin
            some    <= {w_valid, aw_valid, ar_valid};
            ok      <= ok | {m_w_go, m_aw_free, m_ar_free};
            go      <= '0;
            if (!busy && want != '0) begin
                go[kind_n][port_n] <= 1'b1;
                ok[kind_n][port_n] <= 1'b0;
                busy               <= 1'b1;
            end else if (n == (kind == 2'd2 ? 4'd15 : 4'd2)) busy <= 1'b0;
            act     <= busy;                    // in the next cycle the first word is here
            m_dn_v  <= act;
            m_w_new <= w_new;
        end
    always_ff @(posedge clk) begin
        if (!busy) {kind, port} <= {kind_n, port_n};
        n                      <= busy ? n + 1'b1 : '0;
        {kind_a, port_a}       <= {kind, port};
        {m_dn_kind, m_dn_port} <= {kind_a, port_a};
        m_dn_d                 <= word[kind_a][port_a];
    end
    for (genvar p = 0; p < 4; p++) begin : from
        logic [2:0]         run;
        logic [1:0][1:0]    c;
        logic [3:0]         cw;
        logic               told;               // hbf_csr knows of the beat at the head
        assign word[0][p] = 32'(96'(ar[p]) >> {c[0], 5'd0});
        assign word[1][p] = 32'(96'(aw[p]) >> {c[1], 5'd0});
        assign word[2][p] = w_data[p][{cw, 5'd0} +: 32];
        assign last[0][p] = run[0] && c[0] == 2'd2;
        assign last[1][p] = run[1] && c[1] == 2'd2;
        assign last[2][p] = run[2] && cw == '1;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                run      <= '0;
                told     <= 1'b0;
                w_new[p] <= 1'b0;
            end else begin
                run      <= {go[2][p], go[1][p], go[0][p]} | (run & ~{last[2][p], last[1][p], last[0][p]});
                told     <= (told || w_valid[p]) && !w_ready[p];
                w_new[p] <= w_valid[p] && !told;
            end
        always_ff @(posedge clk) begin
            for (int k = 0; k < 2; k++) c[k] <= run[k] ? c[k] + 1'b1 : '0;
            cw <= run[2] ? cw + 1'b1 : '0;
        end
    end

    // ------------------------------------------------------------ from hbf_csr
    logic               u_v, u_kind;
    logic [1:0]         u_port;
    logic [31:0]        u_d, l_d;
    logic [4:0]         un;                     // words of this beat that have come
    logic [3:0]         l_r, l_end, l_b;        // for a port: a word of read data, the last one, an answer
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {u_v, l_r, l_end, l_b, un}             <= '0;
            {r_valid, b_valid, m_r_free, m_b_free} <= '0;
        end else begin
            u_v <= m_up_v;
            if (u_v && !u_kind) un <= un == 5'd16 ? '0 : un + 1'b1;
            for (int p = 0; p < 4; p++) begin
                l_r[p]     <= u_v && !u_kind && u_port == 2'(p);
                l_end[p]   <= u_v && !u_kind && u_port == 2'(p) && un == 5'd16;
                l_b[p]     <= u_v &&  u_kind && u_port == 2'(p);
                r_valid[p] <= r_valid[p] ? !r_ready[p] : l_end[p];
                b_valid[p] <= b_valid[p] ? !b_ready[p] : l_b[p];
            end
            m_r_free <= r_valid & r_ready;
            m_b_free <= b_valid & b_ready;
        end
    always_ff @(posedge clk) begin
        {u_kind, u_port, u_d} <= {m_up_kind, m_up_port, m_up_d};
        l_d                   <= u_d;
    end
    for (genvar p = 0; p < 4; p++) begin : place
        logic [16:0][31:0] s;
        always_ff @(posedge clk) begin
            if (l_r[p]) s    <= {l_d, s[16:1]};
            if (l_b[p]) b[p] <= l_d[B_W-1:0];
        end
        assign r_head[p] = s[0][R_W-1:0];
        assign r_data[p] = s[16:1];
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    for (genvar p = 0; p < 4; p++) begin : chk
        a_r: assert property (@(posedge clk) disable iff (!rst_n) l_r[p] |-> !r_valid[p]) else $error("R place in use");
        a_b: assert property (@(posedge clk) disable iff (!rst_n) l_b[p] |-> !b_valid[p]) else $error("B place in use");
        a_c: assert property (@(posedge clk) disable iff (!rst_n) !(m_ar_free[p] && ok[0][p]) && !(m_aw_free[p] && ok[1][p]) && !(m_w_go[p] && ok[2][p]))
            else $error("a place was given back twice");
        for (genvar k = 0; k < 3; k++) begin : kinds
            a_s: assert property (@(posedge clk) disable iff (!rst_n) go[k][p] |-> {w_valid[p], aw_valid[p], ar_valid[p]}[k]) else $error("nothing to send");
        end
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
