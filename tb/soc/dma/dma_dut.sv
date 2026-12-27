// dma_dut: what stands between the two memories in tb_dma: the strip, its readers and chan_port with the DMA.
//   OLD_STRIP  the strip as it was before the DMA (old.py), it takes no commands
//   LOCK       both beside each other, the outputs compared in every cycle; the DMA gets no commands
//   DMA_BEH    no strip, a description of the DMA without any circuit (dma_beh.sv), to check the bench itself
//   LINK       with both ends of the link between the dies (dma_link.sv); without it the read lanes stand at the AXI ports of the flash themselves
`default_nettype none
module dma_dut import eng_pkg::*; #(
    parameter int PL_LG = 5, BLK_LG = 3, SLOT_LG = 6, ROWS = 4, HA_W = 13, PART_LG = 5
) (
    input  wire               clk, rst_n,
    input  wire               cm_v,
    input  wire  [1:0]        cm_op,
    input  wire  [CM_W-1:0]   cm_d,
    output logic [EV_W-1:0]   ev,
    input  wire               cp_valid,
    output logic              cp_ready,
    input  wire  [75:0]       cp_d,
    input  wire               win_open,
    input  wire  [15:0]       win_close_in,
    input  wire  [7:0]        share,
    input  wire               cu_busy,          // a word of the store is on the wires up in this cycle, the copies have to wait
    input  wire  [15:0]       cfg_t_prog, cfg_t_erase, cfg_t_read,
    input  wire  [7:0]        cfg_open, cfg_erases,
    input  wire  [24:0]       cfg_lo, cfg_hi,
    output logic              dn_valid,
    output logic [7:0]        dn_tag,
    output logic [3:0]        dn_err,
    output logic              er_valid,
    output logic [21:0]       er_page,
    output logic [1:0]        er_lane,
    output logic [3:0]        er_code,
    input  wire  [HA_W:0]     cfg_ring,
    input  wire  [1:0][5:0]   cfg_grps, cfg_pad,
    input  wire  [1:0][6:0]   cfg_units,
    input  wire  [1:0][15:0]  cfg_pages,
    output logic [3:0]        ar_valid,
    input  wire  [3:0]        ar_ready,
    output logic [3:0][13:0]  ar_id,
    output logic [3:0][35:0]  ar_addr,
    output logic [3:0][7:0]   ar_len,
    output logic [3:0][8:0]   ar_user,
    input  wire  [3:0]        r_valid,
    output logic [3:0]        r_ready,
    input  wire  [3:0][13:0]  r_id,
    input  wire  [3:0][511:0] r_data,
    input  wire  [3:0][8:0]   r_user,
    output logic [3:0]        aw_valid,
    input  wire  [3:0]        aw_ready,
    output logic [3:0][66:0]  aw,
    output logic [3:0]        w_valid,
    input  wire  [3:0]        w_ready,
    output logic [3:0][511:0] w,
    input  wire  [3:0]        b_valid,
    input  wire  [3:0][25:0]  b,
    input  wire  [31:0]       cfg_err,          // LINK: damaged flits
    output logic              link_up,
    output logic              hw_valid,
    input  wire               hw_ready,
    output logic [24:0]       hw_addr,
    output logic [2047:0]     hw_data,
    output logic              hr_valid,
    input  wire               hr_ready,
    output logic [24:0]       hr_addr,
    input  wire               hd_valid,
    input  wire  [2047:0]     hd_data,
    output logic              st_v,             // a word goes into the staging
    output logic [2047:0]     st_d,
    output logic [3:0]        lost_v,           // a lane has given a page up
    output logic [3:0][25:0]  lost_d            // {status, page of the lane}
);
`ifndef LINK
    logic [3:0]        wr_v, wr_fa, wr_fw;
    logic [3:0][128:0] wr;
    assign link_up = 1'b1;
    for (genvar p = 0; p < 4; p++) begin : host_wr                      // a part of npu_link_host
        npu_host_wr u_hw (.clk, .rst_n, .v(wr_v[p]), .a(wr[p][128]), .d(wr[p][127:0]), .free_a(wr_fa[p]), .free_w(wr_fw[p]),
            .aw_valid(aw_valid[p]), .aw_ready(aw_ready[p]), .aw(aw[p]), .w_valid(w_valid[p]), .w_ready(w_ready[p]), .w(w[p]));
    end
`endif
`ifdef DMA_BEH
    assign {ev, st_v, st_d, lost_v, lost_d} = '0;
    assign r_ready = '1;
    dma_beh #(.PL_LG(PL_LG), .BLK_LG(BLK_LG)) u_dma (.*);
