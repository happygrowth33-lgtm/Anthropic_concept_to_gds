// npu_end: the NPU side of one channel for the tests: adapter, FDI keeper, AXI-over-UCIe host, sideband registers, and a
// traffic generator that checks every answer.
//
// Traffic: random bursts on the four ports inside 2**AREA_LG units of 4 KiB. What a line holds is known: the
// pattern of channel_light until it has been written, then pattern xor version. After a loss of the link the
// answers of the old session must not appear any more (IDs have a random part), and lines whose writes were under way
// are not checked until they have been written again.
// For the real flash channel (tr_units = 3): whole pages, written in the order in which a flash takes them, and reads of
// pages that stand. Port p has the pages whose number ends in p, so each plane belongs to one port.
// A single command, ADMIN or flash, can be put in between by the test (dc_*).
`default_nettype none
module npu_end #(
    parameter int SB_REPEAT = 4_000,
    parameter int SB_HOLD   = 16_000,
    parameter int SB_LIMIT  = 32_000,
    parameter int REG_LIMIT = 60_000,                   // hbf_sbreg_host
    parameter int AREA_LG   = 8,
    parameter int ROW_LG    = 8                         // 2**ROW_LG pages: one block of every plane, for tr_units = 3
) (
`ifdef CONNECTED
    input  connected_pkg::req_t [3:0] req,
    output wire [3:0] take,
    output connected_pkg::rsp_t [3:0] rsp,
    input  wire [3:0] accept,
