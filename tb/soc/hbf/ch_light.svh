    // What tb_mcu_die has in place of the inside of hbf_base_die_ch (small.py puts it behind the ports of the real one): the end of the processor's wires with a
    // few registers, and the host's way to the always-on registers. Everything between here and the pins is the real die.
    // The bench talks to it over the wires of the PHY, so the channel learns its number from the pins:
    //   r_pl_cfg [4:0] number, [7] a constant in place of the number, [8] run, [9] fatal, [10] interrupt;  r_pl_data [0] request, [1] write, [13:2] address, [45:14] data;  r_lp_data [0] done, [32:1] data
    logic        rst_sb_n, rst_ch_n, l_ch, sv, sa, sw, se;
    logic [19:0] sadr;
    logic [31:0] sd, sq, scratch, h_q;
    logic [2:0]  n;
    logic        h_done;
    hbf_sync_rst u_rst_sb (.clk(lclk), .arst_n(sb_rst_n), .srst_n(1'b1),     .rst_n(rst_sb_n));
    hbf_sync_rst u_rst_ch (.clk(lclk), .arst_n(sb_rst_n), .srst_n(ch_rst_n), .rst_n(rst_ch_n));
    hbf_sync     u_on_ch  (.clk(lclk), .rst_n(rst_ch_n),  .d(ch_on),         .q(l_ch));
    hbf_sync_req #(.QW(45), .AW(32)) u_aq (.s_clk(lclk), .s_rst_n(rst_sb_n), .s_valid(r_pl_data[0]), .s_q({r_pl_data[1], r_pl_data[13:2], r_pl_data[45:14]}), .s_done(h_done), .s_a(h_q),
        .d_clk(refclk), .d_rst_n(aon_rst_n), .d_valid(aq_valid), .d_q({aq_we, aq_addr, aq_wdata}), .d_ack(aq_ack), .d_a(aq_rdata));
    hbf_mcu_ch #(.CSR_LIMIT(1000)) u_mcu (.refclk, .aon_rst_n, .dn(mcu_dn), .up(mcu_up), .lclk, .rst_n(rst_sb_n), .ch_on(l_ch), .irq(r_pl_cfg[10]),
        .h_valid(1'b0), .h_ack(), .h_we(1'b0), .h_mmio(1'b0), .h_addr('0), .h_wdata('0), .h_rdata(), .h_err(),
        .sb_valid(sv), .sb_ack(sa), .sb_we(sw), .sb_mmio(), .sb_addr(sadr), .sb_wdata(sd), .sb_rdata(sq), .sb_err(se));
    always_ff @(posedge lclk or negedge rst_sb_n)
        if (!rst_sb_n) begin
            {sa, se, n, scratch, sq} <= '0;
        end else begin
            sa <= sv && !sa && n == 3'd5;
            n  <= sv && !sa ? n + 1'b1 : '0;
            if (sv && !sa && n == 3'd5) begin
                sq <= sw ? '0 : sadr[17:0] == 18'h3F8 ? scratch : {4'hA, 3'd0, r_pl_cfg[7] ? 5'd0 : r_pl_cfg[4:0], sadr};
                if (sw && sadr[17:0] == 18'h3F8) scratch <= sd;
            end
        end
    assign part_rst_n = {ch_rst_n, link_rst_n, adp_rst_n};
    assign {rq_valid, rq_type, quiet, stopped, tables_ok, awake, cattrip, light, shutdown} = {1'b0, 2'b00, 1'b1, 1'b0, l_ch, ch_rst_n, 3'b000};
    assign run       = l_ch && r_pl_cfg[8];
    assign fatal     = r_pl_cfg[9];
    assign r_lp_data = 2048'({h_q, h_done});
    assign {r_lp_valid, r_lp_irdy, r_lp_state_req, r_lp_stallack, r_lp_clk_ack, r_lp_wake_req, r_lp_linkerror, r_lp_cfg, r_lp_cfg_vld, r_lp_cfg_crd} = '0;
    assign {nc_valid, nc_op, nc_plane, nc_row, nc_lvl, nd_valid, nd_plane, nd_beat, nd_free, ni_valid, ni_plane, ni_beat, ni_data, pins_clk, pins_rst_n} = '0;
endmodule
`default_nettype wire