`else
    localparam int NCH = 2, CF_W = HA_W + 1 + 1 + 12 + 14 + 12 + 32 + 18 + NQ*XB_W;
    logic [CF_W-1:0]   cfg;
    logic [3:0]        l_v;
    logic [3:0][511:0] l_d;
    logic [135:0]      um;
    logic [327:0]      dm;
    assign cfg     = {cfg_ring, 1'b0, cfg_grps, cfg_units, cfg_pad, cfg_pages, 18'd0, (NQ*XB_W)'(0)};
`ifndef LINK
    logic [3:0][1:0]   wr_free;
    logic [3:0]        e_v;
    logic [3:0][26:0]  e;
    assign r_ready = '1;
    always_comb for (int p = 0; p < 4; p++) begin
        lost_v[p]  = e_v[p] && e[p][26];
        lost_d[p]  = e[p][25:0];
        wr_free[p] = {wr_fw[p], wr_fa[p]};
    end
`endif
    // what the strip has besides, the same for the old and the new one
`define STRIP_REST .ch_i('0), .ch_o(), .last_i(1'b1), .last_o(), .clk_f(), .rst_f_n(), .cfg_o(), \
        .dn_v_i('0), .dn_row_i('0), .dn_addr_i('0), .dn_data_i('0), .cm_v_i(cm_v), .cm_op_i(cm_op), .cm_d_i(cm_d), .up_v_o(), .up_q_o(), .up_row_o(), .up_addr_o(), .up_data_o(), \
        .dn_v_o(), .dn_row_o(), .dn_addr_o(), .dn_data_o(), .cm_v_o(), .cm_op_o(), .cm_d_o(), .up_v_i('0), .up_q_i('0), .up_row_i('0), .up_addr_i('0), .up_data_i('0), .ev_i('0), \
        .pw_valid(), .pw_ready(1'b1), .pw_addr(), .pw_data(), .pr_valid(), .pr_ready(1'b1), .pr_addr(), .pd_valid(1'b0), .pd_data('0), \
        .o_valid(), .o_ready(1'b1), .o_token(), .o_index(), .o_last(), .o_data(), .ev_tile()
`ifdef OLD_STRIP
    logic [3:0]        lb;
    logic [23:0]       s_hwa, s_hra;
    assign {hw_addr, hr_addr} = {1'b0, s_hwa, 1'b0, s_hra};
    assign {cp_ready, dn_valid, dn_tag, dn_err, er_valid, er_page, er_lane, er_code} = '0;
    assign um = 136'(lb);
    old_npu_rd_core #(.BANK_LG(PL_LG-2), .SLOT_LG(SLOT_LG)) u_rd (.clk, .rst_n, .lc(dm[39:0]), .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_id, .r_data, .r_user,
        .l_v, .l_d, .lb, .wr_v, .wr, .wb_v(b_valid), .wb(b), .wr_free, .ev_v(e_v), .ev(e));
    old_npu_strip #(.NCH(NCH), .ROWS(ROWS), .PART_LG(PART_LG), .HA_W(HA_W)) u_strip (.clk, .rst_n, `STRIP_REST, .cfg_i(cfg), .ev_o(ev),
        .ul_v_i(l_v), .ul_d_i(l_d), .um_i(um), .dl_v_o(), .dl_d_o(), .dm_o(dm),
        .hw_valid, .hw_ready, .hw_addr(s_hwa), .hw_data, .hr_valid, .hr_ready, .hr_addr(s_hra), .hd_valid, .hd_data);
`else
    logic              s_hwv, s_hwr, s_hrv, s_hrr, s_hdv, fw_valid, fw_ready, cu_ready;
    logic [23:0]       s_hwa, s_hra;
    logic [2047:0]     s_hwd, s_hdd;
    logic [2:0]        cu_k, cu_s;
    logic [127:0]      cu_d;
    logic [7:0]        cs;
    logic              cu_free;
    assign cu_ready = cu_free && !cu_busy;
    assign cu_s     = cu_busy ? '0 : cu_k;
`ifdef LINK
    dma_link u_link (.clk, .rst_n, .cfg_err, .up(link_up), .l_v, .l_d, .um, .lc(dm[39:0]), .cu_k(dm[42:40]), .cu_d(dm[170:43]), .lost_v, .lost_d,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user, .aw_valid, .aw_ready, .aw, .w_valid, .w_ready, .w, .b_valid, .b);
