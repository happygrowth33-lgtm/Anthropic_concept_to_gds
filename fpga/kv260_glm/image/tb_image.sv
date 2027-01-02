// Cells of an image against the circuits. Two things, both without a clock of the product:
//  1. tb/hbf_boot/nand_full.sv, filled as the benches fill it (+mem=: 64-byte words, SCR = 1), gives the cells of pages from +first= on to +cells=
//  2. cells of the image (+raw=) go through the decoder and the scrambler of the base die (hbf_ecc_dec, hbf_scr); data and status go to +read=
`default_nettype none
module tb_image
    import hbf_mgt_pkg::PB_W;
#(
    parameter int PL_LG = 4, BLK_LG = 10, MEM_LG = 14
);
    localparam int PG_W = PB_W + BLK_LG + PL_LG;
    logic clk = 0, rst_n = 0;
    always #1 clk = ~clk;

    logic                bk_valid = 0;
    logic [PG_W-1:0]     bk_page = '0;
    logic [4:0]          bk_beat = '0;
    logic [1151:0]       bk_q;
    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .MEM_LG(MEM_LG), .SCR(1)) u_nand (
        .clk, .rst_n, .cfg_tr('0), .cfg_tr_blk('0), .cfg_tr_wl('0), .cfg_tprog('0), .cfg_ters('0), .cfg_rber('0), .cfg_shift_pm('0), .cfg_shift_max('0),
        .cfg_bad_page('1), .cfg_pfail_pm('0), .cfg_stall_pm('0), .cfg_use_mem(1'b1), .cfg_new(1'b0), .cfg_fbad_pm('0), .cfg_trst_up('0), .cfg_trst('0),
        .bk_valid, .bk_op(3'd0), .bk_page, .bk_beat, .bk_data('0), .bk_q, .bk_next(), .nr_ready(),
        .nc_valid('0), .nc_ready(), .nc_op('0), .nc_plane('0), .nc_row('0), .nc_lvl('0), .np_data(), .np_idle(), .np_fail(),
        .nd_valid('0), .nd_plane('0), .nd_beat('0), .nd_free('0), .nq_valid(), .nq_data(), .ni_valid('0), .ni_plane('0), .ni_beat('0), .ni_data('0),
        .senses(), .opens(), .sense_ns());

    logic                v = 0, o_v, o_uecc, o_erased;
    logic [575:0]        code = '0;
    logic [23:0]         at = '0, o_at;          // {page of the block, plane, word}
    logic [511:0]        o_data, pat;
    logic [2:0]          o_ncorr;
    hbf_ecc_dec #(.TAG_W(24)) u_dec (.clk, .rst_n, .v, .tag(at), .code, .o_v, .o_tag(o_at), .o_data, .o_ncorr, .o_uecc, .o_erased);
    hbf_scr u_scr (.pg(o_at[23:14]), .plane(o_at[13:6]), .beat(o_at[5:0]), .pat);

    string cells_n, raw_n, read_n;
    int    first, pages, fc, fr, fo, got = 0;
    always @(posedge clk) if (rst_n && o_v) begin
        $fdisplay(fo, "%h %h %h %h", o_data ^ pat, o_ncorr, o_uecc, o_erased);
        got++;
    end
    initial begin
        logic [575:0] w;
        void'($value$plusargs("cells=%s", cells_n)); void'($value$plusargs("raw=%s", raw_n)); void'($value$plusargs("read=%s", read_n));
        void'($value$plusargs("first=%d", first)); void'($value$plusargs("pages=%d", pages));
        fc = $fopen(cells_n, "w"); fr = $fopen(raw_n, "r"); fo = $fopen(read_n, "w");
        if (fc == 0 || fr == 0 || fo == 0) $fatal(1, "files");
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (4) @(negedge clk);
        for (int p = first; p < first + pages; p++)
            for (int k = 0; k < 32; k++) begin
                bk_valid = 1; bk_page = PG_W'(p); bk_beat = 5'(k);
                for (int h = 0; h < 2; h++) begin
                    if ($fscanf(fr, "%h", w) != 1) $fatal(1, "raw file too short");
                    v = 1; code = w;
                    at = {10'(p >> PL_LG) & 10'((1 << BLK_LG) - 1), 8'(p & ((1 << PL_LG) - 1)), 5'(k), 1'(h)};
                    @(negedge clk);
                    bk_valid = 0;
                end
                $fdisplay(fc, "%h\n%h", bk_q[575:0], bk_q[1151:576]);
            end
        v = 0;
        repeat (20) @(negedge clk);
        if (got != pages * 64) $fatal(1, "%0d words came out", got);
        $display("DONE %0d pages", pages);
        $finish;
    end
endmodule
`default_nettype wire
