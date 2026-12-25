// hbf_wr_way: one stage of registers on the way between hbf_wr_ctl and hbf_wr_dat, both directions. See hbf_wr_ctl.
// The data move only together with their bit in cd_v or dc_v.
`default_nettype none
module hbf_wr_way
    import hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6
) (
    input  wire                             clk,
    input  wire                             rst_n,
    // side of hbf_wr_ctl
    input  wire  [3:0]                      cd_v_i,
    input  wire  [511:0]                    cd_data_i,
    input  wire  [UN_LG+7:0]                cd_bt_i,
    input  wire  [UN_LG+PL_LG:0]            cd_fq_i,
    input  wire  [PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go_i,
    input  wire  [PL_LG-1:0]                cd_rel_i,
    output logic [3:0]                      dc_v_o,
    output logic [UN_LG-1:0]                dc_fd_o,
    output logic [UN_LG+1:0]                dc_rp_o,
    // side of hbf_wr_dat
    output logic [3:0]                      cd_v_o,
    output logic [511:0]                    cd_data_o,
    output logic [UN_LG+7:0]                cd_bt_o,
    output logic [UN_LG+PL_LG:0]            cd_fq_o,
    output logic [PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go_o,
    output logic [PL_LG-1:0]                cd_rel_o,
    input  wire  [3:0]                      dc_v_i,
    input  wire  [UN_LG-1:0]                dc_fd_i,
    input  wire  [UN_LG+1:0]                dc_rp_i
);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {cd_v_o, dc_v_o} <= '0;
        else        {cd_v_o, dc_v_o} <= {cd_v_i, dc_v_i};
    always_ff @(posedge clk) begin
        if (cd_v_i[0]) {cd_data_o, cd_bt_o} <= {cd_data_i, cd_bt_i};
        if (cd_v_i[1]) cd_fq_o  <= cd_fq_i;
        if (cd_v_i[2]) cd_go_o  <= cd_go_i;
        if (cd_v_i[3]) cd_rel_o <= cd_rel_i;
        if (dc_v_i[2]) dc_fd_o  <= dc_fd_i;
        if (dc_v_i[3]) dc_rp_o  <= dc_rp_i;
    end
endmodule
`default_nettype wire
