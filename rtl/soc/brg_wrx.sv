// brg_wrx: words of the memory plane that come from the other die, receiving side.
//
//   flits -> words -> store of 2^LG words -> one list per row -> a free place at the port -> the row of the mesh
//
// A write (HWR) needs one of the places 96 to 127 of its port. The number of the place in the sending bridge goes into a table, and when the port says that
// the word is stored (`ack_*`), brg_stx reads it there and tells the tile in the other die. The words of a row stand in order; if the first one finds no
// place, only its row waits. A new session (`drop`) keeps the words that are here, but their ACKs end in this bridge: the die that sent them was reset.
// They carry the number of their session for that.
`default_nettype none
module brg_wrx import brg_pkg::*, mesh_pkg::*, soc_rec_pkg::*; #(
    parameter int LG     = 6,
    parameter int Y_MID  = Y_MID_DEF,
    parameter int TURN_N = TURN_N_DEF,
    parameter int TURN_S = TURN_S_DEF,
    parameter int FAR_N  = 0,
    parameter int FAR_S  = 12
) (
    input  wire               clk,
    input  wire               rst_n,
    // link
    input  wire               r_valid,
    input  wire  [BODY-1:0]   r_body,
    input  wire  [6:0]        r_mark,
    input  wire  [5:0]        r_num,
    input  wire               drop,
    input  wire               load,             // a new start of the link: the end of a word that had begun does not come any more
    output logic [7:0]        got,
    output logic [7:0]        taken,
    // into the mesh, rows TURN_N, Y_MID, TURN_S
    output wire  [2:0]        mi_valid,
    input  wire  [2:0]        mi_ready,
    output wire  [2:0][MW-1:0] mi_d,
    // ACK of a port, one cycle before the row of the table is wanted
    input  wire               ack_v,
    input  wire  [4:0]        ack_port,         // {x - 1, row}
    input  wire  [4:0]        ack_place,
    input  wire               ack_go,           // it moves on
    output wire               o_live,           // the word belonged to this session
    output wire  [9:0]        o_place,
    output logic [2:0]        err,              // pulses: numbers of the flits do not fit; no such port; ACK for a place that is free
    output wire               n_word,           // counts: a word leaves; a word waits for a place
    output wire               n_wait,
    // RAMs: words 2^LG x 2,116; table 1,024 x 12
    output wire               w_we,
    output wire  [LG-1:0]     w_waddr,
    output wire  [MW-1:0]     w_wdata,
    output wire               w_re,
    output wire  [LG-1:0]     w_raddr,
    input  wire  [MW-1:0]     w_rdata,
    output wire               t_we,
    output wire  [9:0]        t_waddr,
    output wire  [11:0]       t_wdata,
    output wire               t_re,
    output wire  [9:0]        t_raddr,
    input  wire  [11:0]       t_rdata
);
    localparam logic [3:0] HWR = 4'(KIND_HWR);
    localparam int H = 2048;
    localparam int N = 1 << LG;
    logic [1:0] ses;                            // number of the session

    // ------------------------------------------------------------ flits into words: the shift of brg_wtx backwards
    logic [N_PH-1:0]        ph;
    logic                   r_end, r_new;
    logic [FU-1:0][UW-1:0]  fl, hd;             // the flit; beginning of the word whose end is still to come
    logic [WU-1:0][UW-1:0]  sh, wd;
    logic                   done;
    assign fl    = r_body;
    assign r_end = r_mark[1];
    assign r_new = r_mark[0];
    assign done  = r_valid && r_end;
    always_comb begin
        for (int k = 0; k < N_PH; k++) ph[k] = r_mark[6:3] == 4'(k);
        for (int u = 0; u < WU; u++) begin
            logic tail;                         // this unit is in the second of the two flits
            sh[u] = '0; tail = 1'b0;
            for (int k = 0; k < N_PH; k++) begin
                if ((u + STEP * k) % WU < FU && ph[k]) sh[u] |= fl[((u + STEP * k) % WU) % FU];
                if (u + STEP * k >= WU) tail |= ph[k];
            end
            wd[u] = tail || u >= FU ? sh[u] : hd[u % FU];
        end
    end
    always_ff @(posedge clk) if (r_valid) hd <= sh[FU-1:0];

    // ------------------------------------------------------------ store: any free row
    logic [N-1:0]    full;
    logic            nf_v, half;                // a free row is known; a word has begun
    logic [LG-1:0]   nf, h_s;
    logic            h_v, rd;
    logic [LG-1:0]   rd_s;
    logic [HDR_MEM-1:0] hh;
    assign w_we    = done;
    assign w_waddr = nf;
    assign w_wdata = MW'(wd);
    function automatic logic [LG:0] first_free(input logic [N-1:0] f);
        first_free = '0;
        for (int i = N - 1; i >= 0; i--) if (!f[i]) first_free = {1'b1, LG'(i)};
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            full <= '0; nf_v <= 1'b0; nf <= '0; h_v <= 1'b0; half <= 1'b0; got <= '0; ses <= '0;
        end else begin
            if (rd)   full[rd_s] <= 1'b0;
            if (done) full[nf]   <= 1'b1;
            {nf_v, nf} <= first_free(full | (N'(nf_v) << nf));  // the one that is known now counts as taken: it may be in the next cycle
            if (nf_v && !done) {nf_v, nf} <= {1'b1, nf};
            h_v <= done;
            if (r_valid) begin
                half <= r_new;
                if (r_end) got <= got + 1'b1;
            end
            if (load) half <= 1'b0;
            if (drop) begin got <= '0; ses <= ses + 1'b1; end
        end
    always_ff @(posedge clk) if (done) {hh, h_s} <= {w_wdata[H +: HDR_MEM], nf};

    // ------------------------------------------------------------ one list per row, linked through the rows of the store
    logic [N-1:0][LG-1:0]  nxt;
    logic [N-1:0][4:0]     s_port;
    logic [N-1:0][1:0]     s_ses;
    logic [2:0][LG-1:0]    head, tail;
    logic [2:0][LG:0]      cnt;
    logic [1:0]            h_row;
    logic                  h_hwr, h_bad;
    logic [4:0]            h_port;
    logic [XM_W-1:0]       h_xm;
    logic [YM_W-1:0]       h_ym;
    assign h_xm  = hh[HDR_XM_LSB +: XM_W];
    assign h_ym  = hh[HDR_YM_LSB +: YM_W];
    assign h_hwr = hh[HDR_KIND_LSB +: HDR_KIND_W] == HWR;
    assign h_row = !h_hwr ? 2'd1 : (h_ym & YM_W'((1 << Y_MID) - 1)) != '0 ? 2'd0 : 2'd2;
    always_comb begin
        h_port = '0;
        for (int x = 1; x < 9; x++) if (h_xm[x]) h_port[4:2] |= 3'(x - 1);
        h_port[1:0] = h_ym[TURN_N] ? 2'd1 : h_ym[TURN_S] ? 2'd2 : h_ym[FAR_S] ? 2'd3 : 2'd0;
        h_bad = h_hwr && (h_xm[8:1] == '0 || !(h_ym[TURN_N] || h_ym[TURN_S] || h_ym[FAR_N] || h_ym[FAR_S]));
    end
    logic [2:0] gnt;                            // row whose first word leaves
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cnt <= '0;
        else for (int r = 0; r < 3; r++) cnt[r] <= cnt[r] + (LG+1)'(h_v && h_row == 2'(r)) - (LG+1)'(gnt[r]);
    always_ff @(posedge clk) begin
        for (int r = 0; r < 3; r++) begin
            if (gnt[r]) head[r] <= nxt[head[r]];
            if (h_v && h_row == 2'(r)) begin
                if (cnt[r] == (LG+1)'(gnt[r])) head[r] <= h_s;         // the list is empty or becomes empty now
                if (cnt[r] != '0) nxt[tail[r]] <= h_s;                 // the last row of an empty list may belong to another list by now
                tail[r] <= h_s;
            end
        end
        if (h_v) begin s_port[h_s] <= h_port; s_ses[h_s] <= ses; end
    end

    // ------------------------------------------------------------ places 96 to 127 of 32 ports; one free place of each port is always known
    logic [31:0][31:0] used;
    logic [31:0]       c_v;
    logic [31:0][4:0]  c_p;
    logic              al;                      // a place is given out
    logic [4:0]        al_port;
    for (genvar p = 0; p < 32; p++) begin : g_p
        logic        mine;
        logic [31:0] taken_now;
        assign mine      = al && al_port == 5'(p);
        assign taken_now = used[p] | (32'(c_v[p]) << c_p[p]);
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                used[p] <= '0; c_v[p] <= 1'b0; c_p[p] <= '0;
            end else begin
                if (ack_v && ack_go && ack_port == 5'(p)) used[p][ack_place] <= 1'b0;
                if (mine) used[p][c_p[p]] <= 1'b1;
                if (mine || !c_v[p]) begin
                    c_v[p] <= taken_now != '1;
                    c_p[p] <= '0;
                    for (int i = 31; i >= 0; i--) if (!taken_now[i]) c_p[p] <= 5'(i);
                end
            end
    end
    assign t_re    = ack_v && ack_go;
    assign t_raddr = {ack_port, ack_place};
    assign o_live  = t_rdata[11:10] == ses;
    assign o_place = t_rdata[9:0];

    // ------------------------------------------------------------ the first word of a row leaves: it needs a place at the port and one in the pair of registers before the mesh
    logic [2:0]        can, blocked;
    logic [1:0]        turn;
    logic [2:0][1:0]   ob_n;
    logic [2:0]        o_r;                     // the word that comes out of the RAM now is for this row
    logic [4:0]        o_c;
    logic              o_hwr;
    logic [6:0]        o_t;                     // {port, session} for the table
    logic [2:0][4:0]   hp;                      // port of the first word
    always_comb begin
        for (int r = 0; r < 3; r++) begin
            hp[r]      = s_port[head[r]];
            blocked[r] = cnt[r] != '0 && r != 1 && !c_v[hp[r]];
            can[r]     = cnt[r] != '0 && !blocked[r] && (ob_n[r] + 2'(o_r[r]) < 2'd2 || (mi_valid[r] && mi_ready[r]));
        end
        unique case (turn)
            2'd0:    gnt = can[1] ? 3'b010 : can[2] ? 3'b100 : {2'b00, can[0]};
            2'd1:    gnt = can[2] ? 3'b100 : can[0] ? 3'b001 : {1'b0, can[1], 1'b0};
            default: gnt = can[0] ? 3'b001 : can[1] ? 3'b010 : {can[2], 2'b00};
        endcase
        rd_s    = '0;
        al_port = '0;
        for (int r = 0; r < 3; r++) if (gnt[r]) begin
            rd_s    |= head[r];
            al_port |= hp[r];
        end
    end
    assign rd      = gnt != '0;
    assign al      = gnt[0] || gnt[2];
    assign w_re    = rd;
    assign w_raddr = rd_s;
    assign n_word  = rd;
    assign n_wait  = blocked != '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            o_r <= '0; turn <= '0; taken <= '0; err <= '0;
        end else begin
            o_r <= gnt;
            if (rd) turn <= {gnt[2], gnt[1]};
            taken <= drop ? taken - got + 8'(rd) - 8'(done) : taken + 8'(rd);
            err   <= {ack_v && ack_go && !used[ack_port][ack_place], h_v && h_bad,
                      r_valid && ((r_new && r_num != 6'(got + 8'(r_end))) || (r_end != half))};
        end
    always_ff @(posedge clk) begin
        o_c   <= c_p[al_port];
        o_hwr <= al;
        o_t   <= {al_port, s_ses[rd_s]};
    end
    assign t_we    = o_r != '0 && o_hwr;
    assign t_waddr = {o_t[6:2], o_c};
    assign t_wdata = {o_t[1:0], w_rdata[H + HDR_PLACE_LSB +: HDR_PLACE_W]};

    // ------------------------------------------------------------ two registers before each row
    logic [MW-1:0] od;
    always_comb begin
        od = w_rdata;
        od[H + HDR_FAR_LSB] = 1'b0;
        if (o_hwr) od[H + HDR_PLACE_LSB +: HDR_PLACE_W] = {5'b00011, o_c};
    end
    for (genvar r = 0; r < 3; r++) begin : g_o
        logic [1:0][MW-1:0] b;
        logic               w, q;
        assign mi_valid[r] = ob_n[r] != '0;
        assign mi_d[r]     = b[q];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {ob_n[r], w, q} <= '0;
            else begin
                ob_n[r] <= ob_n[r] + 2'(o_r[r]) - 2'(mi_valid[r] && mi_ready[r]);
                w       <= w ^ o_r[r];
                q       <= q ^ (mi_valid[r] && mi_ready[r]);
            end
        for (genvar i = 0; i < 2; i++) begin : g_b
            always_ff @(posedge clk) if (o_r[r] && w == 1'(i)) b[i] <= od;
        end
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    logic armed;                                // assertions count from the first reset on, not on the random values before it
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    a_room:  assert property (@(posedge clk) disable iff (!rst_n || !armed) done |-> nf_v && !full[nf]);    // the other side counts the places
    a_out:   assert property (@(posedge clk) disable iff (!rst_n || !armed) !(o_r[0] && ob_n[0] == 2'd2 && !mi_ready[0]) && !(o_r[1] && ob_n[1] == 2'd2 && !mi_ready[1])
                              && !(o_r[2] && ob_n[2] == 2'd2 && !mi_ready[2]));
    a_place: assert property (@(posedge clk) disable iff (!rst_n || !armed) al |-> c_v[al_port] && !used[al_port][c_p[al_port]]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
