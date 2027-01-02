// mem_port (memory node, near link or far form, its end at the HBM, hbm_ctrl) with the PHY and the HBM4 device models behind it. No traffic here: mem.cpp drives every port.
// The timing checker of the models stays on; n_viol and n_pin have to be 0 at the end. +pin_rate and +preset choose the device, the inputs c_* the settings of the controller.
`default_nettype none
module tb_mem
    import hbm_pkg::*, hbm4_pkg::*, hbm4_cfg_pkg::*, mesh_pkg::N_PORT;
#(
    parameter int MD     = 2048,
    parameter int N_PC   = MD / 256,
    parameter bit NEAR   = 0,
    parameter int REPS   = 28,
    parameter int GI_W   = 8,
    parameter int RATE   = 9375,
    parameter int PRESET = 0,
    parameter bit EASY   = 0            // hbm_ctrl_ram is the simple memory of easy_hbm.sv: no device models
) (
    input  wire            clk,
    input  wire            rst_n,
    input  wire            clk_e,
    input  wire            rst_e_ni,
    input  wire  [3:0]     x,
    input  wire  [4:0]     y,
    input  wire            die,
    input  wire  [7:0]     c_share,         // k_share until a register is written
    output logic           mi_valid,
    input  wire            mi_ready,
    output logic [68+MD-1:0] mi_d,
    input  wire            mo_valid,
    input  wire  [68+MD-1:0] mo_d,
    output logic           si_valid,
    input  wire            si_ready,
    output logic [633:0]   si_d,
    input  wire            so_valid,
    input  wire  [633:0]   so_d,
    input  wire            hw_valid,
    output logic           hw_ready,
    input  wire  [24:0]    hw_addr,
    input  wire  [MD-1:0]  hw_data,
    input  wire            hr_valid,
    output logic           hr_ready,
    input  wire  [24:0]    hr_addr,
    output logic           hd_valid,
    output logic [MD-1:0]  hd_data,
    output logic           err,
    output logic           up,              // the near link runs
    output logic [191:0]   cfg_first, cfg_now,      // settings after the reset; those that hbm_ctrl gets
    output logic [31:0]    n_viol,
    output logic [31:0]    n_pin,
    output logic [31:0]    s_wpair, s_rpair, s_kpair, s_half, s_turn,
    output logic [31:0]    s_room           // near form: most words that have waited before the packer of the end, of 64 (and one at the output of the RAM)
);
    localparam int DW = 256 * N_PC, PH = 4;
    logic     ce;
    assign ce = NEAR ? clk_e : clk;
    logic     re_n;
    assign re_n = NEAR ? rst_e_ni : rst_n;

    hbm_cfg_t cfg_def, cfg0;
    initial cfg0 = hbm4_ctl(run_rate(RATE), run_preset(PRESET));
    always_comb begin
        cfg_def         = cfg0;
        cfg_def.k_share = c_share;
    end

    logic [2:0]                     ph_nck, n_ck;
    logic                           ph_col_v, ph_col_wr, ph_col_ap, ph_row_v, ph_row_lane, ph_wd_v, ph_rd_v;
    logic [1:0]                     ph_col_p, ph_col_m;
    logic [PB_W-1:0]                ph_col_pb, ph_row_pb;
    logic [COL_W-1:0]               ph_col_col;
    row_op_e                        ph_row_op;
    logic [ROW_W-1:0]               ph_row_row;
    logic [2*DW-1:0]                ph_wd, ph_rd;
    row_cmd_t [N_PC-1:0][PH-1:0]    row;
    col_cmd_t [N_PC-1:0][PH-1:0]    col;
    logic [N_PC-1:0][PH-1:0]        wd_valid, rd_valid;
    logic [N_PC-1:0][PH-1:0][255:0] wd_data, rd_data;
    logic [N_PC-1:0][31:0]          viol;
    stat_t [N_PC-1:0]               devs;
    hbm_stat_t                      stat;

    // counters of the mesh_node, which the registers +0x180 show: each has its own number
    logic [1:0][N_PORT-1:0][31:0]   cnt_sent, cnt_blocked;
    always_comb for (int p = 0; p < 2; p++) for (int i = 0; i < N_PORT; i++) begin
        cnt_sent[p][i]    = 32'hC0DE_0000 + 32'(5 * p + i);
        cnt_blocked[p][i] = 32'hB10C_0000 + 32'(5 * p + i);
    end

    mem_port #(.MD(MD), .NEAR(NEAR), .REPS(REPS), .GI_W(GI_W)) u_port (.*);

    assign cfg_first = 192'(cfg_def);
    assign cfg_now   = 192'(u_port.cfg);

    // The resets that the link makes for itself (soc_rst) stand at 1 when the simulation begins. An asynchronous reset holds its registers as long as it is
    // 0; the simulator sees only its falling edge. One that began at 0 by chance would have none, and the registers behind it, whose clock comes with the
    // words and stands still at that time, would leave the reset with anything in them: words that nobody sent.
    if (NEAR) begin : g_edge
        initial begin
            u_port.g_near.u_rst.u_ff.q             = 1'b1;
`ifndef OLD_LINK                                // VFLAGS=+define+OLD_LINK: the link of 26 December, 16:28, which could lose words
            u_port.g_near.u_n.u_start.u_rst.u_ff.q = 1'b1;
            u_port.g_near.u_e.u_start.u_rst.u_ff.q = 1'b1;
`endif
        end
        for (genvar i = 0; i < REPS; i++) begin : g_rep
            initial begin
                u_port.g_near.g_rep[i].u_up.u_rst.u_ff.q   = 1'b1;
                u_port.g_near.g_rep[i].u_down.u_rst.u_ff.q = 1'b1;
            end
        end
    end

    if (NEAR) begin : g_room
        always_ff @(posedge clk_e or negedge rst_e_ni)
            if (!rst_e_ni)                                       s_room <= '0;
            else if (32'(u_port.g_near.u_e.u_f.n) > s_room)      s_room <= 32'(u_port.g_near.u_e.u_f.n);
    end else begin : g_no_room
        assign s_room = '0;
    end

    if (EASY) begin : g_easy
        assign {ph_nck, n_ck, ph_rd_v, row, col, wd_valid, rd_valid, viol, devs, n_pin} = '0;
        assign ph_rd   = '0;
        assign wd_data = '0;
        assign rd_data = '0;
    end else begin : g_phy
        hbm4_phy #(.N_PC(N_PC), .RATE(RATE), .PRESET(PRESET), .PH(PH)) u_phy (.clk(ce), .rst_n(re_n), .n_err(n_pin), .*);
    end
    for (genvar i = 0; i < (EASY ? 0 : N_PC); i++) begin : g_pc
        hbm4_pc #(.RATE(RATE), .PRESET(PRESET), .PH(PH), .ID(0)) u_pc (             // one number for all: it only stands for the contents of cells that nobody has written (ref.h: blank)
            .clk(ce), .rst_n(re_n), .n_ck, .row(row[i]), .col(col[i]), .wd_valid(wd_valid[i]), .wd_data(wd_data[i]), .rd_valid(rd_valid[i]), .rd_data(rd_data[i]),
            .n_viol(viol[i]), .first_rules(), .first_ck(), .stat(devs[i]), .trace_on(1'b0));
    end
    always_comb begin
        n_viol = '0;
        for (int i = 0; i < N_PC; i++) n_viol += viol[i];
    end
    assign s_wpair = stat.w_pair;
    assign s_rpair = stat.r_pair;
    assign s_kpair = stat.k_pair;
    assign s_half  = stat.half;
    assign s_turn  = stat.turn;
endmodule
`default_nettype wire
