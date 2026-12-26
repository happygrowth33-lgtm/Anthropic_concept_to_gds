// attn_turn: two columns of the attention tile stand side by side, and here the buses turn from the end of one to the beginning of the next.
// Only wires and what drives them: a word passes from the register in the middle of one group to that of the next one within its cycle.
//   *_i   from the group before (or the head), *_o   to the group behind; da and g come back the other way round
//   gt_*  the sums once more at the outer edge: a result port that does not begin beside the head gets them from there (attn_trunk)
`default_nettype none
module attn_turn import attn_pkg::*; #(
    parameter int R_W = 7,
    parameter int G_W = 4
) (
    input  wire  [G_W-1:0]          num_i,
    output logic [G_W-1:0]          num_o,
    input  wire  [15:0]             cfg_c_i,
    output logic [15:0]             cfg_c_o,
    input  wire  [5:0]              cfg_k_i,
    output logic [5:0]              cfg_k_o,
    input  wire                     v_i,
    output logic                    v_o,
    input  beat_t                   b_i,
    output beat_t                   b_o,
    input  wire  [NM-1:0][UN_W-1:0] w_i,
    output logic [NM-1:0][UN_W-1:0] w_o,
    input  wire                     ld_v_i,
    input  wire                     ld_bank_i,
    output logic                    ld_v_o,
    output logic                    ld_bank_o,
    input  wire  [R_W-1:0]          ld_row_i,
    output logic [R_W-1:0]          ld_row_o,
    input  wire  [XA_W-1:0]         ld_addr_i,
    output logic [XA_W-1:0]         ld_addr_o,
    input  wire  [NM*8-1:0]         ld_data_i,
    output logic [NM*8-1:0]         ld_data_o,
    input  wire                     dr_v_i,
    input  wire                     dr_bank_i,
    output logic                    dr_v_o,
    output logic                    dr_bank_o,
    input  wire  [R_W-1:0]          dr_row_i,
    output logic [R_W-1:0]          dr_row_o,
    input  wire  [XA_W-1:0]         dr_addr_i,
    output logic [XA_W-1:0]         dr_addr_o,
    input  wire                     da_v_i,
    output logic                    da_v_o,
    input  wire  [AW_W-1:0]         da_i,
    output logic [AW_W-1:0]         da_o,
    input  wire                     g_v_i,
    output logic                    g_v_o,
    output logic                    gt_v,
    input  wire  [Y_W-1:0]          g_y_i,
    output logic [Y_W-1:0]          g_y_o,
    output logic [Y_W-1:0]          gt_y
);
    assign {num_o, cfg_c_o, cfg_k_o, v_o, b_o, w_o} = {num_i, cfg_c_i, cfg_k_i, v_i, b_i, w_i};
    assign {ld_v_o, ld_bank_o, ld_row_o, ld_addr_o, ld_data_o} = {ld_v_i, ld_bank_i, ld_row_i, ld_addr_i, ld_data_i};
    assign {dr_v_o, dr_bank_o, dr_row_o, dr_addr_o} = {dr_v_i, dr_bank_i, dr_row_i, dr_addr_i};
    assign {da_v_o, da_o, g_v_o, g_y_o} = {da_v_i, da_i, g_v_i, g_y_i};
    assign {gt_v, gt_y} = {g_v_i, g_y_i};
endmodule
`default_nettype wire
