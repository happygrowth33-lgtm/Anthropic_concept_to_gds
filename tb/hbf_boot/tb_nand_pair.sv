// The new core-die model next to the old one, same traffic, new pins tied off: every output has to
// be the same in every cycle. With ONLY = 1 (old) or 2 (new) one of them runs alone, to compare speed.
//
// Each plane is served by a small process that does what a controller may do: page reads with the next
// sense while the latch is still being emptied, dropped pages, blocks erased and programmed.
`default_nettype none
module tb_nand_pair
    import hbf_mgt_pkg::PB_W;
#(
    parameter int PL_LG  = 6,
    parameter int BLK_LG = 10,
    parameter int TDL    = 8,
    parameter int ONLY   = 0
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire  [15:0] cfg_tr, cfg_tr_blk, cfg_tr_wl,
    input  wire  [31:0] cfg_tprog, cfg_ters,
    input  wire  [9:0]  cfg_write_pm,           // share of the jobs that erase and program
    input  wire  [9:0]  cfg_drop_pm,            // share of the pages that are dropped unread
    input  wire         cfg_seq,                // 1: beats in order without gaps, as the read path does it
    input  wire         cfg_idle,               // 1: no traffic
    output logic [31:0] n_pages, n_progs, n_diff, n_words
);
    localparam int NP = 1 << PL_LG;
    logic began, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;

    logic [1:0]                  nc_valid, nd_valid, nd_free, ni_valid;
    logic [1:0][2:0]             nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]       nc_plane, nd_plane, ni_plane;
    logic [1:0][PB_W+BLK_LG-1:0] nc_row;
    logic [1:0][4:0]             nd_beat, ni_beat;
    logic [1:0][1151:0]          ni_data;
    // outputs of the two models
    logic [1:0][1:0]             ready, qv;
    logic [1:0][NP-1:0]          data, idle, failed;
    logic [1:0][1:0][1151:0]     qd;
    logic [1:0][31:0]            senses, opens;
    logic [1:0][47:0]            ns;

    if (ONLY != 2) begin : old
        nand_model #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL)) u_nand (
            .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog, .cfg_ters, .cfg_rber(0), .cfg_shift_pm(0), .cfg_shift_max(0),
            .cfg_bad_page('1), .cfg_pfail_pm(0), .cfg_stall_pm(0), .cfg_use_mem(1'b0),
            .nc_valid, .nc_ready(ready[0]), .nc_op, .nc_plane, .nc_row({nc_row[1][22-PL_LG:0], nc_row[0][22-PL_LG:0]}), .nc_lvl,
            .np_data(data[0]), .np_idle(idle[0]), .np_fail(failed[0]), .nd_valid, .nd_plane, .nd_beat, .nd_free,
            .nq_valid(qv[0]), .nq_data(qd[0]), .ni_valid, .ni_plane, .ni_beat, .ni_data,
            .senses(senses[0]), .opens(opens[0]), .sense_ns(ns[0]));
    end
    if (ONLY != 1) begin : new_
        nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(TDL)) u_nand (
            .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog, .cfg_ters, .cfg_rber(0), .cfg_shift_pm(0), .cfg_shift_max(0),
            .cfg_bad_page('1), .cfg_pfail_pm(0), .cfg_stall_pm(0), .cfg_use_mem(1'b0),
            .cfg_new(1'b0), .cfg_fbad_pm('0), .cfg_trst_up('0), .cfg_trst('0),
            .bk_valid(1'b0), .bk_op('0), .bk_page('0), .bk_beat('0), .bk_data('0), .bk_q(), .bk_next(), .nr_ready(),
            .nc_valid, .nc_ready(ready[1]), .nc_op, .nc_plane, .nc_row, .nc_lvl,
            .np_data(data[1]), .np_idle(idle[1]), .np_fail(failed[1]), .nd_valid, .nd_plane, .nd_beat, .nd_free,
            .nq_valid(qv[1]), .nq_data(qd[1]), .ni_valid, .ni_plane, .ni_beat, .ni_data,
            .senses(senses[1]), .opens(opens[1]), .sense_ns(ns[1]));
    end
    localparam int R = ONLY == 2 ? 1 : 0;       // whose outputs steer the traffic

    // ------------------------------------------------------------ traffic
    // read side:  0 nothing sensed, 1 sensed or on its way; write side: a block at a time
    int                 rd_left [NP];           // beats of the page in the latch that are not read yet
    bit                 sensed  [NP];           // a sense has been given and its page not been taken yet
    bit                 second  [NP];           // and one more behind it
    int                 w_st    [NP];           // 0 reading, 1 erase wanted, 2 erasing, 3 filling, 4 program wanted, 5 programming
    logic [PB_W-1:0]    w_blk   [NP];
    int                 w_page  [NP], w_end [NP], w_fill [NP];
    logic [4:0]         mix     [NP];           // order of the beats
    int                 quiet   [NP];           // cycles since the last command
    int                 rp [2], cp [2], ip [2];
    int                 drain [2];

    task automatic drive(input int c);
        automatic int p;
        nc_valid[c] <= 1'b0;
        nd_valid[c] <= 1'b0;
        nd_free[c]  <= 1'b0;
        ni_valid[c] <= 1'b0;
        // data out: one page after the other
        p = drain[c];
        if (p >= 0) begin
            nd_valid[c] <= 1'b1;
            nd_plane[c] <= PL_LG'(p);
            nd_beat[c]  <= 5'(32 - rd_left[p]) ^ mix[p];
            nd_free[c]  <= rd_left[p] == 1;
            rd_left[p]--;
            if (rd_left[p] == 0) begin
                drain[c]  = -1;
                sensed[p] = second[p];
                second[p] = 0;
                quiet[p]  = 0;
                n_pages  <= n_pages + 32'd1;
            end
        end else
            for (int i = 0; i < NP/2 && drain[c] < 0; i++) begin
                p = 2 * ((rp[c] + i) % (NP/2)) + c;
                if (sensed[p] && w_st[p] == 0 && data[R][p] && quiet[p] > 3 && (cfg_seq || $urandom_range(3) == 0)) begin
                    rp[c]    = p/2 + 1;
                    drain[c] = p;
                    rd_left[p] = 32;
                    mix[p]     = cfg_seq ? 5'd0 : 5'($urandom);
                end
            end
        // data in
        p = 2 * ip[c] + c;
        if (w_st[p] == 3) begin
            ni_valid[c] <= 1'b1;
            ni_plane[c] <= PL_LG'(p);
            ni_beat[c]  <= 5'(w_fill[p]) ^ mix[p];
            for (int i = 0; i < 36; i++) ni_data[c][32*i +: 32] <= $urandom;
            w_fill[p]++;
            if (w_fill[p] == 32) begin
                w_st[p]  = 4;
                quiet[p] = 0;
                ip[c]    = (ip[c] + 1) % (NP/2);
            end
        end else ip[c] = (ip[c] + 1) % (NP/2);
        // commands: the first plane from cp on that wants one
        for (int i = 0; i < NP/2; i++) begin
            p = 2 * ((cp[c] + i) % (NP/2)) + c;
            if (idle[R][p] && quiet[p] > 3 && !(drain[c] == p && rd_left[p] < 2)) begin
                automatic logic [2:0] op = 3'd7;
                automatic logic [PB_W+BLK_LG-1:0] row = (PB_W+BLK_LG)'($urandom);
                if ($urandom_range(3) != 0) row = {nc_row[c][PB_W+BLK_LG-1:BLK_LG], BLK_LG'($urandom)};  // often the open block
                unique case (w_st[p])
                    0: if (!sensed[p] && $urandom_range(999) < 32'(cfg_write_pm)) begin
                        w_st[p]   = 1;
                        w_blk[p]  = PB_W'($urandom);
                        w_page[p] = 0;
                        w_end[p]  = int'($urandom_range(3));
                    end else if (sensed[p] && !second[p] && drain[c] != p && data[R][p] && $urandom_range(999) < 32'(cfg_drop_pm)) begin
                        op        = 3'd3;       // look at the next page instead
                        sensed[p] = 0;
                    end else if (!sensed[p]) begin
                        op        = 3'd0;
                        sensed[p] = 1;
                    end else if (!second[p] && data[R][p] && (cfg_seq || drain[c] == p)) begin
                        op        = 3'd0;
                        second[p] = 1;
                    end
                    1: begin
                        op      = 3'd2;
                        row     = {w_blk[p], BLK_LG'($urandom)};
                        w_st[p] = 2;
                    end
                    2: begin
                        w_st[p]   = 3;
                        w_fill[p] = 0;
                        mix[p]    = 5'($urandom);
                    end
                    4: begin
                        op      = 3'd1;
                        row     = {w_blk[p], BLK_LG'(w_page[p])};
                        w_st[p] = 5;
                        n_progs <= n_progs + 32'd1;
                    end
                    5: if (w_page[p] == w_end[p]) w_st[p] = 0;
                       else begin
                           w_page[p]++;
                           w_st[p]   = 3;
                           w_fill[p] = 0;
                           mix[p]    = 5'($urandom);
                       end
                    default: ;
                endcase
                if (op != 3'd7) begin
                    nc_valid[c] <= 1'b1;
                    nc_op[c]    <= op;
                    nc_plane[c] <= PL_LG'(p);
                    nc_row[c]   <= row;
                    nc_lvl[c]   <= 3'($urandom);
                    quiet[p]    = 0;
                    cp[c]       = p/2 + 1;
                    break;
                end
            end
        end
    endtask

    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            for (int p = 0; p < NP; p++) begin
                rd_left[p] = 0; sensed[p] = 0; second[p] = 0; w_st[p] = 0; quiet[p] = 9;
            end
            for (int c = 0; c < 2; c++) begin
                rp[c] = 0; cp[c] = 0; ip[c] = 0; drain[c] = -1;
            end
            nc_valid <= '0;
            nd_valid <= '0;
            nd_free  <= '0;
            ni_valid <= '0;
            n_pages  <= '0;
            n_progs  <= '0;
            n_diff   <= '0;
            n_words  <= '0;
            {nc_op, nc_plane, nc_row, nc_lvl, nd_plane, nd_beat, ni_plane, ni_beat, ni_data} <= '0;
        end else begin
            if (cfg_idle) begin
                nc_valid <= '0;
                nd_valid <= '0;
                ni_valid <= '0;
            end else begin
                for (int p = 0; p < NP; p++) quiet[p]++;
                for (int c = 0; c < 2; c++) drive(c);
            end
            if (ONLY == 0) begin
                if (ready[0] != ready[1] || qv[0] != qv[1] || data[0] != data[1] || idle[0] != idle[1] || failed[0] != failed[1] ||
                    senses[0] != senses[1] || opens[0] != opens[1] || ns[0] != ns[1]) begin
                    n_diff <= n_diff + 32'd1;
                    if (n_diff < 5) $display("pins differ at %0t: ready %h %h valid %h %h data %h %h idle %h %h", $time, ready[0], ready[1],
                                             qv[0], qv[1], data[0], data[1], idle[0], idle[1]);
                end
                for (int c = 0; c < 2; c++) if (qv[0][c]) begin
                    n_words <= n_words + 32'd1;
                    if (qd[0][c] != qd[1][c]) begin
                        n_diff <= n_diff + 32'd1;
                        if (n_diff < 5) $display("data differ at %0t, channel %0d", $time, c);
                    end
                end
            end
        end
endmodule
`default_nettype wire
