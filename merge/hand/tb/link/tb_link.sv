// tb_link: NPU end, die-to-die model and base-die end of one channel, with traffic.
//
// The tests write the requests of every port into files; this bench plays them,
// answers them from a memory on the base-die side and writes everything that
// crosses an interface into binary files with the cycle in which it moved. All
// checking of contents is done afterwards from these files, outside of the bench.
`default_nettype none
module tb_link #(
    parameter int RX_R  = 960,
    parameter int RX_B  = 44,
    parameter int RX_AR = 44,
    parameter int RX_AW = 44,
    parameter int RX_W  = 960,
    parameter int RD_MO = 64,
    parameter int WR_MO = 32,
    parameter int CREDIT_GAP = 0
) (
    input  wire               clk,
    input  wire               rst_n,
    // die-to-die model
    input  wire  [7:0]        cfg_lat,
    input  wire  [31:0]       cfg_err,
    input  wire  [9:0]        cfg_trdy_pm,
    input  wire  [7:0]        cfg_skew,
    input  wire               cfg_late,
    input  wire               cfg_fill,
    input  wire               do_retrain,
    input  wire               do_linkerror,
    input  wire  [3:0]        cfg_lost,
    // traffic
    input  wire  [15:0]       test_no,          // part of the file names
    input  wire               log_open,         // start new logs, best during reset
    input  wire               log_flush,        // hand what is logged to the file system
    input  wire               load,             // read the requests
    input  wire               run,
    input  wire  [3:0][15:0]  n_ar, n_aw,       // requests per port
    input  wire  [15:0]       cfg_max_rd,       // bursts outstanding per port, reads and writes
    input  wire  [15:0]       cfg_max_wr,
    input  wire               cfg_same_id,      // a used ID may be used again at once
    input  wire  [7:0]        cfg_w_lead,       // write bursts whose data may run ahead of the address
    input  wire  [3:0][9:0]   cfg_r_pm, cfg_b_pm,               // cycles per 1000 with ready low, per port:
    input  wire  [3:0][9:0]   cfg_ar_pm, cfg_aw_pm, cfg_w_pm,   // R and B at the NPU, AR, AW and W at the base die
    input  wire  [9:0]        cfg_idle_pm,      // cycles per 1000 without new write or read data
    input  wire  [15:0]       cfg_mlat,         // cycles from a request to its first data
    input  wire  [15:0]       cfg_mjit,         // and up to so many more, at random
    input  wire  [7:0]        cfg_ilv,          // bursts the memory mixes, 1: in order
    input  wire               cfg_meta,         // random response codes and user bits
    // for host_model.sv only
    input  wire               cfg_shuffle,
    input  wire  [9:0]        cfg_holes, cfg_grants, cfg_nops,
    input  wire  [25:0]       cfg_profile,
    input  wire  [2:0]        cfg_wrong,
    // state
    output logic [1:0]        link_ready,       // [0] NPU, [1] base die
    output logic [1:0]        link_down,
    output logic [1:0]        link_error,
    output logic              fdi_active,
    output logic [31:0]       cycle,
    output logic [31:0]       n_r [4],          // beats and responses taken at the NPU
    output logic [31:0]       n_b [4],
    output logic [31:0]       n_flits [2],
    output logic [31:0]       n_replays [2],
    output logic              err_seen,         // link_error on either side, sticky
    // registers of the NPU end [0] and the base-die end [1]
    input  wire  [1:0]        csr_valid,
    output logic [1:0]        csr_ready,
    input  wire               csr_write,
    input  wire  [15:0]       csr_addr,
    input  wire  [31:0]       csr_wdata,
    output logic [1:0][31:0]  csr_rdata
);
    localparam int MAXN = 16384;

    // ----------------------------------------------------------------- the link
    logic [3:0]        h_arv, h_arr, h_rv, h_rr, h_rl, h_awv, h_awr, h_wv, h_wr, h_wl, h_bv, h_br;
    logic [3:0][13:0]  h_ari, h_ri, h_awi, h_bi;
    logic [3:0][35:0]  h_ara, h_awa;
    logic [3:0][7:0]   h_arn, h_awn;
    logic [3:0][8:0]   h_aru, h_ru, h_awu, h_bu;
    logic [3:0][2:0]   h_rs, h_bs;
    logic [3:0][511:0] h_rd, h_wd;
    logic [3:0]        d_arv, d_arr, d_rv, d_rr, d_rl, d_awv, d_awr, d_wv, d_wr, d_wl, d_bv, d_br;
    logic [3:0][13:0]  d_ari, d_ri, d_awi, d_bi;
    logic [3:0][35:0]  d_ara, d_awa;
    logic [3:0][7:0]   d_arn, d_awn;
    logic [3:0][8:0]   d_aru, d_ru, d_awu, d_bu;
    logic [3:0][2:0]   d_rs, d_bs;
    logic [3:0][511:0] d_rd, d_wd;

    logic [1:0]         lpv, lpi, lpsa, lpwk, lpca, lpra, lple, plv, plc, plt, plsr, plib, plcr, plwa, plra;
    logic [1:0][3:0]    lpst, plst;
    logic [1:0][2047:0] lpd, pld;

    // Before the first reset the registers of a finished netlist hold anything. Until then no rule counts, also none of those inside the
    // modules, and everything but the device under test stays in reset (the memory would take a write from its outputs, and keep it)
    logic begun, rst_b;
    initial begin
        begun = 1'b0;
        $assertoff;
    end
    always @(negedge rst_n) begin
        begun = 1'b1;
        $asserton;
    end
    assign rst_b = rst_n && begun;

    hbf_link_host #(.RX_R(RX_R), .RX_B(RX_B), .CREDIT_GAP(CREDIT_GAP)) u_host (
        .clk, .rst_n(rst_b),
        .ar_valid(h_arv), .ar_ready(h_arr), .ar_id(h_ari), .ar_addr(h_ara), .ar_len(h_arn), .ar_user(h_aru),
        .r_valid(h_rv), .r_ready(h_rr), .r_id(h_ri), .r_data(h_rd), .r_resp(h_rs), .r_last(h_rl), .r_user(h_ru),
        .aw_valid(h_awv), .aw_ready(h_awr), .aw_id(h_awi), .aw_addr(h_awa), .aw_len(h_awn), .aw_user(h_awu),
        .w_valid(h_wv), .w_ready(h_wr), .w_data(h_wd), .w_last(h_wl),
        .b_valid(h_bv), .b_ready(h_br), .b_id(h_bi), .b_resp(h_bs), .b_user(h_bu),
        .pl_valid(plv[0]), .pl_data(pld[0]), .pl_flit_cancel(plc[0]), .pl_trdy(plt[0]), .pl_stallreq(plsr[0]),
        .pl_state_sts(plst[0]), .pl_inband_pres(plib[0]), .pl_clk_req(plcr[0]), .pl_wake_ack(plwa[0]), .pl_rx_active_req(plra[0]),
        .lp_valid(lpv[0]), .lp_irdy(lpi[0]), .lp_data(lpd[0]), .lp_stallack(lpsa[0]), .lp_state_req(lpst[0]),
        .lp_wake_req(lpwk[0]), .lp_clk_ack(lpca[0]), .lp_rx_active_sts(lpra[0]), .lp_linkerror(lple[0]),
        .link_ready(link_ready[0]), .link_down(link_down[0]), .link_error(link_error[0]),
        .csr_valid(csr_valid[0]), .csr_ready(csr_ready[0]), .csr_write, .csr_addr, .csr_wdata, .csr_rdata(csr_rdata[0]));

    hbf_link_dev #(.RX_AR(RX_AR), .RX_AW(RX_AW), .RX_W(RX_W), .RD_MO(RD_MO), .WR_MO(WR_MO), .CREDIT_GAP(CREDIT_GAP)) u_dev (
        .clk, .rst_n,
        .ar_valid(d_arv), .ar_ready(d_arr), .ar_id(d_ari), .ar_addr(d_ara), .ar_len(d_arn), .ar_user(d_aru),
        .r_valid(d_rv), .r_ready(d_rr), .r_id(d_ri), .r_data(d_rd), .r_resp(d_rs), .r_last(d_rl), .r_user(d_ru),
        .aw_valid(d_awv), .aw_ready(d_awr), .aw_id(d_awi), .aw_addr(d_awa), .aw_len(d_awn), .aw_user(d_awu),
        .w_valid(d_wv), .w_ready(d_wr), .w_data(d_wd), .w_last(d_wl),
        .b_valid(d_bv), .b_ready(d_br), .b_id(d_bi), .b_resp(d_bs), .b_user(d_bu),
        .pl_valid(plv[1]), .pl_data(pld[1]), .pl_flit_cancel(plc[1]), .pl_trdy(plt[1]), .pl_stallreq(plsr[1]),
        .pl_state_sts(plst[1]), .pl_inband_pres(plib[1]), .pl_clk_req(plcr[1]), .pl_wake_ack(plwa[1]), .pl_rx_active_req(plra[1]),
        .lp_valid(lpv[1]), .lp_irdy(lpi[1]), .lp_data(lpd[1]), .lp_stallack(lpsa[1]), .lp_state_req(lpst[1]),
        .lp_wake_req(lpwk[1]), .lp_clk_ack(lpca[1]), .lp_rx_active_sts(lpra[1]), .lp_linkerror(lple[1]),
        .link_ready(link_ready[1]), .link_down(link_down[1]), .link_error(link_error[1]),
        .csr_valid(csr_valid[1]), .csr_ready(csr_ready[1]), .csr_write, .csr_addr, .csr_wdata, .csr_rdata(csr_rdata[1]));

    d2d_model u_d2d (
        .clk, .rst_n(rst_b), .cfg_lat, .cfg_err, .cfg_trdy_pm, .cfg_skew, .cfg_late, .cfg_fill, .do_retrain, .do_linkerror, .cfg_lost,
        .lp_valid(lpv), .lp_irdy(lpi), .lp_data(lpd), .lp_stallack(lpsa), .lp_state_req(lpst), .lp_wake_req(lpwk),
        .lp_clk_ack(lpca), .lp_rx_active_sts(lpra), .lp_linkerror(lple),
        .pl_valid(plv), .pl_data(pld), .pl_flit_cancel(plc), .pl_trdy(plt), .pl_stallreq(plsr), .pl_state_sts(plst),
        .pl_inband_pres(plib), .pl_clk_req(plcr), .pl_wake_ack(plwa), .pl_rx_active_req(plra),
        .n_flits, .n_replays, .active(fdi_active));

    always_ff @(posedge clk or negedge rst_b)
        if (!rst_b) begin
            cycle    <= '0;
            err_seen <= 1'b0;
        end else begin
            cycle    <= cycle + 1;
            err_seen <= err_seen || (link_error != '0);
        end

    // --------------------------------------------------------------- the log files
    string dir;
    int    f_h [5], f_d [5], f_tx [2], f_rx [2];
    logic  logging;
    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = ".";
        logging = 0;
    end
    string chan [5] = '{"ar", "r", "aw", "w", "b"};
    always @(posedge clk) if (log_open) begin
        for (int i = 0; i < 5; i++) begin
            if (logging) begin $fclose(f_h[i]); $fclose(f_d[i]); end
            f_h[i] = $fopen($sformatf("%s/t%0d_h_%s.bin", dir, test_no, chan[i]), "wb");
            f_d[i] = $fopen($sformatf("%s/t%0d_d_%s.bin", dir, test_no, chan[i]), "wb");
        end
        for (int i = 0; i < 2; i++) begin
            if (logging) begin $fclose(f_tx[i]); $fclose(f_rx[i]); end
            f_tx[i] = $fopen($sformatf("%s/t%0d_tx%0d.bin", dir, test_no, i), "wb");
            f_rx[i] = $fopen($sformatf("%s/t%0d_rx%0d.bin", dir, test_no, i), "wb");
        end
        logging = 1;
    end else if (logging) begin
        for (int s = 0; s < 2; s++) begin
            if (lpv[s] && lpi[s] && plt[s]) $fwrite(f_tx[s], "%u", {lpd[s], cycle});
            // flits that d2d_model has put into idle cycles do not count
            if (plv[s] && pld[s][31:0] != 32'd1 || plc[s]) $fwrite(f_rx[s], "%u", {30'd0, plc[s], plv[s], cycle});
        end
        for (int p = 0; p < 4; p++) begin
            if (h_arv[p] && h_arr[p]) $fwrite(f_h[0], "%u", {15'd0, h_aru[p], h_arn[p], 28'd0, h_ara[p], 10'd0, 8'(p), h_ari[p], cycle});
            if (h_awv[p] && h_awr[p]) $fwrite(f_h[2], "%u", {15'd0, h_awu[p], h_awn[p], 28'd0, h_awa[p], 10'd0, 8'(p), h_awi[p], cycle});
            if (d_arv[p] && d_arr[p]) $fwrite(f_d[0], "%u", {15'd0, d_aru[p], d_arn[p], 28'd0, d_ara[p], 10'd0, 8'(p), d_ari[p], cycle});
            if (d_awv[p] && d_awr[p]) $fwrite(f_d[2], "%u", {15'd0, d_awu[p], d_awn[p], 28'd0, d_awa[p], 10'd0, 8'(p), d_awi[p], cycle});
            if (h_rv[p] && h_rr[p])   $fwrite(f_h[1], "%u", {h_rd[p], h_rl[p], h_rs[p], h_ru[p], 5'(p), h_ri[p], cycle});
            if (d_rv[p] && d_rr[p])   $fwrite(f_d[1], "%u", {d_rd[p], d_rl[p], d_rs[p], d_ru[p], 5'(p), d_ri[p], cycle});
            if (h_wv[p] && h_wr[p])   $fwrite(f_h[3], "%u", {h_wd[p], h_wl[p], 12'd0, 5'(p), 14'd0, cycle});
            if (d_wv[p] && d_wr[p])   $fwrite(f_d[3], "%u", {d_wd[p], d_wl[p], 12'd0, 5'(p), 14'd0, cycle});
            if (h_bv[p] && h_br[p])   $fwrite(f_h[4], "%u", {1'b0, h_bs[p], h_bu[p], 5'(p), h_bi[p], cycle});
            if (d_bv[p] && d_br[p])   $fwrite(f_d[4], "%u", {1'b0, d_bs[p], d_bu[p], 5'(p), d_bi[p], cycle});
        end
        if (log_flush) begin
            for (int i = 0; i < 5; i++) begin $fflush(f_h[i]); $fflush(f_d[i]); end
            for (int i = 0; i < 2; i++) begin $fflush(f_tx[i]); $fflush(f_rx[i]); end
        end
    end
    final if (logging) begin
        for (int i = 0; i < 5; i++) begin $fclose(f_h[i]); $fclose(f_d[i]); end
        for (int i = 0; i < 2; i++) begin $fclose(f_tx[i]); $fclose(f_rx[i]); end
    end

    // ------------------------------------------------------------------- contents
    function automatic logic [511:0] content(input logic [29:0] line, input logic [31:0] salt);
        logic [31:0] x;
        for (int j = 0; j < 16; j++) begin
            x = ({2'd0, line} ^ salt) * 32'h9E37_79B1 + 32'(j) * 32'h85EB_CA77;
            x ^= x >> 15; x *= 32'h2C1B_3C6D; x ^= x >> 12;
            content[j*32 +: 32] = x;
        end
    endfunction
    localparam logic [31:0] SALT_W = 32'h5A5A_1234;     // what the NPU writes differs from what was there
    logic [511:0] store [logic [29:0]];

    // ------------------------------------------------------------- NPU: the sources
    for (genvar p = 0; p < 4; p++) begin : host
        logic [95:0] arm [MAXN];                // {gap, id, addr, len, user}
        logic [95:0] awm [MAXN];
        int          ai, bi, wi, wbeat, agap, bgap, nrd, nwr;
        int          rcnt [16384];
        int          wcnt [16384];
        logic [95:0] c;
        always_ff @(posedge clk or negedge rst_b)
            if (!rst_b) begin
                h_arv[p] <= 0; h_awv[p] <= 0; h_wv[p] <= 0; h_rr[p] <= 0; h_br[p] <= 0;
                ai = 0; bi = 0; wi = 0; wbeat = 0; agap = 0; bgap = 0; nrd = 0; nwr = 0;
                n_r[p] <= 0; n_b[p] <= 0;
                for (int i = 0; i < 16384; i++) begin rcnt[i] = 0; wcnt[i] = 0; end
            end else if (load) begin
                if (n_ar[p] != 0) $readmemh($sformatf("%s/t%0d_ar%0d.hex", dir, test_no, p), arm, 0, int'(n_ar[p]) - 1);
                if (n_aw[p] != 0) $readmemh($sformatf("%s/t%0d_aw%0d.hex", dir, test_no, p), awm, 0, int'(n_aw[p]) - 1);
                ai = 0; bi = 0; wi = 0; wbeat = 0; agap = 0; bgap = 0;
                n_r[p] <= 0; n_b[p] <= 0;
            end else begin
                // what came back
                if (h_rv[p] && h_rr[p]) begin
                    n_r[p] <= n_r[p] + 1;
                    if (h_rl[p]) begin rcnt[h_ri[p]]--; nrd--; end
                end
                if (h_bv[p] && h_br[p]) begin
                    n_b[p] <= n_b[p] + 1;
                    wcnt[h_bi[p]]--; nwr--;
                end
                h_rr[p] <= $urandom_range(999) >= 32'(cfg_r_pm[p]);
                h_br[p] <= $urandom_range(999) >= 32'(cfg_b_pm[p]);
                // read requests
                agap++; bgap++;
                if (h_arr[p]) h_arv[p] <= 1'b0;
                if (run && ai < int'(n_ar[p]) && (h_arr[p] || !h_arv[p])) begin
                    c = arm[ai];
                    if (agap > int'(c[82:67]) && nrd < int'(cfg_max_rd) && (cfg_same_id || rcnt[c[66:53]] == 0)) begin
                        h_arv[p] <= 1'b1;
                        {h_ari[p], h_ara[p], h_arn[p], h_aru[p]} <= c[66:0];
                        rcnt[c[66:53]]++; nrd++; ai++; agap = 0;
                    end
                end
                // write requests
                if (h_awr[p]) h_awv[p] <= 1'b0;
                if (run && bi < int'(n_aw[p]) && (h_awr[p] || !h_awv[p])) begin
                    c = awm[bi];
                    if (bgap > int'(c[82:67]) && nwr < int'(cfg_max_wr) && (cfg_same_id || wcnt[c[66:53]] == 0)) begin
                        h_awv[p] <= 1'b1;
                        {h_awi[p], h_awa[p], h_awn[p], h_awu[p]} <= c[66:0];
                        wcnt[c[66:53]]++; nwr++; bi++; bgap = 0;
                    end
                end
                // write data, in the order of the requests
                if (h_wr[p]) h_wv[p] <= 1'b0;
                if (run && wi < int'(n_aw[p]) && wi < bi + int'(cfg_w_lead) && (h_wr[p] || !h_wv[p])
                        && $urandom_range(999) >= 32'(cfg_idle_pm)) begin
                    c = awm[wi];
                    h_wv[p] <= 1'b1;
                    h_wd[p] <= content(c[52:23] + 30'(wbeat), SALT_W);
                    h_wl[p] <= wbeat == int'(c[16:9]);
                    if (wbeat == int'(c[16:9])) begin wbeat = 0; wi++; end else wbeat++;
                end
            end
    end

    // ------------------------------------------------------------ base die: a memory
    function automatic logic [31:0] mix(input logic [35:0] a, input logic [13:0] id, input int beat);
        mix = a[31:0] * 32'h9E37_79B1 ^ {18'd0, id} * 32'h85EB_CA77 ^ 32'(beat) * 32'h2C1B_3C6D;
        mix ^= mix >> 13; mix *= 32'hC2B2_AE35; mix ^= mix >> 16;
    endfunction

    typedef struct {logic [13:0] id; logic [35:0] addr; int len; int t; int beat;} job_t;
    for (genvar p = 0; p < 4; p++) begin : dev
        job_t rq [$], wq [$], bq [$];
        int   now, pick, wb;
        int   wd_n;                             // finished write bursts whose request is still to come
        logic [511:0] wbuf [$];                 // write data waiting for its request
        logic         wend [$];
        always_ff @(posedge clk or negedge rst_b)
            if (!rst_b) begin
                now = 0; wb = 0; wd_n = 0;
                rq.delete(); wq.delete(); bq.delete(); wbuf.delete(); wend.delete();
                d_arr[p] <= 0; d_awr[p] <= 0; d_wr[p] <= 0; d_rv[p] <= 0; d_bv[p] <= 0;
            end else begin
                automatic job_t j;
                now++;
                if (d_arv[p] && d_arr[p])
                    rq.push_back('{d_ari[p], d_ara[p], int'(d_arn[p]), now + int'(cfg_mlat) + int'($urandom_range(32'(cfg_mjit))), 0});
                if (d_awv[p] && d_awr[p])
                    wq.push_back('{d_awi[p], d_awa[p], int'(d_awn[p]), 0, 0});
                if (d_wv[p] && d_wr[p]) begin
                    wbuf.push_back(d_wd[p]);
                    wend.push_back(d_wl[p]);
                end
                while (wbuf.size() != 0 && wq.size() != 0) begin
                    automatic logic [511:0] w = wbuf.pop_front();
                    automatic logic         l = wend.pop_front();
                    store[wq[0].addr[35:6] + 30'(wq[0].beat)] = w;
                    wq[0].beat++;
                    if (l) begin
                        j   = wq.pop_front();
                        j.t = now + int'(cfg_mlat) + int'($urandom_range(32'(cfg_mjit)));
                        bq.push_back(j);
                    end
                end
                d_arr[p] <= $urandom_range(999) >= 32'(cfg_ar_pm[p]);
                d_awr[p] <= $urandom_range(999) >= 32'(cfg_aw_pm[p]);
                d_wr[p]  <= $urandom_range(999) >= 32'(cfg_w_pm[p]);
                // read data: any of the first cfg_ilv bursts, but never past an older one with the same ID
                if (d_rr[p] || !d_rv[p]) begin
                    d_rv[p] <= 1'b0;
                    pick = choose_r();
                    if (pick >= 0 && $urandom_range(999) >= 32'(cfg_idle_pm)) begin
                        automatic logic [31:0] m = mix(rq[pick].addr, rq[pick].id, rq[pick].beat);
                        automatic logic [29:0] line = rq[pick].addr[35:6] + 30'(rq[pick].beat);
                        d_rv[p] <= 1'b1;
                        d_ri[p] <= rq[pick].id;
                        d_rd[p] <= store.exists(line) ? store[line] : content(line, 0);
                        d_rs[p] <= cfg_meta ? m[2:0] : 3'd0;
                        d_ru[p] <= cfg_meta ? m[11:3] : 9'd0;
                        d_rl[p] <= rq[pick].beat == rq[pick].len;
                        rq[pick].beat++;
                        if (rq[pick].beat > rq[pick].len) rq.delete(pick);
                    end
                end
                // write responses, the same way
                if (d_br[p] || !d_bv[p]) begin
                    d_bv[p] <= 1'b0;
                    pick = choose_b();
                    if (pick >= 0) begin
                        automatic logic [31:0] m = mix(bq[pick].addr, bq[pick].id, 1000);
                        d_bv[p] <= 1'b1;
                        d_bi[p] <= bq[pick].id;
                        d_bs[p] <= cfg_meta ? m[2:0] : 3'd0;
                        d_bu[p] <= cfg_meta ? m[11:3] : 9'd0;
                        bq.delete(pick);
                    end
                end
            end
        function automatic int choose_r();
            automatic int n = rq.size() < int'(cfg_ilv) ? rq.size() : int'(cfg_ilv);
            automatic int k = n > 1 ? int'($urandom_range(32'(n - 1))) : 0;
            for (int i = 0; i < n; i++) begin
                automatic int  e  = (k + i) % n;
                automatic logic ok = rq[e].t <= now;
                for (int o = 0; o < e; o++) if (rq[o].id == rq[e].id) ok = 0;
                if (ok) return e;
            end
            return -1;
        endfunction
        function automatic int choose_b();
            automatic int n = bq.size() < int'(cfg_ilv) ? bq.size() : int'(cfg_ilv);
            automatic int k = n > 1 ? int'($urandom_range(32'(n - 1))) : 0;
            for (int i = 0; i < n; i++) begin
                automatic int  e  = (k + i) % n;
                automatic logic ok = bq[e].t <= now;
                for (int o = 0; o < e; o++) if (bq[o].id == bq[e].id) ok = 0;
                if (ok) return e;
            end
            return -1;
        endfunction
    end


    // --------------------------------------------- no request leaves the base die before it knows whom it talks to
    logic seen_ready;
    always_ff @(posedge clk or negedge rst_b)
        if (!rst_b) seen_ready <= 1'b0;
        else        seen_ready <= seen_ready || link_ready[1];
    a_shut: assert property (@(posedge clk) disable iff (!rst_n) |{d_arv, d_awv} |-> seen_ready || link_ready[1]);

    // --------------------------------------------- a lost link is reported at once, whatever software has written
    for (genvar s = 0; s < 2; s++) begin : lost
        a_down: assert property (@(posedge clk) disable iff (!rst_n) $past(plst[s] == 4'hA, 4) |-> link_down[s]);
        a_shut: assert property (@(posedge clk) disable iff (!rst_n) link_down[s] |-> !link_ready[s]);
    end

    // --------------------------------------------- handshake rules on every channel
    for (genvar p = 0; p < 4; p++) begin : rule
        hs_rule #(.W(67))  r0 (.clk, .rst_n, .valid(h_arv[p]), .ready(h_arr[p]), .data({h_ari[p], h_ara[p], h_arn[p], h_aru[p]}));
        hs_rule #(.W(539)) r1 (.clk, .rst_n, .valid(h_rv[p]),  .ready(h_rr[p]),  .data({h_ri[p], h_rd[p], h_rs[p], h_rl[p], h_ru[p]}));
        hs_rule #(.W(67))  r2 (.clk, .rst_n, .valid(h_awv[p]), .ready(h_awr[p]), .data({h_awi[p], h_awa[p], h_awn[p], h_awu[p]}));
        hs_rule #(.W(513)) r3 (.clk, .rst_n, .valid(h_wv[p]),  .ready(h_wr[p]),  .data({h_wd[p], h_wl[p]}));
        hs_rule #(.W(26))  r4 (.clk, .rst_n, .valid(h_bv[p]),  .ready(h_br[p]),  .data({h_bi[p], h_bs[p], h_bu[p]}));
        hs_rule #(.W(67))  r5 (.clk, .rst_n, .valid(d_arv[p]), .ready(d_arr[p]), .data({d_ari[p], d_ara[p], d_arn[p], d_aru[p]}));
        hs_rule #(.W(539)) r6 (.clk, .rst_n, .valid(d_rv[p]),  .ready(d_rr[p]),  .data({d_ri[p], d_rd[p], d_rs[p], d_rl[p], d_ru[p]}));
        hs_rule #(.W(67))  r7 (.clk, .rst_n, .valid(d_awv[p]), .ready(d_awr[p]), .data({d_awi[p], d_awa[p], d_awn[p], d_awu[p]}));
        hs_rule #(.W(513)) r8 (.clk, .rst_n, .valid(d_wv[p]),  .ready(d_wr[p]),  .data({d_wd[p], d_wl[p]}));
        hs_rule #(.W(26))  r9 (.clk, .rst_n, .valid(d_bv[p]),  .ready(d_br[p]),  .data({d_bi[p], d_bs[p], d_bu[p]}));
    end
endmodule

// a word on offer stays until it is taken
module hs_rule #(parameter int W = 8) (
    input wire clk, input wire rst_n, input wire valid, input wire ready, input wire [W-1:0] data
);
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) valid && !ready |=> valid && $stable(data));
endmodule
`default_nettype wire
