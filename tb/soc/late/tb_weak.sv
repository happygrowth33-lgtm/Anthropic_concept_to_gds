// tb_weak: how long does the stream of one flash channel really stand still when a page has to be read again?
//
// The four readers of the compute die (hbf_rd_lane, 64 pages on the way per lane) on the real read path of the base die (rtl/hbf/hbf_rd_core.sv, which
// repeats a read that fails by itself) and the model of the flash cells. weak_page of the channel comes back uncorrectable at the first weak_n read levels.
// The taker takes a word of all four lanes at once, as weight_stage_ctl does, at most one a cycle, and notes how long it has to wait.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module tb_weak #(
    parameter int BANK_LG = 5, parameter int SLOT_LG = 6, parameter int F_LG = 6
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire  [15:0] cfg_tr,
    input  wire  [31:0] cfg_rate,       // link, thousandths of a byte per cycle
    input  wire         cfg_retry_host,
    input  wire  [23:0] weak_page,
    input  wire  [2:0]  weak_n,
    input  wire  [31:0] take_from, take_of,     // the taker rests take_of - take_from of take_of cycles
    input  wire         cmd_valid,
    output logic        cmd_ready,
    input  wire  [21:0] cmd_page,
    input  wire  [15:0] cmd_pages,
    output logic [31:0] cycles, n_words, senses,
    output logic [31:0] gap,            // longest time without a word for the taker, since clr
    output logic [31:0] gap_end,        // and when it ended
    output logic [31:0] dry,            // all cycles without a word
    output logic [31:0] n_fatal, n_wrong,
    output logic [31:0] t_first, t_good,        // first sense of the weak page begins; its last beat is there
    input  wire         clr
);
    localparam int PL_LG = BANK_LG + 2, NP = 1 << PL_LG;
    logic began, rst_i;                 // registers start with random contents, so nothing counts before the first reset
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;
    logic [3:0] arv, arr, rv, crv, pass, rdy, wv, fat, rr;
    logic [3:0][13:0] ari, rid;
    logic [3:0][35:0] ara;
    logic [3:0][7:0]  arl;
    logic [3:0][8:0]  aru, ru;
    logic [3:0][511:0] rd, wd;
    logic [1:0]                 nc_valid, nc_ready, nd_valid, nd_free, nq_valid;
    logic [1:0][2:0]            nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]      nc_plane, nd_plane;
    logic [1:0][22-PL_LG:0]     nc_row;
    logic [1:0][4:0]            nd_beat;
    logic [1:0][1151:0]         nq_data;
    logic [NP-1:0]              np_data, np_idle;
    hbf_rd_core #(.PL_LG(PL_LG), .SCR(0)) u_core (
        .clk, .rst_n(rst_i), .cfg_retry_host, .cfg_max_lvl(3'd3), .cfg_cecc_thr(3'd4), .cfg_batch_wait('0), .cfg_thr_gap('0),
        .thr_severe(1'b0), .idle(), .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(crv), .r_ready(rr & pass), .r_id(rid), .r_data(rd), .r_resp(), .r_last(), .r_user(ru),
        .lk_valid(), .lk_block(), .lk_retired(1'b0), .lk_over(1'b0), .lk_blank(1'b0), .ue_valid(), .ue_page(), .ue_retire('0),
        .pe_valid(), .pe_page(), .pe_lvl(), .pe_ncorr(), .pe_uecc(), .pe_erased(),
        .pw_page(), .pw_tag(), .pw_hit(1'b0), .pw_part(1'b0), .fw_valid(1'b0), .fw_ready(), .fw_tag('0), .fw_pair('0), .fw_there('0), .fw_data('0),
        .inv_valid(1'b0), .inv_page('0), .inv_block(1'b0), .wr_busy('0), .rd_pend(), .rd_lat(),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .bq_own(1'b0), .bq_sel('0), .bq_data());
    nand_weak #(.PL_LG(PL_LG)) u_nand (
        .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk('0), .cfg_tr_wl('0), .cfg_tprog('0), .cfg_ters('0), .cfg_rber('0),
        .cfg_shift_pm('0), .cfg_shift_max(3'd3), .cfg_bad_page('1), .cfg_pfail_pm('0), .cfg_stall_pm('0), .cfg_use_mem(1'b0), .weak_page, .weak_n,
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail(),
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid('0), .ni_plane('0), .ni_beat('0), .ni_data('0),
        .senses, .opens(), .sense_ns());
    // the link: a token bucket, round robin by beats
    int         credit, left;
    logic [1:0] rot, rot_nx;
    assign rv = crv & pass;
    always_comb begin
        left   = credit + int'(cfg_rate) > 512000 ? 512000 : credit + int'(cfg_rate);
        pass   = '0;
        rot_nx = rot;
        for (int i = 0; i < 4; i++)
            if (crv[2'(rot + 2'(i))] && left >= 64000) begin
                pass[2'(rot + 2'(i))] = 1'b1;
                left  -= 64000;
                rot_nx = 2'(rot + 2'(i) + 2'd1);
            end
    end
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            credit <= 0;
            rot    <= '0;
        end else begin
            credit <= left + 64000 * $countones(pass & ~rr);
            rot    <= rot_nx;
        end
    logic take, turn;
    int   phase;
    assign turn = phase < int'(take_from);
    assign take = &wv && turn;
    assign cmd_ready = &rdy;
    logic [3:0] bad;
    for (genvar p = 0; p < 4; p++) begin : lane
        logic bwe, bre;
        logic [SLOT_LG+5:0] bwa, bra;
        logic [511:0] bwd, brd;
        hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG)) u_rd (
            .clk, .rst_n, .lane_id(2'(p)), .cfg_burst(1'b1), .cmd_valid(cmd_valid && cmd_ready), .cmd_ready(rdy[p]),
            .cmd_page, .cmd_groups(cmd_pages), .cmd_grp_pages((SLOT_LG+1)'(1)), .cmd_replay(8'd1),
            .ar_valid(arv[p]), .ar_ready(arr[p]), .ar_id(ari[p]), .ar_addr(ara[p]), .ar_len(arl[p]), .ar_user(aru[p]),
            .r_valid(rv[p]), .r_ready(rr[p]), .r_id(rid[p]), .r_data(rd[p]), .r_user(ru[p]),
            .buf_we(bwe), .buf_waddr(bwa), .buf_wdata(bwd), .buf_re(bre), .buf_raddr(bra), .buf_rdata(brd),
            .w_valid(wv[p]), .w_ready(take), .w_data(wd[p]), .ev_fatal(fat[p]), .ev_refresh(), .ev_code(), .ev_page());
        ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (.clk, .we(bwe), .waddr(bwa), .wdata(bwd), .re(bre), .raddr(bra), .rdata(brd));
        // the words must come in the order of the pages, each once: the bench always asks for one long run of pages from page 0 on
        logic [27:0] at;
        assign bad[p] = take && wd[p][31:0] != {2'b0, at[27:6], 2'(p), at[5:0]};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) at <= '0;
            else if (take) at <= at + 1'b1;
    end
    logic        run;                   // the stream has begun
    logic [31:0] w;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {cycles, n_words, gap, gap_end, dry, n_fatal, n_wrong, w} <= '0;
            {t_first, t_good} <= '1;
            run   <= 1'b0;
            phase <= 0;
        end else begin
            cycles  <= cycles + 1;
            phase   <= phase + 1 >= int'(take_of) ? 0 : phase + 1;
            n_words <= n_words + 32'(take);
            n_fatal <= n_fatal + 32'($countones(fat));
            n_wrong <= n_wrong + 32'($countones(bad));
            if (take) run <= 1'b1;
            w <= turn ? (&wv ? '0 : w + 1) : w;
            if (clr) {gap, dry} <= '0;
            else if (run && turn && !(&wv)) begin
                dry <= dry + 1;
                if (w + 1 > gap) begin
                    gap     <= w + 1;
                    gap_end <= cycles;
                end
            end
            for (int c = 0; c < 2; c++) if (nc_valid[c] && nc_ready[c] && nc_op[c] == 3'd0 && {1'b0, nc_row[c], nc_plane[c]} == weak_page && t_first == '1) t_first <= cycles;
            for (int p = 0; p < 4; p++) if (rv[p] && rr[p] && rd[p][29:6] == weak_page && ru[p][5:2] == 4'd0) t_good <= cycles;
        end
endmodule
`default_nettype wire