`ifdef DISTRIBUTED
    input  wire [3:0] wr_req, wr_v,
    input  wire [3:0][66:0] wr_addr,
    input  wire [3:0][511:0] wr_payload,
    output wire [3:0] wr_take, wr_rdy, wr_done,
    output wire [3:0][25:0] wr_rsp,
`endif
`endif
    input  wire                 clk,
    input  wire  [15:0]         chan,
    // resets of this side, from the test at any time
    input  wire                 sb_rst_n,
    input  wire                 adp_rst_n,
    input  wire                 link_rst_n,
    input  wire                 adp_on,
    output logic                link_ready, link_down, link_error,
    output logic [3:0]          fdi_state,
    output logic [2:0]          err_cause,
    output logic [6:0][31:0]    n_link,                 // counters of the adapter in the order of the registers 0x304 to 0x31C

    // traffic
    input  wire                 tr_on,
    input  wire  [9:0]          tr_wr_pm,               // share of writes, in 1/1000
    input  wire  [7:0]          tr_mo,                  // commands under way per port, up to 126
    input  wire  [6:0]          tr_len,                 // longest burst; 64: whole pages only
    input  wire  [9:0]          tr_gap_pm,              // cycles per 1000 without a new command
    input  wire  [9:0]          tr_stall_pm,            // and without r_ready, b_ready
    input  wire  [1:0]          tr_units,               // 1, 2: 64 single writes to each of so many units at a time, per port
                                                        // 3: pages in order, see above; with tr_mo = 0: the flash is blank again
    input  wire  [3:0]          tr_ports,               // ports with traffic; 0: all
    output logic [31:0]         n_rd, n_wr,             // commands answered with success
    output logic [31:0]         n_refused,              // answered with another status
    output logic [31:0]         n_beats,
    output logic [31:0]         n_lost,                 // under way when the link went down
    output logic [31:0]         n_open,                 // under way now
    output logic [2:0][31:0]    n_sent,                 // given to the link: write requests, read requests, beats of write data
    output logic [31:0]         gap_max,                // longest time without any answer while traffic is on, cycles
    input  wire                 gap_clr,

    // single commands of the test
    input  wire                 dc_go,                  // changes: send
    input  wire  [1:0]          dc_port,
    input  wire                 dc_we,
    input  wire  [35:0]         dc_addr,
    input  wire  [8:0]          dc_user,
    input  wire  [63:0]         dc_wdata,
    output logic [15:0]         dr_n,                   // answers so far
    output logic [15:0]         dr_lost,                // lost with the link
    output logic [3:0]          dr_status,
    output logic [255:0]        dr_data,

    // register accesses over the sideband
    input  wire                 sr_go,                  // changes: send
    input  wire                 sr_we, sr_mmio, sr_wide,
    input  wire  [19:0]         sr_addr,
    input  wire  [63:0]         sr_wdata,
    output logic [15:0]         sp_n,
    output logic [2:0]          sp_status,
    output logic [63:0]         sp_data,
    output logic                irq,
    output logic [31:0]         n_irq,                  // reports

    // RDI
    output logic                r_lp_valid, r_lp_irdy,
    output logic [2047:0]       r_lp_data,
    input  wire                 r_pl_trdy, r_pl_valid,
    input  wire  [2047:0]       r_pl_data,
    input  wire                 r_pl_error,
    output logic [3:0]          r_lp_state_req,
    input  wire  [3:0]          r_pl_state_sts,
    input  wire                 r_pl_stallreq,
    output logic                r_lp_stallack,
    input  wire                 r_pl_inband_pres, r_pl_clk_req,
    output logic                r_lp_clk_ack, r_lp_wake_req,
    input  wire                 r_pl_wake_ack,
    output logic                r_lp_linkerror,
    input  wire                 r_pl_trainerror,
    output logic [31:0]         r_lp_cfg,
    output logic                r_lp_cfg_vld,
    input  wire                 r_pl_cfg_crd,
    input  wire  [31:0]         r_pl_cfg,
    input  wire                 r_pl_cfg_vld,
    output logic                r_lp_cfg_crd
);
    logic rst_sb_n, rst_adp_n, rst_link_n, on;
    initial {rst_sb_n, rst_adp_n, rst_link_n, on} = '0;
    always @(posedge clk) begin
        rst_sb_n   <= sb_rst_n;
        rst_adp_n  <= adp_rst_n && sb_rst_n;
        rst_link_n <= link_rst_n && sb_rst_n;
        on         <= adp_on;
    end

    // ------------------------------------------------------------ adapter, keeper, link
    logic [3:0]    f_state, p_state, l_state_req;
    logic          f_inband, f_clk_req, f_wake_ack, f_rx_req, f_stallreq, f_trdy, f_valid, f_cancel;
    logic          p_inband, p_clk_req, p_wake_ack, p_rx_req, p_stallreq, p_trdy, p_valid, p_cancel;
    logic          l_valid, l_irdy, l_stallack, l_clk_ack, l_wake_req, l_rx_sts, l_linkerror;
    logic [2047:0] f_data, l_data;
    logic [31:0]   a_lp_cfg, a_pl_cfg;
    logic          a_lp_cfg_vld, a_pl_cfg_crd, a_pl_cfg_vld, a_lp_cfg_crd;
    assign fdi_state = f_state;
    ucie_adapter_wrap #(.SB_REPEAT(SB_REPEAT), .SB_HOLD(SB_HOLD), .SB_LIMIT(SB_LIMIT), .CNT_W(32)) u_adapter (
        .clk, .rst_n(rst_adp_n),
        .lp_valid(l_valid), .lp_irdy(l_irdy), .lp_data(l_data), .pl_trdy(f_trdy), .pl_valid(f_valid), .pl_data(f_data),
        .pl_flit_cancel(f_cancel), .lp_state_req(l_state_req), .pl_state_sts(f_state), .pl_stallreq(f_stallreq),
        .lp_stallack(l_stallack), .pl_inband_pres(f_inband), .pl_clk_req(f_clk_req), .lp_clk_ack(l_clk_ack),
        .lp_wake_req(l_wake_req), .pl_wake_ack(f_wake_ack), .pl_rx_active_req(f_rx_req), .lp_rx_active_sts(l_rx_sts),
        .lp_linkerror(l_linkerror),
        .r_lp_valid, .r_lp_irdy, .r_lp_data, .r_pl_trdy, .r_pl_valid, .r_pl_data, .r_pl_error,
        .r_lp_state_req, .r_pl_state_sts, .r_pl_stallreq, .r_lp_stallack, .r_pl_inband_pres, .r_pl_clk_req,
        .r_lp_clk_ack, .r_lp_wake_req, .r_pl_wake_ack, .r_lp_linkerror, .r_pl_trainerror,
        .r_lp_cfg(a_lp_cfg), .r_lp_cfg_vld(a_lp_cfg_vld), .r_pl_cfg_crd(a_pl_cfg_crd),
        .r_pl_cfg(a_pl_cfg), .r_pl_cfg_vld(a_pl_cfg_vld), .r_lp_cfg_crd(a_lp_cfg_crd),
        .err_cause, .num_mode(), .n_tx_flits(n_link[5]), .n_rx_flits(n_link[6]), .n_replays(n_link[2]), .n_repeated(), .n_nops(),
        .n_crc_err(n_link[0]), .n_seq_err(n_link[1]), .n_idle(), .n_retrains(n_link[3]), .n_sb_err(n_link[4]));
    hbf_base_die_fdi u_fdi (.clk, .rst_n(rst_link_n), .adp_on(on),
        .a_pl_state_sts(f_state), .a_pl_inband_pres(f_inband), .a_pl_clk_req(f_clk_req), .a_pl_wake_ack(f_wake_ack),
        .a_pl_rx_active_req(f_rx_req), .a_pl_stallreq(f_stallreq), .a_pl_trdy(f_trdy), .a_pl_valid(f_valid), .a_pl_flit_cancel(f_cancel),
        .pl_state_sts(p_state), .pl_inband_pres(p_inband), .pl_clk_req(p_clk_req), .pl_wake_ack(p_wake_ack),
        .pl_rx_active_req(p_rx_req), .pl_stallreq(p_stallreq), .pl_trdy(p_trdy), .pl_valid(p_valid), .pl_flit_cancel(p_cancel),
        .lp_stallack(l_stallack), .lp_wake_req(l_wake_req), .lp_clk_ack(l_clk_ack), .lp_rx_active_sts(l_rx_sts));

    logic [3:0]        ar_valid, ar_ready, r_valid, r_ready, r_last, aw_valid, aw_ready, w_valid, w_ready, w_last, b_valid, b_ready;
    logic [3:0][13:0]  ar_id, r_id, aw_id, b_id;
    logic [3:0][35:0]  ar_addr, aw_addr;
    logic [3:0][7:0]   ar_len, aw_len;
    logic [3:0][8:0]   ar_user, r_user, aw_user, b_user;
    logic [3:0][2:0]   r_resp, b_resp;
    logic [3:0][511:0] r_data, w_data;
    hbf_link_host u_link (.clk, .rst_n(rst_link_n),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_resp, .r_last, .r_user,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data, .w_last,
        .b_valid, .b_ready, .b_id, .b_resp, .b_user,
        .pl_valid(p_valid), .pl_data(f_data), .pl_flit_cancel(p_cancel), .pl_trdy(p_trdy), .pl_stallreq(p_stallreq),
        .pl_state_sts(p_state), .pl_inband_pres(p_inband), .pl_clk_req(p_clk_req), .pl_wake_ack(p_wake_ack),
        .pl_rx_active_req(p_rx_req), .lp_valid(l_valid), .lp_irdy(l_irdy), .lp_data(l_data), .lp_stallack(l_stallack),
        .lp_state_req(l_state_req), .lp_wake_req(l_wake_req), .lp_clk_ack(l_clk_ack), .lp_rx_active_sts(l_rx_sts),
        .lp_linkerror(l_linkerror), .link_ready, .link_down, .link_error,
        .csr_valid(1'b0), .csr_ready(), .csr_write(1'b0), .csr_addr('0), .csr_wdata('0), .csr_rdata());
    // what the link layer sees of the adapter through the keeper has to follow the rules of the FDI
    fdi_rules u_rules (.clk, .rst_n(rst_link_n), .lp_valid(l_valid), .lp_irdy(l_irdy), .lp_data(l_data), .pl_trdy(p_trdy), .pl_valid(p_valid),
        .pl_flit_cancel(p_cancel), .lp_state_req(l_state_req), .pl_state_sts(p_state), .pl_stallreq(p_stallreq), .lp_stallack(l_stallack),
        .pl_rx_active_req(p_rx_req), .lp_rx_active_sts(l_rx_sts));

    // ------------------------------------------------------------ registers over the sideband
    logic q_ready, p_valid_s, irq_seen, sr_q, sr_wait;
    logic q_we, q_mmio, q_wide;                         // copied when the request comes: all channels share the inputs
    logic [19:0] q_addr;
    logic [63:0] q_wdata;
    logic [2:0]  p_status;
    logic [63:0] p_rdata;
    hbf_sbreg_host #(.LIMIT(REG_LIMIT)) u_reg (.clk, .rst_n(rst_sb_n), .adp_on(on),
        .a_lp_cfg, .a_lp_cfg_vld, .a_pl_cfg_crd, .a_pl_cfg, .a_pl_cfg_vld, .a_lp_cfg_crd,
        .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd,
        .q_valid(sr_wait), .q_ready, .q_we, .q_mmio, .q_wide, .q_addr, .q_wdata,
        .p_valid(p_valid_s), .p_status, .p_rdata, .irq, .irq_seen);
    initial begin sr_q = 1'b0; sr_wait = 1'b0; sp_n = '0; n_irq = '0; end
    always @(posedge clk) begin
        sr_q <= sr_go;
        if (sr_go != sr_q) begin
            sr_wait <= 1'b1;
            {q_we, q_mmio, q_wide, q_addr, q_wdata} <= {sr_we, sr_mmio, sr_wide, sr_addr, sr_wdata};
        end
        else if (q_ready && rst_sb_n) sr_wait <= 1'b0;
        if (p_valid_s) begin
            sp_n <= sp_n + 1'b1; sp_status <= p_status; sp_data <= p_rdata;
        end
        if (irq_seen) n_irq <= n_irq + 1'b1;
    end

    // ------------------------------------------------------------ traffic
`ifdef CONNECTED
    // Keep the actual AXI host and sideband, replacing only the traffic source.
    for (genvar p = 0; p < 4; p++) begin
        assign {ar_valid[p], ar_id[p], ar_addr[p], ar_len[p], ar_user[p]} = req[p];
        assign rsp[p] = {r_valid[p], r_id[p], r_data[p], r_user[p], r_resp[p], r_last[p]};
    end
    assign take = ar_ready;
    assign r_ready = accept;
