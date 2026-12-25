// hbf_wr_ans: every write command has a slot in here from the moment hbf_wr_dir has looked at it until its answer is out.
//
//   al_*  a new command: refused or part of a waiting page   -> its slot, chained behind the last one of the same port and ID
//   rf_*  a refused one whose data have all come in          -> answer
//   rq    a page is finished, or given up and its data are in -> walk along its commands, one answer each
//
// Order (AXI): the answers of commands of one port with equal IDs leave in the order of the commands. A command behind
// another one of its class waits with its code in the table; when the one before is answered, it follows at once. A class
// is {port, ID[OID_W-1:0]}: with OID_W < 14, IDs that are equal in these bits are answered in order, too.
//
// One operation starts every second cycle and touches each table at a fixed time, so that operations never meet:
//   new command    c0 read LAST        c1 write LAST, IDN of the one before, ST, WHO, UN, first slot of the page
//                                      c2 write UN of the last command of the page
//   answer         c0 read ST, WHO, UN c1 read LAST and IDN, or store the code / stop here     c2 write LAST, slot is free
// A new command waits one cycle more behind an answer, because it reads LAST at once.
//
// A port that does not take its answers holds up only itself: a walk that finds it full puts the answer into the list of
// that port and goes on. The list runs through UN, whose entry of this command the walk has just read for the last time.
`default_nettype none
module hbf_wr_ans
    import hbf_pkg::*, hbf_wr_pkg::*;
#(
    parameter int CM_LG = 10,                   // 2**CM_LG write commands may wait
    parameter int UN_LG = 6,                    // 2**UN_LG pages
    parameter int OID_W = 12,                   // ID bits that make a class, at most 14
    parameter int KEEP  = 32                    // slots kept for commands that are refused
) (
    input  wire                         clk,
    input  wire                         rst_n,
    output logic                        up,         // the tables have been cleared after the reset
    output logic                        idle,       // no command waits in here

    // hbf_wr_dir: new command, in the slot fs_slot
    output logic                        fs_valid,
    output logic [CM_LG-1:0]            fs_slot,
    output logic                        low,        // only slots for commands that are refused are left
    input  wire                         al_valid,
    output logic                        al_ready,
    input  wire  [1:0]                  al_port,
    input  wire  [ID_W-1:0]             al_id,
    input  wire                         al_ref,     // refused, with this code; its page does not matter
    input  code_t                       al_code,
    input  wire  [UN_LG-1:0]            al_unit,
    input  wire                         al_first,   // first command of the page
    input  wire  [CM_LG-1:0]            al_prev,    // else its last one so far
    // hbf_wr_in: the last beat of a refused command has come in
    input  wire  [3:0]                  rf_valid,
    input  wire  [3:0][CM_LG-1:0]       rf_slot,
    output logic [3:0]                  rf_ready,
    // hbf_wr_dir: pages whose commands are to be answered; un_code belongs to un_unit
    input  wire  [(1<<UN_LG)-1:0]       rq,
    output logic [UN_LG-1:0]            un_unit,
    input  code_t                       un_code,
    output logic                        un_done,    // one cycle: every command of page un_dunit has its answer
    output logic [UN_LG-1:0]            un_dunit,

    // host
    output logic [3:0]                  b_valid,
    input  wire  [3:0]                  b_ready,
    output logic [3:0][ID_W-1:0]        b_id,
    output logic [3:0][2:0]             b_resp,
    output logic [3:0][USER_W-1:0]      b_user,

    // tables, reads take one cycle
    output logic                        who_we,         // {port, ID} of a slot
    output logic [CM_LG-1:0]            who_waddr,
    output logic [ID_W+1:0]             who_wdata,
    output logic                        who_re,
    output logic [CM_LG-1:0]            who_raddr,
    input  wire  [ID_W+1:0]             who_rdata,
    output logic                        st_we,          // {behind another one, answer is known, code}
    output logic [CM_LG-1:0]            st_waddr,
    output logic [8:0]                  st_wdata,
    output logic                        st_re,
    output logic [CM_LG-1:0]            st_raddr,
    input  wire  [8:0]                  st_rdata,
    output logic                        un_we,          // next command of the page (the last one points to itself), later
                                                        // of the list of answers that wait for room at the port
    output logic [CM_LG-1:0]            un_waddr,
    output logic [CM_LG-1:0]            un_wdata,
    output logic                        un_re,
    output logic [CM_LG-1:0]            un_raddr,
    input  wire  [CM_LG-1:0]            un_rdata,
    output logic                        idn_we,         // next command of the class
    output logic [CM_LG-1:0]            idn_waddr,
    output logic [CM_LG-1:0]            idn_wdata,
    output logic                        idn_re,
    output logic [CM_LG-1:0]            idn_raddr,
    input  wire  [CM_LG-1:0]            idn_rdata,
    output logic                        la_we,          // {there is one, last command} of a class
    output logic [OID_W+1:0]            la_waddr,
    output logic [CM_LG:0]              la_wdata,
    output logic                        la_re,
    output logic [OID_W+1:0]            la_raddr,
    input  wire  [CM_LG:0]              la_rdata,
    output logic                        uf_we,          // first command of a page that has no answer yet
    output logic [UN_LG-1:0]            uf_waddr,
    output logic [CM_LG-1:0]            uf_wdata,
    output logic                        uf_re,
    output logic [UN_LG-1:0]            uf_raddr,
    input  wire  [CM_LG-1:0]            uf_rdata,
    output logic                        fr_we,          // free slots
    output logic [CM_LG-1:0]            fr_waddr,
    output logic [CM_LG-1:0]            fr_wdata,
    output logic                        fr_re,
    output logic [CM_LG-1:0]            fr_raddr,
    input  wire  [CM_LG-1:0]            fr_rdata
);
    localparam int NU    = 1 << UN_LG;
    localparam int NC    = 1 << CM_LG;
    localparam int CL_W  = OID_W + 2;
    localparam int SW    = CL_W > CM_LG ? CL_W : CM_LG;
    localparam int BQ_LG = 2;                   // answers that wait at a port
    typedef logic [CM_LG-1:0] slot_t;
    typedef enum logic [2:0] {T_NEW, T_CHAIN, T_LIST, T_REF, T_WALK} op_t;
    typedef struct packed {
        logic   blocked;                        // behind another command of its class
        logic   known;                          // its answer is known
        code_t  code;
    } st_t;

    // ------------------------------------------------------------ after the reset: clear LAST, fill the list of free slots
    logic [SW:0] ini;
    assign up = ini[SW];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)   ini <= '0;
        else if (!up) ini <= ini + 1'b1;

    // ------------------------------------------------------------ free slots
    slot_t          fr_wp, fr_rp;
    logic [CM_LG:0] fr_n;                       // in the list
    logic [CM_LG:0] left;                       // free slots, also the next one and the one on its way there
    logic           fr_pend, fr_push, al_go;
    slot_t          p2_s;                       // the slot of the operation in c2, below
    logic           p2_free;                    // ... which gives the slot back
    assign fr_push  = p2_free;
    assign fr_we    = !up ? ini < (SW+1)'(NC) : fr_push;
    assign fr_waddr = up ? fr_wp : slot_t'(ini);
    assign fr_wdata = up ? p2_s : slot_t'(ini);
    assign fr_re    = up && !fr_pend && (!fs_valid || al_go) && fr_n != '0;
    assign fr_raddr = fr_rp;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            fr_wp    <= '0;
            fr_rp    <= '0;
            fr_n     <= (CM_LG+1)'(NC);
            left     <= (CM_LG+1)'(NC);
            fr_pend  <= 1'b0;
            fs_valid <= 1'b0;
            low      <= 1'b0;
        end else begin
            if (fr_push)          fr_wp <= fr_wp + 1'b1;
            if (fr_re)            fr_rp <= fr_rp + 1'b1;
            if (fr_push != fr_re) fr_n  <= fr_push ? fr_n + 1'b1 : fr_n - 1'b1;
            if (fr_push != al_go) left  <= fr_push ? left + 1'b1 : left - 1'b1;
            fr_pend  <= fr_re;
            fs_valid <= fr_pend || (fs_valid && !al_go);
            low      <= left < (CM_LG+1)'(KEEP);
        end
    always_ff @(posedge clk) if (fr_pend) fs_slot <= fr_rdata;

    // ------------------------------------------------------------ what starts now: c0
    logic                   p1_v, p2_ans;       // an operation is in c1; an answer is in c2
    logic                   free0;
    logic [3:0]             room;               // the port can take one more answer
    logic [3:0]             ch_v;               // slot ch_s follows an answer that has gone out (one per port)
    slot_t [3:0]            ch_s;
    logic                   wk_v;               // walk: at slot wk_s of page un_unit
    slot_t                  wk_s;
    logic [3:0]             ls_v;               // answers in the list of a port: first and last
    slot_t [3:0]            ls_h, ls_t;
    logic [3:0]             ch_rq, ls_rq, rf_rq;
    logic                   ch_any, ls_any, rf_any, go, go_ch, go_ls, go_rf, go_wk, turn;
    logic [1:0]             ch_i, ls_i, rf_i;
    slot_t                  s0;
    assign free0 = up && !p1_v;
    assign al_ready = fs_valid && free0 && !p2_ans;                 // without al_valid: no way from hbf_wr_dir and back in one cycle
    assign al_go    = al_valid && al_ready;
    assign ch_rq = ch_v & room;
    assign ls_rq = ls_v & room & ~ch_v;
    assign rf_rq = rf_valid & room & ~ch_v;
    assign go    = free0 && !(al_valid && fs_valid);
    assign go_ch = go && ch_any;
    assign go_ls = go && !ch_any && ls_any;
    assign go_rf = go && !ch_any && !ls_any && rf_any && (!wk_v || turn);
    assign go_wk = go && !ch_any && !ls_any && wk_v && (!rf_any || !turn);
    hbf_rr #(.N(4)) u_ch (.clk, .rst_n, .req(ch_rq), .any(ch_any), .idx(ch_i), .done(go_ch), .done_idx(ch_i));
    hbf_rr #(.N(4)) u_ls (.clk, .rst_n, .req(ls_rq), .any(ls_any), .idx(ls_i), .done(go_ls), .done_idx(ls_i));
    hbf_rr #(.N(4)) u_rf (.clk, .rst_n, .req(rf_rq), .any(rf_any), .idx(rf_i), .done(go_rf), .done_idx(rf_i));
    assign s0        = go_ch ? ch_s[ch_i] : go_ls ? ls_h[ls_i] : go_rf ? rf_slot[rf_i] : wk_s;
    assign st_raddr  = s0;
    assign who_raddr = s0;
    assign un_raddr  = s0;
    assign st_re     = go_ch || go_ls || go_rf || go_wk;
    assign who_re    = st_re;
    assign un_re     = go_ls || go_wk;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) turn <= 1'b0;
        else if (go_rf || go_wk) turn <= go_wk;

    // ------------------------------------------------------------ c1
    op_t                    p1_t;
    slot_t                  p1_s, p1_prev;
    logic [1:0]             p1_port;
    logic [ID_W-1:0]        p1_id;
    logic                   p1_ref, p1_first;
    code_t                  p1_code;
    logic [UN_LG-1:0]       p1_unit;
    st_t                    st_q;
    logic [1:0]             w_port;
    logic [ID_W-1:0]        w_id;
    logic                   pv, ok1, last1;     // the class has a command; the answer goes on to c2; last command of the page
    slot_t                  prev1;
    assign st_q           = st_rdata;
    assign {w_port, w_id} = who_rdata;
    assign {pv, prev1}    = la_rdata;
    assign last1          = un_rdata == p1_s;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) p1_v <= 1'b0;
        else        p1_v <= al_go || st_re;
    always_ff @(posedge clk) begin
        p1_t     <= al_go ? T_NEW : go_ch ? T_CHAIN : go_ls ? T_LIST : go_rf ? T_REF : T_WALK;
        p1_s     <= al_go ? fs_slot : s0;
        p1_port  <= al_go ? al_port : go_ch ? ch_i : go_ls ? ls_i : rf_i;
        p1_id    <= al_id;
        p1_ref   <= al_ref;
        p1_code  <= al_go ? al_code : un_code;
        p1_unit  <= al_unit;
        p1_first <= al_first;
        p1_prev  <= al_prev;
    end

    logic                   ans1, st_new, st_wait, st_free, put1, adv1;
    logic                   r1;                 // room at the port of the slot
    code_t                  code1;
    always_comb begin
        r1      = room[w_port] && (p1_t == T_CHAIN || !ch_v[w_port]);
        code1   = p1_t == T_WALK ? p1_code : st_q.code;
        ans1    = 1'b0;
        st_wait = 1'b0;                         // the answer is known now, it has to wait
        st_free = 1'b0;                         // nobody before it any more, but its answer is not known yet
        put1    = 1'b0;                         // the port is full: into its list
        adv1    = 1'b0;
        st_new  = p1_v && p1_t == T_NEW;
        if (p1_v)
            case (p1_t)
            T_CHAIN: begin
                ans1    = st_q.known && r1;
                st_free = !st_q.known;
            end
            T_LIST: ans1 = r1;
            T_REF: begin
                ans1    = !st_q.blocked && r1;
                st_wait = st_q.blocked;
            end
            T_WALK: begin
                ans1    = !st_q.blocked && r1;
                st_wait = st_q.blocked;
                put1    = !st_q.blocked && !r1;
                adv1    = 1'b1;
            end
            default: ;
            endcase
    end
    always_comb begin
        rf_ready = '0;
        if (p1_v && p1_t == T_REF && (ans1 || st_wait)) rf_ready[p1_port] = 1'b1;
    end

    // tables written in c1
    assign st_we     = st_new || st_wait || st_free || put1;
    assign st_waddr  = p1_s;
    assign st_wdata  = st_new ? {pv, 1'b0, p1_code} : {st_wait, st_wait || put1, code1};
    assign who_we    = st_new;
    assign who_waddr = p1_s;
    assign who_wdata = {p1_port, p1_id};
    assign idn_we    = st_new && pv;
    assign idn_waddr = prev1;
    assign idn_wdata = p1_s;
    assign uf_we     = st_new && !p1_ref && p1_first;
    assign uf_waddr  = p1_unit;
    assign uf_wdata  = p1_s;
    // tables read in c0 or c1
    assign la_re     = al_go || ans1;
    assign la_raddr  = al_go ? {al_port, al_id[OID_W-1:0]} : {w_port, w_id[OID_W-1:0]};
    assign idn_re    = ans1;
    assign idn_raddr = p1_s;

    // ------------------------------------------------------------ c2
    logic                   p2_app, more;               // more: another command of its class waits
    logic [1:0]             p2_port;
    logic [ID_W-1:0]        p2_id;
    logic [CL_W-1:0]        p2_k;
    code_t                  p2_code;
    slot_t                  p2_prev;
    logic                   p2_new;
    logic                   unused_lav;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            p2_free <= 1'b0;
            p2_ans  <= 1'b0;
            p2_app  <= 1'b0;
        end else begin
            p2_free <= ans1;
            p2_ans  <= p1_v && p1_t != T_NEW;
            p2_app  <= st_new && !p1_ref && !p1_first;
        end
    always_ff @(posedge clk) begin
        p2_s    <= p1_s;
        p2_port <= w_port;
        p2_id   <= w_id;
        p2_k    <= p1_t == T_NEW ? {p1_port, p1_id[OID_W-1:0]} : {w_port, w_id[OID_W-1:0]};
        p2_code <= code1;
        p2_prev <= p1_prev;
    end
    assign p2_new            = st_new;          // LAST of a new command is written in its c1
    assign {unused_lav, more} = {la_rdata[CM_LG], la_rdata[CM_LG-1:0] != p2_s};
    assign la_we    = !up || p2_new || (p2_free && !more);
    assign la_waddr = !up ? CL_W'(ini) : p2_new ? {p1_port, p1_id[OID_W-1:0]} : p2_k;
    assign la_wdata = {up && p2_new, p1_s};
    // the page's list: a new command points to itself, the one before it to the new one a cycle later
    assign un_we    = st_new || p2_app || (put1 && ls_v[w_port]);
    assign un_waddr = st_new ? p1_s : p2_app ? p2_prev : ls_t[w_port];
    assign un_wdata = p2_app ? p2_s : p1_s;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ls_v <= '0;
        else if (put1) ls_v[w_port] <= 1'b1;
        else if (p1_v && p1_t == T_LIST && ans1 && ls_h[p1_port] == ls_t[p1_port]) ls_v[p1_port] <= 1'b0;
    always_ff @(posedge clk)
        if (put1) begin
            ls_t[w_port] <= p1_s;
            if (!ls_v[w_port]) ls_h[w_port] <= p1_s;
        end else if (p1_v && p1_t == T_LIST && ans1) ls_h[p1_port] <= un_rdata;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ch_v <= '0;
        else begin
            if (go_ch) ch_v[ch_i] <= 1'b0;
            if (p1_v && p1_t == T_CHAIN && st_q.known && !r1) ch_v[p1_port] <= 1'b1;
            if (p2_free && more) ch_v[p2_port] <= 1'b1;
        end
    always_ff @(posedge clk) if (p2_free && more) ch_s[p2_port] <= idn_rdata;

    // ------------------------------------------------------------ walks along the commands of a page
    logic [NU-1:0]          seen;               // is being walked, or was, and hbf_wr_dir has not taken it back yet
    logic [NU-1:0]          pick;
    logic                   pk_any, wk_ld, wk_rd;
    logic [UN_LG-1:0]       pk_i;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pick <= '0;
        else        pick <= rq & ~seen;
    hbf_rr #(.N(NU)) u_wk (.clk, .rst_n, .req(pick & ~seen), .any(pk_any), .idx(pk_i), .done(wk_ld), .done_idx(pk_i));
    assign wk_ld    = up && !wk_v && !wk_rd && pk_any && !p1_v;
    assign uf_re    = wk_ld;
    assign uf_raddr = pk_i;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wk_v    <= 1'b0;
            wk_rd   <= 1'b0;
            seen    <= '0;
            un_done <= 1'b0;
        end else begin
            wk_rd   <= wk_ld;
            un_done <= adv1 && last1;
            if (wk_rd)              wk_v <= 1'b1;
            else if (adv1 && last1) wk_v <= 1'b0;
            seen <= seen & rq;
            if (wk_ld) seen[pk_i] <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (wk_ld) un_unit <= pk_i;
        if (wk_rd)      wk_s <= uf_rdata;
        else if (adv1)  wk_s <= un_rdata;
        un_dunit <= un_unit;
    end

    // ------------------------------------------------------------ answers on their way to the host
    logic [3:0][BQ_LG:0]    n;
    logic [3:0]             bq_rdy;
    for (genvar p = 0; p < 4; p++) begin : port
        code_t      c;
        wire        push = p2_free && p2_port == 2'(p);
        wire        pop  = b_valid[p] && b_ready[p];
        hbf_fifo #(.W(ID_W + $bits(code_t)), .LG(BQ_LG)) u_b (
            .clk, .rst_n, .i_valid(push), .i_ready(bq_rdy[p]), .i_data({p2_id, p2_code}),
            .o_valid(b_valid[p]), .o_ready(b_ready[p]), .o_data({b_id[p], c}));
        // AWUSER[1:0] of a command with a field that is not defined comes back
        assign b_user[p] = c[3:0] == ST_FIELD ? {3'd0, c[3:0], c[5:4]} : {c, 2'b00};
        assign b_resp[p] = c[3:0] == ST_OK ? RESP_OKAY : RESP_SLVERR;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)           n[p] <= '0;
            else if (push != pop) n[p] <= push ? n[p] + 1'b1 : n[p] - 1'b1;
        assign room[p] = !n[p][BQ_LG];
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) idle <= 1'b0;
        else        idle <= up && left == (CM_LG+1)'(NC) && b_valid == '0 && !p1_v;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_bfull: assert property (@(posedge clk) disable iff (!rst_n) p2_free |-> bq_rdy[p2_port]) else $error("answer lost");
    a_last:  assert property (@(posedge clk) disable iff (!rst_n) p2_free |-> unused_lav) else $error("class without a last command");
    a_chain: assert property (@(posedge clk) disable iff (!rst_n) p2_free && more |-> !ch_v[p2_port]) else $error("two chains at one port");
    a_block: assert property (@(posedge clk) disable iff (!rst_n) p1_v && p1_t == T_CHAIN |-> st_q.blocked);
    a_known: assert property (@(posedge clk) disable iff (!rst_n) p1_v && p1_t inside {T_REF, T_WALK} |-> !st_q.known);
    a_list:  assert property (@(posedge clk) disable iff (!rst_n) p1_v && p1_t == T_LIST |-> st_q.known && !st_q.blocked);
    a_un:    assert property (@(posedge clk) disable iff (!rst_n) p2_app |-> !st_new && !put1) else $error("two links at once");
    a_port:  assert property (@(posedge clk) disable iff (!rst_n) p1_v && p1_t inside {T_REF, T_LIST, T_CHAIN} |-> w_port == p1_port);
    a_left:  assert property (@(posedge clk) disable iff (!rst_n) fr_push |-> left != (CM_LG+1)'(NC)) else $error("slot freed twice");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
