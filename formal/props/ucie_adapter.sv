// ucie_adapter_tx and ucie_adapter_rx of one end, as ucie_adapter connects them, with a model of the retry buffer.
//
// What the partner sends is open. The check of the CRC is cut (run.py, `cut`): its result is open, too, so every flit
// can be good or bad. All other inputs are open. The payload is followed in one of its bits: nothing in here looks at it.
//
// The window: one payload flit is marked when it is accepted, any one. `m_num` is its number, `m_age` the count of flits
// accepted after it. It is in the window while m_age < cnt.
`default_nettype none
module adapter_pair
    import ucie_adapter_pkg::*;
#(
    parameter int RETRY_LG     = 2,
    parameter int REPLAY_TMO   = 6,
    parameter int REPLAY_TRIES = 2,
    parameter int GUIDE        = 0              // so many cycles run straight on, to get to the last number quickly
) (
    input wire               clk, rst_n,
    input wire               lp_valid, lp_irdy, r_pl_trdy, tx_en, fdi_open, num_in_crc,
    input wire [FLIT_W-1:0]  lp_data, r_pl_data,
    input wire               r_pl_valid, r_pl_error, link_up, rx_open
);
    logic               pl_trdy, r_lp_valid, quiet, give_up, progress, ack_sent, ack_v, ack_nak, nak, due;
    logic [FLIT_W-1:0]  r_lp_data, pl_data;
    logic [7:0]         last, ack_num;
    logic               ram_we, ram_re;
    logic [RETRY_LG-1:0] ram_waddr, ram_raddr;
    logic [KEEP_W-1:0]  ram_wdata, ram_rdata, ram_open;
    logic               ev_new, ev_out, ev_again, ev_nop, ev_replay, ev_good, ev_crc, ev_seq;
    logic               pl_valid, pl_flit_cancel, rx_idle, heard;

    ucie_adapter_tx #(.RETRY_LG(RETRY_LG), .REPLAY_TMO(REPLAY_TMO), .REPLAY_TRIES(REPLAY_TRIES)) u_tx (
        .*, .rx_last(last), .rx_nak(nak), .rx_due(due));
    ucie_adapter_rx #(.ACK_FLITS(2), .ACK_CYCLES(4)) u_rx (.*);

    // the buffer: one bit of every word, the others are open
    logic               mem [1 << RETRY_LG];
    logic               q;
    always_ff @(posedge clk) begin
        if (ram_we) mem[ram_waddr] <= ram_wdata[0];
        if (ram_re) q <= mem[ram_raddr];
    end
    assign ram_rdata = {ram_open[KEEP_W-1:1], q};

    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
    end
`ifndef OLD_RTL
    // the marked flit lies in its place of the buffer from the cycle after its acceptance on
    wire [RETRY_LG-1:0] at = u_tx.wr_ptr - RETRY_LG'(1) - RETRY_LG'(u_tx.u_props.m_age);
    always @(posedge clk) if (seen && rst_n && u_tx.u_props.in) begin
        h_mem: assert ((u_tx.s_new && u_tx.s_num == u_tx.u_props.m_num) || mem[at] == u_tx.u_props.m_bit);
        h_q:   assert (!(u_tx.rd_v && u_tx.rd_num == u_tx.u_props.m_num) || q == u_tx.u_props.m_bit);
    end
