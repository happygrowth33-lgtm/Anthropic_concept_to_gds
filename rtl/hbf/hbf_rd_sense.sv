// hbf_rd_sense: what the four directories of a channel share on the way to the array.
//
//   look-up   one page per cycle: is its block retired, has it been read too often, does
//             the page wait for a write? The answer decides whether it is sensed at all.
//   sense     one per cycle and at least cfg_thr_gap cycles apart (light throttling, 9.2),
//             to the core-die channel of the plane; every sense is reported to the read counter
//   gathering regular reads wait up to cfg_batch_wait cycles for others, a batch read
//             sends all of them off at once (5.3.2)
//   severe    throttling: new commands are refused with 0x9 while the old ones finish (9.2). The door of the
//             channel, which shuts afterwards, is in hbf_route. No port in here may shut its own one: a command that
//             stands before it would wait there for good, and a channel that is to stop would never come to rest
//
// A directory holds its offer until it sees *_take. That pulse is a register here, so an
// offer that is still up in the cycle of its *_take must not be taken twice. In the layout the
// senses leave at the bottom of the core, the directories stand at its top: SN_D registers on the
// way down and as many up, so an offer is seen 2 SN_D cycles longer after it was taken.
// The answers of a look-up come KR_D cycles after lk_valid (outside 1, plus registers at the pins).
`default_nettype none
module hbf_rd_sense
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,                  // pages of a plane that are erased together
    parameter int SN_D   = 0,                   // registers between a directory and the senses, each way
    parameter int KR_D   = 1                    // cycles from lk_valid to its answers
) (
    input  wire                                 clk,
    input  wire                                 rst_n,
    input  wire                                 rst_sn_n,   // of the part "sense", which in the layout stands at the core dies
    input  wire  [15:0]                         cfg_batch_wait,
    input  wire  [15:0]                         cfg_thr_gap,
    input  wire                                 thr_severe,
    output logic                                refuse,

    input  wire  [3:0]                          any_held,
    input  wire  [3:0]                          ev_batch,
    output logic                                cfg_gather,
    output logic                                go_all,

    // look-up
    input  wire  [3:0]                          ck_valid,
    input  wire  [3:0][PL_LG-2:0]               ck_b,
    input  wire  [3:0][PAGE_W-PL_LG-1:0]        ck_row,
    output logic [3:0]                          ck_take,
    output logic                                lk_valid,
    output logic [PAGE_W-BLK_LG-1:0]            lk_block,   // {row >> BLK_LG, plane}
    output logic [PAGE_W-1:0]                   lk_page,
    output logic [PL_LG:0]                      lk_tag,     // the page buffer that waits for it, {kr_b, group}
    output logic [3:0]                          kr_valid,   // the answer is there and goes to this directory
    output logic [PL_LG-2:0]                    kr_b,

    // sense
    input  wire  [3:0]                          sn_valid,
    input  wire  [3:0][PL_LG-2:0]               sn_b,
    input  wire  [3:0][PAGE_W-PL_LG-1:0]        sn_row,
    input  wire  [3:0][2:0]                     sn_lvl,
    output logic [3:0]                          sn_take,
    output logic [1:0]                          nc_valid,
    input  wire  [1:0]                          nc_ready,
    output logic [1:0][PL_LG-1:0]               nc_plane,
    output logic [1:0][PAGE_W-PL_LG-1:0]        nc_row,
    output logic [1:0][2:0]                     nc_lvl,
    output logic                                ev_sense,
    output logic [PAGE_W-BLK_LG-1:0]            ev_block
);
    localparam int ROW_W = PAGE_W - PL_LG;

    // ------------------------------------------------------------ look-up
    logic               ck_any;
    logic [1:0]         ck_g, lk_g;
    logic [PL_LG-2:0]   lk_b;
    hbf_rr #(.N(4)) u_ck (.clk, .rst_n, .req(ck_valid & ~ck_take), .any(ck_any), .idx(ck_g), .done(ck_any), .done_idx(ck_g));
    logic [KR_D-1:0]                kr_v;       // lk_valid, one cycle later each
    logic [KR_D-1:0][PL_LG:0]       kr_t;       // {lk_b, lk_g}
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ck_take  <= '0;
            lk_valid <= 1'b0;
            kr_v     <= '0;
        end else begin
            ck_take  <= ck_any ? 4'd1 << ck_g : '0;
            lk_valid <= ck_any;
            kr_v[0] <= lk_valid;
            for (int k = 1; k < KR_D; k++) kr_v[k] <= kr_v[k-1];
        end
    always_ff @(posedge clk) begin
        lk_g    <= ck_g;
        lk_b    <= ck_b[ck_g];
        lk_page <= {ck_row[ck_g], ck_b[ck_g][PL_LG-2:1], ck_g};
        kr_t[0] <= {lk_b, lk_g};
        for (int k = 1; k < KR_D; k++) kr_t[k] <= kr_t[k-1];
    end
    assign kr_valid = kr_v[KR_D-1] ? 4'd1 << kr_t[KR_D-1][1:0] : '0;
    assign kr_b     = kr_t[KR_D-1][PL_LG:2];
    assign lk_block = {lk_page[PAGE_W-1:PL_LG+BLK_LG], lk_page[PL_LG-1:0]};
    assign lk_tag   = {lk_b, lk_g};
    // The answers (lk_retired, lk_over, lk_blank, pw_hit) arrive together with kr_valid and go straight
    // to the directory.

    // ------------------------------------------------------------ sense
    logic               sn_any, gap_ok;
    logic [1:0]         sn_g;
    logic [3:0]         sn_rq;
    logic [15:0]        gap;
    logic [PL_LG-1:0]   sn_plane;
    // With a gap the senses of both core-die channels go one after the other, or the wait
    // for nc_ready would let two of them meet.
    // The setting waits one cycle here, so that all comparisons with it and with the counter are registers.
    logic [15:0]        thr_gap;
    logic               gap_none, gap_two, gap_over;    // thr_gap == 0, thr_gap <= 2, gap == 0
    always_ff @(posedge clk or negedge rst_sn_n)
        if (!rst_sn_n) {thr_gap, gap_none, gap_two} <= {16'd0, 1'b1, 1'b1};
        else           {thr_gap, gap_none, gap_two} <= {cfg_thr_gap, cfg_thr_gap == '0, cfg_thr_gap <= 16'd2};
    assign gap_ok   = gap_none || (gap_over && nc_valid == '0);
    localparam int HW = $clog2(2*SN_D+2);
    logic [3:0][HW-1:0] sn_hold;                // cycles in which the offer seen here may be the old one
    always_comb for (int g = 0; g < 4; g++) sn_rq[g] = sn_valid[g] && !sn_take[g] && sn_hold[g] == '0 && !nc_valid[g%2] && gap_ok;
    hbf_rr #(.N(4)) u_sn (.clk, .rst_n, .req(sn_rq), .any(sn_any), .idx(sn_g), .done(sn_any), .done_idx(sn_g));
    assign sn_plane = {sn_b[sn_g][PL_LG-2:1], sn_g};

    always_ff @(posedge clk or negedge rst_sn_n)
        if (!rst_sn_n) begin
            sn_take  <= '0;
            sn_hold  <= '0;
            nc_valid <= '0;
            ev_sense <= 1'b0;
            gap      <= '0;
            gap_over <= 1'b1;
        end else begin
            sn_take  <= sn_any ? 4'd1 << sn_g : '0;
            for (int g = 0; g < 4; g++)
                sn_hold[g] <= sn_any && sn_g == 2'(g) ? HW'(2*SN_D+1) : sn_hold[g] - HW'(sn_hold[g] != '0);
            ev_sense <= sn_any;
            for (int c = 0; c < 2; c++)
                nc_valid[c] <= (sn_any && sn_g[0] == 1'(c)) || (nc_valid[c] && !nc_ready[c]);
            // two cycles of the gap pass on the way from here to the next nc_valid
            if (|(nc_valid & nc_ready)) gap <= gap_two ? '0 : thr_gap - 16'd2;
            else if (!gap_over)         gap <= gap - 1'b1;
            gap_over <= |(nc_valid & nc_ready) ? gap_two : (gap <= 16'd1);
        end
    always_ff @(posedge clk) begin
        ev_block <= {sn_row[sn_g][ROW_W-1:BLK_LG], sn_plane};
        for (int c = 0; c < 2; c++)
            if (!nc_valid[c]) begin
                nc_plane[c] <= sn_plane;
                nc_row[c]   <= sn_row[sn_g];
                nc_lvl[c]   <= sn_lvl[sn_g];
            end
    end

    // ------------------------------------------------------------ gathering of regular reads
    logic [15:0] win;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cfg_gather <= 1'b0;
            go_all     <= 1'b0;
            win        <= '0;
        end else begin
            cfg_gather <= cfg_batch_wait != '0;
            go_all     <= |ev_batch || (|any_held && win == '0);
            if (!(|any_held) || go_all) win <= cfg_batch_wait;
            else if (win != '0)         win <= win - 1'b1;
        end

    // ------------------------------------------------------------ severe throttling
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) refuse <= 1'b0;
        else        refuse <= thr_severe;

`ifndef SYNTHESIS
    logic began;                                        // before the first reset the registers hold anything
    initial began = 1'b0;
    always @(negedge rst_sn_n) began <= 1'b1;
    a_gap:   assert property (@(posedge clk) disable iff (!rst_sn_n || !began) {gap_over, gap_none, gap_two} == {gap == '0, thr_gap == '0, thr_gap <= 16'd2});
`endif
endmodule
`default_nettype wire
