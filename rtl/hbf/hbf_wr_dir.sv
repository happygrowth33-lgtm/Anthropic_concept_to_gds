// hbf_wr_dir: the pages that wait for their program, 2**UN_LG of them at most.
//
// One operation at a time, 3 to 6 cycles each. The answers of hbf_blk go first, then pages that have to be given up,
// then blocks that hbf_blk takes away (ib_*), then a page whose turn it is, then new commands:
//
//   command   -> same page waiting?  yes: is one of the pieces there already (0x2)?   no: a free place, or 0x4
//                a page 0 closes the older pages of its block: they are finished first, then it starts
//   ASK       -> is it the page the block waits for, or does the page before it wait in here (then after that one)?
//                already written: 0x2; a page before it is missing: 0x6/1; the block has failed: 0x6/2; retired: 0x1
//   turn      -> complete, first of its block, its plane free: OPEN, then to hbf_wr_pln
//   DONE      -> out of the table, the next page of the block has its turn
//   given up  -> with its code: time-out, stop, severe, failed. The pages of its block behind it, which can never be
//                written any more, get the code that belongs to them (0x6/1, 0x6/2, 0x1)
//
// A page counts against the limit until its last answer is known (un_done), so a host may send the next page as soon as it
// has that answer. Its place is free a little later, when hbf_blk and hbf_wr_fw are done with it; a new page that finds
// no place is looked at again from the start, everything else goes on.
//
// "Open" and "closed": when a page 0 comes in while older pages of its block still wait, these are closed. They keep
// their order, new commands do not meet them any more, and the page 0 (open) has its turn when the last one is gone. If
// the page 0 is given up before, they are open again. There are never more than two such generations of a block.
//
// Order against reads (5.4.3): pw_* finds a page from the moment its command is taken in here until hbf_blk has it
// in its table. The newest generation counts. When the old contents of a block are gone, because it was written anew from page 0,
// or taken away, or retired (0x8), all of its pages leave the read buffers (ivo_*) before anybody gets an answer that says so:
// a read that finds its page in a buffer asks nobody.
`default_nettype none
module hbf_wr_dir
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_wr_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6,
    parameter int CM_LG  = 10
) (
    input  wire                         clk,
    input  wire                         rst_n,
    output logic                        idle,

    input  wire  [7:0]                  cfg_max_units,
    input  wire  [31:0]                 cfg_t_collect,  // steps of 1,024 cycles, 0: no limit
    input  wire                         cfg_severe,
    input  wire                         stop,
    input  wire                         flush,

    // hbf_wr_in
    input  wire                         cm_valid,
    input  wire  [1:0]                  cm_port,
    input  cmd_t                        cm,
    output logic                        cm_take,
    output logic                        vd_valid,
    output logic [1:0]                  vd_port,
    output logic                        vd_ref,
    output logic [UN_LG+5:0]            vd_x,
    output logic [7:0]                  vd_len,
    output logic                        ivo_valid,
    output logic [PAGE_W-1:0]           ivo_page,
    input  wire                         ivo_done,
    input  wire                         bt_valid,
    input  wire  [UN_LG+5:0]            bt_x,
    input  wire                         bt_junk,

    // read path, with pw_in of hbf_wr_in
    input  wire                         pw_valid,
    input  wire  [PAGE_W-1:0]           pw_page,
    input  wire  [PL_LG:0]              pw_tag,
    input  wire                         pw_in,
    output logic                        pw_hit,
    output logic                        pw_part,
    output logic                        fq_valid,       // hbf_wr_fw: send the page of this unit there
    output logic [UN_LG-1:0]            fq_unit,
    output logic [PL_LG:0]              fq_tag,
    input  wire                         fd_valid,       // that is done, its data are no longer needed
    input  wire  [UN_LG-1:0]            fd_unit,

    // hbf_wr_ans
    input  wire                         fs_valid,
    input  wire  [CM_LG-1:0]            fs_slot,
    input  wire                         low,
    output logic                        al_valid,
    input  wire                         al_ready,
    output logic [1:0]                  al_port,
    output logic [ID_W-1:0]             al_id,
    output logic                        al_ref,
    output code_t                       al_code,
    output logic [UN_LG-1:0]            al_unit,
    output logic                        al_first,
    output logic [CM_LG-1:0]            al_prev,
    output logic [(1<<UN_LG)-1:0]       rq,
    input  wire  [UN_LG-1:0]            un_unit,
    output code_t                       un_code,
    input  wire                         un_done,
    input  wire  [UN_LG-1:0]            un_dunit,

    // hbf_blk
    output logic                        wb_valid,
    input  wire                         wb_ready,
    output logic [2:0]                  wb_op,
    output logic [LB_W+PL_LG-1:0]       wb_block,
    output logic [BLK_LG-1:0]           wb_page,
    input  wire                         wa_valid,
    input  wire  [3:0]                  wa_status,
    input  wire  [2:0]                  wa_info,
    input  wire  [PB_W-1:0]             wa_phys,
    input  wire                         wa_erase,
    input  wire  [NEXT_W-1:0]           wa_next,
    input  wire                         ib_valid,
    output logic                        ib_ready,
    input  wire  [LB_W+PL_LG-1:0]       ib_block,

    // hbf_wr_pln
    input  wire                         pl_room,        // may have one page more
    output logic                        go_valid,       // program this page (first erase its block if go_erase), always taken
    output logic [UN_LG-1:0]            go_unit,
    output logic [LB_W+BLK_LG+PL_LG-1:0] go_page,
    output logic [PB_W-1:0]             go_phys,
    output logic                        go_erase,
    output logic                        rel_valid,      // the page 0 of this plane is finished: give the plane back
    output logic [PL_LG-1:0]            rel_plane,
    input  wire                         rp_valid,       // what became of it
    input  wire  [UN_LG-1:0]            rp_unit,
    input  wire  [1:0]                  rp_kind,        // 1 programmed, 2 program failed, 3 erase failed

    // memories, reads take one cycle
    output logic                        cl_we,          // {last command, claimed pieces} of a page
    output logic [UN_LG-1:0]            cl_waddr,
    output logic [CM_LG+63:0]           cl_wdata,
    output logic                        cl_re,
    output logic [UN_LG-1:0]            cl_raddr,
    input  wire  [CM_LG+63:0]           cl_rdata,
    output logic                        tm_we,          // time of its first command
    output logic [UN_LG-1:0]            tm_waddr,
    output logic [31:0]                 tm_wdata,
    output logic                        tm_re,
    output logic [UN_LG-1:0]            tm_raddr,
    input  wire  [31:0]                 tm_rdata,
    output logic                        ar_we,          // pieces that are in the data memory
    output logic [UN_LG-1:0]            ar_waddr,
    output logic [63:0]                 ar_wmask,
    output logic [63:0]                 ar_wdata,

    output logic [31:0]                 st_units
);
    localparam int NU   = 1 << UN_LG;
    localparam int NP   = 1 << PL_LG;
    localparam int IN_W = LB_W + BLK_LG + PL_LG;
    typedef logic [UN_LG-1:0] unit_t;
    typedef struct packed {
        logic [LB_W-1:0]    blk;
        logic [BLK_LG-1:0]  pg;
        logic [PL_LG-1:0]   pl;
    } key_t;
    localparam logic [1:0] R_NONE = 2'd0, R_OK = 2'd1, R_FAIL = 2'd2, R_ERF = 2'd3;

    function automatic unit_t enc(input logic [NU-1:0] r);          // index of the one that is set
        enc = '0;
        for (int v = 0; v < NU; v++) if (r[v]) enc |= unit_t'(v);
    endfunction
    // code of the pages behind a page with this code
    function automatic code_t behind(input code_t c);
        case (c[3:0])
            4'h7:             return C_PREV;
            4'h1, 4'h8:       return C_ADDR;
            4'h6, 4'h9, 4'hD: return c;
            default:          return C_SKIP;
        endcase
    endfunction

    // ------------------------------------------------------------ units
    logic [NU-1:0]          used;               // the slot is in use, until its answers are out and its forwards done
    logic [NU-1:0]          live;               // waits in here; else it has its code and waits for its answers
    logic [NU-1:0]          dead;
    logic [NU-1:0]          judged;             // hbf_blk has said what the block waits for
    logic [NU-1:0]          head;               // it is the next page of its block
    logic [NU-1:0]          started;            // OPEN has been asked
    logic [NU-1:0]          closed;             // a newer page 0 of its block is in here
    logic [NU-1:0]          isz;                // a page 0
    logic [NU-1:0]          spoil;              // a beat that did not count
    logic [NU-1:0]          to, young;          // over the time limit; its time has not been looked at since it came
    logic [NU-1:0]          hold;               // its plane has another page under way
    logic [NU-1:0]          fr, askp;           // to be freed; ASK not answered yet
    logic [NU-1:0]          none;               // no beat has come in: its word in the memory of beats is still an old one
    key_t [NU-1:0]          key;
    code_t [NU-1:0]         code;
    logic [NU-1:0][6:0]     ca, cc;             // beats that came, beats that are claimed
    logic [NU-1:0][1:0]     fc;                 // forwards under way
    logic [NU-1:0][1:0]     rep;                // report of hbf_wr_pln that has not been passed on
    logic [NU-1:0]          full;
    always_comb for (int v = 0; v < NU; v++) full[v] = ca[v][6] && !spoil[v];

    // time limit, see below
    logic [9:0]             pre;
    logic [31:0]            now, tm_q, age;
    unit_t                  scan, scan1, scan2, scan3, scan4;
    logic                   y1, y2, y3, y4, over, to_set;

    // ------------------------------------------------------------ the operation under way
    typedef enum logic [3:0] {S_PICK, S_KEY, S_KP, S_CAM, S_DEC, S_RD, S_OV, S_IV, S_ACT} st_t;
    typedef enum logic [3:0] {O_CMD, O_ASKED, O_OPENED, O_DONE, O_FAILED, O_ERF, O_KILL, O_IB, O_START} op_t;
    typedef enum logic [2:0] {Q_IDLE, Q_KEY, Q_SEND, Q_WAIT, Q_ANS} qst_t;
    st_t                    st;
    op_t                    op;
    unit_t                  u;
    key_t                   k;
    logic [BLK_LG-1:0]      kp;                 // page that is looked for
    qst_t                   qst;
    logic [2:0]             q_op;
    unit_t                  q_u;
    key_t                   q_key;
    logic [3:0]             a_status;           // answer of hbf_blk
    logic [2:0]             a_info;
    logic [PB_W-1:0]        a_phys;
    logic                   a_erase;
    logic [NEXT_W-1:0]      a_next;

    logic                   kill_any, cand_any, rep_any, ask_v, start_go, act;
    unit_t                  kill_i, cand_i, rep_i, ask_u;
    logic                   sev_q, stop_q, flush_q;
    logic                   pick_ans, pick_kill, pick_ib, pick_start, pick_cmd;
    assign pick_ans   = st == S_PICK && qst == Q_ANS;
    assign pick_kill  = st == S_PICK && !pick_ans && kill_any;
    assign pick_ib    = st == S_PICK && !pick_ans && !kill_any && ib_valid;
    assign pick_start = st == S_PICK && !pick_ans && !kill_any && !ib_valid && cand_any && qst == Q_IDLE && !rep_any && pl_room;
    assign pick_cmd   = st == S_PICK && !pick_ans && !kill_any && !ib_valid && !pick_start && cm_valid && fs_valid;

    logic [NP-1:0]          pl_st;              // a page of this plane is between OPEN and its end
    logic                   q_free;             // the next question may be chosen; a page whose turn it is keeps it free
    logic                   rep_take;
    logic                   fr_go;              // a place is free again
    assign q_free   = qst == Q_IDLE && !pick_start && !(st != S_PICK && op == O_START);
    assign rep_take = q_free && rep_any;
    // registered results of the search and of the decision
    logic [NU-1:0]          bm, pm, gt;         // same block, page kp, page behind k
    logic                   u_live, u_closed, u_started, u_full, u_head, u_spoil, u_to;
    logic                   hit, hj, p0o, old0, oldk, oldd, pbusy;
    unit_t                  hu;
    logic [NU-1:0]          fset, iset, p0v;
    logic [63:0]            bmask, clm;         // pieces of the command, pieces claimed with it
    logic                   ovl;
    logic [CM_LG-1:0]       prv;
    logic [6:0]             ccn;
    logic                   c_ref;              // command refused before its pieces are looked at
    code_t                  c_code;
    logic                   full_t;             // no room for another page
    logic                   fu_v;
    unit_t                  fu;
    logic                   ref_v;
    code_t                  ref_c;
    logic                   new_u, again;

    logic [NU-1:0]          bm_n, pm_n, gt_n, lo, hv, fs_n;
    always_comb begin
        for (int v = 0; v < NU; v++) begin
            bm_n[v] = used[v] && key[v].blk == k.blk && key[v].pl == k.pl;
            pm_n[v] = key[v].pg == kp;
            gt_n[v] = key[v].pg > k.pg;
        end
        lo   = live & ~closed;
        hv   = bm & pm & live & (closed ~^ {NU{u_closed}});         // same generation; a command: the open one
        fs_n = bm & gt & live & ~started & (closed ~^ {NU{u_closed}});
    end

    // ------------------------------------------------------------ what happens in S_ACT
    logic                   k_u, k_fol, k_ib, d_ok, h_u, h_next, h_p0, c_clr, c_set, a_ok, gone, rel, pl_clr, pl_set, hold_set, go;
    code_t                  kc_u, kc_f, a_code;
    logic                   pg0;
    assign pg0    = k.pg == '0;
    assign a_ok   = a_status == 4'h0;
    assign gone   = a_status inside {4'h1, 4'h8};               // the block is retired, its contents are gone
    assign a_code = {a_info, a_status};
    assign new_u  = op == O_CMD && !hit;
    always_comb begin
        k_u      = 1'b0;
        kc_u     = C_SKIP;
        k_ib     = 1'b0;
        d_ok     = 1'b0;
        h_u      = 1'b0;
        go       = 1'b0;
        pl_clr   = 1'b0;
        pl_set   = 1'b0;
        hold_set = 1'b0;
        rel      = 1'b0;
        act      = 1'b1;
        case (op)
        O_CMD: act = al_ready && (ref_v || !new_u || fu_v);
        O_ASKED: if (u_live) begin
            if (a_status == 4'h1)               {k_u, kc_u} = {1'b1, a_code};
            else if (pg0)                       h_u = !old0;
            else if (p0o && !u_closed)          {k_u, kc_u} = {!hit, C_SKIP};     // the table still means the older pages
            else if (!a_ok)                     {k_u, kc_u} = {1'b1, a_code};
            else if (a_next == NEXT_W'(k.pg))   h_u = 1'b1;
            else if (NEXT_W'(k.pg) < a_next)    {k_u, kc_u} = {1'b1, C_OVER};
            else                                {k_u, kc_u} = {!hit, C_SKIP};
        end
        O_OPENED: begin
            go     = a_ok;
            k_u    = !a_ok;
            kc_u   = a_code;
            pl_clr = !a_ok;
        end
        O_DONE: begin
            d_ok   = a_ok;
            k_u    = !a_ok;
            kc_u   = a_code;
            pl_clr = 1'b1;
            rel    = pg0;
        end
        O_FAILED: begin
            k_u    = 1'b1;
            kc_u   = a_code;
            pl_clr = 1'b1;
            rel    = pg0;
        end
        O_ERF: begin
            go     = a_ok;
            k_u    = !a_ok;
            kc_u   = a_code;
            pl_clr = !a_ok;
            rel    = !a_ok;
        end
        O_KILL: begin
            k_u  = u_live && !u_started && (sev_q || ((stop_q || flush_q || u_spoil || u_to) && !u_full));
            kc_u = sev_q ? C_HEAT : stop_q || flush_q || u_spoil ? C_STOP : C_TIME;
        end
        O_IB: k_ib = 1'b1;
        O_START: begin
            pl_set   = u_live && u_head && u_full && !u_started && !pbusy;
            hold_set = u_live && !pl_set;
        end
        default: ;
        endcase
        k_fol = k_u && kc_u[3:0] != C_OVER[3:0];
        kc_f  = behind(kc_u);
        // the page behind a good one has its turn; the open page 0 when the last closed page is gone
        h_next = d_ok && hit && hj;
        h_p0   = (k_u || d_ok) && u_closed && !(k_fol ? oldk : oldd);
        c_clr  = k_ib || (k_u && !u_closed && pg0);
        c_set  = op == O_CMD && new_u && !ref_v && pg0;
    end
    assign ib_ready = st == S_ACT && op == O_IB;

    // a command is refused, or goes into unit u of the table (fu if the page is new)
    assign again = st == S_ACT && op == O_CMD && new_u && !ref_v && !fu_v;
    assign ref_v = c_ref || (hit ? ovl : full_t);
    assign ref_c = c_ref ? c_code : hit ? C_OVER : C_LIMIT;
    wire             acc   = st == S_ACT && op == O_CMD && act && !ref_v;
    wire             fresh = acc && new_u;
    wire unit_t      cu    = hit ? hu : fu;
    assign cm_take  = st == S_ACT && op == O_CMD && act;
    assign vd_valid = cm_take;
    assign vd_port  = cm_port;
    assign vd_ref   = ref_v;
    assign vd_x     = ref_v ? (UN_LG+6)'(fs_slot) : {cu, cm.beat};
    assign vd_len   = cm.len;
    assign al_valid = st == S_ACT && op == O_CMD && (ref_v || !new_u || fu_v);
    assign al_port  = cm_port;
    assign al_id    = cm.id;
    assign al_ref   = ref_v;
    assign al_code  = ref_c;
    assign al_unit  = cu;
    assign al_first = !hit;
    assign al_prev  = prv;

    assign go_valid  = st == S_ACT && go;
    assign go_unit   = u;
    assign go_page   = k;
    assign go_phys   = a_phys;
    assign go_erase  = a_erase || op == O_ERF;
    assign rel_valid = st == S_ACT && rel;
    assign rel_plane = k.pl;
    assign ivo_valid = st == S_IV;
    assign ivo_page  = PAGE_W'(k);
    assign start_go  = st == S_ACT && op == O_START && pl_set;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= S_PICK;
            op <= O_CMD;
        end else
            case (st)
            S_PICK:
                if (pick_ans || pick_kill || pick_start) begin
                    st <= S_KEY;
                    op <= pick_kill ? O_KILL : pick_start ? O_START :
                          q_op == WB_ASK ? O_ASKED : q_op == WB_OPEN ? O_OPENED : q_op == WB_DONE ? O_DONE :
                          q_op == WB_FAIL ? O_FAILED : O_ERF;
                end else if (pick_ib || pick_cmd) begin
                    st <= S_CAM;
                    op <= pick_ib ? O_IB : O_CMD;
                end
            S_KEY:   st <= S_KP;
            S_KP:    st <= S_CAM;
            S_CAM:   st <= S_DEC;
            S_DEC:
                case (op)
                O_CMD:   st <= |hv ? S_RD : S_ACT;
                O_IB:    st <= S_IV;
                O_OPENED:                st <= gone ? S_IV : S_ACT;
                O_DONE, O_FAILED, O_ERF: st <= pg0 || gone ? S_IV : S_ACT;
                default: st <= S_ACT;
                endcase
            S_RD:    st <= S_OV;
            S_OV:    st <= S_ACT;
            S_IV:    if (ivo_done) st <= S_ACT;
            S_ACT:   if (act || again) st <= S_PICK;
            default: st <= S_PICK;
            endcase

    logic [6:0] len1;
    assign len1 = {1'b0, cm.len[5:0]} + 7'd1;
    always_ff @(posedge clk) begin
        case (st)
        S_PICK: begin
            u        <= pick_ans ? q_u : pick_kill ? kill_i : cand_i;
            k        <= pick_ib ? '{blk: ib_block[PL_LG +: LB_W], pg: '0, pl: ib_block[PL_LG-1:0]} : cm.page[IN_W-1:0];
            kp       <= cm.page[PL_LG +: BLK_LG];
            u_closed <= 1'b0;
        end
        S_KEY: begin
            k         <= key[u];
            u_live    <= live[u];
            u_closed  <= closed[u];
            u_started <= started[u];
            u_full    <= full[u];
            u_head    <= head[u] && judged[u];
            u_spoil   <= spoil[u];
            u_to      <= to[u];
        end
        S_KP: kp <= op == O_ASKED ? k.pg - 1'b1 : k.pg + 1'b1;
        S_CAM: begin
            bm <= bm_n;
            pm <= pm_n;
            gt <= gt_n;
            for (int i = 0; i < 64; i++) bmask[i] <= 7'(i) >= 7'(cm.beat) && 7'(i) <= 7'(cm.beat) + 7'(cm.len[5:0]);
        end
        S_DEC: begin
            hit    <= |hv;
            hu     <= enc(hv);
            hj     <= |(hv & judged);
            p0o    <= |(bm & isz & lo);
            old0   <= |(bm & live & closed);
            // closed pages that stay if u goes, with or without the pages behind it
            oldd   <= |(bm & live & closed & ~(NU'(1) << u));
            oldk   <= |(bm & live & closed & ~(NU'(1) << u) & ~fs_n);
            fset   <= fs_n;
            iset   <= bm & live & ~started;
            p0v    <= bm & isz & lo;
            pbusy  <= pl_st[k.pl];
            c_ref  <= cm.code != C_OK || stop_q || flush_q || sev_q || low;
            c_code <= cm.code != C_OK ? cm.code : stop_q || flush_q ? C_STOP : sev_q ? C_HEAT : C_LIMIT;
        end
        S_OV: begin
            ovl <= |(cl_rdata[63:0] & bmask);
            clm <= cl_rdata[63:0] | bmask;
            prv <= cl_rdata[CM_LG+63:64];
            ccn <= cc[hu] + len1;
        end
        default: ;
        endcase
    end
    assign cl_re    = st == S_RD;
    assign cl_raddr = hu;
    assign cl_we    = acc;
    assign cl_waddr = cu;
    assign cl_wdata = {fs_slot, hit ? clm : bmask};

    // ------------------------------------------------------------ questions to hbf_blk
    logic                   ask_rdy;
    hbf_fifo #(.W(UN_LG), .LG(UN_LG)) u_ask (
        .clk, .rst_n, .i_valid(fresh), .i_ready(ask_rdy), .i_data(fu),
        .o_valid(ask_v), .o_ready(q_free && !rep_any), .o_data(ask_u));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            qst   <= Q_IDLE;
            pl_st <= '0;
        end else begin
            case (qst)
            Q_IDLE: if (start_go) qst <= Q_SEND;
                    else if (rep_take || (q_free && ask_v)) qst <= Q_KEY;
            Q_KEY:  qst <= Q_SEND;
            Q_SEND: if (wb_ready) qst <= wa_valid ? Q_ANS : Q_WAIT;
            Q_WAIT: if (wa_valid) qst <= Q_ANS;
            Q_ANS:  if (st == S_ACT && op inside {O_ASKED, O_OPENED, O_DONE, O_FAILED, O_ERF}) qst <= Q_IDLE;
            default: qst <= Q_IDLE;
            endcase
            if (start_go)                  pl_st[k.pl] <= 1'b1;
            else if (st == S_ACT && pl_clr) pl_st[k.pl] <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (qst == Q_IDLE) begin
            if (start_go) begin
                q_op  <= WB_OPEN;
                q_u   <= u;
                q_key <= k;
            end else begin
                q_op <= !rep_any ? WB_ASK : rep[rep_i] == R_OK ? WB_DONE : rep[rep_i] == R_FAIL ? WB_FAIL : WB_ERFAIL;
                q_u  <= rep_any ? rep_i : ask_u;
            end
        end
        if (qst == Q_KEY) q_key <= key[q_u];
        if ((qst == Q_SEND || qst == Q_WAIT) && wa_valid)
            {a_status, a_info, a_phys, a_erase, a_next} <= {wa_status, wa_info, wa_phys, wa_erase, wa_next};
    end
    assign wb_valid = qst == Q_SEND;
    assign wb_op    = q_op;
    assign wb_block = {q_key.blk, q_key.pl};
    assign wb_page  = q_key.pg;

    // ------------------------------------------------------------ who comes next: registered choices over all units
    logic [NU-1:0]  kill_rq, cand_rq, free_rq;
    logic           kill_n, cand_n, rep_n, fr_n, fr_any;
    unit_t          kill_ni, cand_ni, rep_ni, fr_ni, fr_i;
    logic [NU-1:0]  rep_rq;
    always_comb
        for (int v = 0; v < NU; v++) begin
            kill_rq[v] = live[v] && !started[v] && (sev_q || ((stop_q || flush_q || spoil[v] || to[v]) && !full[v]));
            cand_rq[v] = live[v] && judged[v] && head[v] && full[v] && !started[v] && !hold[v];
            free_rq[v] = fr[v] && fc[v] == '0 && !askp[v];
            rep_rq[v]  = rep[v] != R_NONE;
        end
    hbf_rr #(.N(NU)) u_kill (.clk, .rst_n, .req(kill_rq), .any(kill_n), .idx(kill_ni), .done(1'b0), .done_idx('0));
    hbf_rr #(.N(NU)) u_cand (.clk, .rst_n, .req(cand_rq), .any(cand_n), .idx(cand_ni), .done(start_go), .done_idx(u));
    hbf_rr #(.N(NU)) u_rep  (.clk, .rst_n, .req(rep_rq), .any(rep_n), .idx(rep_ni), .done(1'b0), .done_idx('0));
    hbf_rr #(.N(NU)) u_free (.clk, .rst_n, .req(free_rq), .any(fr_n), .idx(fr_ni), .done(1'b0), .done_idx('0));
    logic           fu_n;
    unit_t          fu_ni;
    hbf_rr #(.N(NU)) u_fu   (.clk, .rst_n, .req(~used), .any(fu_n), .idx(fu_ni), .done(1'b0), .done_idx('0));
    // the choice is a cycle old: a unit that has just been taken or freed is not chosen again
    assign fr_go = fr_any && fr[fr_i];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {kill_any, cand_any, rep_any, fr_any, fu_v} <= '0;
            {sev_q, stop_q, flush_q} <= '0;
        end else begin
            kill_any <= kill_n && !(st == S_ACT && op == O_KILL);
            cand_any <= cand_n && !(st == S_ACT && op == O_START);
            rep_any  <= rep_n && !rep_take;
            fr_any   <= fr_n && !fr_go;
            fu_v     <= fu_n && !fresh;
            {sev_q, stop_q, flush_q} <= {cfg_severe, stop, flush};
        end
    always_ff @(posedge clk) begin
        kill_i <= kill_ni;
        cand_i <= cand_ni;
        rep_i  <= rep_ni;
        fr_i   <= fr_ni;
        fu     <= fu_ni;
    end

    // ------------------------------------------------------------ the units themselves
    logic [NU-1:0] kset, h_set;
    always_comb begin
        kset = '0;
        if (st == S_ACT) begin
            if (k_ib)  kset |= iset;
            if (k_fol) kset |= fset;
        end
        h_set = '0;
        if (st == S_ACT) begin
            if (h_u)    h_set[u]  = 1'b1;
            if (h_next) h_set[hu] = 1'b1;
            if (h_p0)   h_set    |= p0v;
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {used, live, dead, judged, head, started, closed, spoil, to, young, hold, fr, askp, none} <= '0;
            for (int v = 0; v < NU; v++) begin
                ca[v]  <= '0;
                cc[v]  <= '0;
                fc[v]  <= '0;
                rep[v] <= R_NONE;
            end
        end else begin
            for (int v = 0; v < NU; v++) begin
                if (kset[v]) begin
                    live[v] <= 1'b0;
                    dead[v] <= 1'b1;
                end
                if (h_set[v] && judged[v]) head[v] <= 1'b1;
                if (st == S_ACT && c_clr && bm[v]) closed[v] <= 1'b0;
                if (fresh && c_set && bm[v] && live[v]) closed[v] <= 1'b1;
                if (bt_valid && bt_x[UN_LG+5:6] == unit_t'(v)) begin
                    ca[v]   <= ca[v] + 1'b1;
                    none[v] <= 1'b0;
                    if (bt_junk) spoil[v] <= 1'b1;
                end
                if (st == S_ACT && pl_clr) hold[v] <= 1'b0;
                if ((fq_valid && fq_unit == unit_t'(v)) != (fd_valid && fd_unit == unit_t'(v)))
                    fc[v] <= fq_valid && fq_unit == unit_t'(v) ? fc[v] + 1'b1 : fc[v] - 1'b1;
                if (rp_valid && rp_unit == unit_t'(v)) rep[v] <= rp_kind;
                else if (rep_take && rep_i == unit_t'(v)) rep[v] <= R_NONE;
                if (to_set && scan4 == unit_t'(v)) to[v] <= 1'b1;
                if (y4 && scan4 == unit_t'(v)) young[v] <= 1'b0;
            end
            if (st == S_ACT) begin
                if (d_ok || k_u) begin
                    live[u] <= 1'b0;
                    dead[u] <= 1'b1;
                end
                if (op == O_ASKED) begin
                    askp[u] <= 1'b0;
                    if (u_live && !k_u) judged[u] <= 1'b1;
                    if (h_u)            head[u]   <= 1'b1;
                end
                if (pl_set)   started[u] <= 1'b1;
                if (hold_set) hold[u]    <= 1'b1;
            end
            if (acc) cc[cu] <= hit ? ccn : len1;
            if (un_done) begin
                dead[un_dunit] <= 1'b0;
                fr[un_dunit]   <= 1'b1;
            end
            if (fr_go) begin
                used[fr_i] <= 1'b0;
                fr[fr_i]   <= 1'b0;
            end
            if (fresh) begin
                used[fu]    <= 1'b1;
                live[fu]    <= 1'b1;
                askp[fu]    <= 1'b1;
                young[fu]   <= 1'b1;
                none[fu]    <= 1'b1;
                {dead[fu], judged[fu], head[fu], started[fu], closed[fu], spoil[fu], to[fu], hold[fu]} <= '0;
                ca[fu]      <= '0;
            end
        end
    always_ff @(posedge clk) begin
        for (int v = 0; v < NU; v++) if (kset[v]) code[v] <= k_ib ? C_SKIP : kc_f;
        if (st == S_ACT && (d_ok || k_u)) code[u] <= d_ok ? C_OK : kc_u;
        if (fresh) begin
            key[fu] <= k;
            isz[fu] <= pg0;
        end
    end
    assign un_code = code[un_unit];

    // pages that have not been answered
    logic [UN_LG:0] n_used;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n_used <= '0;
            full_t <= 1'b0;
            st_units <= '0;
            idle   <= 1'b0;
        end else begin
            if (fresh != un_done) n_used <= fresh ? n_used + 1'b1 : n_used - 1'b1;
            full_t <= 9'(n_used) + 9'(fresh) >= 9'(cfg_max_units) || n_used[UN_LG];
            if (fresh) st_units <= st_units + 1'b1;
            idle   <= n_used == '0 && fr == '0 && st == S_PICK && qst == Q_IDLE && !ask_v;
        end

    // pages whose commands can be answered: given up or good, and all their data are in
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) rq <= '0;
        else        for (int v = 0; v < NU; v++) rq[v] <= dead[v] && ca[v] == cc[v];

    // ------------------------------------------------------------ time limit
    // One unit per cycle. A place that has just been taken still shows its old time for a moment (young). The largest limit
    // is all ones: no age is above it, so the largest age counts, too; it stays for 1,024 cycles.
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pre  <= '0;
            now  <= '0;
            scan <= '0;
            {y1, y2, y3, y4} <= '0;
        end else begin
            pre  <= pre + 1'b1;
            if (&pre) now <= now + 1'b1;
            scan <= scan + 1'b1;
            {y1, y2, y3, y4} <= {young[scan], y1, y2, y3};
        end
    always_ff @(posedge clk) begin
        {scan1, scan2, scan3, scan4} <= {scan, scan1, scan2, scan3};
        tm_q <= tm_rdata;
        age  <= now - tm_q;
        over <= cfg_t_collect != '0 && (age > cfg_t_collect || age == '1);
    end
    assign to_set    = over && live[scan4] && !young[scan4];
    assign tm_re     = 1'b1;
    assign tm_raddr  = scan;
    assign tm_we     = fresh;
    assign tm_waddr  = fu;
    assign tm_wdata  = now;

    // ------------------------------------------------------------ pieces that have come in: the first beat clears the others
    always_comb begin
        ar_we    = bt_valid;
        ar_waddr = bt_x[UN_LG+5:6];
        ar_wdata = bt_junk ? '0 : 64'd1 << bt_x[5:0];
        ar_wmask = none[ar_waddr] ? '1 : 64'd1 << bt_x[5:0];
    end

    // ------------------------------------------------------------ reads of a waiting page
    // If it waits twice, the open one counts, even if nothing of it has come in: the other one holds older data.
    logic [NU-1:0]  pwm, pwo, pwm_q;
    logic           pw_some;
    logic           pw_v1, pw_v2;
    logic [PL_LG:0] tag1, tag2;
    unit_t          pu2;
    always_comb begin
        for (int v = 0; v < NU; v++) pwm[v] = live[v] && pw_page == PAGE_W'(key[v]);
        pwo     = pwm & ~closed;
        pw_some = |pwo ? |(pwo & ~none) : |(pwm & ~none);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pw_hit  <= 1'b0;
            pw_part <= 1'b0;
            {pw_v1, pw_v2} <= '0;
        end else begin
            pw_hit  <= |pwm || pw_in;
            pw_part <= pw_some;
            pw_v1   <= pw_valid && pw_some;
            pw_v2   <= pw_v1;
        end
    always_ff @(posedge clk) begin
        pwm_q <= |pwo ? pwo : pwm;
        tag1  <= pw_tag;
        tag2  <= tag1;
        pu2   <= enc(pwm_q);
    end
    assign fq_valid = pw_v2;
    assign fq_unit  = pu2;
    assign fq_tag   = tag2;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_hv:   assert property (@(posedge clk) disable iff (!rst_n) st == S_DEC && op inside {O_CMD, O_ASKED, O_DONE} |-> $onehot0(hv))
        else $error("a page twice in the table");
    a_pwo:  assert property (@(posedge clk) disable iff (!rst_n) pw_v1 |-> $onehot(pwm_q)) else $error("a page twice, open");
    a_ask:  assert property (@(posedge clk) disable iff (!rst_n) fresh |-> ask_rdy);
    a_beat: assert property (@(posedge clk) disable iff (!rst_n) bt_valid |-> used[bt_x[UN_LG+5:6]] && ca[bt_x[UN_LG+5:6]] < cc[bt_x[UN_LG+5:6]])
        else $error("beat for a page that does not wait for it");
    a_rep:  assert property (@(posedge clk) disable iff (!rst_n) rp_valid |-> rep[rp_unit] == R_NONE && started[rp_unit]);
    a_open: assert property (@(posedge clk) disable iff (!rst_n) st == S_ACT && op inside {O_OPENED, O_DONE, O_FAILED, O_ERF} |-> live[u] && started[u]);
    a_one:  assert property (@(posedge clk) disable iff (!rst_n) st == S_ACT && (h_u || h_next || h_p0) |-> $onehot(h_set))
        else $error("two pages of a block have their turn");
    a_fu:   assert property (@(posedge clk) disable iff (!rst_n) fresh |-> !used[fu]);
    a_fc:   assert property (@(posedge clk) disable iff (!rst_n) fq_valid |-> fc[fq_unit] != 2'd3);
    a_free: assert property (@(posedge clk) disable iff (!rst_n) fr_go |-> !live[fr_i] && !askp[fr_i] && fc[fr_i] == '0);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
