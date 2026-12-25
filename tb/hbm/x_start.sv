// hbm_ctrl right after a reset, with a few requests made here on all three ports. x_start.py simulates its netlist with
// unknown start values: every control output has to be 0 or 1 from the reset on.
`default_nettype none
module x_start
    import hbm_pkg::*, hbm4_cfg_pkg::*;
#(
    localparam int A_W = 25, DW = 256
) (
    input  wire         clk,
    input  wire         rst_n,
    output logic        up,                 // the reset is over
    output logic        done,               // all requests are answered, all writes sent
    output logic [17:0] ctl,                // valid, ready and enable signals of the controller
    output logic [17:0] col,                // the commands, zero when there is none
    output logic [23:0] row
);
    logic [9:0]     w_n, r_n, d_n, k_n, e_n;
    logic [6:0]     s_n;                    // word pairs sent
    logic [6:0]     acc;
    logic [2:0]     ph_nck;
    logic [39:0]    rd;                     // read pairs on their way through the device
    logic           hw_valid, hw_ready, hr_valid, hr_ready, kr_valid, kr_ready, hd_valid, kd_valid, kd_last, wb_re, rb_re, kb_re;
    logic [1:0]     wb_we, rb_we, kb_we, ph_col_p, ph_col_m;
    logic           ph_col_v, ph_col_wr, ph_col_ap, ph_row_v, ph_row_lane, ph_wd_v;
    logic [PB_W-1:0]  ph_col_pb, ph_row_pb;
    logic [COL_W-1:0] ph_col_col;
    logic [ROW_W-1:0] ph_row_row;
    row_op_e        ph_row_op;
    // 48 words in three rows, 32 words in two others, four blocks elsewhere
    assign hw_valid = up && w_n < 10'd48;
    assign hr_valid = up && r_n < 10'd32;
    assign kr_valid = up && k_n < 10'd4;
    assign done     = s_n == 7'd24 && d_n == 10'd32 && e_n == 10'd4;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            up  <= 1'b0;
            {w_n, r_n, d_n, k_n, e_n} <= '0;
            s_n    <= '0;
            acc    <= '0;
            ph_nck <= '0;
            rd     <= '0;
        end else begin
            up  <= 1'b1;
            if (hw_valid && hw_ready) w_n <= w_n + 1'b1;
            if (hr_valid && hr_ready) r_n <= r_n + 1'b1;
            if (kr_valid && kr_ready) k_n <= k_n + 1'b1;
            if (hd_valid)             d_n <= d_n + 1'b1;
            if (kd_valid && kd_last)  e_n <= e_n + 1'b1;
            if (ph_col_v && ph_col_wr) s_n <= s_n + 1'b1;
            // 75/32 device clocks per cycle
            acc    <= acc >= 7'd21 ? acc - 7'd21 : acc + 7'd11;
            ph_nck <= acc >= 7'd21 ? 3'd3 : 3'd2;
            rd     <= {rd[38:0], ph_col_v && !ph_col_wr};
        end
    hbm_ctrl #(.N_PC(1), .A_W(A_W), .N_SID(HBM4_SID)) u_ctrl (
        .clk, .rst_n, .cfg(hbm4_ctl(9375, 0)),
        .hw_valid, .hw_ready, .hw_addr(A_W'({w_n[5:4], 2'b00, w_n[3:0]}) + A_W'(64 * 5)), .hw_data(DW'(w_n)),
        .hr_valid, .hr_ready, .hr_addr(A_W'({r_n[4], 2'b00, r_n[3:0]}) + A_W'(64 * 9)), .hd_valid, .hd_data(),
        .kr_valid, .kr_ready, .kr_addr((A_W-4)'(k_n) + (A_W-4)'(4 * 20)), .kr_tag(k_n[4:0]), .kd_valid, .kd_last, .kd_tag(), .kd_data(),
        .wb_we, .wb_waddr(), .wb_wdata(), .wb_re, .wb_raddr(), .wb_rdata('0),
        .rb_wdata(), .rb_we, .rb_waddr(), .rb_re, .rb_raddr(), .rb_rdata('0), .kb_we, .kb_waddr(), .kb_re, .kb_raddr(), .kb_rdata('0),
        .ph_nck, .ph_col_v, .ph_col_p, .ph_col_wr, .ph_col_ap, .ph_col_pb, .ph_col_col, .ph_col_m,
        .ph_row_v, .ph_row_op, .ph_row_lane, .ph_row_pb, .ph_row_row, .ph_wd_v, .ph_wd(), .ph_rd_v(rd[39]), .ph_rd('0), .stat());
    assign ctl = 18'({hw_ready, hr_ready, kr_ready, hd_valid, kd_valid, kd_valid && kd_last, wb_we, wb_re, rb_we, rb_re, kb_we, kb_re, ph_col_v, ph_row_v, ph_wd_v});
    assign col = 18'({ph_col_p, ph_col_wr, ph_col_ap, ph_col_pb, ph_col_col, ph_col_m} & {18{ph_col_v}});
    assign row = 24'({ph_row_op, ph_row_lane, ph_row_pb, ph_row_op == ROW_ACT ? ph_row_row : '0} & {24{ph_row_v}});    // only an activate has a row
endmodule
`default_nettype wire
