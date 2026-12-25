// core_dies for the stand-in of the flash channel (channel_light.sv). There are no core dies: the pins carry the settings
// to the channel and its state back, so a channel that is wired to the pins of another one is found.
`default_nettype none
module core_dies
    import channel_light_pkg::*;
#(
    parameter int NCH    = 1,
    parameter int CHAN   = 0,
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 10,
    parameter int NBLK   = 1                    // physical blocks of a plane
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         power,
    // settings of the stand-in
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
    chan_cfg_t cfg;
    chan_sts_t sts;
    assign cfg = '{supply: power, irq: irq, unit: unit, hang: hang, silent: silent, broken: broken, rate: rate, prog: prog, lat: lat, boot: boot,
                   chan: 16'(CHAN)};
    assign nq_data[0] = 1152'(cfg);
    assign nq_data[1] = 1152'(16'hC0DE ^ 16'(CHAN));
    assign {nc_ready, nr_ready, np_idle, np_data, np_fail, nq_valid} = {4'hF, {(1 << PL_LG){1'b1}}, {(2 << PL_LG){1'b0}}, 2'b00};
    assign sts = chan_sts_t'(ni_data[0][$bits(chan_sts_t)-1:0]);
    assign {run, fatal, en, in_reset, was_cold, shst}                                 = {sts.run, sts.fatal, sts.en, sts.in_reset, sts.was_cold, sts.shst};
    assign {starts, chan, wrong, n_reads, n_writes, n_wbeats, flushed, events} =
           {sts.starts, sts.chan, sts.wrong, sts.n_reads, sts.n_writes, sts.n_wbeats, sts.flushed, sts.events};
    always_ff @(posedge clk) if (rst_n) begin
        a_pins: assert (ni_data[1][15:0] == (16'hC0DE ^ 16'(CHAN)) && nc_row[1] == (7 + BLK_LG)'(CHAN));
    end
endmodule
`default_nettype wire
