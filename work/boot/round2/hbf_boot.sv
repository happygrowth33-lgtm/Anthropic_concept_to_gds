// hbf_boot: start of one HBF channel after power-up or a reset, orderly stop, and the copies of the block
// tables in the NAND (7.3, 7.4, BUCSTS in 5.9.2.4). hbf_boot_pkg says what a copy looks like.
//
//   reset -> RESET of the core dies -> which copies are there?
//     cold   newest copy that is whole, else (new device, or none can be read) factory marks and new tables
//     warm   the tables in the RAM are good; if they are not after all, as cold. From then on every start is cold until
//            the RAM is filled again: a reset in between would find older tables that look good. The same until the
//            channel has run if the contents had to be given up while a plane with table blocks did not answer: at the
//            next start it may answer and have the copy of the stop
//   -> tables checked, consistent -> [new copy, or two] -> [old copies of a stop erased] -> walk -> run
//   stop_req -> all is quiet -> copy, "stopped" -> shst = 2 -> stop_req falls -> new copy -> as above -> run
//   run -> copies beside the traffic: two after a start, two when a block has become bad or retired, one when the
//   newest copy is old
//
// Which copy counts, and are the contents of the blocks still good?
// - A copy counts if its page D can be read. The highest number is the newest. If its contents cannot be read or the
//   check sum is wrong, one of the same number on another pair is taken, then the next older one.
// - Contents are good if the newest copy is the one of an orderly stop. If not they are given up: writes may have moved
//   blocks. Wear, bad and retired blocks count in any case.
// - Before run comes there is no copy of a stop any more that could be believed later. A copy without `stopped` is
//   written first, on another pair of planes, then the block with the old one is erased; also every block whose page D
//   holds something that cannot be read. Nothing is ever programmed on top of a page whose program may have been cut.
// - If a plane with table blocks does not answer, a new copy has to be there before run as well, with a number far above
//   any that could be on that plane, should it come back.
// - Every save goes to another pair of planes, so the newest whole copy survives a loss of power during a save. If a
//   single pair is left its planes take turns, if a single plane is left the copy is overwritten.
// - A block that cannot be erased may keep the copy of a stop, a plane that does not answer as well. From the next run on
//   that copy lies, so there is always a newer one: with a single plane left nothing is saved any more then, the last copy
//   stays. And before run there are two newer ones on two pairs, if there is a second pair: the next plane that does not
//   answer may be the one that has the first.
// - A copy of a stop whose last page has failed may be readable all the same. Before run it is outnumbered like one that is
//   whole. Everything that one stop tries has the same number: until the next run all of it is true.
// - The same if a damaged copy had to be left aside while there is one of a stop. The damaged one is not overwritten before
//   the new one is there: nothing else may outnumber the copy of the stop.
// - Which table blocks have failed, and how often the others have been erased, is known until the power goes: these
//   registers, as the RAM, are not touched by a reset, which begins in step with clk (hbf_sync_rst). If all have failed
//   a reset tries them once more: perhaps only the supply for erase and program was missing.
//
// What the others have to keep to:
// - own = 1: hbf_cmd takes commands from here only. It is 1 from the reset on, falls with run, and rises again in a stop
//   once everything has been quiet for a while. While own = 0 tb_* only reads, and commands (ERASE, PROG) go to a plane
//   that hbf_wr_core has lent (lp_*).
// - stop_req is a level: BUCC.EN went from 1 to 0, or the shutdown of 9.2; it falls when EN is set again.
//   After a reset with EN = 0 it is 0. A reset always starts the channel, also one that was stopped.
// - quiet: no AXI command, no program, no erase and no job is under way, and the read buffers may be emptied.
// - From shst != 0 until the next run nobody changes an entry of the tables, or the saved copy of an orderly stop
//   would no longer fit to them.
// - walk is raised at the end of every start, cold or not, when all entries are in their place, and stays up until
//   walk_done. hbf_blk repairs then what a reset has cut short, counts free blocks and fills its st_*.
// - block 2**LB_W + SPARES of every plane belongs to hbf_boot, state PB_TABLE (or PB_BAD). Copies lie on the first
//   2**TP_LG planes: on both planes 2j, 2j+1, or if the channel was running on one of them.
`default_nettype none
module hbf_boot
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, 4..8
    parameter int BLK_LG = 10,                  // 2**BLK_LG pages of a block, 3..10; a copy of the tables fits in one
    parameter int LB_W   = 6,                   // 2**LB_W blocks of a plane that the host sees
    parameter int SPARES = 4,                   // blocks behind them; the next one holds tables
    parameter int TP_LG  = 3,                   // 2**TP_LG planes hold copies of the tables, 2..3
    parameter int LIMIT  = 16_000_000,          // cycles that a core die may take for an answer
    parameter int AGE_LG = 44,                  // a copy is renewed after 2**AGE_LG cycles, 4.9 h at 1 GHz, 19.5 h at 250 MHz: at 85 C data
                                                // are promised for a day
    parameter int CALM   = 32,                  // cycles without any activity before a stop goes on
    parameter int REST_LG = 10                  // 2**REST_LG cycles between two loans of a plane
) (
    input  wire                             clk,
    input  wire                             rst_n,

    input  wire                             cold,       // steady after reset: the tables in hbf_blk are not valid
    output logic                            tables_ok,  // they are now; to hbf_aon, which keeps it (cold = !kept value)
    input  wire                             stop_req,   // level: orderly stop wanted
    input  wire                             quiet,      // level: nothing under way in the channel
    output logic                            own,        // tables and core dies belong to hbf_boot
    output logic                            run,        // flash commands are welcome (BUCSTS.RDY)
    output logic [1:0]                      shst,       // BUCSTS.SHST: 0 none, 1 stopping, 2 stopped
    output logic                            fatal,      // BUCSTS.BUCFS: run never comes. The core dies do not answer, or
                                                        // no copy of the tables can be written
    input  wire                             tab_dirty,  // pulse: a block has become bad or retired. Saved at once
    output logic [2:0]                      st_start,   // how this start went: 0 not finished, 1 new device, 2 tables loaded,
                                                        // data lost, 3 tables loaded, data kept, 4 no loss of power,
                                                        // 5 no copy was readable: rebuilt from the factory marks. What
                                                        // has gone bad since and all wear counts are forgotten
    output logic [31:0]                     st_copy,    // number of the newest copy of the tables
    output logic                            st_safe,    // level: stopped, and the copy that says so is written. The contents
                                                        // of the blocks would survive a loss of power now
    input  wire  [2:0]                      cfg_max_lvl,// last read-retry stage

    // tables in hbf_blk: sel 0 map_t, 1 phy_t (right-aligned); addr = {block, plane}; answers in order
    output logic                            tb_valid,
    input  wire                             tb_ready,
    output logic                            tb_we,
    output logic                            tb_sel,
    output logic [LB_W+PL_LG:0]             tb_addr,
    output logic [39:0]                     tb_wdata,
    input  wire                             tb_rvalid,
    input  wire  [39:0]                     tb_rdata,
    output logic                            walk,       // level until walk_done
    input  wire                             walk_done,

    // core dies, by way of hbf_cmd; the np_* and nq_* may come straight from the pins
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
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][2*CW_W-1:0]          nq_data,
    output logic [1:0]                      bi_valid,
    input  wire  [1:0]                      bi_ready,
    output logic [1:0][PL_LG-1:0]           bi_plane,
    output logic [1:0][4:0]                 bi_beat,
    output logic [1:0][2*CW_W-1:0]          bi_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    input  wire  [1:0]                      nr_ready,
    // hbf_wr_core lends a plane while the channel runs. lp_plane is steady while lp_req is high; the plane is ours from
    // lp_gnt until lp_req falls. lp_req may fall without an answer. It rises again 2**REST_LG cycles later or more, and
    // not before lp_gnt has been low for 16 cycles; often for another plane
    output logic                            lp_req,
    output logic [PL_LG-1:0]                lp_plane,
    input  wire                             lp_gnt,

    // events for hbf_log, kind EV_TABLE; code: 1 a copy was damaged, an older one is used, 2 tables rebuilt
    // from the factory marks: wear counts start at 0, blocks that have gone bad since are forgotten, 3 copy of a
    // device with other sizes found, 4 a table block has failed (page = plane), 5 tables could not be saved, 6 core
    // dies do not answer, 7 power was lost without a stop, the contents of all blocks are given up
    output logic                            be_valid,
    input  wire                             be_ready,
    output event_t                          be_event
);
    localparam int NP   = 1 << PL_LG;
    localparam int NT   = 1 << TP_LG;           // planes with a table block that is used
    localparam int H    = 1 << LB_W;
    localparam int T    = H + SPARES;           // the table block
    localparam int N_W  = 1 + ((H + T + 1) * NP + ENT_N - 1) / ENT_N;       // words of a copy with its first mark
    localparam int D    = (N_W + 63) / 64;      // pages in front of the one with nothing but marks
    localparam int J_W  = TP_LG - 1;            // number of a pair of planes
    localparam int C_W  = $clog2(CALM);
    localparam int L_W  = $clog2(LIMIT);
    localparam logic [31:0] LEAP = 32'd4096;    // more copies than silent planes can hide; a million such starts until 2**32
    if (AGE_LG <= L_W || REST_LG >= L_W) begin : g_age
        $error("hbf_boot: waiting times do not fit together");
    end
    localparam logic [BLK_LG-1:0] P_MARK = BLK_LG'(D);
    if (D + 1 > (1 << BLK_LG)) begin : g_block
        $error("hbf_boot: a copy of the tables does not fit in a block");
    end
    if (T + 1 > (1 << PB_W) || SPARES + 1 > H || PL_LG <= TP_LG) begin : g_sizes
        $error("hbf_boot: sizes do not fit together");
    end

    localparam logic [3:0] E_OLDER = 4'd1, E_REBUILT = 4'd2, E_FOREIGN = 4'd3, E_BLOCK = 4'd4, E_UNSAVED = 4'd5, E_DEAD = 4'd6,
                           E_LOST = 4'd7;

    typedef enum logic [5:0] {
        S_UP, S_RESET,
        S_SCAN, S_MARK, S_SEEN, S_COMPARE, S_TAKE, S_CHOOSE,            // which copies are there?
        S_LOAD, S_PAGE, S_PAGED, S_SUM, S_OLDER, S_LOST,                // tables from a copy
        S_LOOK, S_LOOKED, S_REBUILD,                                    // no copy: anything else there?
        S_SENSE, S_SENSED, S_PEEK, S_PEEKED, S_PUT, S_PUTTED,           // factory marks
        S_FIX, S_FIXED,
        S_CLEAR, S_CLEARED,                                             // no copy may say any more that nothing has happened
        V_PICK, V_ERASE, V_ERASED, V_BUMP, V_SAVE, V_PAGE, V_PAGED, V_FAIL, V_NONE,     // save
        S_WALK, S_RUN, S_QUIET, S_STOPPED, S_DEAD,
        R_GO, R_WORD, R_TAKE, R_EVAL                                    // read a page, with other levels
    } st_t;
    st_t                st, r_ret;

    // ------------------------------------------------------------ units
    logic               io_go, io_done, io_denied, io_mark, io_wv, io_wr, io_rv, io_rr, io_lost, io_erased;
    io_op_t             io_op;
    logic [1:0]         io_side, io_fail, io_late;
    logic [511:0]       io_wd, io_rd;
    logic               tab_go, tab_busy, tab_broken, f_bad_v, f_bad, so_v, so_r, li_v, li_r, page_go, page_again, p_bad;
    tb_op_t             tab_op;
    fix_t               fix;
    logic [PL_LG-1:0]   f_plane;
    logic [31:0]        crc;
    logic [511:0]       so_d;

    logic [J_W-1:0]     pr;                     // pair of planes with tables
    logic               sc;                     // looking for marks: plane of the pair
    logic               sd;                     // factory marks: plane of the pair; loading: second plane of the copy
    logic [2:0]         lv;
    logic [BLK_LG-1:0]  pg;
    logic [LB_W:0]      mb;                     // looking for factory marks: block, pair of planes
    logic [PL_LG-2:0]   mq;
    logic               loading;                // R_*: entries for the RAM, else looking for marks
    logic               live;                   // this save goes on beside the traffic, on one plane
    logic               second;                 // before run: one more copy, it has to go to another pair than the newest
    logic [31:0]        top;                    // highest number of all copies so far
    logic [NP-1:0]      gone;                   // planes that did not answer in time: left alone from then on
    logic [NT-1:0]      t_bad;                  // table blocks that must not be used: outlives a reset
    logic [NT-1:0]      stale;                  // to be erased before run: copy of a stop, or something unreadable in page D
    logic [NT-1:0]      held;                   // it has the mark of a stop, or may have. Both stay 1 if the block cannot be erased
    logic               lies;                   // a stop that is over may still have its copy in the array
    logic               clearing;
    logic [NT-1:0][MORE_W-1:0] more;            // erases that hbf_blk does not know of: outlives a reset

    typedef struct packed {
        logic [J_W-1:0] pair;
        logic           side;
        logic           stopped;
        logic [31:0]    num;
        logic [31:0]    crc;
    } copy_t;
    copy_t              seen, best;

    wire  [NT-1:0]      t_ok    = ~(t_bad | gone[NT-1:0]);
    wire  [1:0]         usable  = t_ok[{pr, 1'b0} +: 2];
    wire                live_sd = usable[top[J_W]] ? top[J_W] : !top[J_W];              // takes turns
    logic               lone;                   // only the pair with the newest copy is left
    logic [1:0]         on;                     // planes of that pair that have it
    wire  [1:0]         lone_sd = usable != 2'b11 ? usable : on[0] ? 2'b10 : 2'b01;
    wire  [1:0]         save_sd = lone ? lone_sd : !live ? usable : live_sd ? 2'b10 : 2'b01;
    wire  [1:0]         clear_sd = stale[{pr, 1'b0} +: 2] & usable;
    wire                read_sd = loading ? best.side ^ sd : sc;
    wire                away    = gone[PL_LG'({pr, read_sd})];
    wire                marks   = io_op == IO_SENSE || io_op == IO_PEEK;
    wire  [PL_LG-2:0]   io_pair = marks ? mq : (PL_LG-1)'(pr);
    wire  [1:0]         alive   = ~{gone[{io_pair, 1'b1}], gone[{io_pair, 1'b0}]};
    wire                nobody  = gone[{mq, 1'b1}] && gone[{mq, 1'b0}];
    wire                halved  = io_done && io_late != '0;                 // S_SENSED: nobody was asked, once more without the silent one
    always_comb unique case (io_op)
        IO_RESET: io_side = 2'b11;
        IO_ERASE: io_side = clearing ? clear_sd : save_sd;
        IO_PROG:  io_side = save_sd;
        IO_READ:  io_side = read_sd ? 2'b10 : 2'b01;
        IO_SENSE: io_side = alive;
        default:  io_side = sd ? 2'b10 : 2'b01;
    endcase

    hbf_boot_io #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LIMIT(LIMIT), .REST_LG(REST_LG)) u_io (
        .clk, .rst_n, .go(io_go), .op(io_op), .side(io_side), .pair(io_pair), .blk(marks ? PB_W'(mb) : PB_W'(T)),
        .page(marks ? '0 : pg), .lvl(marks ? 3'd0 : lv), .lend(live), .done(io_done), .fail(io_fail), .late(io_late), .denied(io_denied),
        .mark(io_mark), .wi_valid(io_wv), .wi_ready(io_wr), .wi_data(io_wd),
        .wo_valid(io_rv), .wo_ready(io_rr), .wo_data(io_rd), .wo_lost(io_lost), .wo_erased(io_erased), .lp_req, .lp_plane, .lp_gnt,
        .bc_valid, .bc_ready, .bc_op, .bc_plane, .bc_row, .bc_lvl, .bd_valid, .bd_plane, .bd_beat, .bd_free, .nq_valid, .nq_data,
        .bi_valid, .bi_ready, .bi_plane, .bi_beat, .bi_data, .np_idle, .np_data, .np_fail, .nr_ready);

    hbf_boot_tab #(.PL_LG(PL_LG), .LB_W(LB_W), .SPARES(SPARES), .TP_LG(TP_LG)) u_tab (
        .clk, .rst_n, .go(tab_go), .op(tab_op), .busy(tab_busy), .fix, .broken(tab_broken),
        .p_blk(mb), .p_plane({mq, sd}), .p_bad, .t_bad, .more, .f_bad_v, .f_plane, .f_bad, .crc,
        .so_valid(so_v), .so_ready(so_r), .so_data(so_d), .li_valid(li_v), .li_ready(li_r), .li_data(io_rd), .page_go, .page_again,
        .tb_valid, .tb_ready, .tb_we, .tb_sel, .tb_addr, .tb_wdata, .tb_rvalid, .tb_rdata);
    // a unit that has just been started does not show it yet
    wire                tab_rest = !tab_busy && !tab_go;

    // ------------------------------------------------------------ marks
    logic               stopping;               // on the way to shst = 2, or there
    mark_t              ours, wm;
    logic               first;                  // first word of a page
    always_comb begin
        ours         = '0;
        ours.magic   = MAGIC;
        ours.version = VERSION;
        ours.pl_lg   = 4'(PL_LG);
        ours.blk_lg  = 4'(BLK_LG);
        ours.lb_w    = 4'(LB_W);
        ours.spares  = 8'(SPARES);
        wm           = ours;
        wm.stopped   = stopping;
        wm.num       = top;
        wm.crc       = pg == '0 ? '0 : crc;
    end
    wire                head  = first && pg == '0 || pg == P_MARK;          // a mark, not entries
    assign io_wv = st == V_PAGED && (head || so_v);
    assign io_wd = head ? seal(wm) : so_d;
    assign so_r  = st == V_PAGED && !head && io_wr;

    // words that come in: looked at in one cycle, judged in the next
    wire  mark_t        rm = io_rd[511:384];
    logic               k_seal, k_ours, k_magic, k_num;
    logic               w_good, w_clean, w_bad;                             // the page as read
    logic               r_good, r_clean, r_foreign;                         // result of all tries; r_clean: erased
    logic               have, have_best, limited, trace, warm, has_last;
    logic               ended;                  // a newer copy has to come before run: the newest is the one of a stop, or could be
                                                // (its last page was tried), or is damaged while there is one of a stop
    logic               whole;                  // and it is written without a failure
    logic               gt_best, eq_best, lt_lim, eq_lim, gt_top;
    logic [31:0]        lim_num;                // limited: this copy is damaged, and what is newer
    logic [J_W-1:0]     lim_pair;
    logic               newest;                 // best has the highest number of all
    logic [J_W-1:0]     last;                   // pair with the newest copy, which must not be overwritten, even if it is damaged
    logic [1:0]         failed;
    logic [2:0]         how;
    logic               undone;                 // no run since the last cold start: outlives a reset
    logic               remake;                 // the next start is cold, whatever `cold` says: the RAM had lost its contents
                                                // and is being filled, or they were given up without having seen all copies,
                                                // and no run yet. Outlives a reset
    logic [C_W-1:0]     calm;
    logic               calm_now;
    logic               news;                   // something that must not be forgotten may be missing in the newest copy
    logic [1:0]         owed;                   // copies to be written beside the traffic
    logic [AGE_LG:0]    age;                    // of the newest copy, top bit: too old
    wire                kept = best.stopped && newest;
    wire                fits = !limited || lt_lim || eq_lim && seen.pair > lim_pair;
    wire  [J_W-1:0]     from = limited ? best.pair : last;                  // the next copy goes to a pair behind this one: the
                                                                            // copy that was loaded is the last to be overwritten
    wire                blind = gone[NT-1:0] != '0;                         // there may be copies that we cannot see
    wire                hidden = held != '0 || blind;                       // S_CLEAR is over: the copy of a stop may still be there
    wire                again  = hidden && !second;                         // then one more new copy
    assign li_v  = st == R_TAKE && loading && !head;
    assign io_rr = st == R_TAKE && (!loading || head || li_r);
    wire                hit  = loading ? !w_bad : w_good;                   // R_EVAL: as it should be
    wire                none = !loading && w_clean && r_clean;              // R_EVAL: erased, whatever the level
    wire                give_up = away || lv >= cfg_max_lvl;

    // ------------------------------------------------------------ where the next copy goes
    logic [J_W-1:0]     pick;
    logic               pick_ok;
    wire  [1:0]         rest_ok = t_ok[{last, 1'b0} +: 2];
    always_comb begin
        automatic logic [J_W-1:0] j;
        pick    = last;
        pick_ok = has_last && rest_ok != '0 && !(lies && (rest_ok & ~on) == '0 && rest_ok != 2'b11);
        for (int i = 1 << J_W; i > 0; i--) begin                            // the nearest one behind pr wins
            j = pr + J_W'(i);
            if (t_ok[{j, 1'b0} +: 2] != '0 && !(has_last && j == last)) begin
                pick    = j;
                pick_ok = 1'b1;
            end
        end
    end

    logic [3:0]         ev_code;
    logic [TP_LG-1:0]   ev_plane;
    wire                ev_free = !be_valid || be_ready;
    always_comb begin
        be_event      = '0;
        be_event.kind = EV_TABLE;
        be_event.code = ev_code;
        be_event.phys = ev_code == E_BLOCK ? PB_W'(T) : '0;
        be_event.page = PAGE_W'(ev_plane);
    end

    // ------------------------------------------------------------ sequence
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st         <= S_UP;
            r_ret      <= S_UP;
            io_go      <= 1'b0;
            io_op      <= IO_RESET;
            tab_go     <= 1'b0;
            page_go    <= 1'b0;
            page_again <= 1'b0;
            tables_ok  <= 1'b0;
            own        <= 1'b1;
            run        <= 1'b0;
            shst       <= 2'd0;
            fatal      <= 1'b0;
            st_start   <= 3'd0;
            st_copy    <= '0;
            st_safe    <= 1'b0;
            walk       <= 1'b0;
            be_valid   <= 1'b0;
            stopping   <= 1'b0;
            live       <= 1'b0;
            second     <= 1'b0;
            loading    <= 1'b0;
            gone       <= '0;
            stale      <= '0;
            held       <= '0;
            lies       <= 1'b0;
            clearing   <= 1'b0;
            lone       <= 1'b0;
            ended      <= 1'b0;
            whole      <= 1'b0;
            top        <= '0;
            have_best  <= 1'b0;
            has_last   <= 1'b0;
            limited    <= 1'b0;
            trace      <= 1'b0;
            warm       <= 1'b0;
            news       <= 1'b0;
            owed       <= '0;
            age        <= '0;
            calm       <= '0;
        end else begin
            io_go      <= 1'b0;
            tab_go     <= 1'b0;
            page_go    <= 1'b0;
            page_again <= 1'b0;
            st_safe    <= st == S_STOPPED && whole;
            if (be_ready) be_valid <= 1'b0;
            if (io_done && io_op != IO_RESET)
                for (int s = 0; s < 2; s++) if (io_late[s]) gone[{io_pair, 1'(s)}] <= 1'b1;
            if (!age[AGE_LG]) age  <= age + 1'b1;
            if (tab_dirty)    news <= 1'b1;
            unique case (st)
                S_UP: begin                                 // by the end everybody is out of the reset, and `cold` is there
                    calm  <= calm + 1'b1;
                    warm  <= !cold && !remake;
                    io_op <= IO_RESET;
                    if (calm == C_W'(CALM - 1)) begin
                        calm  <= '0;
                        io_go <= 1'b1;
                        st    <= S_RESET;
                    end
                end
                S_RESET: if (io_done) st <= io_late != '0 ? S_DEAD : stopping ? V_PICK : S_SCAN;

                // -------------------- page D of every plane
                S_SCAN: begin
                    pr        <= '0;
                    sc        <= 1'b0;
                    pg        <= P_MARK;
                    have_best <= 1'b0;
                    st        <= S_MARK;
                end
                S_MARK: begin
                    loading <= 1'b0;
                    r_ret   <= S_SEEN;
                    st      <= R_GO;
                end
                S_SEEN: begin
                    have            <= r_good;
                    stale[{pr, sc}] <= !away && !r_clean && !(r_good && !seen.stopped);
                    held[{pr, sc}]  <= r_good && seen.stopped;
                    if (!r_clean && !away) trace <= 1'b1;
                    st              <= S_COMPARE;
                end
                S_COMPARE: st <= S_TAKE;
                S_TAKE: begin
                    if (have && fits) have_best <= 1'b1;
                    if (have && gt_top) top <= seen.num;
                    if (have && have_best && !eq_best && (gt_best ? best.stopped : seen.stopped)) lies <= 1'b1;
                    {pr, sc} <= {pr, sc} + 1'b1;
                    st       <= {pr, sc} == '1 ? S_CHOOSE : S_MARK;
                end
                S_CHOOSE: begin
                    if (!limited) has_last <= have_best;
                    ended    <= have_best && best.stopped || limited && held != '0;
                    st_copy  <= have_best ? best.num : '0;
                    pg       <= '0;
                    pr       <= have_best ? best.pair : '0;
                    st       <= warm ? S_FIX : have_best ? S_LOAD : S_LOOK;
                end

                // -------------------- tables from the newest copy
                S_LOAD: begin
                    tab_op <= TB_LOAD;
                    tab_go <= 1'b1;
                    st     <= S_PAGE;
                end
                S_PAGE: if (tab_rest) begin
                    page_go <= 1'b1;
                    loading <= 1'b1;
                    r_ret   <= S_PAGED;
                    st      <= R_GO;
                end
                S_PAGED: begin
                    pg <= pg + 1'b1;
                    st <= !r_good ? S_OLDER : pg == BLK_LG'(D - 1) ? S_SUM : S_PAGE;
                end
                S_SUM: if (tab_rest) st <= crc != best.crc ? S_OLDER : kept ? S_FIX : S_LOST;
                S_OLDER: if (ev_free) begin
                    be_valid <= 1'b1;
                    limited  <= 1'b1;
                    st       <= S_SCAN;
                end
                S_LOST: if (ev_free) begin
                    be_valid <= 1'b1;
                    st       <= S_FIX;
                end

                // -------------------- no copy. A new device, or have there been tables once? Page 0 of the table blocks
                S_LOOK: begin
                    loading <= 1'b0;
                    r_ret   <= S_LOOKED;
                    st      <= R_GO;
                end
                S_LOOKED: if (!r_foreign || ev_free) begin
                    if (r_foreign) be_valid <= 1'b1;
                    if (r_good || r_foreign) trace <= 1'b1;         // a factory mark is none
                    {pr, sc} <= {pr, sc} + 1'b1;
                    st       <= {pr, sc} == '1 ? S_REBUILD : S_LOOK;
                end
                S_REBUILD: if (!trace || ev_free) begin
                    be_valid <= trace;
                    st       <= S_SENSE;
                end

                // -------------------- page 0 of one block of every plane at a time
                S_SENSE: begin
                    io_op <= IO_SENSE;
                    io_go <= !nobody;
                    st    <= S_SENSED;
                end
                S_SENSED: if (io_done || nobody) st <= mq == '1 && !halved ? S_PEEK : S_SENSE;
                S_PEEK: begin
                    io_op <= IO_PEEK;
                    io_go <= !gone[{mq, sd}];
                    st    <= gone[{mq, sd}] ? S_PUT : S_PEEKED;
                end
                S_PEEKED: if (io_done) st <= S_PUT;
                S_PUT: begin
                    tab_op <= TB_PUT;
                    tab_go <= 1'b1;
                    st     <= S_PUTTED;
                end
                S_PUTTED: if (tab_rest) st <= {mq, sd} != '1 ? S_PEEK : mb == (LB_W+1)'(T) ? S_FIX : S_SENSE;

                // -------------------- all tables consistent
                S_FIX: begin
                    tab_op <= TB_FIX;
                    tab_go <= 1'b1;
                    st     <= S_FIXED;
                end
                S_FIXED: if (tab_rest) begin
                    if (warm && tab_broken) begin           // the RAM has lost its contents: a cold start after all
                        warm <= 1'b0;
                        st   <= S_SCAN;
                    end else begin
                        tables_ok <= 1'b1;                  // a reset from now on finds them good
                        owed      <= 2'd2;
                        pr        <= ended || blind ? from : '0;
                        st        <= ended || blind ? V_PICK : S_CLEAR;
                    end
                end

                // -------------------- blocks that must not be believed any more, one pair after the other
                S_CLEAR: begin
                    clearing <= 1'b1;
                    pg       <= '0;
                    io_op    <= IO_ERASE;
                    if (clear_sd != '0) begin
                        io_go <= 1'b1;
                        st    <= S_CLEARED;
                    end else begin
                        pr <= pr + 1'b1;
                        if (pr == '1) begin
                            clearing <= 1'b0;
                            pr       <= from;
                            second   <= again;
                            st       <= again ? V_PICK : S_WALK;
                        end
                    end
                end
                S_CLEARED: if (io_done) begin
                    stale[{pr, 1'b0} +: 2] <= stale[{pr, 1'b0} +: 2] & ~(clear_sd & ~io_fail);
                    held[{pr, 1'b0} +: 2]  <= held[{pr, 1'b0} +: 2] & ~(clear_sd & ~io_fail);
                    st                     <= io_fail == '0 ? S_CLEAR : V_FAIL;
                end

                // -------------------- a new copy on another pair; any failure: again on the next one
                V_PICK: begin
                    pr   <= pick;
                    lone <= has_last && pick == last;
                    if (!(stopping && ended)) top <= top + (blind && !live && !stopping && !second ? LEAP : 32'd1);
                    st   <= pick_ok ? V_ERASE : V_NONE;
                    if (second && pick == last) begin       // there is no other pair
                        pr <= '0;
                        st <= S_CLEAR;
                    end
                end
                V_ERASE: begin
                    pg    <= '0;
                    io_op <= IO_ERASE;
                    io_go <= 1'b1;
                    st    <= V_ERASED;
                end
                V_ERASED: if (io_done) begin
                    if (!io_denied) begin
                        stale[{pr, 1'b0} +: 2] <= stale[{pr, 1'b0} +: 2] & ~(save_sd & ~io_fail);
                        held[{pr, 1'b0} +: 2]  <= held[{pr, 1'b0} +: 2] & ~(save_sd & ~io_fail);
                    end
                    st <= io_denied ? S_RUN : io_fail != '0 ? V_FAIL : V_BUMP;
                end
                V_BUMP: if (tab_rest) begin                 // a save that was given up may still have waited for an entry
                    tab_op <= TB_BUMP;
                    tab_go <= !live;
                    st     <= V_SAVE;
                end
                V_SAVE: if (tab_rest) begin
                    tab_op <= TB_SAVE;
                    tab_go <= 1'b1;
                    st     <= V_PAGE;
                end
                V_PAGE: begin
                    io_op <= IO_PROG;
                    io_go <= 1'b1;
                    st    <= V_PAGED;
                end
                V_PAGED: if (io_done) begin
                    pg <= pg + 1'b1;
                    if (stopping && pg == P_MARK) begin
                        stale[{pr, 1'b0} +: 2] <= stale[{pr, 1'b0} +: 2] | save_sd;
                        held[{pr, 1'b0} +: 2]  <= held[{pr, 1'b0} +: 2] | save_sd;
                        ended                  <= 1'b1;
                    end
                    if (io_denied)          st <= S_RUN;
                    else if (io_fail != '0) st <= V_FAIL;
                    else if (pg != P_MARK)  st <= V_PAGE;
                    else begin
                        has_last <= 1'b1;
                        limited  <= 1'b0;
                        ended    <= stopping;
                        whole    <= stopping;
                        st_copy  <= top;
                        age      <= '0;
                        owed     <= live ? owed - 1'b1 : '0;
                        if (!live) begin
                            news <= 1'b0;
                            pr   <= '0;
                        end
                        st       <= live ? S_RUN : stopping ? S_STOPPED : S_CLEAR;
                    end
                end
                V_FAIL: if (failed == '0) begin
                    if (tab_rest) st <= clearing ? S_CLEAR : V_PICK;
                end else if (ev_free) begin
                    be_valid           <= 1'b1;
                    if (clearing) news <= 1'b1;             // else the copy that comes now has it
                end
                V_NONE: if (ev_free) begin
                    be_valid <= 1'b1;
                    fatal    <= !stopping && !live;         // an old copy could be believed one day
                    news     <= 1'b0;
                    owed     <= '0;
                    age      <= '0;
                    st       <= live ? S_RUN : stopping ? S_STOPPED : S_DEAD;
                end

                // -------------------- in service, and out of it
                S_WALK: begin
                    walk <= !walk_done;
                    if (walk_done) begin
                        lies     <= hidden;
                        own      <= 1'b0;
                        run      <= 1'b1;
                        shst     <= 2'd0;
                        st_start <= how;
                        st       <= S_RUN;
                    end
                end
                S_RUN: begin
                    calm <= '0;
                    live <= 1'b0;
                    if (stop_req) begin
                        run  <= 1'b0;
                        shst <= 2'd1;
                        age  <= '0;
                        st   <= S_QUIET;
                    end else if (news || owed != '0 || age[AGE_LG]) begin   // also if the plane was not lent the last time
                        live <= 1'b1;
                        news <= tab_dirty;
                        owed <= news ? 2'd2 : owed != '0 ? owed : 2'd1;
                        st   <= V_PICK;
                    end
                end
                S_QUIET: begin
                    if (!quiet) age <= '0;              // here: how long only a plane has kept us waiting
                    calm <= calm_now ? calm + 1'b1 : '0;
                    if (calm_now && calm == C_W'(CALM - 1)) begin
                        own      <= 1'b1;
                        stopping <= 1'b1;
                        io_op    <= IO_RESET;           // empties latches that nobody wants any more
                        io_go    <= 1'b1;
                        st       <= S_RESET;
                    end
                end
                S_STOPPED: begin
                    shst <= 2'd2;
                    if (!stop_req && shst == 2'd2) begin
                        stopping <= 1'b0;
                        pr       <= ended ? last : '0;
                        st       <= ended ? V_PICK : S_CLEAR;
                    end
                end
                S_DEAD: if (!fatal && ev_free) begin
                    be_valid <= 1'b1;
                    fatal    <= 1'b1;
                end

                // -------------------- one page of the table block of pair `pr`
                R_GO: begin
                    io_op <= IO_READ;
                    if (away) st <= R_EVAL;
                    else begin
                        io_go <= 1'b1;
                        st    <= R_WORD;
                    end
                end
                R_WORD: if (io_rv) st <= R_TAKE;
                        else if (io_done) st <= R_EVAL;
                R_TAKE: if (io_rr) st <= R_WORD;
                R_EVAL: if (!loading || tab_rest) begin
                    page_again <= !hit && loading;
                    st         <= hit || none || give_up && (sd || !loading) ? r_ret : R_GO;
                end
                default: st <= S_DEAD;
            endcase
        end

    // ------------------------------------------------------------ registers that need no reset
    always_ff @(posedge clk) begin
        calm_now <= quiet && (np_idle == '1 || age[AGE_LG:L_W] != '0);
        // -------------------- words of a page
        k_seal  <= io_rd == seal(rm);
        k_magic <= rm.magic == MAGIC;
        k_ours  <= {rm.version, rm.pl_lg, rm.blk_lg, rm.lb_w, rm.spares, rm.zero}
                   == {ours.version, ours.pl_lg, ours.blk_lg, ours.lb_w, ours.spares, ours.zero};
        k_num   <= rm.num == best.num;
        case (st)
            S_MARK, S_PAGE, S_LOOK: begin
                sd        <= 1'b0;
                lv        <= '0;
                r_good    <= 1'b0;
                r_clean   <= 1'b1;
                r_foreign <= 1'b0;
            end
            R_GO: begin
                first   <= 1'b1;
                w_good  <= 1'b0;
                w_clean <= !away;
                w_bad   <= away;
            end
            R_WORD: if (!io_rv && io_done && io_late != '0) begin
                w_clean <= 1'b0;
                w_bad   <= 1'b1;
            end
            R_TAKE: if (io_rr) begin
                first <= 1'b0;
                if (!io_erased) w_clean <= 1'b0;
                if (io_lost || io_erased || head && !(k_seal && k_magic && k_ours && k_num)) w_bad <= 1'b1;
                if (!loading && !io_lost && !io_erased && k_seal && k_magic) begin
                    if (k_ours) begin
                        w_good       <= 1'b1;
                        seen.stopped <= rm.stopped;
                        seen.num     <= rm.num;
                        seen.crc     <= rm.crc;
                    end else r_foreign <= 1'b1;
                end
            end
            R_EVAL: if (!loading || tab_rest) begin
                if (hit) r_good <= 1'b1;
                if (!w_clean) r_clean <= 1'b0;
                lv <= lv + 1'b1;
                if (give_up) begin
                    sd <= 1'b1;
                    lv <= '0;
                end
            end
            V_PAGE:   first <= 1'b1;
            V_PAGED:  if (io_wv && io_wr) first <= 1'b0;
            // -------------------- factory marks
            S_REBUILD: begin
                mb <= '0;
                mq <= '0;
                sd <= 1'b0;
            end
            S_SENSED: if (io_done && !halved || nobody) mq <= mq + 1'b1;
            S_PEEK:   p_bad <= 1'b1;
            S_PEEKED: p_bad <= io_mark || io_late != '0;
            S_PUTTED: if (tab_rest) begin
                {mq, sd} <= {mq, sd} + 1'b1;
                if ({mq, sd} == '1) mb <= mb + 1'b1;
            end
            default: ;
        endcase
        if (st == S_SEEN) begin
            seen.pair <= pr;
            seen.side <= sc;
        end
        // -------------------- table blocks. A cold start knows nothing but what it reads from a copy
        if (st == S_SCAN && (!warm || t_bad == '1)) t_bad <= '0;
        if (st == S_SCAN && !warm)                  more  <= '0;
        if (f_bad_v && f_bad && f_plane < PL_LG'(NT))         t_bad[f_plane[TP_LG-1:0]] <= 1'b1;
        if (st == V_FAIL && failed != '0 && ev_free)          t_bad[{pr, !failed[0]}]   <= 1'b1;
        if (st == V_SAVE && tab_rest && !live)                more <= '0;       // hbf_blk knows them now
        if (io_done && io_op == IO_ERASE && !io_denied)
            for (int s = 0; s < 2; s++)
                if (io_side[s] && more[{pr, 1'(s)}] != '1)    more[{pr, 1'(s)}] <= more[{pr, 1'(s)}] + 1'b1;
        // -------------------- numbers of copies
        gt_best <= seen.num > best.num;
        eq_best <= seen.num == best.num;
        lt_lim  <= seen.num < lim_num;
        eq_lim  <= seen.num == lim_num;
        gt_top  <= seen.num > top;
        newest  <= best.num == top;
        if (st == S_TAKE && have && fits && (!have_best || gt_best)) best <= seen;
        if (st == S_OLDER) begin
            lim_num  <= best.num;
            lim_pair <= best.pair;
        end
        if (st == S_CHOOSE) begin
            if (!limited) last <= have_best ? best.pair : '1;
            // what is known about the contents
            fix  <= warm ? FIX_KEEP : have_best ? FIX_LOST : FIX_NEW;
            if (!(warm && undone)) how <= warm ? 3'd4 : 3'd2;
            undone <= !warm || undone;
        end
        if (st == S_CHOOSE && !limited || st == S_SUM && newest) on <= best.side ? 2'b10 : 2'b01;
        if (st == S_SUM && newest) last <= best.pair;       // it can be read
        if (st == S_SUM && kept) begin          // the tables are those of a stop
            fix <= FIX_KEEP;
            how <= 3'd3;
        end
        if (st == S_REBUILD) how <= trace ? 3'd5 : 3'd1;
        if (st == S_FIXED && tab_rest) remake <= warm ? tab_broken : blind && fix != FIX_KEEP;
        if (st == S_RUN) {undone, remake} <= '0;
        if (st == V_PAGED && io_done && !io_denied && io_fail == '0 && pg == P_MARK) begin
            last <= pr;
            on   <= save_sd;
        end
        // -------------------- events and failures
        if (st == V_ERASED || st == V_PAGED || st == S_CLEARED) failed <= io_fail;
        else if (st == V_FAIL && ev_free)                       failed <= failed & {failed[0], 1'b0};
        if (ev_free) begin
            ev_plane <= st == V_FAIL ? {pr, !failed[0]} : '0;
            unique case (st)
                S_OLDER:   ev_code <= E_OLDER;
                S_LOST:    ev_code <= E_LOST;
                S_REBUILD: ev_code <= E_REBUILT;
                S_LOOKED:  ev_code <= E_FOREIGN;
                V_FAIL:    ev_code <= E_BLOCK;
                V_NONE:    ev_code <= E_UNSAVED;
                S_DEAD:    if (!fatal) ev_code <= E_DEAD;
                default: ;
            endcase
        end
    end
endmodule
`default_nettype wire
