// core_dies for the real flash channel: the model of the core dies of the other benches (tb/hbf_boot/nand_full.sv), delivered
// without data. What the tests want to know about the channel is looked up inside the die.
`default_nettype none
module core_dies #(
`ifdef CONNECTED
    parameter int STACK_ID = 0,
`endif
    parameter int NCH    = 1,                   // channels of the die, for the place of this one in it
    parameter int CHAN   = 0,
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 4,
    parameter int NBLK   = 7                    // physical blocks of a plane
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         power,
    // settings of the stand-in, without effect here
    input  wire                         irq, hang, silent, broken, unit,
    input  wire  [15:0]                 rate, prog, lat, boot,
    // pins of the core dies of this channel
    input  wire  [1:0]                  nc_valid,
    output logic [1:0]                  nc_ready,
    input  wire  [1:0][2:0]             nc_op, nc_lvl,
    input  wire  [1:0][PL_LG-1:0]       nc_plane,
    input  wire  [1:0][6+BLK_LG:0]      nc_row,
    output logic [1:0]                  nr_ready,
    output logic [(1<<PL_LG)-1:0]       np_data, np_idle, np_fail,
    input  wire  [1:0]                  nd_valid, nd_free,
    input  wire  [1:0][PL_LG-1:0]       nd_plane,
    input  wire  [1:0][4:0]             nd_beat,
    output logic [1:0]                  nq_valid,
    output logic [1:0][1151:0]          nq_data,
    input  wire  [1:0]                  ni_valid,
    input  wire  [1:0][PL_LG-1:0]       ni_plane,
    input  wire  [1:0][4:0]             ni_beat,
    input  wire  [1:0][1151:0]          ni_data,
    // state of the channel
    output logic                        run, fatal, en, in_reset, was_cold,
    output logic [1:0]                  shst,
    output logic [15:0]                 starts, chan, wrong,
    output logic [31:0]                 n_reads, n_writes, n_wbeats, flushed,
    output logic [12:0][15:0]           events
);
    // The core dies do not see a reset of the base die: a command that waits at their pins at that moment stays until it is taken.
    localparam int C_W = 6 + PL_LG + 7 + BLK_LG;
    logic [1:0]          m_valid, m_ready, h_valid;
    logic [1:0][C_W-1:0] cmd, m_cmd, h_cmd;
    logic [1:0][2:0]     m_op, m_lvl;
    logic [1:0][PL_LG-1:0]  m_plane;
    logic [1:0][6+BLK_LG:0] m_row;
    initial h_valid = '0;
    for (genvar i = 0; i < 2; i++) begin : hold
        assign cmd[i]      = {nc_op[i], nc_lvl[i], nc_plane[i], nc_row[i]};
        assign m_cmd[i]    = h_valid[i] ? h_cmd[i] : cmd[i];
        assign m_valid[i]  = nc_valid[i] || h_valid[i];
        assign nc_ready[i] = m_ready[i] && (!h_valid[i] || cmd[i] == h_cmd[i]);
        assign {m_op[i], m_lvl[i], m_plane[i], m_row[i]} = m_cmd[i];
        always @(posedge clk) begin
            h_valid[i] <= power && m_valid[i] && !m_ready[i];
            h_cmd[i]   <= m_cmd[i];
        end
    end
    nand_full #(
`ifdef CONNECTED
`ifndef DISTRIBUTED
        .STACK_ID(STACK_ID), .MEM_LG(18), .SCR(1),
`endif
`endif
        .PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(8), .NBLK(NBLK)) u_nand (
        .clk, .rst_n(power), .cfg_tr(16'd300), .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_tprog(32'd3000), .cfg_ters(32'd5000),
`ifdef CONNECTED
`ifdef DISTRIBUTED
        .cfg_rber('0), .cfg_use_mem(1'b0), .cfg_new(1'b1),
`else
        .cfg_rber('0), .cfg_use_mem(1'b1), .cfg_new(1'b0),
`endif
`else
        .cfg_rber(32'd400_000), .cfg_use_mem(1'b0), .cfg_new(1'b1),
`endif
        .cfg_shift_pm(10'd0), .cfg_shift_max(3'd3), .cfg_bad_page('1), .cfg_pfail_pm(10'd0), .cfg_stall_pm(10'd100),
        .cfg_fbad_pm(10'd0), .cfg_trst_up(32'd200), .cfg_trst(32'd200), .bk_valid(1'b0), .bk_op(3'd0), .bk_page('0), .bk_beat('0),
        .bk_data('0), .bk_q(), .bk_next(),
        .nr_ready, .nc_valid(m_valid), .nc_ready(m_ready), .nc_op(m_op), .nc_plane(m_plane), .nc_row(m_row), .nc_lvl(m_lvl),
        .np_data, .np_idle, .np_fail, .nd_valid, .nd_plane, .nd_beat, .nd_free,
        .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data, .senses(), .opens(), .sense_ns());
    // where channel CHAN stands in hbf_base_die: side, pair, strip, counted from the middle
    localparam int LEFT = NCH / 2, K = CHAN < LEFT ? LEFT - 1 - CHAN : CHAN - LEFT, SIDE = CHAN < LEFT ? 0 : 1, J = K / 2 % 2 == 0 ? 1 - K % 2 : K % 2;
    logic up, up_q, cold;
`ifdef HBF_STACK                                // the channel is a block of its own: what the die level hears from it
    // For the simulator such a block hands its clock on together with its new data and not before them. Registers behind it that use this clock,
    // hbf_die_chain, would take every value a cycle too early and lose or double commands. They get the clock of the strip from here; passed_clock
    // sees that it is the same one.
    initial force tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.pins_clk = {2{clk}};
    assign up       = tb_die.u_die.u_aon.ch_rst_n[CHAN];
    assign run      = tb_die.u_die.u_aon.run[CHAN];
    assign fatal    = tb_die.u_die.u_aon.fatal[CHAN];
    assign shst     = {tb_die.u_die.u_aon.stopped[CHAN], 1'b0};
    assign cold     = tb_die.u_die.u_aon.cold[CHAN];
    assign events   = '0;
`else
    if (CHAN == 0) begin : supply               // the RAMs of all channels forget
        always_comb hbf_top_env::dark = !power;
    end
    assign up       = tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.rst_ch_n;
    assign run      = tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.c_run;
    assign fatal    = tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.c_fatal;
    assign shst     = tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.c_shst;
    assign cold     = tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.c_cold;
    initial events = '0;
    always @(posedge clk) if (up && tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.lk_event_valid)
        events[tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.lk_event_code] <=
            events[tb_die.u_die.side[SIDE].pair[K/2].strip[J].ch.u_ch.lk_event_code] + 1'b1;
`endif
    assign in_reset = !up;
    assign en       = run;                      // the test asks the register
    initial begin up_q = 1'b0; starts = '0; was_cold = 1'b1; end
    always @(posedge clk) begin
        up_q <= up;
        if (up && !up_q) begin
            starts   <= starts + 1'b1;
            was_cold <= cold;
        end
    end
    assign chan = 16'(CHAN);
    assign {wrong, n_reads, n_writes, n_wbeats, flushed} = '0;
endmodule

// The clock that a strip hands on to the registers in front of the core dies has at every edge the level of its own.
module passed_clock (
    input wire       clk,
    input wire [1:0] pins_clk
);
    a_low:  assert property (@(posedge clk) pins_clk == 2'b00);
    a_high: assert property (@(negedge clk) pins_clk == 2'b11);
endmodule
bind hbf_base_die_ch passed_clock u_passed_clock (.clk(lclk), .pins_clk);
`default_nettype wire
