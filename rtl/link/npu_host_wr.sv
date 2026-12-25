// npu_host_wr: write requests and write data of one port, in words of 128 bits.
//
// Writes need a small part of what the link can carry, and their wires have to pass a read lane. So an address is one word, a beat of 64 bytes
// four words, the low quarter first. There are two places for each; the sender counts them, so a word never waits here.
`default_nettype none
module npu_host_wr (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          v,
    input  wire          a,                     // an address: {id, addr, len, user} in the low 67 bits
    input  wire  [127:0] d,
    output logic         free_a,                // a place for an address, for a beat is free again
    output logic         free_w,
    output logic         aw_valid,
    input  wire          aw_ready,
    output logic [66:0]  aw,
    output logic         w_valid,
    input  wire          w_ready,
    output logic [511:0] w
);
    logic [1:0][66:0]       ad;
    logic [1:0][3:0][127:0] wd;
    logic [1:0]             af, wf, n_af, n_wf; // these places are taken
    logic                   ai, ao, wo;         // place for the next one, place whose turn it is
    logic [2:0]             wi;                 // {place, quarter}
    always_comb begin
        n_af = af; n_wf = wf;
        if (aw_valid && aw_ready)      n_af[ao] = 1'b0;
        if (w_valid && w_ready)        n_wf[wo] = 1'b0;
        if (v && a)                    n_af[ai] = 1'b1;
        if (v && !a && wi[1:0] == '1)  n_wf[wi[2]] = 1'b1;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {af, wf, ai, ao, wi, wo, free_a, free_w} <= '0;
        else begin
            {af, wf} <= {n_af, n_wf};
            free_a <= aw_valid && aw_ready;
            free_w <= w_valid && w_ready;
            if (aw_valid && aw_ready) ao <= !ao;
            if (w_valid && w_ready)   wo <= !wo;
            if (v && a)               ai <= !ai;
            if (v && !a)              wi <= wi + 1'b1;
        end
    always_ff @(posedge clk) begin
        for (int i = 0; i < 2; i++)  if (v && a && ai == i[0])      ad[i] <= d[66:0];
        for (int i = 0; i < 8; i++)  if (v && !a && wi == 3'(i))    wd[i[2]][i[1:0]] <= d;
    end
    assign aw_valid = af[ao];
    assign w_valid  = wf[wo];
    assign aw       = ad[ao];
    assign w        = wd[wo];
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_place: assert property (@(posedge clk) disable iff (!rst_n) v |-> (a ? !af[ai] : !wf[wi[2]]));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
