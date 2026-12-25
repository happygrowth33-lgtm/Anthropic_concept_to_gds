// ucie_logphy_rx: main band receiver. Lane repair, alignment, FIFO from rx_clk to clk, descrambler.
//
// The front end cuts the wire into words at any bit position and every lane is late by its own
// amount. Each lane therefore sees a window: the word that arrives and the UI-1+2*SKEW bits before
// it. v_sh and d_sh say where in the window its word begins (0 oldest). They, dn and up come from
// clk without synchroniser: they change only while no flits are on the way.
//
// A word counts as sent if at least half of the ones expected on the valid lane are there, so
// a few wrong bits cannot bring the descrambler out of step. The FIFO is written every cycle and
// its pointer moves only with such a word. It is read as soon as the pointer has arrived:
// written at t, read at t+2T..t+3T, overwritten at t+4T. So rx_clk may gain one to two cycles during
// a gapless stretch, depending on the phase at its start, and lose any number; every silent word on
// the lanes makes up for one gained. Beyond that flits arrive broken, but none is missing: the count
// and the descrambler stay in step, and o_full reports it within a few cycles.
`default_nettype none
module ucie_logphy_rx
    import ucie_phy_pkg::*;
#(
    parameter  int SKEW    = 8,                     // lanes may be this many bits earlier or later than valid
    parameter  int FIFO_LG = 2,
    localparam int SH_W    = $clog2(UI + 2*SKEW)
) (
    input  wire              rx_clk,                // forwarded by the other die
    input  wire              clk,
    input  wire              rst_n,
    // lanes, in rx_clk
    input  wire block_t      rx_data,
    input  wire word_t       rx_vld,
    input  wire [REDS-1:0][UI-1:0] rx_red,
    // settings
    input  wire lanes_t      dn,                    // logical lanes that moved one down, one up
    input  wire lanes_t      up,
    input  wire [SH_W-1:0]   v_sh,
    input  wire [LANES-1:0][SH_W-1:0] d_sh,
    input  wire              train,                 // start the sequence again after every burst
    input  wire              seed,                  // start it now: a link begins
    input  wire              open,                  // words are flits for the adapter
    // to the adapter and to the searches
    output logic             o_valid,
    output logic             o_any,                 // the same whether open or not
    output block_t           o_block,
    output logic             o_err,                 // with o_valid: valid lane not as it should be
    output logic             o_gap,                 // training: the burst is over, GAP cycles without a word
    output logic             o_full,                // the FIFO overflows: more words waiting than it can hold
    // valid lane and clock, for the searches
    input  wire              mal_clr,
    output logic             o_mal,                 // some word was neither silence nor data since mal_clr
    output logic             o_tick                 // turns every eight cycles of rx_clk
);
    localparam int HIST  = UI - 1 + 2*SKEW;
    localparam int WIN   = UI + HIST;
    localparam int DEPTH = 1 << FIFO_LG;
    localparam int VLD_MIN = UI/4;                  // of the UI/2 ones

    // ---------------------------------------------------------------- rx_clk
    logic [1:0] clr_s;
    logic       rst_1, rx_rst_n;                    // reset ends two edges after the clock has come
    always_ff @(posedge rx_clk or negedge rst_n)
        if (!rst_n) begin
            rst_1    <= 1'b0;
            rx_rst_n <= 1'b0;
        end else begin
            rst_1    <= 1'b1;
            rx_rst_n <= rst_1;
        end

    function automatic word_t cut(input logic [WIN-1:0] w, input logic [SH_W-1:0] sh);
        for (int b = SH_W-1; b >= 0; b--) if (sh[b]) w = w >> (1 << b);
        cut = w[UI-1:0];
    endfunction

    // Are VLD_MIN of the ones there? Counted with unary numbers, bit k = "at least k", which add up in AND-OR
    // steps: behind the shifter an adder tree would be the slowest path of the module by far.
    typedef logic [VLD_MIN:0] unary_t;
    function automatic unary_t plus(input unary_t a, input unary_t b);
        plus = '0;
        for (int i = 0; i <= VLD_MIN; i++)
            for (int k = 0; i + k <= VLD_MIN; k++) plus[i+k] = plus[i+k] | (a[i] & b[k]);
    endfunction
    function automatic logic enough(input word_t w);
        unary_t [UI/2-1:0] n;
        for (int i = 0; i < UI/2; i++) n[i] = unary_t'({w[8*(i/4) + i%4], 1'b1});       // where VLD_WORD has its ones
        for (int m = UI/4; m > 0; m = m/2)
            for (int i = 0; i < m; i++) n[i] = plus(n[2*i], n[2*i+1]);
        enough = n[0][VLD_MIN];
    endfunction

    logic [WIN-1:0]  v_win;
    logic [HIST-1:0] v_hist;
    word_t           v_word;
    block_t          d_word;
    logic            here, bad;
    assign v_win  = {rx_vld, v_hist};
    assign v_word = cut(v_win, v_sh);
    assign here   = enough(v_word);
    assign bad    = v_word != VLD_WORD;
    always_ff @(posedge rx_clk) v_hist <= v_win[WIN-1:UI];

    for (genvar h = 0; h < LANES/HALF; h++) begin : g_half
        localparam int B = h*HALF;
        logic [HALF+1:0][UI-1:0] pin;               // pin[l+1] belongs to lane l, the spare ones at the ends
        assign pin = {rx_red[2*h+1], rx_data[B +: HALF], rx_red[2*h]};
        for (genvar l = 0; l < HALF; l++) begin : g_lane
            logic [WIN-1:0]  win;
            logic [HIST-1:0] hist;
            assign win = {dn[B+l] ? pin[l] : up[B+l] ? pin[l+2] : pin[l+1], hist};
            assign d_word[B+l] = cut(win, d_sh[B+l]);
            always_ff @(posedge rx_clk) hist <= win[WIN-1:UI];
        end
    end

    function automatic logic [FIFO_LG:0] gray(input logic [FIFO_LG:0] b);
        gray = b ^ (b >> 1);
    endfunction
    block_t             mem [DEPTH];
    logic [DEPTH-1:0]   mem_err;
    logic [FIFO_LG:0]   wr, wr_gray;
    always_ff @(posedge rx_clk) begin
        mem[wr[FIFO_LG-1:0]]     <= d_word;
        mem_err[wr[FIFO_LG-1:0]] <= bad;
    end
    always_ff @(posedge rx_clk or negedge rx_rst_n)
        if (!rx_rst_n) begin
            wr      <= '0;
            wr_gray <= '0;
        end else if (here) begin
            wr      <= wr + 1'b1;
            wr_gray <= gray(wr + 1'b1);
        end

    logic       mal;
    logic [3:0] div;
    always_ff @(posedge rx_clk or negedge rx_rst_n)
        if (!rx_rst_n) begin
            clr_s <= '0;
            mal   <= 1'b0;
            div   <= '0;
        end else begin
            clr_s <= {clr_s[0], mal_clr};
            mal   <= !clr_s[1] && (mal || (bad && v_word != '0));
            div   <= div + 1'b1;
        end

    // ---------------------------------------------------------------- clk
    logic [1:0]                  mal_s, tick_s;
    logic [1:0][FIFO_LG:0]       wr_s;
    logic [FIFO_LG:0]            rd, seen, left;
    logic                        pop;
    logic [$clog2(GAP+1)-1:0]    quiet;
    word_t [SEEDS-1:0]           scr;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            mal_s  <= '0;
            tick_s <= '0;
            wr_s   <= '0;
        end else begin
            mal_s  <= {mal_s[0], mal};
            tick_s <= {tick_s[0], div[3]};
            wr_s   <= {wr_s[0], wr_gray};
        end
    assign o_mal  = mal_s[1];
    assign o_tick = tick_s[1];

    always_comb for (int i = 0; i <= FIFO_LG; i++) seen[i] = ^(wr_s[1] >> i);
    assign left = seen - rd;
    assign pop  = left != '0;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rd      <= '0;
            o_any   <= 1'b0;
            o_valid <= 1'b0;
            o_err   <= 1'b0;
            o_gap   <= 1'b0;
            o_full  <= 1'b0;
            quiet   <= '0;
        end else begin
            if (pop) rd <= rd + 1'b1;
            o_any   <= pop;
            o_valid <= pop && open;
            o_err   <= pop && open && mem_err[rd[FIFO_LG-1:0]];
            o_full  <= 32'(left) >= DEPTH-1;
            o_gap   <= !pop && 32'(quiet) == GAP-1;
            if (pop)                      quiet <= '0;
            else if (32'(quiet) != GAP)   quiet <= quiet + 1'b1;
        end
    always_ff @(posedge clk) begin
        for (int l = 0; l < LANES; l++) o_block[l] <= mem[rd[FIFO_LG-1:0]][l] ^ scr[l % SEEDS];
        for (int k = 0; k < SEEDS; k++)
            if (seed || (train && o_gap)) scr[k] <= LFSR_FIRST[k];
            else if (pop)                 scr[k] <= lfsr_next(scr[k]);
    end

`ifndef SYNTHESIS
    // the crossing is safe because of this, and no simulation without metastable flip-flops shows its absence
    /* verilator lint_off SYNCASYNCNET,PROCASSINIT */
    logic started = 1'b0;                           // before the first reset the registers hold anything
    always_ff @(negedge rst_n) started <= 1'b1;
    a_gray: assert property (@(posedge rx_clk) disable iff (!rx_rst_n || !started) $countones(wr_gray ^ $past(wr_gray)) <= 1);
    /* verilator lint_on SYNCASYNCNET,PROCASSINIT */
`endif
endmodule
`default_nettype wire