`ifdef DISTRIBUTED
    assign {aw_valid, w_valid, w_data} = {wr_req, wr_v, wr_payload};
    assign {wr_take, wr_rdy, wr_done} = {aw_ready, w_ready, b_valid};
    for (genvar p = 0; p < 4; p++) begin : writes
        logic [5:0] beat;
        assign {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]} = wr_addr[p];
        assign w_last[p] = &beat;
        assign wr_rsp[p] = {b_id[p], b_resp[p], b_user[p]};
        always_ff @(posedge clk or negedge rst_link_n)
            if (!rst_link_n) beat <= '0;
            else if (w_valid[p] && w_ready[p]) beat <= beat + 1'b1;
    end
`else
    assign {aw_valid, aw_id, aw_addr, aw_len, aw_user, w_valid, w_data, w_last} = '0;
`endif
    assign b_ready = '1;
    assign {dr_n, dr_lost, dr_status, dr_data, n_rd, n_wr, n_refused, n_beats, n_lost, n_open, n_sent, gap_max} = '0;
`else
    localparam int SLOTS = 128, DIRECT = SLOTS - 1;     // the last one is for the test
    localparam int UNITS = 1 << AREA_LG;
    typedef struct {logic v; logic we; logic [6:0] rnd; logic [29:0] line; int len; int left; logic [31:0] ver;} rec_t;
    typedef struct {logic last; logic [511:0] d;} beat_t;
    rec_t        tab [4][SLOTS];
    int          free [4][$];
    beat_t       wq [4][$];
    int          open_n [4];
    int          rd_n [UNITS], wr_n [UNITS];            // commands under way per unit of 4 KiB
    logic [31:0] ver [logic [29:0]];                    // what stands in a line that was written
    logic        unk [logic [29:0]];                    // nobody knows
    int          un_unit [4][2], un_beat [4];
    logic        un_act [4];
    int          seq [4];                               // tr_units = 3: next page of a port, in steps of 4
    logic        hole;                                  // a page was refused, so its block takes no further one
    logic        dc_q, dc_wait, up_q, c_we;
    logic [1:0]  c_port;
    logic [35:0] c_addr;
    logic [8:0]  c_user;
    logic [63:0] c_wdata;
    int          gap;
    int          c_rd, c_wr, c_refused, c_beats, c_lost, c_dr, c_dr_lost;       // several ports may count in one cycle

