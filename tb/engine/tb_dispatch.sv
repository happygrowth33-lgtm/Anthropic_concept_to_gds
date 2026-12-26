// The dispatcher with its lists, the chain of stations and a model of every channel. The bench
// plays the attention part: a time after the last sum of a layer it hands over the choices and the
// activations of the next one. All checks sit in ch_model.
`default_nettype none
module tb_dispatch import eng_pkg::*; #(parameter int NCH = 2, parameter int ROWS = 4, parameter int PART_LG = 4) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 load,           // choices have been written
    input  wire  [E_W:0]        cfg_nf, cfg_nr,
    input  wire  [G_W-1:0]      cfg_first,
    input  wire  [3:0]          cfg_k,
    input  wire  [PG_W-1:0]     cfg_pitch, cfg_down,
    input  wire  [HM_W-1:0]     cfg_rwords, cfg_rdown, cfg_rbase,
    input  wire  [1:0][LN_W:0]  cfg_lines,
    input  wire  [1:0][4:0]     cfg_g,
    input  wire  [1:0][NQ-1:0]  cfg_qmask,
    input  wire  [1:0][NS-1:0]  cfg_smask,
    input  wire  [1:0]          cfg_lead,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,
    input  wire  [3:0][15:0]    cfg_tl,         // per channel (the last ones repeat): thirds of a cycle for 64 inputs of a group on the link
    input  wire  [3:0][15:0]    cfg_tb,         // and from HBM
    input  wire  [15:0]         cfg_ring,
    input  wire  [7:0]          cfg_rest, cfg_srest,        // chance in 256 of a pause: channels, activation store
    input  wire  [31:0]         cfg_seed,
    input  wire  [15:0]         cfg_layers, cfg_tokens, cfg_att,
    input  wire                 go,
    output logic [31:0]         layers, sums, cycles, stop, store, live, jobs, errs, words, idle_for,
    output logic [31:0]         n_up, n_cm, m_dn, m_up, m_wait,         // words back, commands, most words out and back in 1,024 cycles, longest wait for a place
    output logic                done
);
    localparam int T_W = TOK_W + 1 + ID_W, N_W = 17 + ID_W, M_W = K_W + 1, A_LAT = 5;
    logic c_valid, c_ready, c_last, l_valid, l_bank, l_done, q_tre, q_twe, q_ere, q_ewe, q_mre, q_mwe, rw_we, rr_re, as_valid, as_ready, ad_valid, ly_valid, ly_ready;
    logic [TOK_W-1:0] c_token;
    logic [K_W-1:0] c_slot;
    logic [G_W-1:0] c_expert;
    logic [15:0] c_gate;
    logic [PG_W-1:0] ly_page;
    logic [HM_W-1:0] ly_res;
    logic [E_W-1:0] q_tra, q_twa;
    logic [ID_W-1:0] q_era, q_ewa, rw_data, rr_data;
    logic [TOK_W-1:0] q_mra, q_mwa;
    logic [T_W-1:0] q_trd, q_twd;
    logic [N_W-1:0] q_erd, q_ewd;
    logic [M_W-1:0] q_mrd, q_mwd;
    logic [Q_W+ROW_W-1:0] rw_addr, rr_addr;
    logic [TOK_W+LN_W-1:0] as_addr;
    logic [3:0][71:0] ad_data;
    logic [1:0] t_we, t_re, e_we, e_re, m_we, m_re;
    logic [1:0][E_W-1:0] t_wa, t_ra;
    logic [1:0][T_W-1:0] t_wd, t_rd;
    logic [1:0][ID_W-1:0] e_wa, e_ra;
    logic [1:0][N_W-1:0] e_wd, e_rd;
    logic [1:0][TOK_W-1:0] m_wa, m_ra;
    logic [1:0][M_W-1:0] m_wd, m_rd;
    wire [E_W:0]   cfg_n    = cfg_nf + cfg_nr;
    wire [K_W-1:0] cfg_ktop = K_W'(cfg_k - 1'b1);
    eng_lists u_lists (.*);
    for (genvar b = 0; b < 2; b++) begin : bank
        ram_1r1w #(.AW(E_W), .DW(T_W)) u_t (.clk, .we(t_we[b]), .waddr(t_wa[b]), .wdata(t_wd[b]), .re(t_re[b]), .raddr(t_ra[b]), .rdata(t_rd[b]));
        ram_1r1w #(.AW(ID_W), .DW(N_W)) u_e (.clk, .we(e_we[b]), .waddr(e_wa[b]), .wdata(e_wd[b]), .re(e_re[b]), .raddr(e_ra[b]), .rdata(e_rd[b]));
        ram_1r1w #(.AW(TOK_W), .DW(M_W)) u_m (.clk, .we(m_we[b]), .waddr(m_wa[b]), .wdata(m_wd[b]), .re(m_re[b]), .raddr(m_ra[b]), .rdata(m_rd[b]));
    end
    ram_1r1w #(.AW(Q_W+ROW_W), .DW(ID_W)) u_rows (.clk, .we(rw_we), .waddr(rw_addr), .wdata(rw_data), .re(rr_re), .raddr(rr_addr), .rdata(rr_data));

    // chain: [i] is what station i sees from the dispatcher's side, [NCH] the far end
    logic [NCH:0][3:0]              dn_v, up_v;
    logic [NCH:0][3:0][ROW_W-1:0]   dn_row, up_row;
    logic [NCH:0][3:0][XB_W-1:0]    dn_addr, up_addr;
    logic [NCH:0][3:0][71:0]        dn_data, up_data;
    logic [NCH:0]                   cm_v;
    op_t  [NCH:0]                   cm_op;
    logic [NCH:0][CM_W-1:0]         cm_d;
    logic [NCH:0][3:0][Q_W-1:0]     up_q;
    logic [NCH:0][EV_W-1:0]         ev;
    eng_dispatch #(.ROWS(ROWS)) dut (.clk, .rst_n, .cfg_nf, .cfg_nr, .cfg_ktop, .cfg_pitch, .cfg_down, .cfg_rwords, .cfg_rdown, .cfg_lines, .cfg_qmask, .cfg_smask, .cfg_lead, .cfg_qa, .cfg_sa,
        .ly_valid, .ly_ready, .ly_page, .ly_res, .l_valid, .l_bank, .l_done, .q_tre, .q_tra, .q_trd, .q_twe, .q_twa, .q_twd, .q_ere, .q_era, .q_erd, .q_ewe, .q_ewa, .q_ewd,
        .q_mre, .q_mra, .q_mrd, .q_mwe, .q_mwa, .q_mwd, .rw_we, .rw_addr, .rw_data, .rr_re, .rr_addr, .rr_data, .as_valid, .as_ready, .as_addr, .ad_valid, .ad_data,
        .dn_v(dn_v[0]), .dn_row(dn_row[0]), .dn_addr(dn_addr[0]), .dn_data(dn_data[0]), .cm_v(cm_v[0]), .cm_op(cm_op[0]), .cm_d(cm_d[0]),
        .up_v(up_v[0]), .up_q(up_q[0]), .up_row(up_row[0]), .up_addr(up_addr[0]), .up_data(up_data[0]), .ev(ev[0]));
    assign {up_v[NCH], up_q[NCH], up_row[NCH], up_addr[NCH], up_data[NCH], ev[NCH]} = '0;
    logic [NCH-1:0]       o_valid;
    logic [NCH-1:0][31:0] n_stop, n_store, n_live, n_job, n_err;
    for (genvar i = 0; i < NCH; i++) begin : ch
        logic g_valid, g_ready, pt_valid, pt_ready, tk_valid, tk_ready, rj_valid, rj_ready, rd_valid, rd_ready, ev_part;
        logic [1:0] g_lane;
        logic [Q_W-1:0] g_q;
        logic [ROW_W-1:0] g_row;
        logic [XB_W-1:0] g_addr;
        logic [71:0] g_data;
        logic [NQ-1:0] ev_down;
        pt_t pt;
        tk_t tk;
        rj_t rj;
        rd_t rd;
        eng_xnet #(.PART_LG(PART_LG)) u_st (.clk, .rst_n, .last(1'(i == NCH-1)), .first(1'(i == 0)), .gn_i(1'b0), .gn_o(),
            .dn_v_i(dn_v[i]), .dn_row_i(dn_row[i]), .dn_addr_i(dn_addr[i]), .dn_data_i(dn_data[i]), .cm_v_i(cm_v[i]), .cm_op_i(cm_op[i]), .cm_d_i(cm_d[i]),
            .dn_v_o(dn_v[i+1]), .dn_row_o(dn_row[i+1]), .dn_addr_o(dn_addr[i+1]), .dn_data_o(dn_data[i+1]), .cm_v_o(cm_v[i+1]), .cm_op_o(cm_op[i+1]), .cm_d_o(cm_d[i+1]),
            .up_v_i(up_v[i+1]), .up_q_i(up_q[i+1]), .up_row_i(up_row[i+1]), .up_addr_i(up_addr[i+1]), .up_data_i(up_data[i+1]), .ev_i(ev[i+1]),
            .up_v_o(up_v[i]), .up_q_o(up_q[i]), .up_row_o(up_row[i]), .up_addr_o(up_addr[i]), .up_data_o(up_data[i]), .ev_o(ev[i]),
            .g_valid, .g_ready, .g_lane, .g_q, .g_row, .g_addr, .g_data, .pt_valid, .pt_ready, .pt, .tk_valid, .tk_ready, .tk, .rj_valid, .rj_ready, .rj,
            .rd_valid, .rd_ready, .rd, .ev_part, .ev_down);
        ch_model #(.NCH(NCH), .ROWS(ROWS), .PART_LG(PART_LG)) u_ch (.clk, .cfg_ch(4'(i)), .rst_n, .load, .cfg_nf, .cfg_nr, .cfg_pitch, .cfg_down, .cfg_rwords, .cfg_rdown, .cfg_rbase,
            .cfg_lines, .cfg_qa, .cfg_g, .cfg_tl(cfg_tl[i%4]), .cfg_tb(cfg_tb[i%4]), .cfg_ring, .cfg_rest, .cfg_seed, .cfg_first(16'(cfg_first)), .cfg_k(16'(cfg_k)),
            .x_v(dn_v[i+1]), .x_row(dn_row[i+1]), .x_addr(dn_addr[i+1]), .x_data(dn_data[i+1]),
            .pt_valid, .pt_ready, .pt, .tk_valid, .tk_ready, .tk, .rj_valid, .rj_ready, .rj, .rd_valid, .rd_ready, .rd,
            .g_valid, .g_ready, .g_lane, .g_q, .g_row, .g_addr, .g_data, .ev_part, .ev_down,
            .o_valid(o_valid[i]), .n_stop(n_stop[i]), .n_store(n_store[i]), .n_live(n_live[i]), .n_job(n_job[i]), .n_err(n_err[i]));
    end
    always_comb begin
        stop = '0; store = '0; live = '0; jobs = '0; errs = '0;
        for (int i = 0; i < NCH; i++) begin
            stop += n_stop[i]; store += n_store[i]; live += n_live[i]; jobs += n_job[i]; errs += n_err[i];
        end
    end

    // ------------------------------------------------- load of the chain
    logic [NCH-1:0]       late;
    logic [NCH-1:0][31:0] waited;
    logic [31:0]          w_dn, w_up;
    for (genvar i = 0; i < NCH; i++) begin : load_of
        assign late[i] = ch[i].g_valid && !ch[i].g_ready;
        always_ff @(posedge clk or negedge rst_n) if (!rst_n) waited[i] <= '0; else waited[i] <= late[i] ? waited[i] + 1 : '0;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {n_up, n_cm, m_dn, m_up, m_wait, w_dn, w_up} <= '0;
        else if (go) begin
            n_up <= n_up + 32'($countones(up_v[0]));
            n_cm <= n_cm + 32'(cm_v[0]);
            w_dn <= (cycles[9:0] == '0 ? '0 : w_dn) + 32'($countones(dn_v[0]));
            w_up <= (cycles[9:0] == '0 ? '0 : w_up) + 32'($countones(up_v[0]));
            if (w_dn > m_dn) m_dn <= w_dn;
            if (w_up > m_up) m_up <= w_up;
            for (int i = 0; i < NCH; i++) if (waited[i] > m_wait) m_wait = waited[i];
        end

    // ------------------------------------------------- activation store: some cycles of latency, names as words
    logic [31:0]                        rnd;
    logic [A_LAT-1:0]                   a_v;
    logic [A_LAT-1:0][TOK_W+LN_W-1:0]   a_a;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            a_v      <= '0;
            as_ready <= 1'b0;
            rnd      <= cfg_seed;
        end else begin
            a_v      <= {a_v[A_LAT-2:0], as_valid && as_ready};
            rnd      <= rnd * 32'd69069 + 32'd1;
            as_ready <= rnd[31:24] >= cfg_srest;
        end
    always_ff @(posedge clk) a_a <= {a_a[A_LAT-2:0], as_addr};
    assign ad_valid = a_v[A_LAT-1];
    always_comb for (int l = 0; l < 4; l++) ad_data[l] = 72'({2'd1, 8'(layers), 10'(a_a[A_LAT-1][LN_W +: TOK_W]), 9'({a_a[A_LAT-1][LN_W-1:0], 2'(l)})});

    // ------------------------------------------------- the attention part
    logic [31:0] pick [1 << 18];
    int          due [256];                                 // tokens of a layer with a choice on this stack
    int          got [NCH], wait_for, ly, cl, ct, cs;
    logic        run, sent;                                 // choices of the layer on their way, all sent
    string       fn;
    always @(posedge load) if ($value$plusargs("work=%s", fn)) $readmemh({fn, "/picks.hex"}, pick);
    assign ly_valid = go && ly < int'(cfg_layers);
    assign ly_page  = PG_W'(ly * int'(cfg_nf)) * cfg_pitch;
    assign ly_res   = cfg_rbase + HM_W'(ly * int'(cfg_nr)) * cfg_rwords;
    assign c_valid  = run;
    assign {c_gate, c_expert} = {pick[(cl*1024 + ct)*8 + cs][31:16], pick[(cl*1024 + ct)*8 + cs][G_W-1:0]};
    assign c_token  = TOK_W'(ct);
    assign c_slot   = K_W'(cs);
    assign c_last   = ct == int'(cfg_tokens) - 1 && cs == int'(cfg_k) - 1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            layers <= '0; sums <= '0; cycles <= '0; words <= '0; done <= 1'b0; idle_for <= '0;
            ly <= 0; cl <= 0; ct <= 0; cs <= 0; run <= 1'b0; sent <= 1'b0; wait_for = 1;
            for (int i = 0; i < NCH; i++) got[i] = 0;
            for (int l = 0; l < 256; l++) due[l] = -1;
        end else if (go) begin
            automatic int all = 1;
            cycles <= cycles + 1;
            words  <= words + 32'($countones(dn_v[0]));
            idle_for <= dn_v[0] != '0 || cm_v[0] || o_valid != '0 ? '0 : idle_for + 1;
            if (ly_valid && ly_ready) ly <= ly + 1;
            if (due[layers[7:0]] < 0) begin
                due[layers[7:0]] = 0;
                for (int t = 0; t < int'(cfg_tokens); t++) begin
                    automatic int here = 0;
                    for (int s = 0; s < int'(cfg_k); s++)
                        if (pick[(int'(layers)*1024 + t)*8 + s][15:0] >= 16'(cfg_first) && pick[(int'(layers)*1024 + t)*8 + s][15:0] < 16'(cfg_first) + 16'(cfg_n)) here = 1;
                    due[layers[7:0]] += here;
                end
            end
            if (wait_for > 0 && !done) begin                 // attention
                wait_for--;
                if (wait_for == 0) begin run <= 1'b1; cl <= int'(layers); ct <= 0; cs <= 0; end
            end
            if (c_valid && c_ready) begin
                if (c_last) begin run <= 1'b0; sent <= 1'b1; end
                cs <= cs == int'(cfg_k) - 1 ? 0 : cs + 1;
                if (cs == int'(cfg_k) - 1) ct <= ct + 1;
            end
            for (int i = 0; i < NCH; i++) begin
                got[i] += int'(o_valid[i]);
                if (got[i] < due[layers[7:0]]) all = 0;
            end
            sums <= sums + 32'(o_valid[0]);
            if (all == 1 && sent && !done && l_free) begin
                for (int i = 0; i < NCH; i++) got[i] = 0;
                layers   <= layers + 1;
                done     <= layers + 1 == 32'(cfg_layers);
                wait_for  = int'(cfg_att) + 1;
                sent     <= 1'b0;
            end
        end
    // Shown once if nothing moves for a long time: where everybody waits.
    always_ff @(posedge clk) if (idle_for == 32'd20000) begin
        $display("STUCK layer %0d  announced to all %0d, passed in all %0d, open places tk %0d rd %0d", layers, dut.n_part, dut.n_gone, dut.tk_room, dut.rd_room);
        for (int i = 0; i < 2; i++) $display("STUCK maker %0d state %0d expert %0d parts %0d %0d tokens %0d", i, dut.u_maker.cs[i], dut.u_maker.e[i], dut.u_maker.part[i][0], dut.u_maker.part[i][1], dut.u_maker.cnt[i]);
        $display("STUCK resident %0d of %0d, spaces free %b, lots:", dut.u_maker.re, cfg_nr, dut.s_free);
        for (int i = 0; i < NQ; i++) $display("STUCK   lot %0d state %0d expert %0d tokens %0d last %0d parts %0d %0d words %0d after lot %0d (%0d)", i, dut.u_lots.st[i], dut.u_lots.lot[i].e, dut.u_lots.lot[i].tok, dut.u_lots.lot[i].last,
                                               dut.u_lots.lot[i].part[0], dut.u_lots.lot[i].part[1], dut.u_lots.cnt[i], dut.u_lots.lot[i].pred, dut.u_lots.pv[i]);
    end
    for (genvar i = 0; i < NCH; i++) begin : show
        always_ff @(posedge clk) if (idle_for == 32'd20001 + i) begin
            $display("STUCK channel %0d: parts taken %0d, streamed %0d (group %0d), given back %0d, ring %0d of %0d", i, ch[i].u_ch.a_ptr, ch[i].u_ch.s_ptr, ch[i].u_ch.s_grp, ch[i].u_ch.f_ptr, ch[i].u_ch.used, cfg_ring);
            $display("STUCK   tokens waiting %0d, first for part %0d, number %0d, last %0d; jobs waiting %0d, words waiting %0d; tiles busy %0d %0d, rows waiting %0d %0d", ch[i].u_st.u_tk.n, ch[i].tk.part, ch[i].tk.tok, ch[i].tk.last,
                     ch[i].u_st.u_rj.n, ch[i].u_st.u_g.n, ch[i].u_ch.run[0].left, ch[i].u_ch.run[1].left, ch[i].u_ch.out[0].size(), ch[i].u_ch.out[1].size());
            for (int n = ch[i].u_ch.f_ptr; n < ch[i].u_ch.a_ptr; n++) begin
                automatic int k = n % (1 << PART_LG);
                $display("STUCK   part %0d: half %0d of expert %0d, tokens there %0d last %0d number %0d, in the ring %0d, fetched %0d", n, ch[i].u_ch.p[k].kind, ch[i].u_ch.p[k].e, ch[i].u_ch.p[k].rdy, ch[i].u_ch.p[k].last,
                         ch[i].u_ch.p[k].tok, ch[i].u_ch.p[k].st, ch[i].u_ch.p[k].rp);
            end
        end
    end

    // the choices of a layer have gone in and the dispatcher is done with them
    logic l_free, l_open;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                         l_open <= 1'b0;
        else if (l_done)                    l_open <= 1'b0;
        else if (c_valid && c_ready && c_last) l_open <= 1'b1;
    assign l_free = !l_open;
endmodule
`default_nettype wire
