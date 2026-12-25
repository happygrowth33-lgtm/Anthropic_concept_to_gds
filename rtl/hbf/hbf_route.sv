// hbf_route: sends what arrives at the four AXI ports of a channel to the read path, the write
// path or the registers and commands, and joins their answers. The four ports have nothing in common.
//
//   AR -> u_ar -> order -> f_ar (AxUSER[1:0] = 00: flash)     R <- u_r <- f_r, m_r, refused in here
//                      \-> m_ar (10: ADMIN; 01 and 11: hbf_csr refuses them with 0x3)
//   AW -> two places -> order -> f_aw, m_aw -> list of the write bursts    B <- u_b <- f_b, m_b, refused
//   W  -> u_w -> to where the oldest burst of the list went
//
// Order of equal IDs: see hbf_route_ord. A read never overtakes a write to the same page that stands in here at the
// same port: it would get the old contents, for the write path does not know the write yet (5.4.3). It waits for
// 2**WAIT_LG cycles, for a host may want to see it before it sends the data that hold up the write; if the
// write still stands here then, the read is refused with 0xA. No read is compared with writes at other ports, or with those
// that still wait in the link although the host has seen AWREADY: "never the old contents" holds from the moment on when
// the write path has the write. A host that has to be sure waits for the answer to the write.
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
// run, en and severe reach the offers to the cores and fl_idle within the cycle, so that fl_idle is never 1 while an offer
// stands; they are levels that change rarely. No other input reaches an output without a register.
//
// flush (one cycle or longer): the link was lost, nobody waits for the answers. Nothing new is taken until all that
// is under way has ended and has left the queues in here: answers are thrown away and write data that never came are made up. hbf_csr does
// not carry out a command while `flushing` is 1; hbf_wr_core should answer half-collected units then, as for a stop.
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
    output logic                        fl_idle,    // no flash command is under way in the cores
    output logic                        ad_wait,    // an answer of hbf_csr to a write still waits for the host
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

    // all other commands: hbf_csr
    output logic [3:0]                  m_ar_valid,
    input  wire  [3:0]                  m_ar_ready,
    output logic [3:0][ID_W-1:0]        m_ar_id,
    output logic [3:0][ADDR_W-1:0]      m_ar_addr,
    output logic [3:0][7:0]             m_ar_len,
    output logic [3:0][USER_W-1:0]      m_ar_user,
    input  wire  [3:0]                  m_r_valid,
    output logic [3:0]                  m_r_ready,
    input  wire  [3:0][ID_W-1:0]        m_r_id,
    input  wire  [3:0][511:0]           m_r_data,
    input  wire  [3:0][2:0]             m_r_resp,
    input  wire  [3:0]                  m_r_last,
    input  wire  [3:0][USER_W-1:0]      m_r_user,
    output logic [3:0]                  m_aw_valid,
    input  wire  [3:0]                  m_aw_ready,
    output logic [3:0][ID_W-1:0]        m_aw_id,
    output logic [3:0][ADDR_W-1:0]      m_aw_addr,
    output logic [3:0][7:0]             m_aw_len,
    output logic [3:0][USER_W-1:0]      m_aw_user,
    output logic [3:0]                  m_w_valid,
    input  wire  [3:0]                  m_w_ready,
    output logic [3:0][511:0]           m_w_data,
    output logic [3:0]                  m_w_last,
    input  wire  [3:0]                  m_b_valid,
    output logic [3:0]                  m_b_ready,
    input  wire  [3:0][ID_W-1:0]        m_b_id,
    input  wire  [3:0][2:0]             m_b_resp,
    input  wire  [3:0][USER_W-1:0]      m_b_user
);
    localparam int         R_W      = ID_W + 512 + 3 + 1 + USER_W;
    localparam int         B_W      = ID_W + 3 + USER_W;
    localparam logic [3:0] ST_RESTR = 4'h2;     // read: temporarily restricted (table 12)
    localparam logic [3:0] ST_WOFF  = 4'hD;     // write: vendor code (table 13)
    typedef struct packed {
        logic [ID_W-1:0]   id;
        logic [ADDR_W-1:0] addr;
        logic [7:0]        len;
        logic [USER_W-1:0] user;
    } cmd_t;
    typedef enum logic [1:0] {D_FLASH, D_ADMIN, D_LOCAL} dst_t;

    // ------------------------------------------------------------ state of the channel
    logic                   ok, open, open_w, closed, empty, off, stop_rd;
    logic [3:0]             ar_none, aw_none, ar_fl0, aw_fl0, p_empty;
    logic [SEV_LG:0]        cool;               // cycles since the cores are empty, in severe throttling
    logic [2:0]             off_info;
    logic [6:0]             rd_code, wr_code;   // {info, status}
    assign off      = !run || !en;
    assign ok       = !off && !severe;
    assign off_info = fatal ? 3'd4 : run ? 3'd1 : shst != 2'd0 ? 3'd3 : 3'd2;
    assign rd_code  = off ? {off_info, ST_RESTR} : {INF_SEVERE, ST_BLOCKED};
    assign wr_code  = off ? {off_info, ST_WOFF}  : {INF_SEVERE, ST_BLOCKED};
    assign closed   = cool[SEV_LG];
    assign empty    = (&ar_none) && (&aw_none) && (&p_empty);
    assign fl_idle  = (&ar_fl0) && (&aw_fl0) && f_ar_valid == '0 && f_aw_valid == '0;
    always_comb begin
        ad_wait = 1'b0;
        for (int p = 0; p < 4; p++) if (b_valid[p] && b_user[p][1:0] != 2'b00) ad_wait = 1'b1;
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cool     <= '0;
            flushing <= 1'b0;
            open     <= 1'b0;
            open_w   <= 1'b0;
            stop_rd  <= 1'b0;
            rd_none  <= 1'b0;
        end else begin
            if (!severe)                                       cool <= '0;
            else if ((&ar_fl0) && (&aw_fl0) && !closed)        cool <= cool + 1'b1;
            flushing <= flush || (flushing && !empty);
            open     <= !flush && !(flushing && !empty) && !(severe && closed);
            open_w   <= !flush && !(flushing && !empty);        // data of older commands still come in
            stop_rd  <= rd_hold;
            rd_none  <= rd_hold && stop_rd && (&ar_fl0) && f_ar_valid == '0;
        end

    for (genvar p = 0; p < 4; p++) begin : port
        // ======================================================== reads
        cmd_t               ar;
        logic               ar_v, ar_pop, ar_rdy, a_fl, a_ad, a_lc, a_go, a_same;
        logic [WAIT_LG:0]   a_age;
        logic [2:0]         r_iv, r_ir, r_il, r_end;
        logic               fr_done, ad_done, lr_done, r_ov, r_left;
        logic [ID_W-1:0]    fr_id, adr_id;

        assign ar_ready[p] = ar_rdy && open;
        hbf_fifo #(.W($bits(cmd_t)), .LG(1)) u_ar (
            .clk, .rst_n, .i_valid(ar_valid[p] && open), .i_ready(ar_rdy),
            .i_data({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]}), .o_valid(ar_v), .o_ready(ar_pop), .o_data(ar));

        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_ar_ord (
            .clk, .rst_n, .ok, .hold(flushing), .fl_hold(a_same || stop_rd), .fl_deny(a_same && a_age[WAIT_LG]),
            .h_valid(ar_v), .h_id(ar.id), .h_flash(ar.user[1:0] == 2'b00),
            .to_flash(a_fl), .to_admin(a_ad), .to_local(a_lc),
            .fl_take(a_fl && f_ar_ready[p]), .ad_take(a_ad && m_ar_ready[p]), .lc_take(a_lc),
            .fl_done(fr_done), .fl_done_id(fr_id), .ad_done(ad_done), .ad_done_id(adr_id), .lc_done(lr_done),
            .fl_none(ar_fl0[p]), .none(ar_none[p]));
        assign a_go   = a_fl ? f_ar_ready[p] : a_ad ? m_ar_ready[p] : a_lc;
        assign ar_pop = a_go || (flushing && !a_fl && !a_ad);
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)                           a_age <= '0;
            else if (ar_pop || !a_same)           a_age <= '0;
            else if (ar_v && !a_age[WAIT_LG])     a_age <= a_age + 1'b1;
        assign f_ar_valid[p] = a_fl;
        assign m_ar_valid[p] = a_ad;
        assign {f_ar_id[p], f_ar_addr[p], f_ar_len[p], f_ar_user[p]} = ar;
        assign {m_ar_id[p], m_ar_addr[p], m_ar_len[p], m_ar_user[p]} = ar;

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
                lr_code <= ok ? {3'd0, ST_PENDW} : rd_code;
            end else if (lr_v && r_ir[2]) lr_left <= lr_left - 1'b1;

        assign r_iv = {lr_v, m_r_valid[p], f_r_valid[p]};
        assign r_il = {lr_left == '0, m_r_last[p], f_r_last[p]};
        assign {m_r_ready[p], f_r_ready[p]} = r_ir[1:0];
        hbf_route_join #(.W(R_W)) u_r (
            .clk, .rst_n, .drop(flushing), .i_valid(r_iv), .i_ready(r_ir), .i_last(r_il), .i_end(r_end),
            .i_data({{lr_id, 512'd0, RESP_SLVERR, r_il[2], lr_code, 2'b00},
                     {m_r_id[p], m_r_data[p], m_r_resp[p], m_r_last[p], m_r_user[p]},
                     {f_r_id[p], f_r_data[p], f_r_resp[p], f_r_last[p], f_r_user[p]}}),
            .o_valid(r_ov), .o_ready(r_ready[p]), .o_data({r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]}), .o_left(r_left));
        assign r_valid[p] = r_ov;

        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {fr_done, ad_done, lr_done} <= '0;
            else        {fr_done, ad_done, lr_done} <= {r_end[0], r_end[1], r_end[2]};
        always_ff @(posedge clk) begin
            fr_id  <= f_r_id[p];
            adr_id <= m_r_id[p];
        end

        // ======================================================== writes
        // two places in the open, so that a read can be compared with both
        cmd_t [1:0]         aq;
        logic [1:0]         aq_v;
        cmd_t               aw;
        logic               aw_v, aw_pop, aw_in, w_fl, w_ad, w_lc, w_go;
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
        assign aw_ready[p] = !aq_v[1] && open;
        assign aw_in       = aw_valid[p] && aw_ready[p];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) aq_v <= '0;
            else        aq_v <= aw_pop ? {1'b0, aq_v[1] || aw_in} : {aq_v[1] || (aw_in && aq_v[0]), aq_v[0] || aw_in};
        always_ff @(posedge clk) begin
            if (aw_pop && aq_v[1])                    aq[0] <= aq[1];
            else if (aw_in && (aw_pop || !aq_v[0]))   aq[0] <= {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]};
            if (aw_in)                                aq[1] <= {aw_id[p], aw_addr[p], aw_len[p], aw_user[p]};
        end
        function automatic logic hit(input cmd_t w, input cmd_t r);
            return w.user[1:0] == 2'b00 && w.addr[ADDR_W-1:BEAT_W+6] == r.addr[ADDR_W-1:BEAT_W+6];
        endfunction
        assign a_same = (aq_v[0] && hit(aq[0], ar)) || (aq_v[1] && hit(aq[1], ar));

        hbf_route_ord #(.ADM_ID(ADM_ID), .CNT_W(CNT_W)) u_aw_ord (
            .clk, .rst_n, .ok, .hold(flushing || !d_ir), .fl_hold(1'b0), .fl_deny(1'b0),
            .h_valid(aw_v), .h_id(aw.id), .h_flash(aw.user[1:0] == 2'b00),
            .to_flash(w_fl), .to_admin(w_ad), .to_local(w_lc),
            .fl_take(w_fl && f_aw_ready[p]), .ad_take(w_ad && m_aw_ready[p]), .lc_take(w_lc),
            .fl_done(fb_done), .fl_done_id(fb_id), .ad_done(adb_done), .ad_done_id(adb_id), .lc_done(lb_done),
            .fl_none(aw_fl0[p]), .none(aw_none[p]));
        assign w_go   = w_fl ? f_aw_ready[p] : w_ad ? m_aw_ready[p] : w_lc;
        assign aw_pop = w_go || (flushing && aw_v && !w_fl && !w_ad);
        assign f_aw_valid[p] = w_fl;
        assign m_aw_valid[p] = w_ad;
        assign {f_aw_id[p], f_aw_addr[p], f_aw_len[p], f_aw_user[p]} = aw;
        assign {m_aw_id[p], m_aw_addr[p], m_aw_len[p], m_aw_user[p]} = aw;

        // bursts whose data are still to come, oldest first
        assign d_iv = w_go;
        assign d_in = w_fl ? D_FLASH : w_ad ? D_ADMIN : D_LOCAL;
        hbf_fifo #(.W($bits(dst_t) + 8), .LG(2)) u_dst (
            .clk, .rst_n, .i_valid(d_iv), .i_ready(d_ir), .i_data({d_in, aw.len}),
            .o_valid(d_ov), .o_ready(d_pop), .o_data({d_to, d_len}));

        assign w_ready[p] = wq_ir && open_w;
        hbf_fifo #(.W(513), .LG(1)) u_w (
            .clk, .rst_n, .i_valid(w_valid[p] && open_w), .i_ready(wq_ir), .i_data({w_last[p], w_data[p]}),
            .o_valid(wq_v), .o_ready(wq_pop || (flushing && !d_ov && !aw_v)), .o_data({unused_last, wq_d}));
        assign wq_void     = flushing && !wq_v;             // data that will never come
        assign f_w_valid[p] = d_ov && d_to == D_FLASH && (wq_v || wq_void);
        assign m_w_valid[p] = d_ov && d_to == D_ADMIN && (wq_v || wq_void);
        assign f_w_data[p]  = wq_d;
        assign m_w_data[p]  = wq_d;
        assign w_end        = wc == d_len;
        assign f_w_last[p]  = w_end;
        assign m_w_last[p]  = w_end;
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
                lb_code <= wr_code;
            end

        assign b_iv = {lb_v, m_b_valid[p], f_b_valid[p]};
        assign {m_b_ready[p], f_b_ready[p]} = b_ir[1:0];
        hbf_route_join #(.W(B_W)) u_b (
            .clk, .rst_n, .drop(flushing), .i_valid(b_iv), .i_ready(b_ir), .i_last(3'b111), .i_end(b_end),
            .i_data({{lb_id, RESP_SLVERR, lb_code, 2'b00},
                     {m_b_id[p], m_b_resp[p], m_b_user[p]},
                     {f_b_id[p], f_b_resp[p], f_b_user[p]}}),
            .o_valid(b_ov), .o_ready(b_ready[p]), .o_data({b_id[p], b_resp[p], b_user[p]}), .o_left(b_left));
        assign b_valid[p] = b_ov;

        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {fb_done, adb_done, lb_done} <= '0;
            else        {fb_done, adb_done, lb_done} <= {b_end[0], b_end[1], b_end[2]};
        always_ff @(posedge clk) begin
            fb_id  <= f_b_id[p];
            adb_id <= m_b_id[p];
        end

        assign p_empty[p] = !ar_v && !aw_v && !d_ov && !wq_v && !lr_v && !lb_v && !r_left && !b_left
                         && {fr_done, ad_done, lr_done, fb_done, adb_done, lb_done} == '0;
    end
endmodule
`default_nettype wire
