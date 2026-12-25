// attn_seq: turns jobs into beats.
//
// Two kinds of job run through the same rows:
//  - matrix product: job_outs outputs of job_beats beats of weights each, stored one after
//    another in 4 KiB blocks from job_addr on;
//  - attention: a list of 4 KiB blocks of key/value vectors. Each block goes down the rows
//    twice, as key pass K (64 beats) and as value pass V (48 beats).
//
//   jobs, block list -> fetch -> memory port -> slots of the KV buffer -> passes -> row 0
//
// A value pass has to wait until the rows have turned the scores of its key pass into
// probabilities. The key pass of the next block fills that time: K0 K1 V0 K2 V1 ... The list
// of blocks runs on across jobs, so also the first key pass of a job lies between the last
// two value passes of the job before, and no cycle is lost at the seam either.
//
// A job's operands lie in one of two banks. The bank belongs to the job from its acceptance
// until x_busy falls: after the last row has read it, or, for attention, after the running
// sums have been read out (nj_done). Attention overwrites the words from 16 on.
`default_nettype none
module attn_seq import attn_pkg::*; #(
    parameter int ROWS    = 128,
    parameter int SLOT_LG = 3,                  // blocks in the KV buffer, log2
    parameter int HA_W    = 21,                 // block address of the memory port
    parameter int HT_W    = 5,                  // its tag
    parameter int TAG_W   = 8,
    parameter int OUT_W   = 16,
    parameter int BANK_LG = 7,                  // words per operand bank, log2; with 6, beats from 64 on lie in the other bank
    parameter int NR      = 64,                 // rows per result port
    localparam int NP     = ROWS > NR ? ROWS / NR : 1
) (
    input  wire                             clk,
    input  wire                             rst_n,
    // jobs; their operands have been accepted before or in the same cycle
    input  wire                             job_valid,
    output logic                            job_ready,
    input  wire                             job_att,        // attention, else matrix product
    input  wire                             job_bank,
    input  wire  [TOK_W-1:0]                job_tok,        // rows, 1..ROWS
    input  wire  [TAG_W-1:0]                job_tag,
    input  wire  [HA_W-1:0]                 job_addr,       // matrix product: first block of the weights
    input  wire  [7:0]                      job_beats,      //   inputs / 64, 1..128
    input  wire  [OUT_W-1:0]                job_outs,       //   outputs, >= 1
    input  wire                             job_psum,       //   add partial sums
    output logic [1:0]                      x_busy,         // do not load this bank
    input  wire  [1:0]                      ld_pend,        // operand words still on their way
    // blocks of the attention jobs in the order of the jobs
    input  wire                             blk_valid,
    output logic                            blk_ready,
    input  wire  [HA_W-1:0]                 blk_addr,
    input  wire  [4:0]                      blk_len,        // tokens that count, 0..16
    input  wire                             blk_last,       // of the job
    // memory: 4 KiB blocks, 16 words of 256 bytes in order, blocks in any order
    output logic                            kr_valid,
    input  wire                             kr_ready,
    output logic [HA_W-1:0]                 kr_addr,
    output logic [HT_W-1:0]                 kr_tag,
    input  wire                             kd_valid,
    input  wire  [HT_W-1:0]                 kd_tag,
    // beat to read from the buffer; the same beat reaches row 0 one cycle later
    output logic                            rd_v,
    output logic                            rd_vp,
    output logic [SLOT_LG-1:0]              rd_slot,
    output logic [5:0]                      rd_beat,
    output logic                            v,
    output beat_t                           b,
    // result ports: names of a job, room for one more output
    output logic [NP-1:0]                   yi_valid,
    input  wire  [NP-1:0]                   yi_ready,
    output logic [TAG_W-1:0]                yi_tag,
    output logic [OUT_W-1:0]                yi_outs,
    output logic                            yi_psum,
    output logic [NP-1:0][$clog2(NR):0]     yi_rows,
    output logic                            rsv,            // rsv_n = yi_rows of the running job
    output logic [NP-1:0][$clog2(NR):0]     rsv_n,
    input  wire  [NP-1:0]                   room,
    // attention jobs whose sums are complete
    output logic                            nj_valid,
    output logic                            nj_bank,
    output logic [TOK_W-1:0]                nj_tok,
    output logic [TAG_W-1:0]                nj_tag,
    input  wire  [1:0]                      nj_done
);
    localparam int NS   = 1 << SLOT_LG;
    localparam int N_W1 = $clog2(NR) + 1;
    localparam bit WIDE = BANK_LG < XA_W;       // a long matrix product needs both banks
    typedef logic [SLOT_LG:0] ptr_t;

    typedef struct packed {
        logic             att;
        logic [1:0]       use_x;                // banks in use
        logic             bank;
        logic             psum;
        logic [TOK_W-1:0] tok;
        logic [TAG_W-1:0] tag;
        logic [7:0]       beats;
        logic [OUT_W-1:0] outs;
    } job_t;
    typedef struct packed {
        logic [1:0]       job;
        logic             first;                // block of its job
        logic             last;
        logic [4:0]       len;
        logic [5:0]       top;                  // last beat
    } slot_t;

    // ------------------------------------------------------------ jobs and fetch
    typedef enum logic [1:0] {F_IDLE, F_MUL, F_GET} f_state_t;
    f_state_t               fs;
    job_t  [3:0]            jq;
    slot_t [NS-1:0]         sl;
    logic  [NS-1:0][4:0]    words;              // arrived per slot
    logic  [2:0]            j_wp, j_rp;
    ptr_t                   ap, kp, vp, fp;     // next slot to fill, for K, for V, to be freed
    logic                   f_att, f_first, f_last, f_take, slot_free, job_take, job_end;
    logic  [1:0]            f_job;
    logic  [HA_W-1:0]       f_addr;
    logic  [OUT_W+7:0]      f_left;             // beats still to fetch
    logic  [1:0][3:0]       pend;               // jobs per bank
    logic  [1:0]            pend_max, use_new;
    assign pend_max  = {&pend[1], &pend[0]};
    assign job_ready = fs == F_IDLE && !(j_wp[1:0] == j_rp[1:0] && j_wp[2] != j_rp[2]) && pend_max == '0;
    assign job_take  = job_valid && job_ready;
    assign use_new   = WIDE && !job_att && int'(job_beats) > (1 << BANK_LG) ? 2'b11 : {job_bank, ~job_bank};
    assign slot_free = (ap ^ fp) != ptr_t'(NS);
    assign blk_ready = fs == F_GET && f_att && slot_free && !kr_valid;
    assign f_take    = fs == F_GET && slot_free && !kr_valid && (blk_valid || !f_att);
    assign f_last    = f_att ? blk_last : f_left <= (OUT_W+8)'(KB);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            fs       <= F_IDLE;
            j_wp     <= '0;
            ap       <= '0;
            kr_valid <= 1'b0;
        end else begin
            j_wp <= j_wp + 3'(job_take);
            ap   <= ap + ptr_t'(f_take);
            unique case (fs)
                F_IDLE:  if (job_take) fs <= job_att ? F_GET : F_MUL;
                F_MUL:   fs <= F_GET;
                default: if (f_take && f_last) fs <= F_IDLE;
            endcase
            if (f_take)        kr_valid <= 1'b1;
            else if (kr_ready) kr_valid <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (job_take) begin
            jq[j_wp[1:0]] <= '{att: job_att, use_x: use_new, bank: job_bank, psum: job_psum, tok: job_tok,
                               tag: job_tag, beats: job_beats, outs: job_outs};
            f_job   <= j_wp[1:0];
            f_att   <= job_att;
            f_addr  <= job_addr;
            f_first <= 1'b1;
        end
        if (fs == F_MUL) f_left <= jq[f_job].outs * jq[f_job].beats;
        if (f_take) begin
            f_first <= 1'b0;
            f_addr  <= f_addr + 1'b1;
            f_left  <= f_left - (OUT_W+8)'(KB);
            kr_addr <= f_att ? blk_addr : f_addr;
            kr_tag  <= HT_W'(ap[SLOT_LG-1:0]);
            sl[ap[SLOT_LG-1:0]] <= '{job: f_job, first: f_first, last: f_last, len: blk_len,
                                     top: f_att || !f_last ? 6'(KB - 1) : f_left[5:0] - 1'b1};
        end
    end

    // a block is there when its 16 words have come
    logic [SLOT_LG-1:0] kd_slot;
    assign kd_slot = kd_tag[SLOT_LG-1:0];
    always_ff @(posedge clk) begin
        if (kd_valid) words[kd_slot] <= words[kd_slot] + 1'b1;
        if (f_take)   words[ap[SLOT_LG-1:0]] <= '0;
    end

    // ------------------------------------------------- next pass, looked up ahead
    // The registers behind the look-up follow a pointer with one cycle delay.
    slot_t      ks, vs, kn;                     // slot at kp, at vp
    job_t       kj, vj, kjn;
    logic       k_ok, k_go, v_go, k_start, v_start, sel;
    logic [1:0] gap;                            // blocks between their two passes
    logic [1:0] acc_busy;                       // running sums in this bank, not read out yet
    logic [4:0] p_tmr;
    assign kn  = sl[kp[SLOT_LG-1:0]];
    assign kjn = jq[kn.job];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) k_ok <= 1'b0;
        else        k_ok <= !k_start && kp != ap && words[kp[SLOT_LG-1:0]][4] &&
                            (!kn.first || ((kjn.use_x & (acc_busy | ld_pend)) == '0 && (kjn.att || &yi_ready)));
    always_ff @(posedge clk) begin
        ks <= kn;
        kj <= kjn;
        vs <= sl[vp[SLOT_LG-1:0]];
        vj <= jq[sl[vp[SLOT_LG-1:0]].job];
    end

    // -------------------------------------------------------------------- passes
    logic             act, is_v, fire, pass_end, ob_last, last_ok;
    logic [5:0]       beat;
    slot_t            s;                        // of the running pass
    job_t             j;
    logic [SLOT_LG-1:0] slot;
    logic [6:0]       ob;                       // matrix product: beat of the output
    logic [5:0]       sp;                       // cycles until rows of the next output may end
    logic             room_q;
    assign sel      = !act || pass_end;
    // An open value pass waits only if there is something else to do.
    assign k_go     = k_ok && (kj.att ? !gap[1] : gap == '0);
    assign v_go     = gap[1] || (gap[0] && p_tmr == '0);
    assign k_start  = sel && k_go;
    assign v_start  = sel && !k_go && v_go;
    assign ob_last  = 8'(ob) == j.beats - 1'b1;
    // sp keeps outputs apart: the rows deliver one sum per cycle and port, and room_q shows a
    // reservation only after four cycles.
    assign last_ok  = sp == '0 && room_q;
    assign fire     = act && (j.att || !ob_last || last_ok);
    assign pass_end = fire && beat == s.top;
    assign job_end  = pass_end && s.last && (is_v || !j.att);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            act      <= 1'b0;
            kp       <= '0;
            vp       <= '0;
            fp       <= '0;
            j_rp     <= '0;
            gap      <= '0;
            acc_busy <= '0;
            p_tmr    <= '0;
            sp       <= '0;
            room_q   <= 1'b0;
        end else begin
            if (sel) act <= k_start || v_start;
            kp   <= kp + ptr_t'(k_start);
            vp   <= vp + ptr_t'(v_start || (k_start && !kj.att));   // weights have no value pass
            fp   <= fp + ptr_t'(pass_end && (is_v || !j.att));
            j_rp <= j_rp + 3'(job_end);
            gap  <= gap + 2'(k_start && kj.att) - 2'(v_start);
            for (int i = 0; i < 2; i++)
                if (k_start && kj.att && ks.first && kj.bank == 1'(i)) acc_busy[i] <= 1'b1;
                else if (nj_done[i])                                   acc_busy[i] <= 1'b0;
            // the scores of the running key pass are not ready before its end
            if (k_start && kj.att)                          p_tmr <= 5'(P_GAP - 2);
            else if (p_tmr != '0 && !(act && j.att && !is_v)) p_tmr <= p_tmr - 1'b1;
            if (fire && !j.att && ob_last)
                sp <= |j.tok[TOK_W-1:$clog2(NR)] ? 6'(NR - 1) : |j.tok[TOK_W-1:2] ? j.tok[5:0] - 1'b1 : 6'd3;
            else if (sp != '0) sp <= sp - 1'b1;
            room_q <= &room;
        end
    always_ff @(posedge clk) begin
        if (k_start) begin
            s    <= ks;
            j    <= kj;
            slot <= kp[SLOT_LG-1:0];
        end else if (v_start) begin
            s     <= vs;
            s.top <= 6'(VB - 1);
            j     <= vj;
            slot  <= vp[SLOT_LG-1:0];
        end
        if (sel) is_v <= v_start;
        if (sel) beat <= '0;
        else if (fire) beat <= beat + 1'b1;
        if (k_start && ks.first) ob <= '0;
        else if (fire)           ob <= ob_last ? '0 : ob + 1'b1;
    end

    // ---------------------------------------------------------- beat, registered
    beat_t b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rd_v <= 1'b0;
            v    <= 1'b0;
            rsv  <= 1'b0;
        end else begin
            rd_v <= fire;
            v    <= rd_v;
            rsv  <= fire && !j.att && ob_last;
        end
    always_ff @(posedge clk) begin
        if (fire) begin
            rd_vp   <= is_v;
            rd_slot <= slot;
            rd_beat <= beat;
            b1.att  <= j.att;
            b1.vp   <= is_v;
            b1.j0   <= s.first;
            b1.msk  <= 5'(beat[5:2]) >= s.len;
            b1.tok  <= j.tok;
            if (!j.att) begin
                b1.first <= ob == '0;
                b1.last  <= ob_last;
                b1.bank  <= j.bank ^ (WIDE && ob[XA_W-1]);
                b1.addr  <= WIDE ? {1'b0, ob[XA_W-2:0]} : ob;
            end else begin
                b1.first <= is_v ? beat == '0 : beat[1:0] == '0;
                b1.last  <= !is_v && beat[1:0] == '1;
                b1.bank  <= j.bank;
                b1.addr  <= is_v ? XA_W'(ACC0) + XA_W'(beat) : XA_W'(beat[1:0]);
            end
        end
        if (rd_v) b <= b1;
    end

    // -------------------------------------------------------------- result ports
    function automatic logic [NP-1:0][N_W1-1:0] share(input logic [TOK_W-1:0] tok);
        for (int p = 0; p < NP; p++)
            share[p] = int'(tok) >= (p + 1) * NR ? N_W1'(NR) : int'(tok) > p * NR ? N_W1'(int'(tok) - p * NR) : '0;
    endfunction
    logic [NP-1:0][N_W1-1:0] kn_rows;
    assign kn_rows = share(kj.tok);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) yi_valid <= '0;
        else
            for (int p = 0; p < NP; p++) yi_valid[p] <= k_start && ks.first && !kj.att && kn_rows[p] != '0;
    always_ff @(posedge clk) begin
        if (k_start) begin
            yi_tag  <= kj.tag;
            yi_outs <= kj.outs;
            yi_psum <= kj.psum;
            yi_rows <= kn_rows;
        end
        rsv_n <= yi_rows;
    end

    // ------------------------------------------------- end of a job, bank released
    // Matrix product: the last row reads its operand ROWS + 2 cycles after the last beat was
    // decided here. Attention: row 0 has written its last sums after 7 cycles.
    localparam int ND = 6;
    logic [ROWS+1:0][1:0]    rel;
    logic [ND-1:0]           nd;
    logic [TOK_W-1:0]        e_tok;
    logic [TAG_W-1:0]        e_tag;
    logic                    e_bank;
    assign nj_valid = nd[ND-1];
    assign {nj_bank, nj_tok, nj_tag} = {e_bank, e_tok, e_tag};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rel  <= '0;
            nd   <= '0;
            pend <= '0;
        end else begin
            rel <= {rel[ROWS:0], job_end && !j.att ? j.use_x : 2'b00};
            nd  <= {nd[ND-2:0], job_end && j.att};
            for (int i = 0; i < 2; i++)
                pend[i] <= pend[i] + 4'(job_take && use_new[i]) - 4'(rel[ROWS+1][i]) - 4'(nj_done[i]);
        end
    always_ff @(posedge clk)
        if (job_end && j.att) {e_bank, e_tok, e_tag} <= {j.bank, j.tok, j.tag};     // next one >= 48 cycles later
    assign x_busy = {pend[1] != '0, pend[0] != '0};

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_kr:   assert property (@(posedge clk) disable iff (!rst_n) kr_valid && !kr_ready |=> kr_valid && $stable(kr_addr) && $stable(kr_tag));
    a_job:  assert property (@(posedge clk) disable iff (!rst_n) job_take |-> job_tok != '0 && int'(job_tok) <= ROWS &&
                             (job_att || (job_beats != '0 && job_beats <= 8'(1 << XA_W) && job_outs != '0)));
    // The sums are wide enough for 128 blocks of the largest numbers.
    logic [7:0] n_blk;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                      n_blk <= '0;
        else if (blk_valid && blk_ready) n_blk <= blk_last ? '0 : n_blk + 1'b1;
    a_long: assert property (@(posedge clk) disable iff (!rst_n) n_blk < 8'd128);
    a_len:  assert property (@(posedge clk) disable iff (!rst_n) blk_valid && blk_ready |-> blk_len <= 5'(NT));
    a_data: assert property (@(posedge clk) disable iff (!rst_n) kd_valid |-> !words[kd_slot][4]);
    a_gap:  assert property (@(posedge clk) disable iff (!rst_n) gap != 2'd3);
    // A key pass that leaves two blocks open is followed by a value pass without a gap: the
    // probabilities of the older block are about to be overwritten.
    a_next: assert property (@(posedge clk) disable iff (!rst_n) pass_end && !is_v && gap[1] |-> v_start);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
