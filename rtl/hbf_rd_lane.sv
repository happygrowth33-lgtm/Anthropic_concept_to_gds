// hbf_rd_lane: the reader of one of the four AXI ports of an HBF channel, control and data together.
//
// The control is a hard macro of the layout (hbf_rd_lane_ctl). The page buffer stands at the edge towards the
// flash, the taker 3 mm away behind the first FP4 tile, so WAY registers lie between them and a small FIFO
// ends the way. Same ports as before the two were cut apart.
//
// Each beat of a page has a status of its own (Table 12). A page is judged once, when its last beat is in, and its
// worst beat counts:
//   lost    a final error: ev_fatal with this status. The page is delivered all the same, but must not be used.
//   later   the base die cannot deliver now, for example while the page is written again. The whole page is asked for
//           once more every 2**LATER_LG cycles, from the first read level on: it may hold other data by then.
//   retry   the page needs the next read level: asked for again at once, lost when that did not help seven times.
//   good    the only verdict that can report ev_refresh, when a beat had to be corrected.
// When no page has ended for 2**ROUNDS_LG such rounds the flash has stopped: all pages for later are lost in that round
// and new ones at their first "later", until a page ends in another way or the lane is empty. A retry is no end, so
// that a page that gets "later" and "retry" in turns ends as well.
//
// A lane owns every fourth 4 KiB page of the channel, hence its own banks, so
// the four lanes share nothing and one lane is the unit to harden.
`default_nettype none
module hbf_rd_lane #(
    parameter int BANK_LG = 4,          // banks owned by the lane: 16 of 64 per channel
    parameter int SLOT_LG = 6,          // page slots: 64 x 4 KiB = 256 KiB per lane; above 6 needs cfg_burst
    parameter int WIN     = 8,          // pages the scheduler looks ahead over
    parameter int PAGE_W  = 22,         // lane-local page index
    parameter int LATER_LG  = 12,       // 4 us; programming a page takes 50 to 200, an erase 1,000 to 3,000
    parameter int WAY       = 4,        // registers between page buffer and taker, in both directions
    parameter int ROUNDS_LG = 15        // 134 ms without the end of a page: give up all that is asked for
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [1:0]          lane_id,        // strap, position in the 4-way page interleave
    input  wire                 cfg_burst,      // 1: one 64-beat burst, 0: 64 single reads

    // command
    input  wire                 cmd_valid,
    output logic                cmd_ready,
    input  wire  [PAGE_W-1:0]   cmd_page,       // first page
    input  wire  [15:0]         cmd_groups,     // G >= 1
    input  wire  [SLOT_LG:0]    cmd_grp_pages,  // P, 1..2**SLOT_LG
    input  wire  [7:0]          cmd_replay,     // R >= 1

    // AXI AR (HBF profile widths: 14b ID, 36b address, 9b user)
    output logic                ar_valid,
    input  wire                 ar_ready,
    output logic [13:0]         ar_id,
    output logic [35:0]         ar_addr,
    output logic [7:0]          ar_len,
    output logic [8:0]          ar_user,

    // AXI R
    input  wire                 r_valid,
    output logic                r_ready,
    input  wire  [13:0]         r_id,
    input  wire  [511:0]        r_data,
    input  wire  [8:0]          r_user,

    // page buffer: one write port, one read port, 1-cycle read latency
    output logic                buf_we,
    output logic [SLOT_LG+5:0]  buf_waddr,
    output logic [511:0]        buf_wdata,
    output logic                buf_re,
    output logic [SLOT_LG+5:0]  buf_raddr,
    input  wire  [511:0]        buf_rdata,

    // weights, in order
    output logic                w_valid,
    input  wire                 w_ready,
    output logic [511:0]        w_data,

    // events, one cycle each
    output logic                ev_fatal,       // page lost, data must not be used
    output logic                ev_refresh,     // data fine, block needs a refresh
    output logic [3:0]          ev_code,
    output logic [PAGE_W-1:0]   ev_page
);
    localparam int QR = 2, F_LG = 6;    // the FIFO at the taker has 64 places; 11 + QR + 2 * WAY would do for a word per cycle
    logic l_v;
    logic [511:0] l_d;
    assign r_ready = 1'b1;              // every issued page owns a slot, so the R channel never has to wait

    logic             w_pop;
    logic [WAY:0]     pv, wv;
    logic [WAY:0][511:0] wd;
`ifdef GATES
    hbf_rd_lane_ctl_gates u_ctl (
`else
    hbf_rd_lane_ctl #(.PAGE_W(PAGE_W), .SLOT_LG(SLOT_LG), .BANK_LG(BANK_LG), .WIN(WIN), .LATER_LG(LATER_LG), .ROUNDS_LG(ROUNDS_LG), .DEPTH(1 << F_LG)) u_ctl (
`endif
        .clk, .rst_n, .lane_id, .cfg_burst, .cmd_valid, .cmd_ready, .cmd_page, .cmd_groups, .cmd_grp_pages, .cmd_replay,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_id, .r_user,
        .buf_we, .buf_waddr, .buf_re, .buf_raddr, .w_pop, .ev_fatal, .ev_refresh, .ev_code, .ev_page);
    hbf_rd_lane_dp #(.QR(QR)) u_dp (.clk, .rst_n, .r_valid, .r_data, .buf_wdata, .buf_re, .buf_rdata, .l_valid(l_v), .l_data(l_d));

    // the way to the taker and back
    assign wv[0] = l_v;
    assign wd[0] = l_d;
    assign w_pop = pv[WAY];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pv <= '0;
            if (WAY > 0) wv[WAY:1] <= '0;
        end else begin
            pv <= {pv[WAY-1:0], w_valid && w_ready};
            if (WAY > 0) wv[WAY:1] <= wv[WAY-1:0];
        end
    for (genvar k = 1; k <= WAY; k++) begin : stage
        always_ff @(posedge clk) if (wv[k-1]) wd[k] <= wd[k-1];
    end

    logic [F_LG-1:0] f_wa, f_ra;
    logic            f_re;
    npu_ramfifo #(.LG(F_LG)) u_q (.clk, .rst_n, .put(wv[WAY]), .waddr(f_wa), .re(f_re), .raddr(f_ra), .valid(w_valid), .ready(w_ready));
    ram_1r1w #(.AW(F_LG), .DW(512)) u_f (.clk, .we(wv[WAY]), .waddr(f_wa), .wdata(wd[WAY]), .re(f_re), .raddr(f_ra), .rdata(w_data));
endmodule
`default_nettype wire
