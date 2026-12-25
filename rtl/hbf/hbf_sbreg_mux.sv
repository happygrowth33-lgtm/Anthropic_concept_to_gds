// hbf_sbreg_mux: lets register packets share the sideband words of the RDI with the adapter. Both dies use it.
//
// To the PHY: packets of the adapter and of this side take turns, whole ones only, as the PHY gives credits.
// From the PHY: whole packets; register requests, completions and the interrupt go to this side, all else
// to the adapter. Each packet keeps its credit until its receiver has taken it, so SB_CREDITS places are enough.
//
// The adapter may be reset at any time. It then believes that it has all its credits again and owes none. So what it has
// not yet sent is forgotten, what comes for it meanwhile is thrown away, and the credits it owed go back to the PHY.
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
    input  wire  [63:0]     t_head,
    input  wire  [63:0]     t_data,
    output logic            t_done,                     // one cycle: the last word is on its way to the PHY
    // received, in order
    output logic            x_valid,
    output logic [63:0]     x_head,
    output logic [63:0]     x_data,                     // 0 if the packet has none
    input  wire             x_pop
);
    localparam int P_LG  = $clog2(SB_CREDITS);          // places
    localparam int W_LG  = $clog2(SB_WORDS);
    localparam int CRD_W = $clog2(SB_CREDITS + 1);
    typedef logic [SB_WORDS-1:0][31:0] pkt_t;
    function automatic logic [W_LG-1:0] last_word(input logic [4:0] op);
        return sb_has_data(op) ? W_LG'(SB_WORDS - 1) : W_LG'(1);
    endfunction

    logic a_vld, a_crd;
    hbf_sync_iso #(.W(2)) u_iso (.on(adp_on), .d({a_lp_cfg_vld, a_lp_cfg_crd}), .q({a_vld, a_crd}));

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
    pkt_t             cur;
    assign a_last = a_vld && a_n != '0 && a_n == a_end;
    assign a_any  = a_wp != a_rp && adp_on;
    assign t_any  = t_valid && !t_done;
    assign go     = !busy && crd != '0 && (a_any || t_any);
    assign own_nx = t_any && !(a_any && turn);
    assign cur    = own ? {t_data, t_head} : a_mem[a_rp[P_LG-1:0]];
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
            a_pl_cfg_crd <= last && !own && adp_on;
            r_lp_cfg_vld <= busy;
            // off for much longer than a packet takes, so one that has started still ends
            if (!adp_on) begin
                a_n <= '0;
                if (!(busy && !own)) begin a_wp <= '0; a_rp <= '0; end
            end
        end
    always_ff @(posedge clk) begin
        if (a_vld) a_mem[a_wp[P_LG-1:0]][a_n] <= a_lp_cfg;
        r_lp_cfg <= cur[n];
    end

    // ------------------------------------------------------------ from the PHY
    pkt_t             x_mem [SB_CREDITS];
    logic [P_LG:0]    x_wp, x_rp;
    logic [W_LG-1:0]  x_n, x_end, y_n;                  // y_n: word that goes to the adapter next
    logic             x_last, x_any, mine, y_last;
    logic [CRD_W-1:0] owed, give;                       // credits: the adapter still has; to be given to the PHY
    logic             free;                             // this packet's credit is given back by us
    pkt_t             x;
    sb_hdr_t          xh;
    assign x_last = r_pl_cfg_vld && x_n != '0 && x_n == x_end;
    assign x_any  = x_wp != x_rp;
    assign x      = x_mem[x_rp[P_LG-1:0]];
    assign xh     = {x[1], x[0]};
    assign mine   = sb_is_req(xh.op) || sb_is_cpl(xh.op) || (xh.op == SB_MSG && xh.be == SB_VENDOR && xh.addr[7:0] == SB_SUB_IRQ);
    assign y_last = y_n == last_word(xh.op);
    assign x_valid = x_any && mine;
    assign x_head  = {x[1], x[0]};
    assign x_data  = sb_has_data(xh.op) ? {x[3], x[2]} : '0;
    assign free    = x_any && (mine ? x_pop : !adp_on);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            x_wp <= '0; x_rp <= '0; x_n <= '0; x_end <= '0; y_n <= '0;
            owed <= '0; give <= '0; r_lp_cfg_crd <= 1'b0; a_pl_cfg_vld <= 1'b0;
        end else begin
            if (r_pl_cfg_vld) begin
                x_n <= x_last ? '0 : x_n + 1'b1;
                if (x_n == '0) x_end <= last_word(r_pl_cfg[4:0]);
                if (x_last) x_wp <= x_wp + 1'b1;
            end
            a_pl_cfg_vld <= 1'b0;
            if (x_any && !mine && adp_on) begin
                a_pl_cfg_vld <= 1'b1;
                y_n          <= y_last ? '0 : y_n + 1'b1;
            end else y_n <= '0;
            if (free || (x_any && !mine && adp_on && y_last)) x_rp <= x_rp + 1'b1;

            owed <= adp_on ? owed + CRD_W'(x_any && !mine && y_last) - CRD_W'(a_crd) : '0;
            give <= give + CRD_W'(free) + CRD_W'(a_crd) + (adp_on ? '0 : owed) - CRD_W'(give != '0);
            r_lp_cfg_crd <= give != '0;
        end
    always_ff @(posedge clk) begin
        if (r_pl_cfg_vld) x_mem[x_wp[P_LG-1:0]][x_n] <= r_pl_cfg;
        a_pl_cfg <= x[y_n];
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic began;
    initial began = 1'b0;
    always @(posedge clk) if (!rst_n) began <= 1'b1;
    a_crd_max: assert property (@(posedge clk) disable iff (!rst_n || !began) crd <= CRD_W'(SB_CREDITS));
    a_a_room:  assert property (@(posedge clk) disable iff (!rst_n || !began) a_vld |-> (P_LG+1)'(a_wp - a_rp) < (P_LG+1)'(SB_CREDITS));
    a_x_room:  assert property (@(posedge clk) disable iff (!rst_n || !began) r_pl_cfg_vld |-> (P_LG+1)'(x_wp - x_rp) < (P_LG+1)'(SB_CREDITS));
    // whoever holds a credit of the PHY: packets here, at the adapter, on the way back
    a_owed:    assert property (@(posedge clk) disable iff (!rst_n || !began)
        4'((P_LG+1)'(x_wp - x_rp)) + 4'(owed) + 4'(give) <= 4'(SB_CREDITS));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
