// tb_tile: mac_tile_fp4_core as a circuit (renamed to mac_tile_fp4_rtl by run_tile.sh) and tile_fast.sv side by side: every output, every cycle.
`timescale 1ps/1ps
`default_nettype none
module tb_tile #(parameter int ROWS = 16) ();
    localparam int XA_W = 9, TAG_W = 8, U0 = (2 * ROWS + 8) / 9;
    logic clk = 1'b0, rst_n = 1'b1;
    always #500 clk = !clk;
    logic                 cfg_s32 = 1'b0, seg_valid = 1'b0, x_gnt = 1'b1, w_valid = 1'b0;
    logic [TAG_W-1:0]     seg_tag = '0;
    logic [5:0]           seg_first = '0, seg_groups = '0;
    logic [6:0]           seg_units = '0, seg_tok = '0;
    logic [XA_W-1:0]      seg_x = '0;
    logic [3:0][511:0]    w_data = '0;
    logic [1:0]           seg_ready, x_req, w_ready, y_valid;
    logic [1:0][ROWS-1:0] x_re;
    logic [1:0][ROWS-1:0][XA_W-1:0] x_raddr;
    logic [ROWS-1:0][71:0] x_rdata;
    logic [1:0][TAG_W-1:0] y_tag;
    logic [1:0][5:0]      y_grp;
    logic [1:0][6:0]      y_row;
    logic [1:0][3:0][7:0][57:0] y_data;
    mac_tile_fp4_rtl #(.ROWS(ROWS), .XA_W(XA_W), .TAG_W(TAG_W)) u_rtl (.clk, .rst_n, .cfg_s32, .seg_valid, .seg_ready(seg_ready[0]), .seg_tag, .seg_first, .seg_groups, .seg_units, .seg_x, .seg_tok,
        .x_req(x_req[0]), .x_gnt, .x_re(x_re[0]), .x_raddr(x_raddr[0]), .x_rdata, .w_valid, .w_ready(w_ready[0]), .w_data, .y_valid(y_valid[0]), .y_tag(y_tag[0]), .y_grp(y_grp[0]), .y_row(y_row[0]), .y_data(y_data[0]));
    mac_tile_fp4_core #(.ROWS(ROWS), .XA_W(XA_W), .TAG_W(TAG_W)) u_fast (.clk, .rst_n, .cfg_s32, .seg_valid, .seg_ready(seg_ready[1]), .seg_tag, .seg_first, .seg_groups, .seg_units, .seg_x, .seg_tok,
        .x_req(x_req[1]), .x_gnt, .x_re(x_re[1]), .x_raddr(x_raddr[1]), .x_rdata, .w_valid, .w_ready(w_ready[1]), .w_data, .y_valid(y_valid[1]), .y_tag(y_tag[1]), .y_grp(y_grp[1]), .y_row(y_row[1]), .y_data(y_data[1]));

    int cycles = 0, results = 0, segs = 0, wrong = 0, stall, gaps, SEGS;
    logic [31:0] x_seed;
    function automatic logic [71:0] word(input int t, input logic [XA_W-1:0] a);           // any numbers, the same for the same place
        automatic logic [31:0] h = (32'(t) << 16 | 32'(a)) * 32'h9E37_79B1 ^ x_seed;
        h = (h ^ h >> 15) * 32'h2545_F491;
        word[31:0]  = h ^ h >> 13;
        h = (h ^ h >> 12) * 32'h85EB_CA6B;
        word[63:32] = h ^ h >> 14;
        word[71:64] = {1'b0, h[6:0]};
    endfunction
    always @(posedge clk) if (rst_n) begin
        cycles <= cycles + 1;
        if (seg_ready[0] !== seg_ready[1] || x_req[0] !== x_req[1] || w_ready[0] !== w_ready[1] || x_re[0] !== x_re[1] || y_valid[0] !== y_valid[1]) begin wrong <= wrong + 1; $display("cycle %0d: control differs", cycles); end
        for (int t = 0; t < ROWS; t++) if (x_re[0][t] && x_raddr[0][t] !== x_raddr[1][t]) begin wrong <= wrong + 1; $display("cycle %0d: address of row %0d differs", cycles, t); end
        if (y_valid[0]) begin
            results <= results + 1;
            if ({y_tag[0], y_grp[0], y_row[0], y_data[0]} !== {y_tag[1], y_grp[1], y_row[1], y_data[1]}) begin wrong <= wrong + 1; $display("cycle %0d: result differs: row %0d %h %h", cycles, y_row[0], y_data[0][0][0], y_data[1][0][0]); end
        end
        if (wrong > 5) $fatal(1, "too many differences");
        for (int t = 0; t < ROWS; t++) if (x_re[0][t]) x_rdata[t] <= word(t, x_raddr[0][t]); else x_rdata[t] <= 72'(cycles) * 72'h9E37_79B1_85EB_CA6B;
        // weights and grants come and go
        w_valid <= int'($urandom_range(99)) >= gaps;
        x_gnt   <= int'($urandom_range(99)) >= stall;
        if (!w_valid || w_ready[0]) for (int p = 0; p < 4; p++) for (int i = 0; i < 16; i++) w_data[p][32*i +: 32] <= $urandom;
        if (seg_valid && seg_ready[0]) begin seg_valid <= 1'b0; segs <= segs + 1; end
        if ((!seg_valid || seg_ready[0]) && $urandom_range(7) != 0) begin
            automatic int u = int'($urandom_range(U0 + 3, U0));      // the rule of the tile: a group lasts at least two cycles per token of the one before it
            seg_valid  <= 1'b1;
            seg_tag    <= TAG_W'($urandom);
            seg_first  <= 6'($urandom_range(20));
            seg_groups <= 6'($urandom_range(4, 1));
            seg_units  <= 7'(u);
            seg_x      <= XA_W'($urandom_range(300));
            seg_tok    <= 7'($urandom_range(ROWS, 1));
        end
    end
    initial begin
        if (!$value$plusargs("segs=%d", SEGS)) SEGS = 400;
        stall = 0; gaps = 0;
        x_seed = $urandom;
        for (int k = 0; k < 6; k++) begin
            #100 rst_n = 1'b0;
            seg_valid = 1'b0;
            #5000 @(negedge clk) rst_n = 1'b1;
            cfg_s32 = k[0];
            stall = k < 2 ? 0 : 10 * k; gaps = k < 2 ? 0 : 60 - 10 * k;
            wait (segs >= SEGS * (k + 1) / 6);
            @(negedge clk);
        end
        $display("tb_tile ROWS=%0d: %0d cycles, %0d segments, %0d results, %0d differences", ROWS, cycles, segs, results, wrong);
        if (wrong != 0 || results < SEGS) $fatal(1, "failed");
        $finish;
    end
endmodule
`default_nettype wire