`ifdef HBF_PACKAGE
    // Ordered transfers of an exact number of 4 KiB pages per channel.
    // Load only when the link is up and the channel strap has settled.
    string       image_dir;
    int          pages, capture, rd_seq[4];
    logic [511:0] image[0:64*UNITS-1];
    initial begin
        if (!$value$plusargs("package_dir=%s", image_dir) ||
            !$value$plusargs("package_pages=%d", pages) || pages < 1 || pages > UNITS)
            $fatal(1, "invalid package_dir or package_pages");
        capture = 0;
        for (int p = 0; p < 4; p++) rd_seq[p] = p;
    end
    final if (capture != 0) $fclose(capture);
`endif

    function automatic logic [511:0] pattern(input logic [29:0] a, input logic [31:0] v);
`ifdef HBF_PACKAGE
        if (a >= 30'(pages*64)) $fatal(1, "package line out of bounds");
        return image[a[AREA_LG+5:0]];
`else
        for (int j = 0; j < 16; j++) pattern[j*32 +: 32] = {2'b0, a} ^ (32'(j) * 32'h9E37_79B9) ^ {chan, 16'h0} ^ v;
`endif
    endfunction
    function automatic logic often(input logic [9:0] pm);
        return pm != 0 && $urandom_range(999) < 32'(pm);
    endfunction
    task automatic next_block();
        automatic int far = 0;
        for (int p = 0; p < 4; p++) if (seq[p] > far) far = seq[p];
        for (int p = 0; p < 4; p++) seq[p] = (((far - 4) >> ROW_LG) + 1) << ROW_LG | p;
    endtask
    task automatic forget();
        automatic logic torn = 1'b0;
        for (int p = 0; p < 4; p++) begin
            free[p].delete(); wq[p].delete(); un_act[p] = 1'b0;
            for (int s = 0; s < SLOTS; s++) begin
                if (tab[p][s].v) begin
                    torn |= tab[p][s].we && s != DIRECT;
                    if (s == DIRECT) c_dr_lost++; else c_lost++;
                    if (tab[p][s].we) for (int i = 0; i < tab[p][s].len; i++) unk[tab[p][s].line + 30'(i)] = 1'b1;
                end
                tab[p][s].v = 1'b0;
                if (s != DIRECT) free[p].push_back(s);
            end
            open_n[p] = 0;
        end
        if (torn && tr_units == 2'd3) next_block();     // nobody knows how far the block has got whose pages were under way
        hole = 1'b0;
        for (int u = 0; u < UNITS; u++) begin rd_n[u] = 0; wr_n[u] = 0; end
    endtask
    initial begin
        dc_q = 1'b0; dc_wait = 1'b0; up_q = 1'b0; hole = 1'b0; c_rd = 0; c_wr = 0; c_refused = 0; c_beats = 0; c_lost = 0; c_dr = 0; c_dr_lost = 0;
        gap = 0; gap_max = '0; n_open = '0; n_sent = '0; {ar_valid, aw_valid, w_valid, r_ready, b_ready} = '0;
        for (int p = 0; p < 4; p++) for (int s = 0; s < SLOTS; s++) tab[p][s].v = 1'b0;
        for (int p = 0; p < 4; p++) begin open_n[p] = 0; un_act[p] = 1'b0; seq[p] = p; end
        for (int u = 0; u < UNITS; u++) begin rd_n[u] = 0; wr_n[u] = 0; end
    end

    task automatic start(input int p, input logic we, input logic [29:0] line, input int len);
        automatic int   s = free[p].pop_front();
        automatic rec_t r = '{1'b1, we, 7'($urandom()), line, len, len, $urandom() | 32'd1};
        automatic int   u = int'(line[6 +: AREA_LG]);
        tab[p][s] = r;
        open_n[p]++;
        if (we) begin
            wr_n[u]++;
            aw_valid[p] <= 1'b1; aw_id[p] <= {7'(s), r.rnd}; aw_addr[p] <= {line, 6'd0}; aw_len[p] <= 8'(len - 1); aw_user[p] <= '0;
            for (int i = 0; i < len; i++) wq[p].push_back('{i == len - 1, pattern(line + 30'(i), r.ver)});
        end else begin
            rd_n[u]++;
            ar_valid[p] <= 1'b1; ar_id[p] <= {7'(s), r.rnd}; ar_addr[p] <= {line, 6'd0}; ar_len[p] <= 8'(len - 1); ar_user[p] <= '0;
        end
    endtask
    task automatic finish(input int p, input int s);
        automatic int u = int'(tab[p][s].line[6 +: AREA_LG]);
        tab[p][s].v = 1'b0;
        if (s == DIRECT) c_dr++;
        else begin
            free[p].push_back(s);
            open_n[p]--;
            if (tab[p][s].we) wr_n[u]--; else rd_n[u]--;
        end
    endtask

    always @(posedge clk) begin
        automatic logic up = rst_link_n && link_ready && !link_down;
        automatic logic answer = 1'b0;
        automatic int   sum = 0;
        dc_q <= dc_go;
        for (int p = 0; p < 4; p++) begin
            if (aw_valid[p] && aw_ready[p]) n_sent[0] = n_sent[0] + 1;
            if (ar_valid[p] && ar_ready[p]) n_sent[1] = n_sent[1] + 1;
            if (w_valid[p] && w_ready[p])   n_sent[2] = n_sent[2] + 1;
        end
        if (dc_go != dc_q) begin
            dc_wait = 1'b1;
            {c_port, c_we, c_addr, c_user, c_wdata} = {dc_port, dc_we, dc_addr, dc_user, dc_wdata};
        end
        if (!up) begin
            if (up_q || dc_wait) begin
                forget();
                if (dc_wait) begin c_dr_lost++; dc_wait = 1'b0; end
            end
            {ar_valid, aw_valid, w_valid, r_ready, b_ready} <= '0;
        end else begin
`ifdef HBF_PACKAGE
            if (capture == 0) begin
                $readmemh($sformatf("%s/tx_%0d.hex", image_dir, chan), image, 0, pages*64-1);
                capture = $fopen($sformatf("%s/rx_%0d.hex", image_dir, chan), "w");
                if (capture == 0) $fatal(1, "cannot capture package traffic");
            end
