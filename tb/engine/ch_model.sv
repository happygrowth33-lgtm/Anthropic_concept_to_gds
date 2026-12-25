// Stands for one channel in the tests of the dispatcher: weight staging, two tiles, activation function
// and output unit, with the rules of weight_stage but random timing and no arithmetic. Words carry names
// instead of numbers, so every use of a word can be checked:
//   input of gate and up   {1, layer, token, word}
//   input of down          {2, layer, expert, token, word}
`default_nettype none
module ch_model import eng_pkg::*; #(parameter int NCH = 2, parameter int ROWS = 4, parameter int PART_LG = 6) (
    input  wire               clk,
    input  wire  [3:0]        cfg_ch,                       // number of this channel
    input  wire               rst_n,
    input  wire               load,                         // reference choices have been written
    input  wire  [E_W:0]      cfg_nf, cfg_nr,
    input  wire  [PG_W-1:0]   cfg_pitch, cfg_down,          // one expert after the other, layer after layer, from page 0
    input  wire  [HM_W-1:0]   cfg_rwords, cfg_rdown, cfg_rbase,
    input  wire  [1:0][LN_W:0] cfg_lines,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [1:0][4:0]   cfg_g,                        // groups of a part
    input  wire  [15:0]       cfg_tl, cfg_tb,               // thirds of a cycle for 64 inputs of a group: on the link, from HBM
    input  wire  [15:0]       cfg_ring,                     // ring space, in inputs / 64 x groups
    input  wire  [7:0]        cfg_rest,                     // chance in 256 that a unit rests for a cycle
    input  wire  [31:0]       cfg_seed,
    input  wire  [15:0]       cfg_first, cfg_k,             // first expert of the stack, choices per token
    // activation words
    input  wire  [3:0]        x_v,
    input  wire  [3:0][ROW_W-1:0] x_row,
    input  wire  [3:0][XB_W-1:0] x_addr,
    input  wire  [3:0][71:0]  x_data,
    // commands
    input  wire               pt_valid,
    output logic              pt_ready,
    input  pt_t               pt,
    input  wire               tk_valid,
    output logic              tk_ready,
    input  tk_t               tk,
    input  wire               rj_valid,
    output logic              rj_ready,
    input  rj_t               rj,
    input  wire               rd_valid,
    output logic              rd_ready,
    input  rd_t               rd,
    // words for all channels, events
    output logic              g_valid,
    input  wire               g_ready,
    output logic [1:0]        g_lane,
    output logic [Q_W-1:0]    g_q,
    output logic [ROW_W-1:0]  g_row,
    output logic [XB_W-1:0]   g_addr,
    output logic [71:0]       g_data,
    output logic              ev_part,
    output logic [NQ-1:0]     ev_down,
    // for the bench
    output logic              o_valid,                      // the sum of a token is complete
    output logic [31:0]       n_stop, n_store, n_live, n_job, n_err
);
    /* verilator no_inline_module */            // the channels share one piece of code, or 16 of them take long to build
    localparam int NP = 1 << PART_LG;
    typedef struct {
        int kind, layer, e;                     // the part
        int rdy, last, tok, q, x, row;          // its lot of tokens
        int st, rp;                             // groups this lot needs from the ring, groups fetched
        int str, space;                         // all groups have come; ring space
    } part_t;
    typedef struct {
        int left, kind, layer, e, q, tok, x, row, grp;
        int token [32];
    } run_t;                                    // a group in a tile
    typedef struct {
        int kind, layer, e, q, tok, row, grp, r, token;
    } res_t;                                    // a row of results
    part_t       p [NP];
    int          a_ptr, s_ptr, f_ptr, used;     // parts taken over, streamed, given back; ring space in use
    int          s_grp, s_left, s_mode;         // the stream: 0 between groups, 1 live, 2 store, 3 both, 4 drop
    run_t        run [2];
    res_t        out [2][$];
    logic [71:0] x [32][4][1 << XB_W];
    int          done [NQ];                     // down groups of a lot that are stored
    int          j_grp;                         // next group of the resident part
    int          pw [1 << (ID_W+1)], pn [1 << (ID_W+1)];    // per row of results: whose it is, groups stored
    int          k;                             // next choice of the token whose terms are coming in
    logic [31:0] pick [1 << 18];                // reference: {gate, expert} of layer, token, slot
    int          err;
    string       fn;
    always @(posedge load) if ($value$plusargs("work=%s", fn)) $readmemh({fn, "/picks.hex"}, pick);
    assign n_err = err;

    function automatic void fail(input string s);
        err = err + 1;
        if (err < 10) $error("channel %0d: %s", int'(cfg_ch), s);
    endfunction
    logic [31:0] rnd;                           // own generator: a run can be repeated alone
    function automatic int random(input int below);
        rnd ^= rnd << 13; rnd ^= rnd >> 17; rnd ^= rnd << 5;
        return int'(rnd[30:8]) % below;
    endfunction
    function automatic int rest();
        return random(256) < int'(cfg_rest) ? 1 : 0;
    endfunction
    function automatic int want(input int l, input int token, input int i);         // expert of the stack, or below zero, or too large
        return int'(pick[(l*1024 + token)*8 + i][15:0]) - int'(cfg_first);
    endfunction
    function automatic int slot(input int l, input int token, input int e);
        for (int i = 0; i < int'(cfg_k); i++) if (want(l, token, i) == e) return i;
        return -1;
    endfunction
    // Rows of a group must hold the inputs of the expert's tokens, at the start and still at the end.
    function automatic void look(input int t, input int first);
        for (int r = 0; r < run[t].tok; r++) begin
            if (first == 1) run[t].token[r] = int'(x[r][0][run[t].x][9 +: 10]);
            if (first == 1 && slot(run[t].layer, run[t].token[r], run[t].e) < 0) fail($sformatf("token %0d does not want expert %0d", run[t].token[r], run[t].e));
            for (int w = 0; w < int'(cfg_lines[run[t].kind]) * 4; w++) begin
                automatic logic [71:0] is = x[r][w%4][run[t].x + w/4];
                automatic logic [71:0] must = run[t].kind == 0 ? 72'({2'd1, 8'(run[t].layer), 10'(run[t].token[r]), 9'(w)})
                                                               : 72'({2'd2, 8'(run[t].layer), 8'(run[t].e), 10'(run[t].token[r]), 9'(w)});
                if (is != must) begin
                    fail($sformatf("kind %0d, layer %0d, expert %0d, lot %0d, row %0d, word %0d: %h instead of %h", run[t].kind, run[t].layer, run[t].e, run[t].q, r, w, is, must));
                    return;
                end
            end
        end
    endfunction
    function automatic void start(input int t, input part_t a, input int grp, input int cycles);
        run[t].left = cycles; run[t].kind = a.kind; run[t].layer = a.layer; run[t].e = a.e; run[t].q = a.q;
        run[t].tok = a.tok; run[t].x = a.x; run[t].row = a.row; run[t].grp = grp;
        look(t, 1);
    endfunction

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            a_ptr = 0; s_ptr = 0; f_ptr = 0; used = 0; s_grp = 0; s_left = 0; s_mode = 0; j_grp = 0; k = 0; err = 0; rnd = cfg_seed ^ (32'h9E3779B9 * (int'(cfg_ch) + 1));
            for (int i = 0; i < 2; i++) begin run[i].left = 0; out[i].delete(); end
            for (int i = 0; i < NQ; i++) done[i] = 0;
            for (int i = 0; i < (1 << (ID_W+1)); i++) begin pw[i] = -1; pn[i] = 0; end
            for (int r = 0; r < 32; r++) for (int b = 0; b < 4; b++) for (int a = 0; a < (1 << XB_W); a++) x[r][b][a] = '1;
            {pt_ready, tk_ready, rj_ready, rd_ready, g_valid, ev_part, o_valid} <= '0;
            ev_down <= '0;
            n_stop <= 0; n_store <= 0; n_live <= 0; n_job <= 0;
        end else begin
            automatic int i, w, g;
            ev_part <= 1'b0; ev_down <= '0; o_valid <= 1'b0; rj_ready <= 1'b0;
            for (int l = 0; l < 4; l++) if (x_v[l]) x[x_row[l]][l][x_addr[l]] = x_data[l];

            // ------------------------------------------------- parts and tokens
            if (pt_valid && pt_ready) begin
                automatic int n = 2*int'(cfg_nf), at = a_ptr % n, half = at == 0 ? 0 : at == n - 1 ? 1 : 1 - at % 2;     // GU0 GU1 D0 GU2 D1 ...
                i = a_ptr % NP;
                g = a_ptr / n * int'(cfg_nf) + (at == n - 1 ? int'(cfg_nf) - 1 : half == 0 ? (at + 1) / 2 : at / 2 - 1);
                if (int'(pt.kind) != half || int'(pt.page) != g * int'(cfg_pitch) + half * int'(cfg_down) || int'(pt.layer) != a_ptr / n % 4)
                    fail($sformatf("part %0d: kind %0d, layer %0d, page %0d", a_ptr, pt.kind, pt.layer, pt.page));
                p[i] = '{half, a_ptr / n, g % int'(cfg_nf), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
                a_ptr++;
            end
            pt_ready <= a_ptr - f_ptr < NP && rest() == 0;
            i = int'(tk.part) % NP;
            if (tk_valid && tk_ready) begin
                if ((int'(tk.part) - f_ptr % (1 << PN_W) + (1 << PN_W)) % (1 << PN_W) >= a_ptr - f_ptr) fail($sformatf("tokens for part %0d, which is not here", tk.part));
                if (tk.tok != '0 && p[i].kind != int'(tk.kind)) fail("tokens for the wrong half");
                p[i].rdy = 1; p[i].last = int'(tk.last); p[i].tok = int'(tk.tok); p[i].q = int'(tk.q); p[i].x = int'(tk.x); p[i].row = int'(tk.row);
                tk_ready <= 1'b0;
            end else tk_ready <= tk_valid && p[i].rdy == 0 && rest() == 0;

            // ------------------------------------------------- the stream
            if (s_mode == 0 && s_ptr != a_ptr && rest() == 0) begin
                i = s_ptr % NP;
                w = int'(cfg_lines[p[i].kind]);
                if (p[i].rdy == 1 && p[i].tok == 0) s_mode = 4;
                else if (p[i].rdy == 1) begin
                    if (run[0].left == 0 && out[0].size() <= ROWS && (p[i].last == 1 || used + w <= int'(cfg_ring))) s_mode = p[i].last == 1 ? 1 : 3;
                end else if (used + w <= int'(cfg_ring)) s_mode = 2;
                s_left = (w * int'(cfg_tl) + 2) / 3;
                if (s_mode == 0) n_stop <= n_stop + 1;
                if (s_mode == 2) n_store <= n_store + 1;
                if (s_mode == 2 || s_mode == 3) begin
                    used += w;
                    p[i].space += w;
                end
                if (s_mode == 1 || s_mode == 3) begin
                    n_live <= n_live + 1;
                    start(0, p[i], s_grp, s_left);
                end
            end else if (s_mode != 0) begin
                s_left--;
                if (s_left == 0) begin
                    i = s_ptr % NP;
                    if (s_mode == 2) p[i].st++;
                    s_mode = 0;
                    s_grp++;
                    if (s_grp == int'(cfg_g[p[i].kind])) begin
                        p[i].str = 1;
                        s_grp = 0;
                        s_ptr++;
                        ev_part <= 1'b1;
                    end
                end
            end

            // ------------------------------------------------- weights from HBM: the ring first, then resident experts
            if (run[1].left == 0 && out[1].size() <= ROWS && rest() == 0) begin
                automatic int hit = -1;
                for (int n = f_ptr; n < a_ptr && hit < 0; n++) if (p[n%NP].rdy == 1 && p[n%NP].tok != 0 && p[n%NP].st != p[n%NP].rp) hit = n % NP;
                if (hit >= 0) begin
                    start(1, p[hit], p[hit].rp, (int'(cfg_lines[p[hit].kind]) * int'(cfg_tb) + 2) / 3);
                    p[hit].rp++;
                end else if (rj_valid && !rj_ready) begin
                    automatic int a = int'(rj.addr) - int'(cfg_rbase) - (rj.kind ? int'(cfg_rdown) : 0), n = a / int'(cfg_rwords);
                    if (a % int'(cfg_rwords) != 0 || n / int'(cfg_nr) % 4 != int'(rj.layer)) fail("address of a resident expert");
                    start(1, '{int'(rj.kind), n / int'(cfg_nr), int'(cfg_nf) + n % int'(cfg_nr), 1, 1, int'(rj.tok), int'(rj.q), int'(rj.x), int'(rj.row), 0, 0, 0, 0},
                          j_grp, (int'(cfg_lines[rj.kind]) * int'(cfg_tb) + 2) / 3);
                    j_grp++;
                    n_job <= n_job + 1;
                    if (j_grp == int'(cfg_g[rj.kind])) begin
                        j_grp = 0;
                        rj_ready <= 1'b1;
                    end
                end
            end

            // ------------------------------------------------- a slot takes its next lot; slots are given back in order
            for (int n = f_ptr; n < s_ptr; n++) begin
                i = n % NP;
                if (p[i].rdy == 1 && p[i].last == 0 && p[i].st == p[i].rp) begin
                    p[i].rdy = 0;
                    p[i].st  = int'(cfg_g[p[i].kind]);
                    p[i].rp  = 0;
                end
            end
            i = f_ptr % NP;
            if (f_ptr < s_ptr && p[i].rdy == 1 && p[i].last == 1 && (p[i].tok == 0 || p[i].st == p[i].rp)) begin
                used -= p[i].space;
                f_ptr++;
            end

            // ------------------------------------------------- tiles
            for (int t = 0; t < 2; t++) if (run[t].left > 1 || (run[t].left == 1 && rest() == 0)) begin
                run[t].left--;
                if (run[t].left == 0) begin
                    look(t, 0);
                    for (int r = 0; r < run[t].tok; r++)
                        out[t].push_back('{run[t].kind, run[t].layer, run[t].e, run[t].q, run[t].tok, run[t].row + r, run[t].grp, r, run[t].token[r]});
                end
            end

            // ------------------------------------------------- results: a word for all channels, or a row of down results
            if (g_ready) g_valid <= 1'b0;
            g = random(2);
            if (out[g].size() == 0) g = 1 - g;
            if (out[g].size() != 0 && rest() == 0)
                if (out[g][0].kind == 1) begin
                    automatic res_t o = out[g].pop_front();
                    automatic int own = (o.layer << 20) | (o.e << 10) | o.token;
                    if (pw[o.row] != own) begin
                        if (pn[o.row] != 0) fail($sformatf("row %0d is taken", o.row));
                        pn[o.row] = 0;
                    end
                    pw[o.row] = own;
                    pn[o.row]++;
                    if (o.r == o.tok - 1) done[o.q]++;
                    if (done[o.q] == int'(cfg_g[1])) begin
                        done[o.q] = 0;
                        ev_down[o.q] <= 1'b1;
                    end
                end else if (!g_valid || g_ready) begin
                    automatic res_t o = out[g].pop_front();
                    automatic int b = o.grp * NCH + int'(cfg_ch);
                    g_valid <= 1'b1;
                    g_lane  <= 2'(b);
                    g_q     <= Q_W'(o.q);
                    g_row   <= ROW_W'(o.r);
                    g_addr  <= cfg_qa[o.q] + XB_W'(b / 4);
                    g_data  <= 72'({2'd2, 8'(o.layer), 8'(o.e), 10'(o.token), 9'(b)});
                end

            // ------------------------------------------------- terms of a sum: complete, in the order of the choices, none missing
            if (rd_valid && rd_ready) begin
                automatic int own = pw[rd.row], l = own >> 20, e = (own >> 10) & 1023, s;
                if (own < 0 || (own & 1023) != int'(rd.token)) fail($sformatf("row %0d is not of token %0d", rd.row, rd.token));
                else begin
                    if (pn[rd.row] != int'(cfg_g[1])) fail($sformatf("row %0d has %0d groups", rd.row, pn[rd.row]));
                    s = slot(l, int'(rd.token), e);
                    if (s < k) fail($sformatf("token %0d: expert %0d out of turn", rd.token, e));
                    else if (rd.gate != pick[(l*1024 + int'(rd.token))*8 + s][31:16]) fail("gate");
                    for (int c = k; c < (rd.last ? int'(cfg_k) : s); c++)
                        if (c != s && want(l, int'(rd.token), c) >= 0 && want(l, int'(rd.token), c) < int'(cfg_nf) + int'(cfg_nr))
                            fail($sformatf("token %0d: expert %0d is missing", rd.token, want(l, int'(rd.token), c)));
                end
                k = rd.last ? 0 : s + 1;
                pn[rd.row] = 0;
                o_valid <= rd.last;
            end
            rd_ready <= rest() == 0;
        end
endmodule
`default_nettype wire
