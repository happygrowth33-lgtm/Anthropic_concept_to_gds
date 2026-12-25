// weight_stage alone, for the order of events at its ports.
//
// Every word of the stream carries the number of its part, its group and its beat. Two simple tiles take the words and
// compare each one with what the segment in front of it has promised. The HBM is an array that keeps to the contract in
// the header of weight_stage: a read that is accepted after a write to the same address, or together with it, returns
// the new data. Now and then it takes no write for a while and goes on with reads, as a memory does that serves others.
//
//   passed    reads that were accepted while the write to the same address was still waiting at the port
//   wrong     words that are not those of the group: old contents of the ring
//   shut_n    closures of the write port that lasted longer than a group has words
//   shut_last those in which the waiting word was the last one of its group; near: the reader had started on this group
//   renamed   groups whose slot number belonged to another part already when the tile had their last word
//   late_name the same when the last result comes out of a tile, TILE cycles later
`default_nettype none
module tb_stage #(
    parameter int PART_LG = 6, HA_W = 15, FIFO_LG = 9,
    parameter int TILE    = 40                  // from the last word of a group to the result of row 31 in mac_tile_fp4 (row 0: 9)
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_s32,
    input  wire  [11:0] cfg_grps,               // {down, gate+up}
    input  wire  [13:0] cfg_units,
    input  wire  [11:0] cfg_pad,
    input  wire  [31:0] cfg_seed,
    input  wire  [15:0] cfg_parts,              // parts of the run
    input  wire  [15:0] cfg_late,               // the tokens of a part come up to so many cycles after its first word
    input  wire  [9:0]  cfg_hold_pm,            // chance per 1,000 cycles that the memory stops taking writes
    input  wire  [15:0] cfg_hold,               // for so many cycles
    input  wire  [7:0]  cfg_lat,                // cycles from a read to its data
    output logic [31:0] cycles, groups, stored, passed, wrong, renamed, late_name
);
    localparam int NP = 1 << PART_LG;
    typedef struct packed {
        logic [15:0] part;
        logic [5:0]  grp;
        logic [9:0]  beat;
    } word_t;
    logic [1:0][5:0] c_grps, c_pad;
    logic [1:0][6:0] c_units;
    logic [1:0][9:0] c_beats;
    assign {c_grps, c_pad, c_units} = {cfg_grps, cfg_pad, cfg_units};
    for (genvar k = 0; k < 2; k++) begin : half assign c_beats[k] = 10'(c_units[k]) * (cfg_s32 ? 10'd17 : 10'd9); end

    logic [31:0] rnd, r1, r2;
    assign r1 = rnd ^ (rnd << 13);
    assign r2 = r1 ^ (r1 >> 17);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) rnd <= cfg_seed;
        else        rnd <= r2 ^ (r2 << 5);

    // --------------------------------------------- host: names a part as soon as there is a slot, tokens come later
    logic                pt_valid, pt_ready, tk_valid;
    logic [PART_LG-1:0]  pt_slot, tk_slot;
    logic [15:0]         n_pt;                  // parts named
    logic [15:0]         owner [NP];            // slot -> part
    logic [NP-1:0]       tk_wait;
    logic [31:0]         tk_due [NP];
    assign pt_valid = n_pt != cfg_parts;
    always_comb begin
        tk_valid = 1'b0;
        tk_slot  = '0;
        for (int i = 0; i < NP; i++) if (!tk_valid && tk_wait[i] && tk_due[i] <= cycles) begin
            tk_valid = 1'b1;
            tk_slot  = PART_LG'(i);
        end
    end

    // --------------------------------------------- flash: three words in four cycles
    word_t       s;
    logic        s_pad, s_on, i_valid, i_ready, i_take, s_kind;
    assign s_kind  = s.part[0];
    assign i_valid = s_on && s.part != n_pt;
    assign i_take  = i_valid && i_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cycles  <= '0;
            n_pt    <= '0;
            tk_wait <= '0;
            s       <= '0;
            s_pad   <= 1'b0;
            s_on    <= 1'b0;
        end else begin
            cycles <= cycles + 1'b1;
            if (pt_valid && pt_ready) begin
                n_pt           <= n_pt + 1'b1;
                owner[pt_slot] <= n_pt;
            end
            if (tk_valid) tk_wait[tk_slot] <= 1'b0;
            if (i_take && !s_pad && s.grp == '0 && s.beat == '0) begin
                tk_wait[s.part[PART_LG-1:0]] <= 1'b1;                       // slots are given out in turn
                tk_due[s.part[PART_LG-1:0]]  <= cycles + 32'(rnd[27:12]) % (32'(cfg_late) + 1);
            end
            if (!s_on || i_take) s_on <= rnd[1:0] != 2'd0;
            if (i_take) begin
                s.beat <= s.beat + 1'b1;
                if (s_pad ? s.beat + 1'b1 == 10'(c_pad[s_kind]) : s.beat + 1'b1 == c_beats[s_kind]) begin
                    s.beat <= '0;
                    s.grp  <= s.grp + 1'b1;
                    if (s_pad || (s.grp + 1'b1 == c_grps[s_kind] && c_pad[s_kind] == '0)) begin
                        s.part <= s.part + 1'b1;
                        s.grp  <= '0;
                        s_pad  <= 1'b0;
                    end else if (s.grp + 1'b1 == c_grps[s_kind]) s_pad <= 1'b1;
                end
            end
        end

    // --------------------------------------------- HBM
    logic            hw_valid, hw_ready, hr_valid, hr_ready, hd_valid;
    logic [HA_W-1:0] hw_addr, hr_addr;
    logic [2047:0]   hw_data;
    word_t           hd_data;
    logic [31:0]     shut, shut_most;           // cycles for which a write has been waiting
    logic [31:0]     shut_n, shut_last, shut_near;
    word_t           hw_w;
    logic            behind;                    // a word of the group whose last word waits has been asked for
    logic [9:0]      hw_len;
    assign hw_w   = word_t'(hw_data[31:0]);
    assign hw_len = c_beats[hw_w.part[0]];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {passed, stored, shut, shut_most, shut_n, shut_last, shut_near, behind} <= '0;
        else begin
            if (hw_valid && hw_ready) stored <= stored + 1'b1;
            if (hr_valid && hr_ready && hw_valid && !hw_ready && hw_addr == hr_addr) passed <= passed + 1'b1;
            shut <= hw_valid && !hw_ready ? shut + 1'b1 : '0;
            if (shut > shut_most) shut_most <= shut;
            if (!(hw_valid && !hw_ready)) behind <= 1'b0;
            else if (hr_valid && hr_ready && HA_W'(hw_addr - hr_addr) < HA_W'(hw_len)) behind <= 1'b1;
            if (shut != '0 && hw_ready && shut > 32'(hw_len)) begin
                shut_n    <= shut_n + 1'b1;
                shut_last <= shut_last + 32'(hw_w.beat == hw_len - 1'b1);
                shut_near <= shut_near + 32'(hw_w.beat == hw_len - 1'b1 && behind);
            end
        end
`ifdef STAGE_HBM
    logic [2047:0]   hd_wide;
    assign hd_data = word_t'(hd_wide[31:0]);
    hbm_model #(.A_W(HA_W)) u_hbm (.clk, .rst_n, .cfg_rate(10'd205), .cfg_lat(10'(cfg_lat)), .w_valid(hw_valid), .w_ready(hw_ready), .w_addr(hw_addr), .w_data(hw_data),
        .r_valid(hr_valid), .r_ready(hr_ready), .r_addr(hr_addr), .d_valid(hd_valid), .d_data(hd_wide), .n_w(), .n_r());
