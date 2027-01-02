// vec_cluster: one cluster of the vector tile without its memories: core, mover, norm unit, router unit, sum unit, and the RAM with one read and one write port of 256 bytes.
//
// A record runs alone in its cluster. vec_move and vec_norm go straight to mover and norm unit; vec_run starts the core, which gives commands to all units
// over the map of soc.md section 10. The record is over when the program has ended and everything it has started is done.
//
// Every cycle one of the askers has the read port and one the write port. Words of the mesh cannot wait, they always come first at the write port. At the read
// port the gains come first (the norm unit cannot wait for them), then the core; neither can take more than a part of the cycles.
`default_nettype none
module vec_cluster
    import soc_rec_pkg::*;
    import vec_pkg::*;
#(
    parameter int UNIT     = 0,
    parameter int PORT_LG  = 4,
    parameter int EXPERTS  = 384,
    parameter int CORE_DIV = 3
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [31:0]         shape,          // what a program reads at 0x10_00D0, without the unit
    input  wire  [31:0]         cycles,
    input  wire  [31:0]         time_move,
    // records
    input  wire                 s_valid,        // one cycle: start
    input  wire  [511:0]        s_d,
    input  wire                 s_kill,         // the program is over its time
    output logic                s_end,          // one cycle: done
    output logic                running,        // a program runs
    output logic [CE_N-1:0]     err,            // one cycle each
    // request tables
    output logic                t_req,
    output logic [8:0]          t_addr,
    input  wire                 t_done,
    input  wire  [31:0]         t_data,
    // RAM over the registers
    input  wire                 g_we,
    output logic                g_wdone,
    input  wire                 g_re,           // stands until g_rdone
    output logic                g_rdone,
    input  wire  [14:0]         g_addr,
    input  wire  [31:0]         g_wdata,
    input  wire  [3:0]          g_be,
    output logic [31:0]         g_rdata,
    // answers of the ports
    input  wire                 a_valid,
    input  wire  [FLD_LG-1:0]   a_fld,
    input  wire  [RAM_LG-1:0]   a_word,
    input  wire  [2047:0]       a_data,
    output logic                a_lost,
    // requests, places, words, ACKs: see vec_mover
    output logic                q_valid,
    input  wire                 q_ready,
    output logic                q_half,
    output logic [3:0]          q_port,
    output logic [24:0]         q_word,
    output logic [3:0]          q_words,
    output logic [1:0]          q_conv,
    output logic [FLD_LG-1:0]   q_fld,
    output logic [RAM_LG-1:0]   q_ram,
    output logic                f_valid,
    output logic [4:0]          f_port,
    input  wire  [31:0]         own_ok,
    input  wire                 far_ok,
    input  wire                 cho_free,
    input  wire                 cho_more,
    input  wire  [MV_LG-1:0]    cho_slot,
    output logic                p_wait,
    output logic                p_valid,
    input  wire                 p_ready,
    output out_t                p_d,
    input  wire  [5:0]          p_idx,
    input  wire                 k_valid,
    input  wire  [MV_LG-1:0]    k_slot,
    output logic                x_valid,
    output logic [MV_LG-1:0]    x_slot,
    output logic                w_valid,
    input  wire                 w_ready,
    output out_t                w_h,
    output logic [2047:0]       w_d,
    // events: taken by the mesh, ACK of the controller
    output logic                v_valid,
    input  wire                 v_ready,
    output logic [511:0]        v_d,
    input  wire                 v_done,
    // memories
    output logic                ram_we,
    output logic [255:0]        ram_be,
    output logic [8:0]          ram_wa,
    output logic [2047:0]       ram_d,
    output logic [31:0]         ram_re,
    output logic [8:0]          ram_ra,
    input  wire  [2047:0]       ram_q,
    output logic                ic_we, ic_re,
    output logic [4:0]          ic_wa, ic_ra,
    output logic [511:0]        ic_d,
    input  wire  [511:0]        ic_q,
    output logic                nb_we, nb_re, na_we, na_re, fr_re,
    output logic [9:0]          nb_wa, nb_ra,
    output logic [159:0]        nb_d,
    input  wire  [159:0]        nb_q,
    output logic [5:0]          na_wa, na_ra,
    output logic [111:0]        na_d,
    input  wire  [111:0]        na_q,
    output logic [4:0]          fr_ra,
    input  wire  [71:0]         fr_q
);
    // ------------------------------------------------------------ the record
    typedef enum logic [2:0] {IDLE, GIVE, RUN, WAIT, LAST} state_e;
    state_e                 st;
    logic [511:0]           rec;                        // the running record, readable at 0x10_0100
    logic [1:0]             op;
    logic                   core_stop, core_run, trap, prog_end;
    logic [MV_LG:0]         n_move;
    logic [NM_LG:0]         n_norm;
    logic [1:0]             n_route;
    logic [2:0]             n_event;
    logic                   n_sum;
    logic                   mc_v, mc_r, nc_v, nc_r;     // commands to mover and norm unit
    logic [255:0]           mc_d;
    logic [287:0]           nc_d;
    assign op       = rec[R_VEC_RUN_OP_LSB +: 2];
    assign running  = st == RUN;
    assign s_end    = st == LAST;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) st <= IDLE;
        else unique case (st)
            IDLE:    if (s_valid) st <= GIVE;
            GIVE:    st <= op == OP_RUN ? RUN : (op == OP_MOVE ? mc_r : nc_r) ? WAIT : GIVE;
            RUN:     if (prog_end) st <= WAIT;
            WAIT:    if (n_move == '0 && n_norm == '0 && n_route == '0 && !n_sum && n_event == '0) st <= LAST;
            default: st <= IDLE;
        endcase
    always_ff @(posedge clk) if (s_valid) rec <= s_d;

    // ------------------------------------------------------------ the core and its map
    logic                   d_v, d_we, d_done, d_err, l_req, l_done;
    logic [3:0]             d_be;
    logic [31:0]            d_a, d_w, d_q;
    logic [10:0]            l_line;
    logic [511:0]           l_data;
    vec_core #(.CORE_DIV(CORE_DIV)) u_core (.clk, .rst_n, .start(st == GIVE && op == OP_RUN), .prog(rec[R_VEC_RUN_PROG_LSB +: 32]), .stop(core_stop), .run(core_run), .trap,
        .d_valid(d_v), .d_we, .d_be, .d_addr(d_a), .d_wdata(d_w), .d_done, .d_err, .d_rdata(d_q), .f_req(l_req), .f_line(l_line), .f_done(l_done), .f_data(l_data),
        .ic_we, .ic_wa, .ic_d, .ic_re, .ic_ra, .ic_q);
    assign core_stop = st == RUN && prog_end;

    // One access at a time: d_v stands until d_done. Units that are full hold the write back.
    typedef enum logic [3:0] {T_RAM, T_MOVE, T_NORM, T_EVENT, T_ROUTE, T_SUM, T_OPEN, T_END, T_FAIL, T_REC, T_TABLE, T_NONE} target_e;
    target_e                dt;
    logic                   word, d_go, d_rq, t_wait;   // d_rq: the RAM is read, its word comes now
    logic [31:0]            d_reg;
    logic [7:0][31:0]       mw;                         // words of the next move, norm, event, route
    logic [8:0][31:0]       nw;
    logic [15:0][31:0]      vw;
    logic [1:0][31:0]       ow, sw;
    logic                   oc_v, oc_r, sc_v, sc_r, ev_v, d_wg, d_rg;
    assign word = d_be == '1;
    always_comb begin
        dt = T_NONE;
        if (d_a[31:17] == '0) dt = T_RAM;
        else if (d_a[31:12] == 20'h00100 && word)
            unique casez (d_a[11:0])
                12'h00?, 12'h01?, 12'h02?, 12'h03?: dt = T_MOVE;
                12'h04?, 12'h05?, 12'h06?, 12'h07?: dt = T_NORM;
                12'h08?, 12'h09?, 12'h0A?, 12'h0B?: dt = T_EVENT;
                12'h0C?, 12'h0D?: dt = d_a[5:2] == 4'h3 ? T_END : d_a[5:2] == 4'h6 ? T_FAIL : d_a[5:2] < 4'h6 ? T_OPEN : T_NONE;
                12'h10?, 12'h11?, 12'h12?, 12'h13?: dt = T_REC;
                12'h14?:          dt = d_a[3:2] == 2'd2 ? T_OPEN : d_a[3] ? T_NONE : T_ROUTE;
                12'h15?:          dt = d_a[3:2] == 2'd3 ? T_OPEN : T_SUM;
                12'h4??, 12'h5??, 12'h6??, 12'h7??, 12'h8??, 12'h9??, 12'hA??, 12'hB??: dt = T_TABLE;
                default:          dt = T_NONE;
            endcase
    end
    assign d_go = d_v && core_run;
    assign mc_v = st == GIVE ? op == OP_MOVE : d_go && d_we && dt == T_MOVE  && d_a[5:2] == 4'd7;
    assign nc_v = st == GIVE ? op == OP_NORM : d_go && d_we && dt == T_NORM  && d_a[5:2] == 4'd8;
    assign oc_v = d_go && d_we && dt == T_ROUTE && d_a[2];
    assign sc_v = d_go && d_we && dt == T_SUM   && d_a[3:2] == 2'd2;
    assign ev_v = d_go && d_we && dt == T_EVENT && d_a[5:2] == 4'd15;
    assign mc_d = st == GIVE ? rec[255:0] : {d_w, mw[6:0]};
    assign nc_d = st == GIVE ? rec[287:0] : {d_w, nw[7:0]};
    assign t_req  = d_go && !d_we && dt == T_TABLE && !t_wait;
    assign t_addr = {d_a[11], d_a[9:2]};
    always_comb begin
        d_done = 1'b0;
        d_err  = 1'b0;
        d_reg  = '0;
        unique case (dt)
            T_RAM:   d_done = d_we ? d_wg : d_rq;
            T_MOVE:  d_done = !mc_v || mc_r;
            T_NORM:  d_done = !nc_v || nc_r;
            T_EVENT: d_done = !v_valid && (!ev_v || n_event != 3'(EV_PL));      // the words of the last event must have left
            T_ROUTE: d_done = !oc_v || oc_r;
            T_SUM:   d_done = !sc_v || sc_r;
            T_OPEN:  begin
                d_done = 1'b1;
                d_err  = d_we;                          // to be read only
                unique case ({d_a[8], d_a[4:2]})
                    4'b0000: d_reg = 32'(n_move);
                    4'b0001: d_reg = 32'(n_norm);
                    4'b0010: d_reg = 32'(n_event);
                    4'b0100: d_reg = shape | 32'(UNIT) << 10;
                    4'b0101: d_reg = cycles;
                    4'b1111: d_reg = 32'(n_sum);
                    default: d_reg = 32'(n_route);
                endcase
            end
            T_END, T_FAIL: d_done = 1'b1;
            T_REC:   {d_done, d_err, d_reg} = {1'b1, d_we, rec[{d_a[5:2], 5'd0} +: 32]};
            T_TABLE: {d_done, d_err, d_reg} = {t_done || d_we, d_we, t_data};
            default: {d_done, d_err} = 2'b11;
        endcase
        d_done = d_done && d_go;
    end
    assign d_q = d_rq ? ram_q[{d_a[7:2], 5'd0} +: 32] : d_reg;
    assign prog_end = s_kill || trap || (d_done && (d_err || (d_we && (dt == T_END || dt == T_FAIL))));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            v_valid <= 1'b0;
            n_event <= '0;
            t_wait  <= 1'b0;
        end else begin
            if (ev_v && d_done) v_valid <= 1'b1;
            else if (v_ready)   v_valid <= 1'b0;
            n_event <= n_event + 3'(ev_v && d_done) - 3'(v_done);
            t_wait  <= t_req || (t_wait && !t_done);
        end
    always_ff @(posedge clk) if (d_go && d_we) begin
        if (dt == T_MOVE  && !d_a[5])               mw[d_a[4:2]] <= d_w;
        if (dt == T_NORM  && d_a[5:2] <= 4'd8)      nw[d_a[5:2]] <= d_w;
        if (dt == T_EVENT && !v_valid)              vw[d_a[5:2]] <= d_w;
        if (dt == T_ROUTE)                          ow[d_a[2]]   <= d_w;
        if (dt == T_SUM && !d_a[3])                 sw[d_a[2]]   <= d_w;
    end
    assign v_d = vw;

    // ------------------------------------------------------------ the units
    logic                   rq_m, rq_x, rq_g, rq_o, rq_s, rg_m, rg_x, rg_g, rg_o, rg_s;     // read port: mover, numbers, gains, router unit, sum unit
    logic [8:0]             ra_m, ra_x, ra_g, ra_o, ra_s;
    logic                   wq_y, wq_z, wq_o, wq_s, wg_y, wg_z, wg_o, wg_s, a_ok, e_move, e_time, e_norm, e_route, e_sum;
    logic [8:0]             wa_y, wa_z, wa_s;
    logic [255:0]           wb_y, wb_z;
    logic [2047:0]          wd_y, wd_z, wd_s;
    logic [14:0]            wa_o;
    logic [31:0]            wd_o;
    vec_mover #(.PORT_LG(PORT_LG)) u_mover (.clk, .rst_n, .time_max(time_move), .c_valid(mc_v), .c_ready(mc_r), .c_d(mc_d), .open(n_move), .e_move, .e_time,
        .q_valid, .q_ready, .q_half, .q_port, .q_word, .q_words, .q_conv, .q_fld, .q_ram, .a_valid, .a_fld, .a_ok, .a_lost, .f_valid, .f_port,
        .own_ok, .far_ok, .cho_free, .cho_more, .cho_slot, .p_wait, .p_valid, .p_ready, .p_d, .p_idx, .k_valid, .k_slot, .x_valid, .x_slot, .r_req(rq_m), .r_gnt(rg_m), .r_addr(ra_m), .r_data(ram_q), .w_valid, .w_ready, .w_h, .w_d);
    vec_normer u_norm (.clk, .rst_n, .c_valid(nc_v), .c_ready(nc_r), .c_d(nc_d), .open(n_norm), .e_norm, .x_req(rq_x), .x_gnt(rg_x), .x_addr(ra_x), .g_req(rq_g), .g_gnt(rg_g), .g_addr(ra_g),
        .r_data(ram_q), .y_req(wq_y), .y_gnt(wg_y), .y_addr(wa_y), .y_be(wb_y), .y_data(wd_y), .z_req(wq_z), .z_gnt(wg_z), .z_addr(wa_z), .z_be(wb_z), .z_data(wd_z),
        .nb_we, .nb_re, .na_we, .na_re, .fr_re, .nb_wa, .nb_ra, .nb_d, .nb_q, .na_wa, .na_ra, .na_d, .na_q, .fr_ra, .fr_q);
    vec_chooser #(.EXPERTS(EXPERTS)) u_route (.clk, .rst_n, .c_valid(oc_v), .c_ready(oc_r), .c_d({d_w, ow[0]}), .open(n_route), .e_route, .r_req(rq_o), .r_gnt(rg_o), .r_addr(ra_o),
        .r_data(ram_q), .w_req(wq_o), .w_gnt(wg_o), .w_addr(wa_o), .w_data(wd_o));
    vec_adder u_sum (.clk, .rst_n, .c_valid(sc_v), .c_ready(sc_r), .c_d({d_w, sw}), .open(n_sum), .e_sum, .r_req(rq_s), .r_gnt(rg_s), .r_addr(ra_s), .r_data(ram_q),
        .w_req(wq_s), .w_gnt(wg_s), .w_addr(wa_s), .w_data(wd_s));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) err <= '0;
        else        err <= {e_sum, d_done && dt == T_FAIL && d_we, e_time, s_kill, trap && core_run, d_done && d_err, e_route, e_norm, e_move};

    // ------------------------------------------------------------ read port
    logic                   d_rs, l_rs, g_rs;           // asked: core, line of the program, registers
    logic                   l_rg, l_rq, g_rg, g_rq;
    logic [1:0]             l_sel;
    logic [5:0]             g_sel;
    assign d_rs = d_go && dt == T_RAM && !d_we && !d_rq;
    assign l_rs = l_req && !l_rq;
    assign g_rs = g_re && !g_rq;
    assign rg_g = rq_g;
    assign d_rg = d_rs && !rq_g;
    assign l_rg = l_rs && !rq_g && !d_rs;
    assign rg_x = rq_x && !rq_g && !d_rs && !l_rs;
    assign rg_o = rq_o && !rq_g && !d_rs && !l_rs && !rq_x;
    assign rg_s = rq_s && !rq_g && !d_rs && !l_rs && !rq_x && !rq_o;
    assign g_rg = g_rs && !rq_g && !d_rs && !l_rs && !rq_x && !rq_o && !rq_s;
    assign rg_m = rq_m && !rq_g && !d_rs && !l_rs && !rq_x && !rq_o && !rq_s && !g_rs;
    always_comb begin
        ram_ra = rq_g ? ra_g : d_rs ? d_a[16:8] : l_rs ? l_line[10:2] : rq_x ? ra_x : rq_o ? ra_o : rq_s ? ra_s : g_rs ? g_addr[14:6] : ra_m;
        ram_re = '0;
        if (d_rg)      ram_re[d_a[7:3]] = 1'b1;
        else if (l_rg) ram_re[{l_line[1:0], 3'd0} +: 8] = '1;
        else if (g_rg) ram_re[g_addr[5:1]] = 1'b1;
        else           ram_re = {32{rq_g || rg_x || rg_o || rg_s || rg_m}};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {d_rq, l_rq, g_rq} <= '0;
        else        {d_rq, l_rq, g_rq} <= {d_rg, l_rg, g_rg};
    always_ff @(posedge clk) begin
        l_sel <= l_line[1:0];
        g_sel <= g_addr[5:0];
    end
    assign l_done  = l_rq;
    assign l_data  = ram_q[{l_sel, 9'd0} +: 512];
    assign g_rdone = g_rq;
    assign g_rdata = ram_q[{g_sel, 5'd0} +: 32];

    // ------------------------------------------------------------ write port
    logic        d_ws, narrow;
    logic [14:0] n_a;
    logic [31:0] n_d;
    logic [3:0]  n_be;
    assign d_ws    = d_go && dt == T_RAM && d_we;
    assign g_wdone = g_we && !a_valid;
    assign d_wg    = d_ws && !a_valid && !g_we;
    assign wg_o    = wq_o && !a_valid && !g_we && !d_ws;
    assign narrow  = g_we || d_ws || wq_o;
    assign wg_y    = wq_y && !a_valid && !narrow;
    assign wg_z    = wq_z && !a_valid && !narrow && !wq_y;
    assign wg_s    = wq_s && !a_valid && !narrow && !wq_y && !wq_z;
    assign {n_a, n_d, n_be} = g_we ? {g_addr, g_wdata, g_be} : d_ws ? {d_a[16:2], d_w, d_be} : {wa_o, wd_o, 4'hF};
    always_comb begin
        ram_we = a_valid ? a_ok : narrow || wq_y || wq_z || wq_s;
        ram_wa = a_valid ? a_word : narrow ? n_a[14:6] : wq_y ? wa_y : wq_z ? wa_z : wa_s;
        ram_d  = a_valid ? a_data : narrow ? {64{n_d}} : wq_y ? wd_y : wq_z ? wd_z : wd_s;
        ram_be = a_valid ? '1 : wq_y ? wb_y : wq_z ? wb_z : '1;
        if (!a_valid && narrow) begin
            ram_be = '0;
            ram_be[{n_a[5:0], 2'b00} +: 4] = n_be;
        end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_start: assert property (@(posedge clk) disable iff (!rst_n) s_valid |-> st == IDLE);
    a_rest:  assert property (@(posedge clk) disable iff (!rst_n) st == IDLE |-> n_move == '0 && n_norm == '0 && n_route == '0 && !core_run);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
