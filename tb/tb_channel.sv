// Read path only: four lanes against the channel model, checked beat by beat.
`default_nettype none
module tb_channel #(
    parameter int BANK_LG = 4,                  // banks per lane
    parameter int SLOT_LG = 6,
    parameter int WIN     = 8,
    parameter int LATER_LG = 12, ROUNDS_LG = 15 // as in hbf_rd_lane
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_burst,
    input  wire  [15:0] cfg_tr, cfg_tr_blk, cfg_tr_wl, cfg_lat,
    input  wire  [9:0]  cfg_rate, cfg_retry_pm, cfg_cecc_pm, cfg_stall_pm, cfg_wstall_pm,
    input  wire  [23:0] cfg_bad_page,
    input  wire         cfg_shuffle,
    input  wire         cmd_valid,
    output logic        cmd_ready,
    input  wire  [21:0] cmd_page,
    input  wire  [15:0] cmd_groups,
    input  wire  [6:0]  cmd_grp_pages,
    input  wire  [7:0]  cmd_replay,
    output logic [31:0] beats, mismatches, fatals, refreshes, senses, opens, cycles, cmds,
    output logic [47:0] sense_ns,
    output logic [7:0]  viol,
    output logic [3:0]  ev_code,                // of the last lost page
    output logic        idle
);
    logic [3:0] arv, arr, rv, rr, wv, wr, rdy, evf, evr, exp_idle;
    logic [3:0][13:0] ari, rid;
    logic [3:0][35:0] ara;
    logic [3:0][7:0]  arl;
    logic [3:0][8:0]  aru, ru;
    logic [3:0][511:0] rd, wd;
    logic [3:0] mis;
    logic [3:0][3:0] evc;
    assign cmd_ready = &rdy;
    assign idle      = &exp_idle;

    hbf_ch_model #(.BANK_LG(BANK_LG+2)) u_hbf (
        .clk, .rst_n, .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_lat, .cfg_rate, .cfg_shuffle, .cfg_retry_pm, .cfg_cecc_pm, .cfg_stall_pm,
        .cfg_bad_page, .cfg_use_mem(1'b0),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru), .viol, .senses, .opens, .sense_ns);

    for (genvar p = 0; p < 4; p++) begin : lane
        logic bwe, bre;
        logic [SLOT_LG+5:0] bwa, bra;
        logic [511:0] bwd, brd;
`ifdef GATES
        if (p == 2) begin : dut
            hbf_rd_lane_gates u_rd (
                .clk, .rst_n, .lane_id(2'(p)), .cfg_burst, .cmd_valid(cmd_valid && cmd_ready), .cmd_ready(rdy[p]),
                .cmd_page, .cmd_groups, .cmd_grp_pages((SLOT_LG+1)'(cmd_grp_pages)), .cmd_replay,
                .ar_valid(arv[p]), .ar_ready(arr[p]), .ar_id(ari[p]), .ar_addr(ara[p]), .ar_len(arl[p]), .ar_user(aru[p]),
                .r_valid(rv[p]), .r_ready(rr[p]), .r_id(rid[p]), .r_data(rd[p]), .r_user(ru[p]),
                .buf_we(bwe), .buf_waddr(bwa), .buf_wdata(bwd), .buf_re(bre), .buf_raddr(bra), .buf_rdata(brd),
                .w_valid(wv[p]), .w_ready(wr[p]), .w_data(wd[p]),
                .ev_fatal(evf[p]), .ev_refresh(evr[p]), .ev_code(evc[p]), .ev_page());
        end else
`endif
        begin : dut
            hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .WIN(WIN), .LATER_LG(LATER_LG), .ROUNDS_LG(ROUNDS_LG)) u_rd (
                .clk, .rst_n, .lane_id(2'(p)), .cfg_burst, .cmd_valid(cmd_valid && cmd_ready), .cmd_ready(rdy[p]),
                .cmd_page, .cmd_groups, .cmd_grp_pages((SLOT_LG+1)'(cmd_grp_pages)), .cmd_replay,
                .ar_valid(arv[p]), .ar_ready(arr[p]), .ar_id(ari[p]), .ar_addr(ara[p]), .ar_len(arl[p]), .ar_user(aru[p]),
                .r_valid(rv[p]), .r_ready(rr[p]), .r_id(rid[p]), .r_data(rd[p]), .r_user(ru[p]),
                .buf_we(bwe), .buf_waddr(bwa), .buf_wdata(bwd), .buf_re(bre), .buf_raddr(bra), .buf_rdata(brd),
                .w_valid(wv[p]), .w_ready(wr[p]), .w_data(wd[p]),
                .ev_fatal(evf[p]), .ev_refresh(evr[p]), .ev_code(evc[p]), .ev_page());
        end
        ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (
            .clk, .we(bwe), .waddr(bwa), .wdata(bwd), .re(bre), .raddr(bra), .rdata(brd));

        // expected stream: groups in order, each repeated, pages and beats in order
        logic [53:0] cq [$];
        logic [53:0] c;
        logic [21:0] gp;
        logic [15:0] g;
        logic [6:0]  pg;
        logic [7:0]  rep;
        logic [5:0]  bt;
        logic        act;
        function automatic logic [511:0] pattern(input logic [23:0] page, input logic [5:0] beat);
            for (int j = 0; j < 16; j++) pattern[j*32 +: 32] = {2'b0, page, beat} ^ (32'(j) * 32'h9E37_79B9);
        endfunction
        assign exp_idle[p] = !act && cq.size() == 0;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                cq.delete(); act = 0; mis[p] <= 0; wr[p] <= 0;
                g = 0; pg = 0; rep = 0; bt = 0; gp = 0;
            end else begin
                mis[p] <= 1'b0;
                if (cmd_valid && cmd_ready) cq.push_back({1'b0, cmd_page, cmd_groups, cmd_grp_pages, cmd_replay});
                if (wv[p] && wr[p]) begin
                    if (!act) begin
                        c = cq.pop_front(); act = 1; gp = c[52:31]; g = 0; pg = 0; rep = 0; bt = 0;
                    end
                    if ({22'(gp + 22'(pg)), 2'(p)} != cfg_bad_page)
                        mis[p] <= wd[p] != pattern({22'(gp + 22'(pg)), 2'(p)}, bt);
                    bt++;
                    if (bt == 0) begin
                        pg++;
                        if (pg == c[14:8]) begin
                            pg = 0; rep++;
                            if (rep == c[7:0]) begin
                                rep = 0; gp += 22'(c[14:8]); g++;
                                if (g == c[30:15]) act = 0;
                            end
                        end
                    end
                end
                wr[p] <= $urandom_range(999) >= 32'(cfg_wstall_pm);
            end
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            beats <= 0; mismatches <= 0; fatals <= 0; refreshes <= 0; cycles <= 0; cmds <= 0;
        end else begin
            cycles     <= cycles + 1;
            cmds       <= cmds + 32'(cmd_valid && cmd_ready);
            beats      <= beats + $countones(wv & wr);
            mismatches <= mismatches + $countones(mis);
            fatals     <= fatals + $countones(evf);
            refreshes  <= refreshes + $countones(evr);
            for (int p = 0; p < 4; p++) if (evf[p]) ev_code <= evc[p];
        end
endmodule
`default_nettype wire
