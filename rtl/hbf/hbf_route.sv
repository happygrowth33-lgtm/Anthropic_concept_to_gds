// hbf_route: sends what arrives at the four AXI ports of a channel to the read path, the write
// path or the registers and commands, and joins their answers. The four ports have nothing in common.
//
//   AR -> u_ar -> order -> f_ar (AxUSER[1:0] = 00: flash)     R <- u_r <- f_r, m_r, refused in here
//                      \-> m_ar (10: ADMIN; 01 and 11: hbf_csr refuses them with 0x3), by way of the serial link hbf_adm_rt
//   AW -> two places -> order -> f_aw, m_aw -> list of the write bursts    B <- u_b <- f_b, m_b, refused
//   W  -> u_w -> to where the oldest burst of the list went
//
// Order of equal IDs: see hbf_route_ord. A read never overtakes a write to the same page that stands in here at the
// same port: it would get the old contents, for the write path does not know the write yet (5.4.3). It waits for
// 2**WAIT_LG cycles, for a host may want to see it before it sends the data that hold up the write; if the
// write still stands here then, the read is refused with 0xA. No read is compared with writes at other ports, or with those
// that still wait in the link although the host has seen AWREADY: "never the old contents" holds from the moment on when
// the write path has the write. A host that has to be sure waits for the answer to the write. A read that comes in the same
// cycle as a write waits a cycle and is compared with it.
//
// rd_hold: hbf_csr exchanges two zones. No flash read goes to the cores: one that had to wait there for its plane would
// come back with the data of the other zone. What is under way ends as always; rd_none says that nothing is left.
//
// Flash commands are answered in here, without data, when they cannot be served:
//   read behind a write to its page  0xA "write is pending", see above
//   core dies not ready, or EN = 0   read 0x2 "temporarily restricted", write 0xD (vendor code; no other
//                                    code of table 13 fits); info 1: EN is 0, 2: start is under way,
//                                    3: stopping or stopped, 4: the core dies do not answer
//   severe throttling                0x9, info 1. When the cores have finished and 2**SEV_LG cycles later, so
//                                    that commands still on their way through the link are answered too, all ready
//                                    signals go low until the stack is cooler (9.2)
// ADMIN commands go on in all these cases, but for the last one.
// run, en and severe stop the offers to the cores two cycles later, and fl_idle follows the offers two cycles behind: whoever
// changes one of these levels and waits for the end of the flash commands looks at fl_idle for longer than that (hbf_boot: 32).
//
// flush (one cycle or longer): the link was lost, nobody waits for the answers. Nothing new is taken until all that
// is under way has ended and has left the queues in here: answers are thrown away and write data that never came are made up. hbf_csr does
// not carry out a command while `flushing` is 1; hbf_wr_core should answer half-collected units then, as for a stop.
//
// The block is as wide as the channel, 0.63 mm: the read halves of the four ports stand on the left, above the read path, the write
// halves on the right, above the write path, and what they have in common (state, link to hbf_csr) at the right edge. So there is
// a register at both ends of every way between them: state of the channel -> hbf_tap in every half, halves -> `shared` below.
`default_nettype none
module hbf_route
    import hbf_pkg::*;
#(
    parameter logic [ID_W-1:0] ADM_ID = '1,     // AXI ID the host should keep for ADMIN commands
    parameter int              CNT_W  = 10,     // 2**CNT_W - 2 flash commands under way per port and direction
    parameter int              SEV_LG = 12,
    parameter int              WAIT_LG = 8
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         run,        // hbf_boot: core dies and tables are ready
    input  wire                         en,         // hbf_csr: BUCC.EN
    input  wire  [1:0]                  shst,       // hbf_boot: 0 in operation, else stopping or stopped
    input  wire                         fatal,      // hbf_boot: the core dies do not answer
    input  wire                         severe,     // hbf_therm
    input  wire                         flush,
    output logic                        flushing,
    output logic                        f_flushing, // the same in step with f_w_*: beats of now may be made up and do not count
    output logic                        fl_idle,    // no flash command is under way in the cores
    output logic                        ad_wait,    // an answer of hbf_csr to a write still waits for the host
    // hbf_csr wants to change the settings of the read path: from the next moment without a flash command on none goes out,
    // cfg_free says so, until cfg_ask falls
    input  wire                         cfg_ask,
    output logic                        cfg_free,
    input  wire                         rd_hold,    // hbf_csr: level, no flash read goes to the cores
    output logic                        rd_none,    // rd_hold is in effect and no flash read is under way in the cores

    // host: AXI over UCIe (hbf_link_dev), table 11
    input  wire  [3:0]                  ar_valid,
    output logic [3:0]                  ar_ready,
    input  wire  [3:0][ID_W-1:0]        ar_id,
    input  wire  [3:0][ADDR_W-1:0]      ar_addr,
    input  wire  [3:0][7:0]             ar_len,
    input  wire  [3:0][USER_W-1:0]      ar_user,
    output logic [3:0]                  r_valid,
    input  wire  [3:0]                  r_ready,
    output logic [3:0][ID_W-1:0]        r_id,
    output logic [3:0][511:0]           r_data,
    output logic [3:0][2:0]             r_resp,
    output logic [3:0]                  r_last,
    output logic [3:0][USER_W-1:0]      r_user,
    input  wire  [3:0]                  aw_valid,
    output logic [3:0]                  aw_ready,
    input  wire  [3:0][ID_W-1:0]        aw_id,
    input  wire  [3:0][ADDR_W-1:0]      aw_addr,
    input  wire  [3:0][7:0]             aw_len,
    input  wire  [3:0][USER_W-1:0]      aw_user,
    input  wire  [3:0]                  w_valid,
    output logic [3:0]                  w_ready,
    input  wire  [3:0][511:0]           w_data,
    input  wire  [3:0]                  w_last,     // not used: a burst ends after AWLEN + 1 beats
    output logic [3:0]                  b_valid,
    input  wire  [3:0]                  b_ready,
    output logic [3:0][ID_W-1:0]        b_id,
    output logic [3:0][2:0]             b_resp,
    output logic [3:0][USER_W-1:0]      b_user,

    // flash: ar and r to hbf_rd_core; aw, w and b to hbf_wr_core. Only commands with AxUSER[1:0] = 00
    output logic [3:0]                  f_ar_valid,
    input  wire  [3:0]                  f_ar_ready,
    output logic [3:0][ID_W-1:0]        f_ar_id,
    output logic [3:0][ADDR_W-1:0]      f_ar_addr,
    output logic [3:0][7:0]             f_ar_len,
    output logic [3:0][USER_W-1:0]      f_ar_user,
    input  wire  [3:0]                  f_r_valid,
    output logic [3:0]                  f_r_ready,
    input  wire  [3:0][ID_W-1:0]        f_r_id,
    input  wire  [3:0][511:0]           f_r_data,
    input  wire  [3:0][2:0]             f_r_resp,
    input  wire  [3:0]                  f_r_last,
    input  wire  [3:0][USER_W-1:0]      f_r_user,
    output logic [3:0]                  f_aw_valid,
    input  wire  [3:0]                  f_aw_ready,
    output logic [3:0][ID_W-1:0]        f_aw_id,
    output logic [3:0][ADDR_W-1:0]      f_aw_addr,
    output logic [3:0][7:0]             f_aw_len,
    output logic [3:0][USER_W-1:0]      f_aw_user,
    output logic [3:0]                  f_w_valid,
    input  wire  [3:0]                  f_w_ready,
    output logic [3:0][511:0]           f_w_data,
    output logic [3:0]                  f_w_last,
    input  wire  [3:0]                  f_b_valid,
    output logic [3:0]                  f_b_ready,
    input  wire  [3:0][ID_W-1:0]        f_b_id,
    input  wire  [3:0][2:0]             f_b_resp,
    input  wire  [3:0][USER_W-1:0]      f_b_user,

    // all other commands: hbf_csr. In each direction the same number of registers in all wires; flushing, ad_wait, cfg_free go with
    // m_dn_*, cfg_ask with m_up_*
    output logic                        m_dn_v,
    output logic [1:0]                  m_dn_kind,
    output logic [1:0]                  m_dn_port,
    output logic [31:0]                 m_dn_d,
    output logic [3:0]                  m_w_new,
    output logic [3:0]                  m_r_free,
    output logic [3:0]                  m_b_free,
    input  wire                         m_up_v,
    input  wire                         m_up_kind,
    input  wire  [1:0]                  m_up_port,
    input  wire  [31:0]                 m_up_d,
    input  wire  [3:0]                  m_ar_free,
    input  wire  [3:0]                  m_aw_free,
    input  wire  [3:0]                  m_w_go
);
    localparam int         R_W      = ID_W + 512 + 3 + 1 + USER_W;
    localparam int         B_W      = ID_W + 3 + USER_W;
    localparam int         PG_LO    = BEAT_W + 6;                       // address bit 0 of a page
    localparam logic [3:0] ST_RESTR = 4'h2;     // read: temporarily restricted (table 12)
    localparam logic [3:0] ST_WOFF  = 4'hD;     // write: vendor code (table 13)
    typedef struct packed {
        logic [ID_W-1:0]   id;
        logic [ADDR_W-1:0] addr;
        logic [7:0]        len;
        logic [USER_W-1:0] user;
    } cmd_t;
    typedef enum logic [1:0] {D_FLASH, D_ADMIN, D_LOCAL} dst_t;

    // ------------------------------------------------------------ `shared`: state of the channel
    typedef struct packed {                     // what the halves are told
        logic               open;               // take commands
        logic               open_w;             // take write data
        logic               flush;
        logic               ok;                 // flash commands go to the cores,
        logic               stop;               // but not now,
        logic               stop_rd;            // or no reads
        logic [6:0]         rd_code, wr_code;   // {info, status} for those that are refused
    } tell_t;
    tell_t                  tell;
    logic                   open, open_w, ok, stop, stop_rd, off, idle, empty, cfg_want;
    logic [6:0]             rd_code, wr_code;
    logic [2:0]             off_info;
    logic [SEV_LG:0]        cool;               // cycles since the cores are empty, in severe throttling
    logic [2:0]             ebb, hush, lull;    // cycles since the end of `flush`, since `stop`, `stop_rd`: the halves know of it after 7
    logic [3:0]             ra_empty, wa_empty, ra_idle, wa_idle, ad_on;
    wire                    closed  = cool[SEV_LG];
    wire                    drained = ebb == '1 && empty;                   // nothing new came in since, so it stays empty
    assign tell     = '{open: open, open_w: open_w, flush: flushing, ok: ok, stop: stop, stop_rd: stop_rd, rd_code: rd_code, wr_code: wr_code};
    assign off      = !run || !en;
    assign off_info = fatal ? 3'd4 : run ? 3'd1 : shst != 2'd0 ? 3'd3 : 3'd2;
    assign fl_idle  = idle;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ok       <= 1'b0;
            cool     <= '0;
            flushing <= 1'b0;
            open     <= 1'b0;
            open_w   <= 1'b0;
            idle     <= 1'b1;
            empty    <= 1'b1;
            ebb      <= '0;
            hush     <= '0;
            stop     <= 1'b0;
            cfg_want <= 1'b0;
            cfg_free <= 1'b0;
            stop_rd  <= 1'b0;
            lull     <= '0;
            rd_none  <= 1'b0;
            ad_wait  <= 1'b0;
        end else begin
            ok       <= !off && !severe;
            idle     <= ra_idle == '1 && wa_idle == '1;
            empty    <= ra_empty == '1 && wa_empty == '1;
            ad_wait  <= ad_on != '0;
            if (!severe)              cool <= '0;
            else if (idle && !closed) cool <= cool + 1'b1;
            ebb      <= flush || !flushing ? '0 : ebb == '1 ? '1 : ebb + 1'b1;
            flushing <= flush || (flushing && !drained);
            open     <= !flush && !(flushing && !drained) && !(severe && closed);
            open_w   <= !flush && !(flushing && !drained);      // data of older commands still come in
            // a moment without a flash command: hold them back; when all halves do so and none has slipped through, it is steady
            cfg_want <= cfg_ask;
            hush     <= !stop ? '0 : hush == '1 ? '1 : hush + 1'b1;
            if (!cfg_want)            {stop, cfg_free} <= '0;
            else if (!stop)           stop <= idle;
            else if (hush == '1 && !cfg_free) {stop, cfg_free} <= {2{idle}};
            stop_rd  <= rd_hold;
            lull     <= !stop_rd ? '0 : lull == '1 ? '1 : lull + 1'b1;
            rd_none  <= rd_hold && lull == '1 && ra_idle == '1;
        end
    always_ff @(posedge clk) begin
        rd_code <= off ? {off_info, ST_RESTR} : {INF_SEVERE, ST_BLOCKED};
        wr_code <= off ? {off_info, ST_WOFF}  : {INF_SEVERE, ST_BLOCKED};
    end

    hbf_tap u_tf (.clk, .rst_n, .d(flushing), .q(f_flushing));

    // ------------------------------------------------------------ hbf_csr at the other end of the link
    logic [3:0]             m_ar_valid, m_ar_ready, m_aw_valid, m_aw_ready, m_w_valid, m_w_ready, m_r_valid, m_r_ready, m_b_valid, m_b_ready;
    cmd_t [3:0]             m_ar, m_aw;
    logic [3:0][511:0]      m_w_data, m_r_data;
    logic [3:0][ID_W-1:0]   m_r_id, m_b_id;
    logic [3:0][2:0]        m_r_resp, m_b_resp;
    logic [3:0][USER_W-1:0] m_r_user, m_b_user;
    logic [3:0]             m_r_last;
    logic [3:0][ID_W+3+USER_W:0]   m_r_head;
    logic [3:0][ID_W+3+USER_W-1:0] m_b;
    for (genvar p = 0; p < 4; p++) begin : fields
        assign {m_r_user[p], m_r_last[p], m_r_resp[p], m_r_id[p]} = m_r_head[p];
        assign {m_b_user[p], m_b_resp[p], m_b_id[p]}              = m_b[p];
    end
    hbf_adm_rt u_adm (
        .clk, .rst_n, .ar_valid(m_ar_valid), .ar_ready(m_ar_ready), .ar(m_ar), .aw_valid(m_aw_valid), .aw_ready(m_aw_ready), .aw(m_aw),
        .w_valid(m_w_valid), .w_ready(m_w_ready), .w_data(m_w_data), .r_valid(m_r_valid), .r_ready(m_r_ready), .r_head(m_r_head), .r_data(m_r_data),
        .b_valid(m_b_valid), .b_ready(m_b_ready), .b(m_b),
        .m_dn_v, .m_dn_kind, .m_dn_port, .m_dn_d, .m_w_new, .m_r_free, .m_b_free, .m_up_v, .m_up_kind, .m_up_port, .m_up_d,
        .m_ar_free, .m_aw_free, .m_w_go);

    for (genvar p = 0; p < 4; p++) begin : port
        // ======================================================== reads
        cmd_t               ar;
        tell_t              ta;
        logic               ar_v, ar_pop, ar_rdy, a_fl, a_ad, a_lc, a_go, a_same, ar_none, ar_fl0;
        logic [1:0]                       nw_v;                 // writes that stand in here, one cycle old,
        logic                             nw_new, ar_new;       // and one that came with the last edge; a read did, too
        logic [1:0][ADDR_W-1:PG_LO]       nw;
        logic [WAIT_LG:0]   a_age;
        logic [2:0]         r_iv, r_ir, r_il, r_end;
        logic               fr_done, ad_done, lr_done, r_ov, r_left;
        logic [ID_W-1:0]    fr_id, adr_id;

        hbf_tap #(.W($bits(tell_t))) u_ta (.clk, .rst_n, .d(tell), .q(ta));
        assign ar_ready[p] = ar_rdy && ta.open;
        hbf_fifo #(.W($bits(cmd_t)), .LG(1)) u_ar (
            .clk, .rst_n, .i_valid(ar_valid[p] && ta.open), .i_ready(ar_rdy),
            .i_data({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]}), .o_valid(ar_v), .o_ready(ar_pop), .o_data(ar));

        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_ar_ord (
            .clk, .rst_n, .ok(ta.ok), .hold(ta.flush), .fl_hold(ta.stop || ta.stop_rd || a_same || (ar_new && nw_new)),
            .fl_deny(a_same && a_age[WAIT_LG]),
            .h_valid(ar_v), .h_id(ar.id), .h_flash(ar.user[1:0] == 2'b00),
            .to_flash(a_fl), .to_admin(a_ad), .to_local(a_lc),
            .fl_take(a_fl && f_ar_ready[p]), .ad_take(a_ad && m_ar_ready[p]), .lc_take(a_lc),
            .fl_done(fr_done), .fl_done_id(fr_id), .ad_done(ad_done), .ad_done_id(adr_id), .lc_done(lr_done),
            .fl_none(ar_fl0), .none(ar_none));
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) ar_new <= 1'b0;
            else        ar_new <= ar_valid[p] && ar_ready[p];
        assign a_go   = a_fl ? f_ar_ready[p] : a_ad ? m_ar_ready[p] : a_lc;
        assign ar_pop = a_go || (ta.flush && !a_fl && !a_ad);
        assign a_same = (nw_v[0] && nw[0] == ar.addr[ADDR_W-1:PG_LO]) || (nw_v[1] && nw[1] == ar.addr[ADDR_W-1:PG_LO]);
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)                           a_age <= '0;
            else if (ar_pop || !a_same)           a_age <= '0;
            else if (ar_v && !a_age[WAIT_LG])     a_age <= a_age + 1'b1;
        assign f_ar_valid[p] = a_fl;
        assign m_ar_valid[p] = a_ad;
        assign {f_ar_id[p], f_ar_addr[p], f_ar_len[p], f_ar_user[p]} = ar;
        assign m_ar[p] = ar;

        // refused in here: all beats of the burst, without data
        logic               lr_v;
        logic [ID_W-1:0]    lr_id;
        logic [7:0]         lr_left;
        logic [6:0]         lr_code;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)        lr_v <= 1'b0;
            else if (a_lc)     lr_v <= 1'b1;
            else if (r_end[2]) lr_v <= 1'b0;
        always_ff @(posedge clk)
            if (a_lc) begin
                lr_id   <= ar.id;
                lr_left <= ar.len;
                lr_code <= ta.ok ? {3'd0, ST_PENDW} : ta.rd_code;
            end else if (lr_v && r_ir[2]) lr_left <= lr_left - 1'b1;

        assign r_iv = {lr_v, m_r_valid[p], f_r_valid[p]};
        assign r_il = {lr_left == '0, m_r_last[p], f_r_last[p]};
        assign {m_r_ready[p], f_r_ready[p]} = r_ir[1:0];
        hbf_route_join #(.W(R_W)) u_r (
            .clk, .rst_n, .drop(ta.flush), .i_valid(r_iv), .i_ready(r_ir), .i_last(r_il), .i_end(r_end),
            .i_data({{lr_id, 512'd0, RESP_SLVERR, r_il[2], lr_code, 2'b00},
                     {m_r_id[p], m_r_data[p], m_r_resp[p], m_r_last[p], m_r_user[p]},
                     {f_r_id[p], f_r_data[p], f_r_resp[p], f_r_last[p], f_r_user[p]}}),
            .o_valid(r_ov), .o_ready(r_ready[p]), .o_data({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]}), .o_left(r_left));
        assign r_valid[p] = r_ov;

        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                {fr_done, ad_done, lr_done} <= '0;
                ra_empty[p]                 <= 1'b1;
                ra_idle[p]                  <= 1'b1;
            end else begin
                {fr_done, ad_done, lr_done} <= {r_end[0], r_end[1], r_end[2]};
                ra_empty[p]                 <= ar_none && !ar_v && !lr_v && !r_left && {fr_done, ad_done, lr_done} == '0;
                ra_idle[p]                  <= ar_fl0 && !a_fl;
            end
        always_ff @(posedge clk) begin
            fr_id  <= f_r_id[p];
            adr_id <= m_r_id[p];
        end

        // ======================================================== writes
        // two places in the open, so that a read can be compared with both
        cmd_t [1:0]         aq;
        logic [1:0]         aq_v;
        cmd_t               aw;
        tell_t              tw;
        logic               aw_v, aw_pop, aw_in, w_fl, w_ad, w_lc, w_go, aw_none, aw_fl0;
        logic               d_iv, d_ir, d_ov, d_pop;
        dst_t               d_in, d_to;
        logic [7:0]         d_len, wc;
        logic               wq_ir, wq_v, wq_pop, wq_void, w_end, w_sink, unused_last;
        logic [511:0]       wq_d;
        logic [2:0]         b_iv, b_ir, b_end;
        logic               fb_done, adb_done, lb_done, b_ov, b_left;
        logic [ID_W-1:0]    fb_id, adb_id;

        assign aw          = aq[0];
        assign aw_v        = aq_v[0];
        hbf_tap #(.W($bits(tell_t))) u_tw (.clk, .rst_n, .d(tell), .q(tw));
        assign aw_ready[p] = !aq_v[1] && tw.open;
        assign aw_in       = aw_valid[p] && aw_ready[p];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) aq_v <= '0;
            else        aq_v <= aw_pop ? {1'b0, aq_v[1] || aw_in} : {aq_v[1] || (aw_in && aq_v[0]), aq_v[0] || aw_in};
        always_ff @(posedge clk) begin
            if (aw_pop && aq_v[1])                    aq[0] <= aq[1];
            else if (aw_in && (aw_pop || !aq_v[0]))   aq[0] <= {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]};
            if (aw_in)                                aq[1] <= {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]};
        end
        always_ff @(posedge clk or negedge rst_n)               // for the read half
            if (!rst_n) begin
                nw_v   <= '0;
                nw_new <= 1'b0;
            end else begin
                nw_v   <= aq_v & {aq[1].user[1:0] == 2'b00, aq[0].user[1:0] == 2'b00};
                nw_new <= aw_in && aw_user[p][1:0] == 2'b00;
            end
        always_ff @(posedge clk) nw <= {aq[1].addr[ADDR_W-1:PG_LO], aq[0].addr[ADDR_W-1:PG_LO]};

        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_aw_ord (
            .clk, .rst_n, .ok(tw.ok), .hold(tw.flush || !d_ir), .fl_hold(tw.stop), .fl_deny(1'b0),
            .h_valid(aw_v), .h_id(aw.id), .h_flash(aw.user[1:0] == 2'b00),
            .to_flash(w_fl), .to_admin(w_ad), .to_local(w_lc),
            .fl_take(w_fl && f_aw_ready[p]), .ad_take(w_ad && m_aw_ready[p]), .lc_take(w_lc),
            .fl_done(fb_done), .fl_done_id(fb_id), .ad_done(adb_done), .ad_done_id(adb_id), .lc_done(lb_done),
            .fl_none(aw_fl0), .none(aw_none));
        assign w_go   = w_fl ? f_aw_ready[p] : w_ad ? m_aw_ready[p] : w_lc;
        assign aw_pop = w_go || (tw.flush && aw_v && !w_fl && !w_ad);
        assign f_aw_valid[p] = w_fl;
        assign m_aw_valid[p] = w_ad;
        assign {f_aw_id[p], f_aw_addr[p], f_aw_len[p], f_aw_user[p]} = aw;
        assign m_aw[p] = aw;

        // bursts whose data are still to come, oldest first
        assign d_iv = w_go;
        assign d_in = w_fl ? D_FLASH : w_ad ? D_ADMIN : D_LOCAL;
        hbf_fifo #(.W($bits(dst_t) + 8), .LG(2)) u_dst (
            .clk, .rst_n, .i_valid(d_iv), .i_ready(d_ir), .i_data({d_in, aw.len}),
            .o_valid(d_ov), .o_ready(d_pop), .o_data({d_to, d_len}));

        assign w_ready[p] = wq_ir && tw.open_w;
        hbf_fifo #(.W(513), .LG(1)) u_w (
            .clk, .rst_n, .i_valid(w_valid[p] && tw.open_w), .i_ready(wq_ir), .i_data({w_last[p], w_data[p]}),
            .o_valid(wq_v), .o_ready(wq_pop || (tw.flush && !d_ov && !aw_v)), .o_data({unused_last, wq_d}));
        assign wq_void     = tw.flush && !wq_v;             // data that will never come
        assign f_w_valid[p] = d_ov && d_to == D_FLASH && (wq_v || wq_void);
        assign m_w_valid[p] = d_ov && d_to == D_ADMIN && (wq_v || wq_void);
        assign f_w_data[p]  = wq_d;
        assign m_w_data[p]  = wq_d;
        assign w_end        = wc == d_len;
        assign f_w_last[p]  = w_end;
        assign w_sink       = d_ov && (wq_v || wq_void)
                           && (d_to == D_FLASH ? f_w_ready[p] : d_to == D_ADMIN ? m_w_ready[p] : 1'b1);
        assign wq_pop       = w_sink;
        assign d_pop        = w_sink && w_end;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)      wc <= '0;
            else if (w_sink) wc <= w_end ? '0 : wc + 1'b1;

        // refused in here: the answer follows the last beat of the data
        logic               lb_v;
        logic [ID_W-1:0]    lb_id;
        logic [6:0]         lb_code;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)                          lb_v <= 1'b0;
            else if (d_pop && d_to == D_LOCAL)   lb_v <= 1'b1;
            else if (b_end[2])                   lb_v <= 1'b0;
        always_ff @(posedge clk)
            if (w_lc) begin
                lb_id   <= aw.id;
                lb_code <= tw.wr_code;
            end

        assign b_iv = {lb_v, m_b_valid[p], f_b_valid[p]};
        assign {m_b_ready[p], f_b_ready[p]} = b_ir[1:0];
        hbf_route_join #(.W(B_W)) u_b (
            .clk, .rst_n, .drop(tw.flush), .i_valid(b_iv), .i_ready(b_ir), .i_last(3'b111), .i_end(b_end),
            .i_data({{lb_id, RESP_SLVERR, lb_code, 2'b00},
                     {m_b_id[p], m_b_resp[p], m_b_user[p]},
                     {f_b_id[p], f_b_resp[p], f_b_user[p]}}),
            .o_valid(b_ov), .o_ready(b_ready[p]), .o_data({b_id[p], b_resp[p], b_user[p]}), .o_left(b_left));
        assign b_valid[p] = b_ov;

        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                {fb_done, adb_done, lb_done} <= '0;
                wa_empty[p]                  <= 1'b1;
                wa_idle[p]                   <= 1'b1;
                ad_on[p]                     <= 1'b0;
            end else begin
                {fb_done, adb_done, lb_done} <= {b_end[0], b_end[1], b_end[2]};
                wa_empty[p]                  <= aw_none && !aw_v && !d_ov && !wq_v && !lb_v && !b_left && {fb_done, adb_done, lb_done} == '0;
                wa_idle[p]                   <= aw_fl0 && !w_fl;
                ad_on[p]                     <= m_b_valid[p] || (b_valid[p] && b_user[p][1:0] != 2'b00);
            end
        always_ff @(posedge clk) begin
            fb_id  <= f_b_id[p];
            adb_id <= m_b_id[p];
        end
    end
endmodule
`default_nettype wire
