// weight_stage alone: a stream of parts, tokens that come while a part is being stored, and a
// memory behind the two HBM ports. Every word carries its part, group and beat; both tiles are
// checked word by word.
//
// Memory without REAL: keeps the promise of the port ("a read that is accepted after a write to the
// same address returns the new data"), but closes its write port now and then while the read port
// stays open. With REAL: rtl/hbm/hbm_ctrl with one pseudo-channel of the device model and traffic
// on port K.
//   +hold=<n>            the write port closes for n cycles whenever the last word of a group stands in front of it
//   +early=1 +lots=<n>   the tokens are there before the stream, in n lots: every group goes to tile A and into the ring,
//                        and the next lot asks for it as soon as the circuit allows that
// NAMED: the version of the circuit in which the client names the lots (tk_tag, tk_ready).
`timescale 1ns/1ps
`default_nettype none
module tb_stage;
    parameter int HA_W = 12, FIFO_LG = 9, PART_LG = 6, XA_W = 11;
    localparam int HM_W = HA_W + 1;
    localparam int NP = 1 << PART_LG;

    logic clk = 1'b0, rst_n = 1'b0;
    always #0.5 clk = ~clk;

    // ---------------------------------------------------------------- settings
    int parts = 400, late = 600, close_pm = 20, close_len = 200, rate_pm = 750, lat = 100, shape = 0, waiting = 40, ring = 1 << HA_W;
    int tile_pm = 1000, quiet = 0, wait0 = 0;       // wait0: no tokens at all before this cycle, as at the start of a step
    int hold = 0, early = 0, lots = 1;
    logic [1:0][5:0] cfg_grps, cfg_pad;
    logic [1:0][6:0] cfg_units;
    logic            cfg_s32;
    function automatic int beats_of(input int units); return cfg_s32 ? 17 * units : 9 * units; endfunction
    initial begin
        void'($value$plusargs("parts=%d", parts));
        void'($value$plusargs("late=%d", late));
        void'($value$plusargs("close_pm=%d", close_pm));
        void'($value$plusargs("close_len=%d", close_len));
        void'($value$plusargs("rate_pm=%d", rate_pm));
        void'($value$plusargs("lat=%d", lat));
        void'($value$plusargs("shape=%d", shape));
        void'($value$plusargs("waiting=%d", waiting));
        void'($value$plusargs("ring=%d", ring));
        void'($value$plusargs("wait0=%d", wait0));
        void'($value$plusargs("tile_pm=%d", tile_pm));
        void'($value$plusargs("quiet=%d", quiet));
        void'($value$plusargs("hold=%d", hold));
        void'($value$plusargs("early=%d", early));
        void'($value$plusargs("lots=%d", lots));
        case (shape)
            0: begin cfg_s32 = 0; cfg_grps = {6'd3,  6'd5};  cfg_units = {7'd5,  7'd8};  end     // 72 and 45 beats
            1: begin cfg_s32 = 1; cfg_grps = {6'd10, 6'd9};  cfg_units = {7'd9,  7'd20}; end     // DeepSeek-V4.1-Flash: 340 and 153
            2: begin cfg_s32 = 0; cfg_grps = {6'd14, 6'd20}; cfg_units = {7'd40, 7'd56}; end     // MiniMax M4: 504 and 360
            3: begin cfg_s32 = 1; cfg_grps = {6'd8, 6'd4};   cfg_units = {7'd4, 7'd16};  end     // Qwen3.5: 272 and 68
            default: begin cfg_s32 = 0; cfg_grps = {6'd1, 6'd1}; cfg_units = {7'd1, 7'd1}; end   // one group of 9 beats, the least there is
        endcase
        for (int k = 0; k < 2; k++) cfg_pad[k] = 6'((64 - int'(cfg_grps[k]) * beats_of(int'(cfg_units[k])) % 64) % 64);
        repeat (4) @(posedge clk);
        rst_n <= 1'b1;
    end

    // ---------------------------------------------------------------- the circuit
    logic pt_valid, pt_ready, pt_kind, tk_valid, tk_last, nx_valid, rj_ready, i_valid, i_ready;
    logic [1:0] pt_layer;
    logic [PART_LG-1:0] pt_slot, tk_slot, nx_slot;
    logic [6:0] tk_tok;
    logic [2047:0] i_data, hw_data, w_data;
    logic hw_valid, hw_ready, hr_valid, hr_ready, hd_valid, fb_we, fb_re;
    logic [HM_W-1:0] hw_addr, hr_addr;
    logic [FIFO_LG-1:0] fb_waddr, fb_raddr;
    logic [1:0] sg_valid, sg_ready, w_valid, w_ready;
    logic [1:0][PART_LG+2:0] sg_tag;                // {0, lot, slot}
    logic [1:0] tk_lot;
    logic [1:0][5:0] sg_grp;
    logic [1:0][6:0] sg_units, sg_tok;
    logic [1:0][XA_W-1:0] sg_x;
    weight_stage #(.PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .XA_W(XA_W), .HM_W(HM_W)) dut (
        .clk, .rst_n, .cfg_stage(1'b1), .cfg_ring((HA_W+1)'(ring)), .cfg_grps, .cfg_s32, .cfg_units, .cfg_pad,
        .pt_valid, .pt_ready, .pt_kind, .pt_layer, .pt_slot, .tk_valid, .tk_slot, .tk_tok, .tk_x('0), .tk_last, .nx_valid, .nx_slot,
        .rj_valid(1'b0), .rj_ready, .rj_tag('0), .rj_kind(1'b0), .rj_layer('0), .rj_addr('0), .rj_tok('0), .rj_x('0),
        .i_valid, .i_ready, .i_data, .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid,
`ifdef NAMED
        .tk_ready(), .tk_tag({tk_lot, tk_slot}), .ev_part(), .y_room('1),
`endif
        .fb_we, .fb_waddr, .fb_re, .fb_raddr, .sg_valid, .sg_ready, .sg_tag, .sg_grp, .sg_units, .sg_x, .sg_tok, .w_valid, .w_ready, .w_data);

    // ---------------------------------------------------------------- stream and tokens
    typedef struct packed { logic [31:0] part; logic [15:0] grp; logic [15:0] beat; } word_t;
    longint now;
    int     n_ann, sp, sg, sb;                      // parts announced; part, group, beat of the stream
    int     slot_of [int], owner [NP];              // slot of a part; the part that a slot number means now
    longint due [int];                              // when the next lot of tokens of a part comes
    int     given [int];                            // lots a part has got
    int     tk_next [$];
    bit     pad;
    int     n_done;                                 // parts whose groups all came back
    int     left [int];
    assign pt_valid = rst_n && n_ann < parts && n_ann - n_done < waiting;
    assign pt_kind  = 1'(n_ann % 2);
    assign pt_layer = 2'(n_ann / 16);
    assign i_data   = 2048'({word_t'{part: sp, grp: pad ? 16'hFFFF : 16'(sg), beat: 16'(sb)}});
    always_ff @(posedge clk)
        if (!rst_n) begin
            now <= 0; n_ann <= 0; sp <= 0; sg <= 0; sb <= 0; pad <= 0; i_valid <= 1'b0; tk_valid <= 1'b0;
        end else begin
            now <= now + 1;
            if (pt_valid && pt_ready) begin
                slot_of[n_ann] = int'(pt_slot);
                left[n_ann]    = int'(cfg_grps[n_ann % 2]) * lots;
                owner[pt_slot] = n_ann;
                given[n_ann]   = 0;
                if (early != 0)      due[n_ann] = now;
                else if (n_ann == 0) due[0] = now + longint'($urandom_range(late));
                n_ann <= n_ann + 1;
            end
            if (i_valid && i_ready) begin
                automatic int k = sp % 2, nb = pad ? int'(cfg_pad[k]) : beats_of(int'(cfg_units[k]));
                if (sb == nb - 1) begin
                    sb <= 0;
                    if (!pad && sg < int'(cfg_grps[k]) - 1) sg <= sg + 1;
                    else if (!pad && cfg_pad[k] != 0) pad <= 1;
                    else begin
                        pad <= 0; sg <= 0; sp <= sp + 1;
                        if (early == 0) due[sp + 1] = now + longint'($urandom_range(late));
                    end
                end else sb <= sb + 1;
            end
            if (!i_valid || i_ready) i_valid <= $urandom_range(999) < 32'(rate_pm);
            if (nx_valid) due[owner[nx_slot]] = now;
            tk_valid <= 1'b0;
            foreach (due[p]) if (due[p] <= now && now >= longint'(wait0) && slot_of.exists(p) != 0) begin
                tk_valid <= 1'b1; tk_slot <= PART_LG'(slot_of[p]); tk_tok <= 7'd4;
                tk_lot   <= 2'(given[p]);
                tk_last  <= given[p] == lots - 1;
                given[p] = given[p] + 1;
                due.delete(p);
                break;
            end
        end

    // ---------------------------------------------------------------- memory
    logic [255:0] hd_data;
    longint n_w, n_r, closed, over, above;
    int     longest, run;
    always_ff @(posedge clk)
        if (!rst_n) begin n_w <= 0; n_r <= 0; closed <= 0; over <= 0; above <= 0; longest <= 0; run <= 0; end
        else begin
            if (hw_valid && hw_ready) n_w <= n_w + 1;
            if (hw_valid && hw_ready && int'(hw_addr) >= ring) above <= above + 1;
            if (hr_valid && hr_ready) n_r <= n_r + 1;
            if (hw_valid && !hw_ready) begin
                closed <= closed + 1;
                run    <= run + 1;
                if (run + 1 > longest) longest <= run + 1;
            end else run <= 0;
            // a read passes a write of the same address that still waits in front of the memory
            if (hr_valid && hr_ready && hw_valid && !hw_ready && hr_addr == hw_addr) begin
                over <= over + 1;
                if (!quiet) $display("%0t: read of address %0d is accepted, its write still waits (closed for %0d cycles)", $time, hr_addr, run + 1);
            end
        end
`ifndef REAL
    logic [255:0] mem [1 << HM_W];
    logic [255:0] dq [$];
    longint       tq [$];
    int           close, held;                      // cycles the write port stays closed; cycles the word in front of it has waited
    word_t        hw_word;
    logic         hw_end;                           // it is the last one of its group
    assign hw_word  = word_t'(hw_data[63:0]);
    assign hw_end   = hw_valid && int'(hw_word.beat) == beats_of(int'(cfg_units[hw_word.part[0]])) - 1;
    assign hw_ready = close == 0 && !(hw_end && held < hold);
    always_ff @(posedge clk) held <= hw_valid && !hw_ready ? held + 1 : 0;
    assign hr_ready = 1'b1;
    always_ff @(posedge clk)
        if (!rst_n) begin close <= 0; hd_valid <= 1'b0; end
        else begin
            if (hw_valid && hw_ready) mem[hw_addr] = hw_data[255:0];        // a write counts before a read of the same cycle
            if (hr_valid && hr_ready) begin dq.push_back(mem[hr_addr]); tq.push_back(now + longint'(lat)); end
            hd_valid <= 1'b0;
            if (tq.size() != 0 && tq[0] <= now) begin hd_valid <= 1'b1; hd_data <= dq.pop_front(); void'(tq.pop_front()); end
            if (close != 0) close <= close - 1;
            else if ($urandom_range(999) < 32'(close_pm)) close <= close_len;
        end
`else
    slice1 #(.A_W(HM_W)) u_mem (.clk, .rst_n, .w_valid(hw_valid), .w_ready(hw_ready), .w_addr(hw_addr), .w_data(hw_data[255:0]),
        .r_valid(hr_valid), .r_ready(hr_ready), .r_addr(hr_addr), .d_valid(hd_valid), .d_data(hd_data));
`endif

    // ---------------------------------------------------------------- tiles
    logic [255:0] fb [1 << FIFO_LG], fb_q;
    always_ff @(posedge clk) begin
        if (fb_we) fb[fb_waddr] <= hd_data;
        if (fb_re) fb_q <= fb[fb_raddr];
    end
    typedef struct { int slot, lot, grp, n; } seg_t;
    seg_t  segs [2][$];
    word_t words [2][$];
    int    at [2], first [2];                       // beat of the group, part of its first word
    int    seen [int];                              // how often a group of a part has come
    longint good, bad, groups;
    assign sg_ready = '1;
    logic [1:0] slow;
    always_ff @(posedge clk) for (int t = 0; t < 2; t++) slow[t] <= $urandom_range(999) >= 32'(tile_pm);
    // Tile B takes words only for a segment that it has, like mac_tile_fp4 (w_ready needs `act`): weight_stage shows them as soon as they lie there,
    // with a fast memory before the segment.
    int owed;
    always_ff @(posedge clk)
        if (!rst_n) owed <= 0;
        else        owed <= owed + (sg_valid[1] && sg_ready[1] ? beats_of(int'(sg_units[1])) : 0) - (w_valid[1] && w_ready[1] ? 1 : 0);
    assign w_ready = ~slow & {owed != 0, 1'b1};
    longint quiet_for, n_i, t_i0, t_i1;             // words from flash, when the first and the last was taken
    string  verdict = "ok";
    // the first result of a group leaves the tile nine cycles after its last word: whom does its slot number mean then?
    typedef struct { longint t; int slot, part, grp; } res_t;
    res_t   res [$];
    longint renamed;
    always_ff @(posedge clk)
        if (!rst_n) renamed <= 0;
        else while (res.size() != 0 && res[0].t <= now) begin
            automatic res_t r = res.pop_front();
            if (owner[r.slot] != r.part) begin
                renamed = renamed + 1;
                if (!quiet && renamed < 5) $display("%0t: group %0d of part %0d leaves the tile under slot %0d, which means part %0d now", $time, r.grp, r.part, r.slot, owner[r.slot]);
            end
        end
    always_ff @(posedge clk)
        if (!rst_n) begin good = 0; bad = 0; groups = 0; n_done = 0; quiet_for <= 0; n_i <= 0; end
        else begin
            if (i_valid && i_ready) begin
                n_i  <= n_i + 1;
                t_i1 <= now;
                if (n_i == 0) t_i0 <= now;
            end
            quiet_for <= |(w_valid & w_ready) || now < longint'(wait0) ? 0 : quiet_for + 1;
            for (int t = 0; t < 2; t++) begin
                if (sg_valid[t] && sg_ready[t])
                    segs[t].push_back('{int'(sg_tag[t][PART_LG-1:0]), int'(sg_tag[t][PART_LG +: 2]), int'(sg_grp[t]), beats_of(int'(sg_units[t]))});
                if (w_valid[t] && w_ready[t]) words[t].push_back(word_t'(t == 0 ? w_data[63:0] : fb_q[63:0]));
                while (segs[t].size() != 0 && words[t].size() != 0) begin
                    automatic word_t w = words[t].pop_front();
                    automatic seg_t  s = segs[t][0];
                    if (at[t] == 0) first[t] = int'(w.part);
                    if (int'(w.grp) == s.grp && int'(w.beat) == at[t] && int'(w.part) == first[t] &&
                        slot_of.exists(int'(w.part)) != 0 && slot_of[int'(w.part)] == s.slot) good = good + 1;
                    else begin
                        bad = bad + 1;
                        if (!quiet || bad < 5) $display("%0t: WRONG WORD in tile %0d: slot %0d group %0d beat %0d of %0d holds {part %0d, group %0d, beat %0d}",
                                                        $time, t, s.slot, s.grp, at[t], s.n, w.part, w.grp, w.beat);
                    end
                    at[t]++;
                    if (at[t] == s.n) begin
                        at[t] = 0;
                        void'(segs[t].pop_front());
                        groups = groups + 1;
                        begin
                            automatic int g = first[t] * 64 + s.grp;
                            if (seen.exists(g) == 0) seen[g] = 0;
                            if (seen[g] >= lots || (tile_pm == 1000 && s.lot != seen[g] % 4)) begin
                                bad = bad + 1;
                                $display("%0t: WRONG LOT: group %0d of part %0d comes for lot %0d after %0d others", $time, s.grp, first[t], s.lot, seen[g]);
                            end
                            seen[g] = seen[g] + 1;
                        end
                        res.push_back('{now + 9, s.slot, first[t], s.grp});
                        if (left.exists(first[t]) != 0) begin
                            left[first[t]]--;
                            if (left[first[t]] == 0) begin n_done = n_done + 1; left.delete(first[t]); end
                        end
                    end
                end
            end
            if (groups == longint'(parts / 2 * lots) * longint'(int'(cfg_grps[0]) + int'(cfg_grps[1])) || quiet_for > 20000) begin
                if (bad != 0)          verdict = "FAIL";
                if (quiet_for > 20000) verdict = "STUCK";
                $display("RESULT %s: %0d groups, %0d good words, %0d wrong words; ring: %0d written, %0d read, %0d reads passed their write; write port closed %0d cycles, longest %0d; %0d groups under a wrong name; %0d words written at or above cfg_ring; %0d cycles; flash %0.1f GB/s",
                         verdict, groups, good, bad, n_w, n_r, over, closed, longest, renamed, above, now, 256.0 * real'(n_i) / real'(t_i1 - t_i0 + 1));
                $finish;
            end
        end
endmodule
`default_nettype wire
