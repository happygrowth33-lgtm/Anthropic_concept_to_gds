// tb_ucie_rx: the receiver and its searches, connected as in the PHY
`default_nettype none
module tb_ucie_rx
    import ucie_phy_pkg::*;
#(
    parameter int SKEW    = 8,
    parameter int FIFO_LG = 2
) (
    input  wire          clk,
    input  wire          rx_clk,
    input  wire          rst_n,
    input  wire [2047:0] rx_data,
    input  wire [127:0]  rx_red,
    input  wire [31:0]   rx_vld,
    input  wire          set_map,
    input  wire [31:0]   map,
    input  wire          train,
    input  wire          seed,
    input  wire          open,
    input  wire          go_clk,
    input  wire          go_vld,
    input  wire          go_lanes,
    input  wire          vld_ok,
    input  wire [63:0]   lane_ok,
    output wire          o_valid,
    output wire          o_any,
    output wire [2047:0] o_data,
    output wire          o_err,
    output wire          o_full,
    output wire          o_mal,
    output wire          done,
    output wire          ok,
    output wire [63:0]   good
);
    localparam int SH_W = $clog2(UI + 2*SKEW);
    lanes_t                     dn, up;
    block_t                     block;
    logic                       gap, mal, mal_clr, tick;
    logic [SH_W-1:0]            v_sh;
    logic [LANES-1:0][SH_W-1:0] d_sh;
    assign o_data = to_bytes(block);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {dn, up} <= '0;
        else if (set_map) begin
            dn <= moved_down(map);
            up <= moved_up(map);
        end
    ucie_logphy_rx #(.SKEW(SKEW), .FIFO_LG(FIFO_LG)) u_rx (
        .rx_clk, .clk, .rst_n, .rx_data, .rx_vld, .rx_red, .dn, .up, .v_sh, .d_sh, .train, .seed, .open,
        .o_valid, .o_any, .o_block(block), .o_err, .o_gap(gap), .o_full, .mal_clr, .o_mal(mal), .o_tick(tick));
    ucie_logphy_align #(.SKEW(SKEW)) u_align (
        .clk, .rst_n, .i_any(o_any), .i_block(block), .i_gap(gap), .i_mal(mal), .i_tick(tick), .mal_clr, .v_sh, .d_sh,
        .go_clk, .go_vld, .go_lanes, .vld_ok, .lane_ok, .done, .ok, .o_good(good), .o_mal);

    bit seen;                                       // nothing holds before the first reset
    always_ff @(negedge rst_n) seen <= 1'b1;
    a_open:  assert property (@(posedge clk) disable iff (!rst_n || !seen) o_valid |-> o_any);
    a_shift: assert property (@(posedge clk) disable iff (!rst_n || !seen) 32'(v_sh) >= SKEW && 32'(v_sh) < SKEW + UI);
endmodule
`default_nettype wire
