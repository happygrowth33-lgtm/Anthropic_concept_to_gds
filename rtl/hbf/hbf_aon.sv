// hbf_aon: what lives as long as the always-on supply: registers of table 15 for every channel, voltage list,
// "voltages are ready", READY, CATTRIP. One for the whole base die, in the reference clock.
//
//   0x000 ID, 0x004 STS, 0x008 RID, 0x010 MADDR, 0x018 PWR, 0x058 UCONFIG, 0x098 CAP, 0x200 VPR   (5.9.1)
//   vendor part:
//   0x204 address of the first voltage, 0x208 of the last one, 0x210.. the voltages in the order in which they
//   come up (7.4, 7.5): VCCE, VCCQ, VCCT, VPPH, VPPL
//   0x240 bit 0, RW: the voltages are ready. The host takes it back before it switches them off
//   0x244 state of the die: [0] READY, [1] CATTRIP, [3:2] temperature range, [4] voltages good, [5] held by RESETBD_n
//         or not started, [6] READY came without all channels, [11:8] STRAP, [14:12] CHIPID, [20:16] number of channels
//   one bit per channel: 0x248 runs, 0x24C fatal, 0x250 orderly stop is complete, 0x254 tables kept, 0x258 in reset
//   0x25C [2:0] last reset of the channel that asks, see hbf_rst
//   0x300..0x3FF state of the link, answered by hbf_sbreg, never seen here
// Every other offset reads as 0. Writes to what cannot be written have no effect.
//
// READY belongs to the whole stack: it comes when every channel runs or has reported that it cannot, and stays
// when a single channel is reset later on; which one is ready stands in its STS and in 0x248.
//
// READY and STS.RDY speak for the base die, not for the links. This is our reading of figure 31: READY comes right behind the
// core-die operations, and no training of the main band stands before it. The host takes part in that training, and one
// module that is left unconnected must not hold up the stack. So both may be 1 while a link is still down; which link is
// missing stands in the link state of its channel, 0x300.
`default_nettype none
module hbf_aon #(
    parameter int          NCH        = 16,
    parameter logic [15:0] VENDOR_ID  = 16'h0000,       // none has been assigned to us
    parameter logic [15:0] DEVICE_ID  = 16'h0001,
    parameter logic [31:0] REVISION   = 32'h0000_0001,
    parameter int          BOOT_LIMIT = 40_000_000      // cycles after which READY no longer waits for a silent channel
) (
    input  wire                     clk,                // reference clock, 100 to 200 MHz
    input  wire                     por_n,              // low when the always-on supply comes up; released with clk
    input  wire                     rst_n,              // RESETSB_n, filtered (hbf_rst)
    input  wire                     vdd_ok,             // on-die detector: the supplies behind "voltages are ready" are there;
                                                        // 1 without a detector. Low: the RAMs have lost their contents
    // pins (table 6), synchronised
    // STRAP and CHIPID: every RESETSB_n takes them over anew, like a power-up; through RESETBD_n and while the die runs they
    // stay as they were taken over (table 6, note 3 leaves it open).
    input  wire  [3:0]              strap,
    input  wire  [2:0]              chipid,
    output logic                    ready,
    output logic                    cattrip,
    output logic [1:0]              temp_range,         // 0 normal, 1 light throttling, 2 severe, 3 shutdown (4.1)

    // registers: one request at a time from every channel, already in clk (hbf_sync_req)
    input  wire  [NCH-1:0]          rq_valid,           // stands until rq_ack
    input  wire  [NCH-1:0]          rq_we,
    input  wire  [NCH-1:0][11:0]    rq_addr,            // byte offset
    input  wire  [NCH-1:0][31:0]    rq_wdata,
    output logic [NCH-1:0]          rq_ack,             // one cycle, with rq_rdata
    output logic [31:0]             rq_rdata,

    // hbf_rst, same clock
    output logic                    volt_ok,            // the host has said so, and the detector agrees
    input  wire                     bd_off,             // RESETBD_n holds the whole die, or it has never been started
    input  wire  [NCH-1:0]          ch_off,             // channel cut off or in reset: what it says does not count
    input  wire  [NCH-1:0]          ch_rst_n,           // its reset
    input  wire  [NCH-1:0][2:0]     cause,              // last reset of a channel

    // channels, levels, synchronised to clk one by one (hbf_base_die_ch)
    input  wire  [NCH-1:0]          run,
    input  wire  [NCH-1:0]          fatal,
    input  wire  [NCH-1:0]          stopped,            // BUCSTS.SHST = 2: orderly stop is complete
    input  wire  [NCH-1:0]          tables_ok,
    input  wire  [NCH-1:0]          awake,              // out of reset for so long that it has cleared what `lived` speaks of
    input  wire  [NCH-1:0]          ch_cattrip,
    input  wire  [NCH-1:0]          light,
    input  wire  [NCH-1:0]          shutdown,
    output logic [NCH-1:0]          cold,               // the tables in the RAMs of the channel are not valid. Changes only while ch_rst_n
                                                        // is low; the channel looks at it when it has come out of the reset
    /* verilator lint_off SYNCASYNCNET */               // low, it also resets a synchroniser, see hbf_base_die_ch
    output logic [NCH-1:0]          lived               // it has been awake since the supplies came up: what outlives a reset (LOCKOUT,
                                                        // CES, the logs) is its own. Before that it holds anything and must be cleared
    /* verilator lint_on SYNCASYNCNET */
);
    // ------------------------------------------------------------ contents that never change
    // Case 1 of table 18. Format of 7.5: tens, ones, tenths, hundredths, 8 bits each. The order keeps the
    // rules of 7.4: VCCE before VCCQ before VCCT, VPPH and VPPL last, VPPH above VPPL.
    localparam int VOLTS = 5;
    localparam logic [31:0] V_CCE = 32'h00_02_05_00, V_CCQ = 32'h00_01_02_00, V_CCT = 32'h00_00_07_05,
                            V_PPH = 32'h01_02_00_00, V_PPL = 32'h00_05_00_00;
    localparam logic [11:0] A_VSTART  = 12'h204;
    localparam logic [11:0] A_VOLT    = 12'h210;
    localparam logic [31:0] VPR       = {16'(A_VSTART), 16'(VOLTS)};
    localparam logic [31:0] UCONFIG   = {16'd0, 8'h04, 6'd0, 2'b10};            // 32 GT/s, four AXI ports
    // resets: bit t = BUCR type t is there; bursts of 64 to 4096 bytes both ways; no scratchpad
    localparam logic [31:0] CAP       = {8'd0, 4'd0, 4'b0111, 8'd0, 2'b11, 2'b11, 2'b00, 2'b00};

    // ------------------------------------------------------------ registers: every channel has its time slot
    localparam int CH_W = NCH > 1 ? $clog2(NCH) : 1;
    logic [CH_W-1:0]        turn;
    logic                   take, wr;
    logic [11:0]            addr;
    logic [31:0]            wd, rd;
    logic [NCH-1:0][31:0]   maddr, pwr;                 // stored for the host; pwr has no function behind it
    logic                   volt_bit, vdd_q;
    logic [3:0]             strap_q;
    logic [2:0]             chipid_q;
    logic                   pins_taken;
    logic                   booted, late;
    logic [NCH-1:0]         up, bad, still;             // run, fatal, stopped of the channels that count
    logic [NCH-1:0]         kept;                       // the tables have been good since the supplies came up
    logic                   hot;
    assign take = rq_valid[turn] && !rq_ack[turn];
    assign wr   = take && rq_we[turn];
    assign addr = rq_addr[turn];
    assign wd   = rq_wdata[turn];
    assign up    = run & ~ch_off;
    assign bad   = fatal & ~ch_off;
    assign still = stopped & ~ch_off;

    always_comb
        case ({addr[11:2], 2'b00})
            12'h000: rd = {DEVICE_ID, VENDOR_ID};
            // no scratchpad, registers of 5.9.2 are there, flash commands are welcome, always ready for a request like this
            12'h004: rd = {24'd0, 1'b0, !ch_off[turn], up[turn], 4'd0, 1'b1};
            12'h008: rd = REVISION;
            12'h010: rd = maddr[turn];
            12'h018: rd = pwr[turn];
            12'h01C: rd = '1;                           // no further information
            12'h058: rd = UCONFIG;
            12'h098: rd = CAP;
            12'h200: rd = VPR;
            12'h204: rd = 32'(A_VOLT);
            12'h208: rd = 32'(A_VOLT) + 32'(4 * (VOLTS - 1));
            12'h210: rd = V_CCE;
            12'h214: rd = V_CCQ;
            12'h218: rd = V_CCT;
            12'h21C: rd = V_PPH;
            12'h220: rd = V_PPL;
            12'h240: rd = 32'(volt_bit);
            12'h244: rd = {11'd0, 5'(NCH), 1'b0, chipid_q, strap_q, 1'b0, booted && late, bd_off, volt_ok, temp_range, cattrip, ready};
            12'h248: rd = 32'(up);
            12'h24C: rd = 32'(bad);
            12'h250: rd = 32'(still);
            12'h254: rd = 32'(kept);
            12'h258: rd = 32'(ch_off);
            12'h25C: rd = 32'(cause[turn]);
            default: rd = '0;
        endcase

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            turn <= '0; rq_ack <= '0; maddr <= '0; pwr <= '0; volt_bit <= 1'b0; vdd_q <= 1'b0;
            strap_q <= '0; chipid_q <= '0; pins_taken <= 1'b0;
        end else begin
            turn         <= turn == CH_W'(NCH - 1) ? '0 : turn + 1'b1;
            rq_ack       <= '0;
            rq_ack[turn] <= take;
            if (wr && addr[11:2] == 10'(12'h010 >> 2)) maddr[turn] <= {wd[31:12], 12'd0};    // whole 4 KiB; hbf_sbreg has a copy
            if (wr && addr[11:2] == 10'(12'h018 >> 2)) pwr[turn]   <= wd;
            // A supply that fails takes the host's word back: it has to be given again.
            vdd_q <= vdd_ok;
            if (vdd_q && !vdd_ok)                           volt_bit <= 1'b0;
            else if (wr && addr[11:2] == 10'(12'h240 >> 2)) volt_bit <= wd[0];
            pins_taken <= 1'b1;
            if (!pins_taken) {strap_q, chipid_q} <= {strap, chipid};
        end
    always_ff @(posedge clk) if (take) rq_rdata <= rd;
    assign volt_ok = volt_bit && vdd_ok;

    // ------------------------------------------------------------ tables of the channels
    // A reset does not touch the RAMs, so this lives from one loss of power to the next. RESETSB_n alone is no
    // loss of power; where the supplies can go away while the always-on one stays, vdd_ok has to be real.
    always_ff @(posedge clk or negedge por_n)
        if (!por_n) begin
            kept  <= '0;
            lived <= '0;
            cold  <= '1;
        end else begin
            // From the moment the supplies are in doubt a channel may still say for some cycles that its tables are good.
            if (volt_ok && !bd_off) kept <= kept | (tables_ok & ~ch_off);
            // Not only in the next reset, as `cold`: what is to be cleared is cleared from the beginning of a reset on.
            if (volt_ok && !bd_off) lived <= lived | (awake & ~ch_off);
            if (!vdd_ok || (volt_bit && wr && addr[11:2] == 10'(12'h240 >> 2) && !wd[0])) {kept, lived} <= '0;
            for (int c = 0; c < NCH; c++) if (!ch_rst_n[c]) cold[c] <= !kept[c];
        end

    // ------------------------------------------------------------ READY and CATTRIP
    localparam int B_W = $clog2(BOOT_LIMIT + 1);
    logic [B_W-1:0] boot;                               // cycles since the start
    assign late = boot == B_W'(BOOT_LIMIT);
    assign hot  = |(ch_cattrip & ~ch_off);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            boot <= '0; booted <= 1'b0; ready <= 1'b0; cattrip <= 1'b0; temp_range <= '0;
        end else begin
            if (bd_off)               boot <= '0;
            else if (!booted && !late) boot <= boot + 1'b1;
            booted     <= !bd_off && (booted || late || &(up | bad));
            ready      <= !bd_off && (ready || (booted && |up));
            cattrip    <= !bd_off && booted && hot;     // low until the start is over (7.4, note)
            temp_range <= |(shutdown & ~ch_off) ? 2'd3 : hot ? 2'd2 : |(light & ~ch_off) ? 2'd1 : 2'd0;
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic began;                                        // before that every register holds a random value
    initial began = 1'b0;
    always @(posedge clk) if (!rst_n) began <= 1'b1;
    // 9.2: the pin stays high at a shutdown, although no channel runs any more. The levels arrive a cycle apart, and CATTRIP
    // follows the end of the start by a cycle: a shutdown that is already there at that moment is judged one cycle later.
    a_trip: assert property (@(posedge clk) disable iff (!rst_n || bd_off || !began) $past(booted) && $past(temp_range, 2) == 2'd3 && temp_range == 2'd3 |-> cattrip);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
