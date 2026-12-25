// core_dies for the real flash channel: the model of the core dies of the other benches (tb/hbf_boot/nand_full.sv), delivered
// without data. What the tests want to know about the channel is looked up inside the die.
`default_nettype none
module core_dies #(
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
    output logic [11:0][15:0]           events
);
    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .TDL(8), .NBLK(NBLK)) u_nand (
        .clk, .rst_n(power), .cfg_tr(16'd300), .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_tprog(32'd3000), .cfg_ters(32'd5000), .cfg_rber(32'd400_000),
        .cfg_shift_pm(10'd0), .cfg_shift_max(3'd3), .cfg_bad_page('1), .cfg_pfail_pm(10'd0), .cfg_stall_pm(10'd100), .cfg_use_mem(1'b0), .cfg_new(1'b1),
        .cfg_fbad_pm(10'd0), .cfg_trst_up(32'd200), .cfg_trst(32'd200), .bk_valid(1'b0), .bk_op(3'd0), .bk_page('0), .bk_beat('0), .bk_data('0), .bk_q(), .bk_next(),
        .nr_ready, .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail, .nd_valid, .nd_plane, .nd_beat, .nd_free,
        .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data, .senses(), .opens(), .sense_ns());
    if (CHAN == 0) begin : supply               // the RAMs of all channels forget
        always_comb hbf_top_env::dark = !power;
    end

    logic up, up_q;
    assign up       = tb_die.u_die.channel[CHAN].u_ch.rst_ch_n;
    assign run      = tb_die.u_die.channel[CHAN].u_ch.c_run;
    assign fatal    = tb_die.u_die.channel[CHAN].u_ch.c_fatal;
    assign shst     = tb_die.u_die.channel[CHAN].u_ch.c_shst;
    assign in_reset = !up;
    assign en       = run;                      // the test asks the register
    initial begin up_q = 1'b0; starts = '0; events = '0; was_cold = 1'b1; end
    always_ff @(posedge clk) begin
        up_q <= up;
        if (up && !up_q) begin
            starts   <= starts + 1'b1;
            was_cold <= tb_die.u_die.channel[CHAN].u_ch.c_cold;
        end
        if (up && tb_die.u_die.channel[CHAN].u_ch.lk_event_valid)
            events[tb_die.u_die.channel[CHAN].u_ch.lk_event_code] <= events[tb_die.u_die.channel[CHAN].u_ch.lk_event_code] + 1'b1;
    end
    assign chan = 16'(CHAN);
    assign {wrong, n_reads, n_writes, n_wbeats, flushed} = '0;
endmodule
`default_nettype wire
