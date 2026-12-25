// hbf_therm: thermal states of a channel and light throttling (9.2, TTTEMP and TMON in 5.9.2).
//
//   normal --tj >= LTT--> light --tj >= STT--> severe        any state --tj >= shutdown threshold--> shutdown
//      ^--tj <= RTT------  ^--tj < LTT-------                                       (stays until reset)
//
// Where severe throttling ends (LTT) is only in figure 36 of the specification.
//
// Light: the stack should deliver what the cooling allows, not a fixed low rate. A controller sets the share of the
// full rate so that tj stays at LTT. Once per period, with e = tj - LTT:
//     sum   = sum - cfg_step * e + (1 - sum) / 512
//     share = sum - cfg_prop * e                                       both kept between 0 and 1
//   gap between two senses = cfg_gap_min / share, planes that may program at a time = cfg_max_prog * share
// The part with cfg_prop is needed: at full rate the stack takes only some 14 ms from LTT to STT, and a sum alone
// overshoots. The last term makes the 16 channels, which all see the same temperature but regulate for themselves,
// end up with the same share, also after one of them had a reset. With cfg_step >= 128 it never outweighs one step of
// temperature: tj then settles 0.5 C above LTT at every share. The gap spreads the senses evenly, because a stack that
// reads in bursts with pauses of milliseconds gets less through at the same temperature.
//
// Temperatures are in steps of 0.5 C from 0 C; TTTEMP counts from 60 C, 120 is added in here.
`default_nettype none
module hbf_therm
    import hbf_mgt_pkg::*;
(
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cold,           // the first reset since power-up (`first` of hbf_channel, not the `cold` of
                                                // hbf_boot): forget CES
    input  wire                 armed,          // the start is over (run or fatal of hbf_boot): from now on CATTRIP may
                                                // rise (7.4, note). It may fall again, as run does in a stop
    input  wire  [7:0]          tj,             // hottest sensor of the stack, may come from another clock domain. A new
                                                // value at least every ms. One sensor has to be at the hottest place: in
                                                // the lowest flash die, 2 to 3 mm behind the edge at the compute die. At the
                                                // far edge it is some 20 C colder (calculated, model/heat.py)

    input  wire  [23:0]         cfg_tttemp,     // register TTTEMP: {severe on, STT, light on, LTT, 0, RTT}
    input  wire  [7:0]          cfg_shut,       // shutdown at this tj; 0: never
    input  wire  [23:0]         cfg_period,     // cycles between two steps of the controller. A step takes 40: with a shorter
                                                // period those that come meanwhile are left out. 0 counts as 1
    input  wire  [7:0]          cfg_step,       // share per 0.5 C and period, in 1/65536
    input  wire  [7:0]          cfg_prop,       // share per 0.5 C, in 1/1024
    input  wire  [15:0]         cfg_gap_min,    // cycles between two senses at full rate (21 = 195 GB/s)
    input  wire  [15:0]         cfg_gap_max,    // largest gap in light throttling
    input  wire  [7:0]          cfg_max_prog,   // planes that may program at a time at full rate

    output logic [15:0]         thr_gap,        // to cfg_thr_gap of hbf_rd_core; 0 in normal state
    output logic [7:0]          thr_max_prog,   // to cfg_max_prog of hbf_wr_core
    output logic                light,          // TMON.LTMS
    output logic                severe,         // to thr_severe of hbf_rd_core, cfg_severe of hbf_wr_core; also in shutdown
    output logic                cattrip,        // pin
    output logic                shutdown,       // take the link down; counts as stop_req for hbf_boot
    output logic                ces,            // TMON.CES: cattrip was high since power-up; survives resets
    input  wire                 ces_clr,        // pulse: the host has cleared it
    output logic [7:0]          st_tj,          // for registers and logs: temperature as used in here
    output logic [15:0]         st_share,       // share of the full rate that is allowed, 65535 = all

    output logic                he_valid,       // event EV_HEAT: code = new state 0..3, page[7:0] = tj
    input  wire                 he_ready,
    output event_t              he_event
);
    localparam logic [15:0] FULL    = '1;       // share 1
    localparam int          LEAK_LG = 9;
    localparam int          DIV_N   = 32;       // one bit of the gap per cycle

    // ------------------------------------------------------------ temperature: valid when seen twice
    logic [7:0]         tj_1, tj_2, tj_3;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)              st_tj <= '0;
        else if (tj_2 == tj_3)   st_tj <= tj_3;
    always_ff @(posedge clk) {tj_1, tj_2, tj_3} <= {tj, tj_1, tj_2};

    // ------------------------------------------------------------ thresholds, one register behind st_tj
    logic               over_ltt, over_stt, over_shut, under_rtt;
    logic               on_light, on_severe;
    function automatic logic [7:0] from60(input logic [6:0] v);
        return 8'd120 + 8'(v);
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {over_ltt, over_stt, over_shut, under_rtt, on_light, on_severe} <= '0;
        else begin
            on_severe <= cfg_tttemp[23];
            on_light  <= cfg_tttemp[15];
            over_stt  <= st_tj >= from60(cfg_tttemp[22:16]);
            over_ltt  <= st_tj >= from60(cfg_tttemp[14:8]);
            under_rtt <= st_tj <= from60(cfg_tttemp[6:0]);
            over_shut <= cfg_shut != '0 && st_tj >= cfg_shut;
        end

    // ------------------------------------------------------------ states
    typedef enum logic [1:0] {NORMAL, LIGHT, SEVERE, SHUT} state_t;
    state_t             st, told;
    logic               first;                  // the first cycle after a reset
    logic               awake;                  // armed has been 1 since the reset
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= NORMAL;
            told     <= NORMAL;
            he_valid <= 1'b0;
            cattrip  <= 1'b0;
            first    <= 1'b1;
            awake    <= 1'b0;
        end else begin
            first <= 1'b0;
            awake <= awake || armed;
            unique case (st)
                NORMAL:  if (on_severe && over_stt)     st <= SEVERE;
                         else if (on_light && over_ltt) st <= LIGHT;
                LIGHT:   if (on_severe && over_stt)     st <= SEVERE;
                         else if (!on_light || under_rtt && !over_ltt) st <= NORMAL;
                SEVERE:  if (!on_severe || !over_stt && (on_light ? !over_ltt : under_rtt)) st <= on_light ? LIGHT : NORMAL;
                default: ;                      // SHUT
            endcase
            if (over_shut) st <= SHUT;
            cattrip <= awake && (st == SEVERE || st == SHUT);
            // the log may be slow: it hears of the state that is reached, not of all in between
            if (he_ready) he_valid <= 1'b0;
            if (!he_valid && told != st) begin
                he_valid <= 1'b1;
                told     <= st;
            end
        end
    assign light    = st == LIGHT;
    assign severe   = st == SEVERE || st == SHUT;
    assign shutdown = st == SHUT;

    always_ff @(posedge clk) begin
        if (!he_valid) begin
            he_event           <= '0;
            he_event.kind      <= EV_HEAT;
            he_event.code      <= 4'(st);
            he_event.page[7:0] <= st_tj;
        end
        // no reset: only power-up and the host clear it
        if (first && cold) ces <= 1'b0;
        else if (cattrip)  ces <= 1'b1;
        else if (ces_clr)  ces <= 1'b0;
    end

    // ------------------------------------------------------------ light throttling, step by step
    logic [23:0]        timer;
    logic [5:0]         n;                      // 0: rest
    logic signed [8:0]  e;
    logic signed [17:0] ma;                     // one multiplier for the three products
    logic [7:0]         mb;
    logic signed [25:0] mp;
    logic [15:0]        sum, share;
    logic [16:0]        rest;                   // of the division
    logic [31:0]        quo;
    localparam logic [5:0] N_SUM = 6'd3, N_SHARE = 6'd4, N_PROG = 6'd6, N_DIV = 6'd7, N_END = 6'(7 + DIV_N);

    function automatic logic [15:0] limited(input logic signed [26:0] x);
        return x < 0 ? '0 : x > 27'(signed'({1'b0, FULL})) ? FULL : x[15:0];
    endfunction
    wire [16:0]         part = {rest[15:0], quo[31]};           // next bit of the numerator comes in
    wire                fits = part >= {1'b0, share};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            timer        <= '0;
            n            <= '0;
            sum          <= FULL;
            share        <= FULL;
            thr_gap      <= '0;
            st_share     <= FULL;
        end else if (st == NORMAL) begin        // light throttling begins with the full rate
            timer    <= '0;
            n        <= '0;
            sum      <= FULL;
            share    <= FULL;
            thr_gap  <= '0;
            st_share <= FULL;
        end else if (st == LIGHT || n != '0) begin          // nothing to regulate while all traffic is blocked
            timer <= {1'b0, timer} + 1'b1 >= {1'b0, cfg_period} ? '0 : timer + 1'b1;
            if (n != '0)            n <= n == N_END ? '0 : n + 1'b1;
            else if (timer == '0)   n <= 6'd1;
            if (n == N_SUM)         sum   <= limited(27'(signed'({1'b0, sum})) + 27'(signed'({1'b0, (FULL - sum) >> LEAK_LG})) - 27'(mp));
            if (n == N_SHARE)       share <= limited(27'(signed'({1'b0, sum})) - (27'(mp) <<< 6));
            if (n == N_END) begin
                st_share <= share;
                // share = 0 gives a quotient of all ones
                thr_gap  <= quo > 32'(cfg_gap_max) ? cfg_gap_max : quo[15:0];
            end
        end

    always_ff @(posedge clk) begin
        e  <= 9'(signed'({1'b0, st_tj})) - 9'(signed'({1'b0, from60(cfg_tttemp[14:8])}));
        ma <= n == N_SHARE + 6'd1 ? 18'(share) + 18'd1 : 18'(e);
        mb <= n == N_SHARE + 6'd1 ? cfg_max_prog : n == 6'd1 ? cfg_step : cfg_prop;
        mp <= 26'(ma) * 26'(signed'({1'b0, mb}));
        if (n == N_PROG) begin
            rest <= '0;
            quo  <= {cfg_gap_min, 16'd0};
        end else begin
            rest <= fits ? part - {1'b0, share} : part;
            quo  <= {quo[30:0], fits};
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                 thr_max_prog <= '0;
        else if (st == NORMAL)      thr_max_prog <= cfg_max_prog;
        else if (n == N_DIV)        thr_max_prog <= mp[23:16] == '0 && cfg_max_prog != '0 ? 8'd1 : mp[23:16];   // never none at all
endmodule
`default_nettype wire
