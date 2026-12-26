// ctl_core: the controller, the same for both dies. An open RISC-V core (Ibex, RV32IMC with bit instructions) with debug module, boot ROM and RAM (both
// outside), timer, UART, watchdog, the pins of the base dies, interrupt lines, the register bus towards other circuits and, with PKT = 1, the packet
// interface to the second plane of the mesh. Address map and every register: docs/design/ctl.md.
//
//   core, data  ---+--> RAM banks, ROM, debug memory      address straight from the core, data one cycle later
//   debugger ------+--> request register --> timer, system, UART, pkt_if, register bus: the answer comes in the cycle after the request or later
//   core, fetch ------> RAM banks, ROM, debug memory      waits if the data side wants the same one
//
// Every access ends: a hole of the map with a bus error, a silent circuit outside after REG_LIMIT cycles with a bus error, too.
// The data path of the chip never waits for this block. When the program hangs, `hang` says so.
`default_nettype none
module ctl_core #(
    parameter bit PKT        = 1'b1,            // 1: with pkt_if (compute die), 0: without (base die)
    parameter int NSTK       = 2,               // base dies whose pins hang here, 1 to 4
    parameter int RAM_LG     = 17,              // bytes of RAM
    parameter int BANK_LG    = 2,               // in 2**BANK_LG banks, each with one port
    parameter int UART_DIV   = 4340,            // cycles per bit after a reset: 115,200 baud at 500 MHz
    parameter int WD_START   = 1 << 26,         // cycles that the watchdog allows after a reset (0.13 s), 0: off
    parameter int REG_LIMIT  = 4096,            // cycles until a silent register bus counts as an error
    parameter int SEND_LIMIT = 1 << 20,         // pkt_if: cycles that a packet may wait for places
    parameter int READ_LIMIT = 1 << 16,         // pkt_if: cycles that a read may wait for its answer
    parameter int XN         = 10,              // pkt_if: shape of the mesh, see there
    parameter int YN         = 13,
    parameter logic [9:0]  ATT_X = 10'h1FE,
    parameter logic [16:0] ATT_Y = 17'h0_0F1E,
    parameter logic [9:0]  VEC_X = 10'h1FE,
    parameter logic [16:0] VEC_Y = 17'h0_0040,
    parameter logic [16:0] ENG_Y = 17'h0_0110,
    parameter int MY_Y       = 6,
    parameter int NEAR0      = 5,
    parameter int FAR0       = 0,
    parameter int NEAR1      = 7,
    parameter int FAR1       = 12,
    parameter int PORT_LG    = 4,
    localparam int NB        = 1 << BANK_LG,
    localparam int BA_W      = RAM_LG - BANK_LG - 2
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [15:0]             strap,              // [3:0] way to start, [4] number of the die, the rest free for the program; constant
    input  wire                     test_en,            // clocks run without gates

    // JTAG, 1149.1, own clock; tie trst_n to 0 if unused
    input  wire                     tck,
    input  wire                     tms,
    input  wire                     trst_n,
    input  wire                     tdi,
    output logic                    tdo,
    output logic                    tdo_oe,

    // memories, data one cycle after the address
    output logic                    rom_re,             // 1,024 x 32
    output logic [9:0]              rom_a,
    input  wire  [31:0]             rom_q,
    output logic [NB-1:0]           ram_ce,             // one port per bank
    output logic [NB-1:0]           ram_we,
    output logic [NB-1:0][3:0]      ram_be,
    output logic [NB-1:0][BA_W-1:0] ram_a,
    output logic [NB-1:0][31:0]     ram_d,
    input  wire  [NB-1:0][31:0]     ram_q,
    output logic                    pkm_we,             // 128 x 605, one write and one read port: packets received; only with PKT = 1
    output logic [6:0]              pkm_wa,
    output logic [604:0]            pkm_d,
    output logic                    pkm_re,
    output logic [6:0]              pkm_ra,
    input  wire  [604:0]            pkm_q,

    input  wire                     uart_rx,
    output logic                    uart_tx,

    // register bus towards circuits outside: held until ready, reg_rdata counts in the cycle of ready
    output logic                    reg_valid,
    input  wire                     reg_ready,
    output logic                    reg_write,
    output logic [23:0]             reg_addr,
    output logic [31:0]             reg_wdata,
    output logic [3:0]              reg_strb,
    input  wire  [31:0]             reg_rdata,

    input  wire  [14:0]             irq_i,              // level, any clock; lines 0 to 14 of the core, joined with the ones made here

    // pins of the base dies
    output logic [NSTK-1:0]         st_resetsb_n,
    output logic [NSTK-1:0]         st_resetbd_n,
    output logic [NSTK-1:0]         st_refclk_en,
    output logic [NSTK-1:0][3:0]    st_strap,
    output logic [NSTK-1:0][2:0]    st_chipid,
    input  wire  [NSTK-1:0]         st_ready,
    input  wire  [NSTK-1:0]         st_cattrip,
    input  wire  [NSTK-1:0][1:0]    st_temp,

    // socket to the second plane: d = {header 58, extra 64, data 512}; tied off with PKT = 0
    output logic                    si_valid,
    input  wire                     si_ready,
    output logic [633:0]            si_d,
    input  wire                     so_valid,           // always taken
    input  wire  [633:0]            so_d,

    output logic                    hang,               // nobody feeds the watchdog any more, or a fault handler met a fault itself
    output logic                    sleeping
);
`ifndef SYNTHESIS
    logic armed;                                    // assertions count from the first reset on, not on the random values before it
    /* verilator lint_off SYNCASYNCNET */
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    /* verilator lint_on SYNCASYNCNET */
`endif
    // ------------------------------------------------------------ resets
    // A restart by the program or by the debugger takes the core only: the pins of the base dies, places and counters stay as they are.
    logic       core_rst_n, core_run, ndmreset, nd_was, restart;
    logic [1:0] rs_cnt;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            core_run <= 1'b0;
            nd_was   <= 1'b0;
            rs_cnt   <= '1;
        end else begin
            nd_was   <= ndmreset;
            rs_cnt   <= ndmreset || restart ? '1 : rs_cnt == '0 ? '0 : rs_cnt - 1'b1;
            core_run <= rs_cnt == '0 && !ndmreset && !restart;
        end
`ifdef SYNTHESIS
    assign core_rst_n = core_run;
