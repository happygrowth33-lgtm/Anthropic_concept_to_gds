// hbf_rd_lane_dp: the 512 data bits of a read lane at its page buffer. Registers only, nothing is decided here.
//
// port -> 2 registers -> page buffer -> QR registers -> on to a FIFO beside the taker. The control
// (hbf_rd_lane_ctl) counts the free places of that FIFO, so nothing on this way ever waits.
`default_nettype none
module hbf_rd_lane_dp #(
    parameter int QR = 2                // registers behind the page buffer: one at the memory, one at the edge of the block
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          r_valid,
    input  wire  [511:0] r_data,
    output logic [511:0] buf_wdata,     // two cycles after r_data, together with buf_we of the control
    input  wire          buf_re,
    input  wire  [511:0] buf_rdata,     // the cycle after buf_re
    output logic         l_valid,
    output logic [511:0] l_data
);
    logic         r1_v;
    logic [511:0] r1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) r1_v <= 1'b0;
        else        r1_v <= r_valid;
    always_ff @(posedge clk) begin
        if (r_valid) r1        <= r_data;
        if (r1_v)    buf_wdata <= r1;
    end

    logic [QR:0]         v;             // v[0] goes with the output of the page buffer, v[k] with register k
    logic [QR:0][511:0]  q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= {v[QR-1:0], buf_re};
    assign q[0] = buf_rdata;
    for (genvar k = 1; k <= QR; k++) begin : way
        always_ff @(posedge clk) if (v[k-1]) q[k] <= q[k-1];
    end
    assign l_valid = v[QR];
    assign l_data  = q[QR];
endmodule
`default_nettype wire