`else
    logic [3:0]        lb;
    logic [7:0]        cs_f;
    assign um = 136'({cs_f, lb});
    npu_rd_core #(.BANK_LG(PL_LG-2), .SLOT_LG(SLOT_LG)) u_rd (.clk, .rst_n, .lc(dm[39:0]), .cu_k(dm[42:40]), .cu_d(dm[170:43]), .cs(cs_f), .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid, .r_id, .r_data, .r_user, .l_v, .l_d, .lb, .wr_v, .wr, .wb_v(b_valid), .wb(b), .wr_free, .ev_v(e_v), .ev(e));
`endif
    // A single strip is the first and last station. Zero disables the lookahead limit.
    npu_strip #(.NCH(NCH), .ROWS(ROWS), .PART_LG(PART_LG), .HA_W(HA_W)) u_strip (.clk, .rst_n, `STRIP_REST,
        .cfg_i({2'b00, cfg}), .gn_i(1'b0), .gn_o(), .ev_o(ev),
        .ul_v_i(l_v), .ul_d_i(l_d), .um_i(um), .dl_v_o(), .dl_d_o(), .dm_o(dm),
        .hw_valid(s_hwv), .hw_ready(s_hwr), .hw_addr(s_hwa), .hw_data(s_hwd), .hr_valid(s_hrv), .hr_ready(s_hrr), .hr_addr(s_hra), .hd_valid(s_hdv), .hd_data(s_hdd),
        .fw_valid, .fw_ready, .cu_k(cu_s), .cu_d, .cu_ready(cu_free), .cs);
