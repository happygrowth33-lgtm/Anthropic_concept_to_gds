// weight_stage: keeps the flash stream moving while the tokens are not there yet.
//
// All experts of a layer are read from flash in a fixed order, long before the
// router has decided which tokens want them. When a group of weights reaches the
// head of the stream there are two cases:
//   tokens ready      -> straight to MAC tile A ("live")
//   tokens not ready  -> into a ring in HBM, and to MAC tile B once they are ("staged")
// Two small tiles instead of one large one: an expert of M4 meets about ten tokens
// of 128 requests, so rows are plentiful, and staged weights catch up at the speed
// of HBM instead of waiting for gaps in the live stream.
//
// A part is the gate+up half or the down half of one expert, as laid out in flash.
// Groups of a part are independent of each other and are staged one by one.
//
// A tile has few rows, and some experts are wanted by more tokens than that. Their
// tokens come in lots (tk_last = 0: there is another one). The weights of such a part
// always go into the ring, on their way to tile A as well, and are fetched once more
// for every further lot. A slot takes its next lot when all groups are launched for the one
// before (nx_valid, or tk_ready). A part that no token wants (one lot of zero tokens) passes
// by at link speed.
// The ring must hold two experts, or parts with several lots can block each other.
//
// Space that HBM has left can hold some experts for good. They have no place in the
// stream: once the tokens of such a part are there it is given to tile B as a job
// (rj_*), which is read when no group in the ring can be used. The ring is the words
// 0 to 2**HA_W - 1 of HBM, whatever cfg_ring says; resident parts start at 2**HA_W.
//
// HBM serves two masters. A write for the layer that is being computed goes first,
// because the live stream waits behind it. A write for a later layer gives way to
// the reads of the older one: its tokens cannot come before those reads are done.
// Without this rule a slow HBM never empties the ring, every weight takes the detour
// and the stream falls below the speed it has without HBM.
//
// HBM port: a read that is accepted after a write to the same address returns the new data. The memory may take no writes
// for hundreds of cycles and go on with reads, so no word is asked for while its write still waits at the port.
//
// The decisions are taken in weight_stage_ctl, a hard macro of the layout. Here are the words themselves.
`default_nettype none
module weight_stage #(
    parameter int PART_LG = 7,                  // parts between flash request and release; 64 hold a layer of 96 experts back (176 instead of 192 GB/s)
    parameter int HA_W    = 20,                 // ring size, 256-byte words: 2**20 = 256 MiB per channel, half a layer of M4
    parameter int FIFO_LG = 9,                  // buffer behind HBM, 256-byte words, at least latency x rate
    parameter int XA_W    = 11,
    parameter int HM_W    = HA_W,               // HBM address, 256-byte words; more than HA_W with resident parts
    parameter int TAG_W   = PART_LG + 2         // name of a lot, given with its tokens
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_stage,      // 0: the stream waits for its tokens
    input  wire  [HA_W:0]       cfg_ring,       // how full the ring may get. It limits the fill, not the addresses: all 2**HA_W words belong to it
    input  wire  [1:0][5:0]     cfg_grps,       // [0] gate+up, [1] down: groups on this channel
    input  wire                 cfg_s32,        // 0: a scale per 16 weights, 1: per 32
    input  wire  [1:0][6:0]     cfg_units,      // inputs / 128, nine beats each; with cfg_s32 inputs / 256, 17 beats
    input  wire  [1:0][5:0]     cfg_pad,        // beats that fill the last flash page

    // Parts in stream order. A slot number names a part up to the release of its last group to a tile. The tile
    // still computes then, and the slot may already belong to a new part: results are named by tk_tag, not by the slot.
    input  wire                 pt_valid,
    output logic                pt_ready,
    input  wire                 pt_kind,
    input  wire  [1:0]          pt_layer,       // layer number modulo 4
    output logic [PART_LG-1:0]  pt_slot,
    // the tokens of a part are there: how many, and where their activations start
    input  wire                 tk_valid,
    output logic                tk_ready,       // the slot still works on another lot
    input  wire  [PART_LG-1:0]  tk_slot,
    input  wire  [TAG_W-1:0]    tk_tag,         // comes back with the results
    input  wire  [6:0]          tk_tok,         // 0: nobody wants this part
    input  wire  [XA_W-1:0]     tk_x,
    input  wire                 tk_last,        // no further lot
    output logic                nx_valid,       // all groups are launched for the lot: the next one may come
    output logic [PART_LG-1:0]  nx_slot,
    // a resident part with one lot of tokens; held until it is taken
    input  wire                 rj_valid,
    output logic                rj_ready,
    input  wire  [TAG_W-1:0]    rj_tag,         // comes back with the results
    input  wire                 rj_kind,
    input  wire  [1:0]          rj_layer,
    input  wire  [HM_W-1:0]     rj_addr,
    input  wire  [6:0]          rj_tok,
    input  wire  [XA_W-1:0]     rj_x,

    // weights from flash, 4 lanes x 64 bytes
    input  wire                 i_valid,
    output logic                i_ready,
    input  wire  [2047:0]       i_data,
    output logic                ev_part,        // a part has come from flash completely

    // HBM: 256-byte words, reads return in order
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HM_W-1:0]     hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HM_W-1:0]     hr_addr,
    input  wire                 hd_valid,

    // buffer behind HBM, outside: hd_data goes in, the weights of tile B come out
    output logic                fb_we,
    output logic [FIFO_LG-1:0]  fb_waddr,
    output logic                fb_re,
    output logic [FIFO_LG-1:0]  fb_raddr,

    // MAC tiles: [0] A, live weights; [1] B, weights from HBM
    output logic [1:0]                sg_valid,
    input  wire  [1:0]                sg_ready,
    output logic [1:0][TAG_W:0]       sg_tag,   // {0, tk_tag} or {1, rj_tag}
    output logic [1:0][5:0]           sg_grp,
    output logic [1:0][6:0]           sg_units,
    output logic [1:0][XA_W-1:0]      sg_x,
    output logic [1:0][6:0]           sg_tok,
    output logic [1:0]                w_valid,
    input  wire  [1:0]                w_ready,
    output logic [2047:0]             w_data,   // of tile A
    input  wire  [1:0]                y_room    // there is a place for the results of one more group
);
    logic wa_put, wa_room, wb_pop, hw_load, ev_all;
    logic [1:0] cfg_ahead;
    assign {cfg_ahead, ev_all} = '0;             // no other channels here
`ifdef HARD_MACROS
    weight_stage_ctl u_ctl (.*);                // its own numbers are those of the product
`else
    weight_stage_ctl #(.PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .XA_W(XA_W), .HM_W(HM_W), .TAG_W(TAG_W)) u_ctl (.*);
`endif

    // tile A: two places, so that neither side sees the other one's ready in the same cycle
    eng_fifo #(.W(2048), .LG(1)) u_a (.clk, .rst_n, .i_valid(wa_put), .i_ready(wa_room), .i_data, .o_valid(w_valid[0]), .o_ready(w_ready[0]), .o_data(w_data));
    always_ff @(posedge clk) if (hw_load) hw_data <= i_data;

    // tile B: the output of the RAM is the word at the tile. Places are given away in the control, with the request.
    npu_ramfifo #(.LG(FIFO_LG)) u_b (.clk, .rst_n, .put(hd_valid), .waddr(fb_waddr), .re(fb_re), .raddr(fb_raddr),
                                  .valid(w_valid[1]), .ready(w_ready[1]));
    assign fb_we = hd_valid;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) wb_pop <= 1'b0;
        else        wb_pop <= w_valid[1] && w_ready[1];
endmodule
`default_nettype wire
