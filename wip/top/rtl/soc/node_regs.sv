// node_regs: the registers of the network in a node: +0x180 to +0x1FF of its addresses (soc.md, section 13). It stands between the socket of the second
// plane and the unit, so that no unit has to know the routers, and answers reads of this range itself; every other packet passes.
//
//   +0x180 + 4 p   memory plane, words sent to port p (0 own unit, 1 north, 2 south, 3 west, 4 east)     +0x194 + 4 p   cycles in which a word waited for port p
//   +0x1A8, 0x1BC  the same for the second plane
//   +0x1D0         links of the memory plane: byte l = state of link l (0 north, 1 south, 2 west, 3 east)      +0x1D4   links of the second plane
//                  a byte: [2:0] start value of the ring, [5:3] distance of its pointers, [6] link is up, [7] the phase has moved too far (ss_port.sv)
//   +0x1D8         where this node stands: {die 9, y 4+5, x 0+4}
// All read only; the rest of the range reads 0. A write is dropped. The controller has one read open at a time, so there is one place for an answer.
`default_nettype none
module node_regs import soc_rec_pkg::*, mesh_pkg::*; (
    input  wire                          clk,
    input  wire                          rst_n,
    input  wire  [3:0]                   x,
    input  wire  [4:0]                   y,
    input  wire                          die,
    // socket of the network, second plane
    input  wire                          so_valid,
    input  wire                          so_ready,      // 1, or that of a unit at a mesh_end which may hold words
    input  wire  [633:0]                 so_d,          // goes to the unit as it is
    output wire                          si_valid,
    input  wire                          si_ready,
    output wire  [633:0]                 si_d,
    // unit
    output wire                          uo_valid,
    input  wire                          ui_valid,
    output wire                          ui_ready,
    input  wire  [633:0]                 ui_d,
    // mesh_node; a node of the edge has one link and no router: 0
    input  wire  [7:0][7:0]              stat,
    input  wire  [1:0][N_PORT-1:0][31:0] cnt_sent,
    input  wire  [1:0][N_PORT-1:0][31:0] cnt_blocked
);
    localparam int H = EXTRA_W + 512;                               // the header stands above
    wire [HDR_ADDR_W-1:0] addr = so_d[H + HDR_ADDR_LSB +: HDR_ADDR_W];
    wire [63:0]           ex   = so_d[512 +: 64];
    wire                  mine = so_d[H + HDR_KIND_LSB +: HDR_KIND_W] == HDR_KIND_W'(KIND_REG) && !addr[A_REG_OP_LSB + 1]
                                 && addr[A_REG_OFFSET_LSB + 5 +: A_REG_OFFSET_W - 5] == (A_REG_OFFSET_W - 5)'(REG_ROUTER >> 7);     // the offset counts words
    wire                  read = so_valid && so_ready && mine && addr[A_REG_OP_LSB +: 2] == 2'd0;
    assign uo_valid = so_valid && !mine;

    // one answer: the number is picked in the cycle after the read, then it waits until the unit has no word half given
    logic                 look, full, turn;                         // turn: the socket belongs to the answer
    logic [4:0]           no;
    logic [HDR_ADDR_W-1:0] a;
    logic [9:0]           to;                                       // {far, y, x} of the asker
    logic [31:0]          v;
    logic [31:0][31:0]    all;
    always_comb begin
        all = '0;
        for (int k = 0; k < 2; k++) for (int p = 0; p < N_PORT; p++) begin
            all[2*N_PORT*k + p]          = cnt_sent[k][p];
            all[2*N_PORT*k + N_PORT + p] = cnt_blocked[k][p];
        end
        all[20] = stat[3:0];
        all[21] = stat[7:4];
        all[22] = {22'd0, die, y, x};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {look, full, turn} <= '0;
        else begin
            look <= read;
            full <= look || (full && !(turn && si_ready));
            if (turn) turn <= !si_ready;
            else      turn <= full && (!ui_valid || si_ready);
        end
    always_ff @(posedge clk) begin
        if (read) {no, a, to} <= {addr[4:0], addr, ex[X_REG_X_LSB +: 10]};         // a write into the range may pass while an answer waits
        if (look) v <= all[no];
    end
    logic [57:0] h;
    always_comb begin
        h = '0;
        h[HDR_XM_LSB +: HDR_XM_W]     = HDR_XM_W'(1) << to[3:0];
        h[HDR_YM_LSB +: HDR_YM_W]     = HDR_YM_W'(1) << to[8:4];
        h[HDR_FAR_LSB]                = to[9];
        h[HDR_ADDR_LSB +: HDR_ADDR_W] = a;
        h[HDR_ADDR_LSB + A_REG_OP_LSB +: A_REG_OP_W] = A_REG_OP_W'(2);
        h[HDR_KIND_LSB +: HDR_KIND_W] = HDR_KIND_W'(KIND_REG);
    end
    assign si_valid = turn || ui_valid;
    assign si_d     = turn ? {h, 64'd0, 480'd0, v} : ui_d;
    assign ui_ready = si_ready && !turn;
endmodule
`default_nettype wire
