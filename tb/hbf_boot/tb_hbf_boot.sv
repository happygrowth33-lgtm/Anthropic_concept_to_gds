// hbf_boot and hbf_boot_dat, WAY registers in each direction between them, with the full core-die model and the real hbf_cmd.
// Stand-ins for the other neighbours:
//   hbf_blk       tables with answers in order after a random time, walk
//   hbf_wr_core   erases and programs of its own on random planes, lends planes
//   hbf_rd_core   senses and reads on random planes, keeps the words that came last for hbf_boot
//   hbf_aon       keeps tables_ok while there is power
// hbf_therm is the real one, wired as in hbf_channel.
//
// pwr_n is the supply of base die and core dies, rst_n a reset of the base die alone. Without power the RAM
// contents are gone (cfg_ram: 0 random, 1 zeros, 2 ones).
`default_nettype none
/* verilator lint_off SYNCASYNCNET */          // resets stop checks and queues of the bench, too
module tb_hbf_boot
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 3,
    parameter int LB_W   = 3,
    parameter int SPARES = 2,
    parameter int TP_LG  = 3,
    parameter int LIMIT  = 20000,
    parameter int CALM   = 32,
    parameter int AGE_LG = 40,
    parameter int REST_LG = 4,
    parameter int STAGES = 4,                   // registers each way between hbf_cmd and the core dies
    parameter int WAY    = 2,                   // between hbf_boot and what stands at the core dies
    parameter int BQ_LAT = 3,
    parameter int MR_LAT = 2
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         pwr_n,
    // core dies
    input  wire  [15:0]                 cfg_tr,
    input  wire  [31:0]                 cfg_tprog, cfg_ters, cfg_rber, cfg_trst_up, cfg_trst,
    input  wire  [9:0]                  cfg_shift_pm, cfg_pfail_pm, cfg_stall_pm, cfg_fbad_pm,
    input  wire  [2:0]                  cfg_shift_max,
    input  wire                         bk_valid,
    input  wire  [2:0]                  bk_op,
    input  wire  [31:0]                 bk_page,
    input  wire  [4:0]                  bk_beat,
    input  wire  [1151:0]               bk_data,
    output logic [1151:0]               bk_q,
    output logic [15:0]                 bk_next,
    input  wire  [(1<<PL_LG)-1:0]       cfg_mute,       // planes that never answer
    input  wire  [1:0]                  cfg_deaf,       // channels whose nr_ready never comes
    // the rest of the base die
    input  wire  [1:0]                  cfg_ram,
    input  wire  [9:0]                  cfg_slow,       // tb_ready low, answers late, per 1000 cycles
    input  wire                         cfg_warm,       // cold = 0 whatever has happened
    input  wire                         stop_req,
    input  wire                         quiet,
    input  wire                         dirty,          // one cycle: tab_dirty
    input  wire  [2:0]                  cfg_max_lvl,
    input  wire  [15:0]                 cfg_walk,       // cycles for a walk
    input  wire  [9:0]                  cfg_ev_pm,      // be_ready low per 1000
    input  wire  [9:0]                  cfg_wr_pm, cfg_rd_pm,   // traffic: chance per 1000 cycles that the next one starts
    input  wire  [PL_LG:0]              cfg_hot,        // it uses planes below this one only
    input  wire                         cfg_lend,       // the write path lends planes
    input  wire  [7:0]                  tj,
    input  wire                         cfg_sev,        // TTTEMP[23]: severe throttling on
    output logic                        cattrip, hot, ces,
    output logic                        tables_ok, own, run, fatal, cold, st_safe,
    output logic [1:0]                  shst,
    output logic [2:0]                  st_start,
    output logic [31:0]                 st_copy,
    output logic [31:0]                 ev_n,           // events since the beginning, the last 256 are in ev_q
    output logic [15:0]                 walks,
    output logic                        lend_req,
    // the steps of a save, for the choice of the moment of a cut; on table blocks only
    output logic [31:0]                 n_erase, n_prog, n_sense,
    output logic [31:0]                 n_mark,         // programs of the page that makes a copy count
    output logic [31:0]                 n_wr, n_rd,     // operations of the traffic
    output logic [(1<<TP_LG)-1:0][15:0] t_erases        // of every table block, since the beginning
);
    localparam int NP = 1 << PL_LG;
    localparam int H  = 1 << LB_W;
    localparam int T  = H + SPARES;
    localparam int D  = (1 + ((H + T + 1) * NP + 11) / 12 + 63) / 64;
    logic began, pwr_i, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge pwr_n) if (!pwr_n) began <= 1'b1;
    assign pwr_i = pwr_n && began;
    assign rst_i = rst_n && pwr_i;

    // ------------------------------------------------------------ device under test
    logic                           tb_valid, tb_ready, tb_we, tb_sel, tb_rvalid, walk, walk_done, be_valid, be_ready;
    logic                           lp_req, lp_gnt, still, cmd_idle;
    logic [PL_LG-1:0]               lp_plane;
    logic [LB_W+PL_LG:0]            tb_addr;
    logic [39:0]                    tb_wdata, tb_rdata;
    event_t                         be_event;
    logic [1:0]                     bc_valid, bc_ready, bd_valid, bd_free, nq_valid, bi_valid, bi_ready, nr_ready, nr;
    logic [1:0][2:0]                bc_op, bc_lvl;
    logic [1:0][PL_LG-1:0]          bc_plane, bd_plane, bi_plane;
    logic [1:0][PB_W+BLK_LG-1:0]    bc_row;
    logic [1:0][4:0]                bd_beat, bi_beat;
    logic [1:0][1151:0]             nq_data;
    logic [1151:0]                  bi_data;
    logic [NP-1:0]                  np_idle, np_data, np_fail, idle_i, data_i, idle_o;
    hbf_boot #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .TP_LG(TP_LG), .LIMIT(LIMIT), .CALM(CALM), .AGE_LG(AGE_LG),
        .REST_LG(REST_LG)) dut (
        .clk, .rst_n(rst_i), .cold(cold && !cfg_warm), .tables_ok, .stop_req(stop_all), .quiet(quiet && still && cmd_idle), .own, .run, .shst, .st_safe, .fatal,
        .tab_dirty(dirty), .st_start, .st_copy, .cfg_max_lvl,
        .tb_valid, .tb_ready, .tb_we, .tb_sel, .tb_addr, .tb_wdata, .tb_rvalid, .tb_rdata, .walk, .walk_done,
        .bl_o(dn[0].bl), .bl_i(up[WAY].bl),
        .lp_req(dn[0].lp_req), .lp_plane(dn[0].lp_plane), .lp_gnt(up[WAY].gnt), .be_valid, .be_ready, .be_event);
    typedef struct packed {logic [99:0] bl; logic lp_req; logic [PL_LG-1:0] lp_plane;} dn_t;
    typedef struct packed {logic [89:0] bl; logic gnt;} up_t;
    dn_t [WAY:0]                    dn;
    up_t [WAY:0]                    up;
    logic                           own_c;
    logic [4:0]                     bq_sel;
    logic [71:0]                    bq_data;
    hbf_boot_pkg::bl_dn_t           l_dn;
    hbf_boot_pkg::bl_up_t           l_up;
    assign l_dn                = dn[WAY].bl[$bits(l_dn)-1:0];
    assign up[0].bl            = 90'(l_up);
    assign own_c               = !l_dn.open;
    assign up[0].gnt           = lp_gnt;
    assign {lp_req, lp_plane}  = {dn[WAY].lp_req, dn[WAY].lp_plane};
    for (genvar i = 0; i < WAY; i++) begin : g_way
        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) {dn[i+1], up[i+1]} <= '0;
            else        {dn[i+1], up[i+1]} <= {dn[i], up[i]};
    end
    hbf_boot_dat #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .BQ_LAT(BQ_LAT)) u_dat (
        .clk, .rst_n(rst_i), .bl_v(l_dn.v), .bl_op(l_dn.op), .bl_d(l_dn.d), .bu_ack(l_up.ack), .bu_left(l_up.left), .bu_v(l_up.v), .bu_d(l_up.d),
        .bu_idle(l_up.idle), .bu_data(l_up.data), .bu_fail(l_up.fail), .bu_rdy(l_up.rdy), .bu_calm(l_up.calm),
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl, .bd_valid, .bd_plane, .bd_beat, .bd_free,
        .bi_valid, .bi_ready, .bi_plane, .bi_beat, .bi_data, .np_idle(idle_o), .np_data(data_i), .np_fail, .nr_ready(nr), .nq_valid, .bq_sel, .bq_data);
    // hbf_rd_core: the registers at the pins, 72 cells of them BQ_LAT cycles after the question
    logic [1:0][1151:0]             nq_reg;
    logic [BQ_LAT-1:0][4:0]         bq_way;
    always_ff @(posedge clk) begin
        for (int c = 0; c < 2; c++) if (nq_valid[c]) nq_reg[c] <= nq_data[c];
        bq_way  <= {bq_way[BQ_LAT-2:0], bq_sel};
        bq_data <= nq_reg[bq_way[BQ_LAT-2][4]][72 * bq_way[BQ_LAT-2][3:0] +: 72];
    end
    logic [NP-1:0]                  l_data, l_idle;
    logic [1:0]                     l_ready;
    assign idle_i   = l_idle & ~cfg_mute;
    assign data_i   = l_data & ~cfg_mute;
    assign nr       = l_ready & ~cfg_deaf;
    assign lend_req = lp_req;

    // ------------------------------------------------------------ hbf_aon
    logic kept;
    always_ff @(posedge clk or negedge pwr_i)
        if (!pwr_i)         kept <= 1'b0;
        else if (tables_ok) kept <= 1'b1;
    assign cold = !kept;

    // ------------------------------------------------------------ hbf_therm: `armed` as in hbf_channel, the stop as in hbf_csr
    logic stop_hot, stop_all;
    always_ff @(posedge clk or negedge rst_i) if (!rst_i) stop_hot <= 1'b0; else stop_hot <= hot;
    assign stop_all = stop_req || stop_hot;
    hbf_therm u_therm (
        .clk, .rst_n(rst_i), .cold, .armed(run || fatal), .tj, .cfg_tttemp({cfg_sev, 7'd80, 1'b1, 7'd50, 1'b0, 7'd40}), .cfg_shut(8'd210),
        .cfg_period(24'd1000), .cfg_step(8'd83), .cfg_prop(8'd173), .cfg_gap_min(16'd21), .cfg_gap_max(16'd1024), .cfg_max_prog(8'd64),
        .thr_gap(), .thr_max_prog(), .light(), .severe(), .cattrip, .shutdown(hot), .ces, .ces_clr(1'b0), .st_tj(), .st_share(),
        .he_valid(), .he_ready(1'b1), .he_event());

    // ------------------------------------------------------------ hbf_blk: tables
    logic [39:0]    map_m [1 << (LB_W + PL_LG)];
    logic [39:0]    phy_m [1 << (LB_W + 1 + PL_LG)];
    logic [39:0]    ans [$];
    int             walk_n;
    logic [43:0]    ev_q [256];
    initial ev_n = '0;
    function automatic logic odds(input logic [9:0] pm);
        return pm != 0 && $urandom_range(999) < 32'(pm);
    endfunction
    function automatic logic [39:0] garbage();
        return cfg_ram == 2'd1 ? '0 : cfg_ram == 2'd2 ? '1 : 40'({$urandom, $urandom});
    endfunction
    always_ff @(posedge clk or negedge pwr_i)
        if (!pwr_i) begin
            for (int i = 0; i < $size(map_m); i++) map_m[i] = garbage();
            for (int i = 0; i < $size(phy_m); i++) phy_m[i] = garbage();
        end else if (tb_valid && tb_ready && tb_we) begin
            if (tb_sel) phy_m[tb_addr] = tb_wdata;
            else        map_m[tb_addr[LB_W+PL_LG-1:0]] = tb_wdata;
        end
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            ans.delete();
            tb_ready  <= 1'b0;
            tb_rvalid <= 1'b0;
            walk_done <= 1'b0;
            walk_n    <= 0;
            walks     <= '0;
            be_ready  <= 1'b0;
        end else begin
            if (tb_valid && tb_ready && !tb_we)
                ans.push_back(tb_sel ? phy_m[tb_addr] : {9'd0, map_m[tb_addr[LB_W+PL_LG-1:0]][30:0]});
            tb_ready  <= !odds(cfg_slow);
            tb_rvalid <= 1'b0;
            tb_rdata  <= 40'({$urandom, $urandom});
            if (ans.size() != 0 && !odds(cfg_slow)) begin
                tb_rvalid <= 1'b1;
                tb_rdata  <= ans.pop_front();
            end
            walk_done <= 1'b0;
            if (walk && !walk_done) begin
                walk_n <= walk_n + 1;
                if (walk_n >= int'(cfg_walk)) begin
                    walk_done <= 1'b1;
                    walk_n    <= 0;
                    walks     <= walks + 1'b1;
                end
            end
            be_ready <= !odds(cfg_ev_pm);
        end
    always @(posedge clk) if (rst_i && be_valid && be_ready) begin
        ev_q[ev_n[7:0]] = be_event;
        ev_n            = ev_n + 1;
    end

    // ------------------------------------------------------------ traffic, as the headers of hbf_wr_core and hbf_rd_core
    // describe it: wr_busy up, 4 cycles, rd_lat low and plane idle, then the plane belongs to the write path
    logic [NP-1:0]                  busy_w, busy_l, wr_busy, wr_busy_q, rd_lat;
    logic [1:0]                     rc_valid, rc_ready, rd_valid, rd_free, wc_valid, wc_ready, wi_valid, w_rest, r_rest;
    logic [1:0][2:0]                wc_op;
    logic [1:0][PL_LG-1:0]          t_rp, t_wp;
    logic [1:0][LB_W-1:0]           t_rb;
    logic [1:0][PB_W-1:0]           t_wb;
    logic [1:0][BLK_LG-1:0]         t_rpg, t_wpg;
    logic [1:0][4:0]                rd_beat, wi_beat;
    logic [1:0][31:0]               t_nw, t_nr;
    logic                           flows;
    logic [4:0]                     l_n;
    assign flows   = run && shst == 2'd0 && !stop_all;
    assign wr_busy = busy_w | busy_l;
    assign still   = w_rest == '1 && r_rest == '1 && rd_lat == '0;
    assign n_wr    = t_nw[0] + t_nw[1];
    assign n_rd    = t_nr[0] + t_nr[1];
    always_ff @(posedge clk) wr_busy_q <= wr_busy;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            busy_l <= '0;
            lp_gnt <= 1'b0;
            l_n    <= '0;
        end else if (!lp_req) begin
            busy_l <= '0;
            lp_gnt <= 1'b0;
            l_n    <= '0;
        end else if (cfg_lend && !lp_gnt) begin
            if (busy_l == '0) begin
                // a unit of the write path that has the plane already goes first
                if (!busy_w[lp_plane] && !(w_rest[lp_plane[0]] && t_wp[lp_plane[0]] == lp_plane)) busy_l[lp_plane] <= 1'b1;
            end else if (l_n < 5'd4) l_n <= l_n + 1'b1;
            else if (!rd_lat[lp_plane] && idle_o[lp_plane] && odds(10'd200)) lp_gnt <= 1'b1;
        end
    logic                           bus;        // whose turn it is on the data bus of the write path
    always_ff @(posedge clk) bus <= 1'($urandom);
    for (genvar c = 0; c < 2; c++) begin : tr
        typedef enum logic [2:0] {W_REST, W_TAKE, W_ERASE, W_WAIT, W_LOAD, W_PROG, W_END} w_t;
        typedef enum logic [2:0] {R_REST, R_CMD, R_DATA, R_ASK, R_FREE} r_t;
        w_t                 w;
        r_t                 r;
        logic [3:0]         wn;
        logic [1:0]         left;
        logic               went;
        logic [PL_LG-1:0]   pw, pr;
        // the planes that come next, chosen one cycle before
        always_ff @(posedge clk) begin
            pw <= PL_LG'(2 * $urandom_range(int'(cfg_hot) / 2 - 1) + c);
            pr <= PL_LG'(2 * $urandom_range(int'(cfg_hot) / 2 - 1) + c);
        end
        assign w_rest[c] = w == W_REST;
        assign r_rest[c] = r == R_REST;
        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) begin
                w           <= W_REST;
                wc_valid[c] <= 1'b0;
                wi_valid[c] <= 1'b0;
                t_nw[c]     <= '0;
                for (int p = c; p < NP; p += 2) busy_w[p] <= 1'b0;
            end else begin
                wi_valid[c] <= 1'b0;
                if (wc_ready[c]) wc_valid[c] <= 1'b0;
                unique case (w)
                    W_REST: begin
                        t_wp[c] <= pw;
                        t_wb[c] <= PB_W'($urandom_range(T - 1));
                        if (flows && odds(cfg_wr_pm) && !busy_l[pw] && !(lp_req && lp_plane == pw)
                            && !u_nand.marked(u_nand.block({t_wb[c], BLK_LG'(0), pw}))) begin
                            busy_w[pw] <= 1'b1;
                            wn         <= '0;
                            t_wb[c]    <= t_wb[c];
                            t_wpg[c]   <= '0;
                            left       <= 2'($urandom);
                            w          <= W_TAKE;
                        end
                    end
                    W_TAKE: if (wn < 4'd4) wn <= wn + 1'b1;
                            else if (!rd_lat[t_wp[c]] && idle_o[t_wp[c]]) begin
                                wc_valid[c] <= 1'b1;
                                wc_op[c]    <= OP_ERASE;
                                w           <= W_ERASE;
                            end
                    W_ERASE, W_PROG: if (wc_ready[c]) begin
                                went <= 1'b0;
                                w    <= W_WAIT;
                            end
                    W_WAIT: begin
                                went <= 1'b1;
                                if (went && idle_o[t_wp[c]]) begin
                                    wi_beat[c] <= '0;
                                    w          <= left == '0 ? W_END : W_LOAD;
                                    t_nw[c]    <= t_nw[c] + 1'b1;
                                end
                            end
                    W_LOAD: begin
                                wi_valid[c] <= odds(10'd700) && bus == 1'(c);
                                if (wi_valid[c]) wi_beat[c] <= wi_beat[c] + 1'b1;
                                if (wi_valid[c] && wi_beat[c] == '1) begin
                                    wi_valid[c] <= 1'b0;
                                    wc_valid[c] <= 1'b1;
                                    wc_op[c]    <= OP_PROG;
                                    w           <= W_PROG;
                                    left        <= left - 1'b1;
                                end
                            end
                    W_END: begin
                                busy_w[t_wp[c]] <= 1'b0;
                                w               <= W_REST;
                            end
                    default: w <= W_REST;
                endcase
                if (w == W_PROG && wc_ready[c]) t_wpg[c] <= t_wpg[c] + 1'b1;
            end
        always_ff @(posedge clk or negedge rst_i)
            if (!rst_i) begin
                r           <= R_REST;
                rc_valid[c] <= 1'b0;
                rd_valid[c] <= 1'b0;
                t_nr[c]     <= '0;
                for (int p = c; p < NP; p += 2) rd_lat[p] <= 1'b0;
            end else begin
                rd_valid[c] <= 1'b0;
                if (rc_ready[c]) rc_valid[c] <= 1'b0;
                unique case (r)
                    R_REST: if (flows && odds(cfg_rd_pm) && !wr_busy_q[pr] && idle_o[pr] && !data_i[pr]) begin
                                t_rp[c]     <= pr;
                                t_rb[c]     <= LB_W'($urandom);
                                t_rpg[c]    <= BLK_LG'($urandom);
                                rc_valid[c] <= 1'b1;
                                rd_lat[pr]  <= 1'b1;
                                r           <= R_CMD;
                            end
                    R_CMD:  if (rc_ready[c]) r <= R_DATA;
                    R_DATA: if (data_i[t_rp[c]]) begin
                                rd_beat[c] <= 5'($urandom);
                                r          <= R_ASK;
                            end
                    R_ASK:  begin
                                rd_valid[c] <= 1'b1;
                                rd_free[c]  <= 1'b0;
                                if (rd_valid[c]) rd_beat[c] <= rd_beat[c] + 1'b1;
                                if (odds(10'd100)) begin
                                    rd_free[c] <= 1'b1;
                                    r          <= R_FREE;
                                end
                            end
                    R_FREE: if (!rd_valid[c] && !data_i[t_rp[c]]) begin
                                rd_lat[t_rp[c]] <= 1'b0;
                                t_nr[c]         <= t_nr[c] + 1'b1;
                                r               <= R_REST;
                            end
                    default: r <= R_REST;
                endcase
            end
    end

    // ------------------------------------------------------------ hbf_cmd
    logic [1:0]                     nc_valid, nc_ready, nd_valid, nd_free, ni_valid, mp_valid, ev_valid;
    logic [1:0][2:0]                nc_op, nc_lvl, rc_op;
    logic [1:0][PL_LG-1:0]          nc_plane, nd_plane, ni_plane;
    logic [1:0][PB_W+BLK_LG-1:0]    nc_row, wc_row;
    logic [1:0][PAGE_W-PL_LG-1:0]   rc_row;
    logic [1:0][4:0]                nd_beat, ni_beat;
    logic [1:0][1151:0]             ni_data;
    logic [1151:0]                  wi_data;
    logic [1:0]                     lc_valid, lc_ready, ld_valid, ld_free, li_valid, x_valid;       // between hbf_cmd and hbf_pins
    logic [1:0][2:0]                lc_op, lc_lvl;
    logic [1:0][PL_LG-1:0]          lc_plane, ld_plane, li_plane;
    logic [1:0][PB_W+BLK_LG-1:0]    lc_row;
    logic [1:0][4:0]                ld_beat, li_beat;
    logic [1151:0]                  li_data;
    logic [1:0][1151:0]             x_data;
    logic [NP-1:0]                  x_fail;
    logic [1:0][LB_W+PL_LG-1:0]     mp_block, ev_block;
    logic [1:0][BLK_LG-1:0]         mp_page;
    logic [1:0][PB_W-1:0]           mr_phys, ev_phys;
    logic [MR_LAT-1:0][1:0][PB_W-1:0] mr_way;
    assign mr_phys = mr_way[MR_LAT-1];
    // both channels may have a beat in the same cycle here: the second one waits, see wi_valid
    assign wi_data = {36{8'(t_wp[wi_valid[1]]), 24'(wi_beat[wi_valid[1]]) * 24'h234567}};
    for (genvar c = 0; c < 2; c++) begin : cmd
        assign rc_op[c]   = OP_SENSE;
        assign rc_row[c]  = (PAGE_W-PL_LG)'({t_rb[c], t_rpg[c]});
        assign wc_row[c]  = {t_wb[c], t_wpg[c]};
        always_ff @(posedge clk) begin                                  // every block at its own number
            mr_way[0][c] <= PB_W'(mp_block[c][LB_W+PL_LG-1:PL_LG]);
            for (int i = 1; i < MR_LAT; i++) mr_way[i][c] <= mr_way[i-1][c];
        end
    end
    hbf_cmd #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .MR_LAT(MR_LAT)) u_cmd (
        .clk, .rst_n(rst_i), .own(own_c), .idle(cmd_idle),
        .rc_valid, .rc_ready, .rc_op, .rc_plane(t_rp), .rc_row, .rc_lvl('0), .rd_valid, .rd_plane(t_rp), .rd_beat, .rd_free,
        .wc_valid, .wc_ready, .wc_op, .wc_plane(t_wp), .wc_row, .wi_valid, .wi_plane(t_wp), .wi_beat, .wi_data,
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl, .bd_valid, .bd_plane, .bd_beat, .bd_free,
        .bi_valid, .bi_ready, .bi_plane, .bi_beat, .bi_data,
        .mp_valid, .mp_block, .mp_page, .mr_phys, .ev_valid, .ev_ready('1), .ev_block, .ev_phys,
        .nc_valid(lc_valid), .nc_ready(lc_ready), .nc_op(lc_op), .nc_plane(lc_plane), .nc_row(lc_row), .nc_lvl(lc_lvl),
        .nd_valid(ld_valid), .nd_plane(ld_plane), .nd_beat(ld_beat), .nd_free(ld_free),
        .ni_valid(li_valid), .ni_plane(li_plane), .ni_beat(li_beat), .ni_data(li_data), .np_idle(idle_i), .np_idle_o(idle_o));
    hbf_pins #(.PL_LG(PL_LG), .ROW_W(PB_W + BLK_LG), .DAT_W(1152), .STAGES(STAGES)) u_pins (
        .clk, .rst_n(rst_i),
        .l_nc_valid(lc_valid), .l_nc_ready(lc_ready), .l_nc_op(lc_op), .l_nc_plane(lc_plane), .l_nc_row(lc_row), .l_nc_lvl(lc_lvl),
        .l_nr_ready(l_ready), .l_np_data(l_data), .l_np_idle(l_idle), .l_np_fail(np_fail),
        .l_nd_valid(ld_valid), .l_nd_plane(ld_plane), .l_nd_beat(ld_beat), .l_nd_free(ld_free), .l_nq_valid(nq_valid), .l_nq_data(nq_data),
        .l_ni_valid(li_valid), .l_ni_plane(li_plane), .l_ni_beat(li_beat), .l_ni_data({2{li_data}}),
        .nc_valid(p_valid), .nc_ready, .nc_op(p_op), .nc_plane(p_plane), .nc_row(p_row), .nc_lvl(p_lvl), .nr_ready, .np_data, .np_idle, .np_fail(x_fail),
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid(x_valid), .nq_data(x_data), .ni_valid, .ni_plane, .ni_beat, .ni_data);

    // The core dies do not see a reset of the base die alone: a command that waits at their pins just then (w_*) is still taken.
    logic [1:0]                     p_valid, w_valid, w_table;
    logic [1:0][2:0]                p_op, p_lvl, w_op, w_lvl;
    logic [1:0][PL_LG-1:0]          p_plane, w_plane;
    logic [1:0][PB_W+BLK_LG-1:0]    p_row, w_row;
    for (genvar c = 0; c < 2; c++) begin : pin
        assign nc_valid[c] = p_valid[c] || w_valid[c];
        assign {nc_op[c], nc_plane[c], nc_row[c], nc_lvl[c]} = w_valid[c] ? {w_op[c], w_plane[c], w_row[c], w_lvl[c]} : {p_op[c], p_plane[c], p_row[c], p_lvl[c]};
        assign w_table[c]  = int'(w_row[c][BLK_LG +: PB_W]) == T;
        always_ff @(posedge clk) if (!w_valid[c]) {w_op[c], w_plane[c], w_row[c], w_lvl[c]} <= {p_op[c], p_plane[c], p_row[c], p_lvl[c]};
    end
    always_ff @(posedge clk or negedge pwr_i) if (!pwr_i) w_valid <= '0; else w_valid <= nc_valid & ~nc_ready;

    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .NBLK(T + 1)) u_nand (
        .clk, .rst_n(pwr_i), .cfg_tr, .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_tprog, .cfg_ters, .cfg_rber, .cfg_shift_pm, .cfg_shift_max,
        .cfg_bad_page('1), .cfg_pfail_pm, .cfg_stall_pm, .cfg_use_mem(1'b0),
        .cfg_new(1'b1), .cfg_fbad_pm, .cfg_trst_up, .cfg_trst, .bk_valid, .bk_op, .bk_page((PB_W+BLK_LG+PL_LG)'(bk_page)), .bk_beat, .bk_data,
        .bk_q, .bk_next, .nr_ready, .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail(x_fail),
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid(x_valid), .nq_data(x_data), .ni_valid, .ni_plane, .ni_beat, .ni_data, .senses(), .opens(), .sense_ns());

    // ------------------------------------------------------------ what may never happen
    /* verilator lint_off SYNCASYNCNET */
    logic [2:0] go_n;                                                   // cycles since the end of the request to stop
    always_ff @(posedge clk) go_n <= stop_all ? '0 : go_n == '1 ? '1 : go_n + 1'b1;
    always_ff @(posedge clk or negedge pwr_i)
        if (!pwr_i) {n_erase, n_prog, n_sense, n_mark} = '0;
        else begin                                                      // a command counts from its first cycle at the pins on
            for (int c = 0; c < 2; c++) if (nc_valid[c] && !w_valid[c] && int'(nc_row[c][BLK_LG +: PB_W]) == T) begin
                if (nc_op[c] == OP_ERASE) n_erase = n_erase + 1;
                if (nc_op[c] == OP_PROG)  n_prog  = n_prog + 1;
                if (nc_op[c] == OP_SENSE) n_sense = n_sense + 1;
                if (nc_op[c] == OP_PROG && int'(nc_row[c][BLK_LG-1:0]) == D) n_mark = n_mark + 1;
            end
            if (rst_i) begin
                a_own:  assert (own_c || !(tb_valid && tb_we || |bd_valid || walk)) else $error("changes the tables or reads without own");
                a_run:  assert (!run || !own && shst == 2'd0 && tables_ok && !fatal) else $error("run at a wrong time");
                a_walk: assert (!walk || !tb_valid) else $error("table access during a walk");
                a_safe: assert (!st_safe || own && !run && shst == 2'd2 && go_n < 3'd4) else $error("st_safe at a wrong time");
                for (int c = 0; c < 2; c++) begin
                    a_table: assert (!(bc_valid[c] && bc_op[c] inside {OP_ERASE, OP_PROG}) ||
                                     int'(bc_row[c][BLK_LG +: PB_W]) == T && int'(bc_plane[c]) < (1 << TP_LG))
                        else $error("a block that belongs to the host was changed");
                    a_lent: assert (own_c || !(bc_valid[c] || bi_valid[c]) || lp_req && lp_gnt && bc_plane[c] == lp_plane) else $error("a plane that was not lent");
                end
            end
        end
    initial t_erases = '0;
    always @(posedge clk) for (int c = 0; c < 2; c++)
        if (pwr_i && nc_valid[c] && nc_ready[c] && nc_op[c] == OP_ERASE && int'(nc_row[c][BLK_LG +: PB_W]) == T)
            t_erases[nc_plane[c][TP_LG-1:0]] <= t_erases[nc_plane[c][TP_LG-1:0]] + 1'b1;
    // every program or erase of a table block that fails is told to the log, and no other
    logic [(1<<TP_LG)-1:0] t_mine, t_failed, t_told, t_idle;
    logic [6:0]            t_rest;
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) {t_mine, t_failed, t_told, t_rest, t_idle} <= '0;
        else begin
            t_idle <= np_idle[(1<<TP_LG)-1:0];
            for (int j = 0; j < (1 << TP_LG); j++) if (np_idle[j] && !t_idle[j]) begin
                if (t_mine[j] && x_fail[j]) t_failed[j] <= 1'b1;
                t_mine[j] <= 1'b0;
            end
            for (int c = 0; c < 2; c++)
                if (nc_valid[c] && nc_ready[c] && nc_op[c] inside {OP_ERASE, OP_PROG} && int'(nc_plane[c]) < (1 << TP_LG))
                    t_mine[nc_plane[c][TP_LG-1:0]] <= int'(nc_row[c][BLK_LG +: PB_W]) == T;
            if (be_valid && be_ready && be_event.code == 4'd4) t_told[be_event.page[TP_LG-1:0]] <= 1'b1;
            t_rest <= !run || lp_req || be_valid ? '0 : t_rest == '1 ? '1 : t_rest + 1'b1;
            a_told: assert (t_rest != '1 || t_failed == t_told) else $error("table blocks that failed: %b, told: %b", t_failed, t_told);
        end
    a_tb: assert property (@(posedge clk) disable iff (!rst_i) tb_valid && !tb_ready |=> tb_valid && $stable({tb_we, tb_sel, tb_addr}))
        else $error("table request changed before it was taken");
    a_be: assert property (@(posedge clk) disable iff (!rst_i) be_valid && !be_ready |=> be_valid && $stable(be_event))
        else $error("event changed before it was taken");
    a_lp: assert property (@(posedge clk) disable iff (!rst_i) lp_req && $past(lp_req) |-> $stable(lp_plane))
        else $error("lp_plane changed");
    int gnt_low;
    always_ff @(posedge clk) begin
        gnt_low <= lp_gnt || !rst_i ? 0 : gnt_low + 1;
        a_lr: assert (!rst_i || !$rose(lp_req) || gnt_low >= 15) else $error("lp_req rises before the old answer is over");
    end
    for (genvar c = 0; c < 2; c++) begin : hold
        a_pc: assert property (@(posedge clk) disable iff (!rst_i) p_valid[c] && !nc_ready[c] |=>
                               p_valid[c] && $stable({p_op[c], p_plane[c], p_row[c], p_lvl[c]}))
            else $error("command changed before the core dies took it");
        a_late: assert property (@(posedge clk) disable iff (!pwr_i) p_valid[c] && w_valid[c] |->
                                 {p_op[c], p_plane[c], p_row[c], p_lvl[c]} == {w_op[c], w_plane[c], w_row[c], w_lvl[c]})
            else $error("a new command while one from before the reset waits");
        a_bc: assert property (@(posedge clk) disable iff (!rst_i) bc_valid[c] && !bc_ready[c] |=>
                               bc_valid[c] && $stable({bc_op[c], bc_plane[c], bc_row[c], bc_lvl[c]}))
            else $error("command changed before it was taken");
        a_bi: assert property (@(posedge clk) disable iff (!rst_i) bi_valid[c] && !bi_ready[c] |=>
                               bi_valid[c] && $stable({bi_plane[c], bi_beat[c], bi_data}))
            else $error("beat changed before it was taken");
    end
    /* verilator lint_on SYNCASYNCNET */
endmodule
`default_nettype wire
