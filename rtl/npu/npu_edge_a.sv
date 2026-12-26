// npu_edge_a: what stands at the weight edge of tile A. Memories and wires, nothing is decided here.
//
//   words from flash, down the strip at the left -> a FIFO per lane -> two places in front of tile A, at the right,
//                                                                 and down through npu_mid_core to the register for HBM
//   results of tile A -> RAM -> npu_mid_core
// Everything else that passes gets a register: from npu_mid_core to the registers of the next segment it would be 700 um.
`default_nettype none
module npu_edge_a import eng_pkg::*; #(
    parameter int ROWS = 32,
    parameter int XA_W = 12,
    parameter int F_LG = 6,                     // words per lane on the way from the flash end
    localparam int SG_W = 2 + Q_W + 6 + 7 + XA_W + 7,       // {tag, group, units, x, tokens}
    localparam int FC_W = 1 + 22 + 16,          // {valid, page, groups}
    localparam int DM_W = 328
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // along the strip
    input  wire  [3:0]          f_v,
    input  wire  [3:0][511:0]   f_d,
    output logic                dl_v_o,         // room for words to the flash end; the writes to flash need only the narrow wires
    output logic [2047:0]       dl_d_o,
    output logic [DM_W-1:0]     dm_o,           // {data and kind of what goes to the flash end for copies, word taken, order}
    input  wire  [11:0]         um_i,           // {answers for copies, places for orders given back}
    output logic [3:0]          xw_v_o,
    output logic [3:0][4:0]     xw_row_o,
    output logic [3:0][XA_W-3:0] xw_addr_o,
    output logic [3:0][71:0]    xw_data_o,
    // tile A
    output logic                sg_valid_o,
    input  wire                 sg_ready_i,
    output logic [SG_W-1:0]     sg_o,
    output logic                w_valid,
    input  wire                 w_ready,
    output logic [2047:0]       w_data,
    input  wire                 y_valid,
    input  yr_t                 y_side,
    input  wire  [3:0][7:0][57:0] y_data,
    // what stands still, for the pins beside sg: the setting, constants, the reset passed on
    input  wire                 s32_i,
    output logic                cfg_s32,
    output logic [5:0]          seg_groups,     // 1
    output logic                x_gnt,          // 1: the activations beside the tile are its own
    output logic                t_rst_n,
    // npu_mid_core
    output logic                i_valid,        // every lane shows a word
    input  wire                 i_go,           // the four move in lockstep
    output logic [2047:0]       i_data,
    input  wire                 a_put,          // this word is for tile A
    output logic                a_room,
    input  wire                 sg_valid_i,
    output logic                sg_ready_o,
    input  wire  [SG_W-1:0]     sg_i,
    output logic                y_room,
    output logic                r_valid,
    input  wire                 r_ready,
    output yr_t                 r_side,
    output logic [3:0][7:0][57:0] r_data,
    input  wire  [FC_W-1:0]     fc_i,
    input  wire  [2:0]          cu_k_i,
    input  wire  [127:0]        cu_d_i,
    output logic [11:0]         um_o,
    input  wire  [3:0]          xw_v_i,
    input  wire  [3:0][4:0]     xw_row_i,
    input  wire  [3:0][XA_W-3:0] xw_addr_i,
    input  wire  [3:0][71:0]    xw_data_i,
    output logic                ev_tile         // for the observer
);
    logic            f_pop;
    logic [FC_W-1:0] fc_o;
    logic [2:0]      cu_k;
    logic [127:0]    cu_d;
    assign dl_v_o     = 1'b0;
    assign dl_d_o     = '0;
    assign dm_o       = DM_W'({cu_d, cu_k, f_pop, fc_o});
    assign seg_groups = 6'd1;
    assign x_gnt      = 1'b1;
    assign t_rst_n    = rst_n;
    always_ff @(posedge clk) cfg_s32 <= s32_i;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            f_pop  <= 1'b0;
            fc_o   <= '0;
            cu_k   <= '0;
            um_o   <= '0;
            xw_v_o <= '0;
        end else begin
            f_pop  <= i_go;
            fc_o   <= fc_i;
            cu_k   <= cu_k_i;
            um_o   <= um_i;
            xw_v_o <= xw_v_i;
        end
    always_ff @(posedge clk) if (cu_k_i != '0) cu_d <= cu_d_i;
    always_ff @(posedge clk)
        for (int b = 0; b < 4; b++) if (xw_v_i[b]) {xw_row_o[b], xw_addr_o[b], xw_data_o[b]} <= {xw_row_i[b], xw_addr_i[b], xw_data_i[b]};

    logic [3:0] l_v;
    assign i_valid = &l_v;
    for (genvar p = 0; p < 4; p++) begin : lane
        logic [F_LG-1:0] wa, ra;
        logic            re;
        npu_ramfifo #(.LG(F_LG)) u_q (.clk, .rst_n, .put(f_v[p]), .waddr(wa), .re, .raddr(ra), .valid(l_v[p]), .ready(i_go));
        ram_1r1w #(.AW(F_LG), .DW(512)) u_f (.clk, .we(f_v[p]), .waddr(wa), .wdata(f_d[p]), .re, .raddr(ra), .rdata(i_data[p*512 +: 512]));
    end
    // two places, so that neither side sees the other one's ready in the same cycle
    eng_fifo #(.W(2048), .LG(1)) u_a (.clk, .rst_n, .i_valid(a_put), .i_ready(a_room), .i_data, .o_valid(w_valid), .o_ready(w_ready), .o_data(w_data));
    assign ev_tile = w_valid && w_ready;

    eng_fifo #(.W(SG_W), .LG(1)) u_sg (.clk, .rst_n, .i_valid(sg_valid_i), .i_ready(sg_ready_o), .i_data(sg_i), .o_valid(sg_valid_o), .o_ready(sg_ready_i), .o_data(sg_o));
    npu_results #(.ROWS(ROWS)) u_res (.clk, .rst_n, .go(sg_valid_i && sg_ready_o), .tok(sg_i[6:0]), .y_room, .y_valid, .y_side, .y_data, .r_valid, .r_ready, .r_side, .r_data);
endmodule
`default_nettype wire
