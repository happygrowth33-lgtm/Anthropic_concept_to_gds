// hbf_die_pins: one step of 0.6 mm on the way from a strip to the field of vertical connections, for one of the two core-die
// channels: the registers of one stage of hbf_pins. The macros stand one below the other and touch; hbf_die_chain
// connects them.
//
// The clock goes down with the signals, from macro to macro (clk_o), and needs about 0.35 ns from edge to edge. Registers of
// what goes up and of the commands, which have a ready, stand at the upper edge. Registers of what goes down stand at the
// lower edge and work with the falling edge of the clock there: the strip sends right after the rising edge, and data that
// runs beside its own clock would reach the register before the edge that it follows (0.25 ns too early, measured). So the
// first macro takes it in the middle of the cycle, and at the end it comes half a cycle earlier than it is needed: down it
// takes STAGES cycles from register to register, for commands and what goes up STAGES + 1.
// The reset goes down through a register in every macro; it begins everywhere at once and ends a cycle later in every further
// one. Nothing is lost by that: for so long every plane still looks busy, and no command is on its way.
`default_nettype none
module hbf_die_pins #(
    parameter int PL_LG = 7,                    // as hbf_pins; planes p with p[0] = this channel
    parameter int ROW_W = 17,
    parameter int DAT_W = 1152,
    localparam int NP   = 1 << (PL_LG - 1),
    localparam int C_W  = 3 + PL_LG + ROW_W + 3,
    localparam int T_W  = PL_LG + 5
) (
    input  wire               clk,
    input  wire               rst_n,
    output logic              clk_o,
    output logic              rst_n_o,
    // upper edge
    input  wire               u_nc_valid,
    output logic              u_nc_ready,
    input  wire  [C_W-1:0]    u_nc,             // op, plane, row, level
    output logic              u_nr_ready,
    output logic [NP-1:0]     u_np_data,
    output logic [NP-1:0]     u_np_idle,
    output logic [NP-1:0]     u_np_fail,
    input  wire               u_nd_valid,
    input  wire  [T_W:0]      u_nd,             // plane, beat, free
    output logic              u_nq_valid,
    output logic [DAT_W-1:0]  u_nq_data,
    input  wire               u_ni_valid,
    input  wire  [T_W-1:0]    u_ni,             // plane, beat
    input  wire  [DAT_W-1:0]  u_ni_data,
    // lower edge
    output logic              d_nc_valid,
    input  wire               d_nc_ready,
    output logic [C_W-1:0]    d_nc,
    input  wire               d_nr_ready,
    input  wire  [NP-1:0]     d_np_data,
    input  wire  [NP-1:0]     d_np_idle,
    input  wire  [NP-1:0]     d_np_fail,
    output logic              d_nd_valid,
    output logic [T_W:0]      d_nd,
    input  wire               d_nq_valid,
    input  wire  [DAT_W-1:0]  d_nq_data,
    output logic              d_ni_valid,
    output logic [T_W-1:0]    d_ni,
    output logic [DAT_W-1:0]  d_ni_data
);
    logic cu, cd;                               // clock at the upper edge, inverted clock at the lower one
    hbf_die_clk u_clk (.clk, .cu, .cd, .clk_o);

    // ------------------------------------------------------------ upper edge
    hbf_fifo #(.W(C_W), .LG(1)) u_c (.clk(cu), .rst_n, .i_valid(u_nc_valid), .i_ready(u_nc_ready), .i_data(u_nc),
                                     .o_valid(d_nc_valid), .o_ready(d_nc_ready), .o_data(d_nc));
    always_ff @(posedge cu or negedge rst_n)
        if (!rst_n) {rst_n_o, u_np_data, u_np_idle, u_np_fail, u_nr_ready, u_nq_valid} <= '0;
        else        {rst_n_o, u_np_data, u_np_idle, u_np_fail, u_nr_ready, u_nq_valid} <= {1'b1, d_np_data, d_np_idle, d_np_fail, d_nr_ready, d_nq_valid};
    always_ff @(posedge cu) if (d_nq_valid) u_nq_data <= d_nq_data;     // wires that nobody needs stand still

    // ------------------------------------------------------------ lower edge
    always_ff @(posedge cd or negedge rst_n)
        if (!rst_n) {d_nd_valid, d_ni_valid} <= '0;
        else        {d_nd_valid, d_ni_valid} <= {u_nd_valid, u_ni_valid};
    always_ff @(posedge cd) begin
        if (u_nd_valid) d_nd              <= u_nd;
        if (u_ni_valid) {d_ni, d_ni_data} <= {u_ni, u_ni_data};
    end
endmodule

// The clock of a macro of the chain: a line of strong buffers from the upper to the lower edge, at each end a branch for the
// tree of the registers there. In the layout these are cells of the kit in fixed places (lay/flow/hbf_die_pins_place.tcl).
module hbf_die_clk (
    input  wire  clk,
    output logic cu,
    output logic cd,
    output logic clk_o
);
`ifdef HBF_KIT_CELLS
    wire [4:0] w;
    BUFx24_ASAP7_75t_R u_w0 (.A(clk),  .Y(w[0]));
    BUFx24_ASAP7_75t_R u_w1 (.A(w[0]), .Y(w[1]));
    BUFx24_ASAP7_75t_R u_w2 (.A(w[1]), .Y(w[2]));
    BUFx24_ASAP7_75t_R u_w3 (.A(w[2]), .Y(w[3]));
    BUFx24_ASAP7_75t_R u_w4 (.A(w[3]), .Y(w[4]));
    BUFx24_ASAP7_75t_R u_w5 (.A(w[4]), .Y(clk_o));
    BUFx24_ASAP7_75t_R u_u  (.A(w[0]), .Y(cu));
    INVx13_ASAP7_75t_R u_d  (.A(w[4]), .Y(cd));
`else
    assign cu    = clk;
    assign cd    = ~clk;
    assign clk_o = clk;
`endif
endmodule
`default_nettype wire
