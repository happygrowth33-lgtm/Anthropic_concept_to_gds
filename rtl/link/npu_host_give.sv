// npu_host_give: the credits that the compute die gives to a base die, for read data and write responses.
//
// The counterpart of hbf_link_give: one CrdtGrant opens a session, with as much for every port as a code can say; the rest, and every
// place that becomes free again, follow in the headers of flits, one port per header. The ports take turns, so there is a register behind
// every step, and a port's count is up to date again when its next turn comes.
`default_nettype none
module npu_host_give #(
    parameter int RX_R = 960,                   // read data per port, granules, 14 per beat; for full speed the round trip of the link
    parameter int RX_B = 44                     // write responses per port
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          none,                  // no session: all is free, nothing given
    input  wire          on,                    // credits may be given
    input  wire  [3:0]   r_free,                // the place of a beat, of a response is free again
    input  wire  [3:0]   b_free,
    output logic         grant,                 // now the CrdtGrant,
    output logic [79:0]  grant_m,               // always the same one, first byte in the low bits
    output logic         mc_valid,              // credits for a header
    output logic [15:0]  mc,
    input  wire          mc_ready
);
    function automatic logic [2:0] code(input logic [9:0] n);           // as much of n as a code can say
        return n[9:7] != '0 ? 3'd7 : n[6] ? 3'd6 : n[5] ? 3'd5 : n[4] ? 3'd4 : n[3] ? 3'd3 : n[2] ? 3'd2 : 3'(n[1:0] != '0);
    endfunction
    function automatic logic [1:0] short(input logic [9:0] n);          // responses have two bits: 0 1 4 8
        return n[9:3] != '0 ? 2'd3 : n[2] ? 2'd2 : 2'(n[1:0] != '0);
    endfunction
    function automatic logic [9:0] worth(input logic [2:0] c);          // 0 1 4 8 16 32 64 128
        return c[2:1] == 2'd0 ? 10'(c[0]) : 10'd1 << c;
    endfunction
    localparam logic [2:0] CR = code(10'(RX_R));                        // in the CrdtGrant
    localparam logic [1:0] CB = short(10'(RX_B));

    logic [3:0][9:0] left_r, left_b;            // free and not given
    logic [1:0]      t, p, cb;                  // port whose turn it is; port of cr and cb
    logic [2:0]      cr;
    logic            was, send, go, room, mc_v;
    assign grant = on && !was;
    assign send  = (cr != '0 || cb != '0) && room;
    assign go    = (cr == '0 && cb == '0) || send;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {t, p, cr, cb, was} <= '0;
            for (int q = 0; q < 4; q++) {left_r[q], left_b[q]} <= {10'(RX_R) - worth(CR), 10'(RX_B) - worth(3'(CB))};
        end else begin
            was <= on;
            if (go) begin
                t        <= t + 1'b1;
                p        <= t;
                {cr, cb} <= on && was && !none ? {code(left_r[t]), short(left_b[t])} : '0;     // after the CrdtGrant
            end
            for (int q = 0; q < 4; q++) begin
                left_r[q] <= none ? 10'(RX_R) - worth(CR)     : left_r[q] + (r_free[q] ? 10'd14 : 10'd0) - (send && p == 2'(q) ? worth(cr) : 10'd0);
                left_b[q] <= none ? 10'(RX_B) - worth(3'(CB)) : left_b[q] + 10'(b_free[q])               - (send && p == 2'(q) ? worth(3'(cb)) : 10'd0);
            end
            if (none) {cr, cb} <= '0;
        end
    hbf_link_slice #(.W(7)) u_mc (.clk, .rst_n, .i_valid((cr != '0 || cb != '0) && !none), .i_ready(room), .i_data({p, cb, cr}),
        .o_valid(mc_v), .o_ready(mc_ready || none), .o_data(mc[15:9]));
    assign mc[8:0]  = '0;                       // requests and write data: a base die sends none
    assign mc_valid = mc_v && !none;

    // 7 bits, then 3 bits for each kind and port (write requests, read requests, write data, read data) and 2 for the responses, port 0 first. The
    // first three are for nobody, but every kind has to be announced: room for one message each.
    logic [79:0] m;
    assign m       = {4'd0, 3'b100, {4{3'd2}}, {4{3'd2}}, {4{3'd5}}, {4{CR}}, {4{CB}}, 17'd0};
    assign grant_m = {<<8{m}};
endmodule
`default_nettype wire
