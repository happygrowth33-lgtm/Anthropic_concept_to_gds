`timescale 1ns/1ps
`default_nettype none
module distributed_stack import connected_pkg::*; #(parameter int ID=0, N=16) (
    input wire clk, rst_n,
    input req_t [3:0] req,
    output logic [3:0] take,
    output rsp_t [3:0] rsp,
    input wire [3:0] accept,
    input wire mem_w, mem_r,
    output wire mem_wr, mem_rr, mem_dv,
    input wire [14:0] mem_wa, mem_ra,
    input wire [2047:0] mem_wd,
    output wire [2047:0] mem_rd,
    output logic [N-1:0][31:0] returns,
    output logic opened
);
    logic por_n = 0, resetsb_n = 0, resetbd_n = 1, vdd_ok = 0;
    logic h_sb_rst_n = 0;
    logic [N-1:0] h_mb_rst_n = '0, h_adp_rst_n = '0, h_link_rst_n = '0, h_adp_on = '0;
    wire ready, phy_sb_rst_n;
    wire [N-1:0] h_ready, h_down, h_error, s_run, s_fatal;
    wire [N-1:0][3:0] h_state;
    logic [N-1:0] sr_go = '0;
    logic sr_we = 0, sr_mmio = 0;
    logic [19:0] sr_addr = 0;
    logic [63:0] sr_wdata = 0;
    wire [N-1:0][15:0] sp_n;
    wire [N-1:0][2:0] sp_status;
    wire [N-1:0][63:0] sp_data;
    req_t [N-1:0][3:0] ar;
    wire rsp_t [N-1:0][3:0] r;
    wire [N-1:0][3:0] ar_take, wr_take, wr_rdy, wr_done;
    logic [N-1:0][3:0] r_take, wr_req, wr_v;
    wire [N-1:0][3:0][25:0] wr_rsp;
    wire [3:0] aw_valid, w_valid;
    wire [3:0][66:0] aw;
    wire [3:0][511:0] w;
    wire [N-1:0][3:0][66:0] wr_addr = {N{aw}};
    wire [N-1:0][3:0][511:0] wr_payload = {N{w}};
    logic [N-1:0] running = '1;
    wire [N-1:0] pkg_clk = {N{clk}} & running;
    tb_die #(.STACK_ID(ID), .NCH(N), .PL_LG(4), .BLK_LG(4), .LB_W(2), .SPARES(2),
             .BOOT_LIMIT(200_000), .STAGES(4)) stack (
        .pkg_clk, .req(ar), .take(ar_take), .rsp(r), .accept(r_take),
        .wr_req, .wr_v, .wr_addr, .wr_payload, .wr_take, .wr_rdy, .wr_done, .wr_rsp,
        .ref_half(16'd2500), .l_half({N{16'd500}}), .por_n, .resetsb_n, .resetbd_n, .vdd_ok,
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

    wire dma_w, dma_r, dma_wr, dma_rr, dma_dv, loaded;
    wire [24:0] dma_wa, dma_ra;
    wire [2047:0] dma_wd, dma_rd;
    store #(.ID(ID)) hbm (.*);
    logic cp_valid = 0;
    logic [75:0] cp_d;
    wire cp_ready, dn_valid, er_valid;
    wire [7:0] dn_tag;
    wire [3:0] dn_err;
    int target = 0, span, owned;
    logic booted = 0;
    dma_dut #(.PL_LG(4), .BLK_LG(4)) dma (
        .clk, .rst_n, .cm_v('0), .cm_op('0), .cm_d('0),
        .cp_valid, .cp_ready, .cp_d, .win_open('0), .win_close_in('0),
        .share(8'd255), .cu_busy('0), .cfg_t_prog(16'd104), .cfg_t_erase(16'd80),
        .cfg_t_read('0), .cfg_open(8'd64), .cfg_erases(8'd16), .cfg_lo(25'd8192), .cfg_hi(25'd1048576),
        .dn_valid, .dn_tag, .dn_err, .er_valid, .cfg_ring(14'd4320),
        .cfg_grps({6'd16,6'd20}), .cfg_units({7'd5,7'd8}), .cfg_pad({6'd48,6'd32}),
        .cfg_pages({16'd12,16'd23}), .ar_ready('0), .r_valid('0), .r_id('0), .r_data('0), .r_user('0),
        .aw_valid, .aw_ready(wr_take[target] & {4{running[target]}}), .aw, .w_valid,
        .w_ready(wr_rdy[target] & {4{running[target]}}), .w,
        .b_valid(wr_done[target] & {4{running[target]}}), .b(wr_rsp[target]), .cfg_err('0),
        .hw_valid(dma_w), .hw_ready(dma_wr), .hw_addr(dma_wa), .hw_data(dma_wd),
        .hr_valid(dma_r), .hr_ready(dma_rr), .hr_addr(dma_ra), .hd_valid(dma_dv), .hd_data(dma_rd));
    always_comb begin
        wr_req = '0;
        wr_v = '0;
        wr_req[target] = aw_valid;
        wr_v[target] = w_valid;
    end

    // Each group of four pages stays together on one channel. Die 0 owns
    // layers 0 and 2, and die 1 owns layer 1. Engine addresses are global.
    function automatic int compact(input int page);
        return page < span ? page : page - span;
    endfunction
    always_comb begin
        ar = '0;
        r_take = '0;
        take = '0;
        rsp = '0;
        for (int p = 0; p < 4; p++) begin
            automatic int a = compact(int'(req[p].addr[35:12]));
            automatic int ch = (a / 4) % N;
            if (opened && req[p].valid) begin
                ar[ch][p] = req[p];
                ar[ch][p].addr[35:12] = 24'((a / (4*N))*4 + p);
                take[p] = running[ch] && ar_take[ch][p];
            end
            for (int c = 0; c < N; c++) if (!rsp[p].valid && running[c] && r[c][p].valid) begin
                rsp[p] = r[c][p];
                r_take[c][p] = accept[p];
            end
        end
    end
    always @(posedge clk) if (rst_n) begin
        if (er_valid) $fatal(1, "stack %0d DMA error", ID);
        if (booted && (!(&h_ready) || (|h_down) || (|h_error) || (|s_fatal) || !(&s_run)))
            $fatal(1, "stack %0d lost service", ID);
        for (int p = 0; p < 4; p++) if (req[p].valid && take[p]) begin
            if ((int'(req[p].addr[35:12])/span == 1) != (ID >= 2))
                $fatal(1, "stack %0d wrong layer address %h", ID, req[p].addr);
        end
    end
    // Freeze idle flash channels between transactions in this functional
    // test. The two ends of a channel always see the same clock edges.
    for (genvar c=0; c<N; c++) begin : channel
        int pending;
        logic [7:0] tail;
        logic [3:0] start, finish, wake;
        for (genvar p=0; p<4; p++) begin
            assign wake[p] = ar[c][p].valid;
            assign start[p] = ar[c][p].valid && ar_take[c][p] && running[c];
            assign finish[p] = r[c][p].valid && r_take[c][p] && r[c][p].last;
        end
        always_ff @(posedge clk) begin
            if (!rst_n) begin
                pending <= 0;
                returns[c] <= 0;
                tail <= '1;
            end else begin
                pending <= pending + $countones(start) - $countones(finish);
                returns[c] <= returns[c] + $countones(finish);
                if (pending < 0) $fatal;
                if (!booted || (!opened && target == c) || pending != 0 || |wake) tail <= 8'd96;
                else if (tail != 0) tail <= tail - 1'b1;
            end
        end
        always @(negedge clk)
            running[c] <= !booted || (!opened && target == c) || pending != 0 || |wake || tail != 0;
    end

    task automatic sideband(input bit mmio, we, input logic [19:0] addr, input logic [63:0] data);
        logic [N-1:0][15:0] old;
        logic [N-1:0] mask, answered;
        int ticks;
        mask = mmio ? '1 : N'(1);
        ticks = 0;
        @(negedge clk);
        old = sp_n;
        sr_mmio = mmio;
        sr_we = we;
        sr_addr = addr;
        sr_wdata = data;
        sr_go = sr_go ^ mask;
        do begin
            @(negedge clk);
            for (int i=0; i<N; i++) answered[i] = sp_n[i] != old[i];
            if (++ticks == 25000) $fatal(1, "stack %0d sideband %h timeout", ID, addr);
        end while ((answered & mask) != mask);
        for (int i=0; i<N; i++) if (mask[i] && sp_status[i] != 0)
            $fatal(1, "stack %0d ch %0d sideband %h failed %d", ID, i, addr, sp_status[i]);
        repeat (20) @(negedge clk);
    endtask
    initial begin
        int size, count;
        if (!$value$plusargs("size0=%d", size)) $fatal;
        span = size / 3;
        owned = span * ((ID < 2) ? 2 : 1);
        opened = 0;
        #100 por_n = 1;
        #300 resetsb_n = 1;
        h_sb_rst_n = 1;
        while (!phy_sb_rst_n) @(negedge clk);
        #500 vdd_ok = 1;
        #500 sideband(0, 1, 20'h240, 1);
        resetbd_n = 0;
        #1000 resetbd_n = 1;
        h_adp_rst_n = '1;
        h_link_rst_n = '1;
        #50 h_adp_on = '1;
        #50 h_mb_rst_n = '1;
        while (!(&h_ready && !(|h_down) && h_state == {N{4'd1}} && ready && &s_run)) @(negedge clk);
        sideband(1, 1, 20'h330, 'h530);
        sideband(1, 1, 20'h334, 'h21);
        sideband(1, 1, 20'h33C, 'h108040);
        sideband(1, 1, 20'h370, 'h7fff);
        sideband(1, 0, 20'h00C, 0);
        sideband(1, 1, 20'h00C, (sp_data[0] & ~64'hff00c1) | 64'h40041);
        #100;
        sideband(1, 0, 20'h00C, 0);
        for (int c=0; c<N; c++) if (!sp_data[c][0]) $fatal(1, "stack %0d ch %0d disabled", ID, c);
        booted = 1;
        $display("STACK %0d %0d channels booted at %0t", ID, N, $time);
        while (!loaded) @(negedge clk);
        for (int c=0; c<N; c++) begin
            target = c;
            count = 4*((owned/4 + N-1-c)/N);
            repeat (8) @(negedge clk);
            cp_d = {8'(c), 3'b001, 24'd0, 25'(131072 + c*32768), 16'(count)};
            cp_valid = 1;
            do @(posedge clk); while (!cp_ready);
            @(negedge clk);
            cp_valid = 0;
            do @(negedge clk); while (!dn_valid);
            if (dn_err || dn_tag != 8'(c)) $fatal(1, "stack %d ch %d error %x tag %d", ID,c,dn_err,dn_tag);
            $display("STACK %d ch %d DMA pages %d at %t", ID,c,count,$time);
            $fflush();
            repeat (32) @(negedge clk);
        end
        opened = 1;
    end
    initial begin
        // The larger image programs 1,536 pages per stack on die 0.
        // Keep this bound below the 3 ms end-to-end test timeout.
        #2_400_000;
        if (!opened) $fatal(1, "stack %0d failed target=%0d sb=%d state=%h ready=%b run=%b fatal=%b",
                            ID, target, sp_n[0], h_state, ready, s_run, s_fatal);
    end
endmodule
`default_nettype wire
