// The rest of finding 3.3 and NEW-ADP-1 on the base die: between PHY and adapter stands hbf_sbreg_mux. Can an answer from before a Retrain still get to the
// adapter when the RDI is Active again, although the PHY keeps its rule (Active only CALM cycles after the last word of the sideband)?
// Every Rsp.Active in here is an old one: the PHY delivers it while the RDI is down. A flit of the partner (`heard`) opens the link the first time only.
`default_nettype none
module rev2_wait import ucie_adapter_pkg::*; #(
    parameter int CALM = 3, CSR_LIMIT = 30, SB_REPEAT = 20, SB_HOLD = 25, SB_LIMIT = 60
) (
    input wire        clk, rst_n, vld, sb_ack, sb_err, r_pl_cfg_crd, irq_in,
    input wire [2:0]  kind_in,
    input wire [3:0]  r_pl_state_sts,
    input wire        lp_stallack, lp_rx_active_sts, r_pl_stallreq, rx_idle, heard, tx_quiet
);
    localparam logic [3:0] SHAKE = 4'd5, ACTIVE = 4'd6;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;

    // ---------------------------------------------------------------- PHY: whole sound packets, four credits
    typedef enum logic [2:0] {VENDOR, CAPS, REQ, RSP, REGS} kind_t;
    logic [2:0] kind_q, kind, held;
    logic [1:0] pn;
    logic [4:0] calm;
    logic       trained, was_up, first;
    logic       r_lp_cfg_crd, opened;
    wire        begins = vld && pn == 2'd0;
    wire        now_up = r_pl_state_sts == ST_ACTIVE;
    assign kind = pn == 2'd0 ? kind_in : kind_q;
    wire  [1:0] last_n = kind == CAPS ? 2'd3 : 2'd1;
    logic [61:0] rq;
    logic [63:0] head;
    always_comb begin
        rq        = '0;                                         // read of a 32-bit register: opcode 0
        rq[31:29] = 3'b001;
        rq[58:56] = 3'b100;
        rq[55:52] = hbf_sbreg_pkg::SB_SPACE;
        rq[21:14] = 8'h0F;
        case (kind)
            VENDOR:  head = sb_header(SB_MSG, SB_VENDOR, SB_SUB_OURS, 16'(1) << SB_BIT_NUMCRC, '0);
            CAPS:    head = sb_header(SB_MSG_DATA, SB_ADVCAP, SB_SUB_CAP, '0, CAP_NEEDED);
            REQ:     head = sb_header(SB_MSG, SB_REQ, SB_SUB_ACTIVE, '0, '0);
            RSP:     head = sb_header(SB_MSG, SB_RSP, SB_SUB_ACTIVE, '0, '0);
            default: head = {1'b0, ^rq, rq};
        endcase
    end
    wire [31:0] word = pn == 2'd0 ? head[31:0] : pn == 2'd1 ? head[63:32] : pn == 2'd2 ? CAP_NEEDED[31:0] : CAP_NEEDED[63:32];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin pn <= '0; kind_q <= '0; held <= '0; calm <= '1; trained <= 1'b0; was_up <= 1'b0; first <= 1'b0; end
        else begin
            if (vld) pn <= pn == last_n ? 2'd0 : pn + 2'd1;
            kind_q <= kind;
            held   <= held + 3'(begins) - 3'(r_lp_cfg_crd);
            calm   <= vld ? '0 : calm == '1 ? calm : calm + 5'd1;
            was_up <= now_up;
            if (was_up && !now_up && opened) trained <= 1'b1;
        end
    logic       stall_q, want_q;
    logic [2:0] n_first;                                        // packets of the first opening
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {stall_q, want_q, n_first} <= '0;
        else begin
            stall_q <= u_lsm.pl_stallreq;
            want_q  <= u_lsm.pl_rx_active_req;
            if (begins && n_first != 3'd7) n_first <= n_first + 3'd1;
        end
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        if (seen && rst_n) begin
            r_kind:   assume (kind_in <= REGS);
            r_credit: assume (!(begins && held == 3'd4));
            r_old:    assume (!(begins && kind == RSP) || (trained && !now_up && !was_up));     // every answer is an old one
            r_whole:  assume (!(vld && kind == RSP) || !now_up);
            r_state:  assume (r_pl_state_sts == ST_ACTIVE || r_pl_state_sts == ST_RETRAIN || (r_pl_state_sts == ST_RESET && !was_up && !opened));
            r_calm:   assume (!(now_up && !was_up) || (!vld && pn == '0 && calm >= 5'(CALM)));  // the rule for the PHY
            r_heard:  assume (!heard || (!opened && now_up));
            // a protocol layer and a PHY that answer at once: only the time of the words, of the Retrain and of the registers is open
            r_layer:  assume (lp_stallack == stall_q && lp_rx_active_sts == want_q && rx_idle && tx_quiet && !r_pl_stallreq && !sb_err);
            r_begin:  assume (opened || r_pl_state_sts == ST_ACTIVE);
            r_once:   assume (!(trained && was_up) || now_up);  // one Retrain
            r_heard1: assume (heard == (!opened && now_up && u_lsm.st == SHAKE));
            r_early:  assume (opened || (kind_in == (n_first == 3'd0 ? VENDOR : n_first == 3'd1 ? CAPS : REQ) && (vld || !was_up || (held == 3'd4 && pn == 2'd0) || (n_first > 3'd2 && pn == 2'd0)) && !(begins && n_first > 3'd2)));
`ifdef LONG
            // behind the first opening: LONG register requests, then the old answer and a new request, one behind the other without a gap
            r_order:  assume (!(opened && begins) || (kind_in == (n_first < 3'(3 + `LONG) ? REGS : n_first == 3'(3 + `LONG) ? RSP : REQ) && n_first < 3'(5 + `LONG)));
            r_gap:    assume (!opened || vld || (pn == '0 && (n_first >= 3'(5 + `LONG) || (n_first == 3'(3 + `LONG) && (now_up || was_up)) || held == 3'd4)));
`endif
`ifdef NO_REGS
            r_noregs: assume (!(begins && kind == REGS));
`endif
        end
    end

    // ---------------------------------------------------------------- the base die: registers of the sideband with the multiplexer, adapter
`ifdef IRQ
    wire irq = irq_in;                                          // the interrupt of the channel comes and goes at any time
`else
    wire irq = 1'b0;
`endif
    logic [31:0] a_lp_cfg, a_pl_cfg, sb_wdata, aq_wdata, ao_rdata, r_lp_cfg;
    logic        a_lp_cfg_vld, a_pl_cfg_crd, a_pl_cfg_vld, a_lp_cfg_crd, r_lp_cfg_vld;
    hbf_sbreg #(.CSR_LIMIT(CSR_LIMIT)) u_reg (.clk, .rst_n, .adp_on(1'b1), .ch_on(1'b1), .a_lp_cfg, .a_lp_cfg_vld, .a_pl_cfg_crd, .a_pl_cfg, .a_pl_cfg_vld, .a_lp_cfg_crd,
        .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg(word), .r_pl_cfg_vld(vld), .r_lp_cfg_crd,
        .sb_valid(), .sb_ack, .sb_we(), .sb_mmio(), .sb_addr(), .sb_wdata, .sb_rdata(32'd0), .sb_err,
        .ao_valid(1'b0), .ao_ack(), .ao_we(1'b0), .ao_addr(12'd0), .ao_wdata(32'd0), .ao_rdata, .aq_valid(), .aq_ack(1'b0), .aq_we(), .aq_addr(), .aq_wdata, .aq_rdata(32'd0),
        .irq(irq), .lk_stat('0), .ev_bad());
    logic put_cap, put_want, put_req, put_rsp, put_wait, put_pmnak, put_parnak;
    logic got_cap, cap_fits, got_own, own_num, got_want, got_req, got_rsp, got_wait, got_pm, got_parity;
    ucie_adapter_sb u_sb (.*, .ev_bad(), .r_lp_cfg(a_lp_cfg), .r_lp_cfg_vld(a_lp_cfg_vld), .r_pl_cfg_crd(a_pl_cfg_crd), .r_pl_cfg(a_pl_cfg), .r_pl_cfg_vld(a_pl_cfg_vld),
        .r_lp_cfg_crd(a_lp_cfg_crd));
    logic rx_open, tx_en;
    ucie_adapter_lsm #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT)) u_lsm (.*, .lp_state_req(ST_ACTIVE), .lp_wake_req(1'b1), .lp_clk_ack(1'b1), .lp_linkerror(1'b0),
        .r_pl_inband_pres(1'b1), .r_pl_trainerror(1'b0), .r_pl_clk_req(1'b1), .r_pl_wake_ack(1'b1), .give_up(1'b0), .progress(1'b0),
        .pl_stallreq(), .pl_state_sts(), .pl_inband_pres(), .pl_clk_req(), .pl_wake_ack(), .pl_rx_active_req(), .r_lp_state_req(), .r_lp_linkerror(), .r_lp_stallack(), .r_lp_clk_ack(),
        .r_lp_wake_req(), .fdi_open(), .num_in_crc(), .link_up(), .cause(), .ev_retrain());

    logic [3:0] st_q;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) begin st_q <= '0; opened <= 1'b0; end else begin st_q <= u_lsm.st; opened <= opened || u_lsm.st == ACTIVE; end
    always @(posedge clk) if (seen && rst_n) begin
        a_new:   assert (!(u_lsm.rsp_in && u_lsm.up));                                  // no answer is a new one, so none may count
`ifndef LONG
        c_first: cover (u_lsm.st == ACTIVE && st_q == SHAKE);
        c_down:  cover (opened && !u_lsm.up);
        c_old:   cover (trained && got_rsp);
        c_shake: cover (trained && u_lsm.st == SHAKE);
`endif
`ifdef SEEN
        c_there: cover (trained && got_rsp);                                            // the old answer reaches the adapter at all
        c_back:  cover (trained && u_lsm.up && u_lsm.st == SHAKE);                      // and behind it the RDI is Active again
        c_irq:   cover (trained && got_rsp && u_reg.t_irq && u_reg.t_valid);            // while a report of the interrupt is under way
`elsif LONG
        c_late:  cover (trained && got_rsp && u_lsm.up);                                // it reaches the adapter when the RDI is Active again
`else
        c_again: cover (trained && u_lsm.st == ACTIVE && st_q == SHAKE);                // open again, with nothing but an old answer
`endif
    end
endmodule
