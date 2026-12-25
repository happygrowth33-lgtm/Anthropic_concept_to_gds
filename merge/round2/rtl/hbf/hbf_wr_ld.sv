// hbf_wr_ld: takes a complete page from the data memory to its plane, and gives the write commands to hbf_cmd.
//
//   data memory (two beats) -> XOR with the pattern of the place (hbf_scr) -> two encoders -> I/O latch of the plane (wi_*)
//   behind the last pair: PROG, into the list of commands of the channel; erases of hbf_wr_pln go into the same lists
//
// One pair of beats per cycle for both core-die channels, so a page takes 32 cycles; the next load may be waiting and
// starts without a gap. A place for its PROG is kept in the list from the moment it is accepted, so a program never
// waits behind data that are already in the latch.
`default_nettype none
module hbf_wr_ld
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int UN_LG  = 6,
    parameter int RL     = 1                    // cycles from dm_re to dm_rdata
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            idle,

    // hbf_wr_pln: load this page and program it
    input  wire                             ld_valid,
    output logic                            ld_ready,
    input  wire  [UN_LG-1:0]                ld_unit,
    input  wire  [PL_LG-1:0]                ld_plane,
    input  wire  [BLK_LG-1:0]               ld_pg,
    input  wire  [PB_W-1:0]                 ld_phys,
    output logic [1:0]                      ld_room,        // per channel: ld_ready will be 1
    // hbf_wr_pln: erase this block; never in the same cycle as ld_valid
    input  wire                             ec_valid,
    output logic                            ec_ready,
    output logic [1:0]                      ec_room,        // per channel: ec_ready will be 1, at the latest a cycle later
    input  wire  [PL_LG-1:0]                ec_plane,
    input  wire  [PB_W-1:0]                 ec_phys,

    // data memory, RL cycles
    output logic                            dm_re,
    output logic [UN_LG+4:0]                dm_raddr,       // {page, pair of beats}
    input  wire  [1:0][511:0]               dm_rdata,       // odd beat above

    // hbf_cmd
    output logic [1:0]                      wc_valid,
    input  wire  [1:0]                      wc_ready,
    output logic [1:0][2:0]                 wc_op,
    output logic [1:0][PL_LG-1:0]           wc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     wc_row,
    output logic [1:0]                      wi_valid,
    output logic [1:0][PL_LG-1:0]           wi_plane,
    output logic [1:0][4:0]                 wi_beat,
    output logic [2*CW_W-1:0]               wi_data         // for both channels: a pair of beats belongs to one of them
);
    localparam int CL_LG = 2;                               // commands per channel that wait for hbf_cmd
    localparam int ROW_W = PB_W + BLK_LG;
    typedef struct packed {
        logic [UN_LG-1:0]   unit;
        logic [PL_LG-1:0]   plane;
        logic [PB_W-1:0]    phys;
        logic [BLK_LG-1:0]  pg;
    } job_t;
    typedef struct packed {
        logic               last;
        logic [4:0]         pair;
        logic [PL_LG-1:0]   plane;
        logic [PB_W-1:0]    phys;
        logic [BLK_LG-1:0]  pg;
    } tag_t;

    // ------------------------------------------------------------ loads
    job_t       cur, nxt;
    logic       cur_v, nxt_v, ld_go;
    logic [4:0] pair;
    logic [1:0] room;                                       // the list of the channel has a place that nobody has
    assign ld_room  = nxt_v ? '0 : room;
    assign ld_ready = ld_room[ld_plane[0]];
    assign ld_go    = nxt_v && (!cur_v || pair == 5'd31);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cur_v <= 1'b0;
            nxt_v <= 1'b0;
            pair  <= '0;
        end else begin
            if (ld_go)                       cur_v <= 1'b1;
            else if (cur_v && pair == 5'd31) cur_v <= 1'b0;
            nxt_v <= (ld_valid && ld_ready) || (nxt_v && !ld_go);
            if (cur_v) pair <= pair + 1'b1;
        end
    always_ff @(posedge clk) begin
        if (ld_valid && ld_ready) nxt <= '{unit: ld_unit, plane: ld_plane, phys: ld_phys, pg: ld_pg};
        if (ld_go)                cur <= nxt;
    end
    assign dm_re    = cur_v;
    assign dm_raddr = {cur.unit, pair};

    // ------------------------------------------------------------ scramble and encode
    logic               n_v;
    logic [RL-1:0]      e_v;
    tag_t [RL-1:0]      e_q;
    tag_t               e_n, e_t, o_t;
    logic [511:0]       pat_p, pat_q, pat_0;
    logic [1:0][511:0]  pat_n, pat_b;
    logic [1:0]         o_v;
    logic [1:0][CW_W-1:0] o_c;
    logic [$bits(tag_t)-1:0] o_t0, unused_t1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) e_v <= '0;
        else        e_v <= RL'({e_v, cur_v});
    always_ff @(posedge clk) begin
        e_q[0] <= '{last: pair == 5'd31, pair: pair, plane: cur.plane, phys: cur.phys, pg: cur.pg};
        for (int i = 1; i < RL; i++) e_q[i] <= e_q[i-1];
        if (n_v) pat_q <= pat_p;
        pat_b <= pat_n;
    end
    assign e_t = e_q[RL-1];
    // every bit of the pattern is an XOR of bits of the place: a part of page and plane, and one of the beat. Both are ready a cycle before,
    // because they go to 1,024 places beside the data memory and the encoders, over 500 um
    if (RL > 1) begin : g_n
        assign {n_v, e_n} = {e_v[RL-2], e_q[RL-2]};
    end else begin : g_n
        assign {n_v, e_n} = {cur_v, tag_t'{last: 1'b0, pair: pair, plane: cur.plane, phys: '0, pg: cur.pg}};
    end
    hbf_scr u_scr_p (.pg(10'(e_n.pg)), .plane(8'(e_n.plane)), .beat('0), .pat(pat_p));
    hbf_scr u_scr_0 (.pg('0), .plane('0), .beat('0), .pat(pat_0));
    for (genvar b = 0; b < 2; b++) begin : half
        hbf_scr u_scr (.pg('0), .plane('0), .beat({e_n.pair, 1'(b)}), .pat(pat_n[b]));
    end
    bch_enc #(.TAG_W($bits(tag_t))) u_enc0 (.clk, .rst_n, .i_valid(e_v[RL-1]), .i_tag(e_t), .i_data(dm_rdata[0] ^ pat_q ^ pat_b[0] ^ pat_0),
                                            .o_valid(o_v[0]), .o_tag(o_t0), .o_code(o_c[0]));
    bch_enc #(.TAG_W($bits(tag_t))) u_enc1 (.clk, .rst_n, .i_valid(e_v[RL-1]), .i_tag(e_t), .i_data(dm_rdata[1] ^ pat_q ^ pat_b[1] ^ pat_0),
                                            .o_valid(o_v[1]), .o_tag(unused_t1), .o_code(o_c[1]));
    assign o_t = o_t0;
    for (genvar c = 0; c < 2; c++) begin : wi
        assign wi_valid[c] = o_v[0] && o_t.plane[0] == 1'(c);
        assign wi_plane[c] = o_t.plane;
        assign wi_beat[c]  = o_t.pair;
    end
    assign wi_data = o_c;

    // ------------------------------------------------------------ commands of a channel
    logic [1:0]         f_v, f_rdy, idle_c;
    // the program of a load comes when it comes: an erase gives way to it
    assign ec_room  = room;
    assign ec_ready = room[ec_plane[0]] && !(o_v[0] && o_t.last && o_t.plane[0] == ec_plane[0]);
    for (genvar c = 0; c < 2; c++) begin : ch
        logic [CL_LG:0]     n;                              // in the list, or kept for a load
        logic               put, put_p, put_e, get;
        logic [2:0]         op_i;
        logic [PL_LG-1:0]   pl_i;
        logic [ROW_W-1:0]   row_i;
        assign put_p = o_v[0] && o_t.last && o_t.plane[0] == 1'(c);
        assign put_e = ec_valid && ec_ready && ec_plane[0] == 1'(c);
        assign put   = put_p || put_e;
        assign get   = wc_valid[c] && wc_ready[c];
        assign {op_i, pl_i, row_i} = put_p ? {OP_PROG, o_t.plane, o_t.phys, o_t.pg}
                                           : {OP_ERASE, ec_plane, ec_phys, BLK_LG'(0)};
        hbf_fifo #(.W(3 + PL_LG + ROW_W), .LG(CL_LG)) u_f (
            .clk, .rst_n, .i_valid(put), .i_ready(f_rdy[c]), .i_data({op_i, pl_i, row_i}),
            .o_valid(f_v[c]), .o_ready(wc_ready[c]), .o_data({wc_op[c], wc_plane[c], wc_row[c]}));
        assign wc_valid[c] = f_v[c];
        // a load takes its place when it is accepted, an erase when it comes; both give it back with the command
        wire take = (ld_valid && ld_ready && ld_plane[0] == 1'(c)) || put_e;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)           n <= '0;
            else if (take != get) n <= take ? n + 1'b1 : n - 1'b1;
        assign room[c]   = !n[CL_LG];
        assign idle_c[c] = n == '0;
    end
    assign idle = !cur_v && !nxt_v && e_v == '0 && !o_v[0] && (&idle_c);

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_place_l: assert property (@(posedge clk) disable iff (!rst_n) o_v[0] && o_t.last |-> f_rdy[o_t.plane[0]]) else $error("no place for a load");
    a_place_e: assert property (@(posedge clk) disable iff (!rst_n) ec_valid && ec_ready |-> f_rdy[ec_plane[0]]) else $error("no place for an erase");
    a_both:  assert property (@(posedge clk) disable iff (!rst_n) !(ld_valid && ec_valid));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
