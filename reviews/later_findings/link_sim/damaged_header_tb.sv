// The receiver of the sideband in the PHY that was begun (ucie_sideband_rx), with the adapter's receiver and with the die's multiplexer behind it.
// One header that announces data loses this bit on the wire. Its data read like a packet of their own.
`timescale 1ns/1ps
module tb;
    import ucie_adapter_pkg::*;
    logic clk = 0, rst_n = 0, rx_data = 0, rx_en = 0;
    always #0.5 clk = ~clk;
    logic clock_seen, m_valid, a_vld, a_crd, o_err;
    logic [15:0] m_msg, m_info;
    logic [63:0] m_data;
    logic [31:0] a_cfg;
    ucie_sideband_rx phy (.clk, .rst_n, .rx_data, .rx_en, .clock_seen, .m_valid, .m_msg, .m_info, .m_data, .a_cfg, .a_vld, .a_crd, .o_err);
    // the same words to the multiplexer of the base die, and behind it to the adapter
    logic [31:0] m_cfg;  logic m_vld, m_crd, x_valid, x_bad, x_pop;  logic [63:0] x_head, x_data;
    hbf_sbreg_mux mux (.clk, .rst_n, .adp_on(1'b1), .a_lp_cfg('0), .a_lp_cfg_vld(1'b0), .a_pl_cfg_crd(), .a_pl_cfg(m_cfg), .a_pl_cfg_vld(m_vld), .a_lp_cfg_crd(m_crd),
        .r_lp_cfg(), .r_lp_cfg_vld(), .r_pl_cfg_crd(1'b0), .r_pl_cfg(a_cfg), .r_pl_cfg_vld(a_vld), .r_lp_cfg_crd(a_crd), .t_valid(1'b0), .t_head('0), .t_data('0), .t_done(),
        .x_valid, .x_head, .x_data, .x_pop, .x_bad);
    assign x_pop = x_valid;
    logic got_cap, cap_fits, got_own, own_num, got_want, got_req, got_rsp, got_wait, got_pm, got_parity, ev_bad;
    ucie_adapter_sb adp (.clk, .rst_n, .put_cap(1'b0), .put_want(1'b0), .put_req(1'b0), .put_rsp(1'b0), .put_wait(1'b0), .put_pmnak(1'b0), .put_parnak(1'b0),
        .got_cap, .cap_fits, .got_own, .own_num, .got_want, .got_req, .got_rsp, .got_wait, .got_pm, .got_parity, .ev_bad,
        .r_lp_cfg(), .r_lp_cfg_vld(), .r_pl_cfg_crd(1'b0), .r_pl_cfg(m_cfg), .r_pl_cfg_vld(m_vld), .r_lp_cfg_crd(m_crd));
    int n_err, n_req, n_rsp, n_bad, n_void, n_reg, n_words;
    logic [63:0] last_head;
    always @(posedge clk) if (rst_n) begin
        n_err += int'(o_err); n_req += int'(got_req); n_rsp += int'(got_rsp); n_bad += int'(ev_bad); n_void += int'(x_bad); n_words += int'(a_vld);
        if (x_valid && x_pop) begin n_reg++; last_head <= x_head; end
    end
    task automatic group(input logic [63:0] g);
        for (int i = 0; i < 64; i++) begin rx_data <= g[i]; rx_en <= 1'b1; @(posedge clk); end
        rx_en <= 1'b0;
        repeat (32) @(posedge clk);
    endtask
    task automatic show(input string what);
        repeat (60) @(posedge clk);
        $display("%-86s PHY drops %0d, hands over %0d words; multiplexer: void %0d, for the registers %0d (header %h); adapter: Req.Active %0d, damaged %0d",
                 what, n_err, n_words, n_void, n_reg, last_head, n_req, n_bad);
        {n_err, n_req, n_rsp, n_bad, n_void, n_reg, n_words} = '0; last_head <= '0;
    endtask
    // a register write of 64 bits as the NPU sends it, and what its data may look like
    function automatic logic [63:0] seal(input logic [61:0] h, input logic [63:0] d); return {^d, ^h, h}; endfunction
    logic [61:0] wr, wr32;
    logic [63:0] inner, req;
    initial begin
        wr = '0; wr[4:0] = 5'b01001; wr[21:14] = 8'hFF; wr[31:29] = 3'b001; wr[55:32] = 24'hF0_0200; wr[58:56] = 3'b100;
        wr32 = '0; wr32[4:0] = 5'b00000; wr32[21:14] = 8'h0F; wr32[31:29] = 3'b001; wr32[55:32] = 24'hF0_0014; wr32[58:56] = 3'b100;   // a sound read of register 14h
        inner = seal(wr32, '0);
        req   = sb_header(SB_MSG, SB_REQ, SB_SUB_ACTIVE, '0, '0);
        n_err = 0; n_req = 0; n_rsp = 0; n_bad = 0; n_void = 0; n_reg = 0; n_words = 0; last_head = '0;
        repeat (5) @(posedge clk);
        rst_n <= 1'b1;
        repeat (40) @(posedge clk);
        group(seal(wr, inner)); group(inner);                    show("write of 64 bits, sound");
        group(seal(wr, inner) ^ 64'h1); group(inner);            show("the same, header has lost the bit data-follow; the data read like a register read");
        group(seal(wr, req) ^ 64'h1); group(req);                show("the same with data that read like Req.Active");
        group(seal(wr, 64'h1234) ^ 64'h1); group(64'h1234);      show("the same with a small number as data");
        $finish;
    end
endmodule