`endif
            if (!up_q) forget();                                // fills the lists of free slots
            if (hole && wr_n.sum() == 0) begin next_block(); hole = 1'b0; end
            for (int p = 0; p < 4; p++) begin
                // -------------------------------------- answers
                if (r_valid[p] && r_ready[p]) begin
                    automatic int   s = int'(r_id[p][13:7]);
                    automatic logic [29:0] a = tab[p][s].line + 30'(tab[p][s].len - tab[p][s].left);
                    answer = 1'b1;
                    if (!tab[p][s].v || tab[p][s].we || tab[p][s].rnd != r_id[p][6:0])
                        $error("channel %0d port %0d: read data with ID %h that nobody waits for", chan, p, r_id[p]);
                    if (r_last[p] != (tab[p][s].left == 1)) $error("channel %0d port %0d: RLAST at the wrong beat", chan, p);
                    if (s == DIRECT) begin
                        dr_status <= r_user[p][5:2]; dr_data <= r_data[p][255:0];
                    end else if (r_user[p][5:2] == 4'd0) begin
                        if (!unk.exists(a) && r_data[p] != pattern(a, ver.exists(a) ? ver[a] : '0))
                            $error("channel %0d port %0d: wrong data for line %h", chan, p, a);
`ifdef HBF_PACKAGE
                        if (unk.exists(a) || !ver.exists(a)) $fatal(1, "read before completed write on channel %0d", chan);
                        $fdisplay(capture, "%0d %0128h", a, r_data[p]);
