// tb_isa: the processor alone with memories that answer when they like. Writes one line per finished instruction (trace ports of the core, define RVFI);
// check_isa.py plays the same program on the model of the instruction set and compares line by line. Ends when the program writes to the address DONE.
`default_nettype none
module tb_isa #(
    parameter int RV32M = 3,        // 2: products in three to four cycles, 3: in one
    parameter int RV32B = 1,        // 1: Zba, Zbb, Zbs;  2: with Zbc, Zbkb, Zbkx
    parameter int ZC = 3,           // 3: Zca, Zcb, Zcmp
    parameter bit WB = 1'b1,
    parameter bit BT = 1'b1
) ();
    localparam logic [31:0] BASE = 32'h1000_0000, DEV = 32'h0002_0000;
    localparam int WORDS = 32768;                                  // 128 KiB: code, data, log
    logic clk = 1'b0, rst_n = 1'b1;
    logic [31:0] mem [0:WORDS-1];
    int   seed, gnt_p, lat_max, irq_p, limit, fd, n;               // chance of a grant (of 256), longest wait of an answer, chance of an interrupt per cycle (of 65,536), cycles
    string prog, trace, dump;
    initial begin
        if (!$value$plusargs("prog=%s", prog) || !$value$plusargs("trace=%s", trace) || !$value$plusargs("dump=%s", dump)) $fatal(1, "prog, trace, dump");
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("gnt=%d", gnt_p)) gnt_p = 256;
        if (!$value$plusargs("lat=%d", lat_max)) lat_max = 0;
        if (!$value$plusargs("irq=%d", irq_p)) irq_p = 0;
        if (!$value$plusargs("limit=%d", limit)) limit = 2000000;
        n = $urandom(seed);
        $readmemh(prog, mem);
        fd = $fopen(trace, "w");
        #1 rst_n = 1'b0;                                           // a real falling edge: the clock of the core is gated during the reset
        #20 rst_n = 1'b1;
    end
    always #5 clk = ~clk;

    typedef struct packed { logic [31:0] rdata; logic err; } ans_t;
    logic        i_req, i_gnt, i_rvalid, i_err, d_req, d_gnt, d_rvalid, d_we, d_err;
    logic [31:0] i_addr, i_rdata, d_addr, d_wdata, d_rdata, irqs, cyc;
    logic [3:0]  d_be;
    logic        i_ok, d_ok;
    ans_t        iq [$], dq [$];
    int          iw [$], dw [$];
    function automatic logic in_mem(logic [31:0] a); return a >= BASE && a < BASE + 4 * WORDS; endfunction
    assign i_gnt = i_req & i_ok;
    assign d_gnt = d_req & d_ok;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            i_rvalid <= 1'b0; d_rvalid <= 1'b0; i_ok <= 1'b0; d_ok <= 1'b0; irqs <= '0; cyc <= '0;
        end else begin
            cyc <= cyc + 1;
            if (cyc == limit) begin $display("LIMIT"); $fclose(fd); $finish; end
            i_ok <= $urandom_range(255) < gnt_p;
            d_ok <= $urandom_range(255) < gnt_p;
            i_rvalid <= 1'b0;
            d_rvalid <= 1'b0;
            if (i_gnt) begin
                iq.push_back('{in_mem(i_addr) ? mem[(i_addr - BASE) >> 2] : 32'hDEAD_BEEF, !in_mem(i_addr)});
                iw.push_back($urandom_range(lat_max));
            end
            if (d_gnt) begin
                dw.push_back($urandom_range(lat_max));
                if (in_mem(d_addr)) begin
                    dq.push_back('{mem[(d_addr - BASE) >> 2], 1'b0});
                    if (d_we) for (int b = 0; b < 4; b++) if (d_be[b]) mem[(d_addr - BASE) >> 2][8*b +: 8] <= d_wdata[8*b +: 8];
                end else begin
                    dq.push_back('{32'h0, d_addr[31:4] != DEV[31:4]});
                    if (d_we && d_addr == DEV) irqs <= irqs & ~d_wdata;
                end
            end
            if (irq_p != 0 && $urandom_range(65535) < irq_p) irqs[$urandom_range(31)] <= 1'b1;
            if (iq.size() != 0) if (iw[0] == 0) begin {i_rdata, i_err} <= iq.pop_front(); void'(iw.pop_front()); i_rvalid <= 1'b1; end else iw[0]--;
            if (dq.size() != 0) if (dw[0] == 0) begin {d_rdata, d_err} <= dq.pop_front(); void'(dw.pop_front()); d_rvalid <= 1'b1; end else dw[0]--;
            if (d_gnt && d_we && d_addr == DEV + 4) done <= 8'd40;
            else if (done != 0) begin done <= done - 1; if (done == 1) begin $fclose(fd); $writememh(dump, mem); $display("DONE %0d cycles", cyc); $finish; end end
        end
    end
    logic [7:0] done = 8'd0;

    logic        v, trap, intr, xv, xl;
    logic [63:0] order;
    logic [31:0] insn, pc, rdv, ma, mw, mip;
    logic [4:0]  rda;
    logic [3:0]  rm, wm;
    logic [15:0] xi;
    ibex_top #(
        .BaseIsa(ibex_pkg::BaseIsaRV32I), .RV32M(ibex_pkg::rv32m_e'(RV32M)), .RV32B(ibex_pkg::rv32b_e'(RV32B)), .RV32ZC(ibex_pkg::rv32zc_e'(ZC)),
        .RegFile(ibex_pkg::RegFileFF), .BranchTargetALU(BT), .WritebackStage(WB)
    ) dut (
        .clk_i(clk), .rst_ni(rst_n), .test_en_i(1'b0),
        .ram_cfg_icache_tag_i('0), .ram_cfg_icache_tag_o(), .ram_cfg_icache_data_i('0), .ram_cfg_icache_data_o(),
        .cheriot_enable_i(ibex_pkg::IbexMuBiOff), .cheriot_enable_shadow_i(ibex_pkg::IbexMuBiOff), .cheriot_enable_cmp_i(ibex_pkg::IbexMuBiOff),
        .hart_id_i(32'h5), .boot_addr_i(BASE), .trvk_heap_base_addr_i('0),
        .instr_req_o(i_req), .instr_gnt_i(i_gnt), .instr_rvalid_i(i_rvalid), .instr_addr_o(i_addr), .instr_rdata_i(i_rdata), .instr_rdata_intg_i('0), .instr_err_i(i_err),
        .data_req_o(d_req), .data_gnt_i(d_gnt), .data_rvalid_i(d_rvalid), .data_we_o(d_we), .data_be_o(d_be), .data_addr_o(d_addr), .data_wdata_o(d_wdata),
        .data_wdata_intg_o(), .data_tag_o(), .data_rdata_i(d_rdata), .data_rdata_intg_i('0), .data_tag_i(ibex_pkg::IbexMuBiOff), .data_err_i(d_err),
        .trvk_revbm_req_o(), .trvk_revbm_gnt_i(1'b0), .trvk_revbm_rvalid_i(1'b0), .trvk_revbm_addr_o(), .trvk_revbm_rdata_i('0), .trvk_revbm_rdata_intg_i('0), .trvk_revbm_err_i(1'b0),
        .irq_software_i(irqs[3]), .irq_timer_i(irqs[7]), .irq_external_i(irqs[11]), .irq_fast_i(irqs[30:16]), .irq_nm_i(1'b0),
        .scramble_key_valid_i(1'b0), .scramble_key_i('0), .scramble_nonce_i('0), .scramble_req_o(),
        .debug_req_i(1'b0), .crash_dump_o(), .double_fault_seen_o(),
        .rvfi_valid(v), .rvfi_order(order), .rvfi_insn(insn), .rvfi_trap(trap), .rvfi_halt(), .rvfi_intr(intr), .rvfi_mode(), .rvfi_ixl(),
        .rvfi_rs1_addr(), .rvfi_rs2_addr(), .rvfi_rs3_addr(), .rvfi_rs1_rdata(), .rvfi_rs2_rdata(), .rvfi_rs3_rdata(), .rvfi_rs1_rcap(), .rvfi_rs2_rcap(), .rvfi_rd_wcap(),
        .rvfi_rd_addr(rda), .rvfi_rd_wdata(rdv), .rvfi_pc_rdata(pc), .rvfi_pc_wdata(), .rvfi_mem_addr(ma), .rvfi_mem_rmask(rm), .rvfi_mem_wmask(wm), .rvfi_mem_rdata(), .rvfi_mem_wdata(mw),
        .rvfi_mem_is_cap(), .rvfi_mem_rcap(), .rvfi_mem_wcap(), .rvfi_ext_pre_mip(mip), .rvfi_ext_post_mip(), .rvfi_ext_nmi(), .rvfi_ext_nmi_int(), .rvfi_ext_nmip(), .rvfi_ext_debug_req(),
        .rvfi_ext_debug_mode(), .rvfi_ext_rf_wr_suppress(), .rvfi_ext_mcycle(), .rvfi_ext_mhpmcounters(), .rvfi_ext_mhpmcountersh(), .rvfi_ext_ic_scr_key_valid(), .rvfi_ext_irq_valid(),
        .rvfi_ext_expanded_insn_valid(xv), .rvfi_ext_expanded_insn(xi), .rvfi_ext_expanded_insn_last(xl),
        .fetch_enable_i(ibex_pkg::IbexMuBiOn), .mcounteren_writable_i(ibex_pkg::IbexMuBiOff), .alert_minor_o(), .alert_major_internal_o(), .alert_major_bus_o(), .core_sleep_o(),
        .scan_rst_ni(1'b1), .lockstep_cmp_en_o(), .data_req_shadow_o(), .data_we_shadow_o(), .data_be_shadow_o(), .data_addr_shadow_o(), .data_wdata_shadow_o(), .data_wdata_intg_shadow_o(),
        .instr_req_shadow_o(), .instr_addr_shadow_o(), .trvk_revbm_req_shadow_o(), .trvk_revbm_addr_shadow_o());
    always_ff @(posedge clk) if (rst_n && v)
        $fwrite(fd, "%x %x %x %x %x %x %x %x %x %x %x %x %x %x %x\n", order[31:0], pc, insn, trap, intr, rda, rdv, ma, rm, wm, mw, mip, {xv, xl}, xi, irqs);
endmodule
`default_nettype wire
