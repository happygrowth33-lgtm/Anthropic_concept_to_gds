// hbf_mcu_link: the other end of the processor's wires, in the middle of the die, for all channels. One access at a time.
//
// An access ends in a bounded time: with the answer of the channel, or with an error
//   - at once, if the channel is off or in reset, does not exist, or still owes the answer to an earlier access,
//   - after LIMIT cycles without an answer. The channel then owes it: its answer is thrown away when it comes, and only then the channel is asked again.
// So an answer can never be taken for the one to another question, and a channel whose clock stands still costs LIMIT cycles once.
//
// What comes up is taken like a level from another clock, as hbf_die_aon does it: for the farthest channel the way takes longer than half a cycle.
// Every bit lasts 2**UP_LG cycles and is looked at one cycle after the first sight of its beginning: at least one cycle away from both its edges.
//
// An access takes, in cycles of the reference clock, 18 (write 50) down, about 10 in the channel and 2**UP_LG x 36 (write 4) up.
`default_nettype none
module hbf_mcu_link
    import hbf_mcu_pkg::*;
#(
    parameter int NCH   = 16,
    parameter int UP_LG = 2,                            // as in hbf_mcu_ch
    parameter int LIMIT = 2048,
    localparam int CH_W = NCH > 1 ? $clog2(NCH) : 1
) (
    input  wire                 clk,                    // reference clock
    input  wire                 rst_n,                  // always-on reset, the same as in the channels: one side alone must never be reset
    // one access; all stands until done
    input  wire                 valid,
    output logic                done,                   // one cycle, with rdata, late and err
    input  wire                 write,
    input  wire  [4:0]          ch,                     // a number too large is refused
    input  wire  [AD_W-1:0]     addr,                   // word
    input  wire  [31:0]         wdata,
    output logic [31:0]         rdata,                  // 0 if anything went wrong
    output logic                late,                   // no answer, or refused: the registers have not been asked, or nobody knows
    output logic                err,                    // the channel has answered: no such register, or it is off
    // channels
    input  wire  [NCH-1:0]      on,                     // may be spoken to (hbf_rst)
    output logic [NCH-1:0]      dn,                     // falling edge
    input  wire  [NCH-1:0]      up,
    output logic [NCH-1:0]      irq,                    // level of the channel's interrupt, as far as it has told
    output logic [NCH-1:0]      owes,
    input  wire  [NCH-1:0]      forget                  // the program is sure that an answer will never come
);
    localparam int DN_MAX = 1 + 1 + AD_W + 32;

    // ------------------------------------------------------------ down
    typedef enum logic [1:0] {S_IDLE, S_SEND, S_WAIT, S_DONE} st_t;
    st_t                        st;
    logic [CH_W-1:0]            c;
    logic [$clog2(DN_MAX)-1:0]  n;
    logic [DN_MAX-1:0]          d;
    logic [$clog2(LIMIT+1)-1:0] lim;
    logic                       refuse, hit, give_up;   // hit: the answer that is waited for is complete
    logic [NCH-1:0]             full;                   // an answer of this channel is complete
    logic [NCH-1:0]             f_err;
    logic [NCH-1:0]             line;
    assign refuse  = int'(ch) >= NCH || !on[c] || owes[c];
    assign c       = CH_W'(ch);
    assign hit     = st == S_WAIT && full[c];
    assign give_up = st == S_WAIT && int'(lim) == LIMIT - 1;
    assign done    = st == S_DONE;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= S_IDLE; n <= '0; lim <= '0; owes <= '0; late <= 1'b0; err <= 1'b0;
        end else begin
            owes <= owes & ~full & ~forget;
            case (st)
                S_IDLE: begin
                    n    <= write ? 6'(DN_MAX - 1) : 6'(DN_MAX - 33);
                    lim  <= '0;
                    late <= refuse;
                    err  <= 1'b0;
                    if (valid) st <= refuse ? S_DONE : S_SEND;
                end
                S_SEND: begin
                    n <= n - 1'b1;
                    if (n == '0) st <= S_WAIT;
                end
                S_WAIT: begin
                    lim <= lim + 1'b1;
                    if (hit || give_up) st <= S_DONE;
                    if (hit) err <= f_err[c];
                    else if (give_up) begin
                        late    <= 1'b1;
                        owes[c] <= 1'b1;
                    end
                end
                default: st <= S_IDLE;
            endcase
        end
    always_ff @(posedge clk)
        if (st == S_IDLE)      d <= {wdata, addr, write, 1'b1};
        else if (st == S_SEND) d <= d >> 1;
    always_comb begin
        line    = '0;
        line[c] = st == S_SEND && d[0];
    end
    always_ff @(negedge clk or negedge rst_n)
        if (!rst_n) dn <= '0;
        else        dn <= line;

    // ------------------------------------------------------------ up
    // Every channel has its own small receiver, because each may tell of its interrupt at any time; the data go into one register, for only one
    // answer is waited for.
    localparam int UP_MAX = 1 + 2 + 1 + 32;
    logic [NCH-1:0] s, data_now;
    hbf_sync #(.W(NCH)) u_up (.clk, .rst_n, .d(up), .q(s));
    for (genvar i = 0; i < NCH; i++) begin : rx
        logic                       run;
        logic [$clog2(UP_MAX)-1:0]  k;                  // number of the bit
        logic [UP_LG-1:0]           p;                  // cycles since the bit was first seen
        logic                       look;
        logic [1:0]                 kind;
        assign look        = run && p == UP_LG'(1);
        assign data_now[i] = look && int'(k) >= 4 && int'(k) < UP_MAX;
        // An answer ends one bit after its last one: there the wire rests, and the next frame can begin.
        assign full[i]     = look && !kind[1] && int'(k) == (kind[0] ? UP_MAX : 4);
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                run <= 1'b0; k <= '0; p <= '0; kind <= '0; irq[i] <= 1'b0; f_err[i] <= 1'b0;
            end else if (!run) begin
                run <= s[i];
                p   <= UP_LG'(1);                       // this cycle was number 0
                k   <= '0;
            end else begin
                p <= p + 1'b1;
                if (&p) k <= k + 1'b1;
                if (look) begin
                    if (int'(k) == 1) kind[0]  <= s[i];
                    if (int'(k) == 2) kind[1]  <= s[i];
                    if (int'(k) == 3) f_err[i] <= s[i];
                    if (int'(k) == 0 && !s[i]) run <= 1'b0;             // no beginning: a spike
                    if (full[i] || (int'(k) == 3 && kind[1])) run <= 1'b0;
                    if (int'(k) == 3 && kind[1]) irq[i] <= kind[0];
                end
            end
    end
    always_ff @(posedge clk)
        if (st == S_IDLE || give_up)            rdata <= '0;
        else if (st == S_WAIT && data_now[c])   rdata <= {s[c], rdata[31:1]};

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic armed;                                        // not the random values before the first reset
    initial armed = 1'b0;
    always @(posedge clk) if (!rst_n) armed <= 1'b1;
    a_stands: assert property (@(posedge clk) disable iff (!rst_n || !armed) valid && !done |=> valid && $stable({write, ch, addr, wdata}));
    a_rest:   assert property (@(posedge clk) disable iff (!rst_n || !armed) full != '0 |-> (full & s) == '0) else $error("the wire does not rest behind an answer");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
