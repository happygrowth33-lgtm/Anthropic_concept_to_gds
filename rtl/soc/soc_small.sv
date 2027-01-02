// soc_small: the small compute die (docs/design/soc_small.md; soc.md, section 18): every block of the product once, small numbers, joined by the real network.
//
//          x = 0                  x = 1                x = 2
//   y = 0                         port 0  <== HBM      port 1  <== HBM            mem_port (node, end, hbm_ctrl)
//   y = 1  engine  <== flash      attention tile       attention tile             soc_eng | tile_att
//   y = 2                         attention tile       attention tile
//   y = 3  controller             vector tile          vector tile                ctl_tile at half the clock | vec_tile
//
// Every column x >= 1 has a mesh_node in each row, the two nodes at x = 0 have a mesh_end at the west port of column 1, second plane only. The ring of flash
// channel c runs from the engine over a ring_link to port NCH-1-c.
//
// Clocks: one per node, same period, any phase; the controller makes its half clock from the one of its node. The flash side (strips, registers of the DMA,
// register chain) runs with the clock of the engine's node, HBM and its PHY with that of the port. Reset: rst_n begins everywhere at once and ends in every
// node in step with its own clock (soc_rst in mesh_node and mesh_end); the order does not matter, the links find each other (link_hello.sv).
//
// The sockets of all nodes stand in arrays [x][y] below: mi, si into the network, mo, so out of it. Sizes: soc_small_pkg.
`default_nettype none
module soc_small import soc_small_pkg::*, mesh_pkg::*, hbm_pkg::*; #(
    parameter     ROM_FILE = "rom.hex",             // boot ROM of the controller
    parameter int UART_DIV = 4340,                  // its serial line, cycles per bit
    parameter int WD_START = 1 << 26,               // its watchdog, cycles
    parameter int GI_W     = 15,                    // log2 of the group counters of a memory port
    parameter int NST      = 1,                     // stations of the ring links
    parameter int EXPERTS  = 384,                   // most experts of the router in the vector tiles
    localparam int MW      = HDR_MEM + 2048,
    localparam int SW      = HDR_SEC + EXTRA_W + 512
) (
    input  wire  [NY-1:0][NX-1:0]        clk,       // [y][x]; [0][0] and [2][0] have no node
    input  wire                          rst_n,     // from anywhere, while all clocks run
    // controller
    input  wire  [15:0]                  strap,     // [3:0] way to start, [4] number of the die: 0
    input  wire                          tck, tms, trst_n, tdi,
    output wire                          tdo, tdo_oe,
    input  wire                          uart_rx,
    output wire                          uart_tx,
    output wire                          hang,      // the program does not run any more
    output wire                          sleeping,
    // base die of the flash stack: its pins, levels
    output wire                          st_resetsb_n, st_resetbd_n, st_refclk_en,
    output wire  [3:0]                   st_strap,
    output wire  [2:0]                   st_chipid,
    input  wire                          st_ready, st_cattrip,
    input  wire  [1:0]                   st_temp,
    // flash, clock clk[ENG_Y][0]: AXI of every channel with 4 lanes, state of the links, register chain through the link ends
    output wire                          fl_rst_n,  // reset of this side
    output wire  [NCH-1:0][3:0]          ar_valid,
    input  wire  [NCH-1:0][3:0]          ar_ready,
    output wire  [NCH-1:0][3:0][13:0]    ar_id,
    output wire  [NCH-1:0][3:0][35:0]    ar_addr,
    output wire  [NCH-1:0][3:0][7:0]     ar_len,
    output wire  [NCH-1:0][3:0][8:0]     ar_user,
    input  wire  [NCH-1:0][3:0]          r_valid,
    output wire  [NCH-1:0][3:0]          r_ready,
    input  wire  [NCH-1:0][3:0][13:0]    r_id,
    input  wire  [NCH-1:0][3:0][511:0]   r_data,
    input  wire  [NCH-1:0][3:0][8:0]     r_user,
    output wire  [NCH-1:0][3:0]          aw_valid,          // writes; none as long as soc_eng.sv is taken and not soc_eng_stack.sv
    input  wire  [NCH-1:0][3:0]          aw_ready,
    output wire  [NCH-1:0][3:0][66:0]    aw,                // {id, addr, len, user}
    output wire  [NCH-1:0][3:0]          w_valid,
    input  wire  [NCH-1:0][3:0]          w_ready,
    output wire  [NCH-1:0][3:0][511:0]   w,
    input  wire  [NCH-1:0][3:0]          b_valid,
    input  wire  [NCH-1:0][3:0][25:0]    b,
    input  wire  [NCH-1:0]               links_up,  // levels, any clock
    input  wire                          link_irq,
    output wire                          ch_v,
    output wire  [52:0]                  ch_o,
    input  wire                          ca_v,
    input  wire  [31:0]                  ca_i,
    // HBM: settings until the program writes others (static); PHY of every port, clock clk[PORT_Y][p+1]
    input  wire hbm_cfg_t                cfg_hbm,
    output wire  [NP-1:0]                ph_rst_n,
    input  wire  [NP-1:0][2:0]           ph_nck,
    output wire  [NP-1:0]                ph_col_v,
    output wire  [NP-1:0][1:0]           ph_col_p,
    output wire  [NP-1:0]                ph_col_wr,
    output wire  [NP-1:0]                ph_col_ap,
    output wire  [NP-1:0][PB_W-1:0]      ph_col_pb,
    output wire  [NP-1:0][COL_W-1:0]     ph_col_col,
    output wire  [NP-1:0][1:0]           ph_col_m,
    output wire  [NP-1:0]                ph_row_v,
    output wire  [NP-1:0][1:0]           ph_row_op,
    output wire  [NP-1:0]                ph_row_lane,
    output wire  [NP-1:0][PB_W-1:0]      ph_row_pb,
    output wire  [NP-1:0][ROW_W-1:0]     ph_row_row,
    output wire  [NP-1:0]                ph_wd_v,
    output wire  [NP-1:0][4095:0]        ph_wd,
    input  wire  [NP-1:0]                ph_rd_v,
    input  wire  [NP-1:0][4095:0]        ph_rd,
    // for whoever measures
    output hbm_stat_t [NP-1:0]           ph_stat,
    output wire  [NP-1:0]                err_port,          // an error bit stands: levels, clock of the node
    output wire  [NY-1:0][NX-1:0]        err_tile,          // attention tiles
    output wire  [NY-1:0][NX-1:0]        beat               // attention tile takes a beat of key and value
);
    // ------------------------------------------------------------ sockets and links of the nodes, [x][y]
    wire                    ck    [NX][NY] /*verilator split_var*/;
    wire                    u_rst [NX][NY] /*verilator split_var*/;         // reset of the unit
    wire  [3:0]             px    [NX][NY] /*verilator split_var*/;         // place, as it comes through the network
    wire  [4:0]             py    [NX][NY] /*verilator split_var*/;
    wire                    mi_v  [NX][NY] /*verilator split_var*/;         // memory plane
    wire                    mi_r  [NX][NY] /*verilator split_var*/;
    wire  [MW-1:0]          mi_d  [NX][NY] /*verilator split_var*/;
    wire                    mo_v  [NX][NY] /*verilator split_var*/;
    wire  [MW-1:0]          mo_d  [NX][NY] /*verilator split_var*/;
    wire                    si_v  [NX][NY] /*verilator split_var*/;         // second plane
    wire                    si_r  [NX][NY] /*verilator split_var*/;
    wire  [SW-1:0]          si_d  [NX][NY] /*verilator split_var*/;
    wire                    so_v  [NX][NY] /*verilator split_var*/;
    wire                    so_r  [NX][NY] /*verilator split_var*/;         // only the nodes at x = 0 may hold a word
    wire  [SW-1:0]          so_d  [NX][NY] /*verilator split_var*/;
    // the same between node_regs and the unit
    wire                    ui_v  [NX][NY] /*verilator split_var*/;
    wire                    ui_r  [NX][NY] /*verilator split_var*/;
    wire  [SW-1:0]          ui_d  [NX][NY] /*verilator split_var*/;
    wire                    uo_v  [NX][NY] /*verilator split_var*/;
    // links, [3:0] = north, south, west, east as seen from the node that drives them
    wire  [3:0]             m_ck  [NX][NY] /*verilator split_var*/;
    wire  [3:0]             m_v   [NX][NY] /*verilator split_var*/;
    wire  [3:0]             m_cr  [NX][NY] /*verilator split_var*/;
    wire  [3:0][MW-1:0]     m_d   [NX][NY] /*verilator split_var*/;
    wire  [3:0]             s_ck  [NX][NY] /*verilator split_var*/;
    wire  [3:0]             s_v   [NX][NY] /*verilator split_var*/;
    wire  [3:0]             s_cr  [NX][NY] /*verilator split_var*/;
    wire  [3:0][SW-1:0]     s_d   [NX][NY] /*verilator split_var*/;
    wire  [7:0]             e_stat [NY] /*verilator split_var*/;            // link of a node at x = 0
    for (genvar x = 0; x < NX; x++) begin : g_ckx
        for (genvar y = 0; y < NY; y++) begin : g_cky
            assign ck[x][y] = clk[y][x];
        end
    end

    // ------------------------------------------------------------ nodes
    for (genvar x = 1; x < NX; x++) begin : g_x
        for (genvar y = 0; y < NY; y++) begin : g_y
            localparam bit EDGE = x == 1 && (y == ENG_Y || y == CTL_Y);     // a node at x = 0 hangs here
            wire [3:0]                   mk, mv, mc, sk, sv, sc;            // what comes from the neighbours
            wire [3:0][MW-1:0]           md;
            wire [3:0][SW-1:0]           sd;
            wire [7:0][7:0]              stat;
            wire [1:0][N_PORT-1:0][31:0] n_sent, n_blocked;
            if (y > 0) begin : g_n
                assign {mk[L_NORTH], mv[L_NORTH], mc[L_NORTH], md[L_NORTH]} = {m_ck[x][y-1][L_SOUTH], m_v[x][y-1][L_SOUTH], m_cr[x][y-1][L_SOUTH], m_d[x][y-1][L_SOUTH]};
                assign {sk[L_NORTH], sv[L_NORTH], sc[L_NORTH], sd[L_NORTH]} = {s_ck[x][y-1][L_SOUTH], s_v[x][y-1][L_SOUTH], s_cr[x][y-1][L_SOUTH], s_d[x][y-1][L_SOUTH]};
            end else begin : g_n
                assign {mk[L_NORTH], mv[L_NORTH], mc[L_NORTH], md[L_NORTH]} = '0;
                assign {sk[L_NORTH], sv[L_NORTH], sc[L_NORTH], sd[L_NORTH]} = '0;
            end
            if (y < NY-1) begin : g_s
                assign {mk[L_SOUTH], mv[L_SOUTH], mc[L_SOUTH], md[L_SOUTH]} = {m_ck[x][y+1][L_NORTH], m_v[x][y+1][L_NORTH], m_cr[x][y+1][L_NORTH], m_d[x][y+1][L_NORTH]};
                assign {sk[L_SOUTH], sv[L_SOUTH], sc[L_SOUTH], sd[L_SOUTH]} = {s_ck[x][y+1][L_NORTH], s_v[x][y+1][L_NORTH], s_cr[x][y+1][L_NORTH], s_d[x][y+1][L_NORTH]};
            end else begin : g_s
                assign {mk[L_SOUTH], mv[L_SOUTH], mc[L_SOUTH], md[L_SOUTH]} = '0;
                assign {sk[L_SOUTH], sv[L_SOUTH], sc[L_SOUTH], sd[L_SOUTH]} = '0;
            end
            if (x > 1) begin : g_w
                assign {mk[L_WEST], mv[L_WEST], mc[L_WEST], md[L_WEST]} = {m_ck[x-1][y][L_EAST], m_v[x-1][y][L_EAST], m_cr[x-1][y][L_EAST], m_d[x-1][y][L_EAST]};
                assign {sk[L_WEST], sv[L_WEST], sc[L_WEST], sd[L_WEST]} = {s_ck[x-1][y][L_EAST], s_v[x-1][y][L_EAST], s_cr[x-1][y][L_EAST], s_d[x-1][y][L_EAST]};
            end else begin : g_w
                assign {mk[L_WEST], mv[L_WEST], mc[L_WEST], md[L_WEST]} = '0;
                if (EDGE) begin : g_e
                    assign {sk[L_WEST], sv[L_WEST], sc[L_WEST], sd[L_WEST]} = {s_ck[0][y][L_EAST], s_v[0][y][L_EAST], s_cr[0][y][L_EAST], s_d[0][y][L_EAST]};
                end else begin : g_e
                    assign {sk[L_WEST], sv[L_WEST], sc[L_WEST], sd[L_WEST]} = '0;
                end
            end
            if (x < NX-1) begin : g_ea
                assign {mk[L_EAST], mv[L_EAST], mc[L_EAST], md[L_EAST]} = {m_ck[x+1][y][L_WEST], m_v[x+1][y][L_WEST], m_cr[x+1][y][L_WEST], m_d[x+1][y][L_WEST]};
                assign {sk[L_EAST], sv[L_EAST], sc[L_EAST], sd[L_EAST]} = {s_ck[x+1][y][L_WEST], s_v[x+1][y][L_WEST], s_cr[x+1][y][L_WEST], s_d[x+1][y][L_WEST]};
            end else begin : g_ea
                assign {mk[L_EAST], mv[L_EAST], mc[L_EAST], md[L_EAST]} = '0;      // the bridge of the product stands here
                assign {sk[L_EAST], sv[L_EAST], sc[L_EAST], sd[L_EAST]} = '0;
            end
            wire [3:0] nx;
            wire [4:0] ny;
            wire       nd;
            mesh_node #(.Y_MID(VEC_Y), .TURN_N(VEC_Y), .TURN_S(VEC_Y)) u_node (
                .clk(ck[x][y]), .rst_ni(rst_n), .rst_no(u_rst[x][y]), .x_i(4'(x)), .y_i(5'(y)), .die_i(1'b0), .x_o(nx), .y_o(ny), .die_o(nd), .x(px[x][y]), .y(py[x][y]), .die(),
                .mi_valid(mi_v[x][y]), .mi_ready(mi_r[x][y]), .mi_d(mi_d[x][y]), .mo_valid(mo_v[x][y]), .mo_d(mo_d[x][y]),
                .si_valid(si_v[x][y]), .si_ready(si_r[x][y]), .si_d(si_d[x][y]), .so_valid(so_v[x][y]), .so_d(so_d[x][y]),
                .m_lo_clk(m_ck[x][y]), .m_lo_v(m_v[x][y]), .m_lo_cr(m_cr[x][y]), .m_lo_d(m_d[x][y]), .m_li_clk(mk), .m_li_v(mv), .m_li_cr(mc), .m_li_d(md),
                .s_lo_clk(s_ck[x][y]), .s_lo_v(s_v[x][y]), .s_lo_cr(s_cr[x][y]), .s_lo_d(s_d[x][y]), .s_li_clk(sk), .s_li_v(sv), .s_li_cr(sc), .s_li_d(sd),
                .start('0), .stat, .cnt_sent(n_sent), .cnt_blocked(n_blocked));
            node_regs u_regs (.clk(ck[x][y]), .rst_n(u_rst[x][y]), .x(px[x][y]), .y(py[x][y]), .die(1'b0), .so_valid(so_v[x][y]), .so_ready(1'b1), .so_d(so_d[x][y]),
                .si_valid(si_v[x][y]), .si_ready(si_r[x][y]), .si_d(si_d[x][y]), .uo_valid(uo_v[x][y]), .ui_valid(ui_v[x][y]), .ui_ready(ui_r[x][y]), .ui_d(ui_d[x][y]),
                .stat, .cnt_sent(n_sent), .cnt_blocked(n_blocked));
            assign so_r[x][y] = 1'b1;
        end
    end

    // the two nodes at x = 0: one link of the second plane to column 1
    for (genvar y = 0; y < NY; y++) begin : g_end
        if (y == ENG_Y || y == CTL_Y) begin : g_e
            wire          k, v, c;
            wire [SW-1:0] d;
            mesh_end u_end (.clk(ck[0][y]), .rst_ni(rst_n), .rst_no(u_rst[0][y]), .i_valid(si_v[0][y]), .i_ready(si_r[0][y]), .i_d(si_d[0][y]),
                .o_valid(so_v[0][y]), .o_ready(so_r[0][y]), .o_d(so_d[0][y]), .lo_clk(k), .lo_v(v), .lo_cr(c), .lo_d(d),
                .li_clk(s_ck[1][y][L_WEST]), .li_v(s_v[1][y][L_WEST]), .li_cr(s_cr[1][y][L_WEST]), .li_d(s_d[1][y][L_WEST]), .start('0), .stat(e_stat[y]));
            assign {s_ck[0][y], s_v[0][y], s_cr[0][y]} = {k, 3'b0, v, 3'b0, c, 3'b0};
            assign s_d[0][y]  = {d, {(3*SW){1'b0}}};
            assign px[0][y]   = '0;
            assign py[0][y]   = 5'(y);
        end else begin : g_e
            assign {s_ck[0][y], s_v[0][y], s_cr[0][y], s_d[0][y], px[0][y], py[0][y], u_rst[0][y], si_r[0][y], so_v[0][y], so_d[0][y], e_stat[y]} = '0;
            assign {si_v[0][y], si_d[0][y], so_r[0][y], uo_v[0][y], ui_v[0][y], ui_r[0][y], ui_d[0][y]} = '0;
        end
        assign {m_ck[0][y], m_v[0][y], m_cr[0][y], mi_v[0][y], mi_r[0][y], mo_v[0][y]} = '0;
        for (genvar l = 0; l < 4; l++) begin : g_l
            assign m_d[0][y][l] = '0;
        end
        assign {mi_d[0][y], mo_d[0][y]} = '0;
    end

    // ------------------------------------------------------------ memory ports
    wire [NCH-1:0]         c_hw_valid, c_hw_ready, c_hw_done, c_hr_valid, c_hr_ready, c_hd_valid;   // rings at the engine, [channel]
    wire [NCH-1:0][24:0]   c_hw_addr, c_hr_addr;
    wire [NCH-1:0][2047:0] c_hw_data, c_hd_data;
    row_op_e               row_op [NP];
    for (genvar p = 0; p < NP; p++) begin : g_port
        localparam int X = p + 1, C = NCH - 1 - p;
        wire          hw_valid, hw_ready, hr_valid, hr_ready, hd_valid;
        wire [24:0]   hw_addr, hr_addr;
        wire [2047:0] hw_data, hd_data;
        ring_link #(.NST(NST)) u_ring (.clk_e(ck[0][ENG_Y]), .rst_e_n(rst_n), .e_hw_valid(c_hw_valid[C]), .e_hw_ready(c_hw_ready[C]), .e_hw_addr(c_hw_addr[C]), .e_hw_data(c_hw_data[C]),
            .e_hr_valid(c_hr_valid[C]), .e_hr_ready(c_hr_ready[C]), .e_hr_addr(c_hr_addr[C]), .e_hd_valid(c_hd_valid[C]), .e_hd_data(c_hd_data[C]), .e_hw_done(c_hw_done[C]), .up_e(),
            .clk_m(ck[X][PORT_Y]), .rst_m_n(rst_n), .m_hw_valid(hw_valid), .m_hw_ready(hw_ready), .m_hw_addr(hw_addr), .m_hw_data(hw_data),
            .m_hr_valid(hr_valid), .m_hr_ready(hr_ready), .m_hr_addr(hr_addr), .m_hd_valid(hd_valid), .m_hd_data(hd_data), .up_m());
        mem_port #(.NEAR(1'b0), .GI_W(GI_W), .Y_MID(VEC_Y), .X_BR(NX)) u_port (
            .clk(ck[X][PORT_Y]), .rst_n(u_rst[X][PORT_Y]), .clk_e(1'b0), .rst_e_ni(rst_n), .x(px[X][PORT_Y]), .y(py[X][PORT_Y]), .die(1'b0), .cfg_def(cfg_hbm),
            .cnt_sent('0), .cnt_blocked('0),                            // node_regs answers for them
            .err(err_port[p]), .up(), .mi_valid(mi_v[X][PORT_Y]), .mi_ready(mi_r[X][PORT_Y]), .mi_d(mi_d[X][PORT_Y]), .mo_valid(mo_v[X][PORT_Y]), .mo_d(mo_d[X][PORT_Y]),
            .si_valid(ui_v[X][PORT_Y]), .si_ready(ui_r[X][PORT_Y]), .si_d(ui_d[X][PORT_Y]), .so_valid(uo_v[X][PORT_Y]), .so_d(so_d[X][PORT_Y]),
            .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid, .hd_data,
            .ph_nck(ph_nck[p]), .ph_col_v(ph_col_v[p]), .ph_col_p(ph_col_p[p]), .ph_col_wr(ph_col_wr[p]), .ph_col_ap(ph_col_ap[p]), .ph_col_pb(ph_col_pb[p]), .ph_col_col(ph_col_col[p]),
            .ph_col_m(ph_col_m[p]), .ph_row_v(ph_row_v[p]), .ph_row_op(row_op[p]), .ph_row_lane(ph_row_lane[p]), .ph_row_pb(ph_row_pb[p]), .ph_row_row(ph_row_row[p]), .ph_wd_v(ph_wd_v[p]),
            .ph_wd(ph_wd[p]), .ph_rd_v(ph_rd_v[p]), .ph_rd(ph_rd[p]), .stat(ph_stat[p]));
        assign ph_row_op[p] = row_op[p];
        assign ph_rst_n[p]  = u_rst[X][PORT_Y];
    end

    // ------------------------------------------------------------ attention tiles
    for (genvar k = 0; k < NX*NY; k++) begin : g_att
        localparam int x = k % NX, y = k / NX;
        if (x > 0 && ATT_YM[y]) begin : g_t
            tile_att #(.DIE_LG(DIE_LG), .VT_LG(VT_LG), .HALF_LG(HALF_LG), .COL_LG(COL_LG), .ROW_LG(ROW_LG), .TILE_Y0(TILE_Y), .TILE_Y1(TILE_Y), .PORT_LG(PORT_LG), .NEAR0(PORT_Y), .FAR0(PORT_Y),
                .NEAR1(PORT_Y), .FAR1(PORT_Y), .CTL_Y(CTL_Y), .REQ_LG(REQ_LG)) u_tile (
                .clk(ck[x][y]), .rst_n(u_rst[x][y]), .x(px[x][y]), .y(py[x][y]), .die(1'b0),
                .mi_valid(mi_v[x][y]), .mi_ready(mi_r[x][y]), .mi_d(mi_d[x][y]), .mo_valid(mo_v[x][y]), .mo_d(mo_d[x][y]),
                .si_valid(ui_v[x][y]), .si_ready(ui_r[x][y]), .si_d(ui_d[x][y]), .so_valid(uo_v[x][y]), .so_d(so_d[x][y]), .err(err_tile[y][x]), .beat(beat[y][x]), .x_busy());
        end else begin : g_t
            assign {err_tile[y][x], beat[y][x]} = '0;
        end
    end

    // ------------------------------------------------------------ vector tiles
    for (genvar x = 1; x < NX; x++) begin : g_vec
        vec_tile #(.NCL(CLUSTERS), .CTL_X(0), .CTL_Y(CTL_Y), .ENG_Y(ENG_YM), .HALVES(1), .PORT_LG(PORT_LG), .COLS_LG(COL_LG), .NEAR0(PORT_Y), .LOW(LOW), .HALF_LG(HALF_LG), .VT_LG(VT_LG),
            .DIE_LG(DIE_LG), .SET_LG(SET_LG), .REQ_LG(REQ_LG), .EXPERTS(EXPERTS)) u_vec (
            .clk(ck[x][VEC_Y]), .rst_n(u_rst[x][VEC_Y]), .x(px[x][VEC_Y]), .y(py[x][VEC_Y]), .die(1'b0),
            .mi_valid(mi_v[x][VEC_Y]), .mi_ready(mi_r[x][VEC_Y]), .mi_d(mi_d[x][VEC_Y]), .mo_valid(mo_v[x][VEC_Y]), .mo_d(mo_d[x][VEC_Y]),
            .si_valid(ui_v[x][VEC_Y]), .si_ready(ui_r[x][VEC_Y]), .si_d(ui_d[x][VEC_Y]), .so_valid(uo_v[x][VEC_Y]), .so_d(so_d[x][VEC_Y]));
    end

    // ------------------------------------------------------------ engine
    wire [NCH-1:0]       cp_valid, cp_ready, dn_valid, er_valid;
    wire [75:0]          cp_d;
    wire [NCH-1:0][7:0]  dn_tag;
    wire [NCH-1:0][3:0]  dn_err, er_code;
    wire [NCH-1:0][21:0] er_page;
    wire [NCH-1:0][1:0]  er_lane;
    wire                 win_open, err_eng;
    wire [15:0]          win_close_in, cfg_t_prog, cfg_t_erase, cfg_t_read;
    wire [7:0]           share, cfg_open, cfg_erases;
    wire [24:0]          cfg_lo, cfg_hi;
    wire                 e_clk = ck[0][ENG_Y];
    assign fl_rst_n = u_rst[0][ENG_Y];
    node_regs u_eng_regs (.clk(e_clk), .rst_n(fl_rst_n), .x(px[0][ENG_Y]), .y(py[0][ENG_Y]), .die(1'b0), .so_valid(so_v[0][ENG_Y]), .so_ready(so_r[0][ENG_Y]), .so_d(so_d[0][ENG_Y]),
        .si_valid(si_v[0][ENG_Y]), .si_ready(si_r[0][ENG_Y]), .si_d(si_d[0][ENG_Y]), .uo_valid(uo_v[0][ENG_Y]), .ui_valid(ui_v[0][ENG_Y]), .ui_ready(ui_r[0][ENG_Y]), .ui_d(ui_d[0][ENG_Y]),
        .stat({e_stat[ENG_Y], 56'd0}), .cnt_sent('0), .cnt_blocked('0));
    soc_eng u_eng (.clk(e_clk), .rst_n(fl_rst_n), .x(px[0][ENG_Y]), .y(py[0][ENG_Y]), .die(1'b0), .links_up,
        .si_valid(ui_v[0][ENG_Y]), .si_ready(ui_r[0][ENG_Y]), .si_d(ui_d[0][ENG_Y]), .so_valid(uo_v[0][ENG_Y]), .so_ready(so_r[0][ENG_Y]), .so_d(so_d[0][ENG_Y]), .err(err_eng),
        .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code, .win_open, .win_close_in, .share, .cfg_t_prog, .cfg_t_erase, .cfg_t_read,
        .cfg_open, .cfg_lo, .cfg_hi, .cfg_erases,
        .hw_valid(c_hw_valid), .hw_ready(c_hw_ready), .hw_addr(c_hw_addr), .hw_data(c_hw_data), .hr_valid(c_hr_valid), .hr_ready(c_hr_ready), .hr_addr(c_hr_addr), .hd_valid(c_hd_valid), .hd_data(c_hd_data),
        .hw_done(c_hw_done), .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .aw_valid, .aw_ready, .aw, .w_valid, .w_ready, .w, .b_valid, .b);

    // ------------------------------------------------------------ controller
    wire           clk_h, rst_h_n, h_so_valid, h_si_valid, h_si_ready;
    wire [SW-1:0]  h_so_d, h_si_d;
    soc_half u_half (.clk(ck[0][CTL_Y]), .rst_n(u_rst[0][CTL_Y]), .clk_h, .rst_h_n, .i_valid(si_v[0][CTL_Y]), .i_ready(si_r[0][CTL_Y]), .i_d(si_d[0][CTL_Y]),
        .o_valid(so_v[0][CTL_Y]), .o_ready(so_r[0][CTL_Y]), .o_d(so_d[0][CTL_Y]), .si_valid(h_si_valid), .si_ready(h_si_ready), .si_d(h_si_d), .so_valid(h_so_valid), .so_d(h_so_d));
    assign {uo_v[0][CTL_Y], ui_v[0][CTL_Y], ui_r[0][CTL_Y], ui_d[0][CTL_Y]} = '0;

    // Error levels of the nodes, each through its own synchroniser, then as two lines to the core: 10 a memory port, 11 a tile or the engine
    localparam int NE = NP + NX*NY + 1;
    wire [NE-1:0] err_s;
    logic [1:0]   irq_err;
    soc_sync3 #(.W(NE)) u_err (.clk(clk_h), .rst_n(rst_h_n), .d({err_eng, err_tile, err_port}), .q(err_s));
    always_ff @(posedge clk_h or negedge rst_h_n)
        if (!rst_h_n) irq_err <= '0;
        else          irq_err <= {|err_s[NE-1:NP], |err_s[NP-1:0]};
    ctl_tile #(.ROM_FILE(ROM_FILE), .NC(NCH), .NSTK(1), .UART_DIV(UART_DIV), .WD_START(WD_START), .XN(NX + 1), .YN(NY), .ATT_X(COLS_X), .ATT_Y(ATT_YM), .VEC_X(COLS_X), .VEC_Y(VEC_YM),
        .ENG_Y(ENG_YM), .MY_Y(CTL_Y), .NEAR0(PORT_Y), .FAR0(PORT_Y), .NEAR1(PORT_Y), .FAR1(PORT_Y), .PORT_LG(PORT_LG)) u_ctl (
        .clk(clk_h), .rst_n(rst_h_n), .s_clk(e_clk), .s_rst_n(fl_rst_n), .strap, .tck, .tms, .trst_n, .tdi, .tdo, .tdo_oe, .uart_rx, .uart_tx, .irq_i({3'b0, irq_err, 10'b0}),
        .st_resetsb_n, .st_resetbd_n, .st_refclk_en, .st_strap, .st_chipid, .st_ready, .st_cattrip, .st_temp,
        .si_valid(h_si_valid), .si_ready(h_si_ready), .si_d(h_si_d), .so_valid(h_so_valid), .so_d(h_so_d),
        .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code, .win_open, .win_close_in, .share, .cfg_t_prog, .cfg_t_erase, .cfg_t_read,
        .cfg_open, .cfg_lo, .cfg_hi, .cfg_erases, .ch_v, .ch_o, .ca_v, .ca_i, .link_irq, .hang, .sleeping);
endmodule
`default_nettype wire
