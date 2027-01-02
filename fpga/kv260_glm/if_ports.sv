// if_ports.sv: the ports of every new module of the KV260 test, and how they are joined. Part of the contract IF.md, section 5.
//
// Empty bodies: nothing here computes, and nothing here is built for the board. The owner of a module copies its header into rtl/ and fills it.
// Until a neighbour exists, lint against this file. if_check.py compares names, directions and widths with the tables of IF.md and lets Verilator
// elaborate if_top_n and if_top_f with the real circuits (m4_slice, hbf_rd_core, ctl_core) and with the masters of rtl/shell/ (xs_*).
// One clock. rst_n: after configuration. dp_rst_n: the data path, CTRL.RESET. Which register falls back with which reset: IF.md, section 4.
`default_nettype none
/* verilator lint_off UNDRIVEN */
/* verilator lint_off UNUSED */

// ---------------------------------------------------------------- both images (package S2)
module kv_mem #(
    parameter int NR = 1                            // users that read
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     stop,           // level: no new burst
    input  wire                     clear,          // takes err back, only while quiet
    input  wire  [31:0]             limit,
    output logic                    quiet,
    output logic [7:0]              err,            // sticky: {wr proto, rd proto, wr map, rd map, wr time, rd time, wr resp, rd resp}
    output logic                    ev_rburst,
    output logic                    ev_wburst,
    input  wire  [NR-1:0]           rc_valid,       // read command
    output logic [NR-1:0]           rc_ready,
    input  wire  [NR-1:0][31:4]     rc_off,
    input  wire  [NR-1:0][28:0]     rc_beats,
    output logic [NR-1:0]           rd_valid,
    input  wire  [NR-1:0]           rd_ready,
    output logic [127:0]            rd_data,        // the same wires for all users
    output logic                    rd_last,
    input  wire                     wc_valid,       // write command
    output logic                    wc_ready,
    input  wire  [31:4]             wc_off,
    input  wire  [28:0]             wc_beats,
    output logic                    wc_fin,
    input  wire                     wd_valid,
    output logic                    wd_ready,
    input  wire  [127:0]            wd_data,
    input  wire  [15:0]             wd_strb,
    input  wire                     tab_we,         // chunk table
    input  wire  [7:0]              tab_a,
    input  wire  [31:0]             tab_d,
    output logic [31:0]             tab_q,
    output logic                    m_arvalid,
    input  wire                     m_arready,
    output logic [39:0]             m_araddr,
    output logic [7:0]              m_arlen,
    input  wire                     m_rvalid,
    output logic                    m_rready,
    input  wire  [127:0]            m_rdata,
    input  wire  [1:0]              m_rresp,
    input  wire                     m_rlast,
    output logic                    m_awvalid,
    input  wire                     m_awready,
    output logic [39:0]             m_awaddr,
    output logic [7:0]              m_awlen,
    output logic                    m_wvalid,
    input  wire                     m_wready,
    output logic [127:0]            m_wdata,
    output logic [15:0]             m_wstrb,
    output logic                    m_wlast,
    input  wire                     m_bvalid,
    output logic                    m_bready,
    input  wire  [1:0]              m_bresp
);
    // What is inside, with S's modules as they are. Here for one user; for more, one grant per command in turn is all that is new.
    logic [31:21]   a_idx, b_idx;
    logic           a_ok, b_ok;
    logic [18:0]    a_base, b_base;
    logic           rq, wq;
    assign quiet = rq && wq;
    xs_chunks #(.CHUNK_LG(21), .ENT_LG(8), .PA_W(40)) u_chunks (.clk, .rst_n, .clear(1'b0), .we(tab_we), .wa(tab_a), .w_ok(tab_d[31]), .w_base(tab_d[18:0]),
        .a_idx, .a_ok, .a_base, .b_idx, .b_ok, .b_base);
    xs_rd #(.CHUNK_LG(21), .PA_W(40)) u_rd (.clk, .rst_n, .stop, .clear, .limit, .cmd_valid(rc_valid[0]), .cmd_ready(rc_ready[0]), .cmd_off(rc_off[0]), .cmd_beats(rc_beats[0]),
        .q_valid(rd_valid[0]), .q_ready(rd_ready[0]), .q_data(rd_data), .q_last(rd_last), .run(), .fin(), .quiet(rq),
        .e_resp(err[0]), .e_time(err[2]), .e_map(err[4]), .e_proto(err[6]), .burst(ev_rburst), .idx(a_idx), .map_ok(a_ok), .map_base(a_base),
        .m_arvalid, .m_arready, .m_araddr, .m_arlen, .m_rvalid, .m_rready, .m_rdata, .m_rresp, .m_rlast);
    xs_wr #(.CHUNK_LG(21), .PA_W(40)) u_wr (.clk, .rst_n, .stop, .clear, .limit, .cmd_valid(wc_valid), .cmd_ready(wc_ready), .cmd_off(wc_off), .cmd_beats(wc_beats),
        .d_valid(wd_valid), .d_ready(wd_ready), .d_data(wd_data), .d_strb(wd_strb), .run(), .fin(wc_fin), .quiet(wq),
        .e_resp(err[1]), .e_time(err[3]), .e_map(err[5]), .e_proto(err[7]), .burst(ev_wburst), .idx(b_idx), .map_ok(b_ok), .map_base(b_base),
        .m_awvalid, .m_awready, .m_awaddr, .m_awlen, .m_wvalid, .m_wready, .m_wdata, .m_wstrb, .m_wlast, .m_bvalid, .m_bready, .m_bresp);
endmodule

module kv_common #(
    parameter logic [31:0] ID     = 32'h0,
    parameter logic [15:0] BUILD  = 16'h0,
    parameter logic [31:0] SOURCE = 32'h0
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     reg_valid,      // register bus: from xs_axil (F) or xu_cpu (N)
    output logic                    reg_ready,
    input  wire                     reg_write,
    input  wire  [23:0]             reg_addr,
    input  wire  [31:0]             reg_wdata,
    input  wire  [3:0]              reg_strb,
    output logic [31:0]             reg_rdata,
    input  wire                     reg_late,       // `late` of xs_axil
    output logic                    blk_valid,      // addresses 0x100 to 0x1FF go on to f_regs or xu_regs; write, addr, wdata, strb are the same wires
    input  wire                     blk_ready,
    input  wire  [31:0]             blk_rdata,
    output logic                    tab_we,
    output logic [7:0]              tab_a,
    output logic [31:0]             tab_d,
    input  wire  [31:0]             tab_q,
    output logic                    halt,           // to `stop` of kv_mem and to xu_cpu: STOP, RESET or an error that stops
    output logic                    mem_clear,
    output logic [31:0]             mem_limit,
    input  wire                     mem_quiet,
    input  wire  [7:0]              mem_err,
    input  wire                     ev_rburst,
    input  wire                     ev_wburst,
    output logic                    dp_rst_n,
    input  wire                     dp_ready,       // circuits initialised
    input  wire                     dp_busy,
    input  wire                     dp_progress,    // one pulse per page, order or job that ends
    input  wire  [31:0]             dp_err,         // pulses, bit numbers of IF.md 4.4
    input  wire  [22:0]             dp_num,         // for ERR_INFO, in the cycle of dp_err
    output logic                    cnt_clr,
    output logic                    cpu_run,
    input  wire                     cpu_hang,
    input  wire                     cpu_sleep
);
endmodule

// ---------------------------------------------------------------- image N
module xu_regs (                                    // package N1
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     dp_rst_n,       // empties the queue of orders, nothing else
    input  wire                     cnt_clr,
    input  wire                     blk_valid,
    output logic                    blk_ready,
    input  wire                     reg_write,
    input  wire  [23:0]             reg_addr,
    input  wire  [31:0]             reg_wdata,
    input  wire  [3:0]              reg_strb,
    output logic [31:0]             blk_rdata,
    input  wire                     reg_src,        // 1: the Ibex asks
    output logic [31:4]             base_tok,
    output logic [31:4]             base_out,
    output logic [31:4]             base_plain,
    output logic [31:4]             base_crc,
    output logic [31:4]             base_prog,
    output logic [5:0]              exp_i,
    output logic [5:0]              exp_o,
    output logic [5:0]              exp_d,
    output logic                    limit,
    output logic                    od_valid,
    input  wire                     od_ready,
    output logic [31:0]             od_word,
    input  wire                     od_done,
    input  wire                     od_bad,
    input  wire                     ev_page,
    input  wire                     ev_crc,
    input  wire  [22:0]             ev_num,
    input  wire  [3:0]              ev_fatal,
    input  wire                     ev_sum,
    input  wire                     ev_tokcrc,
    input  wire  [2:0]              ev_gate,
    input  wire  [2:0]              ev_up,
    input  wire                     cpu_hang,
    output logic                    dp_busy,
    output logic                    dp_progress,
    output logic [31:0]             dp_err,
    output logic [22:0]             dp_num
);
endmodule

module xu_cpu #(                                    // package C
    parameter ROM_FILE = "rom.hex"
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     cpu_run,
    input  wire                     halt,
    input  wire                     s_valid,        // from xs_axil
    output logic                    s_ready,
    input  wire                     s_write,
    input  wire  [23:0]             s_addr,
    input  wire  [31:0]             s_wdata,
    input  wire  [3:0]              s_strb,
    output logic [31:0]             s_rdata,
    output logic                    reg_valid,      // to kv_common
    input  wire                     reg_ready,
    output logic                    reg_write,
    output logic [23:0]             reg_addr,
    output logic [31:0]             reg_wdata,
    output logic [3:0]              reg_strb,
    input  wire  [31:0]             reg_rdata,
    output logic                    reg_src,
    input  wire  [31:4]             base_prog,
    output logic                    rc_valid,       // memory port: PROG
    input  wire                     rc_ready,
    output logic [31:4]             rc_off,
    output logic [28:0]             rc_beats,
    input  wire                     rd_valid,
    output logic                    rd_ready,
    input  wire  [127:0]            rd_data,
    input  wire                     rd_last,
    input  wire                     uart_rx,
    output logic                    uart_tx,
    output logic                    cpu_hang,
    output logic                    cpu_sleep
);
    // What is inside: our controller with the sizes of IF.md, section 1. `core_rst_n`, the arbiter and the PROG window are C's.
    logic               core_rst_n, rom_re, c_valid, c_ready, c_write;
    logic [9:0]         rom_a;
    logic [31:0]        rom_q, c_wdata, c_rdata;
    logic [23:0]        c_addr;
    logic [3:0]         c_strb, ram_ce, ram_we;
    logic [3:0][3:0]    ram_be;
    logic [3:0][10:0]   ram_a;
    logic [3:0][31:0]   ram_d, ram_q;
    ctl_core #(.PKT(0), .NSTK(1), .RAM_LG(15), .BANK_LG(2), .UART_DIV(434)) u_ctl (.clk, .rst_n(core_rst_n), .strap(16'd3), .test_en(1'b0),
        .tck(1'b0), .tms(1'b0), .trst_n(1'b0), .tdi(1'b0), .tdo(), .tdo_oe(), .rom_re, .rom_a, .rom_q, .ram_ce, .ram_we, .ram_be, .ram_a, .ram_d, .ram_q,
        .pkm_we(), .pkm_wa(), .pkm_d(), .pkm_re(), .pkm_ra(), .pkm_q('0), .uart_rx, .uart_tx,
        .reg_valid(c_valid), .reg_ready(c_ready), .reg_write(c_write), .reg_addr(c_addr), .reg_wdata(c_wdata), .reg_strb(c_strb), .reg_rdata(c_rdata),
        .irq_i('0), .st_resetsb_n(), .st_resetbd_n(), .st_refclk_en(), .st_strap(), .st_chipid(), .st_ready('0), .st_cattrip('0), .st_temp('0),
        .si_valid(), .si_ready(1'b0), .si_d(), .so_valid(1'b0), .so_d('0), .hang(cpu_hang), .sleeping(cpu_sleep));
    ctl_mem #(.ROM_FILE(ROM_FILE), .PKT(0), .RAM_LG(15), .BANK_LG(2)) u_mem (.clk, .rom_re, .rom_a, .rom_q, .ram_ce, .ram_we, .ram_be, .ram_a, .ram_d, .ram_q,
        .pkm_we(1'b0), .pkm_wa('0), .pkm_d('0), .pkm_re(1'b0), .pkm_ra('0), .pkm_q());
endmodule

module xu_pages (                                   // package N1
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [31:4]             base_plain,
    input  wire  [31:4]             base_crc,
    input  wire  [3:0]              ar_valid,       // the four lanes of m4_slice
    output logic [3:0]              ar_ready,
    input  wire  [3:0][13:0]        ar_id,
    input  wire  [3:0][35:0]        ar_addr,
    input  wire  [3:0][7:0]         ar_len,
    input  wire  [3:0][8:0]         ar_user,
    output logic [3:0]              r_valid,
    input  wire  [3:0]              r_ready,
    output logic [3:0][13:0]        r_id,
    output logic [3:0][511:0]       r_data,
    output logic [3:0][8:0]         r_user,
    output logic                    rc_valid,
    input  wire                     rc_ready,
    output logic [31:4]             rc_off,
    output logic [28:0]             rc_beats,
    input  wire                     rd_valid,
    output logic                    rd_ready,
    input  wire  [127:0]            rd_data,
    input  wire                     rd_last,
    output logic                    ev_page,
    output logic                    ev_crc,
    output logic [22:0]             ev_num
);
endmodule

module xu_seq (                                     // package N1
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     od_valid,
    output logic                    od_ready,
    input  wire  [31:0]             od_word,
    output logic                    od_done,
    output logic                    od_bad,
    output logic                    pt_valid,
    input  wire                     pt_ready,
    output logic                    pt_kind,
    output logic [1:0]              pt_layer,
    output logic [21:0]             pt_page,
    input  wire  [4:0]              pt_slot,
    output logic                    tk_valid,
    input  wire                     tk_ready,
    output logic [4:0]              tk_slot,
    output logic [7:0]              tk_tag,
    output logic [6:0]              tk_tok,
    output logic [8:0]              tk_x,
    output logic                    tk_last,
    output logic                    lx_valid,
    input  wire                     lx_ready,
    output logic [5:0]              lx_tok,
    input  wire                     lx_done,
    input  wire  [7:0][7:0]         place,
    input  wire                     gp_valid,
    input  wire  [7:0]              gp_tag,
    output logic                    sm_valid,
    input  wire                     sm_ready,
    output logic [5:0]              sm_tok,
    input  wire                     sm_done
);
endmodule

module xu_tail (                                    // package N2
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [5:0]              exp_i,
    input  wire  [5:0]              exp_o,
    input  wire  [5:0]              exp_d,
    input  wire                     limit,
    input  wire  [31:4]             base_tok,
    input  wire  [31:4]             base_out,
    output logic [1:0]              y_room,
    input  wire                     yg_valid,
    input  wire                     y_valid,
    input  wire  [8:0]              y_tag,
    input  wire  [5:0]              y_grp,
    input  wire  [3:0][7:0][57:0]   y_data,
    output logic [3:0]              x_we,
    output logic [3:0][0:0]         x_row,
    output logic [3:0][6:0]         x_addr,
    output logic [3:0][71:0]        x_data,
    input  wire                     lx_valid,
    output logic                    lx_ready,
    input  wire  [5:0]              lx_tok,
    output logic                    lx_done,
    output logic [7:0][7:0]         place,
    output logic                    gp_valid,
    output logic [7:0]              gp_tag,
    input  wire                     sm_valid,
    output logic                    sm_ready,
    input  wire  [5:0]              sm_tok,
    output logic                    sm_done,
    output logic                    rc_valid,       // LOADX
    input  wire                     rc_ready,
    output logic [31:4]             rc_off,
    output logic [28:0]             rc_beats,
    input  wire                     rd_valid,
    output logic                    rd_ready,
    input  wire  [127:0]            rd_data,
    input  wire                     rd_last,
    output logic                    wc_valid,       // SUM
    input  wire                     wc_ready,
    output logic [31:4]             wc_off,
    output logic [28:0]             wc_beats,
    input  wire                     wc_fin,
    output logic                    wd_valid,
    input  wire                     wd_ready,
    output logic [127:0]            wd_data,
    output logic [15:0]             wd_strb,
    output logic [2:0]              ev_gate,
    output logic [2:0]              ev_up,
    output logic                    ev_tokcrc
);
endmodule

// ---------------------------------------------------------------- image F (package F)
module f_regs (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     dp_rst_n,       // empties the queue of jobs, nothing else
    input  wire                     cnt_clr,
    input  wire                     blk_valid,
    output logic                    blk_ready,
    input  wire                     reg_write,
    input  wire  [23:0]             reg_addr,
    input  wire  [31:0]             reg_wdata,
    input  wire  [3:0]              reg_strb,
    output logic [31:0]             blk_rdata,
    output logic                    core_rst_n,     // hbf_rd_core and nand_ssd: low while dp_rst_n is, and 16 cycles between two jobs
    input  wire                     core_idle,
    output logic                    jb_start,       // one pulse; the five values stay until the next one
    output logic [22:0]             jb_page,
    output logic [15:0]             jb_count,
    output logic [31:4]             jb_raw,
    output logic [31:4]             jb_out,
    output logic [31:2]             jb_crc,
    input  wire                     jb_done,
    input  wire  [15:0]             jb_lost,        // lost pages of this job, in the cycle of jb_done
    input  wire                     ev_ask,
    input  wire                     ev_good,
    input  wire                     ev_lost,
    input  wire  [22:0]             ev_num,
    input  wire                     ev_sense,
    input  wire                     ev_range,
    input  wire                     ev_misuse,
    input  wire  [1:0]              pe_valid,
    input  wire  [1:0][2:0]         pe_ncorr,
    input  wire  [1:0]              pe_uecc,
    input  wire  [1:0]              pe_erased,
    output logic                    dp_ready,
    output logic                    dp_busy,
    output logic                    dp_progress,
    output logic [31:0]             dp_err,
    output logic [22:0]             dp_num
);
endmodule

module nand_ssd (
    input  wire                     clk,
    input  wire                     rst_n,          // core_rst_n
    input  wire  [22:0]             jb_page,
    input  wire  [15:0]             jb_count,
    input  wire  [31:4]             jb_raw,
    input  wire  [1:0]              nc_valid,
    output logic [1:0]              nc_ready,
    input  wire  [1:0][2:0]         nc_op,
    input  wire  [1:0][3:0]         nc_plane,
    input  wire  [1:0][18:0]        nc_row,
    output logic [15:0]             np_data,
    output logic [15:0]             np_idle,
    input  wire  [1:0]              nd_valid,
    input  wire  [1:0][3:0]         nd_plane,
    input  wire  [1:0][4:0]         nd_beat,
    input  wire  [1:0]              nd_free,
    output logic [1:0]              nq_valid,
    output logic [1:0][1151:0]      nq_data,
    output logic                    rc_valid,
    input  wire                     rc_ready,
    output logic [31:4]             rc_off,
    output logic [28:0]             rc_beats,
    input  wire                     rd_valid,
    output logic                    rd_ready,
    input  wire  [127:0]            rd_data,
    input  wire                     rd_last,
    output logic                    ev_sense,
    output logic                    ev_range,
    output logic                    ev_misuse
);
endmodule

module page_sink (
    input  wire                     clk,
    input  wire                     rst_n,          // dp_rst_n
    input  wire                     jb_start,
    input  wire  [22:0]             jb_page,
    input  wire  [15:0]             jb_count,
    input  wire  [31:4]             jb_out,
    input  wire  [31:2]             jb_crc,
    output logic                    jb_done,
    output logic [15:0]             jb_lost,
    output logic [3:0]              ar_valid,
    input  wire  [3:0]              ar_ready,
    output logic [3:0][13:0]        ar_id,
    output logic [3:0][35:0]        ar_addr,
    output logic [3:0][7:0]         ar_len,
    output logic [3:0][8:0]         ar_user,
    input  wire  [3:0]              r_valid,
    output logic [3:0]              r_ready,
    input  wire  [3:0][13:0]        r_id,
    input  wire  [3:0][511:0]       r_data,
    input  wire  [3:0]              r_last,
    input  wire  [3:0][8:0]         r_user,
    output logic                    wc_valid,
    input  wire                     wc_ready,
    output logic [31:4]             wc_off,
    output logic [28:0]             wc_beats,
    input  wire                     wc_fin,
    output logic                    wd_valid,
    input  wire                     wd_ready,
    output logic [127:0]            wd_data,
    output logic [15:0]             wd_strb,
    output logic                    ev_ask,
    output logic                    ev_good,
    output logic                    ev_lost,
    output logic [22:0]             ev_num
);
endmodule

// ---------------------------------------------------------------- how they are joined. AXI pins as in rtl/shell/xs_copy_top.v, here without the constant ones
module if_top_n (
    input  wire         clk, rst_n, uart_rx,
    output logic        uart_tx,
    input  wire         s_awvalid, s_wvalid, s_bready, s_arvalid, s_rready,
    output logic        s_awready, s_wready, s_bvalid, s_arready, s_rvalid,
    input  wire  [15:0] s_awaddr, s_araddr,
    input  wire  [31:0] s_wdata,
    input  wire  [3:0]  s_wstrb,
    output logic [1:0]  s_bresp, s_rresp,
    output logic [31:0] s_rdata,
    output logic        m_arvalid, m_rready, m_awvalid, m_wvalid, m_wlast, m_bready,
    input  wire         m_arready, m_rvalid, m_rlast, m_awready, m_wready, m_bvalid,
    output logic [39:0] m_araddr, m_awaddr,
    output logic [7:0]  m_arlen, m_awlen,
    input  wire  [127:0] m_rdata,
    output logic [127:0] m_wdata,
    output logic [15:0] m_wstrb,
    input  wire  [1:0]  m_rresp, m_bresp
);
    logic               reg_valid, reg_ready, reg_write, reg_late, reg_src, blk_valid, blk_ready, a_valid, a_ready, a_write;
    logic [23:0]        reg_addr, a_addr;
    logic [31:0]        reg_wdata, reg_rdata, blk_rdata, a_wdata, a_rdata;
    logic [3:0]         reg_strb, a_strb;
    logic               halt, quiet, mem_clear, ev_rburst, ev_wburst, tab_we, dp_rst_n, dp_ready, dp_busy, dp_progress, cnt_clr, cpu_run, cpu_hang, cpu_sleep;
    logic [7:0]         mem_err, tab_a;
    logic [31:0]        mem_limit, tab_d, tab_q, dp_err;
    logic [22:0]        dp_num, ev_num;
    logic [2:0]         rc_valid, rc_ready, rd_valid, rd_ready;         // 0 xu_pages, 1 xu_tail, 2 xu_cpu
    logic [2:0][31:4]   rc_off;
    logic [2:0][28:0]   rc_beats;
    logic [127:0]       rd_data, wd_data;
    logic               rd_last, wc_valid, wc_ready, wc_fin, wd_valid, wd_ready;
    logic [31:4]        wc_off, base_tok, base_out, base_plain, base_crc, base_prog;
    logic [28:0]        wc_beats;
    logic [15:0]        wd_strb;
    logic [5:0]         exp_i, exp_o, exp_d, lx_tok, sm_tok;
    logic               limit, od_valid, od_ready, od_done, od_bad, ev_page, ev_crc, ev_tokcrc;
    logic [31:0]        od_word;
    logic [2:0]         ev_gate, ev_up;
    logic [3:0]         ev_fatal;
    logic               pt_valid, pt_ready, pt_kind, tk_valid, tk_ready, tk_last, lx_valid, lx_ready, lx_done, gp_valid, sm_valid, sm_ready, sm_done;
    logic [1:0]         pt_layer, y_room, yg_valid, y_valid;
    logic [21:0]        pt_page;
    logic [4:0]         pt_slot, tk_slot;
    logic [7:0]         tk_tag, gp_tag;
    logic [6:0]         tk_tok;
    logic [8:0]         tk_x;
    logic [7:0][7:0]    place;
    logic [3:0]         x_we, ar_valid, ar_ready, r_valid, r_ready;
    logic [3:0][0:0]    x_row;
    logic [3:0][6:0]    x_addr;
    logic [3:0][71:0]   x_data;
    logic [3:0][13:0]   ar_id, r_id;
    logic [3:0][35:0]   ar_addr;
    logic [3:0][7:0]    ar_len;
    logic [3:0][8:0]    ar_user, r_user;
    logic [3:0][511:0]  r_data;
    logic [1:0][8:0]    y_tag;
    logic [1:0][5:0]    y_grp;
    logic [1:0][3:0][7:0][57:0] y_data;
    logic [2:0]         up;                                             // READY: 8 cycles after the release

    xs_axil u_axil (.clk, .rst_n, .s_awvalid, .s_awready, .s_awaddr, .s_wvalid, .s_wready, .s_wdata, .s_wstrb, .s_bvalid, .s_bready, .s_bresp, .s_arvalid, .s_arready, .s_araddr,
        .s_rvalid, .s_rready, .s_rdata, .s_rresp, .reg_valid(a_valid), .reg_ready(a_ready), .reg_write(a_write), .reg_addr(a_addr), .reg_wdata(a_wdata), .reg_strb(a_strb),
        .reg_rdata(a_rdata), .late(reg_late));
    xu_cpu u_cpu (.clk, .rst_n, .cpu_run, .halt, .s_valid(a_valid), .s_ready(a_ready), .s_write(a_write), .s_addr(a_addr), .s_wdata(a_wdata), .s_strb(a_strb), .s_rdata(a_rdata),
        .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata, .reg_src, .base_prog, .rc_valid(rc_valid[2]), .rc_ready(rc_ready[2]), .rc_off(rc_off[2]),
        .rc_beats(rc_beats[2]), .rd_valid(rd_valid[2]), .rd_ready(rd_ready[2]), .rd_data, .rd_last, .uart_rx, .uart_tx, .cpu_hang, .cpu_sleep);
    kv_common #(.ID(32'h4B564E31)) u_common (.clk, .rst_n, .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata, .reg_late, .blk_valid, .blk_ready, .blk_rdata,
        .tab_we, .tab_a, .tab_d, .tab_q, .halt, .mem_clear, .mem_limit, .mem_quiet(quiet), .mem_err, .ev_rburst, .ev_wburst, .dp_rst_n, .dp_ready, .dp_busy, .dp_progress, .dp_err, .dp_num,
        .cnt_clr, .cpu_run, .cpu_hang, .cpu_sleep);
    kv_mem #(.NR(3)) u_mem (.clk, .rst_n, .stop(halt), .clear(mem_clear), .limit(mem_limit), .quiet, .err(mem_err), .ev_rburst, .ev_wburst, .rc_valid, .rc_ready, .rc_off, .rc_beats,
        .rd_valid, .rd_ready, .rd_data, .rd_last, .wc_valid, .wc_ready, .wc_off, .wc_beats, .wc_fin, .wd_valid, .wd_ready, .wd_data, .wd_strb, .tab_we, .tab_a, .tab_d, .tab_q,
        .m_arvalid, .m_arready, .m_araddr, .m_arlen, .m_rvalid, .m_rready, .m_rdata, .m_rresp, .m_rlast, .m_awvalid, .m_awready, .m_awaddr, .m_awlen, .m_wvalid, .m_wready, .m_wdata,
        .m_wstrb, .m_wlast, .m_bvalid, .m_bready, .m_bresp);
    xu_regs u_regs (.clk, .rst_n, .dp_rst_n, .cnt_clr, .blk_valid, .blk_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .blk_rdata, .reg_src, .base_tok, .base_out, .base_plain,
        .base_crc, .base_prog, .exp_i, .exp_o, .exp_d, .limit, .od_valid, .od_ready, .od_word, .od_done, .od_bad, .ev_page, .ev_crc, .ev_num, .ev_fatal, .ev_sum(sm_done), .ev_tokcrc,
        .ev_gate, .ev_up, .cpu_hang, .dp_busy, .dp_progress, .dp_err, .dp_num);
    always_ff @(posedge clk or negedge dp_rst_n)
        if (!dp_rst_n) {dp_ready, up} <= '0;
        else if (!dp_ready) {dp_ready, up} <= {dp_ready, up} + 1'b1;
    xu_pages u_pages (.clk, .rst_n(dp_rst_n), .base_plain, .base_crc, .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .rc_valid(rc_valid[0]), .rc_ready(rc_ready[0]), .rc_off(rc_off[0]), .rc_beats(rc_beats[0]), .rd_valid(rd_valid[0]), .rd_ready(rd_ready[0]), .rd_data, .rd_last,
        .ev_page, .ev_crc, .ev_num);
    xu_seq u_seq (.clk, .rst_n(dp_rst_n), .od_valid, .od_ready, .od_word, .od_done, .od_bad, .pt_valid, .pt_ready, .pt_kind, .pt_layer, .pt_page, .pt_slot, .tk_valid, .tk_ready,
        .tk_slot, .tk_tag, .tk_tok, .tk_x, .tk_last, .lx_valid, .lx_ready, .lx_tok, .lx_done, .place, .gp_valid, .gp_tag, .sm_valid, .sm_ready, .sm_tok, .sm_done);
    xu_tail u_tail (.clk, .rst_n(dp_rst_n), .exp_i, .exp_o, .exp_d, .limit, .base_tok, .base_out, .y_room, .yg_valid(yg_valid[0]), .y_valid(y_valid[0]), .y_tag(y_tag[0]),
        .y_grp(y_grp[0]), .y_data(y_data[0]), .x_we, .x_row, .x_addr, .x_data, .lx_valid, .lx_ready, .lx_tok, .lx_done, .place, .gp_valid, .gp_tag, .sm_valid, .sm_ready, .sm_tok, .sm_done,
        .rc_valid(rc_valid[1]), .rc_ready(rc_ready[1]), .rc_off(rc_off[1]), .rc_beats(rc_beats[1]), .rd_valid(rd_valid[1]), .rd_ready(rd_ready[1]), .rd_data, .rd_last,
        .wc_valid, .wc_ready, .wc_off, .wc_beats, .wc_fin, .wd_valid, .wd_ready, .wd_data, .wd_strb, .ev_gate, .ev_up, .ev_tokcrc);
    m4_slice #(.TILES(1), .ROWS(1), .BANK_LG(2), .SLOT_LG(2), .XA_W(9), .PART_LG(5), .HA_W(13), .FIFO_LG(5), .TAG_W(8)) u_slice (.clk, .rst_n(dp_rst_n),
        .cfg_stage(1'b0), .cfg_ring(14'h2000), .cfg_s32(1'b0), .cfg_grps({6'd8, 6'd8}), .cfg_units({7'd16, 7'd32}), .cfg_pad('0), .cfg_pages({16'd18, 16'd36}),
        .pt_valid, .pt_ready, .pt_kind, .pt_layer, .pt_page, .pt_slot, .tk_valid, .tk_ready, .tk_slot, .tk_tag, .tk_tok, .tk_x, .tk_last, .nx_valid(), .nx_slot(),
        .rj_valid(1'b0), .rj_ready(), .rj_tag('0), .rj_kind('0), .rj_layer('0), .rj_addr('0), .rj_tok('0), .rj_x('0), .x_we, .x_row, .x_addr, .x_data,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .hw_valid(), .hw_ready(1'b1), .hw_addr(), .hw_data(), .hr_valid(), .hr_ready(1'b1), .hr_addr(), .hd_valid(1'b0), .hd_data('0),
        .y_room, .yg_valid, .yg_tok(), .y_valid, .y_tag, .y_grp, .y_row(), .y_data, .ev_fatal, .ev_refresh(), .ev_part(), .ev_tile());
endmodule

module if_top_f (
    input  wire         clk, rst_n,
    input  wire         s_awvalid, s_wvalid, s_bready, s_arvalid, s_rready,
    output logic        s_awready, s_wready, s_bvalid, s_arready, s_rvalid,
    input  wire  [15:0] s_awaddr, s_araddr,
    input  wire  [31:0] s_wdata,
    input  wire  [3:0]  s_wstrb,
    output logic [1:0]  s_bresp, s_rresp,
    output logic [31:0] s_rdata,
    output logic        m_arvalid, m_rready, m_awvalid, m_wvalid, m_wlast, m_bready,
    input  wire         m_arready, m_rvalid, m_rlast, m_awready, m_wready, m_bvalid,
    output logic [39:0] m_araddr, m_awaddr,
    output logic [7:0]  m_arlen, m_awlen,
    input  wire  [127:0] m_rdata,
    output logic [127:0] m_wdata,
    output logic [15:0] m_wstrb,
    input  wire  [1:0]  m_rresp, m_bresp
);
    logic               reg_valid, reg_ready, reg_write, reg_late, blk_valid, blk_ready;
    logic [23:0]        reg_addr;
    logic [31:0]        reg_wdata, reg_rdata, blk_rdata;
    logic [3:0]         reg_strb;
    logic               halt, quiet, mem_clear, ev_rburst, ev_wburst, tab_we, dp_rst_n, dp_ready, dp_busy, dp_progress, cnt_clr;
    logic [7:0]         mem_err, tab_a;
    logic [31:0]        mem_limit, tab_d, tab_q, dp_err;
    logic [22:0]        dp_num, ev_num, jb_page;
    logic               rc_valid, rc_ready, rd_valid, rd_ready, rd_last, wc_valid, wc_ready, wc_fin, wd_valid, wd_ready;
    logic [31:4]        rc_off, wc_off, jb_raw, jb_out;
    logic [28:0]        rc_beats, wc_beats;
    logic [127:0]       rd_data, wd_data;
    logic [15:0]        wd_strb, jb_count, jb_lost, np_data, np_idle;
    logic [31:2]        jb_crc;
    logic               core_rst_n, core_idle, jb_start, jb_done, ev_ask, ev_good, ev_lost, ev_sense, ev_range, ev_misuse;
    logic [3:0]         ar_valid, ar_ready, r_valid, r_ready, r_last;
    logic [3:0][13:0]   ar_id, r_id;
    logic [3:0][35:0]   ar_addr;
    logic [3:0][7:0]    ar_len;
    logic [3:0][8:0]    ar_user, r_user;
    logic [3:0][511:0]  r_data;
    logic [1:0]         pe_valid, pe_uecc, pe_erased, nc_valid, nc_ready, nd_valid, nd_free, nq_valid;
    logic [1:0][2:0]    pe_ncorr, nc_op;
    logic [1:0][3:0]    nc_plane, nd_plane;
    logic [1:0][18:0]   nc_row;
    logic [1:0][4:0]    nd_beat;
    logic [1:0][1151:0] nq_data;

    xs_axil u_axil (.clk, .rst_n, .s_awvalid, .s_awready, .s_awaddr, .s_wvalid, .s_wready, .s_wdata, .s_wstrb, .s_bvalid, .s_bready, .s_bresp, .s_arvalid, .s_arready, .s_araddr,
        .s_rvalid, .s_rready, .s_rdata, .s_rresp, .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata, .late(reg_late));
    kv_common #(.ID(32'h4B564631)) u_common (.clk, .rst_n, .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata, .reg_late, .blk_valid, .blk_ready, .blk_rdata,
        .tab_we, .tab_a, .tab_d, .tab_q, .halt, .mem_clear, .mem_limit, .mem_quiet(quiet), .mem_err, .ev_rburst, .ev_wburst, .dp_rst_n, .dp_ready, .dp_busy, .dp_progress, .dp_err, .dp_num,
        .cnt_clr, .cpu_run(), .cpu_hang(1'b0), .cpu_sleep(1'b0));
    kv_mem #(.NR(1)) u_mem (.clk, .rst_n, .stop(halt), .clear(mem_clear), .limit(mem_limit), .quiet, .err(mem_err), .ev_rburst, .ev_wburst, .rc_valid, .rc_ready, .rc_off, .rc_beats,
        .rd_valid, .rd_ready, .rd_data, .rd_last, .wc_valid, .wc_ready, .wc_off, .wc_beats, .wc_fin, .wd_valid, .wd_ready, .wd_data, .wd_strb, .tab_we, .tab_a, .tab_d, .tab_q,
        .m_arvalid, .m_arready, .m_araddr, .m_arlen, .m_rvalid, .m_rready, .m_rdata, .m_rresp, .m_rlast, .m_awvalid, .m_awready, .m_awaddr, .m_awlen, .m_wvalid, .m_wready, .m_wdata,
        .m_wstrb, .m_wlast, .m_bvalid, .m_bready, .m_bresp);
    f_regs u_regs (.clk, .rst_n, .dp_rst_n, .cnt_clr, .blk_valid, .blk_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .blk_rdata, .core_rst_n, .core_idle, .jb_start, .jb_page,
        .jb_count, .jb_raw, .jb_out, .jb_crc, .jb_done, .jb_lost, .ev_ask, .ev_good, .ev_lost, .ev_num, .ev_sense, .ev_range, .ev_misuse, .pe_valid, .pe_ncorr, .pe_uecc, .pe_erased,
        .dp_ready, .dp_busy, .dp_progress, .dp_err, .dp_num);
    nand_ssd u_nand (.clk, .rst_n(core_rst_n), .jb_page, .jb_count, .jb_raw, .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .np_data, .np_idle, .nd_valid, .nd_plane, .nd_beat, .nd_free,
        .nq_valid, .nq_data, .rc_valid, .rc_ready, .rc_off, .rc_beats, .rd_valid, .rd_ready, .rd_data, .rd_last, .ev_sense, .ev_range, .ev_misuse);
    page_sink u_sink (.clk, .rst_n(dp_rst_n), .jb_start, .jb_page, .jb_count, .jb_out, .jb_crc, .jb_done, .jb_lost, .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid, .r_ready, .r_id, .r_data, .r_last, .r_user, .wc_valid, .wc_ready, .wc_off, .wc_beats, .wc_fin, .wd_valid, .wd_ready, .wd_data, .wd_strb, .ev_ask, .ev_good, .ev_lost, .ev_num);
    hbf_rd_core #(.PL_LG(4), .BLK_LG(10), .DEC_GAP(96), .FPGA(1)) u_core (.clk, .rst_n(core_rst_n),
        .cfg_retry_host(1'b1), .cfg_max_lvl(3'd0), .cfg_cecc_thr(3'd7), .cfg_batch_wait(16'd0), .cfg_thr_gap(16'd0), .thr_severe(1'b0), .idle(core_idle),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_resp(), .r_last, .r_user,
        .lk_valid(), .lk_block(), .lk_retired(1'b0), .lk_over(1'b0), .lk_blank(1'b0), .ue_valid(), .ue_page(), .ue_retire(2'd0),
        .pe_valid, .pe_page(), .pe_lvl(), .pe_ncorr, .pe_uecc, .pe_erased, .pw_page(), .pw_tag(), .pw_hit(1'b0), .pw_part(1'b0),
        .fw_valid(1'b0), .fw_ready(), .fw_tag('0), .fw_pair('0), .fw_there('0), .fw_data('0), .inv_valid(1'b0), .inv_page('0), .inv_block(1'b0), .wr_busy('0), .rd_pend(), .rd_lat(),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl(), .np_data, .np_idle, .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .bq_own(1'b0), .bq_sel('0), .bq_data());
endmodule
`default_nettype wire
