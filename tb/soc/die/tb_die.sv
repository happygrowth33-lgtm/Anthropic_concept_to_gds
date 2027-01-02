// tb_die: the small die with models of what stands outside: HBM behind its PHY at every port, flash channels, their links with the registers, pins of the base die.
// die.cpp gives the clocks, fills the memories, starts the program and writes down every packet (die_pkg.sv).
`default_nettype none
module tb_die import soc_small_pkg::*, hbm_pkg::*, hbm4_pkg::*, hbm4_cfg_pkg::*, die_pkg::*; #(
    parameter int FLASH_LG = 18,                        // 64-byte words of a flash channel
    parameter int GI_W     = 15,
    parameter int EXPERTS  = 64,
    parameter int RATE     = 9375,                      // HBM pins, Mb/s; +pin_rate and +preset go first
    parameter int PRESET   = 0
) (
    input  wire  [NY-1:0][NX-1:0]   clk,                // [y][x]
    input  wire                     rst_n,
    input  wire  [15:0]             cfg_tr, cfg_lat,    // flash: array time and fixed latency, cycles
    input  wire  [9:0]              cfg_rate, cfg_retry_pm, cfg_stall_pm,
    input  wire  [NCH-1:0][23:0]    cfg_bad_page,       // {page of the lane, lane} that cannot be read; all ones: none
    input  wire  [31:0]             n_words,            // words of a port that the bench knows
    input  wire                     go_load, go_dump,
    output wire                     hang, sleeping, uart_tx,
    output logic [31:0]             n_viol, n_pin, n_flash,         // broken rules: HBM, its pins, flash
    output wire  [NP-1:0]           err_port,
    output wire  [NY-1:0][NX-1:0]   err_tile, beat,
    output logic [31:0]             n_out                           // cells written outside the words that the bench knows
);
    localparam int DW = 2048;
    // ------------------------------------------------------------ the die
    wire                         st_resetsb_n, st_resetbd_n, st_refclk_en, fl_rst_n, ch_v, tdo, tdo_oe;
    wire  [3:0]                  st_strap;
    wire  [2:0]                  st_chipid;
    logic                        st_ready;
    wire  [NCH-1:0][3:0]         ar_valid, ar_ready, r_valid, r_ready, aw_valid, w_valid;
    wire  [NCH-1:0][3:0][13:0]   ar_id, r_id;
    wire  [NCH-1:0][3:0][35:0]   ar_addr;
    wire  [NCH-1:0][3:0][7:0]    ar_len;
    wire  [NCH-1:0][3:0][8:0]    ar_user, r_user;
    wire  [NCH-1:0][3:0][511:0]  r_data, w;
    wire  [NCH-1:0][3:0][66:0]   aw;
    wire  [52:0]                 ch_o;
    logic                        ca_v;
    logic [31:0]                 ca_i;
    hbm_cfg_t                    cfg_hbm;
    wire  [NP-1:0]               ph_rst_n, ph_col_v, ph_col_wr, ph_col_ap, ph_row_v, ph_row_lane, ph_wd_v, ph_rd_v;
    wire  [NP-1:0][2:0]          ph_nck;
    wire  [NP-1:0][1:0]          ph_col_p, ph_col_m, ph_row_op;
    wire  [NP-1:0][PB_W-1:0]     ph_col_pb, ph_row_pb;
    wire  [NP-1:0][COL_W-1:0]    ph_col_col;
    wire  [NP-1:0][ROW_W-1:0]    ph_row_row;
    wire  [NP-1:0][2*DW-1:0]     ph_wd, ph_rd;
    hbm_stat_t [NP-1:0]          ph_stat;
    initial cfg_hbm = hbm4_ctl(run_rate(RATE), run_preset(PRESET));
    soc_small #(.ROM_FILE("rom.hex"), .UART_DIV(16), .GI_W(GI_W), .EXPERTS(EXPERTS)) u_die (
        .clk, .rst_n, .strap(16'h0001), .tck(1'b0), .tms(1'b1), .trst_n(1'b0), .tdi(1'b1), .tdo, .tdo_oe, .uart_rx(1'b1), .uart_tx, .hang, .sleeping,
        .st_resetsb_n, .st_resetbd_n, .st_refclk_en, .st_strap, .st_chipid, .st_ready, .st_cattrip(1'b0), .st_temp(2'b0),
        .fl_rst_n, .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .aw_valid, .aw_ready('1), .aw, .w_valid, .w_ready('1), .w, .b_valid('0), .b('0), .links_up({NCH{st_ready}}), .link_irq(1'b0), .ch_v, .ch_o, .ca_v, .ca_i, .cfg_hbm,
        .ph_rst_n, .ph_nck, .ph_col_v, .ph_col_p, .ph_col_wr, .ph_col_ap, .ph_col_pb, .ph_col_col, .ph_col_m, .ph_row_v, .ph_row_op, .ph_row_lane, .ph_row_pb, .ph_row_row,
        .ph_wd_v, .ph_wd, .ph_rd_v, .ph_rd, .ph_stat, .err_port, .err_tile, .beat);

    // ------------------------------------------------------------ HBM
    localparam int N_PC = 8, PH = 4;
    logic [NP-1:0][N_PC-1:0][31:0] viol;
    logic [NP-1:0][31:0]           pin, outside [N_PC];
    for (genvar p = 0; p < NP; p++) begin : g_hbm
        wire                            ck = clk[PORT_Y][p+1];
        logic [2:0]                     n_ck;
        row_cmd_t [N_PC-1:0][PH-1:0]    row;
        col_cmd_t [N_PC-1:0][PH-1:0]    col;
        logic [N_PC-1:0][PH-1:0]        wd_valid, rd_valid;
        logic [N_PC-1:0][PH-1:0][255:0] wd_data, rd_data;
        hbm4_phy #(.N_PC(N_PC), .RATE(RATE), .PRESET(PRESET), .PH(PH)) u_phy (
            .clk(ck), .rst_n(ph_rst_n[p]), .ph_nck(ph_nck[p]), .ph_col_v(ph_col_v[p]), .ph_col_p(ph_col_p[p]), .ph_col_wr(ph_col_wr[p]), .ph_col_ap(ph_col_ap[p]),
            .ph_col_pb(ph_col_pb[p]), .ph_col_col(ph_col_col[p]), .ph_col_m(ph_col_m[p]), .ph_row_v(ph_row_v[p]), .ph_row_op(row_op_e'(ph_row_op[p])), .ph_row_lane(ph_row_lane[p]),
            .ph_row_pb(ph_row_pb[p]), .ph_row_row(ph_row_row[p]), .ph_wd_v(ph_wd_v[p]), .ph_wd(ph_wd[p]), .ph_rd_v(ph_rd_v[p]), .ph_rd(ph_rd[p]),
            .n_ck, .row, .col, .wd_valid, .wd_data, .rd_valid, .rd_data, .n_err(pin[p]));
        for (genvar i = 0; i < N_PC; i++) begin : g_pc
            hbm4_pc #(.RATE(RATE), .PRESET(PRESET), .PH(PH), .ID(0)) u_pc (
                .clk(ck), .rst_n(ph_rst_n[p]), .n_ck, .row(row[i]), .col(col[i]), .wd_valid(wd_valid[i]), .wd_data(wd_data[i]), .rd_valid(rd_valid[i]), .rd_data(rd_data[i]),
                .n_viol(viol[p][i]), .first_rules(), .first_ck(), .stat(), .trace_on(1'b0));
            always @(posedge go_load) begin
                bit [255:0] d;
                for (int a = 0; a < int'(n_words); a++) if (die_cell(p, i, a, d) != 0) u_pc.put(word_key(a, HBM4_SID), d);
            end
            always @(posedge go_dump) begin
                int n, k;
                n = 0;
                for (int a = 0; a < int'(n_words); a++) begin
                    k = word_key(a, HBM4_SID);
                    if (u_pc.mem.exists(k) != 0) begin
                        die_left(p, i, a, u_pc.mem[k]);
                        n++;
                    end
                end
                outside[i][p] = 32'(u_pc.mem.num() - n);
            end
        end
    end
    always_comb begin
        {n_viol, n_pin, n_out} = '0;
        for (int p = 0; p < NP; p++) begin
            n_pin += pin[p];
            for (int i = 0; i < N_PC; i++) begin
                n_viol += viol[p][i];
                n_out  += outside[i][p];
            end
        end
    end

    // ------------------------------------------------------------ flash
    wire e_clk = clk[ENG_Y][0];
    logic [NCH-1:0][7:0]  f_viol;
    for (genvar c = 0; c < NCH; c++) begin : g_flash
        hbf_ch_model #(.BANK_LG(8), .MEM_LG(FLASH_LG)) u_hbf (
            .clk(e_clk), .rst_n(fl_rst_n), .cfg_tr, .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_lat, .cfg_rate, .cfg_shuffle(1'b1), .cfg_retry_pm, .cfg_cecc_pm(10'd0),
            .cfg_stall_pm, .cfg_bad_page(cfg_bad_page[c]), .cfg_use_mem(1'b1),
            .ar_valid(ar_valid[c]), .ar_ready(ar_ready[c]), .ar_id(ar_id[c]), .ar_addr(ar_addr[c]), .ar_len(ar_len[c]), .ar_user(ar_user[c]),
            .r_valid(r_valid[c]), .r_ready(r_ready[c]), .r_id(r_id[c]), .r_data(r_data[c]), .r_user(r_user[c]), .viol(f_viol[c]), .senses(), .opens(), .sense_ns());
        always @(posedge go_load) begin
            bit [511:0] d;
            for (int a = 0; a < 1 << FLASH_LG; a++) begin
                if (die_page(c, a, d) == 0) break;
                u_hbf.mem[a] = d;
            end
        end
    end
    int n_wr;                                           // writes into the flash: nothing here asks for them
    always @(posedge e_clk or negedge rst_n) if (!rst_n) n_wr <= 0; else n_wr <= n_wr + $countones(aw_valid) + $countones(w_valid);
    always_comb begin
        n_flash = 32'(n_wr);
        for (int c = 0; c < NCH; c++) n_flash += 32'($countones(f_viol[c]));
    end

    // ------------------------------------------------------------ base die: pins, and the registers of its 16 links in a chain, {hop 4, write, address 16, data 32}
    int    up;
    int    left;
    logic [52:0] cmd;
    bit   [31:0] side_d [16];                           // data register of the sideband
    bit   [31:0] side [int];                            // registers of the base die behind it: {channel, address}
    assign st_ready = up == 400;
    always @(posedge e_clk or negedge rst_n)
        if (!rst_n) begin
            up <= 0; left <= 0; ca_v <= 1'b0;
        end else begin
            up   <= st_resetbd_n && st_resetsb_n && st_refclk_en ? (up == 400 ? up : up + 1) : 0;
            ca_v <= 1'b0;
            ca_i <= $urandom;
            if (ch_v) begin cmd <= ch_o; left <= 5 + $urandom_range(20); end
            else if (left != 0) begin
                left <= left - 1;
                if (left == 1) begin
                    automatic int h = int'(cmd[52:49]), k = int'(cmd[52:49]) << 28 ^ int'(cmd[27:0]);
                    ca_v <= 1'b1;
                    ca_i <= '0;
                    case (cmd[47:32])
                        16'h8004: ca_i <= {13'd0, st_ready ? 3'd1 : 3'd0, 16'd0};
                        16'h8008: if (cmd[48]) side_d[h] <= cmd[31:0]; else ca_i <= side_d[h];
                        16'h8010: if (cmd[48]) begin
                            if (cmd[31]) side[k] = side_d[h];
                            else         side_d[h] <= side.exists(k) != 0 ? side[k] : 32'd0;
                        end
                        default: ;                      // nothing lost, nothing retried
                    endcase
                end
            end
        end

    // ------------------------------------------------------------ RAM of the controller, words: the bench loads the program and talks to it through the box (sw/ctl/box.h)
    export "DPI-C" function ram_put;
    export "DPI-C" function ram_get;
    `define RAM(B, L) u_die.u_ctl.u_mem.bank[B].lane[L].u_ram.mem[a[12:0]]
    function void ram_put(input int a, input int v);
        case (a[14:13])
            2'd0: begin `RAM(0, 0) = v[7:0]; `RAM(0, 1) = v[15:8]; `RAM(0, 2) = v[23:16]; `RAM(0, 3) = v[31:24]; end
            2'd1: begin `RAM(1, 0) = v[7:0]; `RAM(1, 1) = v[15:8]; `RAM(1, 2) = v[23:16]; `RAM(1, 3) = v[31:24]; end
            2'd2: begin `RAM(2, 0) = v[7:0]; `RAM(2, 1) = v[15:8]; `RAM(2, 2) = v[23:16]; `RAM(2, 3) = v[31:24]; end
            2'd3: begin `RAM(3, 0) = v[7:0]; `RAM(3, 1) = v[15:8]; `RAM(3, 2) = v[23:16]; `RAM(3, 3) = v[31:24]; end
        endcase
    endfunction
    function int ram_get(input int a);
        case (a[14:13])
            2'd0: return {`RAM(0, 3), `RAM(0, 2), `RAM(0, 1), `RAM(0, 0)};
            2'd1: return {`RAM(1, 3), `RAM(1, 2), `RAM(1, 1), `RAM(1, 0)};
            2'd2: return {`RAM(2, 3), `RAM(2, 2), `RAM(2, 1), `RAM(2, 0)};
            2'd3: return {`RAM(3, 3), `RAM(3, 2), `RAM(3, 1), `RAM(3, 0)};
        endcase
    endfunction
    `undef RAM
endmodule
`default_nettype wire