`else
    word_t           mem [1 << HA_W];
    word_t           line [256];                // answers on their way
    logic [255:0]    line_v;
    logic [15:0]     hold;
    assign hw_ready = hold == '0;
    assign hr_ready = 1'b1;
    initial for (int i = 0; i < (1 << HA_W); i++) mem[i] = '1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            hold     <= '0;
            line_v    = '0;
            hd_valid <= 1'b0;
        end else begin
            if (hold != '0)                                   hold <= hold - 1'b1;
            else if (32'(rnd[11:2]) % 1000 < 32'(cfg_hold_pm)) hold <= cfg_hold;
            if (hw_valid && hw_ready) mem[hw_addr] = word_t'(hw_data[31:0]);
            if (hr_valid && hr_ready) begin
                line[cycles[7:0] + cfg_lat]   = mem[hr_addr];
                line_v[cycles[7:0] + cfg_lat] = 1'b1;
            end
            hd_valid             <= line_v[cycles[7:0]];
            hd_data              <= line[cycles[7:0]];
            line_v[cycles[7:0]]   = 1'b0;
        end
`endif

    // --------------------------------------------- the circuit under test
    logic [1:0]              sg_valid, sg_ready, w_valid, w_ready;
    logic [1:0][PART_LG+2:0] sg_tag;
    logic [1:0][5:0]         sg_grp;
    logic [1:0][6:0]         sg_units;
    logic [2047:0]           w_live;
    word_t [1:0]             w;
    logic                    fb_we, fb_re;
    logic [FIFO_LG-1:0]      fb_waddr, fb_raddr;
    weight_stage #(.PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG)) u_dut (
        .clk, .rst_n, .cfg_stage(1'b1), .cfg_ring((HA_W+1)'(1 << HA_W)), .cfg_grps(c_grps), .cfg_s32, .cfg_units(c_units), .cfg_pad(c_pad),
        .pt_valid, .pt_ready, .pt_kind(n_pt[0]), .pt_layer(2'(n_pt / 16'd12)), .pt_slot,
        .tk_valid, .tk_ready(), .tk_slot, .tk_tag({2'd0, tk_slot}), .tk_tok(7'd1), .tk_x('0), .tk_last(1'b1), .nx_valid(), .nx_slot(), .ev_part(), .y_room('1),
        .rj_valid(1'b0), .rj_ready(), .rj_tag('0), .rj_kind(1'b0), .rj_layer('0), .rj_addr('0), .rj_tok('0), .rj_x('0),
        .i_valid, .i_ready, .i_data(2048'(s)),
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid,
        .fb_we, .fb_waddr, .fb_re, .fb_raddr,
        .sg_valid, .sg_ready, .sg_tag, .sg_grp, .sg_units, .sg_x(), .sg_tok(), .w_valid, .w_ready, .w_data(w_live));
    ram_1r1w #(.AW(FIFO_LG), .DW(32)) u_fifo (.clk, .we(fb_we), .waddr(fb_waddr), .wdata(hd_data), .re(fb_re), .raddr(fb_raddr), .rdata(w[1]));
    assign w[0] = word_t'(w_live[31:0]);

    // --------------------------------------------- tiles
    logic [1:0][9:0]         left, beat;
    logic [1:0][PART_LG-1:0] slot;
    logic [1:0][5:0]         grp;
    logic [1:0]              good;
    logic [15:0]             res_p [2][64];     // groups whose results are on their way
    logic [PART_LG-1:0]      res_s [2][64];
    logic [63:0]             res_v [2];
    int                      n_g, n_w, n_r, n_l;
    for (genvar t = 0; t < 2; t++) begin : tile
        assign sg_ready[t] = left[t] == '0;
        assign w_ready[t]  = left[t] != '0;
        assign good[t]     = w[t].part[PART_LG-1:0] == slot[t] && w[t].grp == grp[t] && w[t].beat == beat[t];
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            left <= '0;
            for (int t = 0; t < 2; t++) res_v[t] = '0;
            {groups, wrong, renamed, late_name} <= '0;
        end else begin
            {n_g, n_w, n_r, n_l} = '0;
            for (int t = 0; t < 2; t++) begin
                if (sg_valid[t] && sg_ready[t]) begin
                    left[t] <= 10'(sg_units[t]) * (cfg_s32 ? 10'd17 : 10'd9);
                    beat[t] <= '0;
                    slot[t] <= sg_tag[t][PART_LG-1:0];
                    grp[t]  <= sg_grp[t];
                end
                if (w_valid[t] && w_ready[t]) begin
                    left[t] <= left[t] - 1'b1;
                    beat[t] <= beat[t] + 1'b1;
                    if (!good[t]) begin
                        n_w++;
                        if (wrong + 32'(n_w) <= 3) $display("cycle %0d: tile %0d, slot %0d group %0d beat %0d gets the word {part %0d, group %0d, beat %0d}",
                                                            cycles, t, slot[t], grp[t], beat[t], w[t].part, w[t].grp, w[t].beat);
                    end
                    if (left[t] == 10'd1) begin
                        n_g++;
                        if (good[t] && owner[slot[t]] != w[t].part) begin
                            n_r++;
                            if (renamed + 32'(n_r) <= 3) $display("cycle %0d: tile %0d has the last word of part %0d, group %0d, slot %0d; the slot belongs to part %0d",
                                                                  cycles, t, w[t].part, grp[t], slot[t], owner[slot[t]]);
                        end
                        res_v[t][cycles[5:0] + 6'(TILE)] = good[t];
                        res_p[t][cycles[5:0] + 6'(TILE)] = w[t].part;
                        res_s[t][cycles[5:0] + 6'(TILE)] = slot[t];
                    end
                end
                if (res_v[t][cycles[5:0]] && owner[res_s[t][cycles[5:0]]] != res_p[t][cycles[5:0]]) n_l++;
                res_v[t][cycles[5:0]] = 1'b0;
            end
            groups    <= groups + 32'(n_g);
            wrong     <= wrong + 32'(n_w);
            renamed   <= renamed + 32'(n_r);
            late_name <= late_name + 32'(n_l);
        end
endmodule
`default_nettype wire
