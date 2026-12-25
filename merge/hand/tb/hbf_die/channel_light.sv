// channel_light: stand-in for hbf_channel with the same name and ports, for the tests of the die level. A model.
//
// Flash: reads give a pattern of address and channel, or what was written before. Each command takes cfg.lat cycles, all
// together deliver at most cfg.rate beats per 1024 cycles. Writes are answered cfg.prog cycles after their last beat, or
// (cfg.unit) after the last of the 64 pieces of their 4 KiB unit. ADMIN: only the register commands 0x20.
// Registers: BUCC.EN, BUCSTS, BUCR, TMON as in 5.9.2, ISTAT (write 1 to clear), and a few of its own (REG_*).
//
// The pins of the core dies carry the settings (chan_cfg_t on nq_data[0]) and the state (chan_sts_t on ni_data[0]):
// so the bench reaches each channel, and a channel that is wired to the pins of another one is found.
`default_nettype none
package channel_light_pkg;
    typedef struct packed {
        logic        supply;                    // the core supplies are there; without them the RAMs forget
        logic        irq;                       // wish for an interrupt
        logic        unit;                      // answer writes only when a 4 KiB unit is complete
        logic        hang;                      // do not answer register requests of the sideband
        logic        silent;                    // the start never ends
        logic        broken;                    // the start ends with `fatal`
        logic [15:0] rate;                      // beats per 1024 cycles, all ports together
        logic [15:0] prog;                      // cycles
        logic [15:0] lat;                       // cycles of a read, plus up to a quarter more
        logic [15:0] boot;                      // cycles from the end of the reset to `run`; ten times that if cold
        logic [15:0] chan;                      // number of the channel, part of the data
    } chan_cfg_t;
    typedef struct packed {
        logic [12:0][15:0] events;              // link events by code since the reset
        logic [31:0] n_reads, n_writes;         // commands answered since power-up
        logic [31:0] n_wbeats;                  // beats of write data taken
        logic [31:0] flushed;                   // commands whose answers were thrown away
        logic [15:0] starts;                    // resets that have ended
        logic [15:0] chan;                      // as it has arrived here
        logic [15:0] wrong;                     // rules broken by the die level
        logic        was_cold;                  // `cold` at the last start
        logic        en, run, fatal;
        logic [1:0]  shst;
        logic        in_reset;
    } chan_sts_t;
endpackage

module hbf_channel
    import hbf_pkg::*, hbf_mgt_pkg::*, channel_light_pkg::*;
#(
    parameter int PL_LG = 7, parameter int BLK_LG = 10, parameter int LB_W = 6, parameter int SPARES = 4, parameter int STAGES = 4
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             cold,
    input  wire                             first,          // no reset has ended since the power came: falls 128 cycles after the
                                                            // first one, while the channel lives (errata 13:42)
    input  wire  [3:0]                      ar_valid,
    output logic [3:0]                      ar_ready,
    input  wire  [3:0][ID_W-1:0]            ar_id,
    input  wire  [3:0][ADDR_W-1:0]          ar_addr,
    input  wire  [3:0][7:0]                 ar_len,
    input  wire  [3:0][USER_W-1:0]          ar_user,
    output logic [3:0]                      r_valid,
    input  wire  [3:0]                      r_ready,
    output logic [3:0][ID_W-1:0]            r_id,
    output logic [3:0][511:0]               r_data,
    output logic [3:0][2:0]                 r_resp,
    output logic [3:0]                      r_last,
    output logic [3:0][USER_W-1:0]          r_user,
    input  wire  [3:0]                      aw_valid,
    output logic [3:0]                      aw_ready,
    input  wire  [3:0][ID_W-1:0]            aw_id,
    input  wire  [3:0][ADDR_W-1:0]          aw_addr,
    input  wire  [3:0][7:0]                 aw_len,
    input  wire  [3:0][USER_W-1:0]          aw_user,
    input  wire  [3:0]                      w_valid,
    output logic [3:0]                      w_ready,
    input  wire  [3:0][511:0]               w_data,
    input  wire  [3:0]                      w_last,
    output logic [3:0]                      b_valid,
    input  wire  [3:0]                      b_ready,
    output logic [3:0][ID_W-1:0]            b_id,
    output logic [3:0][2:0]                 b_resp,
    output logic [3:0][USER_W-1:0]          b_user,
    output logic                            irq,
    output logic                            ao_valid,
    input  wire                             ao_ack,
    output logic                            ao_we,
    output logic [11:0]                     ao_addr,
    output logic [31:0]                     ao_wdata,
    input  wire  [31:0]                     ao_rdata,
    input  wire                             sb_valid,
    output logic                            sb_ack,
    input  wire                             sb_we,
    input  wire                             sb_mmio,
    input  wire  [19:0]                     sb_addr,
    input  wire  [31:0]                     sb_wdata,
    output logic [31:0]                     sb_rdata,
    output logic                            sb_err,
    output logic                            rst_req,
    output logic [1:0]                      rst_type,
    input  wire  [7:0]                      tj,
    output logic                            cattrip, light, shutdown,
    output logic                            run, fatal,
    output logic [1:0]                      shst,
    output logic                            tables_ok,
    input  wire                             flush,
    output logic                            flushing,
    input  wire                             lk_event_valid,
    input  wire  [3:0]                      lk_event_code,
    input  wire  [7:0][31:0]                lk_stat,
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     nc_row,
    output logic [1:0][2:0]                 nc_lvl,
    input  wire  [1:0]                      nr_ready,
    input  wire  [(1<<PL_LG)-1:0]           np_data, np_idle, np_fail,
    output logic [1:0]                      nd_valid,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    output logic [1:0]                      nd_free,
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][2*CW_W-1:0]          nq_data,
    output logic [1:0]                      ni_valid,
    output logic [1:0][PL_LG-1:0]           ni_plane,
    output logic [1:0][4:0]                 ni_beat,
    output logic [1:0][2*CW_W-1:0]          ni_data,
    output logic [1:0]                      pins_clk,       // for the registers on the way to the core dies: tb_die has none (STAGES = 0)
    output logic [1:0]                      pins_rst_n
);
    localparam logic [19:0] REG_CAP = 20'h000, REG_BUCC = 20'h00C, REG_STS = 20'h010, REG_BUCR = 20'h014, REG_TMON = 20'h018,
                            REG_IRQ = 20'h310, REG_PLAY = 20'h300, REG_KEEP = 20'h304, REG_ISTAT = 20'h370, REG_LAST = 20'h3FC;
    localparam logic [31:0] CAP_VALUE = 32'h0102_0304;
    localparam int LIGHT = 170, SEVERE = 190, SHUT = 210;       // 0.5 C per step
    localparam int GAP = 64;                                    // cycles from the answer to rst_req, and its length

    chan_cfg_t cfg;
    chan_sts_t sts;
    assign cfg = chan_cfg_t'(nq_data[0][$bits(chan_cfg_t)-1:0]);
    int now;
    int starts, wrong, n_reads, n_writes, n_wbeats, flushed;
    int events [13];
    logic was_cold, en, tab_good;
    int   stale;
    logic [31:0] play, keep;
    initial begin now = 0; starts = 0; wrong = 0; n_reads = 0; n_writes = 0; n_wbeats = 0; flushed = 0; tab_good = 1'b0; was_cold = 1'b0; keep = $urandom(); end
    assign pins_clk   = {2{clk}};
    assign pins_rst_n = {2{rst_n}};
    always_comb begin
        sts = '0;
        for (int i = 0; i < 13; i++) sts.events[i] = 16'(events[i]);
        sts.n_reads = n_reads; sts.n_writes = n_writes; sts.n_wbeats = n_wbeats; sts.flushed = flushed; sts.starts = 16'(starts); sts.chan = cfg.chan;
        sts.wrong = 16'(wrong); sts.was_cold = was_cold; sts.en = en; sts.run = run; sts.fatal = fatal; sts.shst = shst; sts.in_reset = !rst_n;
        ni_data = '0;
        ni_data[0][$bits(chan_sts_t)-1:0] = sts;
        ni_data[1][15:0] = nq_data[1][15:0];                    // the other core-die channel: loops back
    end
    assign {nc_valid, nc_op, nc_plane, nc_lvl, nd_valid, nd_plane, nd_beat, nd_free, ni_valid, ni_plane, ni_beat} = '0;
    assign nc_row = {2{(PB_W + BLK_LG)'(cfg.chan)}};

    function automatic logic [511:0] pattern(input logic [29:0] a);
        for (int j = 0; j < 16; j++) pattern[j*32 +: 32] = {2'b0, a} ^ (32'(j) * 32'h9E37_79B9) ^ {cfg.chan, 16'h0};
    endfunction
    logic [511:0] mem [logic [29:0]];                           // by 64 bytes
    function automatic logic [511:0] look(input logic [29:0] a);
        return mem.exists(a) ? mem[a] : pattern(a);
    endfunction

    typedef struct {logic [ID_W-1:0] id; logic [ADDR_W-1:0] addr; int len; logic [USER_W-1:0] user; int t; int left;
        logic [3:0] status; logic [31:0] val;} cmd_t;
    cmd_t rdq [4][$];                                           // reads: in the order in which they came
    cmd_t awq [4][$];                                           // writes whose data are still to come
    cmd_t bq  [4][$];                                           // writes to be answered at time t
    cmd_t cur [4];
    logic [3:0] act;
    int   unit [logic [23:0]];                                  // beats of a 4 KiB unit that have come
    int   tokens;
    localparam int NEVER = 32'h7FFF_FFFF;
    localparam int B_MAX = 248;                                 // writes without an answer per port: a quarter of what hbf_wr keeps, so that
                                                                // units of single writes that come in turns can all be completed

    // registers and ADMIN commands, one after the other
    typedef enum logic [2:0] {A_IDLE, A_AO, A_DONE} adm_t;
    adm_t  adm;
    int    adm_port, req_left, sb_wait, boot_left, stop_left;
    logic  adm_we, bucr, sb_bucr;
    cmd_t  adm_c;
    logic [31:0] adm_d;
    logic [1:0] bucr_type;
    logic  irq_reg, was_on;
    logic  ces;                                                 // CATTRIP was high since power-up: write 0 to clear
    logic [14:0] istat;                                         // causes: all set after a reset, write 1 to clear
    assign irq = (irq_reg || cfg.irq) && rst_n;

    function automatic logic reg_ok(input logic [19:0] a);
        return a[1:0] == 2'b00 && a <= REG_LAST;
    endfunction
    function automatic logic [31:0] reg_rd(input logic [19:0] a);
        case (a)
            REG_CAP:  return CAP_VALUE;
            REG_BUCC: return {31'd0, en};
            REG_STS:  return {28'd0, shst, fatal, run};
            REG_TMON: return {30'd0, light, ces};
            REG_ISTAT: return {17'd0, istat};
            REG_IRQ:  return {31'd0, irq_reg};
            REG_PLAY: return play;
            REG_KEEP: return keep;
            default:  return '0;
        endcase
    endfunction
    task automatic reg_wr(input logic [19:0] a, input logic [31:0] d, output logic reset_wanted);
        reset_wanted = 1'b0;
        case (a)
            REG_BUCC: en <= d[0];
            REG_BUCR: if (d[31:8] == 24'h484246 && d[1:0] != 2'b11) begin reset_wanted = 1'b1; bucr_type <= d[1:0]; end
            REG_IRQ:  irq_reg <= d[0];
            REG_TMON: if (!d[0]) ces <= 1'b0;
            REG_ISTAT: istat <= istat & ~d[14:0];
            REG_PLAY: play <= d;
            REG_KEEP: keep <= d;
            default: ;
        endcase
    endtask

    logic       fl;                                             // `flush` as it arrives: hbf_channel has registers on the way, and
    logic [6:0] fl_way;                                         // nobody outside may count on their number
    logic [2:0] fl_n;
    assign fl = 1'({fl_way, flush} >> fl_n);

    int busy;                                                   // commands under way
    always_comb begin
        busy = adm != A_IDLE ? 1 : 0;
        for (int p = 0; p < 4; p++) busy += int'(act[p]);
    end
    realtime t_edge;
    always @(posedge clk) t_edge = $realtime;
    logic    lived;                                             // the clock runs and the first reset is over
    logic    born;                                              // it has begun: before that the registers hold anything. Those in front
    int      low;                                               // of `rst_n` do so, too, and can send a pulse, so it has to last some cycles
    initial  begin lived = 1'b0; born = 1'b0; low = 0; end
`ifndef HBF_STACK                                               // a block that is built once cannot wait for a time
    always @(negedge rst_n) begin
        automatic logic off = lived && $realtime != t_edge;
        #1ps;                                                   // without supplies nothing needs to be in step
        if (off && cfg.supply) begin
            wrong = wrong + 1;
            $error("the reset of the channel falls between two clock edges");
        end
    end
