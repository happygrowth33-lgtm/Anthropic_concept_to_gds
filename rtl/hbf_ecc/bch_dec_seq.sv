// bch_dec_seq: the decoder of bch_dec for a user with one word at a time: the same answer, bit for bit, in 88 cycles instead
// of 9 (P = 16) and in an eighth of the area. hbf_boot reads a few dozen pages at start-up and has all the time.
//
//   LOAD     i_valid: the word is copied. The next one may come after o_valid
//   SYN      576 / P steps: P cells per step from the top, S1 S3 .. S11 by Horner's rule, zeros, parity
//   KEY      two cycles per step of Berlekamp-Massey without inversion (discrepancy, update), T steps
//   ROOT     576 / P steps: P positions per step from the bottom, wrong cells are turned on their way through the ring
//   LAST     roots = degree?  parity agrees?
// The word stands in a ring of 576 cells in the order of the powers of x and passes twice, so nothing is stored twice.
`default_nettype none
module bch_dec_seq
    import bch_code_pkg::*;
#(
    parameter int TAG_W = 8,                    // travels with the word, unchanged
    parameter int P     = 16                    // cells per step, a divisor of 576
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 i_valid,        // only while no other word is in here
    input  wire  [TAG_W-1:0]    i_tag,
    input  wire  [CW-1:0]       i_code,
    output logic                o_valid,        // all outputs as in bch_dec
    output logic [TAG_W-1:0]    o_tag,
    output logic [K-1:0]        o_data,
    output logic [2:0]          o_ncorr,
    output logic                o_uecc,
    output logic                o_erased
);
    localparam int STEPS = CW / P;
    localparam int PAD   = CW - N;              // the uppermost places of the ring do not belong to the code
    if (STEPS * P != CW || P < PAD) begin : g_bad $error("bch_dec_seq: P has to be a divisor of 576"); end

    typedef enum logic [2:0] {IDLE, SYN, DISC, UPD, COPY, ROOT, LAST} st_t;
    st_t                    st;
    logic [$clog2(STEPS):0] n;
    logic                   first, end_n;       // first step; last step
    logic [CW-1:0]          ring;               // bit k: coefficient of x^k
    logic                   mk, par;            // two or three marker cells read 1; parity of c[572:0]
    assign end_n = n == ($clog2(STEPS)+1)'(STEPS - 1);
    assign first = n == '0;

    // ------------------------------------------------------------ syndromes, zeros, parity
    logic [P-1:0]           top;
    gf_t  [T-1:0]           syn, syn_n;
    logic [3:0]             zeros;              // stops at ZMAX + 1
    logic [$clog2(P):0]     z_step;
    assign top = ring[CW-1 -: P];
    always_comb begin
        logic [P-1:0] cells;
        cells  = first ? top | ({P{1'b1}} << (P - PAD)) : top;
        z_step = '0;
        for (int i = 0; i < P; i++) z_step += ($clog2(P)+1)'(!cells[i]);
    end
    for (genvar j = 0; j < T; j++) begin : g_syn
        gf_t [P-1:0] a;
        for (genvar i = 0; i < P; i++) begin : g_cell
            assign a[i] = ALPHA[(2*j + 1) * i % Q] & {M{top[i]}};
        end
        always_comb begin
            syn_n[j] = first ? '0 : gf_cmul(syn[j], (2*j + 1) * P);
            for (int i = 0; i < P; i++) syn_n[j] ^= a[i];
        end
    end

    // ------------------------------------------------------------ key equation, as bm_step of bch_code_pkg
    // win[i] = S(2s+1-i): in place of looking the syndromes up, they pass by. S(2s+2) is the square of S(s+1) = win[s]
    logic [2:0]             s;
    gf_t  [T:0]             lam, win, prod;
    gf_t  [T-1:0]           b;
    gf_t                    gam, delta, delta_n;
    logic [3:0]             len;
    logic                   swap;
    for (genvar i = 0; i <= T; i++) begin : g_prod
        assign prod[i] = gf_mul(lam[i], win[i]);
    end
    always_comb begin
        delta_n = '0;
        for (int i = 0; i <= T; i++) delta_n ^= prod[i];
    end
    assign swap = delta != '0 && len <= 4'(s);

    // ------------------------------------------------------------ root search: loc[j] = Lambda_j a^(-j n P)
    gf_t  [T:0]             loc;
    logic [P-1:0]           root, turn;
    logic [3:0]             found;
    logic [2:0]             f_step;             // Lambda has 6 roots at most
    logic                   dirty, erased;
    for (genvar i = 0; i < P; i++) begin : g_pos
        gf_t v;
        always_comb begin
            v = loc[0];
            for (int j = 1; j <= T; j++) v ^= gf_cmul(loc[j], j * (Q - i));
        end
        assign root[i] = v == '0 && !(end_n && i >= P - PAD);
    end
    always_comb begin
        f_step = '0;
        for (int i = 0; i < P; i++) f_step += 3'(root[i]);
    end
    assign erased = mk && zeros <= 4'(ZMAX);
    assign turn   = root & {P{dirty && !erased}};

    // ------------------------------------------------------------ decision, as stage 9 of bch_dec
    logic                   mis, fail;
    logic [3:0]             ncb;
    assign mis  = par ^ len[0];
    assign ncb  = len + 4'(mis);
    assign fail = found != len || ncb > 4'(T);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= IDLE;
            o_valid  <= 1'b0;
            o_ncorr  <= '0;
            o_uecc   <= 1'b0;
            o_erased <= 1'b0;
        end else begin
            o_valid  <= st == LAST;
            o_erased <= st == LAST && erased;
            o_uecc   <= st == LAST && !erased && dirty && fail;
            o_ncorr  <= st != LAST || erased ? 3'd0 : dirty ? (fail ? 3'd0 : ncb[2:0]) : 3'(par);
            case (st)
                IDLE:    if (i_valid) st <= SYN;
                SYN:     if (end_n) st <= DISC;
                DISC:    st <= UPD;
                UPD:     st <= s == 3'(T - 1) ? COPY : DISC;
                COPY:    st <= ROOT;           // Lambda into loc
                ROOT:    if (end_n) st <= LAST;
                default: st <= IDLE;
            endcase
        end

    always_ff @(posedge clk) begin
        n <= (st == SYN || st == ROOT) && !end_n ? n + 1'b1 : '0;
        case (st)
            IDLE: if (i_valid) begin
                o_tag <= i_tag;
                ring  <= {PAD'(0), i_code[K-1:0], i_code[N-1:K]};
                par   <= i_code[N];
                mk    <= (i_code[MK] & i_code[MK+1]) | (i_code[MK] & i_code[MK+2]) | (i_code[MK+1] & i_code[MK+2]);
                zeros <= '0;
                found <= '0;
            end
            SYN: begin
                ring  <= {ring[CW-1-P:0], top};
                syn   <= syn_n;
                par   <= par ^ (^top);
                zeros <= 32'(zeros) + 32'(z_step) > ZMAX ? 4'(ZMAX + 1) : zeros + 4'(z_step);
                dirty <= syn_n != '0;
                // start of the key equation
                win   <= ((T+1)*M)'(syn_n[0]);
                lam   <= ((T+1)*M)'(1);
                b     <= (T*M)'(1);
                gam   <= gf_t'(1);
                len   <= '0;
                s     <= '0;
            end
            DISC: delta <= delta_n;
            UPD: begin
                for (int i = 0; i <= T; i++) lam[i] <= gf_mul(gam, lam[i]) ^ (i > 0 ? gf_mul(delta, b[i > 0 ? i-1 : 0]) : '0);
                for (int i = 0; i < T; i++)  b[i]   <= swap ? (i >= 1 ? lam[i-1] : '0) : (i >= 2 ? b[i-2] : '0);
                if (swap) begin
                    gam <= delta;
                    len <= {s, 1'b1} - len;
                end
                win <= {win[T-2:0], gf_sq(win[s]), s < 3'(T - 1) ? syn[s + 1'b1] : gf_t'(0)};
                s   <= s + 1'b1;
            end
            ROOT: begin
                ring  <= {ring[P-1:0] ^ turn, ring[CW-1:P]};
                found <= found + 4'(f_step);
            end
            default: ;
        endcase
        for (int j = 0; j <= T; j++) loc[j] <= st == ROOT ? gf_cmul(loc[j], j * (Q - P)) : lam[j];
    end
    assign o_data = ring[R +: K];

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_one: assert property (@(posedge clk) disable iff (!rst_n) i_valid |-> st == IDLE) else $error("bch_dec_seq: a word too early");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
