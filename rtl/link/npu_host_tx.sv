// npu_host_tx: puts requests, write data and credits into flits for a base die.
//
// The way to the base die has far more room than it needs: a read request of 15 bytes brings back 4 KiB. So every port has fixed places near its
// own pins, and there are three kinds of flits:
//
//   requests    port p: a read request at granule 12 p, a write request at 12 p + 3
//   write data  one beat, that of port p at granule 11 p; the ports take turns
//   alone       an activation message or a CrdtGrant, at granule 0
//
// Requests and data take turns if both wait. Credits for the other side travel in the header of any flit, and a flit leaves when there is
// something in it. The next flit is planned while the present one is put together, so what selects the data comes from registers. Whoever is in the
// present flit cannot be in the next one: a port sends a beat every second cycle at most, twice as often as its 128 bits per cycle bring one.
// Two finished flits may wait for the adapter: its pl_trdy moves only their pointer.
`default_nettype none
module npu_host_tx (
    input  wire                 clk,
    input  wire                 rst_n,

    input  wire  [3:0]          ar_valid,
    output logic [3:0]          ar_ready,
    input  wire  [3:0][66:0]    ar,             // {id, addr, len, user}
    input  wire  [3:0]          aw_valid,
    output logic [3:0]          aw_ready,
    input  wire  [3:0][66:0]    aw,
    input  wire  [3:0]          w_valid,
    output logic [3:0]          w_ready,
    input  wire  [3:0][511:0]   w,

    // npu_host_ctl; kinds of credits: 0 write requests, 1 read requests, 2 write data
    input  wire                 enable,         // requests and data may leave
    input  wire                 forget,         // no session: the credits are void
    input  wire  [3:0][2:0][8:0] credit,        // granules that have just arrived
    input  wire                 misc_valid,     // an activation message or a CrdtGrant
    input  wire  [79:0]         misc,
    output logic                misc_ready,
    input  wire                 mc_valid,       // credits for the other side
    input  wire  [15:0]         mc,
    output logic                mc_ready,
    input  wire  [7:0]          mc_gap,         // cycles that a flit with nothing but credits keeps behind the last one
    output logic                owes,           // requests or data wait
    output logic                busy,           // flits wait

    output logic                flit_valid,
    input  wire                 flit_ready,
    output logic [2047:0]       flit
);
    localparam int G = 48, M = 14, Q = 3;       // granules of a flit, a beat, a request
    localparam int COST [3] = '{Q, Q, M};

    logic            step, next, full;          // the planned flit goes into an output register; a new plan; both registers wait
    logic            pv, pm, n_pv, n_pm;        // there is a plan; it is a message of npu_host_ctl
    logic [2:0][3:0] want, can, go, n_go;       // by kind and port; go: it is in the planned flit
    logic [3:0][2:0] ok;                        // enough credits for one
    logic [79:0]     pmsg;
    logic [15:0]     pmc;
    logic [7:0]      gap;
    logic [3:0]      above, hi, pick;           // ports above the one whose data went last
    logic            data, was_data, mc_go;

    // --------------------------------------------------------- credits
    logic [3:0][2:0][10:0] cr, n_cr;            // paid when the planned flit is put together
    always_comb
        for (int p = 0; p < 4; p++)
            for (int k = 0; k < 3; k++)
                n_cr[p][k] = forget ? '0 : cr[p][k] + 11'(credit[p][k]) - (step && go[k][p] ? 11'(COST[k]) : 11'd0);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {cr, ok} <= '0;
        else begin
            cr <= n_cr;
            for (int p = 0; p < 4; p++)
                for (int k = 0; k < 3; k++) ok[p][k] <= n_cr[p][k] >= 11'(COST[k]);
        end

    // --------------------------------------------------------- the plan
    assign want = {w_valid, ar_valid, aw_valid};
    always_comb begin
        for (int k = 0; k < 3; k++)
            for (int p = 0; p < 4; p++) can[k][p] = want[k][p] && ok[p][k] && !go[k][p] && enable && !misc_valid;
        hi    = can[2] & above;
        pick  = hi != '0 ? hi & (~hi + 1'b1) : can[2] & (~can[2] + 1'b1);
        data  = can[2] != '0 && (can[1:0] == '0 || !was_data);
        n_go  = data ? {pick, 8'd0} : {4'd0, can[1:0]};
        n_pm  = misc_valid;
        mc_go = mc_valid && !misc_valid;
        n_pv  = |n_go || n_pm || (mc_go && gap == '0);
    end
    assign step       = pv && !full;
    assign next       = !pv || step;
    assign misc_ready = next && n_pm;
    assign mc_ready   = next && n_pv && mc_go;
    assign {w_ready, ar_ready, aw_ready} = go & {12{step}};
    assign owes       = |want;
    assign busy       = pv || flit_valid;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {pv, pm, go, gap, was_data} <= '0;
            above <= '1;
        end else begin
            if (next) begin
                {pv, pm, go} <= {n_pv, n_pm, n_go};
                if (|n_go) was_data <= data;
                if (data)  above    <= ~(pick | (pick - 1'b1));
            end
            if (next && n_pv)      gap <= mc_gap;
            else if (gap != '0)    gap <= gap - 1'b1;
        end
    always_ff @(posedge clk) if (next) begin
        pmsg <= n_pm ? misc : '0;
        pmc  <= mc_go ? mc : '0;
    end

    // --------------------------------------------------------- the flit
    function automatic logic [Q-1:0][39:0] request(input logic [3:0] kind, input logic [1:0] p, input logic [66:0] c);
        automatic logic [14:0][7:0] b = '0;     // {id, addr, len, user}: the upper bits of the ID and the user bits travel in free bits
        b[0]         = {kind, p, 2'b00};
        {b[1], b[2]} = {3'd0, c[66:63], c[8:0]};
        {b[3], b[4]} = {c[62:53], 3'd6, 3'd0};  // 64 bytes per beat
        b[5]         = c[16:9];
        {b[10], b[11], b[12], b[13], b[14]} = 40'(c[52:17]);
        return b;
    endfunction
    function automatic logic [M-1:0][39:0] beat(input logic [1:0] p, input logic [511:0] d);
        automatic logic [69:0][7:0] b = '0;
        b[0] = {4'd6, p, 2'b01};
        for (int i = 0; i < 64; i++) b[3 + i] = d[8 * (63 - i) +: 8];
        return b;
    endfunction
    logic [G-1:0][39:0] g;                      // byte 0 in the low bits
    logic [G-1:0]       s;                      // a message starts here
    logic [2047:0]      f_next;
    always_comb begin
        g = 1920'(pmsg);
        s = 48'(pm);
        for (int p = 0; p < 4; p++) begin
            g[12*p +: Q]     |= {120{go[1][p]}} & request(4'd2, 2'(p), ar[p]);
            g[12*p + Q +: Q] |= {120{go[0][p]}} & request(4'd1, 2'(p), aw[p]);
            g[11*p +: M]     |= {560{go[2][p]}} & beat(2'(p), w[p]);
            s[12*p]          |= go[1][p];
            s[12*p + Q]      |= go[0][p];
            s[11*p]          |= go[2][p];
        end
        f_next         = '0;
        f_next[7:6]    = 2'b11;                 // a flit of the streaming protocol
        f_next[1024 +: 16] = pmc;
        for (int i = 0; i < G; i++) begin
            f_next[8 * (2 + 64 * (i / 12) + 5 * (i % 12)) +: 40]         = g[i];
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
    always_ff @(posedge clk) for (int i = 0; i < 2; i++) if (step && wsel == i[0]) out[i] <= f_next;
    assign flit = out[rsel];
endmodule
`default_nettype wire
