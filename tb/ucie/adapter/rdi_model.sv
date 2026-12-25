// rdi_model: both logical PHYs and the wires of one UCIe module, seen at the two RDIs. A model, not a design.
//
// Side 0 is the NPU, side 1 the base die; direction d goes from side d to side 1-d.
// Main band: a flit taken at edge T is sampled by the other adapter at edge T + cfg_lat. On the way it may be
// damaged, vanish without a trace, come twice, or come with a framing error; at random with the rates cfg_*,
// or flit by flit after a plan (one entry per flit taken, see op_t). Random damage is always such that a CRC can
// show it, see unseen().
// Sideband: whole packets of 32-bit words with credits, delivered cfg_sb_lat cycles later, in order; they may
// get lost. Damage happens on the wire, in groups of 64 bits, before the other PHY cuts the groups into packets: it has
// only the opcode it has received, so a damaged header can turn its data into a packet of their own. This PHY hands over
// damaged packets, too. One bit at random, sometimes a whole group; or after a plan, see sb_plan.
// States: training, Active when both adapters ask for it, stall handshake and Retrain, LinkError. The two
// sides change state cfg_skew cycles apart. After a Retrain the RDIs become Active only when all sideband messages
// from before have been delivered, as the adapter demands it (ucie_adapter_lsm).
`default_nettype none
module rdi_model #(
    parameter int TRAIN   = 48,                 // cycles a training takes
    parameter int PLAN_LG = 17
) (
    input  wire                clk,
    input  wire                rst_n,
    input  wire  [7:0]         cfg_lat,         // 1..255
    input  wire  [15:0]        cfg_sb_lat,
    input  wire  [9:0]         cfg_trdy_pm,     // cycles per 1000 with pl_trdy low
    input  wire  [7:0]         cfg_skew,
    input  wire                cfg_cut,         // a Retrain loses what is on the way
    input  wire  [1:0][31:0]   cfg_err,         // by direction, in 1/2**32: damaged
    input  wire  [1:0][31:0]   cfg_lose,        // vanishes
    input  wire  [1:0][31:0]   cfg_twice,       // comes twice
    input  wire  [1:0][31:0]   cfg_frame,       // comes with pl_error, or pl_error comes without a flit
    input  wire  [6:0]         cfg_kinds,       // kinds of damage to choose from, see damage()
    input  wire  [1:0]         cfg_stuck,       // a lane sticks at 0 in this direction ...
    input  wire  [5:0]         cfg_stuck_lane,  // ... this one
    input  wire  [31:0]        cfg_sb_lose,     // sideband packets, both directions
    input  wire  [31:0]        cfg_sb_err,
    input  wire                do_retrain,
    input  wire                do_stall,        // stop the traffic for a while without leaving Active
    input  wire                do_linkerror,
    input  wire                plan_on,         // rising edge: read <dir>/plan0.hex and plan1.hex, start at entry 0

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
    output logic [1:0]         pl_cfg_crd,      // room for one more packet of the adapter
    output logic [1:0][31:0]   pl_cfg,
    output logic [1:0]         pl_cfg_vld,
    input  wire  [1:0]         lp_cfg_crd,      // the adapter has taken one packet

    output logic [31:0]        n_sent [2],      // flits taken, by direction
    output logic [31:0]        n_hurt [2],      // of these damaged, lost, doubled or marked
    output logic [31:0]        n_trains,
    output logic [31:0]        n_sb_hurt
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_LINKERROR = 4'hA, ST_RETRAIN = 4'hB;
    localparam int CREDITS = 4;

    // ------------------------------------------------------------ main band
    typedef enum logic [2:0] {OK, FLIP, LOSE, TWICE, MARK, HOLE, JUNK, LIE} op_t;   // flip bit `arg`, vanish, come twice, come
    typedef struct packed {logic [4:0] arg_hi; op_t op; logic [7:0] arg_lo;} plan_t; // marked, only the mark comes, all bits random, see lie()
    typedef struct {int t; logic v; logic e; logic [2047:0] d;} flit_t;
    flit_t air [2][$];
    plan_t plan [2][1 << PLAN_LG];
    int    plan_i [2];
    // by direction and kind of message: how many of them after the reset are damaged (128 + n up to 254: only the one after n
    // others), and which bit is flipped (128: they vanish; 128 + an odd bit: this one and the one before it)
    typedef struct packed {logic [7:0] times; logic [7:0] place;} sb_plan_t;
    sb_plan_t sb_plan [2][8];
    logic  plan_q;
    int    now;
    string dir;
    initial if (!$value$plusargs("dir=%s", dir)) dir = ".";

    function automatic logic chance(input logic [31:0] share);
        return share != 0 && $urandom() < share;
    endfunction

    // bit of the flit that lane l carries in unit interval u: byte l of 64-byte group u/8
    function automatic int on_lane(input int l, input int u);
        return ((u / 8) * 64 + l) * 8 + u % 8;
    endfunction

    function automatic logic [2047:0] damage(input logic [2047:0] d);
        int k, n, p, l;
        damage = d;
        do k = int'($urandom_range(6)); while (!cfg_kinds[k]);
        case (k)
            0: damage[$urandom_range(2047)] ^= 1'b1;                            // one bit
            1: begin                                                            // two or three bits, first half, second or both
                p = int'($urandom_range(2047));
                damage[p] ^= 1'b1;
                n = int'($urandom_range(2047, 1));
                damage[(p + n) % 2048] ^= 1'b1;
                if ($urandom_range(1) == 1) damage[(p + n / 2 + 1) % 2048] ^= (n > 3);
            end
            2: begin                                                            // burst of up to 16 bits in the order of the CRC
                n = int'($urandom_range(15));
                p = int'($urandom_range(1023 - n)) + 1024 * int'($urandom_range(1));
                damage[p]     ^= 1'b1;
                for (int i = 1; i < n; i++) damage[p + i] ^= $urandom_range(1) == 1;
                if (n != 0) damage[p + n] ^= 1'b1;
            end
            3: begin                                                            // one lane, 2 to 32 unit intervals
                l = int'($urandom_range(63));
                n = int'($urandom_range(32, 2));
                p = int'($urandom_range(32 - n));
                damage[on_lane(l, p)] ^= 1'b1;
                for (int i = 1; i < n; i++) damage[on_lane(l, p + i)] ^= $urandom_range(1) == 1;
            end
            4: begin                                                            // all lanes, 1 to 4 unit intervals
                n = int'($urandom_range(4, 1));
                p = int'($urandom_range(32 - n));
                for (int i = 0; i < n; i++) for (l = 0; l < 64; l++) damage[on_lane(l, p + i)] ^= $urandom_range(1) == 1;
            end
            5: for (int i = 0; i < 64; i++) damage[32 * i +: 32] = $urandom();  // nothing left of it
            default: damage[15:0] ^= 16'($urandom_range(65535, 1));             // header
        endcase
    endfunction

    // Damage x that both CRCs miss: the flit still looks sound and no receiver can tell. That happens to 1 in 65,536 of
    // the flits hit on all lanes of one half (test crc_strength), so now and then in the tests.
    function automatic logic unseen(input logic [2047:0] x);
        logic [15:0] p;
        logic [1:0][15:0] r;
        p = 16'h8005;                               // what x^16 leaves after the division by the polynomial of the CRC
        for (int h = 0; h < 2; h++) r[h] = x[1024 * h + 1008 +: 16];
        for (int b = 0; b < 1008; b++) begin
            for (int h = 0; h < 2; h++) if (x[1024 * h + b]) r[h] ^= p;
            p = {p[14:0], 1'b0} ^ (p[15] ? 16'h8005 : 16'h0);
        end
        return r == '0;
    endfunction

    // An Ack or Nak speaks of another flit: its number moved on by arg, as a Nak if bit 8 is set, with a CRC that fits.
    // 255: the number becomes 0, which does not exist. Bit 9: a flit that names its own number lies, too.
    function automatic logic [2047:0] lie(input logic [2047:0] d, input logic [9:0] arg);
        logic [15:0] x, r;
        logic [7:0]  n;
        lie = d;
        if (d[15:14] != 2'b00 || arg[9]) begin
            n = arg[7:0] == 8'd255 ? 8'd0 : 8'((int'({d[3:0], d[11:8]}) + int'(arg[7:0]) - 1) % 255 + 1);
            lie[3:0]  = n[7:4];
            lie[11:8] = n[3:0];
            if (arg[8] && d[15:14] != 2'b00) lie[15:14] = 2'b10;
            x = lie[15:0] ^ d[15:0];
            r = 16'h8005;                       // what x^16 leaves after the division by the polynomial of the CRC
            for (int b = 0; b < 16; b++) begin
                if (x[b]) lie[1008 +: 16] ^= r;
                r = {r[14:0], 1'b0} ^ (r[15] ? 16'h8005 : 16'h0);
            end
        end
    endfunction

    logic [1:0] on;                                                             // side s takes and delivers flits
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            now <= 0; plan_q <= 1'b0;
            pl_valid <= '0; pl_error <= '0; pl_trdy <= '0;
            for (int d = 0; d < 2; d++) begin
                air[d].delete(); plan_i[d] = 0; n_sent[d] <= 0; n_hurt[d] <= 0;
            end
        end else begin
            now    <= now + 1;
            plan_q <= plan_on;
            if (plan_on && !plan_q) begin
                for (int d = 0; d < 2; d++) begin
                    for (int i = 0; i < (1 << PLAN_LG); i++) plan[d][i] = '0;
                    plan_i[d] = 0;
                end
                $readmemh({dir, "/plan0.hex"}, plan[0]);
                $readmemh({dir, "/plan1.hex"}, plan[1]);
                $readmemh({dir, "/sb_plan0.hex"}, sb_plan[0]);
                $readmemh({dir, "/sb_plan1.hex"}, sb_plan[1]);
            end
            for (int d = 0; d < 2; d++) begin
                if (lp_valid[d] && lp_irdy[d] && pl_trdy[d]) begin
                    automatic flit_t f = '{now + int'(cfg_lat) - 1, 1'b1, 1'b0, lp_data[d]};
                    automatic plan_t q = plan_on && plan_i[d] < (1 << PLAN_LG) ? plan[d][plan_i[d]] : '0;
                    automatic op_t   op = q.op;
                    plan_i[d]++;
                    if (chance(cfg_lose[d]))  op = LOSE;
                    if (chance(cfg_twice[d])) op = TWICE;
                    if (chance(cfg_frame[d])) op = $urandom_range(1) == 1 ? MARK : HOLE;
                    if (chance(cfg_err[d])) begin
                        f.d = damage(lp_data[d]);
                        while (unseen(f.d ^ lp_data[d])) begin
                            $display("UNSEEN: cycle %0d, direction %0d: damage that no CRC can show, drawn again", now, d);
                            f.d = damage(lp_data[d]);
                        end
                        n_hurt[d] <= n_hurt[d] + 1;
                    end
                    if (cfg_stuck[d]) for (int u = 0; u < 32; u++) f.d[on_lane(int'(cfg_stuck_lane), u)] = 1'b0;
                    if (op == FLIP) f.d[{q.arg_hi[2:0], q.arg_lo}] ^= 1'b1;
                    if (op == JUNK) for (int i = 0; i < 64; i++) f.d[32 * i +: 32] = $urandom();
                    if (op == LIE)  f.d = lie(f.d, {q.arg_hi[1:0], q.arg_lo});
                    if (op == MARK || op == HOLE) f.e = 1'b1;
                    if (op == HOLE) f.v = 1'b0;
                    if (op != LOSE)  air[d].push_back(f);
                    if (op == TWICE) air[d].push_back(f);
                    if (op != OK && (op != LIE || f.d != lp_data[d])) n_hurt[d] <= n_hurt[d] + 1;
                    n_sent[d] <= n_sent[d] + 1;
                end
                pl_valid[1-d] <= 1'b0;
                pl_error[1-d] <= 1'b0;
                if (air[d].size() != 0 && air[d][0].t <= now) begin
                    automatic flit_t f = air[d].pop_front();
                    pl_valid[1-d] <= f.v && on[1-d];
                    pl_error[1-d] <= f.e && on[1-d];
                    pl_data[1-d]  <= f.d;
                end
                pl_trdy[d] <= on[d] && !(pl_stallreq[d] && lp_stallack[d]) && $urandom_range(999) >= 32'(cfg_trdy_pm);
            end
            if (cfg_cut && state == P_TRAIN) for (int d = 0; d < 2; d++) air[d].delete();
        end

    // ------------------------------------------------------------ states
    typedef enum logic [2:0] {P_BOOT, P_UP, P_ACTIVE, P_STALL, P_TRAIN, P_DEAD, P_PAUSE} phase_t;
    phase_t     state;
    int         cnt;
    logic [1:0] nop_seen, late;                 // a side that has asked for nothing since the last Active
    logic [1:0] sb_busy;                        // messages of this side are on their way
    assign late = {cnt < int'(cfg_skew), 1'b0};
    assign on = {pl_state_sts[1] == ST_ACTIVE, pl_state_sts[0] == ST_ACTIVE};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            state <= P_BOOT; cnt <= 0; nop_seen <= '0; n_trains <= 0;
            pl_state_sts <= {2{ST_RESET}}; pl_inband_pres <= '0; pl_trainerror <= '0; pl_stallreq <= '0;
            pl_clk_req <= '0; pl_wake_ack <= '0;
        end else begin
            cnt         <= cnt + 1;
            pl_wake_ack <= lp_wake_req;
            pl_clk_req  <= '1;
            for (int s = 0; s < 2; s++)
                if (pl_state_sts[s] == ST_ACTIVE) nop_seen[s] <= 1'b0;
                else if (lp_state_req[s] == ST_RESET) nop_seen[s] <= 1'b1;
            case (state)
                P_BOOT: if (cnt >= TRAIN) begin
                    for (int s = 0; s < 2; s++) if (!(s == 1 && cnt < TRAIN + int'(cfg_skew))) pl_inband_pres[s] <= 1'b1;
                    if (&pl_inband_pres && &lp_clk_ack) begin state <= P_UP; cnt <= 0; end
                end
                // both adapters have asked for Active, after they had asked for nothing
                P_UP: if (pl_state_sts[0] != ST_ACTIVE && (lp_state_req != {2{ST_ACTIVE}} || nop_seen != '1)) cnt <= 0;
                else if (cnt >= 4) begin
                    for (int s = 0; s < 2; s++) if (!(s == 1 && cnt < 4 + int'(cfg_skew))) pl_state_sts[s] <= ST_ACTIVE;
                    if (pl_state_sts == {2{ST_ACTIVE}}) state <= P_ACTIVE;
                end
                P_ACTIVE: if (do_retrain || lp_state_req[0] == ST_RETRAIN || lp_state_req[1] == ST_RETRAIN) begin
                    pl_stallreq <= '1;
                    n_trains    <= n_trains + 1;
                    state       <= P_STALL;
                end
                else if (do_stall) begin pl_stallreq <= '1; state <= P_PAUSE; cnt <= 0; end
                P_PAUSE: if (&lp_stallack && cnt > 30) begin pl_stallreq <= '0; state <= P_ACTIVE; end
                P_STALL: if (&lp_stallack && (cfg_cut || (air[0].size() == 0 && air[1].size() == 0 && pl_valid == '0 && pl_error == '0))) begin
                    state <= P_TRAIN;
                    cnt   <= 0;
                end
                P_TRAIN: begin
                    for (int s = 0; s < 2; s++) if (!late[s]) begin
                        pl_state_sts[s] <= ST_RETRAIN;
                        if (pl_state_sts[s] == ST_RETRAIN) pl_stallreq[s] <= 1'b0;
                    end
                    if (cnt >= TRAIN + int'(cfg_skew) && sb_busy == '0) begin state <= P_UP; cnt <= 0; end
                end
                default: ;
            endcase
            // one side gives up: it sees LinkError at once, the other after a message over the sideband
            for (int s = 0; s < 2; s++)
                if (lp_linkerror[s] || do_linkerror) begin
                    state           <= P_DEAD;
                    pl_state_sts[s] <= ST_LINKERROR;
                    pl_stallreq[s]  <= 1'b0;
                    if (do_linkerror) pl_trainerror[s] <= 1'b1;
                    if (state != P_DEAD) cnt <= 0;
                end
            if (state == P_DEAD && cnt >= int'(cfg_sb_lat)) begin
                pl_state_sts <= {2{ST_LINKERROR}};
                pl_stallreq  <= '0;
            end
        end

    // ------------------------------------------------------------ sideband, per sending side
    logic [1:0] ready;                          // two clock edges in reset: before that the registers hold anything
    initial ready = '0;
    always @(posedge clk) if (!rst_n) ready <= {ready[0], 1'b1};
    // packets that bring data (HBF specification, table 14)
    function automatic logic has_data(input logic [4:0] op);
        return op inside {5'd1, 5'd3, 5'd5, 5'd9, 5'd11, 5'd13, 5'd17, 5'd24, 5'd25, 5'd27};
    endfunction
    // kinds of messages for the plan: vendor message, capabilities, Req.Active, Rsp.Active, "not yet", others
    function automatic int kind(input logic [63:0] h);
        case (h[21:14])
            8'hFF:   return 0;
            8'h01:   return 1;
            8'h03:   return 2;
            8'h04:   return h[55:40] == 16'hFFFF ? 4 : 3;
            default: return 5;
        endcase
    endfunction
    for (genvar s = 0; s < 2; s++) begin : sb
        typedef struct {int t; int n; logic lost; logic [127:0] d;} pkt_t;
        pkt_t         q [$], cut [$];                           // on the wire; at the other PHY, as it has cut them
        logic [127:0] in, cur;
        logic [63:0]  head;                                     // waits at the other PHY for its data
        logic         half;
        int           n_in, n_out, left, free, held, last_t;    // words; packets the adapter may still send; given to the other side
        int           seen [8];                                 // messages of each kind
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                q.delete(); cut.delete(); n_in = 0; left = 0; free = CREDITS; held = 0; last_t = 0; half = 1'b0;
                for (int k = 0; k < 8; k++) seen[k] = 0;
                pl_cfg_crd[s] <= 1'b0; pl_cfg_vld[1-s] <= 1'b0; n_sb[s] <= 0; sb_busy[s] <= 1'b0;
            end else if (ready[1]) begin
                pl_cfg_crd[s]   <= 1'b0;
                pl_cfg_vld[1-s] <= 1'b0;
                if (lp_cfg_crd[1-s]) begin
                    assert (held > 0) else $error("side %0d gives back a credit it does not have", 1 - s);
                    held--;
                end
                if (lp_cfg_vld[s]) begin
                    if (n_in == 0) begin
                        in = '0;
                        assert (free > 0) else $error("side %0d: sideband packet without credit", s);
                        free--;
                    end
                    in[32 * n_in +: 32] = lp_cfg[s];
                    n_in++;
                    if (n_in == (has_data(in[4:0]) ? 4 : 2)) begin
                        automatic pkt_t p = '{0, n_in, chance(cfg_sb_lose), in};
                        automatic int   k = kind(in[63:0]);
                        automatic int   times = int'(sb_plan[s][k].times);
                        automatic logic [7:0] place = sb_plan[s][k].place;
                        // 800 Mbit/s and 32 bit-times of silence: 40 cycles per word, 40 between packets
                        last_t = (now > last_t ? now : last_t) + 40 * n_in + 40;
                        p.t = (cfg_sb_lat < 16'd120 ? now : last_t) + int'(cfg_sb_lat);
                        if (chance(cfg_sb_err)) begin
                            if ($urandom_range(3) == 0) p.d[64 * $urandom_range(n_in / 2 - 1) +: 64] = {$urandom(), $urandom()};
                            else                        p.d[$urandom_range(32 * n_in - 1)] ^= 1'b1;
                        end
                        if (plan_on && (times inside {[128:254]} ? seen[k] == times - 128 : seen[k] < times)) begin
                            if (place == 8'd128) p.lost = 1'b1;
                            else begin
                                p.d[place[6:0]] ^= 1'b1;
                                if (place[7]) p.d[place[6:0] ^ 7'd1] ^= 1'b1;
                            end
                        end
                        seen[k]++;
                        if (p.lost || p.d != in) n_sb[s] <= n_sb[s] + 1;
                        q.push_back(p);
                        n_in = 0;
                    end
                end
                if (left == 0 && cut.size() == 0 && q.size() != 0 && q[0].t <= now && held < CREDITS) begin
                    automatic pkt_t p = q.pop_front();
                    pl_cfg_crd[s] <= 1'b1;
                    free++;
                    if (!p.lost) for (int i = 0; i < p.n / 2; i++) begin
                        automatic logic [63:0] g = p.d[64 * i +: 64];
                        if (half)                  cut.push_back('{0, 4, 1'b0, {g, head}});
                        else if (!has_data(g[4:0])) cut.push_back('{0, 2, 1'b0, {64'd0, g}});
                        head = g;
                        half = !half && has_data(g[4:0]);
                    end
                end
                if (left == 0 && cut.size() != 0 && held < CREDITS) begin
                    automatic pkt_t p = cut.pop_front();
                    cur = p.d; n_out = p.n; left = p.n; held++;
                end
                if (left != 0 && $urandom_range(3) != 0) begin  // gaps between the words
                    pl_cfg_vld[1-s] <= 1'b1;
                    pl_cfg[1-s]     <= cur[32 * (n_out - left) +: 32];
                    left--;
                end
                sb_busy[s] <= n_in != 0 || q.size() != 0 || cut.size() != 0 || left != 0;
            end
    end
    logic [31:0] n_sb [2];
    assign n_sb_hurt = n_sb[0] + n_sb[1];
endmodule
`default_nettype wire
