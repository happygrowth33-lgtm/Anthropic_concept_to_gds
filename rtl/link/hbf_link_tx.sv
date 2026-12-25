// hbf_link_tx: packs read data, write responses and credits into flits.
//
// A flit has room for 48 granules of 5 bytes, a beat of read data needs 14. Seven
// flits form a frame with 24 places for beats and no gap, 219.4 of 256 bytes. The
// places stand still in each of the seven flits; only which port fills them is
// decided for every flit:
//
//   flit of the frame     0          1         2           3          4           5          6
//   places start at   0 14 28 42  8 22 36  2 16 30 44  10 24 38  4 18 32 46  12 26 40  6 20 34
//
// The last place runs into the next flit, except in flit 6. In a flit with four
// places, place k belongs to port k. In one with three places one port is left out,
// a port that has nothing to send if there is one, otherwise each in turn: the ports
// below it take their own place, those above it the place of their left neighbour.
// So no wire goes further than from a port to the next place, and one, two or three
// busy ports still send one beat per flit each.
//
// Write responses, up to one per port, take the start of place 1 or 2 when no beat
// needs it, and after eight flits also when one does. Activation messages and
// CrdtGrants travel alone, at granule 0. Credits for the other side fit into the
// header of any flit. A flit leaves when there is something in it.
//
// The next flit is planned while the present one is put together, so what selects
// the data comes from registers. Two finished flits may wait for the adapter: its
// pl_trdy moves only their pointer and never reaches the data or the plan. A port
// has two beats here and takes the next one in the cycle in which one leaves; the
// plan only knows beats that are here.
`default_nettype none
module hbf_link_tx (
    input  wire                 clk,
    input  wire                 rst_n,

    input  wire  [3:0]          r_valid,
    output logic [3:0]          r_ready,
    input  wire  [3:0][13:0]    r_id,
    input  wire  [3:0][511:0]   r_data,
    input  wire  [3:0][2:0]     r_resp,
    input  wire  [3:0]          r_last,
    input  wire  [3:0][8:0]     r_user,
    input  wire  [3:0]          b_valid,
    output logic [3:0]          b_ready,
    input  wire  [3:0][13:0]    b_id,
    input  wire  [3:0][2:0]     b_resp,
    input  wire  [3:0][8:0]     b_user,

    // hbf_link_ctl
    input  wire                 enable,         // read data and responses may leave
    input  wire                 forget,         // no session: the credits are void
    input  wire  [3:0][8:0]     r_credit,       // credits that have just arrived, in granules
    input  wire  [3:0][4:0]     b_credit,       // in responses
    input  wire                 misc_valid,     // an activation message or a CrdtGrant
    input  wire  [79:0]         misc,
    output logic                misc_ready,
    input  wire                 mc_valid,       // credits for the other side
    input  wire  [15:0]         mc,
    output logic                mc_ready,
    input  wire  [7:0]          mc_gap,         // cycles that a flit with nothing but credits keeps behind the last one
    output logic                owes,           // data or responses wait
    output logic                busy,           // flits wait
    output logic [3:0]          r_done,         // the last beat of a read, a response has been taken
    output logic [3:0]          b_done,

    output logic                flit_valid,
    input  wire                 flit_ready,
    output logic [2047:0]       flit
);
    localparam int         M        = 14;                       // granules of a beat
    localparam int         AT [7]   = '{0, 8, 2, 10, 4, 12, 6}; // granule of place 0
    localparam logic [6:0] FOUR     = 7'b0010101;               // flits with four places
    localparam logic [6:0] RUNS     = 7'b0111111;               // flits whose last place runs into the next one

    logic                       step;           // the planned flit goes into an output register
    logic                       full;           // both of them wait
    logic [3:0]                 rv, rs;         // read data: head of a port, second entry
    logic [3:0]                 bv;             // responses
    logic [3:0]                 go, bgo;        // these heads are in the planned flit
    logic [3:0][M-1:0][39:0]    rm;             // the heads as messages, byte 0 in the low bits
    logic [3:0][39:0]           bm;

    // --------------------------------------------------------- the ports
    for (genvar p = 0; p < 4; p++) begin : port
        logic [538:0]     head, second, in;
        logic             push, pop;
        logic [511:0]     data;
        logic [13:0]      id, bid;
        logic [2:0]       resp, brs;
        logic             last;
        logic [8:0]       user, bus;
        logic [69:0][7:0] b;
        assign in   = {r_user[p], r_last[p], r_resp[p], r_id[p], r_data[p]};
        assign pop  = go[p] && step;
        assign r_ready[p] = !rs[p] || pop;
        assign push = r_valid[p] && r_ready[p];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                rv[p]     <= 1'b0;
                rs[p]     <= 1'b0;
                r_done[p] <= 1'b0;
                b_done[p] <= 1'b0;
            end else begin
                if (pop || !rv[p]) rv[p] <= rs[p] || push;
                rs[p]     <= pop ? rs[p] && push : rs[p] || (push && rv[p]);
                r_done[p] <= push && r_last[p];
                b_done[p] <= b_valid[p] && b_ready[p];
            end
        always_ff @(posedge clk) begin
            if ((pop || !rv[p]) && (rs[p] || push)) head <= rs[p] ? second : in;
            if (push) second <= in;
        end
        hbf_link_slice #(.W(26)) u_b (.clk, .rst_n, .i_valid(b_valid[p]), .i_ready(b_ready[p]), .i_data({b_id[p], b_resp[p], b_user[p]}),
            .o_valid(bv[p]), .o_ready(bgo[p] && step), .o_data({bid, brs, bus}));

        // 14-bit IDs, 3-bit responses and the user bits: what the protocol has no field for travels in its 16 free bits
        assign {user, last, resp, id, data} = head;
        always_comb begin
            b            = '0;
            b[0]         = {4'd4, 2'(p), 2'b01};                // read data, 64 bytes
            {b[1], b[2]} = {2'b0, resp[2], id[13:10], user};
            {b[3], b[4]} = {id[9:0], resp[1:0], last, 3'b0};
            for (int k = 0; k < 64; k++) b[5 + k] = data[8 * (63 - k) +: 8];
        end
        assign rm[p] = b;
        assign bm[p] = {bid[1:0], brs[1:0], 4'b0, bid[9:2], bus[7:0], 2'b0, brs[2], bid[13:10], bus[8], 4'd5, 2'(p), 2'b00};
    end

    // --------------------------------------------------------- credits
    logic [3:0][10:0] rcr, n_rcr;               // paid when the planned flit is put together
    logic [3:0][6:0]  bcr, n_bcr;
    logic [3:0]       one, two, some;           // enough for one beat, for two, for a response
    always_comb for (int p = 0; p < 4; p++) begin
        n_rcr[p] = forget ? '0 : rcr[p] + 11'(r_credit[p]) - (step && go[p] ? 11'(M) : 11'd0);
        n_bcr[p] = forget ? '0 : bcr[p] + 7'(b_credit[p]) - 7'(step && bgo[p]);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {rcr, bcr, one, two, some} <= '0;
        else begin
            {rcr, bcr} <= {n_rcr, n_bcr};
            for (int p = 0; p < 4; p++) {one[p], two[p], some[p]} <= {n_rcr[p] >= 11'(M), n_rcr[p] >= 11'(2 * M), n_bcr[p] != '0};
        end

    // --------------------------------------------------------- the plan
    logic            pv, n_pv;                  // there is one
    logic            next;                      // the next one takes its place
    logic [3:0]      n_go, n_bgo;
    logic [6:0]      ph, n_ph;                  // which flit of the frame, one-hot
    logic [6:0][3:0] lo;                        // flit f, place k: a beat of port k
    logic [6:0][2:0] hi;                        // a beat of port k + 1
    logic [6:0][2:1] wb;                        // place k: responses
    logic            pm, n_pm;                  // a message of hbf_link_ctl
    logic [79:0]     pmsg;
    logic [15:0]     pmc;
    logic            tail, n_tail;              // its last beat runs into the next flit
    logic [1:0]      rot;                       // the port left out when all four want to send
    logic [2:0]      wait_b;                    // flits that have left while responses waited
    logic [7:0]      gap;
    logic            four, all, b1, b2, mc_go;
    logic [3:0]      can, bcan, l;
    logic [2:0]      own, h;
    always_comb begin
        n_ph = pv && !pm ? {ph[5:0], ph[6]} : ph;
        four = |(n_ph & FOUR);
        for (int p = 0; p < 4; p++) begin
            can[p]  = (go[p] ? rs[p] && two[p] : rv[p] && one[p]) && enable && !misc_valid;     // go: the head is in the present one
            bcan[p] = bv[p] && !bgo[p] && some[p] && enable && !misc_valid;
        end
        all = &can;
        own = {&can[2:0] && (!all || rot > 2), &can[1:0] && (!all || rot > 1), can[0] && (!all || rot > 0)};
        l   = four ? can : {1'b0, own};
        h   = four ? 3'b0 : can[3:1] & ~own;
        b1  = |bcan && (!(l[1] || h[1]) || ((l[2] || h[2]) && &wait_b));
        b2  = |bcan && !b1 && !(l[2] || h[2]);
        if (b1) {l[1], h[1]} = 2'b00;
        n_go   = l | {h, 1'b0};
        n_bgo  = b1 || b2 ? bcan : 4'b0;
        n_pm   = misc_valid && !tail;
        n_tail = |(n_ph & RUNS) && (four ? l[3] : l[2] || h[2]);
        mc_go  = mc_valid && !misc_valid;
        n_pv   = |n_go || |n_bgo || n_pm || tail || (mc_go && gap == '0);
    end
    assign step       = pv && !full;
    assign next       = !pv || step;
    assign misc_ready = next && n_pm;
    assign mc_ready   = next && n_pv && mc_go;
    assign owes       = |rv || |bv;
    assign busy       = pv || flit_valid;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {pv, pm, tail} <= '0;
            {go, bgo}      <= '0;
            {lo, hi, wb}   <= '0;
            ph             <= 7'd1;
            rot            <= '0;
            wait_b         <= '0;
            gap            <= '0;
        end else begin
            if (next) begin
                {pv, pm, tail} <= {n_pv, n_pm, n_tail};
                {go, bgo}      <= {n_go, n_bgo};
                ph             <= n_ph;
                for (int f = 0; f < 7; f++) begin
                    lo[f] <= n_ph[f] ? l : '0;
                    hi[f] <= n_ph[f] ? h : '0;
                    wb[f] <= n_ph[f] ? {b2, b1} : '0;
                end
                if (all && !four)                 rot    <= rot + 1'b1;
                if (b1 || b2 || bcan == '0)       wait_b <= '0;
                else if (n_pv && !(&wait_b))      wait_b <= wait_b + 1'b1;
            end
            if (next && n_pv)      gap <= mc_gap;
            else if (gap != '0)    gap <= gap - 1'b1;
        end
    always_ff @(posedge clk) if (next) begin
        pmsg <= n_pm ? misc : '0;
        pmc  <= mc_go ? mc : '0;
    end

    // --------------------------------------------------------- the flit
    logic [59:0][39:0] g;                       // 48 granules, then those that open the next flit
    logic [11:0][39:0] rest;
    logic [47:0]       s;                       // a message starts here
    logic [2047:0]     f_next;
    always_comb begin
        g = 2400'(rest) | 2400'(pmsg);
        s = 48'(pm);
        for (int f = 0; f < 7; f++) begin
            for (int k = 0; k < (FOUR[f] ? 4 : 3); k++) begin
                for (int m = 0; m < M; m++) begin
                    g[AT[f] + M * k + m] |= {40{lo[f][k]}} & rm[k][m];
                    if (!FOUR[f]) g[AT[f] + M * k + m] |= {40{hi[f][k % 3]}} & rm[(k + 1) % 4][m];
                end
                s[AT[f] + M * k] |= lo[f][k] || (!FOUR[f] && hi[f][k % 3]);
            end
            for (int k = 1; k < 3; k++)
                for (int p = 0; p < 4; p++) begin
                    g[AT[f] + M * k + p] |= {40{wb[f][k] && bgo[p]}} & bm[p];
                    s[AT[f] + M * k + p] |= wb[f][k] && bgo[p];
                end
        end
        f_next         = '0;
        f_next[7:6]    = 2'b11;                 // a flit of the streaming protocol
        f_next[1024 +: 16] = pmc;
        for (int i = 0; i < 48; i++) begin
            f_next[8 * (2 + 64 * (i / 12) + 5 * (i % 12)) +: 40]       = g[i];
            f_next[1024 * (i / 24) + (i % 24 < 12 ? 500 : 504) + i % 24] = s[i];
        end
    end
    logic [1:0][2047:0] out;
    logic               wsel, rsel;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {flit_valid, full, wsel, rsel} <= '0;
        else begin
            if (step) wsel <= !wsel;
            if (flit_valid && flit_ready) rsel <= !rsel;
            if (step && !(flit_valid && flit_ready))      {full, flit_valid} <= {flit_valid, 1'b1};
            else if (!step && flit_valid && flit_ready)   {full, flit_valid} <= {1'b0, full};
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)    rest <= '0;
        else if (step) rest <= g[59:48];
    always_ff @(posedge clk) for (int i = 0; i < 2; i++) if (step && wsel == i[0]) out[i] <= f_next;
    assign flit = out[rsel];
endmodule
`default_nettype wire