`ifdef LOCK
    logic [3:0]        x_l_v, x_lb, x_arv;
    logic [3:0][511:0] x_l_d;
    logic [3:0][35:0]  x_ara;
    logic [3:0][8:0]   x_aru;
    logic [327:0]      x_dm;
    logic [EV_W-1:0]   x_ev;
    logic              x_hwv, x_hrv, x_stv;
    logic [23:0]       x_hwa, x_hra;
    logic [2047:0]     x_hwd;
    int                same = 0;
    old_npu_rd_core #(.BANK_LG(PL_LG-2), .SLOT_LG(SLOT_LG)) x_rd (.clk, .rst_n, .lc(x_dm[39:0]), .ar_valid(x_arv), .ar_ready, .ar_id(), .ar_addr(x_ara), .ar_len(), .ar_user(x_aru), .r_valid, .r_id, .r_data, .r_user,
        .l_v(x_l_v), .l_d(x_l_d), .lb(x_lb), .wr_v(), .wr(), .wb_v('0), .wb('0), .wr_free('0), .ev_v(), .ev());
    old_npu_strip #(.NCH(NCH), .ROWS(ROWS), .PART_LG(PART_LG), .HA_W(HA_W)) x_strip (.clk, .rst_n, `STRIP_REST, .cfg_i(cfg), .ev_o(x_ev),
        .ul_v_i(x_l_v), .ul_d_i(x_l_d), .um_i(136'(x_lb)), .dl_v_o(), .dl_d_o(), .dm_o(x_dm),
        .hw_valid(x_hwv), .hw_ready, .hw_addr(x_hwa), .hw_data(x_hwd), .hr_valid(x_hrv), .hr_ready, .hr_addr(x_hra), .hd_valid, .hd_data);
    assign x_stv = x_strip.i_go;
    always @(negedge clk) if (rst_n) begin          // in every cycle the same, at the flash and at the HBM port
        same++;
        if ({ar_valid, ev, hw_valid, hr_valid, st_v, wr_v} !== {x_arv, x_ev, x_hwv, x_hrv, x_stv, 4'd0}) $fatal(1, "%0d: a valid bit differs from the old strip", same);
        for (int p = 0; p < 4; p++) if (ar_valid[p] && {ar_addr[p], ar_user[p]} !== {x_ara[p], x_aru[p]}) $fatal(1, "%0d: an address for the flash differs from the old strip", same);
        if (hw_valid && {hw_addr, hw_data} !== {1'b0, x_hwa, x_hwd}) $fatal(1, "%0d: a word for HBM differs from the old strip", same);
        if (hr_valid && hr_addr !== {1'b0, x_hra}) $fatal(1, "%0d: a read of HBM differs from the old strip", same);
        // the other outputs of the strip, and the words that go into the tiles. The results themselves are not compared: the activations are random contents of the memories, in both others
        if ({u_strip.up_v_o, u_strip.dn_v_o, u_strip.cm_v_o, u_strip.dl_v_o, u_strip.pw_valid, u_strip.pr_valid, u_strip.o_valid, u_strip.ev_tile, u_strip.last_o} !==
            {x_strip.up_v_o, x_strip.dn_v_o, x_strip.cm_v_o, x_strip.dl_v_o, x_strip.pw_valid, x_strip.pr_valid, x_strip.o_valid, x_strip.ev_tile, x_strip.last_o}) $fatal(1, "%0d: an output of the strip differs from the old one", same);
        for (int p = 0; p < 4; p++) if (u_strip.up_v_o[p] && {u_strip.up_q_o[p], u_strip.up_row_o[p], u_strip.up_addr_o[p]} !== {x_strip.up_q_o[p], x_strip.up_row_o[p], x_strip.up_addr_o[p]})
            $fatal(1, "%0d: the name of a result differs from the old strip", same);
        if (u_strip.cm_v_o && {u_strip.cm_op_o, u_strip.cm_d_o} !== {x_strip.cm_op_o, x_strip.cm_d_o}) $fatal(1, "%0d: a command for the next strip differs from the old one", same);
        if (u_strip.pw_valid && u_strip.pw_addr !== x_strip.pw_addr) $fatal(1, "%0d: a place in the store differs from the old strip", same);
        if (x_stv && u_strip.by_i !== x_strip.by_i) $fatal(1, "%0d: a word for the tiles differs from the old strip", same);
        n_tile += int'(x_stv); n_put += int'(hw_valid && hw_ready); n_get += int'(hr_valid && hr_ready); n_store += int'(u_strip.pw_valid);
        for (int p = 0; p < 4; p++) begin n_ask += int'(ar_valid[p] && ar_ready[p]); n_up += int'(u_strip.up_v_o[p]); end
    end
    int n_tile = 0, n_put = 0, n_get = 0, n_store = 0, n_ask = 0, n_up = 0;
    final $display("LOCK old and new were the same in %0d cycles, with %0d words for the tiles, %0d pages asked of the flash, %0d words into and %0d out of the ring, %0d rows of results, %0d words for the store",
        same, n_tile, n_ask, n_put, n_get, n_up, n_store);
`endif
`ifdef NO_PORT                                          // the strip alone, straight at the HBM port
    assign {hw_valid, hw_addr, hw_data, s_hwr} = {s_hwv, 1'b0, s_hwa, s_hwd, hw_ready};
    assign {hr_valid, hr_addr, s_hrr}          = {s_hrv, 1'b0, s_hra, hr_ready};
    assign {s_hdv, s_hdd}                      = {hd_valid, hd_data};
    assign {fw_ready, cu_k, cu_d}              = {1'b1, 131'd0};
    assign {cp_ready, dn_valid, dn_tag, dn_err, er_valid, er_page, er_lane, er_code} = '0;
`else
    chan_port #(.BLK_LG(BLK_LG), .BANK_LG(PL_LG-2)) u_port (.clk, .rst_n, .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_erases, .cfg_lo, .cfg_hi,
        .cp_valid, .cp_ready, .cp_d, .win_open, .win_close_in, .share, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code,
        .s_hw_valid(s_hwv), .s_hw_ready(s_hwr), .s_hw_addr(s_hwa), .s_hw_data(s_hwd), .s_hr_valid(s_hrv), .s_hr_ready(s_hrr), .s_hr_addr(s_hra), .s_hd_valid(s_hdv), .s_hd_data(s_hdd),
        .fw_valid, .fw_ready, .cu_k, .cu_d, .cu_ready, .cs,
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid, .hd_data);
    // what the strip reads out of its ring is what it has written there last, in the order of its reads, whatever the copies do at the same port
    // begun: a page starts in the DMA; ring_rd, ring_no: reads of the ring that HBM has taken, places at the port that a copy got while the strip wanted one
    logic          begun;
    logic [24:0]   begun_d;                     // {win, page, lane}
    int            ring_rd = 0, ring_no = 0;
    assign begun   = u_port.u_dma.u_wr.start;
    assign begun_d = {u_port.u_dma.u_wr.c.win, u_port.u_dma.u_wr.c.row, u_port.u_dma.u_wr.c_pl};
    always @(posedge clk) if (rst_n) begin
        ring_rd <= ring_rd + int'(s_hrv && s_hrr);
        ring_no <= ring_no + int'(s_hrv && !s_hrr && hr_ready);
    end
    logic [2047:0] ring [1 << HA_W];
    logic [2047:0] owed [$];
    always @(posedge clk) if (!rst_n) owed.delete(); else begin
        if (s_hdv) begin
            if (owed.size() == 0) $fatal(1, "the strip gets a word of HBM that it has not asked for");
            if (owed.pop_front() != s_hdd) $fatal(1, "the strip gets a wrong word out of its ring");
        end
        if (s_hwv && s_hwr) ring[s_hwa[HA_W-1:0]] = s_hwd;
        if (s_hrv && s_hrr) owed.push_back(ring[s_hra[HA_W-1:0]]);
    end
`endif
`endif
`ifdef OLD_STRIP
    assign st_v = u_strip.i_go;
`else
    assign st_v = u_strip.i_go && !u_strip.u_mid.cg;    // the others are words of copies
`endif
    assign st_d = u_strip.by_i;
`endif
endmodule
`default_nettype wire
