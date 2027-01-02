// brg_fdi: one UCIe module of the bridge as its protocol layer sees it: start, stop and loss of the link, the hello between the two bridges, flits out and in.
//
// Start and loss. The bridge starts the module itself: `adp_rst_n` is the reset of the adapter and of the PHY of this side. After a LinkError it stays low
// for HOLD cycles, then everything begins again. Nobody may count on what was in the adapter then, so both sides say after every start how many items they
// have received (`got`), and the sender goes on exactly there. Two hellos in each direction: the second one says that the first of the other side was seen,
// and that this side is ready: what it had to clear away is cleared.
//
// Session = the time in which the counts of both sides belong together. `old`: this side has one. It begins when a hello with `seen` comes, because then the
// other side has made up its mind, too. If one of the two has none (it was reset), the other gives up what is not confirmed (`drop`) and both count from 0.
// Only if this side cannot know that the other one had the session (not `firm`), nothing is given up: the first start was cut off, everything goes out once
// more. That is wrong if the other side is not new but has given up (`gone` in its hello). Nothing but hellos goes out before all that.
// After GIVE_UP cycles without a link this side gives up as well (`dead`).
//
// A Retrain loses nothing: the adapter repeats what was under way. Flits wait in a pair of registers, pl_trdy only moves the pointer.
`default_nettype none
module brg_fdi import brg_pkg::*; #(
    parameter int HOLD    = 256,
    parameter int GIVE_UP = 1 << 24
) (
    input  wire              clk,
    input  wire              rst_n,
    output logic             adp_rst_n,
    // FDI
    output wire              lp_valid,
    output wire              lp_irdy,
    output wire  [2047:0]    lp_data,
    input  wire              pl_trdy,
    input  wire              pl_valid,
    input  wire  [2047:0]    pl_data,
    input  wire              pl_flit_cancel,
    output wire  [3:0]       lp_state_req,
    input  wire  [3:0]       pl_state_sts,
    input  wire              pl_stallreq,
    output logic             lp_stallack,
    input  wire              pl_inband_pres,
    input  wire              pl_clk_req,
    output logic             lp_clk_ack,
    output logic             lp_wake_req,
    input  wire              pl_wake_ack,
    input  wire              pl_rx_active_req,
    output logic             lp_rx_active_sts,
    output logic             lp_linkerror,
    // flits out: what the sender of this side has for the next one
    input  wire              d_valid,
    output wire              d_ready,
    input  wire  [BODY-1:0]  d_body,
    input  wire  [6:0]       d_mark,
    input  wire  [5:0]       d_num,
    // flits in
    output wire              r_valid,
    output wire  [BODY-1:0]  r_body,
    output wire  [6:0]       r_mark,
    output wire  [5:0]       r_num,
    // counts: of the receiver of this side; of the other bridge
    input  wire  [7:0]       my_got,
    input  wire  [7:0]       my_taken,
    output logic [7:0]       p_taken,
    output logic [7:0]       p_got,
    // session
    output logic             drop,              // one cycle: the session is over
    output logic             load,              // one cycle, with p_got and p_taken: go on with item p_got
    input  wire              busy,              // the sender is not ready to go on yet
    output logic             up,
    output logic             dead,
    input  wire              again,             // start by hand
    output wire              ev_lost,           // one cycle each: the link was up and is lost; it is up again, nothing lost; .. a new session
    output wire              ev_back,
    output wire              ev_new,
    output wire  [3:0]       state
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_LINKERROR = 4'hA, ST_RETRAIN = 4'hB;
    typedef enum logic [2:0] {S_RST, S_OFF, S_WAKE, S_REQ, S_ACT, S_TRAIN, S_ERR} state_t;
    localparam int ERR_CYC = 16;                // so long the adapter may tell the PHY, and the PHY the other die
    localparam int HW = $clog2((HOLD > ERR_CYC ? HOLD : ERR_CYC) + 1);
    localparam int GW = $clog2(GIVE_UP + 1);
    state_t          st;
    logic [HW-1:0]   cnt;
    logic [GW-1:0]   down;                      // cycles without a link, or since this side gave up
    logic            stall_q, train_q, late, gave, was_up;
    logic            frozen;                    // a hello has gone out or come in: this side's `has` is known to the other one, or a decision was made with it
    logic            old, has, p_has, rxh, rxh_q, conf, h1, h2;
    logic            firm;                      // the other side has this session, too: it said so, or something other than a hello came
    logic            gone, see;                 // the last session here was given up; the hello of the other side was seen and nothing has to be cleared away
    assign late  = down == GW'(GIVE_UP);
    assign state = {old, st};
    assign lp_state_req = st == S_REQ || st == S_ACT || (st == S_TRAIN && train_q) ? ST_ACTIVE : ST_RESET;      // after a Retrain first "nothing"

    // ------------------------------------------------------------ flits in: valid one cycle after the interface, when the adapter has not taken them back
    logic            r1_v;
    logic [PAY-1:0]  r1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) r1_v <= 1'b0;
        else        r1_v <= pl_valid;
    always_ff @(posedge clk) if (pl_valid) r1 <= of_flit(pl_data);
    fhdr_t rh;
    logic  rx, first, sure;
    assign rh      = r1[BODY +: 32];
    assign rx      = r1_v && !pl_flit_cancel;
    assign first   = rx && rh.hello && !rxh;
    assign sure    = rx && rh.hello && rh.seen && !conf;
    assign r_valid = rx && !rh.hello && conf;
    assign {r_body, r_mark, r_num} = {r1[BODY-1:0], rh.mark, rh.num};

    // ------------------------------------------------------------ flits out
    logic [1:0]          n;                     // flits in the pair
    logic                wp, rp, open, room, put, get, hi, cr;
    logic [1:0][PAY-1:0] pair;
    logic [7:0]          told;                  // `taken` as it was said last
    fhdr_t               th;
    assign open    = st == S_ACT || st == S_TRAIN;
    assign room    = open && !n[1];
    assign see     = rxh_q && !busy && !drop;
    assign hi      = !h1 || (see && !h2);       // a hello
    assign d_ready = room && up;
    assign cr      = up && !d_valid && told != my_taken;        // nothing to send, but something to say
    assign put     = room && (hi || cr || (up && d_valid));
    assign th      = '{hello: hi, has: has, seen: see, got: my_got, taken: my_taken, num: hi ? {5'd0, gone} : d_num, mark: hi || !d_valid ? '0 : d_mark};
    assign get     = lp_valid && pl_trdy;
    assign lp_data = to_flit(pair[rp]);
    assign lp_valid = n != '0 && pl_state_sts == ST_ACTIVE && !stall_q && !lp_stallack;
    assign lp_irdy  = pl_state_sts != ST_RESET && !lp_stallack;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {n, wp, rp} <= '0;
        else if (st == S_RST) {n, wp, rp} <= '0;
        else begin
            n  <= n + 2'(put) - 2'(get);
            wp <= wp ^ put;
            rp <= rp ^ get;
        end
    for (genvar i = 0; i < 2; i++) begin : g_pair
        always_ff @(posedge clk) if (room && wp == 1'(i)) pair[i] <= {th, d_body};
    end

    // ------------------------------------------------------------ start and stop
    assign ev_lost = was_up && st == S_ERR && cnt == '0;
    assign ev_back = up && !was_up && has && p_has;
    assign ev_new  = up && !was_up && !(has && p_has);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= S_RST; cnt <= '0; adp_rst_n <= 1'b0; down <= '0;
            {lp_stallack, lp_clk_ack, lp_wake_req, lp_rx_active_sts, lp_linkerror, stall_q, train_q} <= '0;
            {old, has, p_has, rxh, rxh_q, conf, h1, h2, firm, gone, frozen, drop, load, up, dead, gave, was_up} <= '0;
            {p_taken, p_got, told} <= '0;
        end else begin
            {drop, load} <= '0;
            stall_q    <= pl_stallreq;
            train_q    <= st == S_TRAIN;
            lp_clk_ack <= pl_clk_req;
            if (stall_q && pl_stallreq && !lp_stallack) lp_stallack <= 1'b1;
            else if (!pl_stallreq)                      lp_stallack <= 1'b0;
            if (st != S_RST && st != S_OFF) lp_rx_active_sts <= pl_rx_active_req;
            if (again && st != S_RST && st != S_ERR) lp_linkerror <= 1'b1;
            if (st == S_ERR) cnt <= cnt + 1'b1;
            case (st)
                S_RST:   if (cnt < HW'(HOLD)) cnt <= cnt + 1'b1;
                         else if (!busy && !drop && !(late && !gave)) begin adp_rst_n <= 1'b1; st <= S_OFF; end      // first the sender comes to rest
                S_OFF:   if (pl_state_sts == ST_RESET && pl_inband_pres && pl_clk_req) begin lp_wake_req <= 1'b1; st <= S_WAKE; end
                S_WAKE:  if (pl_wake_ack) st <= S_REQ;
                S_REQ:   if (pl_state_sts == ST_RETRAIN)                         st <= S_TRAIN;
                         else if (pl_state_sts == ST_ACTIVE && pl_rx_active_req) st <= S_ACT;
                S_ACT:   if (pl_state_sts == ST_RETRAIN) st <= S_TRAIN;
                S_TRAIN: if (pl_state_sts == ST_ACTIVE)  st <= S_ACT;
                S_ERR:   if (cnt >= HW'(ERR_CYC)) begin adp_rst_n <= 1'b0; cnt <= '0; st <= S_RST; end
                default: st <= S_RST;
            endcase
            if (st != S_RST && st != S_ERR && (pl_state_sts == ST_LINKERROR || (late && frozen && !up))) begin
                st  <= S_ERR;                   // lost; or the two sides do not find together although the module works: from the beginning
                cnt <= '0;
                up  <= 1'b0;
            end
            // ---- hello
            rxh_q <= rxh;
            if (!frozen) has <= old;
            if (put) begin
                told <= my_taken;
                if (hi) begin
                    {h1, frozen} <= '1;
                    if (see) h2 <= 1'b1;
                end
            end
            if (first) begin
                {rxh, frozen} <= '1;
                p_has <= rh.has || !(firm || rh.num[0]);
                if (has && !rh.has && (firm || rh.num[0])) {drop, old} <= 2'b10;
            end
            if (sure) begin
                {conf, old, load} <= '1;
                gone  <= 1'b0;
                p_got <= rh.got;
            end
            if (sure || r_valid) p_taken <= rh.taken;
            if (r_valid || (sure && has && rh.has)) firm <= 1'b1;
            else if (!old || drop)                  firm <= 1'b0;
            if (conf && h2 && !busy && !drop && !load && open) up <= 1'b1;
            if (up) was_up <= 1'b1;
            if (st == S_RST) begin
                {rxh, rxh_q, conf, h1, h2, frozen, up, was_up, lp_stallack, lp_wake_req, lp_rx_active_sts, lp_linkerror} <= '0;
                has <= old;
            end
            // ---- too long without a link: give up, but not in the middle of a hello. After that the time counts for the next try
            down <= up || (late && (gave || (!frozen && !busy && !drop))) ? '0 : late ? down : down + 1'b1;
            if (up) {dead, gave} <= '0;
            else if (late && !gave && !frozen && !busy && !drop) begin
                {drop, dead, gave} <= '1;
                {old, has}         <= '0;
                gone               <= gone || old;
            end
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic armed;                                // assertions count from the first reset on, not on the random values before it
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    a_order: assert property (@(posedge clk) disable iff (!rst_n || !armed) rx && !rh.hello |-> conf);      // hellos come before everything else
    a_pair:  assert property (@(posedge clk) disable iff (!rst_n || !armed) n <= 2'd2);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
