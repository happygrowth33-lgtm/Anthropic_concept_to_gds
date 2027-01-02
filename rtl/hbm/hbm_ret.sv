// hbm_ret: read data from word pairs back to words, one port.
//
// Pairs arrive with up to 512 bytes per cycle and leave as one 256-byte word per cycle. The
// column scheduler never has more words on their way than fit, so nothing is ever refused.
// The two RAM lanes (even and odd words) sit outside.
`default_nettype none
module hbm_ret #(
    parameter int DW = 2048,
    parameter int LG = 4,                       // word pairs, log2
    parameter int SW = 6                        // side information per pair
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 push,           // the RAMs take the data in the same cycle
    input  wire [1:0]           push_m,
    input  wire [SW-1:0]        push_s,
    output logic [LG-1:0]       waddr,
    output logic                re,
    output logic [LG-1:0]       raddr,
    input  wire [2*DW-1:0]      rdata,          // one cycle after re, stays until the next re
    output logic                q_valid,
    output logic                q_end,          // last word of its pair
    output logic                q_odd,          // the odd one
    output logic [SW-1:0]       q_s,
    output logic [DW-1:0]       q_data
);
    logic [LG:0]                    cnt;        // pairs not yet fetched
    logic [LG-1:0]                  wp, rp;
    logic [(1<<LG)-1:0][SW+1:0]     side;
    logic                           f_v;        // words left in the RAM output
    logic [1:0]                     f_m;
    logic [SW-1:0]                  f_s;
    assign re    = cnt != '0 && !(f_v && f_m == 2'b11);
    assign waddr = wp;
    assign raddr = rp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cnt     <= '0;
            wp      <= '0;
            rp      <= '0;
            f_v     <= 1'b0;
            q_valid <= 1'b0;
        end else begin
            cnt     <= cnt + (LG+1)'(push) - (LG+1)'(re);
            wp      <= wp + LG'(push);
            rp      <= rp + LG'(re);
            f_v     <= re || (f_v && f_m == 2'b11);
            q_valid <= f_v;
        end
    always_ff @(posedge clk) begin
        if (push) side[wp] <= {push_m, push_s};
        if (re)   {f_m, f_s} <= side[rp];
        else      f_m <= 2'b10;                 // even word gone, odd word left
        q_end  <= f_m != 2'b11;
        q_odd  <= !f_m[0];
        q_s    <= f_s;
        q_data <= f_m[0] ? rdata[0 +: DW] : rdata[DW +: DW];
    end
`ifndef SYNTHESIS
    // verilator lint_off SYNCASYNCNET
    a_room: assert property (@(posedge clk) disable iff (!rst_n) push |-> int'(cnt) < 1 << LG);
    a_mask: assert property (@(posedge clk) disable iff (!rst_n) push |-> push_m != '0);
    // verilator lint_on SYNCASYNCNET
`endif
endmodule
`default_nettype wire