`endif
                        c_beats++;
                    end
                    if ((r_user[p][5:2] != 4'd0) != (r_resp[p] != 3'd0)) $error("channel %0d port %0d: status and RRESP differ", chan, p);
                    tab[p][s].left--;
                    if (tab[p][s].left == 0) begin
                        if (s != DIRECT) begin if (r_user[p][5:2] == 4'd0) c_rd++; else c_refused++; end
                        finish(p, s);
                    end
                end
                if (b_valid[p] && b_ready[p]) begin
                    automatic int s = int'(b_id[p][13:7]);
                    answer = 1'b1;
                    if (!tab[p][s].v || !tab[p][s].we || tab[p][s].rnd != b_id[p][6:0])
                        $error("channel %0d port %0d: write response with ID %h that nobody waits for", chan, p, b_id[p]);
                    if (s == DIRECT) dr_status <= b_user[p][5:2];
                    else begin
                        if (b_user[p][5:2] != 4'd0) hole = 1'b1;
                        for (int i = 0; i < tab[p][s].len; i++) begin
                            automatic logic [29:0] a = tab[p][s].line + 30'(i);
                            if (b_user[p][5:2] == 4'd0) begin ver[a] = tab[p][s].ver; unk.delete(a); end
                        end
                        if (b_user[p][5:2] == 4'd0) c_wr++; else c_refused++;
                    end
                    finish(p, s);
                end
                r_ready[p] <= !often(tr_stall_pm);
                b_ready[p] <= !often(tr_stall_pm);
                // -------------------------------------- commands
                if (ar_valid[p] && ar_ready[p]) ar_valid[p] <= 1'b0;
                if (aw_valid[p] && aw_ready[p]) aw_valid[p] <= 1'b0;
                if (dc_wait && int'(c_port) == p && (!ar_valid[p] || ar_ready[p]) && (!aw_valid[p] || aw_ready[p])) begin
                    automatic rec_t r = '{1'b1, c_we, 7'($urandom()), c_addr[35:6], 1, 1, '0};
                    dc_wait = 1'b0;
                    tab[p][DIRECT] = r;
                    if (c_we) begin
                        aw_valid[p] <= 1'b1; aw_id[p] <= {7'(DIRECT), r.rnd}; aw_addr[p] <= c_addr; aw_len[p] <= '0; aw_user[p] <= c_user;
                        wq[p].push_back('{1'b1, 512'(c_wdata)});
                    end else begin
                        ar_valid[p] <= 1'b1; ar_id[p] <= {7'(DIRECT), r.rnd}; ar_addr[p] <= c_addr; ar_len[p] <= '0; ar_user[p] <= c_user;
                    end
                end else if (tr_units == 2'd3) begin
                    if (tr_mo == '0) begin
                        ver.delete(); unk.delete(); seq[p] = p;
                    end else if (tr_on && (tr_ports == '0 || tr_ports[p]) && open_n[p] < int'(tr_mo) && free[p].size() != 0 && !often(tr_gap_pm)) begin
`ifdef HBF_PACKAGE
                        if (tr_wr_pm == 1000 && seq[p] < pages && !hole) begin
                            if ((!aw_valid[p] || aw_ready[p]) && wq[p].size() < 256) begin
                                start(p, 1'b1, 30'(64 * seq[p]), 64);
                                seq[p] += 4;
                            end
                        end else if (tr_wr_pm == 0 && rd_seq[p] < pages && (!ar_valid[p] || ar_ready[p])) begin
                            start(p, 1'b0, 30'(64 * rd_seq[p]), 64);
                            rd_seq[p] += 4;
                        end
