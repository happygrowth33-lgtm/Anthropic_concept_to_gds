// tile_att: an attention tile as the network sees it: attn_tile (rows, buffer, results), tile_ctl (records, loads, requests), tile_out (rounding, stores) and their RAMs.
// Ports: the socket of a mesh_node (docs/design/mesh.md) and the place of this node. The two routers are not in here.
`default_nettype none
module tile_att import soc_rec_pkg::*, tile_pkg::*; #(
    parameter int DIE_LG  = 1,                  // bits of a token number below its set: {die, vector tile, half, low 2}; the tile has 2 to the sum of them rows
    parameter int VT_LG   = 3,
    parameter int HALF_LG = 1,
    parameter int COL_LG  = 3,                  // tiles in a row of tiles, log2
    parameter int ROW_LG  = 2,                  // rows of tiles in a half, log2
    parameter int TILE_Y0 = 1,                  // first of them in half 0 and 1
    parameter int TILE_Y1 = 8,
    parameter int PORT_LG = 4,                  // memory ports of a half, log2
    parameter int NEAR0   = 5,                  // rows of the ports: near and far row of half 0, of half 1
    parameter int FAR0    = 0,
    parameter int NEAR1   = 7,
    parameter int FAR1    = 12,
    parameter int CTL_Y   = 6,                  // the controller stands at (0, CTL_Y)
    parameter int REQ_LG  = 6,                  // requests of a half, log2
    parameter int NR      = 64,                 // rows per result port: 64, 32, 16, 8; more than the tile has counts as all of them
    parameter int SLOT_LG = 5,                  // blocks in the buffer, log2
    parameter int FIFO_LG = 7,                  // operand words on their way, log2
    parameter int WAIT_X  = 16,                 // cycles that a request waits for others to the same row of ports: operands and weights; entries of a list
    parameter int WAIT_E  = 512
) (
    input  wire            clk,
    input  wire            rst_n,
    input  wire  [3:0]     x,                   // this node, static
    input  wire  [4:0]     y,
    input  wire            die,
    output logic           mi_valid,            // memory plane: results out
    input  wire            mi_ready,
    output logic [2115:0]  mi_d,
    input  wire            mo_valid,            // blocks, lists, operands in
    input  wire  [2115:0]  mo_d,
    output logic           si_valid,            // second plane: requests, ADD, ACK, answers of registers out
    input  wire            si_ready,
    output logic [633:0]   si_d,
    input  wire            so_valid,            // ADD, ACK, records, registers in
    input  wire  [633:0]   so_d,
    output logic           err,                 // an error bit is set (register 0x104)
    output logic           beat,                // attn_tile works, its banks are in use: only for counting
    output logic [1:0]     x_busy
);
    localparam int R_W  = DIE_LG + VT_LG + HALF_LG + 2;
    localparam int ROWS = 1 << R_W;
    localparam int NRE  = NR > ROWS ? ROWS : NR;
    localparam int NP   = ROWS / NRE;
    localparam int YR_W = $clog2(NRE);
    localparam int MA_W = YR_W + 4;
    localparam int HA_W = B_W + 2;
    localparam int LI_W = 32 * F_LIST_ITEM_UNIT_W;

    logic                        half;
    logic [5:0]                  tile;
    logic [15:0]                 cfg_c;
    logic [5:0]                  cfg_k;
    logic                        x_valid, x_ready, x_bank;
    logic [R_W-1:0]              x_row;
    logic [6:0]                  x_addr;
    logic [511:0]                x_data;
    logic                        job_valid, job_ready, job_att, job_bank;
    logic [7:0]                  job_tok, job_tag, job_beats;
    logic [HA_W-1:0]             job_addr, blk_addr, kr_addr;
    logic [15:0]                 job_outs;
    logic                        blk_valid, blk_ready, blk_last;
    logic [4:0]                  blk_len;
    logic                        kr_valid, kr_ready, kd_valid;
    logic [SLOT_LG-1:0]          kr_tag, kd_tag;
    logic [2047:0]               kd_data;
    logic [NP-1:0]               y_valid, y_ready, y_last;
    logic [NP-1:0][7:0]          y_tag;
    logic [NP-1:0][15:0]         y_out;
    logic [NP-1:0][YR_W-1:0]     y_row;
    logic [NP-1:0][51:0]         y_data;
    logic                        o_valid, o_ready, o_last;
    logic [7:0]                  o_tag;
    logic [R_W-1:0]              o_row;
    logic [5:0]                  o_word;
    logic [3:0][15:0]            o_data;
    logic                        ctx_valid, go_valid, ack_own, ack_far, end_valid, bad_ack, wait_place;
    logic [QN_LG-1:0]            ctx_slot, go_slot, end_slot;
    ctx_t                        ctx;
    logic [4:0]                  ack_port;
    logic [1:0]                  ack_i;
    logic                        f_we, f_re, t_re, l_we, l_re;
    logic [FIFO_LG-1:0]          f_wa, f_ra;
    logic [2064:0]               f_wd, f_rd;
    logic [3:0]                  t_we, l_wa, l_ra;
    logic [REQ_LG-1:0]           t_wa, t_ra;
    logic [31:0]                 t_wd;
    logic [3:0][31:0]            t_rd;
    logic [LI_W-1:0]             l_wd, l_rd;
    logic [NP-1:0][31:0]         m_we;
    logic [NP-1:0][MA_W-1:0]     m_wa;
    logic [NP-1:0][31:0][7:0]    m_wd, m_rd;
    logic [NP-1:0]               m_re;
    logic [MA_W-1:0]             m_ra;

    attn_tile #(.ROWS(ROWS), .SLOT_LG(SLOT_LG), .HA_W(HA_W), .HT_W(SLOT_LG), .TAG_W(8), .OUT_W(16), .NR(NRE), .YF_LG(YR_W + 1)) u_tile (
        .clk, .rst_n, .cfg_c, .cfg_k, .x_valid, .x_ready, .x_bank, .x_row, .x_addr, .x_data, .x_busy,
        .job_valid, .job_ready, .job_att, .job_bank, .job_tok, .job_tag, .job_addr, .job_beats, .job_outs, .job_psum(1'b0),
        .blk_valid, .blk_ready, .blk_addr, .blk_len, .blk_last, .kr_valid, .kr_ready, .kr_addr, .kr_tag, .kd_valid, .kd_tag, .kd_data,
        .p_valid('0), .p_ready(), .p_data('0), .y_valid, .y_ready, .y_tag, .y_out, .y_row, .y_last, .y_data,
        .o_valid, .o_ready, .o_tag, .o_row, .o_word, .o_last, .o_data, .beat);

    tile_ctl #(.DIE_LG(DIE_LG), .VT_LG(VT_LG), .HALF_LG(HALF_LG), .COL_LG(COL_LG), .ROW_LG(ROW_LG), .TILE_Y0(TILE_Y0), .TILE_Y1(TILE_Y1), .PORT_LG(PORT_LG),
               .NEAR0(NEAR0), .FAR0(FAR0), .NEAR1(NEAR1), .FAR1(FAR1), .CTL_Y(CTL_Y), .REQ_LG(REQ_LG), .SLOT_LG(SLOT_LG), .FIFO_LG(FIFO_LG), .WAIT_X(WAIT_X), .WAIT_E(WAIT_E)) u_ctl (
        .clk, .rst_n, .x, .y, .die, .half, .tile, .mo_valid, .mo_d, .si_valid, .si_ready, .si_d, .so_valid, .so_d,
        .cfg_c, .cfg_k, .x_valid, .x_ready, .x_bank, .x_row, .x_addr, .x_data, .x_busy,
        .job_valid, .job_ready, .job_att, .job_bank, .job_tok, .job_tag, .job_addr, .job_beats, .job_outs,
        .blk_valid, .blk_ready, .blk_addr, .blk_len, .blk_last, .kr_valid, .kr_ready, .kr_addr, .kr_tag, .kd_valid, .kd_tag, .kd_data,
        .att_done(o_valid && o_ready && o_last), .beat,
        .ctx_valid, .ctx_slot, .ctx, .go_valid, .go_slot, .ack_own, .ack_port, .ack_far, .ack_i, .end_valid, .end_slot, .bad_ack,
        .out_word(mi_valid && mi_ready), .out_wait(wait_place),
        .f_we, .f_wa, .f_wd, .f_re, .f_ra, .f_rd, .t_we, .t_wa, .t_wd, .t_re, .t_ra, .t_rd, .l_we, .l_wa, .l_wd, .l_re, .l_ra, .l_rd, .err);

    tile_out #(.DIE_LG(DIE_LG), .VT_LG(VT_LG), .HALF_LG(HALF_LG), .COL_LG(COL_LG), .PORT_LG(PORT_LG), .NEAR0(NEAR0), .FAR0(FAR0), .NEAR1(NEAR1), .FAR1(FAR1), .NR(NRE)) u_out (
        .clk, .rst_n, .die, .half, .tile, .ctx_valid, .ctx_slot, .ctx, .go_valid, .go_slot,
        .y_valid, .y_ready, .y_out, .y_row, .y_last, .y_data, .o_valid, .o_ready, .o_row, .o_word, .o_last, .o_data,
        .m_we, .m_wa, .m_wd, .m_re, .m_ra, .m_rd, .mi_valid, .mi_ready, .mi_d,
        .ack_own, .ack_port, .ack_far, .ack_i, .end_valid, .end_slot, .bad_ack, .wait_place);

    // ------------------------------------------------------------ RAMs
    ram_1r1w #(.AW(FIFO_LG), .DW(2065)) u_fifo (.clk, .we(f_we), .waddr(f_wa), .wdata(f_wd), .re(f_re), .raddr(f_ra), .rdata(f_rd));
    ram_1r1w #(.AW(4), .DW(LI_W))       u_list (.clk, .we(l_we), .waddr(l_wa), .wdata(l_wd), .re(l_re), .raddr(l_ra), .rdata(l_rd));
    // request table, 88 bits: base; len (live stands in tile_ctl); fbase; {acc, cap}. The last two are for forms that come later
    localparam int TW [4] = '{25, 21, 25, 21};
    for (genvar i = 0; i < 4; i++) begin : tab
        logic [TW[i]-1:0] q;
        ram_1r1w #(.AW(REQ_LG), .DW(TW[i])) u_ram (.clk, .we(t_we[i]), .waddr(t_wa), .wdata(t_wd[TW[i]-1:0]), .re(t_re), .raddr(t_ra), .rdata(q));
        assign t_rd[i] = 32'(q);
    end
    // results: two pages of 256 bytes per row, 32 byte lanes
    for (genvar p = 0; p < NP; p++) begin : res
        for (genvar i = 0; i < 32; i++) begin : lane
            ram_1r1w #(.AW(MA_W), .DW(8)) u_ram (.clk, .we(m_we[p][i]), .waddr(m_wa[p]), .wdata(m_wd[p][i]), .re(m_re[p]), .raddr(m_ra), .rdata(m_rd[p][i]));
        end
    end

`ifndef SYNTHESIS
    logic armed;                                        // assertions count from the first reset on, not on the random values before it
    /* verilator lint_off SYNCASYNCNET */               // assertions read the reset
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    // results come in the order of the jobs: tile_out counts on it and does not look at the names
    logic [7:0] y_wait;
    a_tag: assert property (@(posedge clk) disable iff (!rst_n || !armed) o_valid |-> o_tag < 8'd4);
    /* verilator lint_on SYNCASYNCNET */
    assign y_wait = y_tag[0];
`endif
endmodule
`default_nettype wire
