// ucie_adapter_tx against the version before (props/ref): the same at every pin in every cycle, data where their valid bit is 1.
//
// Both get the same inputs, all of them open. The buffer stands outside: what the two ask of it and write into it is the same, so it
// gives the same to both. The CRC of the payload is cut (proofs.py, `cut`): any function of the payload, the same one in both.
`default_nettype none
module adapter_eq
    import ucie_adapter_pkg::*;
#(
    parameter int RETRY_LG     = 6,
    parameter int REPLAY_TMO   = 375,
    parameter int REPLAY_TRIES = 4
) (
    input wire               clk, rst_n,
    input wire               lp_valid, lp_irdy, r_pl_trdy, tx_en, fdi_open, num_in_crc, rx_nak, rx_due, ack_v, ack_nak,
    input wire [FLIT_W-1:0]  lp_data,
    input wire [7:0]         rx_last, ack_num,
    input wire [KEEP_W-1:0]  ram_rdata
);
    typedef struct packed {logic pl_trdy, r_lp_valid, quiet, give_up, progress, ack_sent, ram_we, ram_re, ev_new, ev_out, ev_again, ev_nop, ev_replay;} pins_t;
    pins_t                      n, o;                   // of the new one, of the old one
    logic [1:0][FLIT_W-1:0]     r_lp_data;
    logic [1:0][RETRY_LG-1:0]   ram_waddr, ram_raddr;
    logic [1:0][KEEP_W-1:0]     ram_wdata;

    ucie_adapter_tx #(.RETRY_LG(RETRY_LG), .REPLAY_TMO(REPLAY_TMO), .REPLAY_TRIES(REPLAY_TRIES)) u_new (
        .*, .pl_trdy(n.pl_trdy), .r_lp_valid(n.r_lp_valid), .quiet(n.quiet), .give_up(n.give_up), .progress(n.progress), .ack_sent(n.ack_sent),
        .ram_we(n.ram_we), .ram_re(n.ram_re), .ev_new(n.ev_new), .ev_out(n.ev_out), .ev_again(n.ev_again), .ev_nop(n.ev_nop), .ev_replay(n.ev_replay),
        .r_lp_data(r_lp_data[1]), .ram_waddr(ram_waddr[1]), .ram_raddr(ram_raddr[1]), .ram_wdata(ram_wdata[1]));
    ucie_adapter_tx_ref #(.RETRY_LG(RETRY_LG), .REPLAY_TMO(REPLAY_TMO), .REPLAY_TRIES(REPLAY_TRIES)) u_old (
        .*, .pl_trdy(o.pl_trdy), .r_lp_valid(o.r_lp_valid), .quiet(o.quiet), .give_up(o.give_up), .progress(o.progress), .ack_sent(o.ack_sent),
        .ram_we(o.ram_we), .ram_re(o.ram_re), .ev_new(o.ev_new), .ev_out(o.ev_out), .ev_again(o.ev_again), .ev_nop(o.ev_nop), .ev_replay(o.ev_replay),
        .r_lp_data(r_lp_data[0]), .ram_waddr(ram_waddr[0]), .ram_raddr(ram_raddr[0]), .ram_wdata(ram_wdata[0]));

    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    // The wide vectors are compared in 16 parts: many small questions are easier for a solver than one large one.
    localparam int P = 16, PW = FLIT_W / P;
    logic [P-1:0]               same_d;
    wire  [1:0][FLIT_W-1:0]     sd = {FLIT_W'(u_new.s_d), FLIT_W'(u_old.s_d)}, wd = {FLIT_W'(ram_wdata[1]), FLIT_W'(ram_wdata[0])};
    for (genvar p = 0; p < P; p++) begin : part
        wire at = u_new.o_at[0];
        assign same_d[p] = sd[1][p*PW +: PW] == sd[0][p*PW +: PW];
        always @(posedge clk) if (seen && rst_n) begin
            a_rdi:   assert (!n.r_lp_valid || r_lp_data[1][p*PW +: PW] == r_lp_data[0][p*PW +: PW]);
            a_store: assert (!n.ram_we || wd[1][p*PW +: PW] == wd[0][p*PW +: PW]);
            h_data:  assert (!u_new.s_v || same_d[p]);
            h_first: assert (!n.r_lp_valid || u_new.o_d[at][p*PW +: PW] == u_old.o_d[at][p*PW +: PW]);
            h_secnd: assert (!u_new.k_v || u_new.o_d[!at][p*PW +: PW] == u_old.o_d[!at][p*PW +: PW]);
        end
    end
    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        r_crc: assume (same_d != '1 || {u_new.t0, u_new.t1} == {u_old.t0, u_old.t1});
        if (seen && rst_n) begin
            // the pins
            a_pins:  assert (n == o);
            a_write: assert (!n.ram_we || (ram_waddr[1] == ram_waddr[0] && ram_wdata[1][KEEP_W-1:PAY_W] == ram_wdata[0][KEEP_W-1:PAY_W]));
            a_read:  assert (!n.ram_re || ram_raddr[1] == ram_raddr[0]);
            // why pl_trdy may stand for take: the header stage is free then, and nothing comes from the buffer
            a_free:  assert (!n.pl_trdy || (u_new.go && !u_new.rd_take));
            c_differ: cover (same_d == '0);
            c_sent:   cover (n.r_lp_valid && u_new.k_v);
            // helps the induction: the registers are the same, those of the header stage while it holds a flit, the places at the pins while in use
            h_free:  assert (!n.pl_trdy || (!u_new.rd_v && !u_new.k_v));
            h_num:   assert ({u_new.run_q, u_new.nxt, u_new.newest, u_new.ackd, u_new.cnt, u_new.wr_ptr} == {u_old.run_q, u_old.nxt, u_old.newest, u_old.ackd, u_old.cnt, u_old.wr_ptr});
            h_rep:   assert ({u_new.want, u_new.left, u_new.rd_v, u_new.tmo, u_new.since} == {u_old.want, u_old.left, u_old.rd_v, u_old.tmo, u_old.since});
            h_ptr:   assert ((u_new.left == '0 || u_new.rd_ptr == u_old.rd_ptr) && ((u_new.left == '0 && !u_new.rd_v) || u_new.rd_num == u_old.rd_num));
            h_stage: assert ({u_new.s_v, u_new.s_new, u_new.s_rep, u_new.s_expl, u_new.fresh, u_new.alt, u_new.sent_num} == {u_old.s_v, u_old.s_new, u_old.s_rep, u_old.s_expl, u_old.fresh, u_old.alt, u_old.sent_num});
            h_new:   assert (!u_new.s_new || u_new.s_v);
            h_flit:  assert (!u_new.s_v || {u_new.s_num, u_new.s_addr, u_new.s_crc} == {u_old.s_num, u_old.s_addr, u_old.s_crc});
            h_out:   assert ({u_new.k_v, u_new.o_in, u_new.o_at} == {u_old.k_v, u_old.o_in, u_old.o_at});
            h_place: assert (u_new.o_at == {16{u_new.o_at[0]}} && (u_new.o_in == u_new.o_at[0]) == u_new.k_v && (n.r_lp_valid || !u_new.k_v));
        end
    end
endmodule
`default_nettype wire
