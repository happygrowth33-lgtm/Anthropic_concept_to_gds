// hbf_link_give: the credits that this end gives to the other one.
//
// A session starts with one CrdtGrant, in which every port gets as much as a code can say. The rest, and every place
// that becomes free again, follow in the headers of flits, one port per header. AOU_RX_CRD_CTRL of the open core counts,
// chooses and codes in one cycle; here the ports take turns, so there is a register behind every step, and a port's
// count is up to date again when its next turn comes.
`default_nettype none
module hbf_link_give #(
    parameter int PORTS = 4,
    parameter int RX_AR = 44,                   // places of the receiver per port, see hbf_link_rx
    parameter int RX_AW = 44,
    parameter int RX_W  = 168
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 none,           // no session: all is free, nothing given
    input  wire                 req_on,         // credits for requests and write data may be given,
    input  wire                 rsp_on,         // for read data and responses
    input  wire  [3:0]          aw_free,        // a place is free again
    input  wire  [3:0]          ar_free,
    input  wire  [3:0]          w_free,
    output logic                grant,          // now the CrdtGrant,
    output logic [79:0]         grant_m,        // always the same one, first byte in the low bits
    output logic                mc_valid,       // credits for a header
    output logic [15:0]         mc,
    input  wire                 mc_ready
);
    // kinds as in a header, from the low bits: write requests, read requests, write data, read data, write responses. The last
    // two never come here, but the other end waits for credits of every kind.
    localparam int K = 5;
    localparam int ALL  [K] = '{3 * RX_AW, 3 * RX_AR, RX_W, 48, 2};
    localparam int UNIT [K] = '{3, 3, 14, 0, 0};

    function automatic logic [2:0] code(input logic [9:0] n);           // as much of n as a code can say
        return n[9:7] != '0 ? 3'd7 : n[6] ? 3'd6 : n[5] ? 3'd5 : n[4] ? 3'd4 : n[3] ? 3'd3 : n[2] ? 3'd2 : 3'(n[1:0] != '0);
    endfunction
    function automatic logic [9:0] worth(input logic [2:0] c);          // 0 1 4 8 16 32 64 128
        return c[2:1] == 2'd0 ? 10'(c[0]) : 10'd1 << c;
    endfunction

    logic [3:0][K-1:0][9:0] left;               // free and not given
    logic [1:0]             t, p;               // port whose turn it is; port of c
    logic [K-1:0][2:0]      c;
    logic                   on, was, send, go, room;
    logic [K-1:0][3:0]      back;
    assign back  = {8'd0, w_free, ar_free, aw_free};
    assign grant = req_on && !was;
    assign send  = |c && room;
    assign go    = !(|c) || send;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {t, p, c, on, was} <= '0;
            for (int q = 0; q < 4; q++) for (int k = 0; k < K; k++) left[q][k] <= first(q, k);
        end else begin
            was <= req_on;
            on  <= was && !none;                // the headers after the CrdtGrant
            if (go) begin
                t <= t + 1'b1;
                p <= t;
                for (int k = 0; k < K; k++) c[k] <= on && (k < 3 ? req_on : rsp_on) ? code(left[t][k]) : 3'd0;
            end
            for (int q = 0; q < 4; q++)
                for (int k = 0; k < K; k++)
                    left[q][k] <= none ? first(q, k) : left[q][k] + (back[k][q] ? 10'(UNIT[k]) : 10'd0) - (send && p == 2'(q) ? worth(c[k]) : 10'd0);
            if (none) c <= '0;
        end
    logic mc_v;
    hbf_link_slice #(.W(16)) u_mc (.clk, .rst_n, .i_valid(|c && !none), .i_ready(room), .i_data({p, c[4][1:0], c[3], c[2], c[1], c[0]}),
        .o_valid(mc_v), .o_ready(mc_ready || none), .o_data(mc));
    assign mc_valid = mc_v && !none;

    function automatic logic [9:0] first(input int q, input int k);     // what the CrdtGrant leaves
        return q < PORTS ? 10'(ALL[k]) - worth(code(10'(ALL[k]))) : 10'd0;
    endfunction
    always_comb begin
        automatic logic [79:0] m = {4'd0, 3'b100, 73'd0};
        for (int k = 0; k < K; k++)             // 3 bits for each kind and port, 2 for the responses, port 0 first
            for (int q = 0; q < PORTS; q++) m |= 80'(code(10'(ALL[k]))) << (73 - (k < 4 ? 3 * (4 * k + q + 1) : 48 + 2 * (q + 1)));
        grant_m = {<<8{m}};
    end
endmodule
`default_nettype wire
