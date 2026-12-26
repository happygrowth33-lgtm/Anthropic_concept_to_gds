// npu_act_seg without its memories, for runs at real size with stand-in tiles, which ask for activations and do not look at them: every wire along the strip has
// its register as in rtl/npu/npu_act_seg.sv, so nothing comes earlier or later. Half of the work of the simulator goes into those memories otherwise.
`default_nettype none
module npu_act_seg #(
    parameter int ROWS = 8, parameter int XA_W = 12, parameter int UM_W = 136, parameter int DM_W = 328
) (
    input  wire                      clk,
    input  wire                      rst_n,
    input  wire  [1:0]               grp,
    input  wire  [3:0]               xw_v_i,
    input  wire  [3:0][4:0]          xw_row_i,
    input  wire  [3:0][XA_W-3:0]     xw_addr_i,
    input  wire  [3:0][71:0]         xw_data_i,
    output logic [3:0]               xw_v_o,
    output logic [3:0][4:0]          xw_row_o,
    output logic [3:0][XA_W-3:0]     xw_addr_o,
    output logic [3:0][71:0]         xw_data_o,
    input  wire  [3:0]               ul_v_i,
    input  wire  [3:0][511:0]        ul_d_i,
    input  wire  [UM_W-1:0]          um_i,
    output logic [3:0]               ul_v_o,
    output logic [3:0][511:0]        ul_d_o,
    output logic [UM_W-1:0]          um_o,
    input  wire                      dl_v_i,
    input  wire  [2047:0]            dl_d_i,
    input  wire  [DM_W-1:0]          dm_i,
    output logic                     dl_v_o,
    output logic [2047:0]            dl_d_o,
    output logic [DM_W-1:0]          dm_o,
    input  wire  [ROWS-1:0]          x_re,
    input  wire  [ROWS-1:0][XA_W-1:0] x_raddr,
    output logic [ROWS-1:0][71:0]    x_rdata
);
    assign x_rdata = '0;
    assign {xw_row_o, xw_addr_o, xw_data_o} = '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {xw_v_o, ul_v_o, dl_v_o} <= '0;
            um_o <= '0;
            dm_o <= '0;
        end else begin
            xw_v_o <= xw_v_i;
            ul_v_o <= ul_v_i;
            dl_v_o <= dl_v_i;
            um_o   <= um_i;
            dm_o   <= dm_i;
        end
    always_ff @(posedge clk) begin
        for (int b = 0; b < 4; b++) if (ul_v_i[b]) ul_d_o[b] <= ul_d_i[b];
        if (dl_v_i) dl_d_o <= dl_d_i;
    end
endmodule
`default_nettype wire