`endif

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            low  = low + 1;
            if (low == 16) born = 1'b1;
            for (int p = 0; p < 4; p++) begin rdq[p].delete(); awq[p].delete(); bq[p].delete(); end
            unit.delete();
            act <= '0; ar_ready <= '0; aw_ready <= '0; w_ready <= '0; r_valid <= '0; b_valid <= '0; r_last <= '0;
            adm <= A_IDLE; ao_valid <= 1'b0; sb_ack <= 1'b0; sb_err <= 1'b0; rst_req <= 1'b0; rst_type <= '0; bucr <= 1'b0; sb_bucr <= 1'b0;
            en <= 1'b0; play <= '0; irq_reg <= 1'b0; istat <= '1; run <= 1'b0; fatal <= 1'b0; shst <= '0; tables_ok <= 1'b0; flushing <= 1'b0;
            cattrip <= 1'b0; light <= 1'b0; shutdown <= 1'b0; was_on <= 1'b0; fl_way <= '0; fl_n <= '0; stop_left <= 0;
            req_left <= 0; sb_wait <= 0; boot_left <= NEVER; tokens <= 0;
            for (int i = 0; i < 13; i++) events[i] <= 0;
        end else if (!born) low = 0;
        else begin
            automatic logic   again = 1'b0;                     // a reset is wanted by a write in this cycle
            automatic logic   idle  = adm == A_IDLE;
            automatic int     left  = 0;
            now <= now + 1;
            // ---------------------------------------------- start and stop
            lived <= 1'b1;
            if (cattrip) ces <= 1'b1;
            if (boot_left == NEVER) begin
                if (first) ces <= 1'b0;                         // one cycle after the reset
                boot_left <= int'(cfg.boot) * (cold ? 10 : 1);
                starts    <= starts + 1;
                was_cold  <= cold;
                if (!cold && !tab_good) begin wrong = wrong + 1; $error("the tables are lost, but cold is 0"); end
            end else if (boot_left != 0) boot_left <= boot_left - 1;
            else if (!run && !fatal && shst == 2'd0 && !cfg.silent) begin
                if (cfg.broken) fatal <= 1'b1;
                else begin run <= 1'b1; tables_ok <= 1'b1; tab_good <= 1'b1; end
            end
            // Beside a slow lclk the level for the next start may arrive here some cycles before the reset does; hbf_boot looks at it only
            // 32 cycles after the start.
            stale <= boot_left == NEVER || cold == was_cold ? 0 : stale + 1;
            if (stale == 6) begin wrong = wrong + 1; $error("cold changes in operation"); end
            if (!cfg.supply) tab_good <= 1'b0;
            was_on <= en;
            for (int p = 0; p < 4; p++) left += rdq[p].size() + awq[p].size() + bq[p].size() + int'(act[p]);
            if (run && ((was_on && !en) || shutdown) && shst == 2'd0) begin shst <= 2'd1; run <= 1'b0; stop_left <= 100; end
            if (shst == 2'd1 && left == 0) begin
                if (stop_left != 0) stop_left <= stop_left - 1; else shst <= 2'd2;
            end
            // ---------------------------------------------- heat
            light    <= int'(tj) >= LIGHT && int'(tj) < SEVERE;
            cattrip  <= int'(tj) >= SEVERE || shutdown;         // a shutdown lasts until the next reset
            shutdown <= shutdown || int'(tj) >= SHUT;
            if (lk_event_valid) begin
                if (lk_event_code > 4'd12 || lk_event_code == 4'd0) begin wrong = wrong + 1; $error("unknown link event"); end
                else events[lk_event_code] <= events[lk_event_code] + 1;
            end
            // ---------------------------------------------- commands
            tokens <= tokens + int'(cfg.rate) > 8192 ? 8192 : tokens + int'(cfg.rate);
            for (int p = 0; p < 4; p++) begin
                if (ar_valid[p] && ar_ready[p]) begin
                    automatic cmd_t c = '{ar_id[p], ar_addr[p], int'(ar_len[p]) + 1, ar_user[p],
                        now + int'(cfg.lat) + int'($urandom_range(32'(cfg.lat) / 4)), 0, 4'd0, '0};
                    if (ar_user[p][1:0] == 2'b10) c.t = NEVER;
                    else if (!run || !en) begin c.status = 4'd2; c.t = now + 4; end
                    c.left = c.len;
                    rdq[p].push_back(c);
                end
                if (aw_valid[p] && aw_ready[p]) begin
                    automatic cmd_t c = '{aw_id[p], aw_addr[p], int'(aw_len[p]) + 1, aw_user[p], NEVER, int'(aw_len[p]) + 1, 4'd0, '0};
                    if (aw_user[p][1:0] != 2'b10 && (!run || !en)) c.status = 4'hD;
                    awq[p].push_back(c);
                end
                if (w_valid[p] && w_ready[p]) begin
                    n_wbeats = n_wbeats + 1;
                    if (awq[p].size() == 0) begin wrong = wrong + 1; $error("write data without a command"); end
                    else begin
                        automatic int          k = 64 * (awq[p][0].len - awq[p][0].left);
                        automatic logic [35:0] a = awq[p][0].addr + 36'(k);
                        if (w_last[p] != (awq[p][0].left == 1)) begin wrong = wrong + 1; $error("wlast at the wrong beat"); end
                        if (awq[p][0].user[1:0] == 2'b10) adm_d = w_data[p][31:0];
                        else if (awq[p][0].status == 4'd0) begin
                            mem[a[35:6]] = w_data[p];
                            unit[a[35:12]] = (unit.exists(a[35:12]) ? unit[a[35:12]] : 0) + 1;
                        end
                        awq[p][0].left--;
                        if (awq[p][0].left == 0) begin
                            automatic cmd_t c = awq[p].pop_front();
                            c.t = c.user[1:0] == 2'b10 || cfg.unit ? NEVER : now + int'(cfg.prog);
                            if (c.status != 4'd0) c.t = now + 4;
                            bq[p].push_back(c);
                        end
                    end
                end
                if (cfg.unit) for (int i = 0; i < bq[p].size(); i++)
                    if (bq[p][i].t == NEVER && bq[p][i].user[1:0] != 2'b10 && unit.exists(bq[p][i].addr[35:12]) && unit[bq[p][i].addr[35:12]] >= 64)
                        bq[p][i].t = now + int'(cfg.prog);
                ar_ready[p] <= rdq[p].size() < 64 && !fl && !flushing;
                aw_ready[p] <= awq[p].size() < 4 && bq[p].size() < B_MAX && !fl && !flushing;
                w_ready[p]  <= awq[p].size() != 0 && !(w_valid[p] && w_ready[p] && awq[p].size() == 1 && awq[p][0].left <= 1) && awq[p][0].left > 1
                               || (awq[p].size() != 0 && awq[p][0].left == 1 && !(w_valid[p] && w_ready[p]));
                if (fl || flushing) w_ready[p] <= 1'b0;
                // ------------------------------------------ answers to reads: one burst after the other
                if (r_valid[p] && r_ready[p]) begin
                    r_valid[p] <= 1'b0;
                    if (r_last[p]) begin act[p] <= 1'b0; n_reads = n_reads + 1; end
                end
                if (!act[p] || (r_valid[p] && r_ready[p] && r_last[p])) begin
                    automatic int hit = -1;
                    for (int i = 0; i < rdq[p].size() && hit < 0; i++) if (rdq[p][i].t <= now) begin
                        automatic logic older = 1'b0;
                        for (int j = 0; j < i; j++) if (rdq[p][j].id == rdq[p][i].id) older = 1'b1;
                        if (!older) hit = i;
                    end
                    if (hit >= 0) begin cur[p] = rdq[p][hit]; rdq[p].delete(hit); act[p] <= 1'b1; end
                    else cur[p].left = 0;
                end
                if (cur[p].left > 0 && (!r_valid[p] || r_ready[p]) && (tokens >= 1024 * (p + 1) || cur[p].user[1:0] == 2'b10)) begin
                    automatic int          k = 64 * (cur[p].len - cur[p].left);
                    automatic logic [35:0] a = cur[p].addr + 36'(k);
                    r_valid[p] <= 1'b1;
                    r_id[p]    <= cur[p].id;
                    r_data[p]  <= cur[p].user[1:0] == 2'b10 ? 512'(cur[p].val) : cur[p].status != 4'd0 ? '0 : look(a[35:6]);
                    r_resp[p]  <= cur[p].status != 4'd0 ? 3'b010 : 3'b000;
                    r_user[p]  <= {3'd0, cur[p].status, cur[p].user[1:0]};
                    r_last[p]  <= cur[p].left == 1;
                    cur[p].left--;
                    if (cur[p].user[1:0] != 2'b10) tokens <= tokens + int'(cfg.rate) - 1024;    // one beat per cycle too many at most
                end
                // ------------------------------------------ answers to writes
                if (b_valid[p] && b_ready[p]) begin b_valid[p] <= 1'b0; n_writes = n_writes + 1; end
                if ((!b_valid[p] || b_ready[p]) && bq[p].size() != 0) begin
                    automatic int hit = -1;
                    for (int i = 0; i < bq[p].size() && hit < 0; i++) if (bq[p][i].t <= now) begin
                        automatic logic older = 1'b0;
                        for (int j = 0; j < i; j++) if (bq[p][j].id == bq[p][i].id) older = 1'b1;
                        if (!older) hit = i;
                    end
                    if (hit >= 0) begin
                        b_valid[p] <= 1'b1; b_id[p] <= bq[p][hit].id; b_resp[p] <= bq[p][hit].status != 4'd0 ? 3'b010 : 3'b000;
                        b_user[p]  <= {3'd0, bq[p][hit].status, bq[p][hit].user[1:0]};
                        bq[p].delete(hit);
                    end
                end
            end
            // ---------------------------------------------- ADMIN 0x20 and the sideband
            sb_ack <= 1'b0;
            ao_valid <= ao_valid && !ao_ack;
            if (adm == A_IDLE) begin
                for (int p = 0; p < 4 && adm == A_IDLE && idle; p++) begin
                    automatic int ri = -1, wi = -1;
                    for (int i = 0; i < rdq[p].size() && ri < 0; i++) if (rdq[p][i].user[1:0] == 2'b10 && rdq[p][i].t == NEVER) ri = i;
                    for (int i = 0; i < bq[p].size() && wi < 0; i++)  if (bq[p][i].user[1:0] == 2'b10 && bq[p][i].t == NEVER) wi = i;
                    if (ri >= 0 || wi >= 0) begin
                        automatic logic we = ri < 0;
                        automatic cmd_t c = we ? bq[p][wi] : rdq[p][ri];
                        idle = 1'b0;
                        adm_port <= p; adm_we <= we; adm_c <= c;
                        if (c.addr[7:0] != 8'h20) begin
                            if (we) begin bq[p][wi].status = 4'd1; bq[p][wi].t = now; end
                            else begin rdq[p][ri].status = 4'd1; rdq[p][ri].t = now; end
                        end else if (!c.user[2]) begin
                            adm <= A_AO; ao_valid <= 1'b1; ao_we <= we; ao_addr <= c.addr[19:8]; ao_wdata <= adm_d;
                        end else if (we) begin
                            automatic logic ok = reg_ok(20'(c.addr[31:8]));
                            if (ok) reg_wr(20'(c.addr[31:8]), adm_d, again);
                            bq[p][wi].status = ok ? 4'd0 : 4'd1; bq[p][wi].t = now;
                            if (again) begin bucr <= 1'b1; adm_port <= p; end
                        end else begin
                            automatic logic ok = reg_ok(20'(c.addr[31:8]));
                            rdq[p][ri].status = ok ? 4'd0 : 4'd1;
                            rdq[p][ri].t = now; rdq[p][ri].val = ok ? reg_rd(20'(c.addr[31:8])) : '0;
                        end
                    end
                end
            end else if (adm == A_AO && ao_valid && ao_ack) begin
                adm <= A_IDLE;
                if (adm_we) begin
                    for (int i = 0; i < bq[adm_port].size(); i++) if (bq[adm_port][i].id == adm_c.id && bq[adm_port][i].t == NEVER) bq[adm_port][i].t = now;
                end else begin
                    for (int i = 0; i < rdq[adm_port].size(); i++) if (rdq[adm_port][i].id == adm_c.id && rdq[adm_port][i].t == NEVER) begin
                        rdq[adm_port][i].t = now; rdq[adm_port][i].val = ao_rdata;
                    end
                end
            end
            sb_wait <= sb_valid && !sb_ack ? sb_wait + 1 : 0;
            if (sb_valid && !sb_ack && !cfg.hang && sb_wait >= 3 && $urandom_range(7) == 0) begin
                sb_ack   <= 1'b1;
                sb_err   <= !reg_ok(sb_addr) || !sb_mmio;
                sb_rdata <= sb_we ? $urandom() : reg_rd(sb_addr);
                if (sb_we && reg_ok(sb_addr)) begin reg_wr(sb_addr, sb_wdata, again); if (again) sb_bucr <= 1'b1; end
            end
            // The reset request follows the answer to the write; of two that come before it has gone the stronger one, as hbf_csr does it.
            if (sb_bucr || (bucr && b_valid[adm_port] && b_ready[adm_port])) begin
                if (sb_bucr) sb_bucr <= 1'b0; else bucr <= 1'b0;
                req_left <= 2 * GAP;
                if (req_left == 0 || bucr_type > rst_type) rst_type <= bucr_type;
            end else if (req_left != 0) req_left <= req_left - 1;
            rst_req <= req_left != 0 && req_left <= GAP;
            // ---------------------------------------------- the link is gone: throw away
            fl_way <= {fl_way[5:0], flush};
            if (fl_way == '0 && !flush) fl_n <= 3'($urandom());
            if (fl) begin
                flushing <= 1'b1;
                for (int p = 0; p < 4; p++) begin
                    flushed <= flushed + left;
                    for (int i = 0; i < awq[p].size(); i++) awq[p][i].left = 0;     // data that never come
                end
            end
            if (flushing || fl) begin
                automatic int alive = 0;
                r_valid <= '0; b_valid <= '0;
                for (int p = 0; p < 4; p++) begin
                    cur[p].left = 0; act[p] <= 1'b0; awq[p].delete();
                    for (int i = rdq[p].size() - 1; i >= 0; i--)
                        if (rdq[p][i].t <= now || rdq[p][i].t == NEVER || rdq[p][i].user[1:0] == 2'b10) rdq[p].delete(i);
                    for (int i = bq[p].size() - 1; i >= 0; i--)  if (bq[p][i].t <= now || bq[p][i].t == NEVER) bq[p].delete(i);
                    alive += rdq[p].size() + bq[p].size();
                end
                unit.delete();
                if (alive == 0 && adm == A_IDLE && !fl) flushing <= 1'b0;
            end
        end
endmodule
`default_nettype wire
