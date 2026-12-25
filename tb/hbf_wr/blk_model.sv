// blk_model: hbf_blk as the write path sees it, written from section 3.3 of the plan and from the header of hbf_blk.sv, for
// the bench of hbf_wr_core. Tables are plain arrays; answers take a random time. On top of the traffic it erases free
// blocks, as an AD_ERASE does (er_*, ed_*), and takes blocks of the host away (ib_*).
//
// Every question is checked: a page may be opened only if it is `next`, one page per block, one page 0 per plane, DONE
// and FAIL only for the page that is open. The log gets what the tables say after each step.
`default_nettype none
module blk_model
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 3,
    parameter int LB_W   = 3,
    parameter int SPARES = 4
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire  [47:0]                     now,
    input  int                              fd,             // log file
    input  wire  [15:0]                     cfg_lat,        // cycles until an answer, 1 .. this
    input  wire  [9:0]                      cfg_later_pm,   // page 0 is sent away with 0x4
    input  wire  [9:0]                      cfg_lost_pm,    // a read has given the block up in the meantime: 0x1
    input  wire  [9:0]                      cfg_er_pm,      // cycles per 1000 in which an erase of a job is started
    input  wire  [9:0]                      cfg_ib_pm,      // a block of the host is taken away, per 100,000 cycles
    input  wire                             ib_go,          // the same for this block, now
    input  wire  [LB_W+PL_LG-1:0]           ib_which,
    input  wire                             retire_go,      // block ib_which is retired, now
    input  wire                             wb_valid,
    output logic                            wb_ready,
    input  wire  [2:0]                      wb_op,
    input  wire  [LB_W+PL_LG-1:0]           wb_block,
    input  wire  [BLK_LG-1:0]               wb_page,
    output logic                            wa_valid,
    output logic [3:0]                      wa_status,
    output logic [2:0]                      wa_info,
    output logic [PB_W-1:0]                 wa_phys,
    output logic                            wa_erase,
    output logic [NEXT_W-1:0]               wa_next,
    output logic                            er_valid,
    input  wire                             er_ready,
    output logic [PL_LG-1:0]                er_plane,
    output logic [PB_W-1:0]                 er_phys,
    input  wire                             ed_valid,
    input  wire  [PL_LG-1:0]                ed_plane,
    input  wire                             ed_fail,
    output logic                            ib_valid,
    input  wire                             ib_ready,
    output logic [LB_W+PL_LG-1:0]           ib_block,
    input  wire  [1:0]                      mp_valid,
    input  wire  [1:0][LB_W+PL_LG-1:0]      mp_block,
    output logic [1:0][PB_W-1:0]            mr_phys,
    output logic                            idle
);
    localparam int NB = 1 << (LB_W + PL_LG);
    localparam int NP = 1 << PL_LG;
    localparam int NF = (1 << LB_W) + SPARES;               // physical blocks of a plane
    typedef enum logic [1:0] {FREE, USED, BAD, ERASING} pst_t;
    int     next    [NB];
    int     phys    [NB];
    int     newp    [NB];                                   // where page 0 goes
    int     bpage   [NB];                                   // page that is open
    bit     busy    [NB];
    bit     failed  [NB];
    bit     retired [NB];
    pst_t   pst     [NP][NF];
    int     er_on   [NP];                                   // physical block that a job erases, -1: none
    bit     z_on    [NP];                                   // a page 0 of the plane is open

    function automatic int spare(input int pl);             // a free block of the plane, -1: none
        int n = 0, k;
        for (int f = 0; f < NF; f++) if (pst[pl][f] == FREE) n++;
        if (n == 0) return -1;
        k = int'($urandom_range(n - 1));
        for (int f = 0; f < NF; f++) if (pst[pl][f] == FREE) begin
            if (k == 0) return f;
            k--;
        end
        return -1;
    endfunction

    typedef struct packed {
        logic [3:0]         status;
        logic [2:0]         info;
        logic [PB_W-1:0]    phys;
        logic               erase;
        logic [NEXT_W-1:0]  next;
    } ans_t;
    // a place for page 0 of block b, or the end of the block
    function automatic ans_t place(input int b);
        int pl = b % NP, f = spare(pl);
        ans_t a = '0;
        if (pst[pl][phys[b]] != BAD && (f < 0 || $urandom_range(3) == 0)) f = phys[b];
        if (f < 0) begin
            retired[b] = 1;
            busy[b]    = 0;
            z_on[pl]   = 0;
            a.status   = 4'h8;
            a.info     = 3'd1;
        end else begin
            newp[b] = f;
            if (f == phys[b]) next[b] = 0;                  // rewritten in place: nothing of it is left
            pst[pl][f] = USED;
            busy[b]    = 1;
            bpage[b]   = 0;
            z_on[pl]   = 1;
            a.phys     = PB_W'(f);
            a.erase    = 1'b1;
        end
        return a;
    endfunction
    function automatic ans_t question(input int op, input int b, input int pg);
        int pl = b % NP;
        ans_t a = '0;
        case (op)
        0: begin                                            // ASK
            a.next = NEXT_W'(busy[b] && bpage[b] == 0 ? 0 : next[b]);
            if (retired[b])               a.status = 4'h1;
            else if (failed[b] && pg != 0) {a.info, a.status} = {3'd2, 4'h6};
        end
        1: begin                                            // OPEN
            assert (!busy[b]) else $error("blk_model: second page of block %0d opened", b);
            if (retired[b])               a.status = 4'h1;
            else if (pg == 0) begin
                if (z_on[pl] || int'($urandom_range(999)) < int'(cfg_later_pm)) a.status = 4'h4;
                else a = place(b);
            end else if (failed[b])       {a.info, a.status} = {3'd2, 4'h6};
            else if (pg != next[b])       {a.info, a.status} = {3'd1, 4'h6};
            else begin
                a.phys   = PB_W'(phys[b]);
                busy[b]  = 1;
                bpage[b] = pg;
            end
        end
        2: begin                                            // DONE
            assert (busy[b] && bpage[b] == pg) else $error("blk_model: DONE for a page that is not open");
            busy[b] = 0;
            if (pg == 0) z_on[pl] = 0;
            if (int'($urandom_range(999)) < int'(cfg_lost_pm)) begin
                retired[b] = 1;
                a.status   = 4'h1;
            end else begin
                if (pg == 0) begin
                    if (newp[b] != phys[b] && pst[pl][phys[b]] == USED) pst[pl][phys[b]] = FREE;
                    phys[b]   = newp[b];
                    failed[b] = 0;
                end
                next[b] = pg + 1;
                $fwrite(fd, "T %0d %0d %0d %0d\n", now, b, pg, phys[b]);
            end
        end
        3: begin                                            // FAIL
            assert (busy[b] && bpage[b] == pg) else $error("blk_model: FAIL for a page that is not open");
            busy[b]   = 0;
            failed[b] = 1;
            if (pg == 0) z_on[pl] = 0;
            pst[pl][pg == 0 ? newp[b] : phys[b]] = BAD;
            a.status  = 4'h7;
        end
        4: begin                                            // ERFAIL
            assert (busy[b] && bpage[b] == 0 && pg == 0) else $error("blk_model: ERFAIL for a page that is not open");
            pst[pl][newp[b]] = BAD;
            a = place(b);
        end
        default: $error("blk_model: question %0d", op);
        endcase
        return a;
    endfunction

    int                         wait_n;
    bit                         asked;
    ans_t                       ans;
    logic [1:0][PB_W-1:0]       mr1;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int b = 0; b < NB; b++) begin
                next[b]    = 0;
                phys[b]    = b / NP;
                newp[b]    = 0;
                bpage[b]   = 0;
                busy[b]    = 0;
                failed[b]  = 0;
                retired[b] = 0;
            end
            for (int p = 0; p < NP; p++) begin
                for (int f = 0; f < NF; f++) pst[p][f] = f < 1 << LB_W ? USED : FREE;
                er_on[p] = -1;
                z_on[p]  = 0;
            end
            asked    = 0;
            wait_n   = 0;
            wb_ready <= 1'b0;
            wa_valid <= 1'b0;
            er_valid <= 1'b0;
            ib_valid <= 1'b0;
        end else begin
            // ---- questions
            wa_valid <= 1'b0;
            if (wb_valid && wb_ready) begin
                ans      = question(int'(wb_op), int'(wb_block), int'(wb_page));
                asked    = 1;
                wait_n   = int'($urandom_range(int'(cfg_lat), 1));
                $fwrite(fd, "Q %0d %0d %0d %0d %0d %0d %0d %0d\n", now, wb_op, wb_block, wb_page, ans.status, ans.info, ans.phys, ans.next);
                wb_ready <= 1'b0;
            end else if (asked) begin
                wait_n--;
                if (wait_n == 0) begin
                    asked    = 0;
                    wa_valid <= 1'b1;
                    {wa_status, wa_info, wa_phys, wa_erase, wa_next} <= ans;
                end
            end else if (!wa_valid) wb_ready <= $urandom_range(3) != 0;
            // ---- erases of a job
            if (er_valid && er_ready) er_valid <= 1'b0;
            else if (!er_valid && int'($urandom_range(999)) < int'(cfg_er_pm)) begin
                automatic int p = int'($urandom_range(NP - 1));
                automatic int f = spare(p);
                if (f >= 0 && er_on[p] < 0) begin
                    er_on[p]  = f;
                    pst[p][f] = ERASING;
                    er_valid  <= 1'b1;
                    er_plane  <= PL_LG'(p);
                    er_phys   <= PB_W'(f);
                    $fwrite(fd, "J %0d %0d %0d\n", now, p, f);
                end
            end
            if (ed_valid) begin
                assert (er_on[ed_plane] >= 0) else $error("blk_model: end of an erase that nobody wanted");
                $fwrite(fd, "j %0d %0d %0d\n", now, ed_plane, ed_fail);
                pst[ed_plane][er_on[ed_plane]] = ed_fail ? BAD : FREE;
                er_on[ed_plane] = -1;
            end
            // ---- blocks that are taken away: all of their pages are gone
            if (ib_valid && ib_ready) ib_valid <= 1'b0;
            else if (!ib_valid && (ib_go || int'($urandom_range(99999)) < int'(cfg_ib_pm))) begin
                automatic int b = ib_go ? int'(ib_which) : int'($urandom_range(NB - 1));
                if (!busy[b]) begin
                    next[b]  = 0;
                    ib_valid <= 1'b1;
                    ib_block <= (LB_W+PL_LG)'(b);
                    $fwrite(fd, "Y %0d %0d\n", now, b);
                end else assert (!ib_go) else $error("blk_model: block %0d is busy", b);
            end
            if (retire_go) retired[ib_which] = 1;
        end
    always_ff @(posedge clk) begin
        for (int c = 0; c < 2; c++) mr1[c] <= PB_W'(phys[mp_block[c]]);
        mr_phys <= mr1;
    end
    always_comb begin
        idle = !asked && !er_valid && !ib_valid && !wa_valid;
        for (int p = 0; p < NP; p++) if (er_on[p] >= 0) idle = 1'b0;
    end
endmodule
`default_nettype wire