`endif
    if (GUIDE > 0) begin : guide
        logic [9:0] n;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) n <= '0;
            else if (n != 10'(GUIDE)) n <= n + 1'b1;
        always @(posedge clk) if (seen && n < 10'(GUIDE)) begin
            r_run:  assume (rst_n && lp_valid && lp_irdy && r_pl_trdy && tx_en && fdi_open && link_up && rx_open);
            // the partner acknowledges what has gone out: a good Ack flit with the number of the last flit
            r_ack:  assume (r_pl_valid && !r_pl_error && r_pl_data[HDR_W-1:0] == hdr_build(PID_NOP, K_ACK, u_tx.sent_num));
            r_good: assume (u_rx.rem0 == '0 && u_rx.rem1 == '0);
        end
    end
endmodule

module adapter_rx_props (
    input wire       clk, rst_n, ack_v,
    input wire [7:0] ack_num
);
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (seen && rst_n) begin
        a_zero: assert (!ack_v || ack_num != 8'd0);             // 0 is not a number: no acknowledgement with it goes to the sender
        c_ack:  cover (ack_v && ack_num == 8'd255);
    end
endmodule
bind ucie_adapter_rx adapter_rx_props u_props (.*);

module adapter_tx_props #(parameter int RETRY_LG = 2, parameter int REPLAY_TMO = 6) (
    input wire                clk, rst_n, tx_en, run, take, hit, progress, ack_v, ack_nak, start, want, ev_replay, ev_out, late,
    input wire                s_v, s_rep, s_new, send, rd_v, rd_take, pl_trdy, ram_we, ram_re, go,
    input wire [7:0]          ack_num, cnt, nxt, newest, ackd, s_num, rd_num, left,
    input wire [RETRY_LG-1:0] wr_ptr, rd_ptr, s_addr, ram_waddr, ram_raddr,
    input wire [15:0]         tmo,
    input wire                lp_bit, s_bit
);
    localparam int N = (1 << RETRY_LG) > 127 ? 127 : 1 << RETRY_LG;
    typedef logic [RETRY_LG-1:0] ad_t;
    // numbers go 1 .. 255, 1 ..
    function automatic logic [7:0] after(input logic [7:0] n);
        return n == 8'd255 ? 8'd1 : n + 8'd1;
    endfunction
    function automatic logic [8:0] steps(input logic [7:0] a, input logic [7:0] b);     // from b forward to a
        return a >= b ? 9'(a) - 9'(b) : 9'(a) + 9'd255 - 9'(b);
    endfunction

    logic       seen, mark;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;

    // ------------------------------------------------------------ the marked flit
    logic       m_v, m_bit, was_in, was_ack;
    logic [7:0] m_num, m_age, was_num, was_age;
    wire        in = m_v && m_age < cnt;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            m_v <= 1'b0; was_in <= 1'b0; m_age <= '0; was_ack <= 1'b0;
        end else begin
            if (!m_v || !in) m_v <= take && mark;
            if (take && (!m_v || !in)) m_age <= '0;
            else if (take)             m_age <= m_age + 1'b1;
            was_in  <= in;
            was_ack <= ack_v;
        end
    always_ff @(posedge clk) begin
        if (take && (!m_v || !in)) {m_num, m_bit} <= {nxt, lp_bit};
        was_num <= ack_num;
        was_age <= m_age;
    end
    wire named = was_ack && was_num != 8'd0 && steps(was_num, m_num) <= 9'(was_age);    // it or a newer one, all of them sent

    // ------------------------------------------------------------ why a repeat may begin
    // the link has come up; a Nak has come; the clock of the sender has run out: not yet answered with a repeat
    logic        r_up, r_nak, r_late, late_q, r_calm;
    logic [15:0] calm;                                  // cycles without progress, repeat or Nak
    localparam logic [15:0] T = 16'(REPLAY_TMO);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            r_up <= 1'b1; r_nak <= 1'b0; r_late <= 1'b0; late_q <= 1'b0; calm <= '0; r_calm <= 1'b0;
        end else begin
            r_up  <= !run || (r_up && !ev_replay && cnt != '0);
            r_nak <= (hit && ack_nak && cnt != '0) || (r_nak && !ev_replay && cnt != '0);
            r_late <= run && cnt != '0 && ((late && !late_q) || (r_late && !ev_replay));
            late_q <= late;
            r_calm <= run && calm >= T && !ev_replay;
            calm  <= !run || progress || ev_replay || cnt == '0 ? '0 : calm > T ? calm : calm + 1'b1;
        end

    // ------------------------------------------------------------ the order in which flits enter the header stage
    // A repeat begins with the first number that is not acknowledged. What moves on in the cycle of its start still
    // belongs to the order before.
    wire        load = take || rd_take;
    wire  [7:0] num  = take ? nxt : rd_num;
    logic [7:0] exp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)     exp <= 8'd1;
        else if (!run)  exp <= after(hit ? ack_num : ackd);
        else if (start) exp <= after(ackd);
        else if (load)  exp <= after(num);

    always @(posedge clk) if (seen && rst_n) begin
        // 3.1: a flit leaves the window when the partner has named it or a newer one that was sent, and only then
        a_leaves: assert (!(was_in && m_age >= cnt) || named);
        a_goes:   assert (!(was_in && named) || m_age >= cnt);
        a_window: assert (cnt <= 8'(N));
        // 3.7: every repeat has a reason of its own: the link came up, a Nak, or REPLAY_TMO cycles without anything
        a_reason: assert (!ev_replay || r_up || r_nak || r_late);
        a_time:   assert (!(late && run && cnt != '0) || calm >= T);
        // the same by the count of calm cycles: a time-out in the cycle in which a Nak starts a repeat anyway gives no second one
        a_single: assert (!ev_replay || r_up || r_nak || r_calm);
        // the numbers go out in order, after every repeat from the first one that is not acknowledged; none is lost on the way
        a_order:  assert (!(load && run) || num == exp);
        a_keeps:  assert (!(load && run && s_v) || send);
        // and with every number the payload that was accepted with it
        a_same:   assert (!(send && s_v && in && s_num == m_num) || s_bit == m_bit);

        c_wrap:   cover (was_in && named && m_num == 8'd255 && was_num == 8'd1);
        c_time:   cover (ev_replay && calm >= T && !r_nak && !r_up);
        c_again:  cover (send && s_v && s_rep && in && s_num == m_num && m_age != 8'd0);
        c_start2: cover (start && rd_take);
`ifndef OLD_RTL
        // the header stage loads its data with pl_trdy: it is free then, and nothing comes from the buffer
        a_free:   assert (!pl_trdy || (go && !rd_take));
        // ------------------------------------------------ helps the induction
        h_nums:   assert (ackd != 8'd0 && newest != 8'd0 && nxt == after(newest) && 9'(cnt) == steps(newest, ackd));
        h_mark:   assert (!m_v || (m_num != 8'd0 && steps(newest, m_num) == 9'(m_age) && m_age <= 8'(N)));
        h_want:   assert (!(want && run) || r_up || r_nak || r_late);
        h_part:   assert (!run || (left == '0 && !rd_v) || (rd_num != 8'd0 && steps(newest, rd_num) + 9'd1 == 9'(left) + 9'(rd_v)));
        h_ptr:    assert (!run || left == '0 || ad_t'(rd_ptr + ad_t'(left)) == wr_ptr);
        h_left:   assert (left <= 8'(N) && (left != 8'(N) || !rd_v));
        h_trdy:   assert (!pl_trdy || (!want && left == '0 && !rd_v));
        h_exp:    assert (!run || (left != '0 || rd_v ? exp == rd_num : want || exp == nxt));
        h_head:   assert (!s_v || (s_num != 8'd0 && steps(newest, s_num) < 9'(N)));
        h_new:    assert (!s_new || (s_v && s_num == newest && s_addr == ad_t'(wr_ptr - ad_t'(1))));
        h_data:   assert (!(s_v && in && s_num == m_num) || s_bit == m_bit);
        h_tmo:    assert (16'(tmo) <= T && (!run || 16'(tmo) <= calm));
`endif
    end
endmodule
bind ucie_adapter_tx adapter_tx_props #(.RETRY_LG(RETRY_LG), .REPLAY_TMO(REPLAY_TMO)) u_props (
    .*, .tmo(16'(tmo)), .lp_bit(lp_data[16]), .s_bit(s_d[0]));

`ifdef PINS
// The two places at the pins: every flit that the header stage sends stands there in its turn, unchanged, until the PHY has taken
// it (stream.sv). Every part of the flit has a pointer of its own; one bit of each part is followed, the others go the same way.
// When the link goes down everything is dropped: that is a reset for the checker, too.
module adapter_pins_props import ucie_adapter_pkg::*; #(parameter int PARTS = 16) (
    input wire                      clk, rst_n, run, go, send, r_pl_trdy, r_lp_valid, quiet, k_v, o_in,
    input wire [FLIT_W-1:0]         f_d, r_lp_data,
    input wire [PARTS-1:0]          o_at,
    input wire [1:0][FLIT_W-1:0]    o_d
);
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    logic [15:0]       held, ahead;
    logic              m_v;
    logic [PARTS-1:0]  m_d, d_in, d_out;
    logic [1:0][PARTS-1:0] d_at;
    for (genvar p = 0; p < PARTS; p++) begin : part
        localparam int AT = p * (FLIT_W / PARTS);
        assign {d_in[p], d_out[p], d_at[1][p], d_at[0][p]} = {f_d[AT], r_lp_data[AT], o_d[1][AT], o_d[0][AT]};
    end
    stream_check #(.W(PARTS), .MAX(2)) u_s (
        .clk, .rst_n(rst_n && run), .i_valid(send), .i_ready(go), .o_valid(r_lp_valid), .o_ready(r_pl_trdy), .i_data(d_in), .o_data(d_out),
        .held, .m_v, .ahead, .m_d);
    always @(posedge clk) if (seen && rst_n) begin
        a_quiet: assert (quiet == !r_lp_valid && (!quiet || !run || held == '0));       // quiet: nothing is left in here
        a_flow:  assert (!run || go || held == 16'd2);                                  // takes a flit whenever there is room
        h_place: assert (o_at == {PARTS{o_at[0]}} && (o_in == o_at[0]) == k_v && (r_lp_valid || !k_v));
        h_held:  assert (!run || held == 16'(r_lp_valid) + 16'(k_v));
        h_data:  assert (!(run && m_v) || d_at[ahead == '0 ? o_at[0] : !o_at[0]] == m_d);
    end
endmodule
bind ucie_adapter_tx adapter_pins_props #(.PARTS(PARTS)) u_pins (.*);
`endif
`default_nettype wire
