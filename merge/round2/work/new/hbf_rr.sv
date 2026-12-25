// hbf_rr: picks one of N requests, round robin. The search starts behind the last
// request that was served, so nobody waits longer than one round.
`default_nettype none
module hbf_rr #(
    parameter int N = 32                        // a power of two
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [N-1:0]            req,
    output logic                    any,
    output logic [$clog2(N)-1:0]    idx,
    input  wire                     done,       // request done_idx has been served; idx itself if that
    input  wire  [$clog2(N)-1:0]    done_idx    // happens in the same cycle
);
    localparam int LG = $clog2(N);

    // lowest request as a tree of pairs, {found, index}
    function automatic logic [LG:0] lowest(input logic [N-1:0] r);
        logic [N-1:0]         a;
        logic [N-1:0][LG-1:0] x;
        a = r;
        x = '0;
        for (int l = 0; l < LG; l++)
            for (int i = 0; i < (N >> (l+1)); i++) begin
                x[i] = a[2*i] ? x[2*i] : (x[2*i+1] | LG'(1 << l));
                a[i] = a[2*i] | a[2*i+1];
            end
        return {a[0], x[0]};
    endfunction

    logic [N-1:0] behind;                       // the requests behind the last one served
    logic [LG:0]  lo, hi;
    assign hi  = lowest(req & behind);
    assign lo  = lowest(req);
    assign any = lo[LG];
    assign idx = hi[LG] ? hi[LG-1:0] : lo[LG-1:0];

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)    behind <= '0;
        else if (done) for (int i = 0; i < N; i++) behind[i] <= i > int'(done_idx);
endmodule
`default_nettype wire
