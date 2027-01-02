// vec_tile: the vector tile with its memories. Same socket as every tile (soc.md, 5 and 17): both planes of the node, clock and reset of the node.
//
//   mesh --> vec_ctl  (records, counters, registers) --start--> vec_cluster x NCL (core, mover, norm_rope_q8, router_top4, RAM of 128 KiB)
//   mesh --> answers of the ports --------------------------->  RAM of the cluster
//   mesh <-- vec_gate (places, order of the packets) <--------  requests, stores, activations, choices, events
//
// Everything that a node must know from outside: docs/design/vec_tile.md.
`default_nettype none
module vec_tile
    import soc_rec_pkg::*;
    import vec_pkg::*;
#(
    parameter int          NCL      = 3,                // clusters, 1 to 3
    parameter int          CTL_X    = 0,                // controller of the own die
    parameter int          CTL_Y    = 6,
    parameter logic [16:0] ENG_Y    = 17'h0_0110,       // rows of the engine adapters, all at x = 0
    parameter int          HALVES   = 2,                // halves of a die
    parameter int          PORT_LG  = 4,                // log2 of the ports of a half
    parameter int          COLS_LG  = 3,                // log2 of the ports in a row
    parameter int          NEAR0    = 5,                // rows of the ports: first and second row of half 0 and of half 1
    parameter int          FAR0     = 0,
    parameter int          NEAR1    = 7,
    parameter int          FAR1     = 12,
    parameter int          LOW      = 2,                // shape of the token numbers and of the request tables, only for the programs
    parameter int          HALF_LG  = 1,
    parameter int          VT_LG    = 3,
    parameter int          DIE_LG   = 1,
    parameter int          SET_LG   = 4,
    parameter int          REQ_LG   = 6,
    parameter int          EXPERTS  = 384,              // most experts of router_top4
    parameter int          CORE_DIV = 3                 // the clock of the cores is clk / CORE_DIV
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [3:0]      x,
    input  wire  [4:0]      y,
    input  wire             die,
    output logic            mi_valid,
    input  wire             mi_ready,
    output logic [2115:0]   mi_d,
    input  wire             mo_valid,
    input  wire  [2115:0]   mo_d,
    output logic            si_valid,
    input  wire             si_ready,
    output logic [633:0]    si_d,
    input  wire             so_valid,
    input  wire  [633:0]    so_d
);
    // ------------------------------------------------------------ words of the memory plane: one register, then the RAM of the cluster
    logic                           an_v, an_vec, e_vec;
    logic [2115:0]                  an_d;
    logic [24:0]                    an_a;
    logic [1:0]                     an_u;
    logic [NCL-1:0]                 a_valid, a_lost;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) an_v <= 1'b0;
        else        an_v <= mo_valid;
    always_ff @(posedge clk) if (mo_valid) an_d <= mo_d;
    assign an_a   = an_d[2048 + HDR_ADDR_LSB +: 25];
    assign an_u   = an_a[A_VEC_UNIT_LSB +: 2];
    assign an_vec = an_v && an_d[2048 + HDR_KIND_LSB +: 4] == 4'(KIND_VEC);
    assign e_vec  = an_v && (!an_vec || 3'(an_u) >= 3'(NCL) || an_d[2048 + HDR_BAD_LSB]);
    always_comb for (int c = 0; c < NCL; c++) a_valid[c] = an_vec && an_u == 2'(c);

    // ------------------------------------------------------------ wires
    logic [NCL-1:0]                 s_valid, s_kill, s_end, running, t_req, t_done, g_we, g_wdone, g_re, g_rdone;
    logic [511:0]                   s_d;
    logic [NCL-1:0][CE_N-1:0]       err;
    logic [NCL-1:0][8:0]            t_addr;
    logic [14:0]                    g_addr;
    logic [31:0]                    g_wdata, cycles, time_move, tb_q, shape;
    logic [3:0]                     g_be;
    logic [NCL-1:0][31:0]           g_rdata;
    logic [NCL-1:0]                 q_valid, q_ready, q_half, f_valid, p_valid, p_ready, k_valid, x_valid, w_valid, w_ready, v_valid, v_ready, v_done;
    logic [NCL-1:0][3:0]            q_port, q_words;
    logic [NCL-1:0][24:0]           q_word;
    logic [NCL-1:0][1:0]            q_conv;
    logic [NCL-1:0][FLD_LG-1:0]     q_fld;
    logic [NCL-1:0][RAM_LG-1:0]     q_ram;
    logic [NCL-1:0][4:0]            f_port;
    out_t [NCL-1:0]                 p_d, w_h;
    logic [5:0]                     p_idx;
    logic [MV_LG-1:0]               k_slot;
    logic [NCL-1:0][MV_LG-1:0]      x_slot;
    logic [NCL-1:0][2047:0]         w_d;
    logic [NCL-1:0][511:0]          v_d;
    logic                           c_valid, c_ready, ak_valid, e_ack, stall, far_ok, cho_free;
    logic [31:0]                    own_ok;
    logic [NCL-1:0]                 cho_more, p_wait;
    logic [MV_LG-1:0]               cho_slot;
    logic [633:0]                   c_d;
    logic [24:0]                    ak_addr;
    logic                           rq_we, rq_re, tb_we, tb_re, fr_we;
    logic [3:0]                     rq_wa, rq_ra, tb_be;
    logic [511:0]                   rq_d, rq_q;
    logic [8:0]                     tb_wa, tb_ra;
    logic [31:0]                    tb_d;
    logic [17:0]                    fr_be;
    logic [4:0]                     fr_wa;
    logic [71:0]                    fr_d;
    logic [NCL-1:0]                 ram_we, ic_we, ic_re, nb_we, nb_re, na_we, na_re, fr_re;
    logic [NCL-1:0][255:0]          ram_be;
    logic [NCL-1:0][8:0]            ram_wa, ram_ra;
    logic [NCL-1:0][2047:0]         ram_d, ram_q;
    logic [NCL-1:0][31:0]           ram_re;
    logic [NCL-1:0][4:0]            ic_wa, ic_ra, fr_ra;
    logic [NCL-1:0][511:0]          ic_d, ic_q;
    logic [NCL-1:0][9:0]            nb_wa, nb_ra;
    logic [NCL-1:0][159:0]          nb_d, nb_q;
    logic [NCL-1:0][5:0]            na_wa, na_ra;
    logic [NCL-1:0][111:0]          na_d, na_q;
    logic [NCL-1:0][71:0]           fr_q;
    assign shape = {7'd0, 1'b1, 3'(SET_LG), 3'(REQ_LG), 1'(DIE_LG), 2'(VT_LG), 1'(HALF_LG), 2'(LOW), 2'd0, die, y, x};

    vec_ctl #(.NCL(NCL), .CTL_X(CTL_X), .CTL_Y(CTL_Y)) u_ctl (.clk, .rst_n, .x, .y, .die, .so_valid, .so_d, .c_valid, .c_ready, .c_d, .ak_valid, .ak_addr,
        .s_valid, .s_d, .s_kill, .s_end, .running, .err, .t_req, .t_addr, .t_done, .g_we, .g_wdone, .g_re, .g_rdone, .g_addr, .g_wdata, .g_be, .g_rdata, .cycles, .time_move,
        .e_packet(e_vec || e_ack || a_lost != '0), .n_load(an_vec), .n_store(mi_valid && mi_ready), .n_stall(stall),
        .rq_we, .rq_wa, .rq_d, .rq_re, .rq_ra, .rq_q, .tb_we, .tb_be, .tb_wa, .tb_d, .tb_re, .tb_ra, .tb_q, .fr_we, .fr_be, .fr_wa, .fr_d);

    for (genvar c = 0; c < NCL; c++) begin : cl
        vec_cluster #(.UNIT(c), .PORT_LG(PORT_LG), .EXPERTS(EXPERTS), .CORE_DIV(CORE_DIV)) u_cl (.clk, .rst_n, .shape, .cycles, .time_move,
            .s_valid(s_valid[c]), .s_d, .s_kill(s_kill[c]), .s_end(s_end[c]), .running(running[c]), .err(err[c]), .t_req(t_req[c]), .t_addr(t_addr[c]), .t_done(t_done[c]), .t_data(tb_q),
            .g_we(g_we[c]), .g_wdone(g_wdone[c]), .g_re(g_re[c]), .g_rdone(g_rdone[c]), .g_addr, .g_wdata, .g_be, .g_rdata(g_rdata[c]),
            .a_valid(a_valid[c]), .a_fld(an_a[A_VEC_UNIT_LSB+2 +: FLD_LG]), .a_word(an_a[A_VEC_WORD_LSB +: RAM_LG]), .a_data(an_d[2047:0]), .a_lost(a_lost[c]),
            .q_valid(q_valid[c]), .q_ready(q_ready[c]), .q_half(q_half[c]), .q_port(q_port[c]), .q_word(q_word[c]), .q_words(q_words[c]), .q_conv(q_conv[c]), .q_fld(q_fld[c]), .q_ram(q_ram[c]),
            .f_valid(f_valid[c]), .f_port(f_port[c]), .own_ok, .far_ok, .cho_free, .cho_more(cho_more[c]), .cho_slot, .p_wait(p_wait[c]),
            .p_valid(p_valid[c]), .p_ready(p_ready[c]), .p_d(p_d[c]), .p_idx, .k_valid(k_valid[c]), .k_slot, .x_valid(x_valid[c]), .x_slot(x_slot[c]),
            .w_valid(w_valid[c]), .w_ready(w_ready[c]), .w_h(w_h[c]), .w_d(w_d[c]), .v_valid(v_valid[c]), .v_ready(v_ready[c]), .v_d(v_d[c]), .v_done(v_done[c]),
            .ram_we(ram_we[c]), .ram_be(ram_be[c]), .ram_wa(ram_wa[c]), .ram_d(ram_d[c]), .ram_re(ram_re[c]), .ram_ra(ram_ra[c]), .ram_q(ram_q[c]),
            .ic_we(ic_we[c]), .ic_re(ic_re[c]), .ic_wa(ic_wa[c]), .ic_ra(ic_ra[c]), .ic_d(ic_d[c]), .ic_q(ic_q[c]),
            .nb_we(nb_we[c]), .nb_re(nb_re[c]), .na_we(na_we[c]), .na_re(na_re[c]), .fr_re(fr_re[c]), .nb_wa(nb_wa[c]), .nb_ra(nb_ra[c]), .nb_d(nb_d[c]), .nb_q(nb_q[c]),
            .na_wa(na_wa[c]), .na_ra(na_ra[c]), .na_d(na_d[c]), .na_q(na_q[c]), .fr_ra(fr_ra[c]), .fr_q(fr_q[c]));
    end

    vec_gate #(.NCL(NCL), .CTL_X(CTL_X), .CTL_Y(CTL_Y), .ENG_Y(ENG_Y), .HALVES(HALVES), .PORT_LG(PORT_LG), .COLS_LG(COLS_LG), .NEAR0(NEAR0), .FAR0(FAR0), .NEAR1(NEAR1), .FAR1(FAR1))
        u_gate (.clk, .rst_n, .x, .y, .q_valid, .q_ready, .q_half, .q_port, .q_word, .q_words, .q_conv, .q_fld, .q_ram, .f_valid, .f_port, .own_ok, .far_ok, .cho_free, .cho_more, .cho_slot, .p_wait, .p_valid, .p_ready, .p_d, .p_idx,
        .k_valid, .k_slot, .x_valid, .x_slot, .w_valid, .w_ready, .w_h, .w_d, .v_valid, .v_ready, .v_d, .v_done, .c_valid, .c_ready, .c_d, .ak_valid, .ak_addr, .e_ack, .stall,
        .mi_valid, .mi_ready, .mi_d, .si_valid, .si_ready, .si_d);

    vec_mem #(.NCL(NCL)) u_mem (.clk, .ram_we, .ram_be, .ram_wa, .ram_d, .ram_re, .ram_ra, .ram_q, .ic_we, .ic_wa, .ic_d, .ic_re, .ic_ra, .ic_q,
        .nb_we, .nb_re, .nb_wa, .nb_ra, .nb_d, .nb_q, .na_we, .na_re, .na_wa, .na_ra, .na_d, .na_q, .fr_we, .fr_be, .fr_wa, .fr_d, .fr_re, .fr_ra, .fr_q,
        .rq_we, .rq_wa, .rq_d, .rq_re, .rq_ra, .rq_q, .tb_we, .tb_be, .tb_wa, .tb_d, .tb_re, .tb_ra, .tb_q);

    if (NCL < 1 || NCL > 3 || PORT_LG < 1 || PORT_LG > 4 || COLS_LG > PORT_LG || LOW != 2) begin : g_size
        $error("size not supported");
    end
endmodule
`default_nettype wire
