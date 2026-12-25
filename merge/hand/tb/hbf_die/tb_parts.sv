// tb_parts: two small parts of the die level alone, where a case has to be hit to the cycle or to the bit. It checks itself.
//   part 0, 1  hbf_base_die_fdi between an adapter that goes away in every cycle of its start and a link layer: 0 with the
//              bring-up controller of the open link core, 1 with one that takes its time for every answer
//   part 2     hbf_sbreg_mux behind the sideband of phy_model: every single bit of a header damaged, data that look like
//              a request, credits that are missing at the wrong moment, someone who only reads
`timescale 1ps/1ps
`default_nettype none
module tb_parts (
    input  wire  [2:0]      go,                         // rises: begin
    output logic [2:0]      done,
    output int              cases [3],
    output int              wrong [3]
);
    logic clk;
    initial clk = 1'b0;
    always #500 clk = !clk;
    fdi_case #(.SLOW(1'b0)) u_core (.clk, .go(go[0]), .done(done[0]), .cases(cases[0]), .wrong(wrong[0]));
    fdi_case #(.SLOW(1'b1)) u_slow (.clk, .go(go[1]), .done(done[1]), .cases(cases[1]), .wrong(wrong[1]));
    mux_case                u_mux  (.clk, .go(go[2]), .done(done[2]), .cases(cases[2]), .wrong(wrong[2]));
endmodule

