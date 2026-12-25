// hbf_boot_dat: the part of hbf_boot that stands beside hbf_cmd: the wide register for two words to be programmed, the
// commands while they wait for their turn, and the choice of the two planes that hbf_boot has to do with. It does what the messages
// of hbf_boot say (bl_op_t in hbf_boot_pkg) and decides nothing.
//
// Words that are read stay where they arrive, in the registers of hbf_rd_core at the pins, until the next ones come: bq_sel asks
// for 72 cells of them, bq_data has them BQ_LAT cycles later.
`default_nettype none
module hbf_boot_dat
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int BQ_LAT = 2                    // cycles from bq_sel to bq_data here, 2 or more
) (
    input  wire                             clk,
    input  wire                             rst_n,
    // hbf_boot
    input  wire                             bl_v,
    input  wire  bl_op_t                    bl_op,
    input  wire  [PC_W-1:0]                 bl_d,
    output logic                            bu_ack,     // one cycle
    output logic [1:0]                      bu_left,    // planes whose command has not been taken yet
    output logic                            bu_v,       // eight in a row, the first cells of the word first
    output logic [PC_W-1:0]                 bu_d,
    output logic [1:0]                      bu_idle,    // np_*, nr_ready of the two planes
    output logic [1:0]                      bu_data,
    output logic [1:0]                      bu_fail,
    output logic [1:0]                      bu_rdy,
    output logic                            bu_calm,    // all planes of the channel are idle
    // hbf_cmd
    output logic [1:0]                      bc_valid,
    input  wire  [1:0]                      bc_ready,
    output logic [1:0][2:0]                 bc_op,
    output logic [1:0][PL_LG-1:0]           bc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     bc_row,
    output logic [1:0][2:0]                 bc_lvl,
    output logic [1:0]                      bd_valid,
    output logic [1:0][PL_LG-1:0]           bd_plane,
    output logic [1:0][4:0]                 bd_beat,
    output logic [1:0]                      bd_free,
    output logic [1:0]                      bi_valid,
    input  wire  [1:0]                      bi_ready,
    output logic [1:0][PL_LG-1:0]           bi_plane,
    output logic [1:0][4:0]                 bi_beat,
    output logic [2*CW_W-1:0]               bi_data,    // the same for both
    input  wire  [(1<<PL_LG)-1:0]           np_idle,    // np_idle_o of hbf_cmd
    // core dies
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    input  wire  [1:0]                      nr_ready,
    input  wire  [1:0]                      nq_valid,   // its data have arrived in hbf_rd_core
    // hbf_rd_core
    output logic [4:0]                      bq_sel,     // {channel, word, piece of 72 cells}
    input  wire  [PC_W-1:0]                 bq_data
);
    logic                   q_v, look, ask, get;
    bl_op_t                 q_op;
    logic [PC_W-1:0]        q_d;
    bl_msg_t                m, c;               // a message; the operation that goes on
    logic [4:0]             bn;                 // the beat that goes to the core dies next
    logic [2:0]             n;
    logic [BQ_LAT:0]        way;                // pieces between bq_sel and bq_data
    wire                    c_end = bc_valid != '0 && (bc_valid & ~bc_ready) == '0;
    wire                    i_end = bi_valid != '0 && (bi_valid & ~bi_ready) == '0;
    wire                    a_end = ask && (nq_valid & c.side) != '0;
    assign m       = bl_msg_t'(q_d[$bits(bl_msg_t)-1:0]);
    assign bu_left = bc_valid;
    assign bq_sel  = {c.side[1], c.word, n};

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            q_v      <= 1'b0;
            look     <= 1'b0;
            ask      <= 1'b0;
            get      <= 1'b0;
            way      <= '0;
            bc_valid <= '0;
            bd_valid <= '0;
            bi_valid <= '0;
            bu_ack   <= 1'b0;
        end else begin
            q_v      <= bl_v;
            look     <= q_v && q_op == BL_LOOK;
            bu_ack   <= look || c_end || i_end || a_end;
            bc_valid <= bc_valid & ~bc_ready;
            bi_valid <= bi_valid & ~bi_ready;
            bd_valid <= '0;
            if (a_end)     ask <= 1'b0;
            if (n == '1)   get <= 1'b0;
            if (q_v) case (q_op)
                BL_LOOK: begin
                    bc_valid <= '0;
                    bi_valid <= '0;
                    ask      <= 1'b0;
                end
                BL_CMD:  bc_valid <= m.side;
                BL_ASK:  begin
                    bd_valid <= m.side;
                    ask      <= 1'b1;
                end
                BL_GET:  get      <= 1'b1;
                BL_LAST: bi_valid <= c.side;
                default: ;
            endcase
            way <= {way[BQ_LAT-1:0], get};
        end
    assign bu_v = way[BQ_LAT];

    always_ff @(posedge clk) begin
        q_op <= bl_op;
        q_d  <= bl_d;
        if (q_v && !(q_op inside {BL_PUT, BL_LAST})) c <= m;
        if (q_v && q_op inside {BL_PUT, BL_LAST})    bi_data <= {q_d, bi_data[2*CW_W-1:PC_W]};
        if (look)       bn <= '0;
        else if (i_end) bn <= bn + 1'b1;
        n    <= get ? n + 1'b1 : '0;
        bu_d <= bq_data;
        for (int k = 0; k < 2; k++) begin
            bu_idle[k] <= np_idle[{c.pair[PL_LG-2:0], 1'(k)}];
            bu_data[k] <= np_data[{c.pair[PL_LG-2:0], 1'(k)}];
            bu_fail[k] <= np_fail[{c.pair[PL_LG-2:0], 1'(k)}];
        end
        bu_rdy  <= nr_ready;
        bu_calm <= np_idle == '1;
    end
    for (genvar k = 0; k < 2; k++) begin : g_side
        assign bc_op[k]    = c.op;
        assign bc_plane[k] = {c.pair[PL_LG-2:0], 1'(k)};
        assign bc_row[k]   = {c.blk, c.page[BLK_LG-1:0]};
        assign bc_lvl[k]   = c.lvl;
        assign bd_plane[k] = bc_plane[k];
        assign bd_beat[k]  = c.beat;
        assign bd_free[k]  = c.free;
        assign bi_plane[k] = bc_plane[k];
        assign bi_beat[k]  = bn;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_one: assert property (@(posedge clk) disable iff (!rst_n) q_v && q_op != BL_LOOK |-> !ask && !get && bc_valid == '0 && bi_valid == '0)
        else $error("a message before the answer to the last one");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
