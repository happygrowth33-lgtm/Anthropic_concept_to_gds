// npu_act_seg: the activations of eight token rows of an FP4 tile, and one step of all wires that run along the strip.
//
// Four of them stand beside each of the two tiles of a channel. A tile reads a word per row and cycle, the engine
// writes up to four words per cycle: four memories per row, bank b holds the addresses that are b modulo 4.
// Each tile has activations of its own. The strip is as wide as its share of the flash interface, the tile
// needs 62 % of that, so the place beside the second tile would be empty otherwise; the wires to memories that
// serve both would be 3 mm long, and the two tiles would wait for each other.
//
// Along the strip: weights towards the middle (up), four lanes; words for HBM away from it (dn); some
// narrow wires each way. One register per segment, 744 um from one to the next. Pins of a bus stand
// opposite each other, so the wires are straight.
`default_nettype none
module npu_act_seg #(
    parameter int ROWS = 8,
    parameter int XA_W = 12,
    parameter int UM_W = 136,
    parameter int DM_W = 328
) (
    input  wire                      clk,
    input  wire                      rst_n,
    input  wire  [1:0]               grp,       // constant: these are the rows ROWS * grp ...
    // writes: from the middle, and on to the next segment
    input  wire  [3:0]               xw_v_i,
    input  wire  [3:0][4:0]          xw_row_i,
    input  wire  [3:0][XA_W-3:0]     xw_addr_i,
    input  wire  [3:0][71:0]         xw_data_i,
    output logic [3:0]               xw_v_o,
    output logic [3:0][4:0]          xw_row_o,
    output logic [3:0][XA_W-3:0]     xw_addr_o,
    output logic [3:0][71:0]         xw_data_o,
    // along the strip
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
    // tile: a word the cycle after its address
    input  wire  [ROWS-1:0]          x_re,
    input  wire  [ROWS-1:0][XA_W-1:0] x_raddr,
    output logic [ROWS-1:0][71:0]    x_rdata
);
    // Writes have two registers: one for the way to the next segment, one for the memories, which stand along the whole 743 um. The second one holds the
    // inverted word: the synthesis would join two equal ones, and the flip-flops of the kit are inverting anyway.
    logic [3:0]           w_v_n;
    logic [3:0][4:0]      w_row_n;
    logic [3:0][XA_W-3:0] w_addr_n;
    logic [3:0][71:0]     w_data_n;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            xw_v_o <= '0;
            w_v_n  <= '1;
            ul_v_o <= '0;
            dl_v_o <= 1'b0;
            um_o   <= '0;                       // credits and valid bits are among them
            dm_o   <= '0;
        end else begin
            xw_v_o <= xw_v_i;
            w_v_n  <= ~xw_v_i;
            ul_v_o <= ul_v_i;
            dl_v_o <= dl_v_i;
            um_o   <= um_i;
            dm_o   <= dm_i;
        end
    always_ff @(posedge clk) begin
        for (int b = 0; b < 4; b++) begin
            if (xw_v_i[b]) begin
                xw_row_o[b]  <= xw_row_i[b];
                xw_addr_o[b] <= xw_addr_i[b];
                xw_data_o[b] <= xw_data_i[b];
                w_row_n[b]   <= ~xw_row_i[b];
                w_addr_n[b]  <= ~xw_addr_i[b];
                w_data_n[b]  <= ~xw_data_i[b];
            end
            if (ul_v_i[b]) ul_d_o[b] <= ul_d_i[b];
        end
        if (dl_v_i) dl_d_o <= dl_d_i;
    end

    for (genvar r = 0; r < ROWS; r++) begin : row
        // The bank of the last address, one bit per bank, and a set of its own for each half of the word: the selectors decide when the word reaches the tile.
        logic [3:0]       lo, hi_n;
        logic [3:0][71:0] q;
        always_ff @(posedge clk) if (x_re[r]) begin
            lo   <= 4'b1 << x_raddr[r][1:0];
            hi_n <= ~(4'b1 << x_raddr[r][1:0]);
        end
        for (genvar b = 0; b < 4; b++) begin : bank
            ram_1r1w #(.AW(XA_W-2), .DW(72)) u_ram (
                .clk, .we(!w_v_n[b] && ~w_row_n[b] == 5'(int'(grp) * ROWS + r)), .waddr(~w_addr_n[b]), .wdata(~w_data_n[b]),
                .re(x_re[r] && x_raddr[r][1:0] == 2'(b)), .raddr(x_raddr[r][XA_W-1:2]), .rdata(q[b]));
        end
        always_comb begin
            x_rdata[r] = '0;
            for (int b = 0; b < 4; b++) x_rdata[r] |= q[b] & {{36{!hi_n[b]}}, {36{lo[b]}}};
        end
    end
endmodule
`default_nettype wire
