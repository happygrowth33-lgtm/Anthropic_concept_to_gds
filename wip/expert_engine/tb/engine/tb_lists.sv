// eng_lists with its RAMs and a reader that takes the chains apart, expert by expert, as the
// dispatcher does. What it finds goes to a file.
`default_nettype none
module tb_lists import eng_pkg::*; (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [G_W-1:0]      cfg_first,
    input  wire  [E_W:0]        cfg_n,
    input  wire  [K_W-1:0]      cfg_ktop,
    input  wire  [7:0]          cfg_pause,      // chance in 256 that the reader rests a cycle
    input  wire  [TOK_W:0]      cfg_tokens,     // tokens of a layer
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [TOK_W-1:0]    c_token,
    input  wire  [K_W-1:0]      c_slot,
    input  wire  [G_W-1:0]      c_expert,
    input  wire  [15:0]         c_gate,
    input  wire                 c_last,
    output logic [31:0]         layers          // read completely
);
    localparam int T_W = TOK_W + 1 + ID_W, N_W = 17 + ID_W, M_W = K_W + 1;
    logic l_valid, l_bank, l_done, q_tre, q_twe, q_ere, q_ewe, q_mre, q_mwe;
    logic [E_W-1:0] q_tra, q_twa;
    logic [ID_W-1:0] q_era, q_ewa;
    logic [TOK_W-1:0] q_mra, q_mwa;
    logic [T_W-1:0] q_trd, q_twd;
    logic [N_W-1:0] q_erd, q_ewd;
    logic [M_W-1:0] q_mrd, q_mwd;
    logic [1:0] t_we, t_re, e_we, e_re, m_we, m_re;
    logic [1:0][E_W-1:0] t_wa, t_ra;
    logic [1:0][T_W-1:0] t_wd, t_rd;
    logic [1:0][ID_W-1:0] e_wa, e_ra;
    logic [1:0][N_W-1:0] e_wd, e_rd;
    logic [1:0][TOK_W-1:0] m_wa, m_ra;
    logic [1:0][M_W-1:0] m_wd, m_rd;
    eng_lists dut (.*);
    for (genvar b = 0; b < 2; b++) begin : bank
        ram_1r1w #(.AW(E_W), .DW(T_W)) u_t (.clk, .we(t_we[b]), .waddr(t_wa[b]), .wdata(t_wd[b]), .re(t_re[b]), .raddr(t_ra[b]), .rdata(t_rd[b]));
        ram_1r1w #(.AW(ID_W), .DW(N_W)) u_e (.clk, .we(e_we[b]), .waddr(e_wa[b]), .wdata(e_wd[b]), .re(e_re[b]), .raddr(e_ra[b]), .rdata(e_rd[b]));
        ram_1r1w #(.AW(TOK_W), .DW(M_W)) u_m (.clk, .we(m_we[b]), .waddr(m_wa[b]), .wdata(m_wd[b]), .re(m_re[b]), .raddr(m_ra[b]), .rdata(m_rd[b]));
    end

    typedef enum logic [3:0] {IDLE, T0, T1, T2, E0, E1, E2, TW, M0, M1, M2, DONE} st_t;
    st_t             st;
    logic [E_W:0]    e;
    logic [TOK_W:0]  t, n;
    logic [ID_W-1:0] at;
    logic            rest;
    int              fd;
    string           fn;
    initial begin
        if (!$value$plusargs("work=%s", fn)) fn = ".";
        fd = $fopen({fn, "/lists.txt"}, "w");
    end
    assign q_tre = st == T0;
    assign q_tra = e[E_W-1:0];
    assign q_ere = st == E0;
    assign q_era = at;
    assign q_mre = st == M0;
    assign q_mra = t[TOK_W-1:0];
    assign q_twe = st == TW;
    assign q_twa = e[E_W-1:0];
    assign q_twd = '0;
    assign {q_ewe, q_ewa, q_ewd, q_mwe, q_mwa, q_mwd} = '0;
    assign l_done = st == DONE && !rest;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st     <= IDLE;
            layers <= '0;
            rest   <= 1'b0;
            e      <= '0;
            t      <= '0;
            n      <= '0;
            at     <= '0;
        end else begin
            rest <= 8'($urandom) < cfg_pause;
            if (!rest)
                case (st)
                    IDLE: if (l_valid) begin e <= '0; t <= '0; st <= T0; end
                    T0:   st <= T1;
                    T1:   st <= T2;
                    T2:   begin
                              {n, at} <= q_trd;
                              $fdisplay(fd, "x %0d %0d %0d", layers, e, q_trd[ID_W +: TOK_W+1]);
                              st <= q_trd[ID_W +: TOK_W+1] == '0 ? TW : E0;
                          end
                    E0:   st <= E1;
                    E1:   st <= E2;
                    E2:   begin
                              $fdisplay(fd, "e %0d %0d %0d %0d %0d", layers, e, at, q_erd[N_W-1], q_erd[ID_W +: 16]);
                              at <= q_erd[ID_W-1:0];
                              n  <= n - 1'b1;
                              st <= n == (TOK_W+1)'(1) ? TW : E0;
                          end
                    TW:   begin
                              e  <= e + 1'b1;
                              st <= e + 1'b1 == cfg_n ? M0 : T0;
                          end
                    M0:   st <= M1;
                    M1:   st <= M2;
                    M2:   begin
                              $fdisplay(fd, "m %0d %0d %0d", layers, t, q_mrd);
                              t  <= t + 1'b1;
                              st <= t + 1'b1 == cfg_tokens ? DONE : M0;
                          end
                    default: begin
                              layers <= layers + 1;
                              $fflush(fd);
                              st <= IDLE;
                          end
                endcase
        end
    final $fclose(fd);
endmodule
`default_nettype wire
