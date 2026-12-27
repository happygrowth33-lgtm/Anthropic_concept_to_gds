// vec_core: the small RISC-V core of a cluster (Ibex, unmodified, RV32IMC with Zba, Zbb, Zbs, Zcb, Zcmp), its clock, its start and a store of 2 KiB for the program.
//
// The core gets every CORE_DIV-th edge of clk; it cannot do 1 GHz (ctl.md: 392 MHz after synthesis). Its inputs change only behind such an edge or are waited for.
// Start: the core is reset, reads its first two instructions at 0x10_0280 from here and jumps to `prog`. Every exception leads to 0x10_0200: that fetch is the
// sign for "trap". Nothing of a program stays: with every start the registers of the core are new and the program store is empty.
`default_nettype none
module vec_core #(
    parameter int CORE_DIV = 3
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          start,                 // one cycle, while not running
    input  wire  [31:0]  prog,
    input  wire          stop,                  // the program is over, whatever it is doing
    output logic         run,
    output logic         trap,                  // one cycle
    // data: d_valid stands until d_done
    output logic         d_valid,
    output logic         d_we,
    output logic [3:0]   d_be,
    output logic [31:0]  d_addr,
    output logic [31:0]  d_wdata,
    input  wire          d_done,
    input  wire          d_err,
    input  wire  [31:0]  d_rdata,
    // lines of the program from the RAM: f_req stands until f_done
    output logic         f_req,
    output logic [10:0]  f_line,
    input  wire          f_done,
    input  wire  [511:0] f_data,
    // program store, 32 lines of 64 bytes
    output logic         ic_we,
    output logic [4:0]   ic_wa,
    output logic [511:0] ic_d,
    output logic         ic_re,
    output logic [4:0]   ic_ra,
    input  wire  [511:0] ic_q
);
    // ------------------------------------------------------------ clock and reset of the core
    logic [3:0]  ph;
    logic        ce, core_clk, core_rst_n, starting;
    logic [2:0]  hold;                                  // edges of the core with reset
    logic [31:0] pc0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ph         <= '0;
            ce         <= 1'b0;
            starting   <= 1'b0;
            run        <= 1'b0;
            core_rst_n <= 1'b0;
            hold       <= '0;
        end else begin
            ph <= ph == 4'(CORE_DIV - 1) ? '0 : ph + 1'b1;
            ce <= CORE_DIV == 1 || ph == 4'(CORE_DIV - 2);
            if (stop) {run, starting, core_rst_n} <= '0;
            else if (start) begin
                starting <= 1'b1;
                hold     <= 3'd4;
            end else if (starting && ce) begin
                hold <= hold - 1'b1;
                if (hold == 3'd1) {starting, run, core_rst_n} <= 3'b011;
            end
        end
    always_ff @(posedge clk) if (start) pc0 <= prog;
    prim_clock_gating u_gate (.clk_i(clk), .en_i(ce && (run || starting)), .test_en_i(1'b0), .clk_o(core_clk));

    // ------------------------------------------------------------ fetches
    logic         i_req, i_gnt, i_pend, i_have, i_err, i_new, look, second;
    logic [31:0]  ia, i_a, i_q;
    logic [31:0]  vld;
    logic [31:0][5:0] tag;
    logic         in_ram, in_boot, hit;
    logic [31:0]  boot;
    assign i_gnt   = !i_pend || i_have;
    assign i_new   = ce && run && i_req && i_gnt;
    assign in_ram  = i_a[31:17] == '0;
    assign in_boot = i_a[31:8] == 24'h00_1002;
    assign hit     = vld[i_a[10:6]] && tag[i_a[10:6]] == i_a[16:11];
    assign boot    = i_a[7:2] == 6'h20 ? {pc0[31:12] + 20'(pc0[11]), 5'd5, 7'h37} : i_a[7:2] == 6'h21 ? {pc0[11:0], 5'd5, 3'd0, 5'd0, 7'h67} : '0;     // lui x5; jalr x0, x5
    assign ic_re   = look;
    assign ic_ra   = i_a[10:6];
    assign f_line  = i_a[16:6];
    assign ic_we   = f_req && f_done;
    assign ic_wa   = i_a[10:6];
    assign ic_d    = f_data;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            i_pend <= 1'b0;
            i_have <= 1'b0;
            look   <= 1'b0;
            second <= 1'b0;
            f_req  <= 1'b0;
            vld    <= '0;
            trap   <= 1'b0;
        end else begin
            trap   <= 1'b0;
            look   <= i_new;
            second <= look && in_ram && hit;
            if (i_new)              {i_pend, i_have} <= 2'b10;
            else if (ce && i_have)  {i_pend, i_have} <= 2'b00;
            if (look && !in_ram) begin
                i_have <= 1'b1;
                trap   <= in_boot && i_a[7:2] == '0;
            end
            if (look && in_ram && !hit) f_req <= 1'b1;
            if (second || ic_we) i_have <= 1'b1;
            if (ic_we) begin
                f_req          <= 1'b0;
                vld[i_a[10:6]] <= 1'b1;
            end
            if (!run || stop) begin
                {i_pend, i_have, look, second, f_req, trap} <= '0;
                vld <= '0;
            end
        end
    always_ff @(posedge clk) begin
        if (i_new) i_a <= ia;
        if (look) begin
            i_err <= !in_ram && !in_boot;
            i_q   <= boot;
        end
        if (second) i_q <= ic_q[{i_a[5:2], 5'd0} +: 32];
        if (ic_we) begin
            i_q            <= f_data[{i_a[5:2], 5'd0} +: 32];
            tag[i_a[10:6]] <= i_a[16:11];
        end
    end

    // ------------------------------------------------------------ data
    logic         q_req, q_we, d_pend, d_have, d_e;
    logic [3:0]   q_be;
    logic [31:0]  q_addr, q_wdata, d_q;
    assign d_valid = d_pend && !d_have;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {d_pend, d_have} <= '0;
        else if (!run || stop) {d_pend, d_have} <= '0;
        else if (ce && q_req && !d_pend) d_pend <= 1'b1;
        else if (d_valid && d_done) d_have <= 1'b1;
        else if (ce && d_have) {d_pend, d_have} <= '0;
    always_ff @(posedge clk) begin
        if (ce && q_req && !d_pend) {d_we, d_be, d_addr, d_wdata} <= {q_we, q_be, q_addr, q_wdata};
        if (d_valid && d_done) {d_e, d_q} <= {d_err, d_rdata};
    end

    ibex_top #(
        .BaseIsa(ibex_pkg::BaseIsaRV32I), .RV32E(1'b0), .RV32M(ibex_pkg::RV32MFast), .RV32B(ibex_pkg::RV32BBalanced), .RV32ZC(ibex_pkg::RV32ZcaZcbZcmp),
        .RegFile(ibex_pkg::RegFileFF), .BranchTargetALU(1'b0), .WritebackStage(1'b0), .ICache(1'b0), .ICacheECC(1'b0), .ICacheScramble(1'b0),
        .BranchPredictor(1'b0), .DbgTriggerEn(1'b0), .DbgHwBreakNum(1), .SecureIbex(1'b0), .PMPEnable(1'b0), .MHPMCounterNum(0)
    ) u_ibex (
        .clk_i(core_clk), .rst_ni(core_rst_n), .test_en_i(1'b0), .scan_rst_ni(1'b1),
        .ram_cfg_icache_tag_i('0), .ram_cfg_icache_tag_o(), .ram_cfg_icache_data_i('0), .ram_cfg_icache_data_o(),
        .cheriot_enable_i(ibex_pkg::IbexMuBiOff), .cheriot_enable_shadow_i(ibex_pkg::IbexMuBiOff), .cheriot_enable_cmp_i(ibex_pkg::IbexMuBiOff),
        .hart_id_i('0), .boot_addr_i(32'h0010_0200), .trvk_heap_base_addr_i('0),
        .instr_req_o(i_req), .instr_gnt_i(i_gnt), .instr_rvalid_i(i_have), .instr_addr_o(ia), .instr_rdata_i(i_q), .instr_rdata_intg_i('0), .instr_err_i(i_err),
        .data_req_o(q_req), .data_gnt_i(!d_pend), .data_rvalid_i(d_have), .data_we_o(q_we), .data_be_o(q_be), .data_addr_o(q_addr), .data_wdata_o(q_wdata),
        .data_wdata_intg_o(), .data_tag_o(), .data_rdata_i(d_q), .data_rdata_intg_i('0), .data_tag_i(ibex_pkg::IbexMuBiOff), .data_err_i(d_e),
        .trvk_revbm_req_o(), .trvk_revbm_gnt_i(1'b0), .trvk_revbm_rvalid_i(1'b0), .trvk_revbm_addr_o(), .trvk_revbm_rdata_i('0), .trvk_revbm_rdata_intg_i('0),
        .trvk_revbm_err_i(1'b0),
        .irq_software_i(1'b0), .irq_timer_i(1'b0), .irq_external_i(1'b0), .irq_fast_i('0), .irq_nm_i(1'b0),
        .scramble_key_valid_i(1'b0), .scramble_key_i('0), .scramble_nonce_i('0), .scramble_req_o(),
        .debug_req_i(1'b0), .crash_dump_o(), .double_fault_seen_o(),
        .fetch_enable_i(ibex_pkg::IbexMuBiOn), .mcounteren_writable_i(ibex_pkg::IbexMuBiOff), .alert_minor_o(), .alert_major_internal_o(), .alert_major_bus_o(),
        .core_sleep_o(), .lockstep_cmp_en_o(), .data_req_shadow_o(), .data_we_shadow_o(), .data_be_shadow_o(), .data_addr_shadow_o(), .data_wdata_shadow_o(),
        .data_wdata_intg_shadow_o(), .instr_req_shadow_o(), .instr_addr_shadow_o(), .trvk_revbm_req_shadow_o(), .trvk_revbm_addr_shadow_o());

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_done: assert property (@(posedge clk) disable iff (!rst_n) d_done |-> d_valid);
    a_size: assert property (@(posedge clk) disable iff (!rst_n) start |-> !run && !starting);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
