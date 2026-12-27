// dma_base: the real base die channel in the place of dma_flash, behind the same ports: rtl/hbf/hbf_channel.sv with the model of the core dies, as
// tb/hbf_client/hbf_side.sv puts them together (SIDE_CHAN). Here: power, reset and the registers that the firmware sets before the first command.
`default_nettype none
module dma_base #(
    parameter int PL_LG  = 5,
    parameter int BLK_LG = 4,
    parameter int LB_W   = 3,
    parameter int SPARES = 2
) (
    input  wire               clk,
    output logic              up,               // the channel takes commands
    input  wire  [31:0]       cfg_tr, cfg_tprog, cfg_terase,
    input  wire  [9:0]        cfg_rate,
    input  wire               cfg_keep,
    input  wire  [7:0]        cfg_max_units, cfg_max_prog, cfg_max_erase,
    input  wire  [9:0]        cfg_pfail_pm, cfg_shift_pm,       // of the core dies: programs that fail, pages whose read level has moved
    input  wire  [3:0]        ar_valid,
    output logic [3:0]        ar_ready,
    input  wire  [3:0][13:0]  ar_id,
    input  wire  [3:0][35:0]  ar_addr,
    input  wire  [3:0][7:0]   ar_len,
    input  wire  [3:0][8:0]   ar_user,
    output logic [3:0]        r_valid,
    input  wire  [3:0]        r_ready,
    output logic [3:0][13:0]  r_id,
    output logic [3:0][511:0] r_data,
    output logic [3:0][8:0]   r_user,
    input  wire  [3:0]        aw_valid,
    output logic [3:0]        aw_ready,
    input  wire  [3:0][66:0]  aw,
    input  wire  [3:0]        w_valid,
    output logic [3:0]        w_ready,
    input  wire  [3:0][511:0] w,
    output logic [3:0]        b_valid,
    output logic [3:0][25:0]  b_d
);
    logic             pwr_n = 1'b1, rst_n = 1'b1, sb_valid = 1'b0, sb_we = 1'b0, sb_ack, sb_err, run;
    logic [19:0]      sb_addr = '0;
    logic [31:0]      sb_wdata = '0, sb_rdata, q;
    logic [3:0][13:0] aw_id, b_id;
    logic [3:0][35:0] aw_addr;
    logic [3:0][7:0]  aw_len;
    logic [3:0][8:0]  aw_user, b_user;
    logic [3:0][5:0]  beat;
    logic [3:0]       w_last;
    always_comb for (int p = 0; p < 4; p++) begin
        {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} = aw[p];
        w_last[p] = beat[p] == '1;              // pages always go as a whole
        b_d[p]    = {b_id[p], b_user[p] != '0 ? 3'd2 : 3'd0, b_user[p]};
    end
    always_ff @(posedge clk) for (int p = 0; p < 4; p++) beat[p] <= !rst_n ? '0 : beat[p] + 6'(w_valid[p] && w_ready[p]);
    hbf_side #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(0), .EXPLICIT_RESET(1'b1)) u_side (
        .clk, .pwr_n, .rst_n, .cfg_tr(16'(cfg_tr)), .cfg_tr_blk('0), .cfg_tr_wl('0), .cfg_tprog, .cfg_ters(cfg_terase), .cfg_rber(32'd0), .cfg_shift_pm, .cfg_stall_pm('0), .cfg_pfail_pm,
        .bk_valid(1'b0), .bk_op('0), .bk_page('0), .bk_data('0), .cfg_lat('0), .cfg_rate,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_last(), .r_user,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data(w), .w_last, .b_valid, .b_ready('1), .b_id, .b_user,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio(1'b1), .sb_addr, .sb_wdata, .sb_rdata, .sb_err, .irq(), .tj(8'd100), .run, .senses(), .opens(), .sense_ns());

    // Like tb_hbf_top, allow uninitialized registers to see a reset clock.
    // A second synchronizer inside u_rd sees no falling edge if its parent
    // started at zero. Check the parent before that clock, then both stages
    // before enabling assertions again, well before power or reset release.
    wire [9:0] channel_resets = {u_side.u_ch.rst_route_n, u_side.u_ch.rst_rd_n,
        u_side.u_ch.rst_ctl_n, u_side.u_ch.rst_mgt_n, u_side.u_ch.rst_blk_n,
        u_side.u_ch.rst_boot_n, u_side.u_ch.rst_dat_n, u_side.u_ch.rst_top_n,
        u_side.u_ch.rst_mid_n, u_side.u_ch.rst_low_n};
    wire [5:0] read_resets = {u_side.u_ch.u_rd.rs_port, u_side.u_ch.u_rd.rs_dir,
        u_side.u_ch.u_rd.rs_dec, u_side.u_ch.u_rd.rs_top, u_side.u_ch.u_rd.rs_mid, u_side.u_ch.u_rd.rs_bot};
    initial begin
        #1;
        $assertoff;
        @(posedge clk);
        if (channel_resets !== '0) $fatal(1, "channel outside reset at first clock: %b", channel_resets);
        @(negedge clk);
        if (pwr_n || rst_n || {channel_resets, read_resets} !== '0) $fatal(1, "reset failed to propagate");
        $asserton;
        // Five cycles of hbf_rst_way followed by four inside hbf_rd_core.
        while (!rst_n) begin
            if ({channel_resets, read_resets} !== '0) $fatal(1, "reset lost before release");
            @(posedge clk);
        end
        for (int i = 1; i <= 9; i++) begin
            @(negedge clk);
            if (channel_resets !== {10{i >= 5}} || read_resets !== {6{i >= 9}})
                $fatal(1, "bad reset release at %0d: channel %b, reads %b", i, channel_resets, read_resets);
        end
        if ($test$plusargs("check_channel_reset")) begin
            $display("PASS channel reset");
            $finish;
        end
    end

    // registers, see tb/hbf_client/host.py
    task automatic access(input bit we, input logic [19:0] a, input logic [31:0] d);
        @(negedge clk) sb_valid = 1'b1; sb_we = we; sb_addr = a; sb_wdata = d;
        do @(posedge clk); while (!sb_ack);
        q = sb_rdata;
        if (sb_err) $fatal(1, "register %h refuses", a);
        @(negedge clk) sb_valid = 1'b0;
        repeat (2) @(posedge clk);
    endtask
    initial begin
        up = 1'b0;
        // Match tb_dma's asynchronous reset. A constant zero from time zero
        // can leave the reset pipeline random up to the first rising edge.
        #1;
        rst_n = 1'b0;
        pwr_n = 1'b0;
        repeat (20) @(posedge clk);
        @(negedge clk) pwr_n = 1'b1;
        repeat (20) @(posedge clk);
        @(negedge clk) rst_n = 1'b1;
        do begin repeat (100) @(posedge clk); access(0, 20'h10, '0); end while (!q[0]);          // BUCSTS.RDY
        if (q[1]) $fatal(1, "the core dies do not answer");
        access(1, 20'h330, 32'(5 << 8 | 3 << 4));                                                  // RDCFG: the base die repeats a failed read itself
        access(1, 20'h334, 32'(2 << 4) | 32'(cfg_keep));                                           // BLKCFG
        access(1, 20'h33C, 32'(cfg_max_erase) << 16 | 32'(cfg_max_prog) << 8 | 32'(cfg_max_units)); // WRCFG
        access(1, 20'h370, 32'h7FFF);
        access(0, 20'h0C, '0);
        access(1, 20'h0C, q & ~32'hC1 | 32'h41);                                                   // BUCC: commands are taken from now on
        repeat (100) @(posedge clk);
        if (!run) $fatal(1, "the channel does not run");
        up = 1'b1;
    end
endmodule
`default_nettype wire
