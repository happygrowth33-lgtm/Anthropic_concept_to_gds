// hbm4_pc: one HBM4 pseudo-channel (simulation model, not a design).
//
// Structure and timing come from hbm4_params.json through hbm4_cfg_pkg. Every device clock
// can carry one row command and one column command. The host clock may be slower: up to PH
// device clocks are handed over per clk cycle, n_ck says how many; with n_ck = 1 this is a
// plain device with one command slot per clock.
//
//   write data   32 bytes, wanted at the clock WL after the command
//   read data    32 bytes, given at the clock RL + 2 after the command, when the burst is complete
//
// How the rules are read:
//   an activate takes 1.5 clocks: the next row command comes 2 clocks later at the earliest, and
//   what follows it (tRCD, tRAS) counts from its last clock edge; activate to activate, or to
//   refresh, counts from start to start
//   an auto-precharge starts when tRTP or write recovery and tRAS are over, tRP counts from there
//   a command that breaks a rule still takes effect, so later commands are judged as usual
`default_nettype none
module hbm4_pc
    import hbm4_pkg::*, hbm4_cfg_pkg::*;
#(
    parameter int RATE   = 9375,        // Mb/s per pin, a rate of hbm4_params.json; +pin_rate goes first
    parameter int PRESET = 0,           // 0 slow, 1 ccdl4, 2 fast; +preset goes first
    parameter int PH     = 4,
    parameter int ID     = 0,           // place in the stack, part of the initial contents
    parameter bit LOG    = 1'b1,        // number 0 writes the trace file; off for a second set of models beside the first
    parameter int N_SID  = HBM4_SID,
    parameter int ROWS   = HBM4_ROWS,
    parameter bit LOUD   = 1            // print the first violation
) (
    input  wire                   clk,
    input  wire                   rst_n,
    input  wire  [2:0]            n_ck,
    input  row_cmd_t [PH-1:0]     row,
    input  col_cmd_t [PH-1:0]     col,
    input  wire  [PH-1:0]         wd_valid,
    input  wire  [PH-1:0][255:0]  wd_data,
    output logic [PH-1:0]         rd_valid,
    output logic [PH-1:0][255:0]  rd_data,

    output logic [31:0]           n_viol,           // commands that broke a rule
    output logic [31:0]           first_rules,      // rules broken by the first of them, bit = viol_e
    output logic [63:0]           first_ck,
    output stat_t                 stat,
    input  wire                   trace_on          // write commands to +trace=<file>; falling: file complete
);
    localparam int  NB = 64;                        // {sid, bg, ba}
    localparam longint OLD = -64'sd1000000;         // long before the first command
    hbm4_dev_t T;                                   // timings in device clocks
    int        wrec;                                // write command to precharge
    int        most;                                // longest time without a refresh
    initial begin
        int rate, preset;
        rate   = run_rate(RATE);
        preset = run_preset(PRESET);
        T      = hbm4_dev(rate, preset);
        wrec   = T.WL + T.BL + T.tWR;
        most   = T.tREFI * (T.refresh_postpone + 1);
        if (rate * T.den != 4000 * T.num || preset > 2) $fatal(1, "hbm4_pc: no timings for %0d Mb/s, preset %0d", rate, preset);
    end

    longint now;
    logic   open [NB];
    logic   used [NB];                              // a column command since the activate
    longint t_act [NB], t_pre [NB], t_rd [NB], t_wr [NB];
    longint t_ref [NB];                             // last per-bank refresh
    longint t_fresh [NB];                           // last refresh of any kind, 0 at the start
    int     raa [NB];
    longint g_act [8], g_rd [8], g_wr [8];          // last one per {sid, bg}
    longint faw [4];                                // the last four activates or per-bank refreshes
    longint t_refab, t_prec, t_bus;
    logic [15:0] ref_done [4];
    longint ref_full [4];
    logic [27:0] v;                                 // rules broken by the command at hand

    logic [255:0] mem [int];                        // cells that were written
    logic [255:0] image [int];                      // cells that the bench filled before the start, kept over a reset
    typedef struct { longint due; int key; logic [255:0] data; } burst_t;
    burst_t rq [$], wq [$];
    int fd;
    logic trace_q;
    string file;

    initial begin
        fd = 0;
        if ($value$plusargs("trace=%s", file) && ID == 0 && LOG) fd = $fopen(file, "wb");
    end
    function automatic void put(input int key, input logic [255:0] d);
        image[key] = d;
    endfunction

    function automatic void rule(input bit broken, input viol_e r);
        if (broken) v[r] = 1'b1;
    endfunction

    // time since an earlier event is too short
    function automatic bit early(input longint since, input int limit);
        return now - since < longint'(limit);
    endfunction

    function automatic void report(input logic [3:0] kind, input logic [1:0] sid, input logic bg, input logic [2:0] ba, input logic [13:0] arg);
        if (fd != 0 && trace_on) begin
            $fwrite(fd, "%u", {1'b0, now[38:0], kind, sid, bg, ba, arg});
            if (v != 0) $fwrite(fd, "%u", {1'b1, 35'd0, v});
        end
        if (v != 0) begin
            if (n_viol == 0) begin
                first_rules = 32'(v);
                first_ck    = now;
                for (int i = 0; i < V_NUM; i++)
                    if (LOUD && v[i]) $fdisplay(32'h8000_0002, "hbm4_pc %0d: %s broken at clock %0d by command %0d, stack ID %0d, bank group %0d, bank %0d", ID, viol_e'(i), now, kind, sid, bg, ba);
            end
            n_viol = n_viol + 1;
        end
    endfunction

    function automatic void close_check(input int b);
        rule(early(t_act[b] + 1, T.tRAS), V_tRAS);
        rule(early(t_rd[b], T.tRTP), V_tRTP);
        rule(early(t_wr[b], wrec), V_tWR);
    endfunction

    // activates and per-bank refreshes share these
    function automatic void act_class(input int b, input int g);
        rule(early(t_act[b], T.tRC), V_tRC);
        if (!open[b]) rule(early(t_pre[b], T.tRP), V_tRP);
        for (int i = 0; i < 8; i++) rule(early(g_act[i], i == g ? T.tRRDL : T.tRRDS), i == g ? V_tRRDL : V_tRRDS);
        rule(early(faw[3], T.tFAW), V_tFAW);
        for (int i = 0; i < NB; i++) rule(early(t_ref[i], i == b ? T.tRFCpb : T.tRREFD), i == b ? V_tRFCpb : V_tRREFD);
        for (int i = 3; i > 0; i--) faw[i] = faw[i-1];
        faw[0] = now;
    endfunction

    function automatic void do_row(input row_cmd_t c);
        int b, g, s;
        b = int'({c.sid, c.bg, c.ba});
        g = int'({c.sid, c.bg});
        s = int'(c.sid);
        v = '0;
        rule(early(t_bus, 2), V_ROW_BUS);
        rule(early(t_refab, T.tRFCab), V_tRFCab);
        rule((c.op inside {C_ACT, C_PRE, C_REFPB} && s >= N_SID) || (c.op == C_ACT && int'(c.row) >= ROWS), V_ADDRESS);
        case (c.op)
            C_ACT: begin
                rule(open[b], V_ACT_OPEN);
                act_class(b, g);
                open[b]  = 1'b1;
                used[b]  = 1'b0;
                t_act[b] = now;
                g_act[g] = now;
                t_rd[b]  = OLD;
                t_wr[b]  = OLD;
                t_bus    = now;
                raa[b]   = raa[b] + 1;
                if (64'(raa[b]) > stat.raa) stat.raa = 64'(raa[b]);
                stat.act = stat.act + 1;
            end
            C_PRE, C_PREAB: begin
                rule(early(t_prec, T.tPPD), V_tPPD);
                for (int i = 0; i < NB; i++)
                    if (open[i] && (c.op == C_PREAB || i == b)) begin
                        close_check(i);
                        open[i]  = 1'b0;
                        t_pre[i] = now;
                    end
                t_prec   = now;
                stat.pre = stat.pre + 1;
            end
            C_REFPB: begin
                rule(open[b], V_REF_OPEN);
                act_class(b, g);
                rule(ref_done[s][{c.bg, c.ba}] || early(ref_full[s], T.tRFCpb), V_REF_SET);
                rule(now - t_fresh[b] > longint'(most), V_tREFI);
                ref_done[s][{c.bg, c.ba}] = 1'b1;
                if (&ref_done[s]) begin
                    ref_done[s] = '0;
                    ref_full[s] = now;
                end
                t_ref[b]   = now;
                t_fresh[b] = now;
                raa[b]     = 0;
                stat.refpb = stat.refpb + 1;
            end
            default: begin
                for (int i = 0; i < NB; i++) begin
                    rule(open[i], V_REF_OPEN);
                    rule(early(t_act[i], T.tRC), V_tRC);
                    if (!open[i]) rule(early(t_pre[i], T.tRP), V_tRP);
                    rule(early(t_ref[i], T.tRFCpb), V_tRFCpb);
                    if (i < 16 * N_SID) rule(now - t_fresh[i] > longint'(most), V_tREFI);
                end
                for (int i = 0; i < NB; i++) begin
                    t_fresh[i] = now;
                    raa[i]     = 0;
                end
                for (int i = 0; i < 4; i++) begin
                    ref_done[i] = '0;
                    ref_full[i] = OLD;
                end
                t_refab    = now;
                stat.refab = stat.refab + 1;
            end
        endcase
        report({1'b0, c.op}, c.sid, c.bg, c.ba, c.row);
    endfunction

    function automatic void do_col(input col_cmd_t c);
        int b, g, key;
        longint t_close;
        burst_t q;
        b = int'({c.sid, c.bg, c.ba});
        g = int'({c.sid, c.bg});
        v = '0;
        rule(int'(c.sid) >= N_SID, V_ADDRESS);
        rule(!open[b], V_COL_CLOSED);
        if (open[b]) rule(early(t_act[b] + 1, c.wr ? T.tRCDWR : T.tRCDRD), c.wr ? V_tRCDWR : V_tRCDRD);
        for (int i = 0; i < 8; i++)
            if (c.wr) begin
                rule(early(g_wr[i], i == g ? T.tCCDL : T.tCCDS), i == g ? V_tCCDL : V_tCCDS);
                rule(early(g_rd[i], T.tRTW), V_tRTW);
            end else begin
                if (i == g)               rule(early(g_rd[i], T.tCCDL), V_tCCDL);
                else if (i / 2 == g / 2)  rule(early(g_rd[i], T.tCCDS), V_tCCDS);
                else                      rule(early(g_rd[i], T.tCCDR), V_tCCDR);
                rule(early(g_wr[i], T.WL + T.BL + T.tWTRS), V_tWTRS);
                if (i == g) rule(early(g_wr[i], T.WL + T.BL + T.tWTRL), V_tWTRL);
            end
        // read with auto-precharge after a write to the same bank: write recovery must be over at its precharge
        if (!c.wr && c.ap) rule(early(t_wr[b], T.WL + T.BL + (T.tWR - T.tRTP > T.tWTRL ? T.tWR - T.tRTP : T.tWTRL)), V_tWR);
        key = cell_key(c.sid, c.bg, c.ba, open_row[b], c.col);
        q.key  = key;
        q.data = '0;
        if (c.wr) begin
            g_wr[g] = now;
            t_wr[b] = now;
            q.due   = now + longint'(T.WL);
            wq.push_back(q);
            stat.wr   = stat.wr + 1;
            stat.e_wr = 64'($rtoi(E_WR * real'(stat.wr)));
        end else begin
            g_rd[g] = now;
            t_rd[b] = now;
            q.due   = now + longint'(T.RL) + longint'(T.BL);
            q.data  = mem.exists(key) != 0 ? mem[key] : image.exists(key) != 0 ? image[key] : init_cell(ID, key);
            rq.push_back(q);
            stat.rd = stat.rd + 1;
        end
        stat.busy = stat.busy + 64'(T.BL);
        if (used[b]) stat.hit = stat.hit + 1;
        used[b] = 1'b1;
        if (c.ap) begin
            stat.ap = stat.ap + 1;
            t_close = now + (c.wr ? longint'(wrec) : longint'(T.tRTP));
            if (t_act[b] + 1 + longint'(T.tRAS) > t_close) t_close = t_act[b] + 1 + longint'(T.tRAS);
            if (open[b]) t_pre[b] = t_close;
            open[b] = 1'b0;
        end
        report({1'b1, 1'b0, c.ap, c.wr}, c.sid, c.bg, c.ba, 14'(c.col));
    endfunction

    logic [13:0] open_row [NB];

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            now = 0;
            for (int i = 0; i < NB; i++) begin
                open[i] = 1'b0; used[i] = 1'b0; raa[i] = 0; open_row[i] = '0;
                t_act[i] = OLD; t_pre[i] = OLD; t_rd[i] = OLD; t_wr[i] = OLD; t_ref[i] = OLD; t_fresh[i] = 0;
            end
            for (int i = 0; i < 8; i++) begin g_act[i] = OLD; g_rd[i] = OLD; g_wr[i] = OLD; end
            for (int i = 0; i < 4; i++) begin faw[i] = OLD; ref_done[i] = '0; ref_full[i] = OLD; end
            t_refab = OLD; t_prec = OLD; t_bus = OLD;
            v = '0; n_viol = 0; first_rules = 0; first_ck = 0; stat = '0;
            rq.delete(); wq.delete();
            mem.delete();                           // every cell shows its initial contents again
            rd_valid <= '0;
            trace_q  <= 1'b0;
        end else begin
            rd_valid <= '0;
            trace_q  <= trace_on;
            if (trace_q && !trace_on && fd != 0) $fflush(fd);
            for (int e = 0; e < int'(n_ck); e++) begin
                // write data first: it belongs to a command given WL clocks ago
                v = '0;
                if (wq.size() != 0 && wq[0].due == now) begin
                    if (wd_valid[e]) mem[wq[0].key] = wd_data[e];
                    else             rule(1'b1, V_WR_DATA);
                    void'(wq.pop_front());
                end else rule(wd_valid[e], V_WR_DATA);
                if (v != 0) report(4'd15, 2'd0, 1'b0, 3'd0, 14'd0);
                if (col[e].v) do_col(col[e]);
                if (row[e].v) begin
                    do_row(row[e]);
                    if (row[e].op == C_ACT) open_row[{row[e].sid, row[e].bg, row[e].ba}] = row[e].row;
                end
                if (rq.size() != 0 && rq[0].due == now) begin
                    rd_valid[e] <= 1'b1;
                    rd_data[e]  <= rq[0].data;
                    void'(rq.pop_front());
                end
                now = now + 1;
            end
            stat.ck    = now;
            stat.e_act = 64'($rtoi(E_ACT * real'(stat.act)));
            stat.e_rd  = 64'($rtoi(E_RD * real'(stat.rd)));
            stat.e_ref = 64'($rtoi(E_REFPB * real'(stat.refpb) + E_REFAB * real'(stat.refab)));
            stat.e_bg  = 64'($rtoi(E_STANDBY * real'(now) * real'(T.den) / real'(T.num)));     // clk is 1 ns
        end
endmodule
`default_nettype wire
