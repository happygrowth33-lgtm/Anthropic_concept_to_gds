// brg_wtx: words of the memory plane on their way to the other die, sending side.
//
//   three rows of the mesh -> store with one place per word (the place is in the header, soc.md 5.5) -> queue of places, in the order of arrival
//   -> thirteen flits for twelve words -> brg_fdi
//
// A word stays in the store until the tile hears that it is stored in the other die (ACK what = 1, `back_*`). So a lost link costs nothing: the queue goes
// back to the word that the other side names. If the other side has forgotten the session (`drop`), every word that waits for its ACK is reported as lost
// (`lost_*`), and brg_regs sends its ACK, so that no tile waits for ever. `dead`: no link for a long time, every word that comes is lost at once.
// Words that are no writes (BLK, OPR, VEC) have 16 places here; they are free again when the other side has passed the word on.
`default_nettype none
module brg_wtx import brg_pkg::*, mesh_pkg::*, soc_rec_pkg::*; #(
    parameter int LG = 6                        // 2^LG words may wait in the store of the other bridge or be on their way
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               stop,             // take nothing from the mesh
    input  wire  [2:0]        mo_valid,
    output wire  [2:0]        mo_ready,
    input  wire  [2:0][MW-1:0] mo_d,
    // link
    input  wire               up,
    input  wire               dead,
    input  wire               drop,
    input  wire               load,
    input  wire  [7:0]        p_got,
    input  wire  [7:0]        p_taken,
    output wire               busy,
    output wire               d_valid,
    input  wire               d_ready,
    output wire  [BODY-1:0]   d_body,
    output wire  [6:0]        d_mark,
    output wire  [5:0]        d_num,
    // ACKs of the other die, on their way to a tile of this one
    input  wire               back_v,
    input  wire  [9:0]        back_place,
    input  wire               quiet,            // none of them is in the queue behind the link
    output logic              lost_v,
    input  wire               lost_ready,
    output logic [HDR_MEM-1:0] lost_h,
    output logic [3:0]        err,              // pulses: word not for the other die; no such place; place in use; ACK that nobody waits for
    output wire               n_word,           // counts: a word came in
    // RAMs: words 656 x 2,116; order 1,024 x 10
    output wire               st_we,
    output wire  [9:0]        st_waddr,
    output wire  [MW-1:0]     st_wdata,
    output wire               st_re,
    output wire  [9:0]        st_raddr,
    input  wire  [MW-1:0]     st_rdata,
    output wire               q_we,
    output wire  [9:0]        q_waddr,
    output wire  [9:0]        q_wdata,
    output wire               q_re,
    output wire  [9:0]        q_raddr,
    input  wire  [9:0]        q_rdata
);
    localparam logic [3:0] HWR = 4'(KIND_HWR);
    localparam int H = 2048;                    // lowest bit of the header in a word
    typedef enum logic [2:0] {W_IDLE, W_WAIT, W_SCAN, W_READ, W_GIVE, W_END} walk_t;
    walk_t       ws;
    logic [9:0]  wa;                            // place that is looked at
    assign busy = ws != W_IDLE;

    // ------------------------------------------------------------ out of the mesh: one register per row, then one word per cycle
    logic [2:0]          in_v, hwr, far, sound, can, gnt, take;
    logic [2:0][MW-1:0]  in_d;
    logic [1:0]          last;                  // row that was served last
    logic                opened;                // the link has been up since the reset
    st_a_t [2:0]         sa;
    logic                oth_full, lost_free, go, go_st;
    logic [3:0]          oth_w;
    assign mo_ready  = {3{(opened || dead) && !stop}} & (~in_v | take);
    assign lost_free = !lost_v || lost_ready;
    always_comb
        for (int r = 0; r < 3; r++) begin
            hwr[r]   = in_d[r][H + HDR_KIND_LSB +: HDR_KIND_W] == HWR;
            far[r]   = in_d[r][H + HDR_FAR_LSB];
            sa[r]    = st_addr(in_d[r][H + HDR_PLACE_LSB +: HDR_PLACE_W]);
            sound[r] = far[r] && (!hwr[r] || sa[r].ok);
            can[r]   = in_v[r] && (hwr[r] || !sound[r] || !oth_full);
        end
    // the rows take turns: first the one behind the last
    always_comb
        unique case (last)
            2'd0:    gnt = can[1] ? 3'b010 : can[2] ? 3'b100 : {2'b00, can[0]};
            2'd1:    gnt = can[2] ? 3'b100 : can[0] ? 3'b001 : {1'b0, can[1], 1'b0};
            default: gnt = can[0] ? 3'b001 : can[1] ? 3'b010 : {can[2], 2'b00};
        endcase
    assign go    = ws == W_IDLE && !drop && (!dead || lost_free);
    assign take  = gnt & {3{go}};
    assign go_st = |(take & sound) && !dead;
    logic [MW-1:0] w_d;
    logic [9:0]    w_a;
    logic          w_hwr;
    always_comb begin
        w_d = '0; w_a = '0;
        for (int r = 0; r < 3; r++) if (gnt[r]) begin
            w_d |= in_d[r];
            w_a |= sa[r].a;
        end
        w_hwr = |(gnt & hwr);
        if (!w_hwr) w_a = 10'(N_HWR) + 10'(oth_w);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            in_v <= '0; last <= '0; opened <= 1'b0; err <= '0;
        end else begin
            in_v   <= (mo_valid & mo_ready) | (in_v & ~take);
            if (take != '0) last <= {take[2], take[1]};
            opened <= opened || up;
            err    <= {back_v && !pend[back_a], go_st && pend[w_a], |(take & far & ~sound), |(take & ~far)};
        end
    for (genvar r = 0; r < 3; r++) begin : g_in
        always_ff @(posedge clk) if (mo_ready[r]) in_d[r] <= mo_d[r];
    end
    assign {st_we, st_waddr, st_wdata} = {go_st, w_a, w_d};
    assign n_word = take != '0;

    // ------------------------------------------------------------ which places wait for their ACK
    logic [N_ST-1:0] pend;
    logic [9:0]      back_a;
    logic            oth_back;                  // the oldest of the 16 places is free again
    logic [3:0]      oth_r;
    st_a_t           back_s;
    assign back_s = st_addr(back_place);
    assign back_a = back_s.a;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pend <= '0;
        else begin
            if (back_v)       pend[back_a] <= 1'b0;
            if (oth_back)     pend[10'(N_HWR) + 10'(oth_r)] <= 1'b0;
            if (ws == W_READ) pend[wa]     <= 1'b0;
            if (go_st)        pend[w_a]    <= 1'b1;
        end

    // ------------------------------------------------------------ order of the words: [head of the queue] -> address of the store -> word
    // `sent`: number of the next word that goes into a flit. The words of the queue behind it are still here, so the queue can go back.
    logic [10:0] q_w, q_r, sent;
    logic        qv, q_by, wv, w_go, q_free, by, new_ok, p_go;
    logic [9:0]  q_ba;
    logic [7:0]  back_n;
    assign back_n = sent[7:0] - p_got;
    assign {q_we, q_waddr, q_wdata} = {go_st, q_w[9:0], w_a};
    assign w_go   = qv && (!wv || p_go) && up;
    assign q_free = !qv || w_go;
    assign q_re   = q_free && q_r != q_w && !busy && !load;
    assign q_raddr = q_r[9:0];
    assign by     = q_free && q_r == q_w && go_st;              // nothing waits: past the RAM
    assign st_re  = w_go || (ws == W_SCAN && pend[wa]);
    assign st_raddr = busy ? wa : q_by ? q_ba : q_rdata;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {q_w, q_r, sent, qv, wv, q_by} <= '0;
        end else begin
            qv   <= q_re || by || (qv && !w_go);
            wv   <= w_go || (wv && !p_go);
            if (q_re || by) begin q_r <= q_r + 1'b1; q_by <= by; end
            if (go_st) q_w  <= q_w + 1'b1;
            if (p_go)  sent <= sent + 1'b1;
            if (load && !busy) begin            // go on where the other side is
                sent <= sent - 11'(back_n);
                q_r  <= sent - 11'(back_n);
                {qv, wv} <= '0;
            end
            if (busy) {qv, wv} <= '0;
            if (ws == W_END) {q_w, q_r, sent} <= '0;
        end
    always_ff @(posedge clk) if (by) q_ba <= w_a;

    // ------------------------------------------------------------ words into flits: twelve words, thirteen flits
    logic [N_PH-1:0]         ph;                // flit of the run
    logic                    rest, room;        // the end of a word waits; the other side has a place
    logic [WU-1:0][UW-1:0]   nw;                // the new word
    localparam int KEEP = WU - STEP * (N_PH - 1);       // lowest unit that can come in the next flit: 13
    logic [WU-1:KEEP][UW-1:0] od;               // of the word before it
    logic [WU-1:0][UW-1:0]   ow;
    logic [FU-1:0][UW-1:0]   fl;
    logic [3:0]              ph_n;
    logic [7:0]              under;             // words under way
    assign nw      = (WU*UW)'(st_rdata);
    assign ow      = {od, (KEEP*UW)'(0)};
    assign new_ok  = wv && room && !ph[N_PH-1];
    assign d_valid = rest || new_ok;
    assign p_go    = new_ok && d_ready;
    assign d_mark  = {ph_n, 1'b0, rest, new_ok};
    assign d_num   = sent[5:0];
    assign d_body  = fl;
    assign under   = sent[7:0] + 8'(p_go) - p_taken;
    always_comb begin
        ph_n = '0;
        for (int k = 0; k < N_PH; k++) if (ph[k]) ph_n |= 4'(k);
        for (int p = 0; p < FU; p++) begin
            fl[p] = '0;
            for (int k = 0; k < N_PH; k++)
                if (ph[k]) fl[p] |= p >= STEP * k ? nw[(p + WU - STEP * k) % WU] : ow[(p + WU - STEP * k) % WU];
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ph <= N_PH'(1); rest <= 1'b0; room <= 1'b0;
        end else begin
            if (d_valid && d_ready) begin
                rest <= new_ok;
                ph   <= new_ok ? ph << 1 : N_PH'(1);
            end
            if (!up) begin rest <= 1'b0; ph <= N_PH'(1); end
            room <= up && under < 8'(1 << LG);
        end
    always_ff @(posedge clk) if (d_ready) od <= nw[WU-1:KEEP];

    // ------------------------------------------------------------ the 16 places for words that are no writes: in turn, free when the other side has passed them on
    logic [(1<<LG)-1:0] is_oth;                 // of the words under way
    logic [7:0]         rel;                    // words that were looked at for this
    logic [4:0]         oth_n;
    logic               step, oth_new, same;    // same: p_taken belongs to the session of these words; it does until the session is over, link or not
    assign oth_full = oth_n[4];
    assign step     = same && !drop && rel != p_taken && !(8'(p_taken - rel) >= 8'd128);
    assign oth_back = step && is_oth[rel[LG-1:0]];
    assign oth_new  = go_st && !w_hwr;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {rel, oth_n, oth_w, oth_r, same} <= '0;
        else begin
            same  <= !drop && (up || same);
            rel   <= rel + 8'(step);
            oth_n <= oth_n + 5'(oth_new) - 5'(oth_back);
            oth_w <= oth_w + 4'(oth_new);
            oth_r <= oth_r + 4'(oth_back);
            if (ws == W_END) {rel, oth_n, oth_w, oth_r} <= '0;
        end
    always_ff @(posedge clk) if (p_go) is_oth[sent[LG-1:0]] <= st_rdata[H + HDR_KIND_LSB +: HDR_KIND_W] != HWR;

    // ------------------------------------------------------------ the session is over: every place that waits for its ACK is reported
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ws <= W_IDLE; wa <= '0; lost_v <= 1'b0;
        end else begin
            if (lost_ready) lost_v <= 1'b0;
            case (ws)
                W_IDLE:  begin
                    wa <= '0;
                    if (drop) ws <= W_WAIT;
                    if (dead && !drop && |(take & sound)) lost_v <= 1'b1;
                end
                W_WAIT:  if (quiet) ws <= W_SCAN;               // ACKs that came before still count
                W_SCAN:  if (pend[wa]) ws <= W_READ;
                         else if (wa == 10'(N_ST - 1)) ws <= W_END;
                         else wa <= wa + 1'b1;
                W_READ:  ws <= W_GIVE;
                W_GIVE:  if (lost_free) begin
                             lost_v <= 1'b1;
                             ws     <= W_SCAN;
                         end
                default: ws <= W_IDLE;                          // W_END: all counts begin again
            endcase
        end
    always_ff @(posedge clk) if (lost_free) lost_h <= busy ? st_rdata[H +: HDR_MEM] : w_d[H +: HDR_MEM];

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic armed;                                // assertions count from the first reset on, not on the random values before it
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    a_under: assert property (@(posedge clk) disable iff (!rst_n || !armed) up |-> 8'(sent[7:0] - p_taken) <= 8'(1 << LG));
    a_full:  assert property (@(posedge clk) disable iff (!rst_n || !armed) 11'(q_w - q_r) <= 11'(N_ST));
    a_run:   assert property (@(posedge clk) disable iff (!rst_n || !armed) !rest |-> ph == N_PH'(1));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