`else
                        automatic int          u   = $urandom_range(UNITS - 1);
                        automatic int          len = $urandom_range(int'(tr_len), 1);
                        automatic logic [29:0] a   = 30'(64 * u + $urandom_range(64 - len));
                        if (seq[p] < UNITS && !hole && often(tr_wr_pm)) begin
                            if ((!aw_valid[p] || aw_ready[p]) && wq[p].size() < 256) begin start(p, 1'b1, 30'(64 * seq[p]), 64); seq[p] += 4; end
                        end else if ((!ar_valid[p] || ar_ready[p]) && ver.exists(a) && !unk.exists(a) && wr_n[u] == 0) start(p, 1'b0, a, len);
`endif
                    end
                end else if (tr_units != 0) begin
                    // 64 single writes of one unit; with two units in turns
                    if (!un_act[p] && tr_on && (tr_ports == '0 || tr_ports[p])) begin
                        automatic int a = $urandom_range(UNITS - 1), b = $urandom_range(UNITS - 1);
                        if (a != b && rd_n[a] == 0 && wr_n[a] == 0 && rd_n[b] == 0 && wr_n[b] == 0) begin
                            un_act[p] = 1'b1; un_beat[p] = 0; un_unit[p][0] = a; un_unit[p][1] = b;
                            wr_n[a]++; if (tr_units == 2) wr_n[b]++;            // held until all of it is sent
                        end
                    end else if (un_act[p] && (!aw_valid[p] || aw_ready[p]) && free[p].size() != 0 && !often(tr_gap_pm)) begin
                        automatic int k = tr_units == 2 ? un_beat[p] / 2 : un_beat[p];
                        automatic int w = tr_units == 2 ? un_beat[p] % 2 : 0;
                        start(p, 1'b1, 30'({un_unit[p][w], 6'(k)}), 1);
                        un_beat[p]++;
                        if (un_beat[p] == 64 * int'(tr_units)) begin
                            un_act[p] = 1'b0;
                            wr_n[un_unit[p][0]]--; if (tr_units == 2) wr_n[un_unit[p][1]]--;
                        end
                    end
                end else if (tr_on && (tr_ports == '0 || tr_ports[p]) && open_n[p] < int'(tr_mo) && free[p].size() != 0 && !often(tr_gap_pm)) begin
                    automatic logic we  = often(tr_wr_pm);
                    automatic int   u   = $urandom_range(UNITS - 1);
                    automatic int   len = tr_len == 64 ? 64 : $urandom_range(int'(tr_len), 1);
                    automatic int   b   = $urandom_range(64 - len);
                    if (we ? rd_n[u] == 0 && wr_n[u] == 0 && (!aw_valid[p] || aw_ready[p]) && wq[p].size() < 256
                           : wr_n[u] == 0 && (!ar_valid[p] || ar_ready[p]))
                        start(p, we, 30'(64 * u + b), len);
                end
                if (w_valid[p] && w_ready[p]) w_valid[p] <= 1'b0;
                if ((!w_valid[p] || w_ready[p]) && wq[p].size() != 0) begin
                    automatic beat_t x = wq[p].pop_front();
                    w_valid[p] <= 1'b1; w_data[p] <= x.d; w_last[p] <= x.last;
                end
                sum += open_n[p];
            end
        end
        up_q <= up;
        n_open <= sum; n_rd <= c_rd; n_wr <= c_wr; n_refused <= c_refused; n_beats <= c_beats; n_lost <= c_lost;
        dr_n <= 16'(c_dr); dr_lost <= 16'(c_dr_lost);
        if (gap_clr)     begin gap = 0; gap_max <= '0; end
        else if (answer) gap = 0;
        else if (tr_on)  begin gap++; if (gap > int'(gap_max)) gap_max <= gap; end
    end
`endif
endmodule
`default_nettype wire
