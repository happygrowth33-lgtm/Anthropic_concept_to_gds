// hbf_link_rxq: read and write requests, from up to 16 per flit to one per cycle and channel.
//
// A request is a message of three granules, so among the starts 3i-2, 3i-1 and 3i there
// is at most one: hbf_link_rx hands over 16 lanes with at most one request each. An
// exchange network closes the gaps between them and puts them, in their order, into 16
// memories in turns. Element i goes to place d(i) = d(0) + number of requests before it;
// step s brings bit s of the place in order. Two elements never want the same place: that
// would need as many requests between them as there are lanes.
//
// From there up to four requests per cycle go on into one FIFO per port and channel. Two
// for the same FIFO go one after the other, those behind them for others do not wait for
// it, as far as they belong to the four oldest. The credits limit what can wait here.
`default_nettype none
module hbf_link_rxq #(
    parameter int RX_AR = 44,                   // requests that may wait, per port
    parameter int RX_AW = 44,
    parameter int RD_MO = 64                    // reads in service at a port
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 open,           // requests may leave

    input  wire  [15:0]         i_valid,
    input  wire  [15:0][69:0]   i_data,         // {write, port, id, addr, len, user}
    input  wire  [15:0][3:0]    i_before,       // requests in lower lanes, mod 16
    input  wire  [4:0]          i_count,

    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][66:0]    ar,             // {id, addr, len, user}
    output logic [3:0]          ar_free,        // the place of a request is free again
    output logic [3:0]          aw_valid,
    input  wire  [3:0]          aw_ready,
    output logic [3:0][66:0]    aw,
    output logic [3:0]          aw_free,
    output logic [3:0]          aw_new,         // another request is on offer
    input  wire  [3:0]          aw_stop,

    input  wire  [3:0]          r_done,         // a read, a write has been answered
    input  wire  [3:0]          b_done,
    output logic                idle,           // all have been answered
    output logic                pending
);
    localparam int W    = 70;
    localparam int LG   = $clog2((4 * (RX_AR + RX_AW) + 15) / 16);
    typedef struct packed {logic v; logic [3:0] to; logic [W-1:0] d;} el_t;

    // --------------------------------------------------------- close the gaps
    function automatic el_t [15:0] exchange(input el_t [15:0] a, input int s);
        for (int i = 0; i < 16; i++) begin
            automatic int  o    = i ^ (1 << s);         // the other one
            automatic logic b   = 1'(i >> s);
            automatic logic own = a[i].v && a[i].to[s] == b;
            automatic logic oth = a[o].v && a[o].to[s] == b;
            exchange[i].v  = own || oth;
            exchange[i].to = ({4{own}} & a[i].to) | ({4{oth}} & a[o].to);
            exchange[i].d  = ({W{own}} & a[i].d) | ({W{oth}} & a[o].d);
        end
    endfunction

    logic [3:0]  wp;                            // memory of the next request
    el_t [15:0]  x0, x2, x4;
    always_comb begin
        for (int i = 0; i < 16; i++) x0[i] = '{v: i_valid[i], to: wp + i_before[i], d: i_data[i]};
        x4 = exchange(exchange(x2, 2), 3);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) wp <= '0;
        else        wp <= wp + i_count[3:0];
    logic [15:0] x2v;
    el_t [15:0]  x2n;
    assign x2n = exchange(exchange(x0, 0), 1);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) x2v <= '0;
        else for (int i = 0; i < 16; i++) x2v[i] <= x2n[i].v;
    logic [15:0][3:0]   x2t;
    logic [15:0][W-1:0] x2d;
    always_ff @(posedge clk) for (int i = 0; i < 16; i++) if (x2n[i].v) {x2t[i], x2d[i]} <= {x2n[i].to, x2n[i].d};
    always_comb for (int i = 0; i < 16; i++) x2[i] = '{v: x2v[i], to: x2t[i], d: x2d[i]};

    logic [15:0]        qv, qpop;
    logic [15:0][W-1:0] qd;
    for (genvar i = 0; i < 16; i++) begin : ring
        hbf_link_fifo #(.AW(LG), .DW(W)) u_fifo (.clk, .rst_n, .we(x4[i].v), .push(x4[i].v), .din(x4[i].d),
            .valid(qv[i]), .pop(qpop[i]), .dout(qd[i]), .stop(1'b0), .fetch());
    end

    // --------------------------------------------------------- up to four per cycle into the FIFOs of the ports
    // column c: the requests c, c + 4, c + 8 ... , from the memories c, c + 4, c + 8, c + 12 in turns
    logic [3:0]        cv, sent, load, room;
    logic [3:0][W-1:0] cd;
    logic [3:0][1:0]   cm;                      // memory of the next one
    logic [3:0]        head, n_head;            // column of the oldest request, one-hot
    logic [3:0]        gone;                    // younger ones of the four oldest that have left: their column shows a fifth
    logic [3:0]        past;                    // so have all from the oldest up to this one
    logic [3:0][3:0]   older;                   // [c][i]: column i holds an older one than column c
    logic [3:0][2:0]   to;                      // its FIFO
    always_comb begin
        for (int c = 0; c < 4; c++) to[c] = cd[c][W-1 -: 3];
        older = '0;
        for (int c = 0; c < 4; c++)
            for (int h = 1; h < 4; h++)         // the oldest one is on the way from column c to column c + i
                for (int i = h; i < 4; i++) older[c][(c + i) % 4] |= head[(c + h) % 4];      // not 2'(c + h): the cast of an int keeps its sign, 3 would be -1
        for (int c = 0; c < 4; c++) begin
            sent[c] = cv[c] && !gone[c];
            for (int i = 0; i < 4; i++) sent[c] &= !older[c][i] || gone[i] || (cv[i] && to[i] != to[c]);
        end
        for (int c = 0; c < 4; c++) past[c] = (gone[c] || sent[c]) && &(~older[c] | gone | sent);
        n_head = &past ? head : 4'b0;
        for (int c = 0; c < 4; c++) n_head[c] |= !past[c] && &(~older[c] | past);
    end
    always_comb begin
        qpop = '0;
        for (int c = 0; c < 4; c++) begin
            load[c]              = room[c] && qv[{cm[c], 2'(c)}];
            qpop[{cm[c], 2'(c)}] = load[c];
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cm   <= '0;
            head <= 4'd1;
            gone <= '0;
        end else begin
            head <= n_head;
            gone <= (gone | sent) & ~past;
            for (int c = 0; c < 4; c++) if (load[c]) cm[c] <= cm[c] + 1'b1;
        end
    // two places per column: the memories do not have to know what leaves
    for (genvar c = 0; c < 4; c++) begin : col
        hbf_link_slice #(.W(W)) u_col (.clk, .rst_n, .i_valid(qv[{cm[c], 2'(c)}]), .i_ready(room[c]), .i_data(qd[{cm[c], 2'(c)}]),
            .o_valid(cv[c]), .o_ready(sent[c]), .o_data(cd[c]));
    end

    logic [7:0]       fwe;
    logic [7:0][66:0] fd;
    always_comb begin
        fwe = '0;
        fd  = '0;
        for (int q = 0; q < 8; q++)
            for (int c = 0; c < 4; c++) begin
                fwe[q] |= sent[c] && to[c] == 3'(q);
                fd[q]  |= {67{to[c] == 3'(q) && sent[c]}} & cd[c][66:0];
            end
    end

    logic [7:0]       pwe;                      // on their way: the FIFOs stand at the pins of their ports, up to 400 um from here
    logic [7:0][66:0] pd;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pwe <= '0;
        else        pwe <= fwe;
    always_ff @(posedge clk) for (int q = 0; q < 8; q++) if (fwe[q]) pd[q] <= fd[q];

    // --------------------------------------------------------- the ports
    logic [3:0] rv, r_ok, r_none, w_none;
    for (genvar p = 0; p < 4; p++) begin : port
        logic [$clog2(RD_MO+1)-1:0] rd, rd_n;   // in service
        logic [11:0]                wr;
        logic                       ar_go, aw_go;
        assign ar_go       = ar_valid[p] && ar_ready[p];
        assign aw_go       = aw_valid[p] && aw_ready[p];
        assign ar_valid[p] = rv[p] && r_ok[p];
        hbf_link_fifo #(.AW($clog2(RX_AR)), .DW(67)) u_ar (.clk, .rst_n, .we(pwe[p]), .push(pwe[p]), .din(pd[p]),
            .valid(rv[p]), .pop(ar_go), .dout(ar[p]), .stop(!open), .fetch(ar_free[p]));
        hbf_link_fifo #(.AW($clog2(RX_AW)), .DW(67)) u_aw (.clk, .rst_n, .we(pwe[4+p]), .push(pwe[4+p]), .din(pd[4+p]),
            .valid(aw_valid[p]), .pop(aw_go), .dout(aw[p]), .stop(aw_stop[p] || !open), .fetch(aw_free[p]));
        assign rd_n = rd + $bits(rd)'(ar_go) - $bits(rd)'(r_done[p]);
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                rd        <= '0;
                wr        <= '0;
                r_ok[p]   <= 1'b0;
                r_none[p] <= 1'b1;
                w_none[p] <= 1'b1;
                aw_new[p] <= 1'b0;
            end else begin
                rd        <= rd_n;
                wr        <= wr + 12'(aw_go) - 12'(b_done[p]);
                r_ok[p]   <= rd_n < $bits(rd)'(RD_MO);
                r_none[p] <= rd == '0;
                w_none[p] <= wr == '0;
                aw_new[p] <= aw_free[p];
            end
    end
    assign idle    = &r_none && &w_none;
    assign pending = |i_valid || |x2v || |qv || |cv || |pwe || |rv || |aw_valid;
endmodule
`default_nettype wire
