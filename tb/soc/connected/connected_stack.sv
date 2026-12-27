`timescale 1ns/1ps
`default_nettype none
// One live channel and four AXI lanes per stack. Use the same power-up
// sequence as host.Die, independently on all four sideband interfaces.
module connected_stack #(parameter int ID = 0) (
    input wire clk,
    input connected_pkg::req_t [3:0] req,
    output wire [3:0] take,
    output connected_pkg::rsp_t [3:0] rsp,
    input wire [3:0] accept,
    output logic opened
);
    logic por_n = 0, resetsb_n = 0, resetbd_n = 1, vdd_ok = 0;
    logic h_sb_rst_n = 0, h_mb_rst_n = 0, h_adp_rst_n = 0, h_link_rst_n = 0, h_adp_on = 0;
    wire ready, phy_sb_rst_n, h_ready, h_down, h_error, s_run, s_fatal;
    wire [3:0] h_state;
    logic sr_go = 0, sr_we = 0, sr_mmio = 0;
    logic [19:0] sr_addr = 0;
    logic [63:0] sr_wdata = 0;
    wire [15:0] sp_n;
    wire [2:0] sp_status;
    wire [63:0] sp_data;
    tb_die #(.STACK_ID(ID), .NCH(1), .PL_LG(4), .BLK_LG(6), .LB_W(2), .SPARES(2),
             .BOOT_LIMIT(200_000), .STAGES(4)) stack (
        .pkg_clk(clk), .req, .take, .rsp, .accept,
        .ref_half(16'd2500), .l_half(16'd500), .por_n, .resetsb_n, .resetbd_n, .vdd_ok,
        .strap('0), .chipid(3'(ID)), .tj(8'd100), .ready, .phy_sb_rst_n,
        .h_sb_rst_n, .h_mb_rst_n, .h_adp_rst_n, .h_link_rst_n, .h_adp_on,
        .h_ready, .h_down, .h_error, .h_state, .s_run, .s_fatal,
        .sr_go, .sr_we, .sr_mmio, .sr_wide('0), .sr_addr, .sr_wdata, .sp_n, .sp_status, .sp_data,
        .cfg_lat(8'd8), .cfg_sb_lat(16'd120), .cfg_trdy_pm('0), .cfg_err('0), .cfg_sb_lose('0),
        .cfg_sb_err('0), .cfg_drop_irq('0), .do_retrain('0), .do_linkerror('0), .inj_go('0),
        .bad_n('0), .bad_d('0), .inj_d('0), .inj_n('0), .log_ch('0), .log_i('0),
        .tr_on('0), .tr_wr_pm('0), .tr_gap_pm('0), .tr_stall_pm('0), .tr_mo('0), .tr_len('0),
        .tr_units('0), .tr_ports('0), .gap_clr('0), .dc_go('0), .dc_port('0), .dc_we('0),
        .dc_addr('0), .dc_user('0), .dc_wdata('0), .c_irq('0), .c_hang('0), .c_silent('0),
        .c_broken('0), .c_unit('0), .c_rate('0), .c_prog('0), .c_lat('0), .c_boot('0));

    task automatic sideband(input bit mmio, we, input logic [19:0] addr, input logic [63:0] data);
        logic [15:0] old;
        int ticks;
        old = sp_n;
        ticks = 0;
        @(negedge clk);
        sr_mmio = mmio;
        sr_we = we;
        sr_addr = addr;
        sr_wdata = data;
        sr_go = !sr_go;
        // The host registers its reply on the rising edge. Sample count,
        // status and data together on the following falling edge. Give
        // each access its own deadline, independent of the boot timeout.
        do begin
            @(negedge clk);
            ticks++;
            if (ticks == 25000) $fatal(1, "stack %0d sideband %h timeout after %d replies", ID, addr, old);
        end while (sp_n == old);
        $display("STACK %0d sideband %h write=%d reply=%d status=%d data=%h at %0t", ID, addr, we, sp_n, sp_status, sp_data, $time);
        if (sp_status != 0) $fatal(1, "stack %0d sideband %h failed %d", ID, addr, sp_status);
        repeat (20) @(negedge clk);
    endtask
    initial begin
        opened = 0;
        #100 por_n = 1;
        #300 resetsb_n = 1;
        h_sb_rst_n = 1;
        while (!phy_sb_rst_n) @(negedge clk);
        #500 vdd_ok = 1;
        #500 sideband(0, 1, 20'h240, 1);          // VOLT_OK
        resetbd_n = 0;
        #1000 resetbd_n = 1;
        h_adp_rst_n = 1;
        h_link_rst_n = 1;
        #50 h_adp_on = 1;
        #50 h_mb_rst_n = 1;
        while (!(h_ready && !h_down && h_state == 1 && ready && s_run)) @(negedge clk);
        sideband(1, 0, 20'h00c, 0);               // BUCC
        sideband(1, 1, 20'h00c, (sp_data & ~64'hff0000) | 64'h40001);
        #100;
        sideband(1, 0, 20'h00c, 0);
        if (!sp_data[0]) $fatal(1, "stack %0d read enable did not stick", ID);
        opened = 1;
        $display("STACK %0d open at %0t", ID, $time);
    end
    always @(posedge clk) if (opened && (!h_ready || h_down || h_error || s_fatal || !s_run))
        $fatal(1, "stack %0d lost service", ID);
    initial begin
        #1_100_000;
        if (!opened) $fatal(1, "stack %0d startup failed sb=%d state=%d ready=%d run=%d fatal=%d",
                            ID, sp_n, h_state, ready, s_run, s_fatal);
    end
endmodule
`default_nettype wire
