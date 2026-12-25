// npu_link_events: what the four read lanes report about their pages, kept for the software: pages that could not be corrected, so that whatever was
// computed with them must not be used, and pages whose block wants a refresh.
//   0x4000 + 16 k   lane k: {pages with a request for a refresh, pages lost}, 16 bits each, they stop at 65,535; a write sets both to zero
//   0x4004 + 16 k   the last page lost: {status of the flash [31:28], page [21:0]}
//   0x4008 + 16 k   the last page whose block wants a refresh, in the same form
// The interrupt stays as long as one of the counters of lost pages is not zero.
`default_nettype none
module npu_link_events (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [3:0]          ev_v,
    input  wire  [3:0][26:0]    ev,             // {lost, status, page}
    input  wire                 clear,          // the counters of the lane in addr
    input  wire  [5:2]          addr,
    output logic [31:0]         rdata,
    output logic                irq
);
    logic [3:0]            v;
    logic [3:0][26:0]      e;
    logic [3:0][1:0][15:0] n;                   // [1] lost, [0] refresh
    logic [3:0][1:0][25:0] last;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v   <= '0;
            n   <= '0;
            irq <= 1'b0;
        end else begin
            v   <= ev_v;
            irq <= |{n[3][1], n[2][1], n[1][1], n[0][1]};
            for (int p = 0; p < 4; p++)
                for (int k = 0; k < 2; k++)
                    n[p][k] <= (clear && addr[5:4] == 2'(p) ? 16'd0 : n[p][k]) + 16'(v[p] && e[p][26] == 1'(k) && !(&n[p][k]));
        end
    always_ff @(posedge clk)
        for (int p = 0; p < 4; p++) begin
            if (ev_v[p]) e[p]             <= ev[p];
            if (v[p])    last[p][e[p][26]] <= e[p][25:0];
        end
    logic [25:0] l;
    assign l     = last[addr[5:4]][addr[2]];
    assign rdata = addr[3:2] == 2'd0 ? {n[addr[5:4]][0], n[addr[5:4]][1]} : {l[25:22], 6'd0, l[21:0]};
endmodule
`default_nettype wire
