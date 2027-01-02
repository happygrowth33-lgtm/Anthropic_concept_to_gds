// The board trial of the shell: copies between two buffers through the logic, fills a buffer with a pattern, checks a buffer against it,
// and gives the CRC-32 of the bytes it read and of the bytes it wrote. Registers on the bus of ctl_core; README.md has the map.
//
// A run ends as `done`, as `stopped`, or with a bit of ERROR. `stopped` and a bit of ERROR can stand together: after a stop the bursts under way still
// get their answers, and one of them may be an error. So software reads ERROR also after `stopped`, once STATUS says quiet. Unless a run ends as `done`,
// part of the destination may be written, never anything outside of it.
`default_nettype none
module xs_copy #(
    parameter integer CHUNK_LG = 21,
    parameter integer ENT_LG   = 8,
    parameter integer PA_W     = 40,
    parameter integer BUF_LG   = 6
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 reg_valid,
    output logic                reg_ready,
    input  wire                 reg_write,
    input  wire  [23:0]         reg_addr,
    input  wire  [31:0]         reg_wdata,
    input  wire  [3:0]          reg_strb,
    output logic [31:0]         reg_rdata,
    input  wire                 reg_late,                   // from xs_axil
    output logic                quiet,
    output logic                m_arvalid,
    input  wire                 m_arready,
    output logic [PA_W-1:0]     m_araddr,
    output logic [7:0]          m_arlen,
    input  wire                 m_rvalid,
    output logic                m_rready,
    input  wire  [127:0]        m_rdata,
    input  wire  [1:0]          m_rresp,
    input  wire                 m_rlast,
    output logic                m_awvalid,
    input  wire                 m_awready,
    output logic [PA_W-1:0]     m_awaddr,
    output logic [7:0]          m_awlen,
    output logic                m_wvalid,
    input  wire                 m_wready,
    output logic [127:0]        m_wdata,
    output logic [15:0]         m_wstrb,
    output logic                m_wlast,
    input  wire                 m_bvalid,
    output logic                m_bready,
    input  wire  [1:0]          m_bresp
);
    localparam logic [31:0] ID      = 32'h58533031;         // "XS01"
    localparam logic [31:0] LIMIT0  = 32'd1048576;          // cycles; 21 ms at 50 MHz
    localparam logic [1:0]  M_COPY  = 2'd0, M_FILL = 2'd1, M_CHECK = 2'd2;      // 3 = read and CRC only
    localparam integer      BASE_W  = PA_W - CHUNK_LG;

    // ------------------------------------------------------------ registers
    logic [1:0]  mode, mode_q;
    logic [31:0] src, dst, len, seed, limit;
    logic        stop_r, busy, done, stopped, e_refused, e_arg, e_late, e_table;
    logic [31:0] src_q, dst_q, len_q, seed_q;
    logic [31:0] n_rburst, n_rbeat, n_wburst, n_wbeat, n_run, n_clk;
    logic [31:0] crc_rd, crc_wr, bad, bad_at;
    logic        bad_any;
    logic [11:0] errors;
    logic        hit, we, cmd_w, start, start_ok, arg_ok, clear_err, clear_tab, can_touch;
    logic        tab_sel, tab_we;
    logic [31:0] mask, rdata;
    logic [9:0]  ra;

    logic        rd_run, rd_fin, rd_quiet, rd_eresp, rd_etime, rd_emap, rd_eproto, rd_burst;
    logic        wr_run, wr_fin, wr_quiet, wr_eresp, wr_etime, wr_emap, wr_eproto, wr_burst;
    logic        halt;

    assign hit       = reg_valid && !reg_ready;
    assign we        = hit && reg_write;
    assign ra        = reg_addr[11:2];
    assign mask      = {{8{reg_strb[3]}}, {8{reg_strb[2]}}, {8{reg_strb[1]}}, {8{reg_strb[0]}}};
    assign quiet     = rd_quiet && wr_quiet;
    assign can_touch = quiet && !busy;
    assign cmd_w     = we && reg_addr[23:0] == 24'h008 && reg_strb[0];
    assign start     = cmd_w && reg_wdata[0];
    assign clear_err = cmd_w && reg_wdata[1] && can_touch;
    assign clear_tab = cmd_w && reg_wdata[2] && can_touch;
    assign tab_sel   = reg_addr[23:10] == 14'd1;                                    // 0x400 .. 0x7FC
    assign tab_we    = we && tab_sel && reg_strb == 4'hF && can_touch;
    assign errors    = {e_table, e_late, e_arg, e_refused, wr_eproto, rd_eproto, wr_emap, rd_emap, wr_etime, rd_etime, wr_eresp, rd_eresp};
    assign arg_ok    = len != '0;
    assign start_ok  = start && can_touch && !stop_r && errors == '0 && !reg_wdata[1] && !reg_wdata[2];

    always_ff @(posedge clk)
        if (!rst_n) begin
            reg_ready <= 1'b0;
            mode      <= M_COPY;
            src       <= '0;
            dst       <= '0;
            len       <= '0;
            seed      <= '0;
            limit     <= LIMIT0;
            stop_r    <= 1'b0;
            e_refused <= 1'b0;
            e_arg     <= 1'b0;
            e_late    <= 1'b0;
            e_table   <= 1'b0;
        end else begin
            reg_ready <= hit;
            if (we && reg_addr == 24'h00C && reg_strb[0]) stop_r <= reg_wdata[0];
            if (we && reg_addr == 24'h018 && reg_strb[0]) mode   <= reg_wdata[1:0];
            if (we && reg_addr == 24'h01C) src   <= (src   & ~mask) | (reg_wdata & mask);
            if (we && reg_addr == 24'h020) dst   <= (dst   & ~mask) | (reg_wdata & mask);
            if (we && reg_addr == 24'h024) len   <= (len   & ~mask) | (reg_wdata & mask);
            if (we && reg_addr == 24'h028) seed  <= (seed  & ~mask) | (reg_wdata & mask);
            if (we && reg_addr == 24'h02C) limit <= (limit & ~mask) | (reg_wdata & mask);
            if (clear_err) begin
                e_refused <= 1'b0;
                e_arg     <= 1'b0;
                e_late    <= 1'b0;
                e_table   <= 1'b0;
            end
            if ((start && !start_ok) || (cmd_w && (reg_wdata[1] || reg_wdata[2]) && !can_touch)) e_refused <= 1'b1;
            if (start_ok && !arg_ok)              e_arg   <= 1'b1;
            if (we && tab_sel && !tab_we)         e_table <= 1'b1;
            if (reg_late)                         e_late  <= 1'b1;
        end

    // ------------------------------------------------------------ chunk table; its read port serves the registers while nothing runs
    logic [31:CHUNK_LG]  rd_idx, wr_idx, a_idx;
    logic                a_ok, b_ok;
    logic [BASE_W-1:0]   a_base, b_base;
    logic [31:CHUNK_LG]  reg_idx;
    always_comb begin
        reg_idx = '0;
        reg_idx[CHUNK_LG +: ENT_LG] = reg_addr[2 +: ENT_LG];
    end
    assign a_idx = busy ? rd_idx : reg_idx;
    xs_chunks #(.CHUNK_LG(CHUNK_LG), .ENT_LG(ENT_LG), .PA_W(PA_W)) u_chunks (
        .clk, .rst_n, .clear(clear_tab), .we(tab_we), .wa(reg_addr[2 +: ENT_LG]), .w_ok(reg_wdata[31]), .w_base(reg_wdata[BASE_W-1:0]),
        .a_idx, .a_ok, .a_base, .b_idx(wr_idx), .b_ok, .b_base);

    // The table answers one cycle after the question, in the cycle of reg_ready; all other registers are read at that time, too.
    always_comb begin
        rdata = '0;
        case (ra)
            10'h000: rdata = ID;
            10'h001: rdata = {8'(PA_W), 8'(CHUNK_LG), 8'(ENT_LG), 8'd1};
            10'h003: rdata = {31'd0, stop_r};
            10'h004: rdata = {27'd0, bad_any, stopped, done, quiet, busy};
            10'h005: rdata = {20'd0, errors};
            10'h006: rdata = {30'd0, mode};
            10'h007: rdata = src;
            10'h008: rdata = dst;
            10'h009: rdata = len;
            10'h00A: rdata = seed;
            10'h00B: rdata = limit;
            10'h00C: rdata = crc_rd;
            10'h00D: rdata = crc_wr;
            10'h00E: rdata = bad;
            10'h00F: rdata = bad_at;
            10'h010: rdata = n_rburst;
            10'h011: rdata = n_rbeat;
            10'h012: rdata = n_wburst;
            10'h013: rdata = n_wbeat;
            10'h014: rdata = n_run;
            10'h015: rdata = n_clk;
            default: if (tab_sel && !busy) begin
                rdata[BASE_W-1:0] = a_base;
                rdata[31]         = a_ok;
            end
        endcase
        if (reg_addr[23:12] != '0) rdata = '0;
    end
    assign reg_rdata = rdata;

    // ------------------------------------------------------------ one run
    logic        go, want_rd, want_wr, want_cmp;
    logic        rd_cmd, wr_cmd, rd_crdy, wr_crdy;
    logic        rd_ok, wr_ok, al_ok;                                   // this part has come to its end
    logic [2:0]  tail;                                                  // cycles until the CRC and the comparison have settled
    logic [32:0] rd_n, wr_n;
    logic        bad_end;
    logic        i_valid, i_ready, o_valid, o_ready, o_last;            // in and out of the alignment

    assign go       = start_ok && arg_ok;
    assign want_rd  = mode_q != M_FILL;
    assign want_wr  = mode_q == M_COPY || mode_q == M_FILL;
    assign want_cmp = mode_q == M_CHECK;
    assign bad_end  = errors[7:0] != '0;
    assign halt     = stop_r || bad_end;                                // one side in trouble stops the other
    assign rd_n     = {1'b0, len_q} + {29'd0, src_q[3:0]} + 33'd15;
    assign wr_n     = {1'b0, len_q} + {29'd0, dst_q[3:0]} + 33'd15;

    always_ff @(posedge clk)
        if (!rst_n) begin
            busy    <= 1'b0;
            done    <= 1'b0;
            stopped <= 1'b0;
            rd_cmd  <= 1'b0;
            wr_cmd  <= 1'b0;
            rd_ok   <= 1'b0;
            wr_ok   <= 1'b0;
            al_ok   <= 1'b0;
            tail    <= '0;
            mode_q  <= M_COPY;
            src_q   <= '0;
            dst_q   <= '0;
            len_q   <= '0;
            seed_q  <= '0;
        end else begin
            if (rd_cmd && rd_crdy) rd_cmd <= 1'b0;
            if (wr_cmd && wr_crdy) wr_cmd <= 1'b0;
            if (rd_fin)            rd_ok  <= 1'b1;
            if (wr_fin)            wr_ok  <= 1'b1;
            if (o_valid && o_ready && o_last) al_ok <= 1'b1;
            if (go) begin
                busy    <= 1'b1;
                done    <= 1'b0;
                stopped <= 1'b0;
                mode_q  <= mode;
                src_q   <= src;
                dst_q   <= dst;
                len_q   <= len;
                seed_q  <= seed;
                rd_cmd  <= mode != M_FILL;
                wr_cmd  <= mode == M_COPY || mode == M_FILL;
                rd_ok   <= 1'b0;
                wr_ok   <= 1'b0;
                al_ok   <= 1'b0;
                tail    <= '0;
            end else if (busy) begin
                if ((rd_ok || !want_rd) && (wr_ok || !want_wr) && al_ok) tail <= tail + 3'd1;
                if (tail == 3'd5) begin
                    busy <= 1'b0;
                    done <= 1'b1;
                end else if (halt && !rd_run && !wr_run) begin
                    busy    <= 1'b0;
                    rd_cmd  <= 1'b0;
                    wr_cmd  <= 1'b0;
                    stopped <= !bad_end;
                end
            end
        end

    // ------------------------------------------------------------ data: memory or pattern -> alignment -> memory or comparison
    logic         q_valid, q_ready, q_last;
    logic [127:0] q_data, pat, i_data, o_data;
    logic [28:0]  pat_n, out_n;
    logic [15:0]  q_keep, o_keep;
    logic         al_go, d_ready, q_first;

    xs_rd #(.CHUNK_LG(CHUNK_LG), .PA_W(PA_W), .BUF_LG(BUF_LG)) u_rd (
        .clk, .rst_n, .stop(halt), .clear(clear_err), .limit, .cmd_valid(rd_cmd), .cmd_ready(rd_crdy), .cmd_off(src_q[31:4]), .cmd_beats(rd_n[32:4]),
        .q_valid, .q_ready, .q_data, .q_last, .run(rd_run), .fin(rd_fin), .quiet(rd_quiet), .e_resp(rd_eresp), .e_time(rd_etime), .e_map(rd_emap),
        .e_proto(rd_eproto), .burst(rd_burst), .idx(rd_idx), .map_ok(a_ok), .map_base(a_base),
        .m_arvalid, .m_arready, .m_araddr, .m_arlen, .m_rvalid, .m_rready, .m_rdata, .m_rresp, .m_rlast);
    xs_wr #(.CHUNK_LG(CHUNK_LG), .PA_W(PA_W), .BUF_LG(BUF_LG)) u_wr (
        .clk, .rst_n, .stop(halt), .clear(clear_err), .limit, .cmd_valid(wr_cmd), .cmd_ready(wr_crdy), .cmd_off(dst_q[31:4]), .cmd_beats(wr_n[32:4]),
        .d_valid(o_valid && want_wr), .d_ready, .d_data(o_data), .d_strb(o_keep), .run(wr_run), .fin(wr_fin), .quiet(wr_quiet), .e_resp(wr_eresp),
        .e_time(wr_etime), .e_map(wr_emap), .e_proto(wr_eproto), .burst(wr_burst), .idx(wr_idx), .map_ok(b_ok), .map_base(b_base),
        .m_awvalid, .m_awready, .m_awaddr, .m_awlen, .m_wvalid, .m_wready, .m_wdata, .m_wstrb, .m_wlast, .m_bvalid, .m_bready, .m_bresp);

    assign i_valid = want_rd ? q_valid : busy;
    assign i_data  = want_rd ? q_data : pat;
    assign q_ready = i_ready && want_rd;
    assign o_ready = want_wr ? d_ready : 1'b1;
    always_ff @(posedge clk) al_go <= go;
    xs_align u_align (.clk, .start(al_go), .a(want_rd ? src_q[3:0] : 4'd0), .b(want_wr ? dst_q[3:0] : 4'd0), .len(len_q), .on(busy && !al_go),
        .i_valid, .i_ready, .i_data, .o_valid, .o_ready, .o_data, .o_keep, .o_last);

    // The pattern goes in at the input when it fills and is compared at the output when it checks.
    xs_pattern u_pat (.seed(seed_q), .beat(want_rd ? out_n : pat_n), .data(pat));
    always_ff @(posedge clk)
        if (al_go) begin
            pat_n <= '0;
            out_n <= '0;
        end else begin
            if (i_valid && i_ready) pat_n <= pat_n + 29'd1;
            if (o_valid && o_ready) out_n <= out_n + 29'd1;
        end

    // ------------------------------------------------------------ comparison, two cycles
    logic [15:0] ne, ne_c;
    logic [27:0] ne_n;
    logic [4:0]  ne_cnt;
    logic [3:0]  ne_lo;
    always_comb begin
        for (int i = 0; i < 16; i++) ne_c[i] = o_keep[i] && o_data[8*i +: 8] != pat[8*i +: 8];
        ne_cnt = '0;
        ne_lo  = '0;
        for (int i = 0; i < 16; i++) ne_cnt = ne_cnt + {4'd0, ne[i]};
        for (int i = 15; i >= 0; i--) if (ne[i]) ne_lo = i[3:0];
    end
    always_ff @(posedge clk) ne_n <= out_n[27:0];
    always_ff @(posedge clk)
        if (!rst_n || go) begin
            ne      <= '0;
            bad     <= '0;
            bad_at  <= '1;
            bad_any <= 1'b0;
        end else begin
            ne <= (want_cmp && o_valid && o_ready) ? ne_c : 16'd0;
            if (ne != '0) begin
                bad     <= bad + {27'd0, ne_cnt};
                bad_any <= 1'b1;
                if (!bad_any) bad_at <= {ne_n, ne_lo};
            end
        end

    // ------------------------------------------------------------ CRC of the bytes as they come from the memory port and as they go to it
    logic [3:0] q_end;
    assign q_end = src_q[3:0] + len_q[3:0] - 4'd1;
    always_comb begin
        q_keep = '1;
        if (q_first) q_keep = q_keep & (16'hFFFF << src_q[3:0]);
        if (q_last)  q_keep = q_keep & (16'hFFFF >> (4'd15 - q_end));
    end
    always_ff @(posedge clk)
        if (go)                      q_first <= 1'b1;
        else if (q_valid && q_ready) q_first <= 1'b0;
    xs_crc32 u_crc_rd (.clk, .rst_n, .init(go), .en(q_valid && q_ready), .data(q_data), .keep(q_keep), .crc(crc_rd));
    xs_crc32 u_crc_wr (.clk, .rst_n, .init(go), .en(m_wvalid && m_wready), .data(m_wdata), .keep(m_wstrb), .crc(crc_wr));

    // ------------------------------------------------------------ counters of the last run; n_clk runs always, for measuring the clock
    always_ff @(posedge clk)
        if (!rst_n) begin
            n_rburst <= '0;
            n_rbeat  <= '0;
            n_wburst <= '0;
            n_wbeat  <= '0;
            n_run    <= '0;
            n_clk    <= '0;
        end else begin
            n_clk <= n_clk + 32'd1;
            if (go) begin
                n_rburst <= '0;
                n_rbeat  <= '0;
                n_wburst <= '0;
                n_wbeat  <= '0;
                n_run    <= '0;
            end else begin
                n_rburst <= n_rburst + {31'd0, rd_burst};
                n_rbeat  <= n_rbeat  + {31'd0, m_rvalid && m_rready};
                n_wburst <= n_wburst + {31'd0, wr_burst};
                n_wbeat  <= n_wbeat  + {31'd0, m_wvalid && m_wready};
                n_run    <= n_run    + {31'd0, busy};
            end
        end
endmodule
`default_nettype wire
