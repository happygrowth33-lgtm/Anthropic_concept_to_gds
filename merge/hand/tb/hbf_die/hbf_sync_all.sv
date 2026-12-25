// hbf_sync_all: every kind of crossing between the two clocks of the base die once, in the widths that the strip of a channel has.
// Only for the layout proof of hbf_sync* (lay/flow/hbf_sync_all.*) and its test; not a part of the die.
`default_nettype none
module hbf_sync_all #(
    parameter int QW = 45,                      // request and answer of the always-on registers
    parameter int AW = 32
) (
    input  wire             clk,                // of the link, 1 GHz
    input  wire             refclk,             // up to 200 MHz
    input  wire             por_n,              // comes at any moment
    input  wire             part_n,             // refclk: resets the part in step with clk
    output logic            rst_ref_n,
    output logic            rst_sb_n,
    output logic            rst_part_n,
    // levels and numbers, from registers in here
    input  wire  [10:0]     lc,                 // clk -> refclk
    output logic [10:0]     lc_ref,
    input  wire  [10:0]     lr,                 // refclk -> clk, behind a gate that `on` opens
    input  wire             on,
    output logic [10:0]     lr_clk,
    input  wire  [7:0]      nr,                 // refclk -> clk
    output logic [7:0]      nr_clk,
    // requests clk -> refclk and answers
    input  wire             s_valid,
    input  wire  [QW-1:0]   s_q,
    output logic            s_done,
    output logic [AW-1:0]   s_a,
    output logic            d_valid,
    output logic [QW-1:0]   d_q,
    input  wire             d_ack,
    input  wire  [AW-1:0]   d_a
);
    logic           part_q, on_q;
    logic [10:0]    lc_q, lr_q, lr_i;
    logic [7:0]     nr_q;
    always_ff @(posedge refclk or negedge rst_ref_n)
        if (!rst_ref_n) {part_q, on_q, lr_q, nr_q} <= '0;
        else            {part_q, on_q, lr_q, nr_q} <= {part_n, on, lr, nr};
    always_ff @(posedge clk or negedge rst_sb_n)
        if (!rst_sb_n) lc_q <= '0;
        else           lc_q <= lc;

    hbf_sync_rst u_por  (.clk(refclk), .arst_n(por_n),     .srst_n(1'b1),   .rst_n(rst_ref_n));
    hbf_sync_rst u_sb   (.clk(clk),    .arst_n(rst_ref_n), .srst_n(1'b1),   .rst_n(rst_sb_n));
    hbf_sync_rst u_part (.clk(clk),    .arst_n(rst_ref_n), .srst_n(part_q), .rst_n(rst_part_n));

    hbf_sync     #(.W(11)) u_lc  (.clk(refclk), .rst_n(rst_ref_n), .d(lc_q), .q(lc_ref));
    hbf_sync_iso #(.W(11)) u_iso (.on(on_q), .d(lr_q), .q(lr_i));
    hbf_sync     #(.W(11)) u_lr  (.clk(clk), .rst_n(rst_part_n), .d(lr_i), .q(lr_clk));
    hbf_sync_bus #(.W(8))  u_nr  (.s_clk(refclk), .s_rst_n(rst_ref_n), .s_d(nr_q), .d_clk(clk), .d_rst_n(rst_sb_n), .d_q(nr_clk));
    hbf_sync_req #(.QW(QW), .AW(AW)) u_rq (
        .s_clk(clk), .s_rst_n(rst_sb_n), .s_valid, .s_q, .s_done, .s_a,
        .d_clk(refclk), .d_rst_n(rst_ref_n), .d_valid, .d_q, .d_ack, .d_a);
endmodule
`default_nettype wire
