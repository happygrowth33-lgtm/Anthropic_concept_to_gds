// hbf_csr: ADMIN commands (5.2.4) and registers (5.9.2, table 16) of one HBF channel.
//
// Who drives what:  m_*, flushing, cfg_free, rd_none  hbf_route   ao_*, sb_*  hbf_sbreg   lg_*  hbf_log
//                   ad_*, bm_*, bq_*, st_pec_max .. st_spare_min  hbf_blk
//                   run, shst, fatal, st_start, st_copy, stop_req  hbf_boot
//                   light .. st_share, cfg_tttemp .. cfg_max_prog  hbf_therm
//
// One engine does one thing after the other. Its unit of work is one beat of 64 bytes: who asks (a read or a write of
// one of the four ports, the sideband, a job that is done) -> what is it -> do it -> answer. Every port has a place for a read
// and a write of its own here, one for a beat of read data and a write answer in hbf_route, so a port that does not take its answers
// holds up nobody else. Every command gets all its answers, whatever is wrong with it: status and data 0.
//
//   opcode           data                                 answer {info, status}; info of a status that is not 0:
//   0x01 Set Feature    address [35:8] = register         1 it is not there, 2 the value, 3 cannot be written
//   0x02 Get Feature    the same                          1 it is not there
//   0x03 Secure Erase   runs in the background            1 SES, CT, 2 bitmap, 3 another one runs
//   0x04 Get Log Page   hbf_log                           1 page, 2 place, 3 empty
//   0x07 BIST           there is none                     1
//   0x08 Zone Remapping hbf_blk                           1 zone, 2 type, 5 WLS is not 10, 6 not now, nothing is exchanged:
//                                                           info 6 another job runs, 3 older reads get no answer
//   0x09 UCIe errors    the eight counters lk_stat        2 length
//   0x0A Reduced Capacity: 0 retired blocks, 1 blocks to be refreshed, 2 the same and forget them    1 type, 2 place
//   0x20 registers      user[2]: 0 always-on, 1 here      1 not there
//   all of them         0x4 with info 2 the core dies are not ready, 3 a part in here did not answer, 4 the job
//                       failed, 5 length of the burst, 6 another job runs. Info 7 with any status: reserved bits are not 0
//   anything else, and the user types 01 and 11           3
//
// MMIO space:  0x000 .. 0x3FF  registers, see gen_csr.py           0x400 + 4 z   erase cycles of all blocks of zone z
//              0x10000 + 8 b   block b = {block of the plane, plane} of the host:
//                  {retired, failed, blank, over, keep, busy, lost[1:0], 4'd0, reads[19:0]},  + 4: {5'd0, next[10:0], cycles[15:0]}
`default_nettype none
module hbf_csr
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int              PL_LG     = 7,       // 2**PL_LG planes, 4..8. PL_LG + LB_W at most 13: 8,192 blocks
    parameter int              BLK_LG    = 10,
    parameter int              LB_W      = 6,       // blocks of a plane that the host sees, log2
    parameter int              ZB_LG     = 1,       // of them in a zone, log2, as in hbf_blk
    parameter int              PEC_LIMIT = 50_000,  // rated erase cycles of a block
    parameter logic [ID_W-1:0] ADM_ID    = '1,      // AXI ID the host should keep for ADMIN commands, as in hbf_route
    parameter int              RST_GAP   = 1024,    // cycles without a waiting answer between BUCR and rst_req: the
                                                    // answer has to leave through the link
    parameter int              RST_LEN   = 256,     // cycles that rst_req stands
    parameter int              TMO_LG    = 16,      // 2**TMO_LG cycles for an answer of another block
    parameter int              ASK_LG    = 20,      // 2**ASK_LG cycles for hbf_blk to take a job
    parameter int              OLD_LG    = 22,      // 2**OLD_LG cycles that a remapping waits for older flash reads
    parameter int              RUN_LG    = 26       // 2**RUN_LG cycles until a remapping is answered, done or not
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         cold,           // the channel has not lived yet since the supplies came up: LOCKOUT and
                                                        // JOB.ERASE start from zero. It counts all through a reset and in the first
                                                        // cycle after it, so it has to fall while the channel lives. Not "the tables
                                                        // are not valid" as for hbf_boot: that is still 1 in a reset during the first
                                                        // start, which they outlive

    // ADMIN commands and all that is not a flash command: serial link to hbf_route, see hbf_adm_rt. flushing, ad_wait and
    // cfg_free come the same way as m_dn_*, cfg_ask goes the same way as m_up_*
    input  wire                         flushing,       // the link to the host was lost: carry out nothing, answer at once
    input  wire                         ad_wait,        // an answer of a write from here still stands at a port of the host
    output logic                        rd_hold,        // zones are exchanged: hbf_route lets no flash read go on
    input  wire                         rd_none,        // hbf_route: rd_hold is in effect, no flash read is under way
    input  wire                         rd_idle,        // hbf_rd_core: nothing is under way in there
    output logic                        cfg_ask,        // settings of the read path are to change: hold back flash commands
    input  wire                         cfg_free,       // none is under way and none will come while cfg_ask stands
    input  wire                         m_dn_v,
    input  wire  [1:0]                  m_dn_kind,      // 0 AR, 1 AW, 2 a beat of W
    input  wire  [1:0]                  m_dn_port,
    input  wire  [31:0]                 m_dn_d,
    input  wire  [3:0]                  m_w_new,        // pulses: a beat of W waits over there,
    input  wire  [3:0]                  m_r_free,       // a place for an answer is free again
    input  wire  [3:0]                  m_b_free,
    output logic                        m_up_v,
    output logic                        m_up_kind,      // 0 R, 1 B
    output logic [1:0]                  m_up_port,
    output logic [31:0]                 m_up_d,
    output logic [3:0]                  m_ar_free,      // pulses: a place for a command is free again,
    output logic [3:0]                  m_aw_free,
    output logic [3:0]                  m_w_go,         // send the beat

    // always-on registers for the main band (hbf_sbreg hands them on to hbf_aon): all stands until ao_ack
    output logic                        ao_valid,
    input  wire                         ao_ack,         // one cycle, with ao_rdata
    output logic                        ao_we,
    output logic [11:0]                 ao_addr,        // byte offset
    output logic [31:0]                 ao_wdata,
    input  wire  [31:0]                 ao_rdata,
    // registers of this module through the UCIe sideband: all stands until sb_ack. sb_mmio = 0 (always-on)
    // is answered with sb_err: hbf_sbreg serves them itself, they have to work before this module does
    input  wire                         sb_valid,
    output logic                        sb_ack,         // one cycle, with sb_rdata and sb_err
    input  wire                         sb_we,
    input  wire                         sb_mmio,
    input  wire  [19:0]                 sb_addr,        // byte offset
    input  wire  [31:0]                 sb_wdata,
    output logic [31:0]                 sb_rdata,
    output logic                        sb_err,         // no such register, or it could not be reached

    // reset wanted by the host (BUCR): high for RST_LEN cycles, or until the reset of this module comes
    output logic                        rst_req,
    output logic [1:0]                  rst_type,       // 00 PHY + adapter, 01 + AXI over UCIe, 10 channel
    // start and stop
    output logic                        en,             // BUCC.EN; to hbf_route
    output logic                        stop_req,       // level: EN went from 1 to 0, or shutdown (hbf_boot)
    input  wire                         run,
    input  wire  [1:0]                  shst,           // BUCSTS.SHST
    input  wire                         fatal,          // BUCSTS.BUCFS
    input  wire  [7:0][31:0]            lk_stat,        // counters of the link (hbf_base_die_ch)
    input  wire  [2:0]                  st_start,
    input  wire  [31:0]                 st_copy,
    input  wire                         st_safe = 1'b0, // hbf_boot: stopped, and the tables are saved
    output logic                        irq,            // level, to the host
    output logic                        lockout,        // LOCKOUT: the direct access port stays shut

    // settings: read path. They change only while no flash command is under way
    output logic                        cfg_retry_host,
    output logic [2:0]                  cfg_max_lvl,
    output logic [2:0]                  cfg_cecc_thr,
    output logic [15:0]                 cfg_batch_wait, // cycles, from timer 1
    // write path
    output logic [7:0]                  cfg_max_units,  // 4 KiB units that may wait
    output logic [31:0]                 cfg_t_collect,  // steps of 1,024 cycles, from timer 0; 0: no limit
    output logic [7:0]                  cfg_max_erase,  // planes that may erase at a time
    // block management
    output logic [1:0]                  cfg_wls,        // 01 or 10, never anything else
    output logic                        cfg_keep,
    output logic [RDC_W-1:0]            cfg_rd_limit,
    output logic [1:0]                  cfg_lost_limit,
    // heat (hbf_therm)
    output logic [23:0]                 cfg_tttemp,
    output logic [7:0]                  cfg_shut,
    output logic [23:0]                 cfg_period,
    output logic [7:0]                  cfg_step,
    output logic [7:0]                  cfg_prop,
    output logic [15:0]                 cfg_gap_min,
    output logic [15:0]                 cfg_gap_max,
    output logic [7:0]                  cfg_max_prog,   // to hbf_therm, which hands it on as thr_max_prog
    input  wire                         light,
    input  wire                         severe,
    input  wire                         shutdown,
    input  wire                         ces,            // sticky, TMON.CES
    output logic                        ces_clr,        // pulse
    input  wire  [7:0]                  st_tj,          // 0.5 C per step
    input  wire  [15:0]                 st_share,

    // block management: jobs, bitmap of retired blocks, table entries of a block, numbers
    output logic                        ad_valid,
    input  wire                         ad_ready,
    output logic [1:0]                  ad_op,          // AD_*, 3: end unfinished rewrites
    output logic [ZN_W-1:0]             ad_a,
    output logic [ZN_W-1:0]             ad_b,
    output logic [31:0]                 ad_zones,
    input  wire                         ad_done,        // one cycle, with ad_dop and ad_status
    input  wire  [1:0]                  ad_dop,
    input  wire  [3:0]                  ad_status,      // 0: good
    input  wire  [15:0]                 ad_left,        // blocks a Secure Erase still has to erase
    output logic                        bm_req,         // level until bm_ack
    output logic [7:0]                  bm_idx,         // 64 bytes each
    input  wire                         bm_ack,         // one cycle, with bm_data
    input  wire  [511:0]                bm_data,        // block = {idx, bit}
    output logic                        bq_req,         // level until bq_ack
    output logic [LB_W+PL_LG-1:0]       bq_block,       // {block of the plane, plane}
    input  wire                         bq_ack,         // one cycle, with the entries of the block and of the
    input  wire  map_t                  bq_map,         // physical block behind it
    input  wire  phy_t                  bq_phy,
    input  wire  [15:0]                 st_pec_max,
    input  wire  [31:0]                 st_avg,
    input  wire  [15:0]                 st_retired,
    input  wire  [15:0]                 st_bad,
    input  wire  [2:0]                  st_spare_min,

    // logs (hbf_log)
    output logic                        lg_req,         // level until lg_ack
    output logic [2:0]                  lg_page,        // 0 smart, 1 HBF errors, 2 UCIe errors, 3 telemetry,
                                                        // 5 map of blocks to be refreshed, 6 the same, forget what was read
    output logic [5:0]                  lg_beat,        // 64 bytes each
    input  wire                         lg_ack,         // one cycle, with lg_data and lg_none
    input  wire  [511:0]                lg_data,
    input  wire                         lg_none,        // the whole log is empty
    output logic [1:0]                  lg_grade,       // 1, 2 or 4 ns per cycle
    output logic [15:0]                 lg_interval,    // VSTSZ[31:16]: {value, unit}
    output logic                        lg_snap,        // pulse: take a snapshot now
    output logic                        lg_forget,      // pulse: clear the map of blocks to be refreshed
    output logic [10:0]                 lg_kind,        // which events go into the error log, one bit per EV_*
    input  wire  [14:0]                 lg_cause,       // one cycle each, for the interrupt
    input  wire  [4:0][31:0]            lg_count        // time in us, events lost, newest snapshot, link entry, error entry
);
    localparam int NB_LG = LB_W + PL_LG;                // blocks of the host, log2
    localparam int NZ_LG = LB_W - ZB_LG;                // zones, log2
    localparam int NZ    = 1 << NZ_LG;
    localparam logic [31:0] Z_ALL = 32'((64'd1 << NZ) - 64'd1);
    localparam int MAP_N = NB_LG > 9 ? 1 << (NB_LG - 9) : 1;            // beats of a map with one bit per block
    localparam logic [23:0] O_SUM = 24'h400, O_BLK = 24'h1_0000;        // MMIO offsets behind the registers
    if (NZ_LG < 0 || NZ_LG > 5 || NB_LG > 13) begin : g_sizes
        $error("hbf_csr: at most 32 zones and 8,192 blocks");
    end

    // {info, status}
    localparam logic [6:0] C_OK    = 7'h00;
    localparam logic [6:0] C_1     = {3'd0, 4'h1}, C_2 = {3'd0, 4'h2}, C_3 = {3'd0, 4'h3}, C_5 = {3'd0, 4'h5};
    localparam logic [6:0] C_READY = {3'd2, 4'h4}, C_MUTE = {3'd3, 4'h4}, C_LEN = {3'd5, 4'h4}, C_BUSY = {3'd6, 4'h4};
    localparam logic [6:0] C_JOB   = {3'd6, 4'h6};
    localparam logic [2:0] I_RSVD  = 3'd7;

    typedef struct packed {
        logic [ID_W-1:0]   id;
        logic [ADDR_W-1:0] addr;
        logic [7:0]        len;
        logic [USER_W-1:0] user;
    } cmd_t;

    // ------------------------------------------------------------ the link: one register at the pins, then
    // one command per port and direction
    logic               in_v, fl_q, ad_q, free_q, in_end;
    logic [1:0]         in_kind, in_port;
    logic [31:0]        in_d;
    logic [3:0]         in_n, w_new, r_free, b_free;
    cmd_t [3:0]         rc, wc;
    logic [3:0]         rc_v, wc_v;
    logic [3:0]         w_have;                 // the beat of W is not here yet, but it can be fetched
    logic [3:0]         r_busy, b_busy;         // the place for an answer in hbf_route is taken
    logic [3:0][7:0]    rc_n, wc_n;             // next beat
    logic [3:0][6:0]    wc_code;                // first thing that went wrong in a write burst
    logic [3:0]         rc_step, wc_step, rc_end, wc_end, w_go, r_put, b_put;
    logic [6:0]         w_code;
    assign in_end = in_v && in_n == (in_kind == 2'd2 ? 4'd15 : 4'd2);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {in_v, fl_q, ad_q, free_q, w_new, r_free, b_free} <= '0;
            {in_n, w_have, r_busy, b_busy}                    <= '0;
            {m_ar_free, m_aw_free, m_w_go}                    <= '0;
        end else begin
            {in_v, fl_q, ad_q, free_q, w_new, r_free, b_free} <= {m_dn_v, flushing, ad_wait, cfg_free, m_w_new, m_r_free, m_b_free};
            if (in_v) in_n <= in_end ? '0 : in_n + 1'b1;
            w_have                         <= (w_have & ~w_go) | w_new;
            r_busy                         <= (r_busy & ~r_free) | r_put;
            b_busy                         <= (b_busy & ~b_free) | b_put;
            {m_ar_free, m_aw_free, m_w_go} <= {rc_end, wc_end, w_go};
        end
    always_ff @(posedge clk) {in_kind, in_port, in_d} <= {m_dn_kind, m_dn_port, m_dn_d};
    for (genvar p = 0; p < 4; p++) begin : place
        wire [1:0] here = {in_v && in_kind == 2'd1 && in_port == 2'(p), in_v && in_kind == 2'd0 && in_port == 2'(p)};
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {rc_v[p], wc_v[p]} <= '0;
            else begin
                rc_v[p] <= rc_v[p] ? !rc_end[p] : here[0] && in_end;
                wc_v[p] <= wc_v[p] ? !wc_end[p] : here[1] && in_end;
            end
        always_ff @(posedge clk) begin
            for (int i = 0; i < $bits(cmd_t); i++) begin                // three words, lowest first
                if (here[0] && in_n[1:0] == 2'(i / 32)) rc[p][i] <= in_d[i % 32];
                if (here[1] && in_n[1:0] == 2'(i / 32)) wc[p][i] <= in_d[i % 32];
            end
            if (here[0])         rc_n[p] <= '0;
            else if (rc_step[p]) rc_n[p] <= rc_n[p] + 1'b1;
            if (here[1]) begin
                wc_n[p]    <= '0;
                wc_code[p] <= C_OK;
            end else if (wc_step[p]) begin
                wc_n[p]    <= wc_n[p] + 1'b1;
                wc_code[p] <= w_code;
            end
        end
    end

    // ------------------------------------------------------------ who is next
    typedef enum logic [3:0] {IDLE, LOAD, ADD, FLAG, DEC, REG, ASK, HOLD, MORE, PAIR, START, DONE, ANSWER, SEND} st_t;
    st_t                st;
    logic [15:0]        rq;
    logic               any, side, wr;          // this one came over the sideband; it is a write
    logic [3:0]         idx;
    logic [1:0]         port;
    logic               an_valid, an_take;
    logic [1:0]         an_port;
    logic [ID_W-1:0]    an_id;
    logic [6:0]         an_code;
    assign rq = {6'd0, an_valid && !b_busy[an_port], sb_valid && !sb_ack, wc_v & w_have & ~b_busy, rc_v & ~r_busy};
    assign w_go = st == IDLE && any && !idx[3] && idx[2] ? 4'b0001 << idx[1:0] : 4'b0000;
    hbf_rr #(.N(16)) u_rr (.clk, .rst_n, .req(rq), .any, .idx, .done(st == IDLE && any), .done_idx(idx));

    // ------------------------------------------------------------ the beat that is being dealt with
    cmd_t               c;
    logic [7:0]         n;
    logic [511:0]       d;                      // data of a write, later what a read gives
    logic [24:0]        off;                    // byte offset of the register
    logic [16:0]        unit, uend;             // 64-byte piece of a log, and the last one of the burst
    logic               one, last;
    logic               f_usr, f_u2, f_top, f_a12, f_a16, f_dhi, f_al;     // reserved bits are set, ...
    logic               o_reg, o_sum, o_blk, u_ok, z_bad;
    logic [7:0]         op;
    logic               adm;
    assign op  = c.addr[7:0];
    assign adm = c.user[1:0] == 2'b10;

    always_ff @(posedge clk)
        case (st)
            IDLE: begin
                port <= idx[1:0];
                side <= idx[3];
                wr   <= idx[3] ? sb_we : idx[2];
            end
            LOAD: begin
                c <= side ? {ID_W'(0), 4'd0, 4'd0, sb_addr, 8'h20, 8'd0, 6'd0, sb_mmio, 2'b10} : wr ? wc[port] : rc[port];
                n <= side ? '0 : wr ? wc_n[port] : rc_n[port];
            end
            ADD: begin
                off   <= {1'b0, c.addr[31:8]} + 25'({n, 2'b00});
                unit  <= {1'b0, c.addr[31:16]} + 17'(n);
                uend  <= {1'b0, c.addr[31:16]} + 17'(c.len);
                one   <= c.len == '0;
                last  <= n == c.len;
                f_usr <= c.user[USER_W-1:3] != '0;
                f_u2  <= c.user[2];
                f_top <= c.addr[ADDR_W-1:32] != '0;
                f_a16 <= c.addr[31:16] != '0;
                f_a12 <= c.addr[31:12] != '0;
                f_dhi <= d[511:32] != '0;
            end
            FLAG: begin
                f_al  <= off[1:0] == '0;
                o_reg <= off[24:10] == '0;
                o_sum <= off >= 25'(O_SUM) && off < 25'(O_SUM) + 25'(4 * NZ);
                o_blk <= off >= 25'(O_BLK) && off < 25'(O_BLK) + 25'(8 << NB_LG);
                case ({op == 8'h0A, c.addr[9:8]})
                    3'b000:  u_ok <= uend < 17'd2;
                    3'b001:  u_ok <= uend < 17'd16;
                    3'b010:  u_ok <= uend < 17'd8;
                    3'b011:  u_ok <= uend < 17'd16;
                    default: u_ok <= uend < 17'(MAP_N);
                endcase
                // bitmap of zones: at least one, none that is not there; without a bitmap nothing at all
                z_bad <= f_dhi || (c.addr[9:8] == 2'b10 ? d[31:0] == '0 || (d[31:0] & ~Z_ALL) != '0 : d[31:0] != '0);
            end
            default: ;
        endcase

    // ------------------------------------------------------------ what is it
    typedef enum logic [3:0] {W_NONE, W_REG, W_AON, W_LINK, W_BLK, W_SUM, W_MAP, W_LOG, W_PAIR, W_ERASE} what_t;
    what_t              what, what_nx;
    logic [6:0]         code, code_nx;
    logic [2:0]         page_nx;
    always_comb begin
        what_nx = W_NONE;
        code_nx = C_3;                                              // unknown
        page_nx = {1'b0, c.addr[9:8]};
        if (fl_q && !side) code_nx = C_MUTE;
        else if (adm)
            case ({wr, op})
                {1'b1, 8'h01}: begin                                // Set Feature
                    if (f_usr || f_u2)                      code_nx = {I_RSVD, 4'h1};
                    else if (!one)                          code_nx = C_LEN;
                    else if (f_top || !o_reg || !f_al)      code_nx = C_1;
                    else                                    {what_nx, code_nx} = {W_REG, C_OK};
                end
                {1'b0, 8'h02}: begin                                // Get Feature
                    if (f_usr || f_u2)                      code_nx = {I_RSVD, 4'h1};
                    else if (!one)                          code_nx = C_LEN;
                    else if (f_top || !o_reg || !f_al)      code_nx = C_1;
                    else                                    {what_nx, code_nx} = {W_REG, C_OK};
                end
                {1'b1, 8'h03}: begin                                // Secure Erase
                    if (f_usr || f_u2 || f_top || f_a12)    code_nx = {I_RSVD, 4'h1};
                    else if (!one)                          code_nx = C_LEN;
                    else if (c.addr[11] || c.addr[9:8] == 2'b11) code_nx = C_1;
                    else if (!c.addr[10])                   code_nx = C_OK;         // "no secure erase"
                    else if (z_bad)                         code_nx = C_2;
                    else                                    {what_nx, code_nx} = {W_ERASE, C_OK};
                end
                {1'b0, 8'h04}: begin                                // Get Log Page
                    if (c.addr[11:10] != 2'b00)             code_nx = C_1;
                    else if (f_usr || f_u2 || f_top || c.addr[15:12] != '0) code_nx = {I_RSVD, 4'h2};
                    else if (!u_ok)                         code_nx = C_2;
                    else                                    {what_nx, code_nx} = {W_LOG, C_OK};
                end
                {1'b1, 8'h07}: code_nx = C_1;                       // BIST: no type is there
                {1'b1, 8'h08}: begin                                // Zone Remapping
                    if (f_usr || f_u2 || f_top || f_a16)    code_nx = {I_RSVD, 4'h2};
                    else if (!one)                          code_nx = C_LEN;
                    else if (c.addr[15:8] != '0)            code_nx = C_2;
                    else if (cfg_wls != 2'b10)              code_nx = C_5;
                    else                                    {what_nx, code_nx} = {W_PAIR, C_OK};
                end
                {1'b0, 8'h09}: begin                                // Read UCIe Errors
                    if (f_usr || f_u2 || f_top || c.addr[31:8] != '0) code_nx = {I_RSVD, 4'h2};
                    else if (!one)                          code_nx = C_2;
                    else                                    {what_nx, code_nx} = {W_LINK, C_OK};
                end
                {1'b0, 8'h0A}: begin                                // Reduced Capacity
                    page_nx = {1'b1, c.addr[9:8]};
                    if (c.addr[15:8] > 8'd2)                code_nx = C_1;
                    else if (f_usr || f_u2 || f_top)        code_nx = {I_RSVD, 4'h2};
                    else if (!u_ok)                         code_nx = C_2;
                    else if (c.addr[9:8] != 2'b00)          {what_nx, code_nx} = {W_LOG, C_OK};
                    else if (!run)                          code_nx = C_READY;
                    else                                    {what_nx, code_nx} = {W_MAP, C_OK};
                end
                {1'b0, 8'h20}, {1'b1, 8'h20}: begin                 // Register Read, Register Write
                    if (f_usr || f_top)                     code_nx = {I_RSVD, 4'h1};
                    else if (!f_al)                         code_nx = C_1;
                    else if (!f_u2) begin
                        if (side || !o_reg)                 code_nx = C_1;
                        else                                {what_nx, code_nx} = {W_AON, C_OK};
                    end else if (o_reg)                     {what_nx, code_nx} = {W_REG, C_OK};
                    else if (!o_sum && !o_blk)              code_nx = C_1;
                    else if (wr)                            code_nx = C_OK;         // cannot be written
                    else if (!run)                          code_nx = C_READY;
                    else                                    {what_nx, code_nx} = {o_sum ? W_SUM : W_BLK, C_OK};
                end
                default: ;
            endcase
    end

    // ------------------------------------------------------------ questions to other blocks. A request stands until it is
    // answered, also when nobody waits for it any more; until then the same block is not asked again
    logic [3:0]         ask, ack, rqs, dead;    // 0 always-on, 1 bitmap, 2 table entries, 3 log
    logic               got;
    logic [TMO_LG:0]    tmo;
    logic [ZB_LG+PL_LG-1:0] cnt;                // blocks of a zone
    logic               cnt_end;
    logic [31:0]        info;
    always_comb
        case (what)
            W_AON:        ask = 4'b0001;
            W_MAP:        ask = 4'b0010;
            W_BLK, W_SUM: ask = 4'b0100;
            W_LOG:        ask = 4'b1000;
            default:      ask = 4'b0000;
        endcase
    assign {lg_req, bq_req, bm_req, ao_valid} = rqs;
    assign ack     = {lg_ack, bq_ack, bm_ack, ao_ack} & rqs;
    assign got     = |(ack & ask);
    assign cnt_end = what != W_SUM || cnt == '1;
    assign info    = off[2] ? {5'd0, bq_map.next, bq_phy.pec}
                            : {bq_map.retired, bq_map.failed, bq_map.blank, bq_map.over, bq_map.keep, bq_map.busy,
                               bq_phy.lost, 4'd0, bq_phy.reads};

    always_ff @(posedge clk) begin
        if (st == ASK && (dead & ask) == '0) begin
            if (ask[0]) begin
                ao_we    <= wr;
                ao_addr  <= {2'b00, off[9:0]};
                ao_wdata <= d[31:0];
            end
            if (ask[1]) bm_idx   <= unit[7:0];
            if (ask[2]) bq_block <= what == W_SUM ? {off[NZ_LG+1:2], cnt} : off[NB_LG+2:3];
            if (ask[3]) lg_beat  <= unit[5:0];
        end
        if (st == DEC) begin
            lg_page <= dead[3] ? lg_page : page_nx;
            cnt     <= '0;
        end else if (st == MORE) cnt <= cnt + 1'b1;
        tmo <= st == ASK ? '0 : tmo + 1'b1;
    end

    // ------------------------------------------------------------ remapping: all pairs are looked at before the first one is
    // exchanged. A pair of twice the same number is an unused place
    logic [15:0]            pu;                 // pairs that count
    logic [15:0][ZN_W-1:0]  pa, pb;
    logic [31:0]            seen;
    logic [3:0]             k;
    logic                   p_bad, use_k, out_k;
    assign use_k = d[15:0] != d[31:16];
    assign out_k = d[15:0] >= 16'(NZ) || d[31:16] >= 16'(NZ);
    always_ff @(posedge clk)
        if (st == DEC) begin
            seen  <= '0;
            p_bad <= 1'b0;
            k     <= '0;
        end else if (st == PAIR) begin
            pu <= {use_k, pu[15:1]};
            pa <= {d[4:0], pa[15:1]};
            pb <= {d[20:16], pb[15:1]};
            if (use_k) begin
                seen  <= seen | (32'd1 << d[4:0]) | (32'd1 << d[20:16]);
                p_bad <= p_bad || out_k || seen[d[4:0]] || seen[d[20:16]];
            end
            k <= k + 1'b1;
        end

    // ------------------------------------------------------------ jobs
    logic               jb_go, jb_busy, jb_erase, jb_remap, later;
    logic [1:0]         jb_st_erase, jb_st_reg, rj_go;
    logic [31:0]        rj_zones, zones;
    logic [6:0]         code_job;
    assign zones = c.addr[9:8] == 2'b10 ? d[31:0] : Z_ALL;
    always_comb begin
        code_job = C_OK;
        if (what == W_ERASE) begin
            if (jb_erase)      code_job = C_3;
            else if (jb_busy)  code_job = C_BUSY;
            else if (!run)     code_job = C_READY;
        end else begin
            if (p_bad)         code_job = C_1;
            else if (pu != '0) code_job = jb_busy ? C_JOB : !run ? C_READY : C_OK;
        end
    end
    assign jb_go = st == START && code_job == C_OK && (what == W_ERASE || pu != '0);
    hbf_csr_job #(.ASK_LG(ASK_LG), .OLD_LG(OLD_LG), .RUN_LG(RUN_LG)) u_job (
        .clk, .rst_n, .cold, .run, .flushing(fl_q), .rd_hold, .rd_none, .rd_idle,
        .go(jb_go), .go_remap(what == W_PAIR), .go_port(port), .go_id(c.id), .go_zones(zones), .go_use(pu), .go_a(pa), .go_b(pb),
        .rj_go, .rj_zones, .busy(jb_busy), .erase(jb_erase), .remap(jb_remap), .st_erase(jb_st_erase), .st_reg(jb_st_reg),
        .an_valid, .an_port, .an_id, .an_code, .an_take,
        .ad_valid, .ad_ready, .ad_op, .ad_a, .ad_b, .ad_zones, .ad_done, .ad_dop, .ad_status);

    // ------------------------------------------------------------ registers
    logic               rg_go, rg_done, rg_none, rg_ro, rg_bad, rg_strict;
    logic [31:0]        rg_rdata, tmr0, tmr1;
    logic               rb_go, rst_wanted, rd_wait;
    logic [1:0]         rb_type;
    logic               w_retry;
    logic [2:0]         w_lvl, w_thr;
    logic [15:0]        w_batch;
    assign rg_strict = op == 8'h01;
    hbf_csr_regs #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .ZB_LG(ZB_LG), .PEC_LIMIT(PEC_LIMIT), .ADM_ID(ADM_ID)) u_regs (
        .clk, .rst_n, .cold, .rg_go, .rg_we(wr && !(rg_strict && f_dhi)), .rg_strict, .rg_addr(off[9:2]), .rg_wdata(d[31:0]),
        .rg_done, .rg_rdata, .rg_none, .rg_ro, .rg_bad,
        .en, .grade(lg_grade), .cfg_wls, .tmr0, .tmr1, .lg_interval, .lg_kind,
        .cfg_retry_host(w_retry), .cfg_max_lvl(w_lvl), .cfg_cecc_thr(w_thr), .cfg_keep, .cfg_lost_limit, .cfg_rd_limit,
        .cfg_max_units, .cfg_max_prog, .cfg_max_erase, .cfg_tttemp, .cfg_shut, .cfg_step, .cfg_prop, .cfg_period,
        .cfg_gap_min, .cfg_gap_max, .rb_go, .rb_type, .ces_clr, .lg_snap, .lg_forget, .rj_go, .rj_zones, .lockout,
        .run, .fatal, .shst, .stop_req, .st_start, .st_copy, .st_safe, .light, .severe, .shutdown, .ces, .st_tj, .st_share,
        .rst_wanted, .rd_wait, .dead({dead[3], dead[2] | dead[1], dead[0]}), .job_erase(jb_erase), .job_remap(jb_remap),
        .st_erase(jb_st_erase), .st_reg(jb_st_reg), .ad_left, .st_pec_max, .st_avg, .st_retired, .st_bad, .st_spare_min,
        .lg_count, .cause(lg_cause), .irq);
    hbf_csr_tmr u_tmr (.clk, .rst_n, .tmr0, .tmr1, .grade(lg_grade), .limit(cfg_t_collect), .wait_cyc(w_batch));

    // the read path wants its settings steady while commands are under way: ask hbf_route for a gap. Its reads have been answered then, but
    // hbf_rd_core may still be busy with the rest of a page: wait until it has been idle for 16 cycles in a row (up to eight registers may
    // stand in the wire rd_idle, as for hbf_csr_job), change the settings, and give them 16 cycles to get there before the next command
    logic [4:0] cfg_n;
    assign rd_wait = {cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait} != {w_retry, w_lvl, w_thr, w_batch};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait} <=
                {hbf_csr_pkg::I_RDCFG[0], hbf_csr_pkg::I_RDCFG[6:4], hbf_csr_pkg::I_RDCFG[10:8], 16'd0};
            cfg_ask <= 1'b0;
            cfg_n   <= '0;
        end else begin
            if (cfg_n == 5'd15) {cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait} <= {w_retry, w_lvl, w_thr, w_batch};
            cfg_n   <= cfg_ask && free_q && (rd_idle || cfg_n[4]) ? cfg_n + 1'b1 : '0;
            cfg_ask <= cfg_ask ? cfg_n != '1 : rd_wait && !free_q;
        end

    // ------------------------------------------------------------ the engine
    logic [6:0] code_rg;                        // what the register file thinks about the access
    always_comb begin
        code_rg = C_OK;
        if (op == 8'h20) begin
            if (rg_none && off[9:8] == 2'b11) code_rg = C_1;        // below 0x300 all is in table 16, "reserved" reads 0
        end else if (rg_none)                 code_rg = C_1;
        else if (wr && rg_ro)                 code_rg = C_3;
        else if (wr && (rg_bad || f_dhi))     code_rg = C_2;
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st    <= IDLE;
            rg_go <= 1'b0;
            rqs   <= '0;
            dead  <= '0;
        end else begin
            rg_go <= 1'b0;
            rqs   <= rqs & ~ack;
            dead  <= dead & ~ack;
            case (st)
                IDLE:   if (any) st <= idx[3] && idx[0] ? ANSWER : LOAD;
                LOAD:   if (!wr || side || (in_end && in_kind == 2'd2)) st <= ADD;
                ADD:    st <= FLAG;
                FLAG:   st <= DEC;
                DEC: begin
                    rg_go <= what_nx == W_REG;
                    case (what_nx)
                        W_NONE, W_LINK: st <= DONE;
                        W_REG:   st <= REG;
                        W_PAIR:  st <= PAIR;
                        W_ERASE: st <= START;
                        default: st <= ASK;
                    endcase
                end
                REG:    if (rg_done) st <= DONE;
                ASK: begin
                    st  <= (dead & ask) != '0 ? DONE : HOLD;
                    rqs <= (rqs & ~ack) | ((dead & ask) != '0 ? 4'd0 : ask);
                end
                HOLD:
                    if (got)              st <= cnt_end ? DONE : MORE;
                    else if (tmo[TMO_LG]) begin
                        st   <= DONE;
                        dead <= (dead & ~ack) | ask;
                    end
                MORE:   st <= ASK;
                PAIR:   if (k == '1) st <= START;
                START:  st <= DONE;
                DONE, ANSWER: st <= r_put != '0 || b_put != '0 ? SEND : IDLE;
                default: if (up_n == '0) st <= IDLE;                // SEND
            endcase
        end

    always_ff @(posedge clk)
        case (st)
            LOAD: if (!wr || side)                     d <= wr ? 512'(sb_wdata) : '0;
                  else if (in_v && in_kind == 2'd2)    d <= {in_d, d[511:32]};
            DEC: begin
                what  <= what_nx;
                code  <= code_nx;
                later <= 1'b0;
                if (what_nx == W_LINK) d <= 512'(lk_stat);
            end
            REG: if (rg_done) begin
                code <= code_rg;
                if (!wr) d <= 512'(rg_rdata);
            end
            ASK: if ((dead & ask) != '0) code <= C_MUTE;
            HOLD:
                if (got)
                    case (what)
                        W_AON:   d <= 512'(ao_rdata);
                        W_MAP:   d <= bm_data;
                        W_BLK:   d <= 512'(info);
                        W_SUM:   if (!bq_map.retired) d[31:0] <= d[31:0] + 32'(bq_phy.pec);
                        default: begin
                            d    <= lg_data;
                            code <= lg_none ? C_3 : C_OK;
                        end
                    endcase
                else if (tmo[TMO_LG]) code <= C_MUTE;
            PAIR, SEND: d <= d >> 32;
            DONE: if (!good) d <= '0;
            START: begin
                code  <= code_job;
                later <= jb_go;
            end
            default: ;
        endcase

    // ------------------------------------------------------------ answers
    logic good;
    assign good    = code == C_OK;
    assign an_take = st == ANSWER;
    assign w_code  = wc_code[port] != C_OK ? wc_code[port] : code;
    always_comb begin
        {rc_step, wc_step} = '0;
        if (st == DONE && !side) begin
            rc_step[port] = !wr;
            wc_step[port] = wr;
        end
        rc_end = rc_step & {4{last}};
        wc_end = wc_step & {4{last}};
        r_put  = rc_step;
        b_put  = an_take ? 4'b0001 << an_port : wc_end & {4{!later}};
    end

    // DONE and ANSWER give the first word; the data follow out of d
    logic [4:0] up_n;                           // words still to come
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            m_up_v <= 1'b0;
            sb_ack <= 1'b0;
        end else begin
            m_up_v <= r_put != '0 || b_put != '0 || (st == SEND && up_n != '0);
            sb_ack <= st == DONE && side;
        end
    always_ff @(posedge clk)
        case (st)
            DONE: begin
                m_up_kind <= wr;
                m_up_port <= port;
                m_up_d    <= wr ? 32'({w_code, c.user[1:0], w_code == C_OK ? RESP_OKAY : RESP_SLVERR, c.id})
                                : 32'({code, c.user[1:0], last, good ? RESP_OKAY : RESP_SLVERR, c.id});
                up_n      <= wr ? '0 : 5'd16;
            end
            ANSWER: begin
                m_up_kind <= 1'b1;
                m_up_port <= an_port;
                m_up_d    <= 32'({an_code, 2'b10, an_code == C_OK ? RESP_OKAY : RESP_SLVERR, an_id});
                up_n      <= '0;
            end
            SEND: begin
                m_up_d <= d[31:0];
                up_n   <= up_n - 1'b1;
            end
            default: ;
        endcase
    always_ff @(posedge clk)
        if (st == DONE) begin
            sb_rdata <= good && !wr ? d[31:0] : '0;
            sb_err   <= !good;
        end

    // ------------------------------------------------------------ BUCR: a reset, after the answers have left
    // 64 steps per cycle without a waiting answer, one per cycle with one: a host that does not take an answer
    // cannot put the reset off for ever. While one is on its way one more is kept, of two the one with the higher type: it
    // resets all that the other one would, too
    localparam int AGE_W = $clog2(64 * RST_GAP) + 1;
    logic             rb_want, rb_wait, rb_free;     // one is wanted, one is on its way, the next one can go
    logic [1:0]       rb_next;
    logic [AGE_W-1:0] rb_age;
    logic [$clog2(RST_LEN):0] rb_len;
    assign rst_wanted = rb_want || rb_wait || rst_req;
    assign rb_free    = !rb_wait && !rst_req;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {rb_want, rb_wait, rst_req} <= '0;
            {rb_age, rb_len}            <= '0;
            {rb_next, rst_type}         <= '0;
        end else begin
            if (rb_go) begin
                rb_want <= 1'b1;
                if (rb_free || !rb_want || rb_type > rb_next) rb_next <= rb_type;
            end else if (rb_free) rb_want <= 1'b0;
            if (rb_want && rb_free) begin
                rb_wait  <= 1'b1;
                rst_type <= rb_next;
                rb_age   <= '0;
            end else if (rb_wait) begin
                rb_age <= rb_age + (b_busy == '0 && !ad_q && !(st != IDLE && wr) ? AGE_W'(64) : AGE_W'(1));
                if (rb_age[AGE_W-1]) begin
                    rb_wait <= 1'b0;
                    rst_req <= 1'b1;
                    rb_len  <= '0;
                end
            end else if (rst_req) begin
                rb_len  <= rb_len + 1'b1;
                if (rb_len == ($clog2(RST_LEN)+1)'(RST_LEN - 1)) rst_req <= 1'b0;
            end
        end

    // ------------------------------------------------------------ stop: EN from 1 to 0, or too hot
    logic was_en;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {was_en, stop_req} <= '0;
        else begin
            if (en) was_en <= 1'b1;
            stop_req <= shutdown || (was_en && !en);
        end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_in: assert property (@(posedge clk) disable iff (!rst_n) in_v && in_kind == 2'd2 |-> st == LOAD) else $error("data that nobody has asked for");
    for (genvar p = 0; p < 4; p++) begin : chk
        a_w: assert property (@(posedge clk) disable iff (!rst_n) w_new[p] |-> !w_have[p]) else $error("two beats of W at once");
        a_fr: assert property (@(posedge clk) disable iff (!rst_n) r_free[p] |-> r_busy[p]) else $error("an answer on R was taken that is not there");
        a_fb: assert property (@(posedge clk) disable iff (!rst_n) b_free[p] |-> b_busy[p]) else $error("an answer on B was taken that is not there");
    end
    a_ao: assert property (@(posedge clk) disable iff (!rst_n) ao_valid && !ao_ack |=> ao_valid && $stable({ao_we, ao_addr, ao_wdata}));
    a_bm: assert property (@(posedge clk) disable iff (!rst_n) bm_req && !bm_ack |=> bm_req && $stable(bm_idx));
    a_bq: assert property (@(posedge clk) disable iff (!rst_n) bq_req && !bq_ack |=> bq_req && $stable(bq_block));
    a_lg: assert property (@(posedge clk) disable iff (!rst_n) lg_req && !lg_ack |=> lg_req && $stable({lg_page, lg_beat}));
    a_sb: assert property (@(posedge clk) disable iff (!rst_n) sb_ack |-> sb_valid) else $error("a sideband request was withdrawn");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
