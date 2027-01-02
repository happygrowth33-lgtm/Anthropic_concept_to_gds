// phy_model: the two UCIe PHYs of one channel and the wires between them, seen at the two RDIs. A model, not a design.
//
// Side 0 is the NPU, side 1 the base die. Each side has a reset for its sideband and one for its main band. The main
// band trains when both sides are out of reset. A side that loses its partner in operation sees LinkError after LOSS
// cycles and then needs a reset of its own; training starts when both have had one.
// Both RDIs belong to `clk`. The base die's own clock is the same one, but stands still while its sideband is in reset.
//
// Main band as in tb/ucie/adapter/rdi_model.sv: latency, gaps, damaged flits, stall handshake, Retrain, LinkError. It becomes
// Active only after all sideband packets that were handed over before have been delivered, as with a PHY that asks for Active
// over the same sideband (rule of the adapter).
// Sideband: whole packets with credits, in order, at 800 Mbit/s (40 cycles per word and 40 of silence); they can be lost or
// damaged at random or on demand. Over the wire go groups of 64 bits. The receiver cuts them into packets by the opcode as it
// has come (ucie_sideband_rx): a damaged one ends a packet too early, or makes it wait for the next group, however long. Raw
// packets can be put in at the NPU side, and what the base die sends is written down, apart from messages (those of the
// adapter, interrupts).
`default_nettype none
module phy_model #(
    parameter int TRAIN = 48,                           // cycles
    parameter int LOSS  = 200,
    parameter int LOG   = 64                            // packets written down
) (
    input  wire                clk,
    input  wire  [1:0]         sb_rst_n,                // may change at any time
    input  wire  [1:0]         mb_rst_n,

    input  wire  [7:0]         cfg_lat,                 // cycles, 1..255
    input  wire  [9:0]         cfg_trdy_pm,             // cycles per 1000 without pl_trdy
    input  wire  [31:0]        cfg_err,                 // share of damaged flits, in 1/2**32
    input  wire  [1:0]         bad_go,                  // changes: the next flit of that side with something in it is damaged
    input  wire  [15:0]        cfg_sb_lat,
    input  wire  [31:0]        cfg_sb_lose,             // sideband packets, in 1/2**32
    input  wire  [31:0]        cfg_sb_err,
    input  wire                cfg_drop_irq,            // the interrupt messages of the base die get lost
    input  wire                do_retrain,
    input  wire                do_linkerror,
    input  wire                inj_go,                  // changes: send inj_d from the NPU to the base die
    input  wire  [127:0]       inj_d,
    input  wire  [2:0]         inj_n,                   // its words on the wire; 0: as the opcode says
    output logic [31:0]        log_n,                   // packets written down so far
    input  wire  [7:0]         log_i,
    output logic [127:0]       log_q,
    output logic [1:0][31:0]   n_sb,                    // packets by sender
    output logic [1:0][31:0]   n_flits,
    output logic [2:0][31:0]   n_crd,                   // credits in the headers of the base die's flits: write requests, read requests, write data
    output logic               active,                  // the main band is Active at both sides
    output logic [15:0]        state,                   // for messages: requests [2][4], partner missed [2], LinkError [2], phase

    input  wire  [1:0]         lp_valid,
    input  wire  [1:0]         lp_irdy,
    input  wire  [1:0][2047:0] lp_data,
    output logic [1:0]         pl_trdy,
    output logic [1:0]         pl_valid,
    output logic [1:0][2047:0] pl_data,
    output logic [1:0]         pl_error,
    input  wire  [1:0][3:0]    lp_state_req,
    output logic [1:0][3:0]    pl_state_sts,
    output logic [1:0]         pl_inband_pres,
    input  wire  [1:0]         lp_linkerror,
    output logic [1:0]         pl_trainerror,
    output logic [1:0]         pl_stallreq,
    input  wire  [1:0]         lp_stallack,
    output logic [1:0]         pl_clk_req,
    input  wire  [1:0]         lp_clk_ack,
    input  wire  [1:0]         lp_wake_req,
    output logic [1:0]         pl_wake_ack,
    input  wire  [1:0][31:0]   lp_cfg,
    input  wire  [1:0]         lp_cfg_vld,
    output logic [1:0]         pl_cfg_crd,
    output logic [1:0][31:0]   pl_cfg,
    output logic [1:0]         pl_cfg_vld,
    input  wire  [1:0]         lp_cfg_crd
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_LINKERROR = 4'hA, ST_RETRAIN = 4'hB;
    localparam int CREDITS = 4;
    int now;
    initial now = 0;
    function automatic logic chance(input logic [31:0] share);
        return share != 0 && $urandom() < share;
    endfunction

    // ------------------------------------------------------------ main band: states
    typedef enum logic [2:0] {P_OFF, P_TRAIN, P_UP, P_ACTIVE, P_STALL, P_AGAIN, P_DEAD} phase_t;
    phase_t     phase;
    int         cnt;
    int         gone [2];                               // cycles since the partner went away; 0: it did not
    logic [1:0] dead, nop_seen, mb;
    logic [1:0] settled;                                // by sender: its packets from before P_UP have been delivered
    initial begin phase = P_OFF; mb = '0; dead = '0; cnt = 0; gone[0] = 0; gone[1] = 0; settled = '0; end
    assign active = phase == P_ACTIVE;
    assign state  = {lp_state_req, gone[1] != 0, gone[0] != 0, dead, 1'b0, phase};
    always @(posedge clk) begin
        mb  <= mb_rst_n;
        cnt <= cnt + 1;
        for (int s = 0; s < 2; s++) begin
            pl_wake_ack[s] <= lp_wake_req[s] && mb[s];
            pl_clk_req[s]  <= mb[s];
            if (pl_state_sts[s] == ST_ACTIVE) nop_seen[s] <= 1'b0;
            else if (lp_state_req[s] == ST_RESET) nop_seen[s] <= 1'b1;
        end
        case (phase)
            P_OFF:   if (&mb && dead == '0 && gone[0] == 0 && gone[1] == 0) begin phase <= P_TRAIN; cnt <= 0; end
            P_TRAIN: if (cnt >= TRAIN) begin
                pl_inband_pres <= '1;
                if (&pl_inband_pres && &lp_clk_ack) begin phase <= P_UP; cnt <= 0; end
            end
            P_UP: if (lp_state_req != {2{ST_ACTIVE}} || nop_seen != '1 || settled != '1) cnt <= 0;
            else if (cnt >= 4) begin pl_state_sts <= {2{ST_ACTIVE}}; phase <= P_ACTIVE; end
            P_ACTIVE: if (do_retrain || lp_state_req[0] == ST_RETRAIN || lp_state_req[1] == ST_RETRAIN) begin
                pl_stallreq <= '1;
                phase       <= P_STALL;
            end
            P_STALL: if (&lp_stallack && air[0].size() == 0 && air[1].size() == 0 && pl_valid == '0) begin
                phase <= P_AGAIN; cnt <= 0; pl_state_sts <= {2{ST_RETRAIN}};
            end
            P_AGAIN: begin
                pl_stallreq <= '0;
                if (cnt >= TRAIN) begin phase <= P_UP; cnt <= 0; end
            end
            default: ;
        endcase
        // LinkError: asked for by one side or by the test, both sides see it
        if (phase != P_OFF && phase != P_TRAIN && phase != P_DEAD && ((lp_linkerror & mb) != '0 || do_linkerror)) begin
            phase <= P_DEAD; dead <= '1;
        end
        for (int s = 0; s < 2; s++) begin
            if (gone[s] != 0) gone[s] <= gone[s] + 1;
            if (gone[s] == LOSS) dead[s] <= 1'b1;
            if (dead[s]) begin
                pl_state_sts[s] <= ST_LINKERROR; pl_trainerror[s] <= 1'b1; pl_stallreq[s] <= 1'b0; pl_inband_pres[s] <= 1'b1;
            end
            if (!mb[s]) begin
                // this side is in reset; the other one misses it if there was a link
                pl_state_sts[s] <= ST_RESET; pl_inband_pres[s] <= 1'b0; pl_trainerror[s] <= 1'b0; pl_stallreq[s] <= 1'b0;
                nop_seen[s] <= 1'b0; dead[s] <= 1'b0; gone[s] <= 0;
                phase <= P_OFF;
                if (phase != P_OFF && phase != P_TRAIN && phase != P_DEAD && mb[1-s] && gone[1-s] == 0) gone[1-s] <= 1;
                if (phase == P_TRAIN) pl_inband_pres <= '0;
            end
        end
    end

    // ------------------------------------------------------------ main band: flits
    typedef struct {int t; logic [2047:0] d;} flit_t;
    flit_t air [2][$];
    logic [1:0] bad_q, bad;
    initial begin n_flits = '0; n_crd = '0; bad_q = '0; bad = '0; end
    // Header of a flit of the AXI-over-UCIe link: bytes 128 and 129, three bits for each kind of credit, 0 1 4 8 16 32 64 128. Sent again
    // means counted again.
    function automatic logic [31:0] worth(input logic [2:0] code);
        return code < 3'd2 ? 32'(code) : 32'd1 << code;
    endfunction
    always @(posedge clk) begin
        now <= now + 1;
        for (int d = 0; d < 2; d++) begin
            if (lp_valid[d] && lp_irdy[d] && pl_trdy[d]) begin
                automatic flit_t f = '{now + int'(cfg_lat) - 1, lp_data[d]};
                automatic logic  full = lp_data[d][7:6] == 2'b11;       // from the protocol layer, not one of the adapter's own
                if (chance(cfg_err) || (bad[d] && full)) begin
                    automatic int quarter = int'($urandom_range(3));    // any one first, so that now and then only the second half of the flit is damaged
                    for (int i = 0; i < 1 + int'($urandom_range(3)); i++) begin
                        automatic int b = 512 * ((i + quarter) % 4) + int'($urandom_range(511));    // never the same bit twice
                        f.d[b] ^= 1'b1;
                    end
                end
                if (full) bad[d] <= 1'b0;
                if (d == 1 && full) for (int k = 0; k < 3; k++) n_crd[k] <= n_crd[k] + worth(lp_data[1][1024 + 3*k +: 3]);
                air[d].push_back(f);
                n_flits[d] <= n_flits[d] + 1;
            end
            pl_valid[1-d] <= 1'b0;
            pl_error[1-d] <= 1'b0;
            if (air[d].size() != 0 && air[d][0].t <= now) begin
                automatic flit_t f = air[d].pop_front();
                pl_valid[1-d] <= pl_state_sts[1-d] == ST_ACTIVE;
                pl_data[1-d]  <= f.d;
            end
            pl_trdy[d] <= (phase == P_ACTIVE || phase == P_STALL) && !(pl_stallreq[d] && lp_stallack[d]) && $urandom_range(999) >= 32'(cfg_trdy_pm);
        end
        bad_q <= bad_go;
        for (int d = 0; d < 2; d++) if (bad_go[d] != bad_q[d]) bad[d] <= 1'b1;
        if (phase == P_OFF || phase == P_DEAD || mb != '1) begin
            air[0].delete(); air[1].delete(); pl_trdy <= '0; pl_valid <= '0;
        end
    end

    // ------------------------------------------------------------ sideband, per sending side
    logic [1:0] sb;
    logic       inj_q;
    logic [127:0] log_d [LOG];
    assign log_q = log_d[32'(log_i) % LOG];
    initial begin sb = '0; log_n = 0; inj_q = 1'b0; end
    always @(posedge clk) begin sb <= sb_rst_n; inj_q <= inj_go; end
    // 5 bits of opcode: these have 64 bits of data (figure 10 of the HBF specification); 32-bit data fill a whole 64-bit phase
    function automatic logic has_data(input logic [4:0] op);
        return op inside {5'b00001, 5'b00011, 5'b00101, 5'b01001, 5'b01011, 5'b01101, 5'b10001, 5'b11001, 5'b11000, 5'b11011};
    endfunction
    for (genvar s = 0; s < 2; s++) begin : side
        typedef struct {int t; int n; logic lost; logic ours; logic [127:0] d;} pkt_t;  // ours: put in by the test, no credit
        pkt_t         q [$];
        logic [127:0] in, cur;
        logic [63:0]  groups [$];                       // have come over the wire
        int           n_in, n_out, left, free, give, held, last_t;
        logic [31:0]  n_came, old;                      // packets that have arrived or got lost; number of the last one from before
        initial begin n_in = 0; left = 0; free = CREDITS; give = 0; held = 0; last_t = 0; n_sb[s] = 0; n_came = 0; old = 0; end
        function automatic logic whole();               // a packet waits to be handed over
            return groups.size() > (groups.size() != 0 && has_data(groups[0][4:0]) ? 1 : 0);
        endfunction
        always @(posedge clk) begin
            pl_cfg_crd[s]   <= 1'b0;
            pl_cfg_vld[1-s] <= 1'b0;
            if (lp_cfg_crd[1-s] && sb[1-s]) begin
                assert (held > 0) else $error("side %0d returns a credit it does not have", 1 - s);
                held--;
            end
            if (lp_cfg_vld[s] && sb[s]) begin
                if (n_in == 0) begin
                    in = '0;
                    assert (free > 0) else $error("side %0d: sideband packet without credit", s);
                    free--;
                end
                in[32 * n_in +: 32] = lp_cfg[s];
                n_in++;
                if (n_in == (has_data(in[4:0]) ? 4 : 2)) begin
                    automatic pkt_t p = '{0, n_in, chance(cfg_sb_lose), 1'b0, in};
                    if (s == 1 && cfg_drop_irq && in[4:0] == 5'b10010 && in[21:14] == 8'hFF && in[39:32] == 8'h48) p.lost = 1'b1;
                    if (s == 1 && in[4:0] != 5'b10010 && in[4:0] != 5'b11011) begin
                        log_d[log_n % LOG] = in;
                        log_n = log_n + 1;
                    end
                    last_t = (now > last_t ? now : last_t) + 40 * n_in + 40;
                    p.t = (cfg_sb_lat < 16'd120 ? now : last_t) + int'(cfg_sb_lat);
                    if (chance(cfg_sb_err)) p.d[$urandom_range(32 * n_in - 1)] ^= 1'b1;
                    q.push_back(p);
                    n_sb[s] = n_sb[s] + 1;
                    n_in = 0;
                end
            end else if (n_in != 0) begin
                if (sb[s] && sb_rst_n[s]) assert (0) else $error("side %0d: gap inside a sideband packet", s);      // the reset may cut one
            end
            if (s == 0 && inj_go != inj_q) begin
                automatic pkt_t p = '{now + int'(cfg_sb_lat), inj_n != 0 ? 32'(inj_n) : has_data(inj_d[4:0]) ? 4 : 2, 1'b0, 1'b1, inj_d};
                q.push_back(p);
            end
            if (q.size() != 0 && q[0].t <= now && held < CREDITS && sb[1-s]) begin
                automatic pkt_t p = q.pop_front();
                if (!p.ours) begin give++; n_came++; end
                if (!p.lost) for (int i = 0; i < p.n / 2; i++) groups.push_back(p.d[64 * i +: 64]);
            end
            if (left == 0 && held < CREDITS && whole()) begin
                n_out = has_data(groups[0][4:0]) ? 4 : 2; left = n_out;
                cur   = '0;
                for (int i = 0; i < n_out / 2; i++) cur[64 * i +: 64] = groups.pop_front();
                held++;
            end
            if (left != 0 && $urandom_range(3) != 0) begin      // gaps between the words
                pl_cfg_vld[1-s] <= 1'b1;
                pl_cfg[1-s]     <= cur[32 * (n_out - left) +: 32];
                left--;
            end
            if (!sb[1-s]) begin                                 // nobody there: packets get lost
                while (q.size() != 0) begin
                    automatic pkt_t p = q.pop_front();
                    if (!p.ours) begin give++; n_came++; end
                end
                groups.delete(); left = 0; held = 0; pl_cfg_vld[1-s] <= 1'b0;
            end
            if (give != 0 && sb[s]) begin
                pl_cfg_crd[s] <= 1'b1;
                give--; free++;
            end
            if (!sb[s]) begin
                q.delete(); n_in = 0; free = CREDITS; give = 0; last_t = 0; n_came = n_sb[s]; pl_cfg_crd[s] <= 1'b0;
            end
            if (phase != P_UP) begin old = n_sb[s]; settled[s] <= 1'b0; end
            else if (n_came - old < 32'h8000_0000 && left == 0 && !whole()) settled[s] <= 1'b1;
        end
    end
endmodule
`default_nettype wire
