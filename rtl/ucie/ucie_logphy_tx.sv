// ucie_logphy_tx: main band transmitter. Bytes to lanes, scrambler, lane repair, one register.
//
// i_go says that i_data is a flit; without it the lanes are silent. With pat set the module
// sends the training pattern instead, BURST words of the bare scrambler sequence and silence
// up to PERIOD, and starts the sequence again in every silence.
`default_nettype none
module ucie_logphy_tx
    import ucie_phy_pkg::*;
(
    input  wire              clk,
    input  wire              rst_n,
    input  wire              i_go,
    input  wire [FLIT_W-1:0] i_data,
    input  wire              pat,
    input  wire              seed,                  // start the sequence again: a link begins
    input  wire lanes_t      dn,                    // logical lanes moved one down, one up
    input  wire lanes_t      up,
    output block_t           tx_data,
    output word_t            tx_vld,
    output logic [REDS-1:0][UI-1:0] tx_red
);
    logic [$clog2(PERIOD)-1:0]   pos;
    logic                        burst;             // this cycle carries a word of the pattern
    word_t [SEEDS-1:0]           scr;               // next 32 bits of the eight sequences
    block_t                      din, lane;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                             pos <= '0;
        else if (!pat || 32'(pos) == PERIOD-1)  pos <= '0;
        else                                    pos <= pos + 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) burst <= 1'b0;
        else        burst <= pat && 32'(pos) < BURST;

    always_ff @(posedge clk)
        for (int k = 0; k < SEEDS; k++)
            if (seed || (pat && !burst)) scr[k] <= LFSR_FIRST[k];
            else if (i_go || burst)      scr[k] <= lfsr_next(scr[k]);

    assign din = to_lanes(i_data);
    always_comb
        for (int l = 0; l < LANES; l++)
            lane[l] = (din[l] & {UI{i_go}}) ^ (scr[l % SEEDS] & {UI{i_go || burst}});

    // Pin p carries lane p, or p+1 where lanes moved down, or p-1 where they moved up. A pin that
    // nobody uses any more is bad and stays silent.
    for (genvar h = 0; h < LANES/HALF; h++) begin : g_half
        localparam int B = h*HALF;
        logic [HALF+1:0][UI-1:0] ln;                // ln[p+1] is lane p
        logic [HALF-1:0]         above, below, same;
        assign ln    = {UI'(0), lane[B +: HALF], UI'(0)};
        assign above = dn[B +: HALF] >> 1;
        assign below = up[B +: HALF] << 1;
        assign same  = ~(dn[B +: HALF] | up[B +: HALF]);
        always_ff @(posedge clk) begin
            for (int p = 0; p < HALF; p++)
                tx_data[B+p] <= (ln[p+2] & {UI{above[p]}}) | (ln[p] & {UI{below[p]}}) | (ln[p+1] & {UI{same[p]}});
            tx_red[2*h]   <= lane[B]        & {UI{dn[B]}};
            tx_red[2*h+1] <= lane[B+HALF-1] & {UI{up[B+HALF-1]}};
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) tx_vld <= '0;
        else        tx_vld <= VLD_WORD & {UI{i_go || burst}};
endmodule
`default_nettype wire
