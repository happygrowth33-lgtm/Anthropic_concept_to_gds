// The PHY model of the die bench (tb/hbf_die/phy_model.sv) with today's hbf_sbreg (multiplexer) and the receiver of the adapter behind it, at the side of
// the base die: how long after the last word of the sideband does the RDI become Active again, and does an answer from before the Retrain count then?
`timescale 1ns/1ps
`default_nettype none
module tb;
    import ucie_adapter_pkg::*;
    logic clk = 1'b0;
    always #0.5 clk = !clk;
    logic [1:0]       rst_n = '0, stallack = '0, vld = '0, pl_vld, pl_crd, stallreq;
    logic [1:0][31:0] cfg = '0, pl_cfg;
    logic [1:0][3:0]  req = '0, sts;
    logic             retrain = 1'b0, crd1;
    logic [15:0]      sb_lat = 16'd200;
    phy_model u_phy (.clk, .sb_rst_n(rst_n), .mb_rst_n(rst_n), .cfg_lat(8'd10), .cfg_trdy_pm('0), .cfg_err('0), .bad_go('0), .cfg_sb_lat(sb_lat), .cfg_sb_lose('0), .cfg_sb_err('0),
        .cfg_drop_irq(1'b0), .do_retrain(retrain), .do_linkerror(1'b0), .inj_go(1'b0), .inj_d('0), .inj_n('0), .log_n(), .log_i('0), .log_q(), .n_sb(), .n_flits(), .n_crd(), .active(), .state(),
        .lp_valid('0), .lp_irdy('0), .lp_data('0), .pl_trdy(), .pl_valid(), .pl_data(), .pl_error(), .lp_state_req(req), .pl_state_sts(sts), .pl_inband_pres(), .lp_linkerror('0),
        .pl_trainerror(), .pl_stallreq(stallreq), .lp_stallack(stallack), .pl_clk_req(), .lp_clk_ack('1), .lp_wake_req('1), .pl_wake_ack(),
        .lp_cfg(cfg), .lp_cfg_vld(vld), .pl_cfg_crd(pl_crd), .pl_cfg, .pl_cfg_vld(pl_vld), .lp_cfg_crd({crd1, 1'b0}));

    logic [31:0] a_pl_cfg;
    logic        a_pl_vld, a_lp_crd, got_rsp;
    hbf_sbreg u_reg (.clk, .rst_n(rst_n[1]), .adp_on(1'b1), .ch_on(1'b1), .a_lp_cfg('0), .a_lp_cfg_vld(1'b0), .a_pl_cfg_crd(), .a_pl_cfg, .a_pl_cfg_vld(a_pl_vld), .a_lp_cfg_crd(a_lp_crd),
        .r_lp_cfg(), .r_lp_cfg_vld(), .r_pl_cfg_crd(1'b0), .r_pl_cfg(pl_cfg[1]), .r_pl_cfg_vld(pl_vld[1]), .r_lp_cfg_crd(crd1),
        .sb_valid(), .sb_ack(1'b0), .sb_we(), .sb_mmio(), .sb_addr(), .sb_wdata(), .sb_rdata('0), .sb_err(1'b0), .ao_valid(1'b0), .ao_ack(), .ao_we(1'b0), .ao_addr('0), .ao_wdata('0), .ao_rdata(),
        .aq_valid(), .aq_ack(1'b0), .aq_we(), .aq_addr(), .aq_wdata(), .aq_rdata('0), .irq(1'b0), .lk_stat('0), .ev_bad());
    ucie_adapter_sb u_sb (.clk, .rst_n(rst_n[1]), .put_cap(1'b0), .put_want(1'b0), .put_req(1'b0), .put_rsp(1'b0), .put_wait(1'b0), .put_pmnak(1'b0), .put_parnak(1'b0),
        .got_cap(), .cap_fits(), .got_own(), .own_num(), .got_want(), .got_req(), .got_rsp, .got_wait(), .got_pm(), .got_parity(), .ev_bad(),
        .r_lp_cfg(), .r_lp_cfg_vld(), .r_pl_cfg_crd(1'b0), .r_pl_cfg(a_pl_cfg), .r_pl_cfg_vld(a_pl_vld), .r_lp_cfg_crd(a_lp_crd));
    // the same receiver directly at the pins, as in tb/ucie/adapter
    logic got_direct;
    ucie_adapter_sb u_direct (.clk, .rst_n(rst_n[1]), .put_cap(1'b0), .put_want(1'b0), .put_req(1'b0), .put_rsp(1'b0), .put_wait(1'b0), .put_pmnak(1'b0), .put_parnak(1'b0),
        .got_cap(), .cap_fits(), .got_own(), .own_num(), .got_want(), .got_req(), .got_rsp(got_direct), .got_wait(), .got_pm(), .got_parity(), .ev_bad(),
        .r_lp_cfg(), .r_lp_cfg_vld(), .r_pl_cfg_crd(1'b0), .r_pl_cfg(pl_cfg[1]), .r_pl_cfg_vld(pl_vld[1]), .r_lp_cfg_crd());

    int   now = 0, t_word = 0, t_up = 0, n_old = 0, n_direct = 0, n = 0, gap_min = 1000, gap_max = 0;
    logic up = 1'b0, armed = 1'b0;                      // up: as in ucie_adapter_lsm.sv:114, where got_rsp counts only with it
    always @(posedge clk) begin
        now <= now + 1;
        stallack <= stallreq;
        up <= sts[1] == ST_ACTIVE;
        if (pl_vld[1]) t_word <= now;
        if (armed && got_rsp && up)    n_old    <= n_old + 1;
        if (armed && got_direct && up) n_direct <= n_direct + 1;
    end
    task automatic send(input logic [127:0] d, input int words);
        for (int i = 0; i < words; i++) begin vld[0] = 1'b1; cfg[0] = d[32 * i +: 32]; @(negedge clk); end
        vld[0] = 1'b0;
    endtask
    task automatic bring_up;
        req = '0; repeat (20) @(negedge clk); req = {2{ST_ACTIVE}};
        while (sts[1] != ST_ACTIVE) @(negedge clk);
    endtask
    logic [63:0] rsp, caps;
    initial begin
        rsp  = sb_header(SB_MSG, SB_RSP, SB_SUB_ACTIVE, '0, '0);
        caps = sb_header(SB_MSG_DATA, SB_ADVCAP, SB_SUB_CAP, '0, CAP_NEEDED);
        repeat (10) @(negedge clk);
        rst_n = '1;
        bring_up();
        for (int kind = 0; kind < 2; kind++) begin
            n_old = 0; n_direct = 0; n = 0; gap_min = 1000; gap_max = 0;
            sb_lat = kind == 0 ? 16'd200 : 16'd119;     // below 120 the model delivers packets one directly behind the other
            for (int k = 0; k < 200; k++) begin
                retrain = 1'b1; @(negedge clk); retrain = 1'b0;
                while (sts[1] == ST_ACTIVE) @(negedge clk);
                repeat (10) @(negedge clk);
                armed = 1'b1;
                if (kind == 1) send({CAP_NEEDED, caps}, 4);      // a long message of the adapter directly in front
                send({64'd0, rsp}, 2);                  // the old answer: handed to the PHY while the RDI is down
                bring_up();
                if (now - t_word < gap_min) gap_min = now - t_word;
                if (now - t_word > gap_max) gap_max = now - t_word;
                n++;
                repeat (60) @(negedge clk);
                armed = 1'b0;
            end
            $display("%s: %0d Retrains, Active %0d to %0d cycles after the last word; the old answer counts behind the multiplexer in %0d, directly at the pins in %0d",
                     kind == 0 ? "answer alone" : "answer behind the capabilities", n, gap_min, gap_max, n_old, n_direct);
        end
        $finish;
    end
endmodule
`default_nettype wire