// ------------------------------------------------------------ the adapter goes away
module fdi_case #(
    parameter bit SLOW = 1'b0
) (
    input  wire     clk, go,
    output logic    done,
    output int      cases, wrong
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_ERROR = 4'hA, ST_RETRAIN = 4'hB;
    int         pause;                                  // longest one before a step of the adapter or an answer
    logic       rst_n, a_rst_n, on;
    logic       again, fail;                            // a Retrain is wanted; LinkError now

    // An adapter as the FDI sees it: one step after the other, a random number of cycles between them
    typedef enum {A_OFF, A_CLOCK, A_WAIT, A_SHAKE, A_LISTEN, A_ACTIVE, A_STALL, A_TRAIN, A_ERROR} state_t;
    state_t     as;
    int         left;
    logic [3:0] f_state;
    logic       f_pres, f_clk, f_wake, f_rx, f_stall, f_trdy, f_valid, f_cancel;
    logic [3:0] p_state, l_req;
    logic       p_pres, p_clk, p_wake, p_rx, p_stall, p_trdy, p_valid, p_cancel;
    logic       l_clk_ack, l_wake, l_rx, l_stallack;
    always_ff @(posedge clk or negedge a_rst_n)
        if (!a_rst_n) begin
            as <= A_OFF; left <= 1; f_state <= ST_RESET;
            {f_pres, f_clk, f_wake, f_rx, f_stall, f_trdy, f_valid, f_cancel} <= '0;
        end else begin
            automatic state_t nx = as;
            f_wake   <= l_wake;
            f_valid  <= as == A_ACTIVE && $urandom_range(1) == 0;
            f_trdy   <= as == A_ACTIVE && $urandom_range(1) == 0;
            f_cancel <= f_valid && $urandom_range(7) == 0;
            if (left != 0) left <= left - 1;
            else case (as)
                A_OFF:    begin f_pres <= 1'b1; nx = A_CLOCK; end
                A_CLOCK:  begin f_clk  <= 1'b1; nx = A_WAIT; end
                A_WAIT:   if (l_clk_ack && l_wake && f_wake && l_req == ST_ACTIVE) nx = A_SHAKE;
                A_SHAKE:  if (!l_rx) begin f_rx <= 1'b1; nx = A_LISTEN; end
                A_LISTEN: if (l_rx)  begin f_state <= ST_ACTIVE; nx = A_ACTIVE; end
                A_ACTIVE: if (again) begin f_stall <= 1'b1; nx = A_STALL; end
                A_STALL:  if (l_stallack) begin f_state <= ST_RETRAIN; f_rx <= 1'b0; nx = A_TRAIN; end
                A_TRAIN:  begin
                    f_stall <= 1'b0;
                    if (!f_stall && !l_stallack && !l_rx && l_req == ST_ACTIVE) nx = A_SHAKE;
                end
                default: ;
            endcase
            if (nx != as) left <= $urandom_range(pause);
            if (fail) begin nx = A_ERROR; f_state <= ST_ERROR; f_stall <= 1'b0; f_rx <= 1'b0; end
            as <= nx;
        end

    hbf_base_die_fdi dut (.clk, .rst_n, .adp_on(on),
        .a_pl_state_sts(f_state), .a_pl_inband_pres(f_pres), .a_pl_clk_req(f_clk), .a_pl_wake_ack(f_wake), .a_pl_rx_active_req(f_rx),
        .a_pl_stallreq(f_stall), .a_pl_trdy(f_trdy), .a_pl_valid(f_valid), .a_pl_flit_cancel(f_cancel),
        .pl_state_sts(p_state), .pl_inband_pres(p_pres), .pl_clk_req(p_clk), .pl_wake_ack(p_wake), .pl_rx_active_req(p_rx),
        .pl_stallreq(p_stall), .pl_trdy(p_trdy), .pl_valid(p_valid), .pl_flit_cancel(p_cancel),
        .lp_stallack(l_stallack), .lp_wake_req(l_wake), .lp_clk_ack(l_clk_ack), .lp_rx_active_sts(l_rx));

    if (SLOW) begin : link                              // every answer follows its request, some time later
        int         w_clk, w_rx, w_stall, w_up;
        logic [3:0] seen;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                {l_clk_ack, l_wake, l_rx, l_stallack} <= '0; l_req <= ST_RESET; seen <= ST_RESET;
                w_clk <= pause; w_rx <= pause; w_stall <= pause; w_up <= pause;
            end else begin
                if (p_clk == l_clk_ack)                      w_clk <= $urandom_range(pause);
                else if (w_clk != 0)                         w_clk <= w_clk - 1;
                else                                         l_clk_ack <= p_clk;
                if (p_rx == l_rx || (p_rx && p_state == ST_ERROR)) w_rx <= $urandom_range(pause);
                else if (w_rx != 0)                          w_rx <= w_rx - 1;
                else                                         l_rx <= p_rx;
                if (p_stall == l_stallack)                   w_stall <= $urandom_range(pause);
                else if (w_stall != 0)                       w_stall <= w_stall - 1;
                else                                         l_stallack <= p_stall;
                // wake-up, then the wish for Active; at a Retrain and after an error it is taken back
                seen <= p_state;
                if (w_up != 0) w_up <= w_up - 1;
                else if (!l_wake) begin
                    if (p_pres) begin l_wake <= 1'b1; w_up <= $urandom_range(pause); end
                end else if (p_wake) l_req <= ST_ACTIVE;
                if (p_state == ST_ERROR || (p_state == ST_RETRAIN && seen != ST_RETRAIN)) l_req <= ST_RESET;
            end
    end else begin : link
        AOU_FDI_BRINGUP_CTRL u_up (.I_CLK(clk), .I_RESETN(rst_n), .I_PL_STATE_STS(p_state), .I_PL_INBAND_PRES(p_pres),
            .I_PL_CLK_REQ(p_clk), .I_PL_WAKE_ACK(p_wake), .I_PL_RX_ACTIVE_REQ(p_rx), .O_LP_STATE_REQ(l_req),
            .O_LP_WAKE_REQ(l_wake), .O_LP_CLK_ACK(l_clk_ack), .O_LP_RX_ACTIVE_STS(l_rx), .O_LP_LINKERROR(),
            .O_INT_FSM_IN_ACTIVE(), .I_AOU_REQ_LINKRESET(1'b0), .I_INT_ACTIVATE_START(1'b0), .I_SW_ACTIVATE_START(1'b1),
            .I_SW_LINKERROR_INJECT(1'b0), .I_SW_RESET(1'b0), .O_FSM_STATE(), .O_LINK_UP());
        always_ff @(posedge clk or negedge rst_n) if (!rst_n) l_stallack <= 1'b0; else l_stallack <= p_stall;
    end

    // -------------------------------------------------------- the rules of the FDI, as the link layer sees them
    fdi_rules u_rules (.clk, .rst_n, .lp_valid(1'b0), .lp_irdy(1'b0), .lp_data('0), .pl_trdy(p_trdy), .pl_valid(p_valid), .pl_flit_cancel(p_cancel),
        .lp_state_req(l_req), .pl_state_sts(p_state), .pl_stallreq(p_stall), .lp_stallack(l_stallack), .pl_rx_active_req(p_rx), .lp_rx_active_sts(l_rx));
    int at;                                             // cycle of the case in which the adapter went
    task automatic rule(input string what);
        wrong = wrong + 1;
        if (wrong < 6) $display("%0t WRONG: link layer %0s, pause %0d, adapter gone in cycle %0d: %s",
                                $time, SLOW ? "slow" : "of the open core", pause, at, what);
    endtask
    typedef struct packed {logic up, pres, clk, wake, rx, stall, clk_ack, l_wake, l_rx, stallack; logic [3:0] state;} seen_t;
    seen_t       o;                                     // a cycle ago
    logic        used, err;
    wire seen_t  n = '{rst_n, p_pres, p_clk, p_wake, p_rx, p_stall, l_clk_ack, l_wake, l_rx, l_stallack, p_state};
    initial begin o = '0; used = 1'b0; err = 1'b0; end
    always @(posedge clk) begin
        o    <= n;
        used <= rst_n && (used || p_state == ST_ACTIVE);
        err  <= rst_n && o.state == ST_ERROR && o.up;
        if (n.up && o.up) begin
            if (o.pres  && !n.pres)                                            rule("presence taken back");
            if (o.clk   && !n.clk   && !o.clk_ack)                             rule("pl_clk_req falls before its answer");
            if (!o.clk  && n.clk    && o.clk_ack)                              rule("pl_clk_req rises while the last answer still stands");
            if (o.wake  && !n.wake  && o.l_wake)                               rule("pl_wake_ack falls before the request");
            if (o.rx    && !n.rx    && !o.l_rx     && n.state != ST_ERROR)     rule("pl_rx_active_req falls before its answer");
            if (!o.rx   && n.rx     && o.l_rx)                                 rule("pl_rx_active_req rises while the last answer still stands");
            if (o.stall && !n.stall && !o.stallack && n.state != ST_ERROR)     rule("pl_stallreq falls before its answer");
            if (used    && n.state == ST_RESET)                                rule("the link layer sees Reset");
            if (o.state == ST_ERROR && n.state != ST_ERROR)                    rule("LinkError goes away");
            if (err     && n.rx)                                               rule("pl_rx_active_req stays after an error");
        end
    end

    // -------------------------------------------------------- the cases
    localparam int PAUSES [4] = '{0, 1, 4, 12};
    task automatic start(input int p);
        pause = p;
        {on, rst_n, a_rst_n, again, fail} <= '0;
        repeat (3) @(posedge clk);
        {rst_n, a_rst_n} <= '1;
        repeat (3) @(posedge clk);
        on <= 1'b1;
    endtask
    task automatic cut();                               // in the order of hbf_rst
        on <= 1'b0;      repeat (16 + $urandom_range(20)) @(posedge clk);
        a_rst_n <= 1'b0; repeat (8 + $urandom_range(20)) @(posedge clk);
        a_rst_n <= 1'b1; repeat (16) @(posedge clk);
        on <= 1'b1;
    endtask
    task automatic comes_up();
        automatic int t = 0;
        while (t < 2000 && !(p_state == ST_ACTIVE && f_state == ST_ACTIVE && on)) begin t++; @(posedge clk); end
        if (t == 2000) rule("the link does not come up again");
    endtask
    initial begin
        done = 1'b0; cases = 0; wrong = 0; at = 0; pause = 0;
        {on, rst_n, a_rst_n, again, fail} = '0;
        wait (go);
        for (int k = 0; k < 4; k++) begin
            automatic int p = PAUSES[k];
            for (int i = 0; i < 16 + 10 * p; i++) begin
                at = i;
                start(p);
                repeat (i) @(posedge clk);
                cut();
                if ($urandom_range(1) == 0) begin repeat ($urandom_range(16 + 10 * p)) @(posedge clk); cut(); end
                comes_up();
                again <= 1'b1; repeat ($urandom_range(16 + 10 * p)) @(posedge clk);         // the same in and after a Retrain
                again <= 1'b0; cut();
                comes_up();
                start(p);
                repeat (i) @(posedge clk);
                fail <= 1'b1; @(posedge clk); fail <= 1'b0; repeat (3) @(posedge clk);
                if (p_state != ST_ERROR) rule("LinkError not shown");
                cut(); repeat (100) @(posedge clk);
                cases = cases + 2;
            end
        end
        done = 1'b1;
    end
endmodule

// ------------------------------------------------------------ damaged packets
module mux_case
    import hbf_sbreg_pkg::*;
(
    input  wire     clk, go,
    output logic    done,
    output int      cases, wrong
);
    logic         rst_n, inj_go;
    logic [127:0] inj_d;
    logic [2:0]   inj_n;
    logic [31:0]  r_lp_cfg, r_pl_cfg, a_pl_cfg, nc_cfg;
    logic         r_lp_cfg_vld, r_pl_cfg_crd, r_pl_cfg_vld, r_lp_cfg_crd, a_pl_cfg_vld, a_crd, nc_crd, nc_vld;
    logic         x_valid, x_pop, x_bad, take;
    logic [63:0]  x_head, x_data;
    phy_model u_phy (.clk, .sb_rst_n({2{rst_n}}), .mb_rst_n('0), .cfg_lat(8'd1), .cfg_trdy_pm('0), .cfg_err('0), .cfg_sb_lat(16'd2),
        .cfg_sb_lose('0), .cfg_sb_err('0), .cfg_drop_irq(1'b0), .do_retrain(1'b0), .do_linkerror(1'b0), .bad_go('0), .inj_go, .inj_d, .inj_n,
        .log_n(), .log_i('0),
        .log_q(), .n_sb(), .n_flits(), .n_crd(), .active(), .state(), .lp_valid('0), .lp_irdy('0), .lp_data('0), .pl_trdy(), .pl_valid(),
        .pl_data(), .pl_error(),
        .lp_state_req('0), .pl_state_sts(), .pl_inband_pres(), .lp_linkerror('0), .pl_trainerror(), .pl_stallreq(), .lp_stallack('0), .pl_clk_req(),
        .lp_clk_ack('0), .lp_wake_req('0), .pl_wake_ack(), .lp_cfg({r_lp_cfg, 32'd0}), .lp_cfg_vld({r_lp_cfg_vld, 1'b0}),
        .pl_cfg_crd({r_pl_cfg_crd, nc_crd}), .pl_cfg({r_pl_cfg, nc_cfg}), .pl_cfg_vld({r_pl_cfg_vld, nc_vld}), .lp_cfg_crd({r_lp_cfg_crd, 1'b0}));
    hbf_sbreg_mux dut (.clk, .rst_n, .adp_on(1'b1), .a_lp_cfg('0), .a_lp_cfg_vld(1'b0), .a_pl_cfg_crd(), .a_pl_cfg, .a_pl_cfg_vld,
        .a_lp_cfg_crd(a_crd), .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd, .t_valid(1'b0), .t_head('0), .t_data('0),
        .t_done(), .x_valid, .x_head, .x_data, .x_pop, .x_bad);

    // -------------------------------------------------------- the two receivers, and what they may get: [0] registers, [1] adapter
    typedef struct {logic must; logic [127:0] d;} want_t;
    want_t        want [2][$];
    logic         hold;                                 // nobody takes anything
    logic [127:0] a_in;
    int           a_n, a_owe, n_bad;
    string        what;
    task automatic rule(input string why);
        wrong = wrong + 1;
        if (wrong < 6) $display("%0t WRONG: %s: %s", $time, what, why);
    endtask
    task automatic arrived(input int k, input logic [127:0] d);
        while (want[k].size() != 0 && want[k][0].d != d && !want[k][0].must) void'(want[k].pop_front());
        if (want[k].size() != 0 && want[k][0].d == d) void'(want[k].pop_front());
        else rule($sformatf("%s gets %032x, which nobody has sent", k == 0 ? "the register block" : "the adapter", d));
    endtask
    assign x_pop = x_valid && take;
    initial begin a_n = 0; a_owe = 0; n_bad = 0; hold = 1'b0; a_crd = 1'b0; take = 1'b0; a_in = '0; end
    always @(posedge clk) begin
        take  <= !hold && $urandom_range(3) == 0;
        a_crd <= 1'b0;
        if (rst_n) begin
            if (x_pop) arrived(0, {x_data, x_head});
            if (x_bad) n_bad = n_bad + 1;
            if (a_pl_cfg_vld) begin
                if (a_n == 0) a_in = '0;
                a_in[32 * a_n +: 32] = a_pl_cfg;
                a_n = a_n + 1;
                if (a_n == (sb_has_data(a_in[4:0]) ? 4 : 2)) begin a_n = 0; a_owe = a_owe + 1; arrived(1, a_in); end
            end
            if (a_owe != 0 && !hold && $urandom_range(3) == 0) begin a_crd <= 1'b1; a_owe = a_owe - 1; end
        end
    end

    // -------------------------------------------------------- packets
    localparam int TYPES = 12;
    localparam logic [4:0] OPS [TYPES] = '{5'b00100, 5'b00000, 5'b10000, 5'b10010, 5'b10010, 5'b00101, 5'b00001, 5'b10001,
                                           5'b01101, 5'b01001, 5'b11001, 5'b11011};
    localparam int IRQ = 3, MSG = 4, SHORT = 5, WIDE = 8;           // the first SHORT types have no data, those from WIDE on 64 bits
    function automatic logic [127:0] make(input int kind);
        automatic sb_hdr_t     h = sb_hdr_t'({$urandom(), $urandom()});
        automatic logic [63:0] d = {$urandom(), $urandom()};
        automatic sb_hdr_t     g;                       // the data look like a request that could do harm
        h.op = OPS[kind];
        g    = '0; g.op = $urandom_range(1) == 0 ? 5'b01000 : 5'b00001; g.dst = SB_DST_REQ; g.src = SB_SRC_D2D; g.be = 8'hFF; g.addr = 24'hF00014;
        if ($urandom_range(3) != 0) d = sb_seal(g, 64'($urandom_range(1)));
        if (kind == IRQ) {h.be, h.addr[7:0]} = {SB_VENDOR, SB_SUB_IRQ};
        if (kind == MSG) {h.be, h.addr[7:0]} = $urandom_range(1) == 0 ? {8'h03, 8'h01} : {SB_VENDOR, 8'h51};     // between the adapters
        h.dst[2] = 1'b1;                                // for the other die, as all that crosses the link
        if (kind < WIDE)  d[63:32] = '0;
        if (kind < SHORT) d = '0;
        else if (kind < WIDE && $urandom_range(1) == 0) d = 64'($urandom_range(31));        // a small number looks like a header, too
        return {d, sb_seal(h, d)};
    endfunction
    function automatic int words(input logic [127:0] p);
        return sb_has_data(p[4:0]) ? 4 : 2;
    endfunction
    function automatic int side(input logic [127:0] p);
        automatic sb_hdr_t h = p[63:0];
        return sb_is_req(h.op) || sb_is_cpl(h.op) || (h.op == SB_MSG && h.be == SB_VENDOR && h.addr[7:0] == SB_SUB_IRQ) ? 0 : 1;
    endfunction
    typedef enum {NEVER, MAY, MUST} fate_t;
    task automatic send(input logic [127:0] p, input int n, input fate_t fate);
        inj_d <= p; inj_n <= 3'(n); inj_go <= !inj_go;
        if (fate != NEVER) want[side(p)].push_back('{fate == MUST, p});
        repeat (1 + $urandom_range(3)) @(posedge clk);
    endtask
    task automatic good(input int n, input fate_t fate);
        for (int i = 0; i < n; i++) begin
            automatic logic [127:0] p = make($urandom_range(TYPES - 1));
            send(p, words(p), fate);
        end
    endtask
    // Whatever was before: after one packet without data all others arrive, nothing is left over, and all credits are back.
    task automatic over();
        automatic logic [127:0] p = make($urandom_range(SHORT - 1));
        repeat ($urandom_range(100)) @(posedge clk);
        send(p, 2, MAY);
        good(5, MUST);
        repeat (400) @(posedge clk);
        for (int k = 0; k < 2; k++) begin
            while (want[k].size() != 0) if (want[k].pop_front().must) rule("a sound packet has not arrived");
        end
        if (u_phy.side[0].held != 0 || u_phy.side[0].q.size() != 0 || u_phy.side[0].groups.size() != 0)
            rule($sformatf("%0d credits are missing, %0d groups are left", u_phy.side[0].held, u_phy.side[0].groups.size()));
        cases = cases + 1;
    endtask
    initial begin
        done = 1'b0; cases = 0; wrong = 0; rst_n = 1'b0; inj_go = 1'b0; inj_d = '0; inj_n = '0; what = "";
        wait (go);
        repeat (5) @(posedge clk);
        rst_n <= 1'b1;
        repeat (5) @(posedge clk);
        for (int kind = 0; kind < TYPES; kind++) for (int b = 0; b < 80; b++) begin
            automatic logic [127:0] p = make(kind);
            automatic int           n = words(p), old = n_bad, i = b < 64 ? b : $urandom_range(127, 64);
            automatic logic         head = i < 63;      // bit 63 belongs to the data, their parity is checked by the reader
            if (i >= 64 && n == 2) continue;
            what = $sformatf("opcode %05b, bit %0d damaged", p[4:0], i);
            good($urandom_range(2), MUST);
            p[i] = !p[i];
            send(p, n, head ? NEVER : MUST);
            good($urandom_range(3), head ? MAY : MUST);
            over();
            if ((n_bad > old) != head) rule($sformatf("%0d packets reported as void", n_bad - old));
        end
        // Someone who only reads the same thing: as long as the length was right, nothing is lost but the damaged answer
        for (int b = 0; b < 63; b++) begin
            automatic logic [63:0] value = 64'($urandom_range(31));
            automatic int          old   = n_bad;
            what = $sformatf("the same answers, bit %0d of one damaged", b);
            for (int k = 0; k < 8; k++) begin
                automatic logic [127:0] p = make(SHORT + 2), z;
                automatic logic         same;
                p[127:64] = value;
                p[63:0]   = sb_seal(p[63:0], value);
                z = p; z[b] = !z[b];
                same = sb_has_data(z[4:0]);
                send(k == 2 ? z : p, 4, k == 2 ? NEVER : k < 2 || same ? MUST : MAY);
                if (k == 7 && same) begin
                    repeat (400) @(posedge clk);
                    if (n_bad != old + 1) rule($sformatf("%0d packets reported as void", n_bad - old));
                end
            end
            over();
        end
        // nobody gives a credit back while the wire brings the rest of a damaged packet
        for (int i = 0; i < 40; i++) begin
            automatic int           kind = $urandom_range(TYPES - 1, SHORT);
            automatic logic [127:0] p = make(kind);
            what = $sformatf("opcode %05b damaged, no credits left", p[4:0]);
            hold = 1'b1;
            good(3, MUST);
            repeat (100) @(posedge clk);
            do begin p = make(kind); p[$urandom_range(4)] ^= 1'b1; end while (sb_has_data(p[4:0]));     // seems to have no data now
            send(p, 4, NEVER);
            good($urandom_range(3), MAY);
            repeat ($urandom_range(500)) @(posedge clk);
            hold = 1'b0;
            over();
        end
        // anything at any time
        what = "random";
        for (int i = 0; i < 60; i++) begin
            automatic logic sure = 1'b1;
            for (int k = 0; k < 40; k++) begin
                automatic logic [127:0] p = make($urandom_range(TYPES - 1));
                automatic int           n = words(p), b = $urandom_range(32 * n - 1);
                automatic logic         hit = $urandom_range(19) == 0;
                if (hit) p[b] = !p[b];
                if (hit && b < 63) begin send(p, n, NEVER); sure = 1'b0; end
                else send(p, n, sure ? MUST : MAY);
                hold = $urandom_range(9) == 0;
                if ($urandom_range(3) == 0) repeat ($urandom_range(64)) @(posedge clk);
            end
            hold = 1'b0;
            over();
        end
        done = 1'b1;
    end
endmodule
`default_nettype wire
