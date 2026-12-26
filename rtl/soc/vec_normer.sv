// vec_normer: norm_rope_q8 between two places of the RAM of a cluster.
//
//   command --> check --+--> norm_rope_q8 <-- numbers: lines of 128 BF16 from src on, times 2**exp
//                       |        ^    |
//                       |        |    +--> E4M3: 8 bytes per beat, collected in a line, to dst8;  FP4: codes and scales as a packet of activations wants them, to dst4
//                       +--> gains, 8 FP16 per beat, read ahead in lines
//
// The unit takes a gain exactly one cycle after it has asked for it and cannot wait. So the last beat of a vector goes in only after the first two lines of its
// gains (or all, if it has fewer) have been read; from then on the reader, which comes first at the RAM, is always ahead: a line lasts 16 cycles.
`default_nettype none
module vec_normer
    import soc_rec_pkg::*;
    import vec_pkg::*;
(
    input  wire                 clk,
    input  wire                 rst_n,
    // command: the first nine words of a vec_norm
    input  wire                 c_valid,
    output logic                c_ready,
    input  wire  [287:0]        c_d,
    output logic [NM_LG:0]      open,
    output logic                e_norm,         // a command that is not allowed: nothing is done
    // RAM: numbers, gains; data one cycle after a grant
    output logic                x_req,
    input  wire                 x_gnt,
    output logic [RAM_LG-1:0]   x_addr,
    output logic                g_req,
    input  wire                 g_gnt,
    output logic [RAM_LG-1:0]   g_addr,
    input  wire  [2047:0]       r_data,
    // results
    output logic                y_req,
    input  wire                 y_gnt,
    output logic [RAM_LG-1:0]   y_addr,
    output logic [255:0]        y_be,
    output logic [2047:0]       y_data,
    output logic                z_req,
    input  wire                 z_gnt,
    output logic [RAM_LG-1:0]   z_addr,
    output logic [255:0]        z_be,
    output logic [2047:0]       z_data,
    // memories of the unit
    output logic                nb_we, nb_re, na_we, na_re, fr_re,
    output logic [9:0]          nb_wa, nb_ra,
    output logic [159:0]        nb_d,
    input  wire  [159:0]        nb_q,
    output logic [5:0]          na_wa, na_ra,
    output logic [111:0]        na_d,
    input  wire  [111:0]        na_q,
    output logic [4:0]          fr_ra,
    input  wire  [71:0]         fr_q
);
    localparam int N = 1 << NM_LG;
    localparam int GL = 3;                              // lines of gains read ahead
    typedef struct packed {
        logic        bad;
        logic [9:0]  beats;                             // less one
        logic [7:0]  vecs;                              // less one
        logic        plain, rope, e4m3, fp4, same;
        logic [19:0] pos;
        logic [12:0] gain;                              // with the half
        logic [15:0] deps;
        logic        fset;
        logic [5:0]  exp;
        logic [10:0] src, dst8, dst4;
        logic [13:0] total;                             // beats of all vectors
    } norm_t;

    // ------------------------------------------------------------ check, four cycles, then the list of open commands
    norm_t                  ck;
    norm_t [N-1:0]          cq;
    logic                   ck_bad, take, put, done;
    logic [3:0]             ck_t;
    logic [18:0]            ck_n;
    logic [NM_LG:0]         wp, ip, fp, xp, gp, rp, yp, zp, cp;     // written, given to the unit, lines, beats, gains read, gains used, E4M3, FP4, done
    assign c_ready = !open[NM_LG] && ck_t == '0;
    assign take    = c_valid && c_ready;
    assign put     = ck_t[3];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ck_t   <= '0;
            wp     <= '0;
            open   <= '0;
            e_norm <= 1'b0;
        end else begin
            ck_t   <= {ck_t[2:0], take};
            wp     <= wp + (NM_LG+1)'(put);
            open   <= open + (NM_LG+1)'(take) - (NM_LG+1)'(done);
            e_norm <= put && ck.bad;
        end
    always_ff @(posedge clk) begin
        if (take) begin
            ck.bad   <= !c_d[R_VEC_NORM_CMD_LSB+C_BF16] || !(c_d[R_VEC_NORM_CMD_LSB+C_E4M3] || c_d[R_VEC_NORM_CMD_LSB+C_FP4]) || c_d[R_VEC_NORM_FSET_LSB+1]
                     || (c_d[R_VEC_NORM_CMD_LSB+C_ROPE] && c_d[R_VEC_NORM_CMD_LSB+C_BEATS +: 10] < 10'd7) || (c_d[R_VEC_NORM_CMD_LSB+C_FP4] && !c_d[R_VEC_NORM_CMD_LSB+C_BEATS])
                     || c_d[R_VEC_NORM_CMD_LSB+C_BEATS +: 10] > 10'd983 || (c_d[R_VEC_NORM_CMD_LSB+C_FP4] && c_d[R_VEC_NORM_DST4_LSB]);
            ck.beats <= c_d[R_VEC_NORM_CMD_LSB+C_BEATS +: 10];
            ck.vecs  <= c_d[R_VEC_NORM_CMD_LSB+C_VECS +: 8];
            ck.plain <= c_d[R_VEC_NORM_CMD_LSB+C_PLAIN];
            ck.rope  <= c_d[R_VEC_NORM_CMD_LSB+C_ROPE];
            ck.e4m3  <= c_d[R_VEC_NORM_CMD_LSB+C_E4M3];
            ck.fp4   <= c_d[R_VEC_NORM_CMD_LSB+C_FP4];
            ck.same  <= c_d[R_VEC_NORM_CMD_LSB+C_SAME];
            ck.pos   <= c_d[R_VEC_NORM_CMD_LSB+C_POS +: 20];
            ck.gain  <= {c_d[R_VEC_NORM_GHALF_LSB], c_d[R_VEC_NORM_CMD_LSB+C_GAIN +: 12]};
            ck.deps  <= c_d[R_VEC_NORM_CMD_LSB+C_DEPS +: 16];
            ck.fset  <= c_d[R_VEC_NORM_FSET_LSB];
            ck.exp   <= c_d[R_VEC_NORM_EXP_LSB +: 6];
            ck.src   <= c_d[R_VEC_NORM_SRC_LSB +: 11];
            ck.dst8  <= c_d[R_VEC_NORM_DST8_LSB +: 11];
            ck.dst4  <= c_d[R_VEC_NORM_DST4_LSB +: 11];
        end else if (ck_t[2]) ck.bad <= ck.bad || ck_bad;
        ck_n     <= 19'(11'(ck.beats) + 11'd1) * 19'(9'(ck.vecs) + 9'd1);
        ck.total <= ck_n[13:0];
        ck_bad   <= 20'({ck.src, 2'b00}) + 20'(ck_n) > 20'd8192 || (ck.e4m3 && 20'({ck.dst8, 3'b000}) + 20'(ck_n) > 20'd16384)
                 || (ck.fp4 && 20'({ck.dst4, 3'b000}) + 20'(ck_n) > 20'd16384) || (!ck.plain && 20'(ck.gain[11:0]) + (ck.same ? 20'(ck.beats) + 20'd1 : 20'(ck_n)) > 20'd4096);
        if (put) cq[wp[NM_LG-1:0]] <= ck;
    end

    // ------------------------------------------------------------ the unit
    norm_t                  ic;
    logic                   u_v, u_r, ux_v, ux_r, fsel, g_re, y8_v, y8_r, y4_v, y4_r;
    logic [7:0][15:0]       x_q;
    logic [7:0][51:0]       ux;
    logic [11:0]            g_ra;
    logic [127:0]           g_q;
    logic [3:0]             f_a;
    logic [63:0]            y8_d;
    logic [71:0]            y4_d;
    assign ic  = cq[ip[NM_LG-1:0]];
    assign u_v = ip != wp && !ic.bad;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                                          ip <= '0;
        else if (ip != wp && (ic.bad || u_r))                ip <= ip + 1'b1;
    always_ff @(posedge clk) if (u_v && u_r && ic.rope) fsel <= ic.fset;
    always_comb for (int i = 0; i < 8; i++) ux[i] = 52'(x_q[i]);
    assign fr_ra = {fsel, f_a};
    norm_rope_q8 #(.AW(10), .GAW(12), .VW(8), .TAG_W(1), .POS_W(20), .FW(36), .BANK_LG(3), .Q_LG(4)) u_norm (.clk, .rst_n, .cfg_exp_i(6'sd0),
        .cmd_valid(u_v), .cmd_ready(u_r), .cmd_tag(1'b0), .cmd_beats(ic.beats), .cmd_vecs(ic.vecs), .cmd_bf16(1'b1), .cmd_plain(ic.plain), .cmd_rope(ic.rope), .cmd_pos(ic.pos),
        .cmd_e4m3(ic.e4m3), .cmd_fp4(ic.fp4), .cmd_gain(ic.gain[11:0]), .cmd_gain_same(ic.same), .cmd_deps(ic.deps),
        .x_valid(ux_v), .x_ready(ux_r), .x_data(ux), .y8_valid(y8_v), .y8_ready(y8_r), .y8_tag(), .y8_last(), .y8_data(y8_d), .y4_valid(y4_v), .y4_ready(y4_r), .y4_tag(), .y4_last(), .y4_data(y4_d),
        .b_we(nb_we), .b_waddr(nb_wa), .b_wdata(nb_d), .b_re(nb_re), .b_raddr(nb_ra), .b_rdata(nb_q), .g_re, .g_raddr(g_ra), .g_rdata(g_q),
        .f_re(fr_re), .f_addr(f_a), .f_data(fr_q), .a_we(na_we), .a_waddr(na_wa), .a_wdata(na_d), .a_re(na_re), .a_raddr(na_ra), .a_rdata(na_q));

    // ------------------------------------------------------------ numbers: lines from the RAM, two at a time
    norm_t                  fc, xc;
    logic                   f_on, x_gq, x_pop, x_go, x_first, x_vend, x_cend, gate;
    logic [RAM_LG-1:0]      f_line;
    logic [9:0]             f_left;                     // lines still to be read, less one
    logic [1:0]             x_used, x_n;
    logic                   x_wp, x_rp;
    logic [1:0][2047:0]     xl;
    logic [3:0]             lane, lane_q;
    logic [9:0]             xb;
    logic [7:0]             xv;
    logic [127:0]           x_beat;
    assign fc     = cq[fp[NM_LG-1:0]];
    assign x_req  = f_on && !x_used[1];
    assign x_addr = f_line;
    assign xc     = cq[xp[NM_LG-1:0]];
    assign lane   = x_first ? {xc.src[1:0], 2'b00} : lane_q;
    assign x_beat = xl[x_rp][{lane, 7'd0} +: 128];
    assign x_vend = xb == xc.beats;
    assign x_cend = x_vend && xv == xc.vecs;
    assign x_go   = xp != wp && !xc.bad && x_n != '0 && (!ux_v || ux_r) && (!x_vend || xc.plain || gate);
    assign x_pop  = x_go && (lane == '1 || x_cend);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            fp      <= '0;
            xp      <= '0;
            f_on    <= 1'b0;
            x_gq    <= 1'b0;
            x_used  <= '0;
            x_n     <= '0;
            x_wp    <= 1'b0;
            x_rp    <= 1'b0;
            x_first <= 1'b1;
            xb      <= '0;
            xv      <= '0;
            ux_v    <= 1'b0;
        end else begin
            if (!f_on) begin
                if (fp != wp) begin
                    f_on <= !fc.bad;
                    if (fc.bad) fp <= fp + 1'b1;
                end
            end else if (x_gnt && f_left == '0) begin
                f_on <= 1'b0;
                fp   <= fp + 1'b1;
            end
            x_gq   <= x_gnt;
            x_used <= x_used + 2'(x_gnt) - 2'(x_pop);
            x_n    <= x_n + 2'(x_gq) - 2'(x_pop);
            if (x_gq)  x_wp <= !x_wp;
            if (x_pop) x_rp <= !x_rp;
            if (x_go) begin
                x_first <= x_cend;
                xb      <= x_vend ? '0 : xb + 1'b1;
                xv      <= x_cend ? '0 : xv + 8'(x_vend);
            end
            if ((x_go && x_cend) || (xp != wp && xc.bad)) xp <= xp + 1'b1;
            if (x_go)      ux_v <= 1'b1;
            else if (ux_r) ux_v <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (!f_on) begin
            f_line <= fc.src[10:2];
            f_left <= 10'((15'({fc.src[1:0], 2'b00}) + 15'(fc.total) - 15'd1) >> 4);
        end else if (x_gnt) begin
            f_line <= f_line + 1'b1;
            f_left <= f_left - 1'b1;
        end
        if (x_gq) xl[x_wp] <= r_data;
        if (x_go) begin
            lane_q <= lane + 1'b1;
            for (int i = 0; i < 8; i++)
                x_q[i] <= x_beat[16*i+7 +: 8] == '0 ? '0 : {x_beat[16*i+15], x_beat[16*i+7 +: 8] + 8'($signed(xc.exp)), x_beat[16*i +: 7]};
        end
    end

    // ------------------------------------------------------------ gains
    norm_t                  gc, rc;
    logic                   g_on, g_gq, g_pop, g_ready;
    logic [1:0]             g_seen, g_used;             // lines of this vector already read: 0, 1, more
    logic [12:0]            g_a, g_next;                // first gain of this vector, of the one behind it
    logic [RAM_LG-1:0]      g_line;
    logic [6:0]             g_left;                     // lines of this vector still to be read, less one
    logic [7:0]             g_vec, r_vec;
    logic [9:0]             r_beat;
    logic [1:0]             g_wp, g_rp;
    logic [2:0]             g_ok;                       // vectors whose first lines are on their way and whose last beat has not gone in
    logic [GL-1:0][2047:0]  gl;
    assign gc      = cq[gp[NM_LG-1:0]];
    assign rc      = cq[rp[NM_LG-1:0]];
    assign g_next  = {g_a[12], g_a[11:0] + 12'(gc.beats) + 12'd1};
    assign g_req   = g_on && g_used != 2'(GL);
    assign g_addr  = g_line;
    assign g_ready = g_gnt && (g_seen == 2'd1 || (g_seen == '0 && g_left == '0));
    assign gate    = g_ok != '0;
    assign g_pop   = g_re && !rc.plain && (g_ra[3:0] == '1 || r_beat == rc.beats);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            gp     <= '0;
            rp     <= '0;
            g_on   <= 1'b0;
            g_gq   <= 1'b0;
            g_used <= '0;
            g_wp   <= '0;
            g_rp   <= '0;
            g_ok   <= '0;
            r_beat <= '0;
            r_vec  <= '0;
            g_vec  <= '0;
            g_seen <= '0;
        end else begin
            // reader: one cycle to prepare a vector, then a line per grant
            if (!g_on) begin
                if (gp != wp) begin
                    if (gc.bad || gc.plain) gp <= gp + 1'b1;
                    else                    g_on <= 1'b1;
                end
                g_seen <= '0;
            end else if (g_gnt) begin
                g_seen <= g_seen[1] ? g_seen : g_seen + 1'b1;
                if (g_left == '0) begin
                    g_on  <= 1'b0;
                    g_vec <= g_vec == gc.vecs ? '0 : g_vec + 1'b1;
                    if (g_vec == gc.vecs) gp <= gp + 1'b1;
                end
            end
            g_gq   <= g_gnt;
            g_used <= g_used + 2'(g_gnt) - 2'(g_pop);
            g_ok   <= g_ok + 3'(g_ready) - 3'(x_go && x_vend && !xc.plain);
            if (g_gq)  g_wp <= g_wp == 2'(GL-1) ? '0 : g_wp + 1'b1;
            if (g_pop) g_rp <= g_rp == 2'(GL-1) ? '0 : g_rp + 1'b1;
            // the unit takes them
            if (g_re) begin
                r_beat <= r_beat == rc.beats ? '0 : r_beat + 1'b1;
                if (r_beat == rc.beats) r_vec <= r_vec == rc.vecs ? '0 : r_vec + 1'b1;
            end
            if ((g_re && r_beat == rc.beats && r_vec == rc.vecs) || (rp != wp && rc.bad)) rp <= rp + 1'b1;
        end
    logic [12:0] g_first;                               // first gain of the vector that is being prepared
    assign g_first = g_vec == '0 || gc.same ? gc.gain : g_a;
    always_ff @(posedge clk) begin
        if (!g_on) begin
            g_line <= g_first[12:4];
            g_left <= 7'((11'(g_first[3:0]) + 11'(gc.beats)) >> 4);
            g_a    <= g_first;
        end else if (g_gnt) begin
            g_line <= {g_line[RAM_LG-1], g_line[RAM_LG-2:0] + 8'd1};
            g_left <= g_left - 1'b1;
            if (g_left == '0) g_a <= g_next;
        end
        if (g_gq) gl[g_wp] <= r_data;
        if (g_re) g_q <= gl[g_rp][{g_ra[3:0], 7'd0} +: 128];
    end

    // ------------------------------------------------------------ results: E4M3 by lines
    norm_t                  yc, zc;
    logic                   y_go, y_last, y_done, y_end;
    logic [13:0]            y_i, y_p;                   // beat of the command, place in units of 8 bytes
    logic [31:0]            y_m;
    assign yc     = cq[yp[NM_LG-1:0]];
    assign y8_r   = yp != wp && !yc.bad && yc.e4m3 && (!y_req || y_gnt);
    assign y_go   = y8_v && y8_r;
    assign y_p    = {yc.dst8, 3'b000} + y_i;
    assign y_last = y_i == yc.total - 14'd1;
    assign y_done = y_gnt && y_end;
    always_comb for (int i = 0; i < 32; i++) y_be[8*i +: 8] = {8{y_m[i]}};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            yp    <= '0;
            y_i   <= '0;
            y_req <= 1'b0;
        end else begin
            if (y_go) begin
                y_i <= y_last ? '0 : y_i + 1'b1;
                if (y_last) yp <= yp + 1'b1;
            end else if (yp != wp && (yc.bad || !yc.e4m3)) yp <= yp + 1'b1;
            if (y_go)       y_req <= y_last || y_p[4:0] == '1;
            else if (y_gnt) y_req <= 1'b0;
        end
    logic y_fresh;                                      // the next beat begins a new line
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)      y_fresh <= 1'b1;
        else if (y_go)   y_fresh <= y_last || y_p[4:0] == '1;
    always_ff @(posedge clk) if (y_go) begin
        for (int i = 0; i < 32; i++) begin
            if (y_p[4:0] == 5'(i))  {y_m[i], y_data[64*i +: 64]} <= {1'b1, y8_d};
            else if (y_fresh)       y_m[i] <= 1'b0;
        end
        y_addr <= y_p[13:5];
        y_end  <= y_last;
    end

    // ------------------------------------------------------------ results: FP4, two packets of 128 numbers in a line
    logic                   z_go, z_last, z_done, z_end, z_fresh;
    logic [12:0]            z_i;                        // group of 16 numbers of the command
    logic [13:0]            z_p;                        // {line, half, group}
    logic [1:0][7:0]        z_m;
    assign zc     = cq[zp[NM_LG-1:0]];
    assign y4_r   = zp != wp && !zc.bad && zc.fp4 && (!z_req || z_gnt);
    assign z_go   = y4_v && y4_r;
    assign z_p    = {1'b0, zc.dst4[10:1], 3'b000} + 14'(z_i);
    assign z_last = z_i == zc.total[13:1] - 13'd1;
    assign z_done = z_gnt && z_end;
    always_comb begin
        z_be = '0;
        for (int h = 0; h < 2; h++)
            for (int i = 0; i < 8; i++) begin
                z_be[128*h + 8*i +: 8] = {8{z_m[h][i]}};
                z_be[128*h + 64 + i]   = z_m[h][i];
            end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            zp      <= '0;
            z_i     <= '0;
            z_req   <= 1'b0;
            z_fresh <= 1'b1;
        end else begin
            if (z_go) begin
                z_i <= z_last ? '0 : z_i + 1'b1;
                if (z_last) zp <= zp + 1'b1;
            end else if (zp != wp && (zc.bad || !zc.fp4)) zp <= zp + 1'b1;
            if (z_go)       z_req <= z_last || z_p[3:0] == '1;
            else if (z_gnt) z_req <= 1'b0;
            if (z_go)       z_fresh <= z_last || z_p[3:0] == '1;
        end
    always_ff @(posedge clk) if (z_go) begin
        for (int h = 0; h < 2; h++)
            for (int i = 0; i < 8; i++) begin
                if (z_p[3:0] == 4'(8*h + i)) begin
                    z_m[h][i]                       <= 1'b1;
                    z_data[1024*h + 64*i +: 64]     <= y4_d[63:0];
                    z_data[1024*h + 512 + 8*i +: 8] <= y4_d[71:64];
                end else if (z_fresh) z_m[h][i] <= 1'b0;
            end
        z_addr <= z_p[12:4];
        z_end  <= z_last;
    end

    // ------------------------------------------------------------ done, in the order of the commands
    norm_t                  dc;
    logic [NM_LG:0]         n8, n4;                     // finished results nobody has counted yet
    assign dc   = cq[cp[NM_LG-1:0]];
    assign done = cp != wp && (dc.bad || ((!dc.e4m3 || n8 != '0) && (!dc.fp4 || n4 != '0)));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cp <= '0;
            n8 <= '0;
            n4 <= '0;
        end else begin
            cp <= cp + (NM_LG+1)'(done);
            n8 <= n8 + (NM_LG+1)'(y_done) - (NM_LG+1)'(done && !dc.bad && dc.e4m3);
            n4 <= n4 + (NM_LG+1)'(z_done) - (NM_LG+1)'(done && !dc.bad && dc.fp4);
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_gain: assert property (@(posedge clk) disable iff (!rst_n) g_re && !rc.plain |-> g_used > 2'(g_gq));     // the line is there
    a_xl:   assert property (@(posedge clk) disable iff (!rst_n) x_gq |-> !x_n[1]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
