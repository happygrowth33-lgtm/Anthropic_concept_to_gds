// hbf_die_aon: everything of the base die that runs with the reference clock, as one macro in the middle of the die: resets
// (hbf_rst), always-on registers (hbf_aon) and the synchronisers of the pins.
//
// The channels stand up to 5 mm away on both sides; the wires go through the hbf_die_band macros. Position k on a side is the
// k-th channel from the middle: channel LEFT-1-k on the left, LEFT+k on the right.
//
// What a channel samples with the reference clock leaves from flip-flops that work with the falling edge: the clock makes the
// same way as the signals, so both edges of the sampling clock keep half a period of distance, whatever the way is.
// A channel still sees every change in the cycle in which it would see it without them.
//
// What a channel says arrives two ways after the clock edge it was said with: for the farthest one the wires alone take about 7 ns at
// the typical corner and 9 at the slow one, and the host gives 100 to 200 MHz: that may be the next edge or the one after it, or fall
// right on one. So it is taken like a level from another clock.
// The type of a reset, the address and the data of a request stand still before their level has passed the two flip-flops, and until
// the next one. hbf_rst and hbf_aon wait much longer for everything than the two or three cycles that this takes.
`default_nettype none
module hbf_die_aon
    import hbf_die_pkg::*;
#(
    parameter int NCH        = 16,
    parameter int LEFT       = NCH / 2,                 // channels on the left
    parameter int FAR        = 8,                       // positions on a side
    parameter int T_ANSWER   = 400,                     // hbf_rst
    parameter int T_DRAIN    = 1_000_000,
    parameter int BOOT_LIMIT = 40_000_000               // hbf_aon
) (
    input  wire                 clk,                    // reference clock
    // pins of the stack and detectors on the die
    input  wire                 por_n,
    input  wire                 vdd_ok,
    input  wire                 resetsb_n,
    input  wire                 resetbd_n,
    input  wire  [3:0]          strap,
    input  wire  [2:0]          chipid,
    input  wire  [7:0]          tj,
    output logic                ready,
    output logic                cattrip,
    output logic [1:0]          temp_range,
    // left and right edge
    output all_t                l_all,
    output cmd_t [FAR-1:0]      l_cmd,
    input  rsp_t [FAR-1:0]      l_rsp,
    output all_t                r_all,
    output cmd_t [FAR-1:0]      r_cmd,
    input  rsp_t [FAR-1:0]      r_rsp
);
    logic                   s_por_n;                    // por_n, its end in step with clk
    logic                   aon_rst_n, sb_rst_n, volt_ok, bd_off, vdd_held, supplies;
    logic [3:0]             s_strap;
    logic [2:0]             s_chipid;
    logic [NCH-1:0]         rq_valid, quiet, adp_on, link_on, ch_on, phy_rst_n, adp_rst_n, link_rst_n, ch_rst_n;
    logic [NCH-1:0][1:0]    rq_type;
    logic [NCH-1:0][2:0]    cause, part_rst_n;
    logic [NCH-1:0]         aq_valid, aq_we, aq_ack;
    logic [NCH-1:0][11:0]   aq_addr;
    logic [NCH-1:0][31:0]   aq_wdata;
    logic [31:0]            aq_rdata;
    logic [NCH-1:0]         run, fatal, stopped, tables_ok, awake, trip, light, shutdown, cold, lived;

    hbf_sync_rst      u_por  (.clk, .arst_n(por_n),  .srst_n(1'b1), .rst_n(s_por_n));
    hbf_sync_rst      u_dip  (.clk, .arst_n(vdd_ok), .srst_n(1'b1), .rst_n(vdd_held));     // no dip is too short
    hbf_sync #(.W(1)) u_vdd  (.clk, .rst_n(s_por_n), .d(vdd_held), .q(supplies));
    hbf_sync #(.W(7)) u_pins (.clk, .rst_n(s_por_n), .d({strap, chipid}), .q({s_strap, s_chipid}));

    hbf_rst #(.NCH(NCH), .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN)) u_rst (.clk, .por_n(s_por_n), .resetsb_n, .resetbd_n, .volt_ok,
        .aon_rst_n, .sb_rst_n, .bd_off, .rq_valid, .rq_type, .quiet, .part_rst_n, .adp_on, .link_on, .ch_on,
        .phy_rst_n, .adp_rst_n, .link_rst_n, .ch_rst_n, .cause);

    hbf_aon #(.NCH(NCH), .BOOT_LIMIT(BOOT_LIMIT)) u_aon (.clk, .por_n(s_por_n), .rst_n(aon_rst_n), .vdd_ok(supplies),
        .strap(s_strap), .chipid(s_chipid), .ready, .cattrip, .temp_range,
        .rq_valid(aq_valid), .rq_we(aq_we), .rq_addr(aq_addr), .rq_wdata(aq_wdata), .rq_ack(aq_ack), .rq_rdata(aq_rdata),
        .volt_ok, .bd_off, .ch_off(~ch_on), .ch_rst_n, .cause, .run, .fatal, .stopped, .tables_ok, .awake, .ch_cattrip(trip), .light, .shutdown,
        .cold, .lived);

    // ------------------------------------------------------------ to the channels
    // Resets are asserted without the clock, as in hbf_rst: when the always-on supply comes up there may be none yet.
    logic       o_aon_rst_n, o_sb_rst_n;
    logic [7:0] o_tj;
    logic [31:0] o_rdata;
    /* verilator lint_off SYNCASYNCNET */               // in the channel aon_rst_n and lived reset synchronisers, here they are data
    cmd_t [NCH-1:0] cmd;
    /* verilator lint_on SYNCASYNCNET */
    always_ff @(negedge clk or negedge s_por_n)
        if (!s_por_n) {o_aon_rst_n, o_sb_rst_n} <= '0;
        else          {o_aon_rst_n, o_sb_rst_n} <= {aon_rst_n, sb_rst_n};
    always_ff @(negedge clk) begin
        o_tj    <= tj;
        o_rdata <= aq_rdata;
    end
    for (genvar c = 0; c < NCH; c++) begin : out
        always_ff @(negedge clk or negedge s_por_n)
            if (!s_por_n) cmd[c] <= '{cold: 1'b1, default: 1'b0};
            else          cmd[c] <= '{phy_mb_rst_n: phy_rst_n[c], adp_on: adp_on[c], link_on: link_on[c], ch_on: ch_on[c], adp_rst_n: adp_rst_n[c],
                                      link_rst_n: link_rst_n[c], ch_rst_n: ch_rst_n[c], aq_ack: aq_ack[c], cold: cold[c], lived: lived[c]};
    end
    assign l_all = '{refclk: clk, aon_rst_n: o_aon_rst_n, sb_rst_n: o_sb_rst_n, tj: o_tj, aq_rdata: o_rdata};
    assign r_all = l_all;

    // ------------------------------------------------------------ sides
    rsp_t [NCH-1:0] rsp;
    for (genvar k = 0; k < FAR; k++) begin : pos
        if (k < LEFT) begin : l
            assign l_cmd[k]        = cmd[LEFT - 1 - k];
            assign rsp[LEFT-1-k]   = l_rsp[k];
        end else begin : l0
            assign l_cmd[k]        = '0;
        end
        if (k < NCH - LEFT) begin : r
            assign r_cmd[k]        = cmd[LEFT + k];
            assign rsp[LEFT+k]     = r_rsp[k];
        end else begin : r0
            assign r_cmd[k]        = '0;
        end
    end
    logic [NCH-1:0] asked, answered;                    // a request stands; it is one that has its answer
    for (genvar c = 0; c < NCH; c++) begin : in
        hbf_sync #(.W(14)) u_sync (.clk, .rst_n(aon_rst_n),
            .d({rsp[c].rq_valid, rsp[c].quiet, rsp[c].part_rst_n, rsp[c].aq_valid,
                rsp[c].run, rsp[c].fatal, rsp[c].stopped, rsp[c].tables_ok, rsp[c].awake, rsp[c].cattrip, rsp[c].light, rsp[c].shutdown}),
            .q({rq_valid[c], quiet[c], part_rst_n[c], asked[c],
                run[c], fatal[c], stopped[c], tables_ok[c], awake[c], trip[c], light[c], shutdown[c]}));
        assign rq_type[c]                         = rsp[c].rq_type;
        assign {aq_we[c], aq_addr[c], aq_wdata[c]} = {rsp[c].aq_we, rsp[c].aq_addr, rsp[c].aq_wdata};
    end
    // An answered request stands here for some cycles more. With 16 channels its turn comes too late to matter, with few it would not.
    always_ff @(posedge clk or negedge aon_rst_n)
        if (!aon_rst_n) answered <= '0;
        else            answered <= asked & (answered | aq_ack);
    assign aq_valid = asked & ~answered;
endmodule
`default_nettype wire
