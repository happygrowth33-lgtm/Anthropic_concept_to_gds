// tb_ucie_tx: the transmitter alone, ports as flat vectors
`default_nettype none
module tb_ucie_tx
    import ucie_phy_pkg::*;
(
    input  wire          clk,
    input  wire          rst_n,
    input  wire          go,
    input  wire [2047:0] data,
    input  wire          pat,
    input  wire          seed,
    input  wire          set_map,
    input  wire [31:0]   map,
    output wire [2047:0] tx_data,
    output wire [31:0]   tx_vld,
    output wire [127:0]  tx_red
);
    lanes_t dn, up;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {dn, up} <= '0;
        else if (set_map) begin
            dn <= moved_down(map);
            up <= moved_up(map);
        end
    ucie_logphy_tx u_dut (.clk, .rst_n, .i_go(go), .i_data(data), .pat, .seed, .dn, .up, .tx_data, .tx_vld, .tx_red);
endmodule
`default_nettype wire
