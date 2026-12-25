// tb_rst: hbf_rst and hbf_aon joined as in hbf_base_die, with the reset roots, gates and synchronisers of hbf_base_die_ch for
// NCH channels. Behind them stand a few registers that behave like a channel. The clock of a channel may stand still
// at any moment. Small, so that thousands of resets can be tried in all orders. Checked here, whatever the test does:
//   - a reset that was promised to the software or asked for by a pin takes place in every part it belongs to (`owed`)
//   - it does not begin before the answer had its time to leave
//   - a part is cut off when its reset begins, and connected only when it has ended
//   - the register that names the last reset does not speak of one that has not taken place yet
//   - a channel never believes RAMs that may have lost their contents
`timescale 1ps/1ps
`default_nettype none
module tb_rst #(
    parameter int NCH        = 3,
    parameter int T_ANSWER   = 60,
    parameter int T_DRAIN    = 800,
    parameter int BOOT_LIMIT = 4_000
) (
    input  wire  [15:0]               ref_half,         // ps
    input  wire  [NCH-1:0][15:0]      l_half,
    output logic                      refclk,
    input  wire                       por_n, resetsb_n, resetbd_n, vdd_ok,
    input  wire  [NCH-1:0]            stop,             // the PHY gives no clock
    input  wire  [NCH-1:0]            stop_mb,          // ... as long as its main band is in reset
    input  wire  [NCH-1:0]            go,               // turns: the software writes BUCR
    input  wire  [1:0]                kind,
    input  wire  [NCH-1:0]            busy,             // the commands under way do not end
    input  wire  [NCH-1:0]            good,             // the channel finds or builds good tables at its start
    input  wire                       wr_go,            // turns: access to an always-on register, by channel 0
    input  wire                       wr_we,
    input  wire  [11:0]               wr_addr,
    input  wire  [31:0]               wr_data,
    output logic                      wr_busy,
    output logic [31:0]               wr_q,
    output logic                      ready,
    output logic                      volt_ok,
    output logic                      bd_off,
    output logic [NCH-1:0]            calm,             // connected, and no request waits
    output logic [NCH-1:0]            run,
    output logic [NCH-1:0][2:0]       owed,             // {ch, link, adp}
    output logic [NCH-1:0][2:0][15:0] n_rst,            // resets as the parts have seen them
    output logic [NCH-1:0][15:0]      starts,
    output logic [NCH-1:0][15:0]      colds,            // starts that did not believe the RAMs
    output logic [NCH-1:0][15:0]      wrong             // rules broken
);
    localparam int FILTER = 21, T_CUT = 16;             // as in hbf_rst
    initial refclk = 1'b0;
    always begin #(ref_half == '0 ? 16'd2500 : ref_half) refclk = !refclk; end

    // ------------------------------------------------------------ as in hbf_base_die
    logic                s_por_n, vdd_held, supplies, aon_rst_n, sb_rst_n;
    logic [NCH-1:0]      rq_valid, quiet, adp_on, link_on, ch_on, adp_rst_n, link_rst_n, ch_rst_n, phy_mb_rst_n, tables_ok, cold;
    logic [NCH-1:0][1:0] rq_type;
    logic [NCH-1:0][2:0] cause, part_rst_n;
    logic [NCH-1:0]      aq_valid, aq_ack;
    logic [31:0]         aq_rdata;
    hbf_sync_rst      u_por  (.clk(refclk), .arst_n(por_n), .srst_n(1'b1), .rst_n(s_por_n));
    hbf_sync_rst      u_dip  (.clk(refclk), .arst_n(vdd_ok), .srst_n(1'b1), .rst_n(vdd_held));
    hbf_sync #(.W(1)) u_vdd  (.clk(refclk), .rst_n(s_por_n), .d(vdd_held), .q(supplies));
    hbf_rst #(.NCH(NCH), .T_ANSWER(T_ANSWER), .T_DRAIN(T_DRAIN)) u_rst (.clk(refclk), .por_n(s_por_n), .resetsb_n, .resetbd_n, .volt_ok,
        .aon_rst_n, .sb_rst_n, .bd_off, .rq_valid, .rq_type, .quiet, .part_rst_n, .adp_on, .link_on, .ch_on,
        .phy_rst_n(phy_mb_rst_n), .adp_rst_n, .link_rst_n, .ch_rst_n, .cause);
    hbf_aon #(.NCH(NCH), .BOOT_LIMIT(BOOT_LIMIT)) u_aon (.clk(refclk), .por_n(s_por_n), .rst_n(aon_rst_n), .vdd_ok(supplies),
        .strap('0), .chipid('0), .ready, .cattrip(), .temp_range(), .rq_valid(aq_valid), .rq_we({NCH{wr_we}}), .rq_addr({NCH{wr_addr}}),
        .rq_wdata({NCH{wr_data}}), .rq_ack(aq_ack), .rq_rdata(aq_rdata), .volt_ok, .bd_off, .ch_off(~ch_on), .ch_rst_n, .cause,
        .run, .fatal('0), .stopped('0), .tables_ok, .ch_cattrip('0), .light('0), .shutdown('0), .cold);

    logic go_q;
    initial begin go_q = 1'b0; wr_busy = 1'b0; aq_valid = '0; end
    always @(posedge refclk) begin
        go_q <= wr_go;
        if (wr_go != go_q) begin wr_busy <= 1'b1; aq_valid[0] <= 1'b1; end
        else if (aq_ack[0]) begin wr_busy <= 1'b0; aq_valid[0] <= 1'b0; wr_q <= aq_rdata; end
        if (!aon_rst_n) begin wr_busy <= 1'b0; aq_valid <= '0; end
    end

    // ------------------------------------------------------------ what the pins ask for, and when the contents of the RAMs may go
    int  low [2];
    time t_pin, t_doubt, t_off;                         // last time that a pin has asked; that the supplies were in doubt; bd_off
    initial begin low[0] = 0; low[1] = 0; t_pin = 0; t_doubt = 0; t_off = 0; end
    always @(posedge refclk) begin
        low[0] <= resetbd_n ? 0 : low[0] + 1;
        low[1] <= resetsb_n ? 0 : low[1] + 1;
        if (low[0] == FILTER + 4 || low[1] == FILTER + 4) t_pin <= $time;
    end
    wire doubt = !vdd_ok || !por_n || (aq_valid[0] && wr_we && wr_addr == 12'h240 && !wr_data[0]);
    always @(posedge doubt) t_doubt = $time;            // the last: from now on the host may switch them off
    always @(posedge bd_off) t_off = $time;
    logic began;                                        // before that every register holds a random value
    initial began = 1'b0;
    always @(posedge por_n) if ($time > 1000) began = 1'b1;
    logic log;                                          // +LOG: every request and every reset
    initial log = $test$plusargs("LOG") != 0;
    always @(bd_off, vdd_ok, doubt, volt_ok, tables_ok, cold)
        if (log) $display("%0t bd_off %b, vdd_ok %b, doubt %b, volt_ok %b, tables %b, cold %b", $time, bd_off, vdd_ok, doubt, volt_ok, tables_ok, cold);

    // RESETSB_n: the channels go first, in good order. Afterwards their registers would no longer know.
    logic [2*NCH-1:0] still_up;
    int               n_early;
    initial begin still_up = '0; n_early = 0; end
    always @(posedge refclk) still_up <= {ch_on, ch_rst_n};
    always @(negedge sb_rst_n) if (began && still_up != '0) begin
        $display("%0t RESETSB_n hits channels that are still connected or not in reset: %b", $time, still_up);
        n_early = n_early + 1;
    end

    // ------------------------------------------------------------ channels, clocks as in hbf_base_die_ch
    for (genvar c = 0; c < NCH; c++) begin : ch
        logic lclk, alive;
        initial begin lclk = 1'b0; alive = 1'b0; end
        always begin
            #(l_half[c] == '0 ? 16'd500 : l_half[c]) lclk = alive;
            #(l_half[c] == '0 ? 16'd500 : l_half[c]) lclk = 1'b0;
            alive = !stop[c] && !(stop_mb[c] && !phy_mb_rst_n[c]);
        end
        logic rst_sb_n, rst_ch_n, rst_link_n, rst_adp_n, l_adp, l_link, l_ch, c_cold;
        hbf_sync_rst u_rst_sb   (.clk(lclk), .arst_n(sb_rst_n), .srst_n(1'b1),          .rst_n(rst_sb_n));
        hbf_sync_rst u_rst_ch   (.clk(lclk), .arst_n(sb_rst_n), .srst_n(ch_rst_n[c]),   .rst_n(rst_ch_n));
        hbf_sync_rst u_rst_link (.clk(lclk), .arst_n(sb_rst_n), .srst_n(link_rst_n[c]), .rst_n(rst_link_n));
        hbf_sync_rst u_rst_adp  (.clk(lclk), .arst_n(sb_rst_n), .srst_n(adp_rst_n[c]),  .rst_n(rst_adp_n));
        hbf_sync #(.W(3)) u_part (.clk(refclk), .rst_n(aon_rst_n), .d({rst_ch_n, rst_link_n, rst_adp_n}), .q(part_rst_n[c]));
        hbf_sync u_on_ch   (.clk(lclk), .rst_n(rst_ch_n),   .d(ch_on[c]),   .q(l_ch));
        hbf_sync u_on_link (.clk(lclk), .rst_n(rst_link_n), .d(link_on[c]), .q(l_link));
        hbf_sync u_on_adp  (.clk(lclk), .rst_n(rst_adp_n),  .d(adp_on[c]),  .q(l_adp));
        hbf_sync #(.W(1), .RST(1'b1)) u_cold (.clk(lclk), .rst_n(rst_sb_n), .d(cold[c]), .q(c_cold));

        // the registers of the channel: BUCR like hbf_csr (one more request may wait); the start-up takes 100 cycles
        logic       c_req, c_wait, c_go_q, c_tables, k_req, k_tables, k_quiet, shut;
        logic [1:0] c_type, c_next, k_type;
        int         len, boot;
        always_ff @(posedge lclk or negedge rst_ch_n)
            if (!rst_ch_n) begin
                c_req <= 1'b0; c_wait <= 1'b0; c_go_q <= go[c]; len <= 0; boot <= 0; c_tables <= 1'b0; shut <= 1'b1;
            end else begin
                c_go_q <= go[c];
                if (go[c] != c_go_q) begin c_wait <= 1'b1; c_next <= c_wait && c_next > kind ? c_next : kind; end
                len <= len + 1;
                if (c_req && len == 64) begin c_req <= 1'b0; len <= 0; end
                else if (!c_req && len >= 64 && c_wait) begin
                    c_req <= 1'b1; c_type <= c_next; len <= 0;
                    c_wait <= go[c] != c_go_q;
                end
                if (boot < 100) boot <= boot + 1;
                if (boot == 99) c_tables <= good[c];
                if (l_link)                    shut <= 1'b0;
                else if (!busy[c])             shut <= 1'b1;
            end
        always_ff @(posedge lclk or negedge rst_sb_n)
            if (!rst_sb_n) begin k_req <= 1'b0; k_type <= '0; k_tables <= 1'b0; k_quiet <= 1'b0; end
            else begin
                k_req    <= c_req && l_ch;
                k_tables <= c_tables && l_ch;
                k_quiet  <= shut && l_ch && !l_link;
                if (c_req && l_ch && !k_req) k_type <= c_type;
            end
        hbf_sync #(.W(2)) u_level (.clk(refclk), .rst_n(aon_rst_n), .d({k_tables, k_tables}), .q({run[c], tables_ok[c]}));
        hbf_sync #(.W(4)) u_rq    (.clk(refclk), .rst_n(aon_rst_n), .d({k_req, k_type, k_quiet}), .q({rq_valid[c], rq_type[c], quiet[c]}));
        assign calm[c] = ch_on[c] && link_on[c] && adp_on[c] && phy_mb_rst_n[c] && !c_wait && !c_req && !rq_valid[c] && k_tables;

        // -------------------------------------------------------- the rules
        wire [2:0] part_n = {rst_ch_n, rst_link_n, rst_adp_n};
        wire [2:0] part_l = {l_ch, l_link, l_adp};
        logic      k_req_q, adp_q;
        logic [2:0] part_q;
        logic      waits [2];                           // [0] the request that will be carried out next, [1] those that came later
        time       since [2], t_last;                   // t_last: the adapter was in reset
        int        n_wrong [4];
        initial begin
            k_req_q = 1'b0; adp_q = 1'b0; part_q = '0; waits[0] = 1'b0; waits[1] = 1'b0; since[0] = 0; since[1] = 0; t_last = 0;
            n_wrong[0] = 0; n_wrong[1] = 0; n_wrong[2] = 0; n_wrong[3] = 0;
        end
        assign wrong[c] = 16'(n_wrong[0] + n_wrong[1] + n_wrong[2] + n_wrong[3] + n_early);
        always @(posedge lclk) begin
            if (adp_q && !rst_adp_n && began) begin     // a reset has begun
                if (t_off > t_last) begin waits[0] = 1'b0; waits[1] = 1'b0; end                     // by a pin
                else if (!waits[0] || $time - since[0] < 64'(T_ANSWER) * 64'(ref_half) * 2) begin
                    $display("%0t channel %0d: reset without a request (%0d), or %0d ps after it", $time, c, waits[0], $time - since[0]);
                    n_wrong[0] = n_wrong[0] + 1;
                end
                waits[0] = waits[1]; since[0] = since[1]; waits[1] = 1'b0;
            end
            if (!rst_adp_n) t_last = $time;
            if (k_req && !k_req_q) begin
                if (!waits[0])      begin waits[0] = 1'b1; since[0] = $time; end
                else if (!waits[1]) begin waits[1] = 1'b1; since[1] = $time; end
            end
            if (log && ((k_req && !k_req_q) || part_n != part_q))
                $display("%0t channel %0d: request %b type %0d, resets %b, waits %0d %0d", $time, c, k_req && !k_req_q, k_type, part_n, waits[0], waits[1]);
            k_req_q = k_req; adp_q = rst_adp_n; part_q = part_n;
        end
        for (genvar p = 0; p < 3; p++) begin : part
            time t_ask, t_end;
            initial begin t_ask = 0; t_end = 0; n_rst[c][p] = '0; end
            always @(posedge lclk) if (k_req && !k_req_q && int'(k_type) >= p) t_ask <= $time;
            always @(posedge part_n[p]) t_end = $time;
            assign owed[c][p] = part_n[p] && (t_ask > t_end || t_pin > t_end);
            always @(negedge part_n[p]) begin
                n_rst[c][p] = n_rst[c][p] + 1'b1;
                #1 if (sb_rst_n && part_l[p] && began) begin
                    $display("%0t channel %0d: part %0d is reset, but still connected", $time, c, p);
                    n_wrong[p+1] = n_wrong[p+1] + 1;
                end
            end
            always @(posedge part_l[p]) if (!part_n[p] && began) begin
                $display("%0t channel %0d: part %0d is connected, but still in reset", $time, c, p);
                n_wrong[p+1] = n_wrong[p+1] + 1;
            end
        end

        always @(cause[c]) if (began && (part_n & (cause[c] == 3'd4 ? 3'b001 : cause[c] == 3'd5 ? 3'b011 : 3'b111)) != '0) begin
            $display("%0t channel %0d: last reset %0d is told, but the resets of the parts are %b", $time, c, cause[c], part_n);
            n_wrong[0] = n_wrong[0] + 1;
        end

        // RAMs: right after a start with good tables, if this start began when the supplies were no longer in doubt.
        // A start in the ten cycles that a dip needs to be noticed is broken off, like the work of a channel that runs.
        time t_start, t_good;
        initial begin t_start = 0; t_good = 0; starts[c] = '0; colds[c] = '0; end
        always @(posedge lclk) if (rst_ch_n && boot == 99 && good[c]) t_good = t_start;
        else if (rst_ch_n && boot == 1) begin
            t_start   = $time;
            starts[c] = starts[c] + 1'b1;
            colds[c]  = colds[c] + 16'(c_cold);
            a_ram: assert (c_cold || t_good > t_doubt || $time - t_doubt < 20 * 64'(ref_half)) else $error("channel %0d believes its RAMs, but the supplies were in doubt since", c);
        end
    end
endmodule
`default_nettype wire