`else
    // Simulation: the clock of the core stands while nothing runs, so only a falling edge resets it. A run that begins with the reset low has none.
    logic first;
    initial first = 1'b1;
    always @(posedge clk) first <= 1'b0;
    assign core_rst_n = core_run || first;
`endif

    // ------------------------------------------------------------ core
    logic        i_req, i_gnt, i_rvalid, i_err;
    logic [31:0] i_addr, i_rdata;
    logic        d_req, d_gnt, d_rvalid, d_we;
    logic [3:0]  d_be;
    logic [31:0] d_addr, d_wdata;
    logic        irq_timer, irq_soft, irq_uart, nmi, dbg_req, double_fault, asleep;
    logic [14:0] irq;
    logic        q_err;
    logic [31:0] q_rdata;
    // Fitted to the clock by its parameters only (docs/design/ctl.md, chapter 1). Nobody may turn one of these two back alone: with the branch adder away and the write-back
    // stage there, this version of Ibex sends a taken branch behind an open load or store to a wrong address (ibex_id_stage.sv, branch_set_raw_q).
    localparam bit BRANCH_ADDER = 1'b0, WRITE_BACK = 1'b0;
    if (!BRANCH_ADDER && WRITE_BACK) begin : pair_that_fails
        $error("BranchTargetALU = 0 with WritebackStage = 1: Ibex jumps to wrong addresses, see docs/design/ctl.md, chapter 1");
    end
    ibex_top #(
        .BaseIsa(ibex_pkg::BaseIsaRV32I), .RV32E(1'b0), .RV32M(ibex_pkg::RV32MFast), .RV32B(ibex_pkg::RV32BBalanced), .RV32ZC(ibex_pkg::RV32ZcaZcbZcmp),
        .RegFile(ibex_pkg::RegFileFF), .BranchTargetALU(BRANCH_ADDER), .WritebackStage(WRITE_BACK), .ICache(1'b0), .ICacheECC(1'b0), .ICacheScramble(1'b0),
        .BranchPredictor(1'b0), .DbgTriggerEn(1'b1), .DbgHwBreakNum(1), .SecureIbex(1'b0), .PMPEnable(1'b0), .MHPMCounterNum(0),
        .DmBaseAddr(32'h0), .DmAddrMask(32'hFFF), .DmHaltAddr(32'(dm::HaltAddress)), .DmExceptionAddr(32'(dm::ExceptionAddress))
    ) u_core (
        .clk_i(clk), .rst_ni(core_rst_n), .test_en_i(test_en), .scan_rst_ni(1'b1),
        .ram_cfg_icache_tag_i('0), .ram_cfg_icache_tag_o(), .ram_cfg_icache_data_i('0), .ram_cfg_icache_data_o(),
        .cheriot_enable_i(ibex_pkg::IbexMuBiOff), .cheriot_enable_shadow_i(ibex_pkg::IbexMuBiOff), .cheriot_enable_cmp_i(ibex_pkg::IbexMuBiOff),
        .hart_id_i(32'(strap[4])), .boot_addr_i(32'h0200_0000), .trvk_heap_base_addr_i('0),
        .instr_req_o(i_req), .instr_gnt_i(i_gnt), .instr_rvalid_i(i_rvalid), .instr_addr_o(i_addr), .instr_rdata_i(i_rdata), .instr_rdata_intg_i('0), .instr_err_i(i_err),
        .data_req_o(d_req), .data_gnt_i(d_gnt), .data_rvalid_i(d_rvalid), .data_we_o(d_we), .data_be_o(d_be), .data_addr_o(d_addr), .data_wdata_o(d_wdata),
        .data_wdata_intg_o(), .data_tag_o(), .data_rdata_i(q_rdata), .data_rdata_intg_i('0), .data_tag_i(ibex_pkg::IbexMuBiOff), .data_err_i(q_err),
        .trvk_revbm_req_o(), .trvk_revbm_gnt_i(1'b0), .trvk_revbm_rvalid_i(1'b0), .trvk_revbm_addr_o(), .trvk_revbm_rdata_i('0), .trvk_revbm_rdata_intg_i('0),
        .trvk_revbm_err_i(1'b0),
        .irq_software_i(irq_soft), .irq_timer_i(irq_timer), .irq_external_i(irq_uart), .irq_fast_i(irq), .irq_nm_i(nmi),
        .scramble_key_valid_i(1'b0), .scramble_key_i('0), .scramble_nonce_i('0), .scramble_req_o(),
        .debug_req_i(dbg_req), .crash_dump_o(), .double_fault_seen_o(double_fault),
        .fetch_enable_i(ibex_pkg::IbexMuBiOn), .mcounteren_writable_i(ibex_pkg::IbexMuBiOff), .alert_minor_o(), .alert_major_internal_o(), .alert_major_bus_o(),
        .core_sleep_o(asleep), .lockstep_cmp_en_o(), .data_req_shadow_o(), .data_we_shadow_o(), .data_be_shadow_o(), .data_addr_shadow_o(), .data_wdata_shadow_o(),
        .data_wdata_intg_shadow_o(), .instr_req_shadow_o(), .instr_addr_shadow_o(), .trvk_revbm_req_shadow_o(), .trvk_revbm_addr_shadow_o());
    assign sleeping = asleep && core_rst_n;

    // ------------------------------------------------------------ debug module, JTAG
    logic          dmi_clr_n, dmi_v, dmi_r, dmp_v, dmp_r;
    dm::dmi_req_t  dmi_q;
    dm::dmi_resp_t dmi_p;
    dm::hartinfo_t hartinfo;
    logic          s_req, s_gnt, s_rvalid, s_we;        // the debugger's own way to the memories
    logic [3:0]    s_be;
    logic [31:0]   s_addr, s_wdata;
    logic          dm_req, dm_we;                       // debug memory as a target
    logic [3:0]    dm_be;
    logic [31:0]   dm_a, dm_d, dm_q;
    assign hartinfo = '{zero1: '0, nscratch: 4'd2, zero0: '0, dataaccess: 1'b1, datasize: dm::DataCount, dataaddr: dm::DataAddr};
    dmi_jtag #(.IdcodeValue(32'h1C71_0001)) u_jtag (.clk_i(clk), .rst_ni(rst_n), .testmode_i(1'b0),
        .dmi_rst_no(dmi_clr_n), .dmi_req_o(dmi_q), .dmi_req_valid_o(dmi_v), .dmi_req_ready_i(dmi_r), .dmi_resp_i(dmi_p), .dmi_resp_ready_o(dmp_r), .dmi_resp_valid_i(dmp_v),
        .tck_i(tck), .tms_i(tms), .trst_ni(trst_n), .td_i(tdi), .td_o(tdo), .tdo_oe_o(tdo_oe));
    dm_top #(.NrHarts(1), .BusWidth(32), .DmBaseAddress(0)) u_dm (.clk_i(clk), .rst_ni(rst_n), .next_dm_addr_i('0), .testmode_i(1'b0),
        .ndmreset_o(ndmreset), .ndmreset_ack_i(nd_was && !ndmreset), .dmactive_o(), .debug_req_o(dbg_req), .unavailable_i(1'b0), .hartinfo_i(hartinfo),
        .slave_req_i(dm_req), .slave_we_i(dm_we), .slave_addr_i(dm_a), .slave_be_i(dm_be), .slave_wdata_i(dm_d), .slave_rdata_o(dm_q),
        .master_req_o(s_req), .master_add_o(s_addr), .master_we_o(s_we), .master_wdata_o(s_wdata), .master_be_o(s_be),
        .master_gnt_i(s_gnt), .master_r_valid_i(s_rvalid), .master_r_err_i(s_rvalid && q_err), .master_r_other_err_i(1'b0), .master_r_rdata_i(q_rdata),
        .dmi_rst_ni(dmi_clr_n), .dmi_req_valid_i(dmi_v), .dmi_req_ready_o(dmi_r), .dmi_req_i(dmi_q), .dmi_resp_valid_o(dmp_v), .dmi_resp_ready_i(dmp_r), .dmi_resp_o(dmi_p));

    // ------------------------------------------------------------ data side: one access at a time
    // T_RAM, T_ROM, T_DM take the address straight from the core; all others look at the request register.
    typedef enum logic [3:0] {T_NONE, T_RAM, T_ROM, T_DM, T_TIME, T_SYS, T_UART, T_PKT, T_REG} target_e;
    function automatic target_e target(input logic [31:0] a);
        unique casez (a[31:12])
            20'h0000_0:                               return a[11:8] != 4'd0 ? T_DM : T_NONE;      // below 0x100 stands nothing: a null pointer is found
            20'h0200_0:                               return T_ROM;
            20'h0204_?:                               return T_TIME;
            20'h0300_0:                               return T_SYS;
            20'h0300_1:                               return T_UART;
            20'h1???_?:                               return a[27:RAM_LG] == '0 ? T_RAM : T_NONE;
            20'h2000_0, 20'h2300_0,
            20'b01??_????_????_????_????, 20'b1???_????_????_????_????: return PKT ? T_PKT : T_NONE;
            20'h30??_?:                               return T_REG;
            default:                                  return T_NONE;
        endcase
    endfunction
    function automatic logic [BANK_LG-1:0] bank(input logic [31:0] a);
        return a[RAM_LG-1 -: BANK_LG];
    endfunction
    logic        q_v, q_we, q_s, q_lost, q_done, m_go, m_we;            // q_s: the debugger asks; q_lost: the core that asked was restarted
    logic [3:0]  q_be, m_be;
    logic [31:0] q_a, q_d, m_a, m_d;
    target_e     q_t, m_t, i_t;
    assign m_a   = d_req ? d_addr : s_addr;
    assign m_d   = d_req ? d_wdata : s_wdata;
    assign m_we  = d_req ? d_we : s_we;
    assign m_be  = d_req ? d_be : s_be;
    assign m_t   = target(m_a);
    assign m_go  = (d_req || s_req) && (!q_v || q_done);
    assign d_gnt = !q_v || q_done;
    assign s_gnt = d_gnt && !d_req;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {q_v, q_s, q_lost} <= '0;
            q_t                <= T_NONE;
        end else begin
            q_v    <= m_go || (q_v && !q_done);
            q_lost <= (q_lost || !core_rst_n) && q_v && !q_done && !q_s;
            if (m_go) begin
                q_s <= !d_req;
                q_t <= m_t;
            end
        end
    always_ff @(posedge clk) if (m_go) {q_we, q_be, q_a, q_d} <= {m_we, m_be, m_a, m_d};
    assign d_rvalid = q_v && q_done && !q_s && !q_lost;
    assign s_rvalid = q_v && q_done && q_s;

    // ------------------------------------------------------------ fetches and the memories
    logic i_go;
    logic [BANK_LG-1:0] i_bank;
    target_e            i_tq;
    assign i_t   = target(i_addr);
    assign i_gnt = !(m_go && m_t == i_t && (i_t != T_RAM || bank(m_a) == bank(i_addr)));
    assign i_go  = i_req && i_gnt;
    always_ff @(posedge clk or negedge core_rst_n)
        if (!core_rst_n) i_rvalid <= 1'b0;
        else             i_rvalid <= i_go;
    always_ff @(posedge clk) if (i_go) {i_tq, i_bank} <= {i_t, bank(i_addr)};
    assign i_err   = i_tq != T_RAM && i_tq != T_ROM && i_tq != T_DM;
    assign i_rdata = i_tq == T_RAM ? ram_q[i_bank] : i_tq == T_ROM ? rom_q : dm_q;

    logic m_rom, m_dm;
    assign m_rom  = m_go && m_t == T_ROM;
    assign m_dm   = m_go && m_t == T_DM;
    assign rom_re = (m_rom && !m_we) || (i_go && i_t == T_ROM);
    assign rom_a  = m_rom ? m_a[11:2] : i_addr[11:2];
    assign dm_req = m_dm || (i_go && i_t == T_DM);
    assign dm_we  = m_dm && m_we;
    assign dm_a   = m_dm ? m_a : i_addr;
    assign dm_be  = m_dm ? m_be : '1;
    assign dm_d   = m_d;
    for (genvar b = 0; b < NB; b++) begin : ram
        logic mine;
        assign mine      = m_go && m_t == T_RAM && bank(m_a) == BANK_LG'(b);
        assign ram_ce[b] = mine || (i_go && i_t == T_RAM && bank(i_addr) == BANK_LG'(b));
        assign ram_we[b] = mine && m_we;
        assign ram_be[b] = m_be;
        assign ram_a[b]  = mine ? m_a[RAM_LG-BANK_LG-1:2] : i_addr[RAM_LG-BANK_LG-1:2];
        assign ram_d[b]  = m_d;
    end

    // ------------------------------------------------------------ registers
    logic        word;                                  // registers take whole words
    logic        wr;                                    // a register is written in this cycle, if its place exists
    logic        time_ok, sys_ok, uart_ok, pk_ready, pk_err, rb_done, rb_err;
    logic [31:0] time_q, sys_q, uart_q, pk_q, rb_q;
    assign word = q_be == '1 || !q_we;
    assign wr   = q_v && q_we && q_be == '1;
    always_comb begin
        q_done  = 1'b1;
        q_err   = 1'b1;
        q_rdata = '0;
        unique case (q_t)
            T_RAM:   {q_err, q_rdata} = {1'b0, ram_q[bank(q_a)]};
            T_ROM:   {q_err, q_rdata} = {q_we, rom_q};
            T_DM:    {q_err, q_rdata} = {1'b0, dm_q};
            T_TIME:  {q_err, q_rdata} = {!(time_ok && word), time_q};
            T_SYS:   {q_err, q_rdata} = {!(sys_ok && word), sys_q};
            T_UART:  {q_err, q_rdata} = {!uart_ok, uart_q};
            T_PKT:   {q_done, q_err, q_rdata} = {pk_ready, pk_err, pk_q};
            T_REG:   {q_done, q_err, q_rdata} = {rb_done, rb_err, rb_q};
            default: ;
        endcase
    end

    // ------------------------------------------------------------ timer, places as in the usual CLINT
    logic [63:0] mtime, mtimecmp;
    logic        t_wr;
    assign t_wr = wr && q_t == T_TIME;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {mtime, irq_soft, irq_timer} <= '0;
            mtimecmp                     <= '1;
        end else begin
            mtime     <= mtime + 1'b1;
            irq_timer <= mtime >= mtimecmp;
            if (t_wr)
                unique case (q_a[15:0])
                    16'h0000: irq_soft        <= q_d[0];
                    16'h4000: mtimecmp[31:0]  <= q_d;
                    16'h4004: mtimecmp[63:32] <= q_d;
                    16'hBFF8: mtime[31:0]     <= q_d;
                    16'hBFFC: mtime[63:32]    <= q_d;
                    default: ;
                endcase
        end
    always_comb begin
        time_ok = 1'b1;
        time_q  = '0;
        unique case (q_a[15:0] & 16'hFFFC)
            16'h0000: time_q  = 32'(irq_soft);
            16'h4000: time_q  = mtimecmp[31:0];
            16'h4004: time_q  = mtimecmp[63:32];
            16'hBFF8: time_q  = mtime[31:0];
            16'hBFFC: time_q  = mtime[63:32];
            default:  time_ok = 1'b0;
        endcase
    end

    // ------------------------------------------------------------ system registers, pins of the base dies, watchdog
    localparam logic [31:0] WD_KEY = 32'h0000_600D;
    logic              s_wr, pin_a, wd_bark, wd_hang, wd_feed, dbl;
    logic [1:0]        pin_n;
    logic [1:0]        rs_why;                          // the core was restarted by [0] the program, [1] the debugger
    logic [31:0]       scratch, wd_limit, wd_cnt;
    logic [NSTK-1:0]              s_rdy, s_cat, was_rdy, saw_cat, saw_drop, on_drop, on_cat, heat, drop;
    logic [NSTK-1:0][1:0]         s_tmp, r_tmp, saw_tmp, on_tmp;      // r_tmp: as it comes; s_tmp: seen twice in a row
    logic [14:0]                  irq_s;
    logic [3:0]                   pk_irq;
    assign s_wr    = wr && q_t == T_SYS;
    assign pin_a   = q_a[11:6] == 6'h1 && int'(q_a[5:4]) < NSTK;         // 0x040 + 0x10 s
    assign pin_n   = q_a[5:4];
    assign wd_feed = s_wr && q_a[11:0] == 12'h014 && q_d == WD_KEY;
    assign nmi     = wd_bark;
    assign hang    = wd_hang || dbl;
    ctl_sync #(.W(15 + 4 * NSTK)) u_sync (.clk, .rst_n, .d({irq_i, st_ready, st_cattrip, st_temp}), .q({irq_s, s_rdy, s_cat, r_tmp}));
    // The temperature is a number of two bits from another clock: a value counts when it has stood for two cycles, never one in between.
    logic [NSTK-1:0][1:0] r_tmp_1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {r_tmp_1, s_tmp} <= '0;
        else begin
            r_tmp_1 <= r_tmp;
            for (int s = 0; s < NSTK; s++) if (r_tmp[s] == r_tmp_1[s]) s_tmp[s] <= r_tmp[s];
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {st_resetsb_n, st_resetbd_n, st_refclk_en, st_strap, st_chipid}                    <= '0;
            {was_rdy, saw_cat, saw_drop, saw_tmp, on_drop, on_cat, on_tmp, scratch, rs_why}    <= '0;
            {wd_cnt, wd_bark, wd_hang, dbl, restart}                                           <= '0;
            wd_limit <= 32'(WD_START);
        end else begin
            restart  <= s_wr && q_a[11:0] == 12'h00C && q_d == 32'd1;
            rs_why   <= (rs_why | {ndmreset, restart}) & ~(s_wr && q_a[11:0] == 12'h00C ? q_d[9:8] : 2'd0);
            dbl      <= (dbl || double_fault) && core_rst_n;
            // The first limit without food calls the program (NMI), the second one the world outside.
            wd_cnt   <= wd_feed || wd_limit == '0 || !core_rst_n || wd_cnt >= wd_limit || (s_wr && q_a[11:0] == 12'h010) ? '0 : wd_cnt + 1'b1;
            if (wd_limit != '0 && wd_cnt >= wd_limit) {wd_hang, wd_bark} <= {wd_hang || wd_bark, 1'b1};
            if (s_wr && q_a[11:0] == 12'h018) {wd_hang, wd_bark} <= {wd_hang, wd_bark} & ~q_d[1:0];
            if (s_wr && q_a[11:0] == 12'h008) scratch  <= q_d;
            if (s_wr && q_a[11:0] == 12'h010) wd_limit <= q_d;
            was_rdy <= s_rdy;
            for (int s = 0; s < NSTK; s++) begin
                automatic logic hit = s_wr && pin_a && pin_n == 2'(s);
                if (hit && q_a[3:2] == 2'd0)
                    {st_chipid[s], st_strap[s], st_refclk_en[s], st_resetbd_n[s], st_resetsb_n[s]} <= {q_d[10:8], q_d[7:4], q_d[2:0]};
                if (hit && q_a[3:2] == 2'd2) {on_drop[s], on_cat[s], on_tmp[s]} <= q_d[3:0];
                saw_cat[s]  <= s_cat[s] || (saw_cat[s] && !(hit && q_a[3:2] == 2'd1 && q_d[16]));
                saw_drop[s] <= (was_rdy[s] && !s_rdy[s]) || (saw_drop[s] && !(hit && q_a[3:2] == 2'd1 && q_d[17]));
                saw_tmp[s]  <= (hit && q_a[3:2] == 2'd1 && q_d[18]) || s_tmp[s] > saw_tmp[s] ? s_tmp[s] : saw_tmp[s];
            end
        end
    always_comb
        for (int s = 0; s < NSTK; s++) begin
            heat[s] = (on_cat[s] && saw_cat[s]) || (on_tmp[s] != 2'd0 && s_tmp[s] >= on_tmp[s]);
            drop[s] = on_drop[s] && saw_drop[s];
        end
    assign irq = irq_s | {5'd0, pk_irq[3], pk_irq[2], pk_irq[1], 1'b0, |heat, |drop, 3'd0, pk_irq[0]};
    always_comb begin
        sys_ok = 1'b1;
        sys_q  = '0;
        unique case (q_a[11:0] & 12'hFFC)
            12'h000: sys_q = 32'h4354_4C01;             // "CTL", version 1
            12'h004: sys_q = {strap, 3'd0, 5'(RAM_LG), 4'(NSTK), 3'd0, PKT};
            12'h008: sys_q = scratch;
            12'h00C: sys_q = {22'd0, rs_why, 8'd0};
            12'h010: sys_q = wd_limit;
            12'h014: sys_q = wd_cnt;
            12'h018: sys_q = {30'd0, wd_hang, wd_bark};
            12'h01C: sys_q = {13'd0, irq_soft, irq_timer, irq_uart, 1'b0, irq};
            default: begin
                sys_ok = pin_a && q_a[3:2] != 2'd3;
                for (int s = 0; s < NSTK; s++)
                    if (pin_a && pin_n == 2'(s))
                        unique case (q_a[3:2])
                            2'd0:    sys_q = {21'd0, st_chipid[s], st_strap[s], 1'b0, st_refclk_en[s], st_resetbd_n[s], st_resetsb_n[s]};
                            2'd1:    sys_q = {12'd0, saw_tmp[s], saw_drop[s], saw_cat[s], 12'd0, s_tmp[s], s_cat[s], s_rdy[s]};
                            2'd2:    sys_q = {28'd0, on_drop[s], on_cat[s], on_tmp[s]};
                            default: ;
                        endcase
            end
        endcase
    end

    // ------------------------------------------------------------ UART
    ctl_uart #(.DIV(UART_DIV)) u_uart (.clk, .rst_n, .sel(q_v && q_t == T_UART), .we(q_we), .be(q_be), .a(q_a[11:0]), .d(q_d), .ok(uart_ok), .q(uart_q),
        .rx(uart_rx), .tx(uart_tx), .irq(irq_uart));

    // ------------------------------------------------------------ register bus
    // Held until ready, also when the program has stopped waiting: then `rb_late` stands until the answer comes, and further accesses fail at once.
    logic                           rb_late, rb_give;
    logic [$clog2(REG_LIMIT+1)-1:0] rb_cnt;
    assign rb_give = q_v && q_t == T_REG && !reg_valid && !rb_done;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {reg_valid, rb_late, rb_done, rb_err, rb_cnt} <= '0;
        else begin
            rb_done <= 1'b0;
            rb_err  <= 1'b0;
            rb_cnt  <= reg_valid && !rb_late ? rb_cnt + 1'b1 : '0;
            if (rb_give) reg_valid <= 1'b1;
            if (reg_valid && reg_ready) begin
                reg_valid <= 1'b0;
                rb_late   <= 1'b0;
                rb_done   <= !rb_late;
            end else if (reg_valid && !rb_late && int'(rb_cnt) == REG_LIMIT - 1) {rb_late, rb_done, rb_err} <= '1;
            if (rb_late && !rb_done && q_v && q_t == T_REG) {rb_done, rb_err} <= '1;
        end
    always_ff @(posedge clk) begin
        if (rb_give) {reg_write, reg_addr, reg_wdata, reg_strb} <= {q_we, q_a[23:2], 2'd0, q_d, q_we ? q_be : 4'd0};
        if (reg_valid && reg_ready) rb_q <= reg_rdata;
    end

    // ------------------------------------------------------------ packets
    if (PKT) begin : pkt
        pkt_if #(.SEND_LIMIT(SEND_LIMIT), .READ_LIMIT(READ_LIMIT), .XN(XN), .YN(YN), .ATT_X(ATT_X), .ATT_Y(ATT_Y), .VEC_X(VEC_X), .VEC_Y(VEC_Y), .ENG_Y(ENG_Y), .MY_Y(MY_Y),
            .NEAR0(NEAR0), .FAR0(FAR0), .NEAR1(NEAR1), .FAR1(FAR1), .PORT_LG(PORT_LG)) u_pkt (
            .clk, .rst_n, .die(strap[4]), .b_valid(q_v && q_t == T_PKT), .b_write(q_we), .b_be(q_be), .b_addr(q_a), .b_wdata(q_d), .b_ready(pk_ready), .b_err(pk_err), .b_rdata(pk_q),
            .si_valid, .si_ready, .si_d, .so_valid, .so_d, .m_we(pkm_we), .m_wa(pkm_wa), .m_d(pkm_d), .m_re(pkm_re), .m_ra(pkm_ra), .m_q(pkm_q), .irq(pk_irq));
    end else begin : no_pkt
        assign {pk_ready, pk_err}                       = '1;
        assign {pk_q, pk_irq, si_valid, si_d}           = '0;
        assign {pkm_we, pkm_wa, pkm_d, pkm_re, pkm_ra}  = '0;
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */           // assertions read the reset
    a_one:   assert property (@(posedge clk) disable iff (!rst_n || !armed) d_rvalid |-> q_v && !s_rvalid);
    a_held:  assert property (@(posedge clk) disable iff (!rst_n || !armed) reg_valid && !reg_ready |=> reg_valid && $stable({reg_write, reg_addr, reg_wdata, reg_strb}));
    a_core:  assert property (@(posedge clk) disable iff (!rst_n || !armed) !core_rst_n |-> !i_rvalid);
    // An answer belongs to the program that has asked: what a program from before a restart had under way is nobody's any more (while the core is held, no one listens).
    logic own;
    always_ff @(posedge clk or negedge core_rst_n)
        if (!core_rst_n) own <= 1'b0;
        else             own <= (d_req && d_gnt) || (own && !d_rvalid);
    a_own:   assert property (@(posedge clk) disable iff (!rst_n || !armed) d_rvalid && core_rst_n |-> own);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
