// npu_disp: head of the chain of a stack: the lists of the layers, the dispatcher and all their RAMs. The activation store stays outside.
// Stands beside the first strip; the chain leaves at the height at which it enters npu_mid_core.
`default_nettype none
module npu_disp import eng_pkg::*; #(
    parameter int ROWS = 32,
    parameter int C_LG = 3,                     // lines on their way from the activation store
    localparam int T_W = TOK_W + 1 + ID_W,
    localparam int N_W = 17 + ID_W,
    localparam int M_W = K_W + 1
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // model and split of the memories, constant: see expert_engine
    input  wire  [E_W:0]        cfg_nf,
    input  wire  [E_W:0]        cfg_nr,
    input  wire  [G_W-1:0]      cfg_first,
    input  wire  [K_W-1:0]      cfg_ktop,
    input  wire                 cfg_s32,
    input  wire  [1:0][6:0]     cfg_units,
    input  wire  [1:0][15:0]    cfg_pages,
    input  wire  [HM_W-1:0]     cfg_rwords,
    input  wire  [HM_W-1:0]     cfg_rdown,
    input  wire  [1:0][NQ-1:0]  cfg_qmask,
    input  wire  [1:0][NS-1:0]  cfg_smask,
    input  wire  [1:0]          cfg_lead,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,
    // layers to come
    input  wire                 ly_valid,
    output logic                ly_ready,
    input  wire  [PG_W-1:0]     ly_page,
    input  wire  [HM_W-1:0]     ly_res,
    // choices
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [TOK_W-1:0]    c_token,
    input  wire  [K_W-1:0]      c_slot,
    input  wire  [G_W-1:0]      c_expert,
    input  wire  [15:0]         c_gate,
    input  wire                 c_last,
    output logic                layer_done,
    // activation store: four words of a token per read, in order, any time later
    output logic                as_valid,
    output logic [TOK_W+LN_W-1:0] as_addr,
    input  wire                 ad_valid,
    input  wire  [3:0][71:0]    ad_data,
    // chain to the channels, and back
    output logic [3:0]          dn_v,
    output logic [3:0][ROW_W-1:0] dn_row,
    output logic [3:0][XB_W-1:0] dn_addr,
    output logic [3:0][71:0]    dn_data,
    output logic                cm_v,
    output op_t                 cm_op,
    output logic [CM_W-1:0]     cm_d,
    input  wire  [3:0]          up_v,
    input  wire  [3:0][Q_W-1:0] up_q,
    input  wire  [3:0][ROW_W-1:0] up_row,
    input  wire  [3:0][XB_W-1:0] up_addr,
    input  wire  [3:0][71:0]    up_data,
    input  wire  [EV_W-1:0]     ev
);
    logic [1:0][LN_W:0] cfg_lines;              // inputs / 64
    for (genvar k = 0; k < 2; k++) begin : lines
        assign cfg_lines[k] = cfg_s32 ? {cfg_units[k][5:0], 2'b00} : {cfg_units[k], 1'b0};
    end
    logic l_valid, l_bank, l_done, q_tre, q_twe, q_ere, q_ewe, q_mre, q_mwe, rw_we, rr_re;
    logic [E_W-1:0]  q_tra, q_twa;
    logic [ID_W-1:0] q_era, q_ewa, rw_data, rr_data;
    logic [TOK_W-1:0] q_mra, q_mwa;
    logic [T_W-1:0]  q_trd, q_twd;
    logic [N_W-1:0]  q_erd, q_ewd;
    logic [M_W-1:0]  q_mrd, q_mwd;
    logic [Q_W+ROW_W-1:0] rw_addr, rr_addr;
    logic [1:0]      t_we, t_re, e_we, e_re, m_we, m_re;
    logic [1:0][E_W-1:0]   t_wa, t_ra;
    logic [1:0][T_W-1:0]   t_wd, t_rd;
    logic [1:0][ID_W-1:0]  e_wa, e_ra;
    logic [1:0][N_W-1:0]   e_wd, e_rd;
    logic [1:0][TOK_W-1:0] m_wa, m_ra;
    logic [1:0][M_W-1:0]   m_wd, m_rd;
    eng_lists u_lists (.cfg_n(cfg_nf + cfg_nr), .*);
    for (genvar b = 0; b < 2; b++) begin : bank
        ram_1r1w #(.AW(E_W),   .DW(T_W)) u_t (.clk, .we(t_we[b]), .waddr(t_wa[b]), .wdata(t_wd[b]), .re(t_re[b]), .raddr(t_ra[b]), .rdata(t_rd[b]));
        ram_1r1w #(.AW(ID_W),  .DW(N_W)) u_e (.clk, .we(e_we[b]), .waddr(e_wa[b]), .wdata(e_wd[b]), .re(e_re[b]), .raddr(e_ra[b]), .rdata(e_rd[b]));
        ram_1r1w #(.AW(TOK_W), .DW(M_W)) u_m (.clk, .we(m_we[b]), .waddr(m_wa[b]), .wdata(m_wd[b]), .re(m_re[b]), .raddr(m_ra[b]), .rdata(m_rd[b]));
    end
    ram_1r1w #(.AW(Q_W+ROW_W), .DW(ID_W)) u_rows (.clk, .we(rw_we), .waddr(rw_addr), .wdata(rw_data), .re(rr_re), .raddr(rr_addr), .rdata(rr_data));
    assign layer_done = l_done;
    eng_dispatch #(.ROWS(ROWS), .C_LG(C_LG)) u_dispatch (.cfg_pitch(PG_W'(cfg_pages[0]) + PG_W'(cfg_pages[1])), .cfg_down(PG_W'(cfg_pages[0])), .as_ready(1'b1), .*);
endmodule
`default_nettype wire
