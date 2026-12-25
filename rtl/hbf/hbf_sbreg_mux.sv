// hbf_sbreg_mux: lets register packets share the sideband words of the RDI with the adapter. Both dies use it.
//
// To the PHY: packets of the adapter and of this side take turns, whole ones only, as the PHY gives credits.
// From the PHY: whole packets; register requests, completions and the interrupt go to this side, all else
// to the adapter. Each packet keeps its credit until its receiver has taken it, so SB_CREDITS places are enough.
//
// The adapter may be reset at any time. It then believes that it has all its credits again and owes none. So what it has
// not yet sent is forgotten, what comes for it meanwhile is thrown away, and the credits it owed go back to the PHY.
//
// All comes in groups of 64 bits, headers and data, and nothing but the opcode tells whether data follow. The PHY, too, cuts
// what the wire brings by the opcode as received (ucie_sideband_rx), so both count the same packets, and the credits agree
// whatever was damaged. But a header with a wrong parity may have had a wrong opcode: then its data look like a packet of
// their own, or it has swallowed the next header, whose data do. So all behind it is in doubt and void as well,
//   - until the last 64 bits, read as a header, are sound and bring no data: a real header follows, whichever way we have
//     cut (ucie_adapter_sb has the same rule); so one packet without data puts everything in order again;
//   - or until the upper half of the data is 0. No header is like that, its bit "for the other die" is 1: these were
//     the data of a 32-bit access, and this packet is sound itself. Else someone who only reads would wait for ever.
// What is void gives its credit back and goes to nobody.
`default_nettype none
module hbf_sbreg_mux
    import hbf_sbreg_pkg::*;
(
    input  wire             clk,
    input  wire             rst_n,
    input  wire             adp_on,                     // the adapter is connected
    // adapter
    input  wire  [31:0]     a_lp_cfg,
    input  wire             a_lp_cfg_vld,
    output logic            a_pl_cfg_crd,
    output logic [31:0]     a_pl_cfg,
    output logic            a_pl_cfg_vld,
    input  wire             a_lp_cfg_crd,
    // PHY
    output logic [31:0]     r_lp_cfg,
    output logic            r_lp_cfg_vld,
    input  wire             r_pl_cfg_crd,
    input  wire  [31:0]     r_pl_cfg,
    input  wire             r_pl_cfg_vld,
    output logic            r_lp_cfg_crd,
    // this side: to send
    input  wire             t_valid,                    // stands with head and data until t_done
    input  wire  [63:0]     t_head,                     // the two parities, [63:62], are put in here
    input  wire  [63:0]     t_data,                     // 0 if the packet has none
    output logic            t_done,                     // one cycle: the last word is on its way to the PHY
    // received, in order
    output logic            x_valid,
    output logic [63:0]     x_head,
    output logic [63:0]     x_data,                     // 0 if the packet has none
    input  wire             x_pop,
    output logic            x_bad                       // one cycle for each packet that is void
);
    localparam int P_LG  = $clog2(SB_CREDITS);          // places
    localparam int W_LG  = $clog2(SB_WORDS);
    localparam int CRD_W = $clog2(SB_CREDITS + 1);
    typedef logic [SB_WORDS-1:0][31:0] pkt_t;
    function automatic logic [W_LG-1:0] last_word(input logic [4:0] op);
        return sb_has_data(op) ? W_LG'(SB_WORDS - 1) : W_LG'(1);
    endfunction

    logic on;                                           // adp_on, a cycle later: it moves a lot in here, and hbf_rst gives it more time than that
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) on <= 1'b0;
        else        on <= adp_on;

    logic a_vld, a_crd;
    hbf_sync_iso #(.W(2)) u_iso (.on, .d({a_lp_cfg_vld, a_lp_cfg_crd}), .q({a_vld, a_crd}));

    // ------------------------------------------------------------ to the PHY
    pkt_t             a_mem [SB_CREDITS];
    logic [P_LG:0]    a_wp, a_rp;                       // packets of the adapter: written whole, sent whole
    logic [W_LG-1:0]  a_n, a_end;                       // word that comes next, last word of this packet
    logic             a_last;
    logic             busy, own;                        // a packet leaves; it is one of this side
    logic             turn;                             // the adapter's packet goes first if both wait
    logic [W_LG-1:0]  n;
    logic [CRD_W-1:0] crd;
    logic             a_any, t_any, go, own_nx, last;
    logic [1:0]       t_par;                            // they stand in the second word, so there is time to make them
    pkt_t             cur;
    assign a_last = a_vld && a_n != '0 && a_n == a_end;
    assign a_any  = a_wp != a_rp && on;
    assign t_any  = t_valid && !t_done;
    assign go     = !busy && crd != '0 && (a_any || t_any);
    assign own_nx = t_any && !(a_any && turn);
    assign cur    = own ? {t_data, t_par, t_head[61:0]} : a_mem[a_rp[P_LG-1:0]];
    assign last   = busy && n == last_word(cur[0][4:0]);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            a_wp <= '0; a_rp <= '0; a_n <= '0; a_end <= '0;
            busy <= 1'b0; own <= 1'b0; turn <= 1'b0; n <= '0; crd <= CRD_W'(SB_CREDITS);
            r_lp_cfg_vld <= 1'b0; t_done <= 1'b0; a_pl_cfg_crd <= 1'b0;
        end else begin
            if (a_vld) begin
                a_n <= a_last ? '0 : a_n + 1'b1;
                if (a_n == '0) a_end <= last_word(a_lp_cfg[4:0]);
                if (a_last) a_wp <= a_wp + 1'b1;
            end
            crd <= crd + CRD_W'(r_pl_cfg_crd) - CRD_W'(go);
            if (go) begin
                busy <= 1'b1;
                own  <= own_nx;
                turn <= own_nx;
                n    <= '0;
            end else if (busy) begin
                n <= n + 1'b1;
                if (last) busy <= 1'b0;
            end
            if (last && !own) a_rp <= a_rp + 1'b1;
            t_done       <= last && own;
            a_pl_cfg_crd <= last && !own && on;
            r_lp_cfg_vld <= busy;
            // off for much longer than a packet takes, so one that has started still ends
            if (!on) begin
                a_n <= '0;
                if (!(busy && !own)) begin a_wp <= '0; a_rp <= '0; end
            end
        end
    always_ff @(posedge clk) begin
        if (a_vld) a_mem[a_wp[P_LG-1:0]][a_n] <= a_lp_cfg;
        r_lp_cfg <= cur[n];
        t_par    <= {^t_data, ^t_head[61:0]};
    end

    // ------------------------------------------------------------ from the PHY
    logic             w_vld;                            // its words behind a register: the way from the pins may be long
    logic [31:0]      w;
    pkt_t             x_mem [SB_CREDITS];
    logic [P_LG:0]    x_wp, x_rp;
    logic [W_LG-1:0]  x_n, x_end, y_n;                  // y_n: word that goes to the adapter next
    logic             x_last, x_any, mine, y_last;
    // of the 64 bits that this word completes, read as a header: parity of the first word, data would follow, it is sound
    logic             par, more, sound;
    logic             hurt, fine;                       // this packet's header is not sound, is sound
    logic             doubt, proof, sure;               // may be no packet; it is one; behind it comes a header
    logic             regs, vend;                       // first word: register request or completion; message for vendors
    // Found out when a packet comes and kept with it, so nothing waits for its header to be read out of the memory again:
    logic [SB_CREDITS-1:0]           x_void, x_mine;    // it goes to nobody; to this side
    logic [SB_CREDITS-1:0][W_LG-1:0] x_len;             // its last word
    logic [CRD_W-1:0] owed, freed, give;                // credits: the adapter still has; come back from here; to be given to the PHY
    logic             free;                             // this packet's credit is given back by us
    pkt_t             x;
    sb_hdr_t          wh;                               // the word as the first one of a header
    assign x_last = w_vld && x_n != '0 && x_n == x_end;
    assign wh     = {32'd0, w};
    assign sound  = par == ^w[30:0];
    assign fine   = x_n == W_LG'(1) ? sound : !hurt;
    assign proof  = x_end != W_LG'(1) && w == '0;
    assign sure   = proof || (sound && !more);
    assign x_any  = x_wp != x_rp && !x_void[x_rp[P_LG-1:0]];
    assign x_bad  = x_wp != x_rp && x_void[x_rp[P_LG-1:0]];
    assign x      = x_mem[x_rp[P_LG-1:0]];
    assign mine   = x_mine[x_rp[P_LG-1:0]];
    assign y_last = y_n == x_len[x_rp[P_LG-1:0]];
    assign x_valid = x_any && mine;
    assign x_head  = {x[1], x[0]};
    assign x_data  = x_len[x_rp[P_LG-1:0]] != W_LG'(1) ? {x[3], x[2]} : '0;
    assign free    = x_bad || (x_any && (mine ? x_pop : !on));

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            x_wp <= '0; x_rp <= '0; x_n <= '0; x_end <= '0; y_n <= '0;
            owed <= '0; give <= '0; r_lp_cfg_crd <= 1'b0; a_pl_cfg_vld <= 1'b0;
            doubt <= 1'b0; freed <= '0; w_vld <= 1'b0;
        end else begin
            w_vld <= r_pl_cfg_vld;
            if (w_vld) begin
                x_n <= x_last ? '0 : x_n + 1'b1;
                if (x_n == '0) x_end <= last_word(wh.op);
                if (x_last) x_wp  <= x_wp + 1'b1;
                if (x_last) doubt <= !sure && (doubt || !fine);
            end
            a_pl_cfg_vld <= 1'b0;
            if (x_any && !mine && on) begin
                a_pl_cfg_vld <= 1'b1;
                y_n          <= y_last ? '0 : y_n + 1'b1;
            end else y_n <= '0;
            if (free || (x_any && !mine && on && y_last)) x_rp <= x_rp + 1'b1;

            // a credit is in no hurry, and the way from the packet to `give` in one cycle would be the longest in here
            owed  <= on ? owed + CRD_W'(x_any && !mine && y_last) - CRD_W'(a_crd) : '0;
            freed <= CRD_W'(free) + (on ? '0 : owed);
            give  <= give + freed + CRD_W'(a_crd) - CRD_W'(give != '0);
            r_lp_cfg_crd <= give != '0;
        end
    always_ff @(posedge clk) begin
        w <= r_pl_cfg;
        if (w_vld) x_mem[x_wp[P_LG-1:0]][x_n] <= w;
        if (w_vld && !x_n[0]) {par, more} <= {^w, sb_has_data(wh.op)};
        if (w_vld && x_n == '0) {regs, vend} <= {sb_is_req(wh.op) || sb_is_cpl(wh.op), wh.op == SB_MSG && wh.be == SB_VENDOR};
        if (w_vld && x_n == W_LG'(1)) begin
            hurt                    <= !sound;
            x_mine[x_wp[P_LG-1:0]] <= regs || (vend && w[7:0] == SB_SUB_IRQ);      // second word: the lowest bits are the subcode
            x_len[x_wp[P_LG-1:0]]  <= x_end;
        end
        if (x_last) x_void[x_wp[P_LG-1:0]] <= !fine || (doubt && !proof);
        a_pl_cfg <= x[y_n];
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic began;
    initial began = 1'b0;
    always @(posedge clk) if (!rst_n) began <= 1'b1;
    a_crd_max: assert property (@(posedge clk) disable iff (!rst_n || !began) crd <= CRD_W'(SB_CREDITS));
    a_a_room:  assert property (@(posedge clk) disable iff (!rst_n || !began) a_vld |-> (P_LG+1)'(a_wp - a_rp) < (P_LG+1)'(SB_CREDITS));
    a_x_room:  assert property (@(posedge clk) disable iff (!rst_n || !began) w_vld |-> (P_LG+1)'(x_wp - x_rp) < (P_LG+1)'(SB_CREDITS));
    a_par:     assert property (@(posedge clk) disable iff (!rst_n || !began) busy && own && n == W_LG'(1) |-> t_par == {^t_data, ^t_head[61:0]});
    // whoever holds a credit of the PHY: packets here, at the adapter, on the way back
    a_owed:    assert property (@(posedge clk) disable iff (!rst_n || !began)
        4'((P_LG+1)'(x_wp - x_rp)) + 4'(owed) + 4'(freed) + 4'(give) <= 4'(SB_CREDITS));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
