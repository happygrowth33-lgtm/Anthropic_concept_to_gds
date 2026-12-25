// npu_host_rx: takes the flits of a base die apart: read data, write responses, credits, activation messages.
//
// The base die (hbf_link_tx there) packs read data into a frame of seven flits with 24 places that never move: place k of flit f starts at
// granule AT[f] + 14 k, and these 24 starts are all different. So the start of a beat says which flit of the frame this is, and what stands at
// place k comes from one of seven positions within a quarter of the flit. The last place of six of the seven flits runs into the next one; its
// beat waits here for the rest.
//
//   flit register -> places, 1 of 7 -> register, with the rest of the beat that ran over -> own place or the left neighbour's -> register of the port
//
// A flit starts at most one beat per port, at place p or p - 1, and the rest of a beat never meets another one of its port. So every beat goes
// straight to its port and nothing is stored: the page buffers of the read lanes have a place for every beat that was asked for.
// Whatever starts at another granule does not come from our base die and is reported (bad).
`default_nettype none
module npu_host_rx (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 pl_valid,
    input  wire  [2047:0]       pl_data,
    input  wire                 pl_flit_cancel, // the flit of the cycle before is broken
    input  wire                 flush,          // so is everything now

    output logic [3:0]          r_valid,        // nobody can hold them up
    output logic [3:0][13:0]    r_id,
    output logic [3:0][511:0]   r_data,
    output logic [3:0][2:0]     r_resp,
    output logic [3:0]          r_last,
    output logic [3:0][8:0]     r_user,
    output logic [3:0]          b_valid,
    output logic [3:0][13:0]    b_id,
    output logic [3:0][2:0]     b_resp,
    output logic [3:0][8:0]     b_user,

    // npu_host_ctl; kinds of credits: 0 write requests, 1 read requests, 2 write data
    output logic                pending,        // something is under way here
    output logic                bad,
    output logic                mc_valid,       // credits from the header of a flit, as codes
    output logic [1:0]          mc_port,
    output logic [2:0][2:0]     mc_code,
    output logic                grant_valid,    // a CrdtGrant
    output logic [3:0][2:0][2:0] grant_code,
    output logic                act_valid,      // an activation message
    output logic [3:0]          act_op,
    output logic                act_prop,
    output logic [3:0][25:0]    act_profile
);
    localparam int G = 48, M = 14;                              // granules of a flit, of a beat
    localparam int AT [7] = '{0, 8, 2, 10, 4, 12, 6};           // granule of place 0; all but flit 6 run over
    localparam logic [3:0] MISC = 4'd0, RD_DATA = 4'd4, WR_RESP = 4'd5;
    function automatic int places(input int f);
        return f % 2 == 0 && f < 6 ? 4 : 3;
    endfunction

    logic                 fv, commit;
    logic [2047:0]        f;
    logic [G-1:0][39:0]   g;                    // byte 0 in the low bits
    logic [G-1:0]         s, rd, rsp, known;
    logic                 s_act, s_crd;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) fv <= 1'b0;
        else        fv <= pl_valid;
    always_ff @(posedge clk) if (pl_valid) f <= pl_data;
    assign commit = fv && !pl_flit_cancel && !flush && f[7:6] == 2'b11;     // 0: an empty flit
    always_comb
        for (int i = 0; i < G; i++) begin
            g[i]   = f[8 * (2 + 64 * (i / 12) + 5 * (i % 12)) +: 40];
            s[i]   = f[1024 * (i / 24) + (i % 24 < 12 ? 500 : 504) + i % 24];
            rd[i]  = s[i] && g[i][7:4] == RD_DATA && g[i][1:0] == 2'b01;
            rsp[i] = s[i] && g[i][7:4] == WR_RESP && g[i][1:0] == 2'b00;
        end
    assign s_act = s[0] && g[0][7:4] == MISC && g[0][3:1] == 3'b010;        // these travel alone, at granule 0
    assign s_crd = s[0] && g[0][7:4] == MISC && g[0][3:1] == 3'b100;

    // --------------------------------------------------------- places
    logic [6:0][3:0]          at;               // a beat starts at place k of flit f of the frame
    logic [3:0][M-1:0][39:0]  pl, a, q;         // as found, registered, with the rest
    logic [3:0]               pv, up, a_up, q_v;                            // up: it belongs to port k + 1; never at place 3
    logic [1:0]               a_up01;
    logic                     a_up2;
    logic [5:0]               over, a_over;     // flit f of the frame, and its last beat runs into the next one
    logic [2:0]               a_v;              // whole beats
    logic [G-1:0]             fits;             // a beat at a place where the port may stand
    always_comb begin
        {at, pl, pv, up, over, fits} = '0;
        for (int n = 0; n < 7; n++)
            for (int k = 0; k < places(n); k++) begin
                automatic int i = AT[n] + M * k;
                at[n][k] = rd[i];
                pv[k]   |= rd[i];
                up[k]   |= rd[i] && g[i][3:2] != 2'(k);
                fits[i]  = rd[i] && (g[i][3:2] == 2'(k) || (places(n) == 3 && g[i][3:2] == 2'(k + 1)));
                if (n < 6 && k == places(n) - 1) over[n] = rd[i];
                for (int m = 0; m < M && i + m < G; m++) pl[k][m] |= {40{rd[i]}} & g[i + m];
            end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            a_v       <= '0;
            a_over    <= '0;
            a_up01    <= '0;
        end else begin
            a_v       <= {3{commit}} & {pv[2] && !(over[1] || over[3] || over[5]), pv[1:0]};
            a_up01    <= {2{commit}} & up[1:0];     // a broken flit must not turn the port of a beat that still waits
            if (flush)       a_over    <= '0;
            else if (commit) a_over    <= over;
        end
    // places 2 and 3 keep a beat until the next good flit, so a broken one must not touch them
    always_ff @(posedge clk) begin
        if (fv)     a[1:0]          <= pl[1:0];
        if (commit) {a[3:2], a_up2} <= {pl[3:2], up[2]};
    end
    assign a_up = {1'b0, a_up2, a_up01};
    always_comb begin
        q = a;
        for (int n = 0; n < 6; n++) begin       // the rest stands from granule 0 of the present flit on
            automatic int k = places(n) - 1, here = G - (AT[n] + M * k);
            for (int m = here; m < M; m++) q[k][m] |= {40{a_over[n]}} & g[m - here];
        end
        q_v = {commit && (a_over[0] || a_over[2] || a_over[4]), a_v[2] || (commit && (a_over[1] || a_over[3] || a_over[5])), a_v[1:0]};
    end

    // --------------------------------------------------------- ports
    for (genvar p = 0; p < 4; p++) begin : port
        logic             left;                 // the neighbour's place holds a beat for us; then our own holds none
        logic             v, hit;
        logic [69:0][7:0] b;
        logic [39:0]      w;
        if (p == 0) begin : first
            assign left = 1'b0;
            assign v    = q_v[0] && !a_up[0];
            assign b    = q[0];
        end else begin : other
            assign left = a_up[p-1];
            assign v    = left ? q_v[p-1] : q_v[p] && !a_up[p];
            assign b    = left ? q[p-1] : q[p];
        end
        always_comb begin                       // responses, one granule: the p-th one of place 1 or 2, so every second one from 14 + p to 40 + p
            w   = '0;
            hit = 1'b0;
            for (int i = M + p; i < 3 * M + p; i += 2)
                if (rsp[i] && g[i][3:2] == 2'(p)) begin
                    w  |= g[i];
                    hit = 1'b1;
                end
        end
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {r_valid[p], b_valid[p]} <= '0;
            else        {r_valid[p], b_valid[p]} <= {v, commit && hit};
        always_ff @(posedge clk) begin
            if (v) begin
                {r_resp[p][2], r_id[p][13:10], r_user[p]} <= {b[1][5:0], b[2]};
                {r_id[p][9:0], r_resp[p][1:0], r_last[p]} <= {b[3], b[4][7:3]};
                for (int k = 0; k < 64; k++) r_data[p][8 * (63 - k) +: 8] <= b[5 + k];
            end
            if (fv) begin
                b_id[p]   <= {w[12:9], w[31:24], w[39:38]};
                b_resp[p] <= {w[13], w[37:36]};
                b_user[p] <= {w[8], w[23:16]};
            end
        end
    end

    // --------------------------------------------------------- credits, activation, faults
    logic [79:0] m;                             // the first ten bytes, first byte in the high bits
    logic [6:0]  fl;                            // which flit of the frame
    logic [1:0]  wrong;
    assign m = {<<8{g[1:0]}};
    always_comb begin
        known    = fits;
        known[0] = fits[0] || s_act || s_crd;
        for (int i = M; i < 3 * M + 3; i++) known[i] = fits[i] || rsp[i];
        for (int n = 0; n < 7; n++) fl[n] = |at[n];
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {mc_valid, grant_valid, act_valid, pending, wrong, bad} <= '0;
        else begin
            mc_valid    <= commit;
            grant_valid <= commit && s_crd;
            act_valid   <= commit && s_act;
            pending     <= |a_over || |a_v;     // only messages: an empty flit from the other end in every cycle must not hold up our activation
            wrong       <= {2{commit}} & {|(s & ~known), (fl & (fl - 1'b1)) != '0};
            if (|wrong) bad <= 1'b1;
        end
    always_ff @(posedge clk) if (fv) begin
        mc_port  <= f[1038 +: 2];
        mc_code  <= f[1024 +: 9];
        for (int p = 0; p < 4; p++)             // 7 bits, then 3 bits per kind and port, port 0 first
            for (int k = 0; k < 3; k++) grant_code[p][k] <= m[70 - 3 * (4 * k + p) +: 3];
        act_op   <= {g[0][0], g[0][15:13]};
        act_prop <= g[0][12];
        for (int i = 0; i < 4; i++) act_profile[i] <= {g[i][9:8], g[i][23:16], g[i][31:24], g[i][39:32]};
    end
`ifndef SYNTHESIS
    logic taken;                                // a message has come since the reset
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) taken <= 1'b0;
        else        taken <= taken || (commit && |s);
    a_start: assert property (@(posedge clk) disable iff (!rst_n) pending |-> taken);
`endif
endmodule
`default_nettype wire
