// hbf_mcu_mid: everything of the processor of the base die that is a circuit: start and stop of the core, its registers, the way to the registers of
// the channels, the words for the host, the download, the temperatures. It lives with the always-on part, whatever the core does.
//
// Held in reset the processor changes nothing of what the die does: no frame goes to a channel, the host reads zeros, tj and CATTRIP pass unchanged.
// It is held in reset from every RESETSB_n on until the host sets H_CTL[0], or starts by itself if STRAP[0] (!HALT) is 1. When the supply of its
// memories is lost (vdd_ok), it is held, too, the lock H_CTL[3] closes, and it starts from the ROM when the supply is back.
//
// H_CTL: [0] run, [1] do not start an image, [2] write 1: start again, [3] the program may write registers of the channels: without it, it can only
//   read them, so no wild program can reset a channel or erase a block. When the host takes it back, one write may still be on its way
// H_STS: [0] runs, [1] the watchdog has bitten since the start, [3:2] why it was started last: 0 by the reset or H_CTL[0], 1 H_CTL[2], 2 watchdog,
//   3 program; [4] a sensor is silent, [5] the program asks for CATTRIP, [6] the image in use has confirmed itself, [11:8] starts without a
//   confirmation, [15:12] starts by the watchdog, [23:16] what the program says about itself, [27:24] straps as they were taken over
//
// Registers of the program: address in the register bus of ctl_core. Whole words; a write with other strobes has no effect. Holes read as 0.
//   0x000 "MCB1"   0x004 pins {temp_range [9:8], CATTRIP 5, READY 4, STRAP [3:0]}
//   0x008 causes, level: 0 command of the host, 1 interrupt of a channel, 2 run or fatal of a channel changed, 3 heat, 4 download over, 5 failed access
//   0x00C which of them reach the core: line k of ctl_core = cause k
//   one bit per channel: 0x010 runs, 0x014 fatal, 0x018 stopped, 0x01C tables good, 0x020 may be spoken to, 0x024 light throttling, 0x028 shutdown,
//   0x02C heat alarm, 0x030 interrupt (level), 0x034 its rise, write 1 to clear, 0x038 mask for cause 1, 0x03C change of run or fatal, write 1 to
//   clear, 0x040 owes an answer; write 1: forget it
//   0x044 failed accesses: [0] no answer or refused, [1] no such register, [2] a write into its own image, write 1 to clear; [12:8] channel,
//   [31:16] how many   0x048 address
//   0x050 heat: [7:0] tj of the die, [15:8] hottest core die, [20:16] which   0x054 lift [7:0]: the channels see at least this; 0x058 [0]
//   CATTRIP: both only with 0x4845 in the upper half, so that a wild program does not stop the stack by chance. The pin follows once READY is
//   there (specification 7.4), and it is only the pin: to make the channels stop as well, take lift
//   0x05C [7:0] limit for cause 3, 0: none   0x060 silent sensors
//   0x064 = H_STS   0x068 what the program says about itself, 8 bits   0x06C write CONFIRM: this image works; DROP: it does not; AGAIN: start again
//   0x070 = H_FWR, write 1 to bit 0: cause 4 is seen   0x074 = H_CTL
//   0x080 + 4 k: core die k {turns 9, valid 8, value [7:0]}      0x100 + 4 n: word n for the host (hbf_mcu_pkg)
//   0x40_0000 + 0x4_0000 c + a: register a of channel c, through the wires of hbf_mcu_link; a hole or a channel that is off reads as 0 and is told
`default_nettype none
module hbf_mcu_mid
    import hbf_die_pkg::*;
    import hbf_mcu_pkg::*;
#(
    parameter int NCH     = 16,
    parameter int LEFT    = NCH / 2,                    // channels on the left, as in hbf_die_aon
    parameter int FAR     = 8,
    parameter int NTS     = 16,
    parameter int BANK_LG = 15,                         // bytes of an image
    parameter int UP_LG   = 2,                          // as in hbf_mcu_ch
    parameter int LIMIT   = 2048,                       // hbf_mcu_link
    parameter int LIFE    = 10_000_000,                 // hbf_mcu_heat
    localparam int AW     = BANK_LG - 2
) (
    input  wire                     clk,                // reference clock
    input  wire                     por_n,
    input  wire                     vdd_ok,
    input  wire  [3:0]              strap,              // [0] !HALT: start by itself, [1] BOOT: only readable, [2] FW_DBG: the debugger may write an image
    // heat, pins
    input  wire  [7:0]              tj,
    output logic [7:0]              tj_aon,
    input  wire  [NTS-1:0][9:0]     ts,
    input  wire                     ready,
    input  wire                     cattrip_aon,
    output logic                    cattrip,
    input  wire  [1:0]              temp_range,
    // between hbf_die_aon (a) and the bands (b), [0] left, [1] right
    input  all_t [1:0]              a_all,              // its always-on reset is the one of this block, too
    output all_t [1:0]              b_all,
    input  cmd_t [1:0][FAR-1:0]     a_cmd,
    input  rsp_t [1:0][FAR-1:0]     b_rsp,
    output logic [1:0][FAR-1:0]     b_dn,               // new wires through the bands
    input  wire  [1:0][FAR-1:0]     b_up,
    // core
    output logic                    core_rst_n,
    input  wire                     hang,
    output logic [15:0]             core_strap,
    output logic [5:0]              irq,
    input  wire                     reg_valid,
    output logic                    reg_ready,
    input  wire                     reg_write,
    input  wire  [23:0]             reg_addr,
    input  wire  [31:0]             reg_wdata,
    input  wire  [3:0]              reg_strb,
    output logic [31:0]             reg_rdata,
    // its image: one bank of its RAM
    input  wire                     c_ce,
    input  wire                     c_we,
    input  wire  [3:0]              c_be,
    input  wire  [AW-1:0]           c_a,
    input  wire  [31:0]             c_d,
    output logic [31:0]             c_q,
    // the two images
    output logic [1:0]              m_ce,
    output logic [1:0]              m_we,
    output logic [1:0][3:0]         m_be,
    output logic [1:0][AW-1:0]      m_a,
    output logic [1:0][31:0]        m_d,
    input  wire  [1:0][31:0]        m_q
);
    localparam logic [31:0] ID = 32'h3142_434D, CONFIRM = 32'h0000_600D, DROP = 32'h0000_0BAD, AGAIN = 32'h0000_5E7A;
    localparam logic [15:0] HEAT_KEY = 16'h4845;

    // ------------------------------------------------------------ resets: those of the always-on part
    logic rst_n, s_por_n, held, kept_n, kept;           // kept: vdd_ok as a level, one cycle earlier than kept_n: so the core stops in the same cycle
    assign rst_n = a_all[0].aon_rst_n;
    hbf_sync_rst u_por  (.clk, .arst_n(por_n),  .srst_n(1'b1), .rst_n(s_por_n));
    hbf_sync_rst u_dip  (.clk, .arst_n(vdd_ok), .srst_n(1'b1), .rst_n(held));       // as in hbf_die_aon: no dip is too short; low for three cycles at least
    hbf_sync     u_kept (.clk, .rst_n(s_por_n), .d(held), .q(kept));
    always_ff @(posedge clk or negedge s_por_n)
        if (!s_por_n) kept_n <= 1'b0;
        else          kept_n <= kept;

    // ------------------------------------------------------------ channels: position on a side -> number
    logic [NCH-1:0]     on, up, dn, run, fatal, stopped, tables, trip, light, shut;
    for (genvar c = 0; c < NCH; c++) begin : ch
        localparam int S = c < LEFT ? 0 : 1, K = c < LEFT ? LEFT - 1 - c : c - LEFT;
        assign up[c]      = b_up[S][K];
        hbf_sync #(.W(8)) u_level (.clk, .rst_n, .d({a_cmd[S][K].ch_on, b_rsp[S][K].run, b_rsp[S][K].fatal, b_rsp[S][K].stopped, b_rsp[S][K].tables_ok,
                                                      b_rsp[S][K].cattrip, b_rsp[S][K].light, b_rsp[S][K].shutdown}),
            .q({on[c], run[c], fatal[c], stopped[c], tables[c], trip[c], light[c], shut[c]}));
    end
    for (genvar s = 0; s < 2; s++) begin : side
        for (genvar k = 0; k < FAR; k++) begin : pos
            localparam int C = s == 0 ? LEFT - 1 - k : LEFT + k;
            if (s == 0 ? k < LEFT : k < NCH - LEFT) begin : g assign b_dn[s][k] = dn[C]; end
            else begin : none                               assign b_dn[s][k] = 1'b0; end
        end
    end

    // ------------------------------------------------------------ words for the host, download
    logic           h_we, bell, live, told, p_we, fw_over, fw_drop, fw_bad;     // told: the program has said something about itself
    logic           runs;                               // core_rst_n as a level
    logic           want;                               // the program asks for CATTRIP
    logic [NTS-1:0] silent;                             // sensors
    logic [4:0]     h_a;
    logic [31:0]    h_d, ctl, sts, fwr, p_q;
    logic           wr;                                 // an own register is written in this cycle
    logic [11:0]    a;
    logic [31:0]    d;
    hbf_mcu_win #(.FAR(FAR)) u_win (.clk, .rst_n, .a_all, .b_all, .a_cmd, .b_rsp, .h_we, .h_a, .h_d, .ctl, .sts, .fwr, .live(told),
        .p_we, .p_a(a[6:2]), .p_d(d), .p_q, .bell);
    hbf_mcu_fw #(.BANK_LG(BANK_LG)) u_fw (.clk, .rst_n, .kept_n, .lost(!kept), .start(h_we && h_a == H_FWS), .put(h_we && h_a == H_FWD), .check(h_we && h_a == H_FWC),
        .d(h_d), .result(fwr), .over(fw_over), .off(!runs), .drop(fw_drop), .open(core_strap[2]),
        .c_ce, .c_we, .c_be, .c_a, .c_d, .c_q, .c_bad(fw_bad), .m_ce, .m_we, .m_be, .m_a, .m_d, .m_q);

    // ------------------------------------------------------------ start and stop of the core
    typedef enum logic [1:0] {W_RUN, W_HOST, W_DOG, W_SELF} why_t;
    logic [2:0]     age;                                // straps are taken over once the synchroniser has them
    logic [3:0]     s_strap, off_n;                     // cycles that the core is still held
    logic           go, rom_only, open, bitten, sure, again, halt, image_q;
    logic [3:0]     tries, bites;
    logic [7:0]     says;
    why_t           why;
    hbf_sync #(.W(4)) u_strap (.clk, .rst_n, .d(strap), .q(s_strap));
    assign ctl     = {28'd0, open, 1'b0, rom_only, go};
    assign sts     = {4'd0, core_strap[3:0], says, bites, tries, 1'b0, sure, want, |silent, why, bitten, runs} & {32{live}};
    assign again   = wr && a == 12'h06C && d == AGAIN;
    assign halt    = runs && (hang || again || (h_we && h_a == H_CTL && h_d[2]));
    assign fw_drop = wr && a == 12'h06C && d == DROP;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            age <= '0; go <= 1'b0; rom_only <= 1'b0; open <= 1'b0; bitten <= 1'b0; sure <= 1'b0; tries <= '0; bites <= '0; why <= W_RUN; live <= 1'b0; told <= 1'b0;
            core_rst_n <= 1'b0; runs <= 1'b0; off_n <= '1; {core_strap[5], core_strap[3:0]} <= '0; image_q <= 1'b0;
        end else begin
            if (!(&age)) age <= age + 1'b1;
            if (age == 3'd4) begin
                core_strap[3:0] <= s_strap;
                go              <= s_strap[0];
            end
            if (h_we && h_a == H_CTL) {open, rom_only, go} <= {h_d[3], h_d[1], h_d[0]};
            core_strap[5] <= rom_only;
            // The core stands still for 15 cycles; an image that has been taken over comes to its place meanwhile.
            if (!go || !kept) begin
                off_n <= '1; why <= W_RUN; bitten <= 1'b0; bites <= '0; tries <= '0;
            end else if (halt) begin
                off_n  <= '1;
                why    <= hang ? W_DOG : again ? W_SELF : W_HOST;
                bitten <= hang;
                if (hang && !(&bites)) bites <= bites + 1'b1;
            end else if (off_n != '0) off_n <= off_n - 1'b1;
            {core_rst_n, runs} <= {2{go && kept && off_n == '0 && !halt}};
            if (!kept) {open, sure} <= '0;
            if (go && kept && off_n == 4'd1) begin
                live <= 1'b1;                           // from here on H_STS shows something
                if (!(&tries)) tries <= tries + 1'b1;
            end
            if (wr && a == 12'h068) told <= 1'b1;
            // Another image starts to count anew.
            image_q <= fwr[6];
            if (fw_drop || image_q != fwr[6]) {sure, tries} <= '0;
            else if (wr && a == 12'h06C && d == CONFIRM) {sure, tries} <= {1'b1, 4'd0};
        end
    assign {core_strap[15:6], core_strap[4]} = '0;

    // ------------------------------------------------------------ heat
    logic                   heat;
    logic [7:0]             lift, limit, top;
    logic [4:0]             who;
    logic [NTS-1:0][9:0]    seen;
    hbf_mcu_heat #(.NTS(NTS), .LIFE(LIFE)) u_heat (.clk, .rst_n, .tj, .ts, .lift, .tj_out(tj_aon), .seen, .silent, .top, .who);
    logic                   trip_p;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) trip_p <= 1'b0;
        else        trip_p <= want && ready;
    assign cattrip = cattrip_aon || trip_p;             // the program can raise it, never lower it

    // ------------------------------------------------------------ the core asks
    // The request is copied, so an access goes on to its end if the core is reset in the middle: `gone` then throws the answer away.
    typedef enum logic [1:0] {R_IDLE, R_OWN, R_LINK, R_DONE} st_t;
    st_t                st;
    logic               we, whole, gone, l_done, l_late, l_err, l_valid;
    logic               deny;                           // a write to a channel that is not allowed. Decided once, at the beginning: a write that is on
                                                        // its way goes on to its end when the host closes the lock, for a frame must not be cut off
    logic [23:0]        at;
    logic [31:0]        l_q, own, acc_a;
    logic [NCH-1:0]     c_irq, c_irq_q, rose, mask, moved, run_q, fatal_q, owes;
    logic [5:0]         cause, enable;
    logic [2:0]         bad;
    logic               miss;                           // an access to a channel has failed
    logic [4:0]         bad_ch;
    logic [15:0]        n_bad;
    logic               fw_seen;
    assign l_valid = st == R_LINK && !deny;
    assign a       = at[11:0];
    assign wr      = st == R_OWN && we && whole && at[23:12] == '0;
    assign p_we    = wr && a[11:7] == 5'b0001_0;
    hbf_mcu_link #(.NCH(NCH), .UP_LG(UP_LG), .LIMIT(LIMIT)) u_link (.clk, .rst_n, .valid(l_valid), .done(l_done), .write(we), .ch({1'b0, at[21:18]}),
        .addr(at[17:2]), .wdata(d), .rdata(l_q), .late(l_late), .err(l_err), .on, .dn, .up, .irq(c_irq), .owes,
        .forget(d[NCH-1:0] & {NCH{wr && a == 12'h040}}));
    assign reg_ready = st == R_DONE && !gone;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= R_IDLE; gone <= 1'b0; we <= 1'b0; deny <= 1'b0;
        end else begin
            gone <= st != R_IDLE && (gone || !reg_valid);
            case (st)
                R_IDLE: if (reg_valid) begin
                    st   <= reg_addr[23:22] == 2'b01 ? R_LINK : R_OWN;
                    we   <= reg_write;
                    deny <= reg_write && !(open && &reg_strb);
                end
                R_OWN:   st <= R_DONE;
                R_LINK:  if (l_done || deny) st <= R_DONE;
                default: st <= R_IDLE;
            endcase
        end
    always_ff @(posedge clk) begin
        if (st == R_IDLE)     {at, d, whole} <= {reg_addr, reg_wdata, &reg_strb};
        if (st == R_OWN)      reg_rdata <= own;
        else if (st == R_LINK) reg_rdata <= l_q & {32{l_done}};
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {enable, rose, mask, moved, run_q, fatal_q, c_irq_q, bad, bad_ch, n_bad, fw_seen, lift, want, limit, says} <= '0;
        end else begin
            c_irq_q <= c_irq;
            {run_q, fatal_q} <= {run, fatal};
            rose    <= (rose & ~(d[NCH-1:0] & {NCH{wr && a == 12'h034}})) | (c_irq & ~c_irq_q);
            moved   <= (moved & ~(d[NCH-1:0] & {NCH{wr && a == 12'h03C}})) | (run ^ run_q) | (fatal ^ fatal_q);
            fw_seen <= fw_over || (fw_seen && !(wr && a == 12'h070 && d[0]));
            bad     <= (bad & ~(d[2:0] & {3{wr && a == 12'h044}})) | {fw_bad, miss && l_err && !deny, miss && (l_late || deny)};
            if (miss) bad_ch <= {1'b0, at[21:18]};
            if ((miss || fw_bad) && !(&n_bad)) n_bad <= n_bad + 1'b1;
            if (wr) case (a)
                12'h00C: enable <= d[5:0];
                12'h038: mask   <= d[NCH-1:0];
                12'h054: if (d[31:16] == HEAT_KEY) lift <= d[7:0];
                12'h058: if (d[31:16] == HEAT_KEY) want <= d[0];
                12'h05C: limit  <= d[7:0];
                12'h068: says   <= d[7:0];
                default: ;
            endcase
            // Every start begins with a silent processor; what it has said about the heat stands until the host stops it.
            if (!runs)             {enable, mask, says} <= '0;
            if (!go) {lift, want, limit} <= '0;
        end
    assign miss  = st == R_LINK && (deny || (l_done && (l_late || l_err)));
    always_ff @(posedge clk) if (miss) acc_a <= {8'd0, at};
    assign heat  = (limit != '0 && (tj >= limit || top >= limit)) || silent != '0;
    assign cause = {bad != '0, fw_seen, heat, moved != '0, (rose & mask) != '0, bell};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) irq <= '0;
        else        irq <= cause & enable;

    always_comb begin
        own = '0;
        if (at[23:12] == '0) begin
            if (a[11:7] == 5'b0001_0) own = p_q;
            else if (a[11:7] == 5'b0000_1) own = int'(a[6:2]) < NTS ? 32'(seen[a[2 +: $clog2(NTS)]]) : '0;
            else case (a & 12'hFFC)
                12'h000: own = ID;
                12'h004: own = {22'd0, temp_range, 2'd0, cattrip, ready, core_strap[3:0]};
                12'h008: own = 32'(cause);
                12'h00C: own = 32'(enable);
                12'h010: own = 32'(run);
                12'h014: own = 32'(fatal);
                12'h018: own = 32'(stopped);
                12'h01C: own = 32'(tables);
                12'h020: own = 32'(on);
                12'h024: own = 32'(light);
                12'h028: own = 32'(shut);
                12'h02C: own = 32'(trip);
                12'h030: own = 32'(c_irq);
                12'h034: own = 32'(rose);
                12'h038: own = 32'(mask);
                12'h03C: own = 32'(moved);
                12'h040: own = 32'(owes);
                12'h044: own = {n_bad, 3'd0, bad_ch, 5'd0, bad};
                12'h048: own = acc_a;
                12'h050: own = {11'd0, who, top, tj};
                12'h054: own = 32'(lift);
                12'h058: own = 32'(want);
                12'h05C: own = 32'(limit);
                12'h060: own = 32'(silent);
                12'h064: own = sts;
                12'h068: own = 32'(says);
                12'h070: own = fwr;
                12'h074: own = ctl;
                default: ;
            endcase
        end
    end
endmodule
`default_nettype wire
