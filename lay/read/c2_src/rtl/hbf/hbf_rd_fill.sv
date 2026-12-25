// hbf_rd_fill: way of the pages of one core-die channel, from the I/O latches of its
// planes through two decoders into the page buffers.
//
//   latched pages of the two groups, in turn -> 32 requests of 128 bytes without a gap
//      -> (TDL) -> decoders -> page buffer, and a note to the directory for every 128 bytes
//
// The core die cannot be held back once it has been asked. Nothing is asked that has no
// place: the directory has reserved the buffer before the sense. Pages stay in order from
// the request to the page buffer, so counting the answers tells which page they belong to.
//
// Behind the decoders the pattern of hbf_scr is taken off again. Pieces of unfinished writes (cp_*) use the
// cycles in which the decoders deliver nothing; if there is none, one request in 64 cycles is left out for them.
`default_nettype none
module hbf_rd_fill
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,                  // pages of a plane that are erased together
    parameter int SL_LG  = 2,                   // 2**SL_LG pages between request and page buffer
    parameter bit SCR    = 1,                   // the data in the array are scrambled
    parameter int XF_D   = 0                    // registers between a directory and here, each way (layout)
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             ch,             // number of the channel, tied off
    input  wire  [2:0]                      cfg_max_lvl,
    input  wire  [2:0]                      cfg_cecc_thr,   // corrected cells per 64 bytes for a 0x5, 7: never

    // pages in the I/O latches; index h = plane[1], one directory each
    input  wire  [1:0]                      xf_valid,
    input  wire  [1:0][PL_LG-2:0]           xf_b,
    input  wire  [1:0][PAGE_W-PL_LG-1:0]    xf_row,
    input  wire  [1:0][2:0]                 xf_lvl,
    output logic [1:0]                      xf_take,

    // core die
    output logic                            nd_valid,
    output logic [PL_LG-1:0]                nd_plane,
    output logic [4:0]                      nd_beat,
    output logic                            nd_free,
    input  wire                             nq_valid,
    input  wire                             nq_own,         // the core dies belong to hbf_boot: dc_code keeps what comes, nothing else
    input  wire  [2*CW_W-1:0]               nq_data,

    // decoders for the even and the odd word
    output logic                            dc_v,
    output logic [SL_LG+4:0]                dc_tag,         // {page, pair of words}
    output logic [1:0][CW_W-1:0]            dc_code,
    input  wire                             dq_v,
    input  wire  [SL_LG+4:0]                dq_tag,
    input  wire  [1:0][511:0]               dq_data,
    input  wire  [1:0][2:0]                 dq_ncorr,
    input  wire  [1:0]                      dq_uecc,
    input  wire  [1:0]                      dq_erased,

    // two beats of an unfinished write; the offer is still up in the cycle of its cp_take
    input  wire                             cp_valid,
    input  wire                             cp_h,
    input  wire  [PL_LG-2:0]                cp_b,
    input  wire  [4:0]                      cp_pair,
    input  wire  [1:0]                      cp_there,       // this beat has arrived
    input  wire  [1:0][511:0]               cp_data,
    output logic                            cp_take,

    // page buffers, and the note to the directory in the same cycle
    output logic [1:0]                      fe_valid,
    output logic [PL_LG-2:0]                fe_b,
    output logic [4:0]                      fe_pair,
    output logic                            fe_bad,         // something uncorrectable in the page so far
    output logic                            fe_copy,        // from an unfinished write
    output logic [1:0][513:0]               fe_data,        // {W_*, 64 bytes}
    // fe_* (but the data) one cycle early: in the layout a register on the way up to the directories makes up for it
    output logic [1:0]                      fn_valid,
    output logic [PL_LG-2:0]                fn_b,
    output logic [4:0]                      fn_pair,
    output logic                            fn_bad,
    output logic                            fn_copy,

    // first uncorrectable word of a page at the last stage; whether its block is given up
    // comes back from outside in the next cycle, together with dd_valid
    output logic                            ue_valid,
    output logic [PAGE_W-1:0]               ue_page,
    output logic [1:0]                      dd_valid,
    output logic [PL_LG-2:0]                dd_b,

    // a page is complete, for the logs
    output logic                            pe_valid,
    output logic [PAGE_W-1:0]               pe_page,
    output logic [2:0]                      pe_lvl,
    output logic [2:0]                      pe_ncorr,       // most corrected cells of one word
    output logic                            pe_uecc,
    output logic                            pe_erased
);
    localparam int ROW_W = PAGE_W - PL_LG;
    typedef struct packed {
        logic               h;
        logic [PL_LG-2:0]   b;                  // {plane in the group, entry}
        logic [ROW_W-1:0]   row;
        logic [2:0]         lvl;
    } pg_t;

    // ------------------------------------------------------------ next page
    // An offer is still up in the cycle of its *_take, that one does not count; with XF_D registers on
    // the way to the directory and back it is seen 2 XF_D cycles longer.
    localparam int HW = $clog2(2*XF_D+2);
    logic [1:0][HW-1:0] xf_hold;
    logic [1:0] rq;
    logic       h, last_h, nx_v, ld, go;
    pg_t        nx;
    always_comb for (int i = 0; i < 2; i++) rq[i] = xf_valid[i] && !xf_take[i] && xf_hold[i] == '0;
    assign h  = &rq ? !last_h : rq[1];
    assign ld = |rq && (!nx_v || go);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            nx_v    <= 1'b0;
            last_h  <= 1'b0;
            xf_take <= '0;
            xf_hold <= '0;
        end else begin
            nx_v    <= ld || (nx_v && !go);
            if (ld) last_h <= h;
            xf_take <= ld ? 2'd1 << h : '0;
            for (int i = 0; i < 2; i++) xf_hold[i] <= ld && h == 1'(i) ? HW'(2*XF_D+1) : xf_hold[i] - HW'(xf_hold[i] != '0);
        end
    always_ff @(posedge clk) if (ld) nx <= '{h: h, b: xf_b[h], row: xf_row[h], lvl: xf_lvl[h]};

    // ------------------------------------------------------------ 32 requests
    pg_t                pg [1 << SL_LG];        // pages under way
    pg_t                cur;
    logic [SL_LG:0]     pg_n;
    logic [SL_LG-1:0]   pg_wp;
    logic               act;
    logic [4:0]         beat;
    logic               pg_end;
    logic [5:0]         cp_age;                 // so long two beats of a write have been waiting for a gap
    logic               hole, last;
    assign last = &beat && !hole;
    assign go   = nx_v && (!act || last) && !pg_n[SL_LG];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            act    <= 1'b0;
            beat   <= '0;
            pg_n   <= '0;
            pg_wp  <= '0;
            cp_age <= '0;
            hole   <= 1'b0;
        end else begin
            cp_age <= cp_valid && !cp_take ? cp_age + 1'b1 : '0;
            hole   <= &cp_age;
            act    <= go || (act && !last);
            if (act && !hole) beat <= beat + 1'b1;
            pg_n <= pg_n + (SL_LG+1)'(go) - (SL_LG+1)'(pg_end);
            if (go) pg_wp <= pg_wp + 1'b1;
        end
    always_ff @(posedge clk)
        if (go) begin
            pg[pg_wp] <= nx;
            cur       <= nx;
        end
    assign nd_valid = act && !hole;
    assign nd_plane = {cur.b[PL_LG-2:1], cur.h, ch};
    assign nd_beat  = beat;
    assign nd_free  = act && last;

    // ------------------------------------------------------------ answers to the decoders
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            dc_v   <= 1'b0;
            dc_tag <= '0;
        end else begin
            dc_v <= nq_valid && !nq_own;
            if (dc_v) dc_tag <= dc_tag + 1'b1;
        end
    always_ff @(posedge clk) if (nq_valid) dc_code <= nq_data;

    // ------------------------------------------------------------ decoded words to the page buffer
    // The words come out in the order in which they went in. So the tag of the next one is known, and its page is read
    // a cycle ahead; dq_tag is only checked.
    pg_t                dp;
    logic [SL_LG+4:0]   ot, ot_nx;
    assign ot_nx     = ot + (SL_LG+5)'(dq_v);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ot <= '0;
        else        ot <= ot_nx;
    always_ff @(posedge clk) dp <= pg[ot_nx[SL_LG+4:5]];
    logic [1:0]         unc;                    // an erased word is no code word, but nothing is wrong with it
    logic               bad, bad_nx, first_bad, all_er;
    logic [2:0]         most, most_nx;
    logic [1:0]         more;                   // more corrected cells than in any word of the page before
    logic               f_v, cp_go;
    pg_t                f;
    logic [1:0][511:0]  mask;
    assign unc       = dq_uecc & ~dq_erased;
    assign first_bad = |unc && !(bad && ot[4:0] != '0);
    assign bad_nx    = |unc || (bad && ot[4:0] != '0);
    always_comb for (int i = 0; i < 2; i++) more[i] = ot[4:0] == '0 || dq_ncorr[i] > most;
    assign most_nx   = dq_ncorr[1] > dq_ncorr[0] ? (more[1] ? dq_ncorr[1] : most) : (more[0] ? dq_ncorr[0] : most);
    assign pg_end    = f_v && (&fe_pair);
    assign cp_go     = cp_valid && !cp_take && !dq_v;
    for (genvar i = 0; i < 2; i++) begin : scr
        if (SCR) begin : on
            hbf_scr u_scr (.pg(10'(dp.row[BLK_LG-1:0])), .plane(8'({dp.b[PL_LG-2:1], dp.h, ch})), .beat({ot[4:0], 1'(i)}), .pat(mask[i]));
        end else begin : off
            assign mask[i] = '0;
        end
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            f_v      <= 1'b0;
            cp_take  <= 1'b0;
            ue_valid <= 1'b0;
            dd_valid <= '0;
        end else begin
            f_v      <= dq_v;
            cp_take  <= cp_go;
            ue_valid <= dq_v && first_bad && dp.lvl >= cfg_max_lvl;
            dd_valid <= ue_valid ? 2'd1 << f.h : '0;
        end
    always_ff @(posedge clk) begin
        if (dq_v) begin
            f       <= dp;
            fe_pair <= ot[4:0];
            bad     <= bad_nx;
            most    <= most_nx;
            all_er  <= &dq_erased && (all_er || ot[4:0] == '0);
            for (int i = 0; i < 2; i++)
                fe_data[i] <= {dq_erased[i] ? W_ERASED : dq_uecc[i] ? W_UECC
                               : dq_ncorr[i] >= cfg_cecc_thr && cfg_cecc_thr != 3'd7 ? W_CECC : W_OK, dq_data[i] ^ mask[i]};
        end else if (cp_go) begin
            f.h     <= cp_h;
            f.b     <= cp_b;
            fe_pair <= cp_pair;
            for (int i = 0; i < 2; i++) fe_data[i] <= {cp_there[i] ? W_OK : W_UECC, cp_data[i]};
        end
        dd_b <= f.b;
    end
    assign fe_valid  = f_v || cp_take ? 2'd1 << f.h : '0;
    assign fn_valid  = dq_v || cp_go ? 2'd1 << (dq_v ? dp.h : cp_h) : '0;
    assign fn_b      = dq_v ? dp.b : cp_b;
    assign fn_pair   = dq_v ? ot[4:0] : cp_pair;
    assign fn_bad    = dq_v && bad_nx;
    assign fn_copy   = cp_go;
    assign fe_copy   = cp_take;
    assign fe_b      = f.b;
    assign fe_bad    = bad && !cp_take;
    assign ue_page   = {f.row, f.b[PL_LG-2:1], f.h, ch};
    assign pe_valid  = pg_end;
    assign pe_page   = {f.row, f.b[PL_LG-2:1], f.h, ch};
    assign pe_lvl    = f.lvl;
    assign pe_ncorr  = most;
    assign pe_uecc   = bad;
    assign pe_erased = all_er;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_known: assert property (@(posedge clk) disable iff (!rst_n) dq_v |-> pg_n != '0)
        else $error("data that nobody asked for");
    a_tag:   assert property (@(posedge clk) disable iff (!rst_n) dq_v |-> dq_tag == ot && dp == pg[dq_tag[SL_LG+4:5]])
        else $error("decoded words out of order");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
