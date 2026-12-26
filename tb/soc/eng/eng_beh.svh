    // Body of a stand-in for expert_engine with the same ports (run.py puts the real port list in front): it has no weights. It writes down what the adapter gives it, and the sums of a
    // layer come from a file. So the adapter can be run with 16 channels, at any rate and with any order of tokens, in seconds.
    //   <work>/sums.txt   per layer: number of tokens, groups; per token: its number, then for every group, channel and quarter 8 numbers FP32 (hex, number 0 lowest)
    //   <work>/eng.txt    L <cycle> <page> <res> <constants>   X <cycle> <token> <line> <data>   C <cycle> <token> <slot> <expert> <gate> <last>   D <cycle> layer_done
    typedef struct {logic [TOK_W-1:0] token; logic [GD_W+1:0] index; logic last; logic [255:0] d;} out_t;
    out_t   oq [NCH][$];
    longint cyc = 0;
    int     fe, fs, ly_busy, sweep, last_layer, tlat, ogap, ohold, lyb, cgap, dgap;
    int     wait_n [$], done_at [$];
    int     hold [NCH];
    string  dir;
    function automatic int arg(input string n, input int d);
        automatic int v;
        arg = $value$plusargs({n, "=%d"}, v) ? v : d;
    endfunction
    initial begin
        if (!$value$plusargs("work=%s", dir)) dir = ".";
        fe = $fopen({dir, "/eng.txt"}, "w");
        fs = $fopen({dir, "/sums.txt"}, "r");
        tlat = arg("tlat", 300); ogap = arg("ogap", 300); ohold = arg("ohold", 60); lyb = arg("lyb", 200); cgap = arg("cgap", 200); dgap = arg("dgap", 400);
    end
    final $fclose(fe);
    task automatic load_layer();
        automatic int n, g, t;
        automatic out_t o;
        if ($fscanf(fs, "%d %d", n, g) != 2) begin $display("%0d: the engine has got more layers than the file has", cyc); $finish; end
        for (int i = 0; i < n; i++) begin
            void'($fscanf(fs, "%d", t));
            for (int k = 0; k < g; k++) for (int c = 0; c < NCH; c++) for (int w = 0; w < 4; w++) begin
                void'($fscanf(fs, "%h", o.d));
                o.token = TOK_W'(t); o.index = (GD_W+2)'(4*k + w); o.last = k == g - 1 && w == 3;
                oq[c].push_back(o);
            end
        end
    endtask
    logic c_go;
    assign c_go = c_valid && c_ready;
    always @(posedge clk) begin
        cyc <= cyc + 1;
        layer_done <= 1'b0;
        if (!rst_n) begin
            ly_ready <= 1'b0; c_ready <= 1'b0; ly_busy <= 0; sweep <= 130; o_valid <= '0;
            for (int c = 0; c < NCH; c++) hold[c] = 0;
        end else begin
            if (sweep != 0) sweep <= sweep - 1;
            // layers
            if (ly_valid && ly_ready) begin
                $fdisplay(fe, "L %0d %0d %0d %h", cyc, ly_page, ly_res, {cfg_nf, cfg_nr, cfg_first, cfg_ktop, cfg_s32, cfg_grps, cfg_units, cfg_pad, cfg_pages, cfg_exp_i, cfg_exp_o, cfg_exp_d, 21'(cfg_ring), cfg_rwords, cfg_rdown, cfg_qmask, cfg_smask, cfg_lead, cfg_qa, cfg_sa});
                ly_busy <= $urandom_range(lyb) + 1; ly_ready <= 1'b0;
            end else if (ly_busy != 0) ly_busy <= ly_busy - 1;
            else ly_ready <= 1'b1;
            if (xw_valid) $fdisplay(fe, "X %0d %0d %0d %h", cyc, xw_token, xw_line, xw_data);
            if (c_go) begin
                $fdisplay(fe, "C %0d %0d %0d %0d %0d %0d", cyc, c_token, c_slot, c_expert, c_gate, c_last);
                if (c_last) begin wait_n.push_back($urandom_range(tlat) + 20); end
            end
            c_ready <= sweep == 0 && !(c_go && c_last) && wait_n.size() + done_at.size() < 2 && $urandom_range(999) >= cgap;
            // a layer whose choices are complete
            if (wait_n.size() != 0) begin
                wait_n[0]--;
                if (wait_n[0] <= 0) begin void'(wait_n.pop_front()); load_layer(); done_at.push_back($urandom_range(dgap) + 1); end
            end
            if (done_at.size() != 0) begin
                done_at[0]--;
                if (done_at[0] <= 0) begin void'(done_at.pop_front()); layer_done <= 1'b1; $fdisplay(fe, "D %0d", cyc); end
            end
            // sums: every channel at its own pace, all in the same order of tokens
            for (int c = 0; c < NCH; c++) begin
                if (hold[c] > 0) hold[c]--;
                else if (ohold > 0 && $urandom_range(999) < 2) hold[c] = $urandom_range(ohold);
                if (o_valid[c] && o_ready[c]) begin void'(oq[c].pop_front()); o_valid[c] <= 1'b0; end
                if (oq[c].size() > 0 && (!o_valid[c] || o_ready[c]) && hold[c] == 0 && $urandom_range(999) >= ogap) begin
                    o_valid[c] <= 1'b1;
                    o_token[c] <= oq[c][0].token; o_index[c] <= oq[c][0].index; o_last[c] <= oq[c][0].last; o_data[c] <= oq[c][0].d;
                end
            end
        end
    end
    a_c_hold: assert property (@(posedge clk) disable iff (!rst_n) c_valid && !c_ready |=> c_valid && $stable({c_token, c_slot, c_expert, c_gate, c_last}));
    a_l_hold: assert property (@(posedge clk) disable iff (!rst_n) ly_valid && !ly_ready |=> ly_valid && $stable({ly_page, ly_res}));
    assign {ar_valid, ar_id, ar_addr, ar_len, ar_user, r_ready, hw_valid, hw_addr, hw_data, hr_valid, hr_addr, pw_valid, pw_addr, pw_data, pr_valid, pr_addr, ev_fatal, ev_refresh, ev_tile} = '0;
endmodule
`default_nettype wire
