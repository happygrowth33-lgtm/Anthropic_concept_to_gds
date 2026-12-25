// hbf_csr_regs: the registers of a channel in the first 1,024 bytes of its MMIO space: table 16
// and the registers of this product from 0x300 on. Offsets, masks and reset values: gen_csr.py.
//
// One access at a time: rg_go for one cycle, the address and data stand from then on until rg_done,
// three cycles later, with
//   rg_rdata  the register
//   rg_none   there is no register at this place (reads 0)
//   rg_ro     nothing in it can be written
//   rg_bad    the data hold a value that is reserved, or ones where nothing can be written
// A write takes every field whose new value is allowed and leaves the others as they are. With rg_strict (Set
// Feature) it is done only if the register can be written and nothing in the data is wrong.
`default_nettype none
module hbf_csr_regs
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_csr_pkg::*;
#(
    parameter int              PL_LG     = 7,
    parameter int              BLK_LG    = 10,
    parameter int              LB_W      = 6,
    parameter int              ZB_LG     = 1,
    parameter int              PEC_LIMIT = 50_000,
    parameter logic [ID_W-1:0] ADM_ID    = '1
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cold,           // as at hbf_csr

    input  wire                 rg_go,
    input  wire                 rg_we,
    input  wire                 rg_strict,
    input  wire  [9:2]          rg_addr,
    input  wire  [31:0]         rg_wdata,
    output logic                rg_done,
    output logic [31:0]         rg_rdata,
    output logic                rg_none,
    output logic                rg_ro,
    output logic                rg_bad,

    // settings
    output logic                en,
    output logic [1:0]          grade,          // 2**grade ns per cycle
    output logic [1:0]          cfg_wls,
    output logic [31:0]         tmr0,
    output logic [31:0]         tmr1,
    output logic [15:0]         lg_interval,
    output logic [10:0]         lg_kind,
    output logic                cfg_retry_host,
    output logic [2:0]          cfg_max_lvl,
    output logic [2:0]          cfg_cecc_thr,
    output logic                cfg_keep,
    output logic [1:0]          cfg_lost_limit,
    output logic [RDC_W-1:0]    cfg_rd_limit,
    output logic [7:0]          cfg_max_units,
    output logic [7:0]          cfg_max_prog,
    output logic [7:0]          cfg_max_erase,
    output logic [23:0]         cfg_tttemp,
    output logic [7:0]          cfg_shut,
    output logic [7:0]          cfg_step,
    output logic [7:0]          cfg_prop,
    output logic [23:0]         cfg_period,
    output logic [15:0]         cfg_gap_min,
    output logic [15:0]         cfg_gap_max,

    // things that happen, one cycle each
    output logic                rb_go,          // BUCR: reset wanted
    output logic [1:0]          rb_type,
    output logic                ces_clr,
    output logic                lg_snap,
    output logic                lg_forget,
    output logic [1:0]          rj_go,          // jobs for the zones of rj_zones: 0 forget lost pages, 1 end rewrites
    output logic [31:0]         rj_zones,
    output logic                lockout,        // the direct access port stays shut until power goes (8.3.4)

    // the hardware
    input  wire                 run,
    input  wire                 fatal,
    input  wire  [1:0]          shst,
    input  wire                 stop_req,
    input  wire  [2:0]          st_start,
    input  wire  [31:0]         st_copy,
    input  wire                 st_safe,        // the contents would survive a loss of power now
    input  wire                 light,
    input  wire                 severe,
    input  wire                 shutdown,
    input  wire                 ces,
    input  wire  [7:0]          st_tj,
    input  wire  [15:0]         st_share,
    input  wire                 rst_wanted,
    input  wire                 rd_wait,        // settings of the read path wait
    input  wire  [2:0]          dead,           // {log, block management, always-on} did not answer
    input  wire                 job_erase,
    input  wire                 job_remap,
    input  wire  [1:0]          st_erase,
    input  wire  [1:0]          st_reg,
    input  wire  [15:0]         ad_left,
    input  wire  [15:0]         st_pec_max,
    input  wire  [31:0]         st_avg,
    input  wire  [15:0]         st_retired,
    input  wire  [15:0]         st_bad,
    input  wire  [2:0]          st_spare_min,
    input  wire  [4:0][31:0]    lg_count,       // time, lost, snapshots, link entries, error entries
    input  wire  [14:0]         cause,          // one cycle each
    output logic                irq
);
    localparam logic [23:0] KEY   = 24'h484246;
    localparam logic [31:0] QUART = 32'(1 << (PL_LG + LB_W + BLK_LG - 2));

    // ------------------------------------------------------------ the access: look, write, answer
    logic           p1, p2, bad, wr;
    logic [31:0]    d;
    logic [11:0]    a;
    assign d = rg_wdata;
    assign a = {2'b00, rg_addr, 2'b00};

    // what is allowed in the fields that know reserved values
    logic mocs_ok, ssg_ok, wls_ok, type_ok, snap_ok, unit_ok, units_ok, prog_ok, erase_ok;
    assign mocs_ok  = d[27:24] == 4'd0 || (d[27:24] >= 4'd7 && d[27:24] <= 4'hD);
    assign ssg_ok   = d[23:16] == 8'h01 || d[23:16] == 8'h02 || d[23:16] == 8'h04;
    assign wls_ok   = d[7] != d[6];
    assign type_ok  = d[1:0] != 2'b11;
    assign snap_ok  = d[17:16] != 2'b11;
    assign unit_ok  = d[7:0] <= 8'd5;
    assign units_ok = d[7:0] != '0 && d[7:0] <= I_MAXDLU[7:0];
    assign prog_ok  = d[15:8] != '0;
    assign erase_ok = d[23:16] != '0;

    logic [31:0] can;                           // bits that mean something in a write
    logic        val_ok;
    always_comb begin
        can    = '0;
        val_ok = 1'b1;
        case (a)
            A_BUCC:     begin can = W_BUCC;     val_ok = mocs_ok && ssg_ok && wls_ok; end
            A_BUCR:     begin can = '1;         val_ok = type_ok && d[31:8] == KEY && d[7:2] == '0; end
            A_TMON:     can = 32'd3;
            A_VSTSZ_0:  begin can = W_VSTSZ_0;  val_ok = snap_ok; end
            A_TMR0:     begin can = W_TMR0;     val_ok = unit_ok; end
            A_TMR1:     begin can = W_TMR1;     val_ok = unit_ok; end
            A_LOCKOUT:  can = 32'd1;
            A_TTTEMP:   can = W_TTTEMP;
            A_RDCFG:    can = W_RDCFG;
            A_BLKCFG:   can = W_BLKCFG;
            A_RDLIM:    can = W_RDLIM;
            A_WRCFG:    begin can = W_WRCFG;    val_ok = units_ok && prog_ok && erase_ok; end
            A_THCFG:    can = W_THCFG;
            A_THPER:    can = W_THPER;
            A_THGAP:    can = W_THGAP;
            A_ISTAT:    can = 32'h7FFF;
            A_IMASK:    can = W_IMASK;
            A_LOGKIND:  can = W_LOGKIND;
            A_CTRL:     can = 32'd15;
            A_JOBZ:     can = W_JOBZ;
            A_SCRATCH:  can = W_SCRATCH;
            default:    ;
        endcase
    end
    assign bad = !val_ok || (d & ~can) != '0;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {p1, p2, rg_done} <= '0;
        else        {p1, p2, rg_done} <= {rg_go, p1, p2};
    always_ff @(posedge clk) begin
        rg_none <= !IS_REG[rg_addr];
        rg_ro   <= !IS_RW[rg_addr];
        rg_bad  <= bad;
    end
    assign wr = p2 && rg_we && !(rg_strict && (rg_none || rg_ro || rg_bad));

    // ------------------------------------------------------------ registers
    logic [3:0]  mocs;
    logic [7:0]  ssg;
    logic [31:0] scratch;
    logic [14:0] istat, imask, clear;
    assign clear = wr && a == A_ISTAT ? d[14:0] : '0;
    assign grade = ssg[0] ? 2'd2 : ssg[1] ? 2'd1 : 2'd0;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {mocs, ssg, cfg_wls, en}                    <= {I_BUCC[27:16], I_BUCC[7:6], I_BUCC[0]};
            rb_type                                     <= I_BUCR[1:0];
            lg_interval                                 <= I_VSTSZ_0[31:16];
            tmr0                                        <= I_TMR0;
            tmr1                                        <= I_TMR1;
            cfg_tttemp                                  <= I_TTTEMP[23:0];
            {cfg_cecc_thr, cfg_max_lvl, cfg_retry_host} <= {I_RDCFG[10:8], I_RDCFG[6:4], I_RDCFG[0]};
            {cfg_lost_limit, cfg_keep}                  <= {I_BLKCFG[5:4], I_BLKCFG[0]};
            cfg_rd_limit                                <= I_RDLIM[RDC_W-1:0];
            {cfg_max_erase, cfg_max_prog, cfg_max_units} <= I_WRCFG[23:0];
            {cfg_prop, cfg_step, cfg_shut}              <= I_THCFG[23:0];
            cfg_period                                  <= I_THPER[23:0];
            {cfg_gap_max, cfg_gap_min}                  <= I_THGAP;
            lg_kind                                     <= I_LOGKIND[10:0];
            scratch                                     <= I_SCRATCH;
            imask                                       <= I_IMASK[14:0];
            rj_zones                                    <= I_JOBZ;
            istat                                       <= '0;
            {rb_go, ces_clr, lg_snap, lg_forget, rj_go, irq} <= '0;
        end else begin
            rb_go     <= wr && a == A_BUCR && type_ok && d[31:8] == KEY;
            ces_clr   <= wr && a == A_TMON && !d[0];
            lg_snap   <= wr && a == A_CTRL && d[0];
            lg_forget <= wr && a == A_CTRL && d[1];
            rj_go     <= {2{wr && a == A_CTRL}} & d[3:2];
            istat     <= (istat & ~clear) | cause;      // a cause that comes in the same cycle stays
            irq       <= |(istat & imask);
            if (wr)
                case (a)
                    A_BUCC: begin
                        if (mocs_ok) mocs    <= d[27:24];
                        if (ssg_ok)  ssg     <= d[23:16];
                        if (wls_ok)  cfg_wls <= d[7:6];
                        en <= d[0];
                    end
                    A_BUCR:     if (type_ok) rb_type <= d[1:0];
                    A_VSTSZ_0: begin
                        lg_interval[15:2] <= d[31:18];
                        if (snap_ok) lg_interval[1:0] <= d[17:16];
                    end
                    A_TMR0: begin
                        tmr0[31:8] <= d[31:8];
                        if (unit_ok) tmr0[7:0] <= d[7:0];
                    end
                    A_TMR1: begin
                        tmr1[31:8] <= d[31:8];
                        if (unit_ok) tmr1[7:0] <= d[7:0];
                    end
                    A_TTTEMP:   cfg_tttemp <= d[23:0] & W_TTTEMP[23:0];
                    A_RDCFG:    {cfg_cecc_thr, cfg_max_lvl, cfg_retry_host} <= {d[10:8], d[6:4], d[0]};
                    A_BLKCFG:   {cfg_lost_limit, cfg_keep} <= {d[5:4], d[0]};
                    A_RDLIM:    cfg_rd_limit <= d[RDC_W-1:0];
                    A_WRCFG: begin
                        if (units_ok) cfg_max_units <= d[7:0];
                        if (prog_ok)  cfg_max_prog  <= d[15:8];
                        if (erase_ok) cfg_max_erase <= d[23:16];
                    end
                    A_THCFG:    {cfg_prop, cfg_step, cfg_shut} <= d[23:0];
                    A_THPER:    cfg_period <= d[23:0];
                    A_THGAP:    {cfg_gap_max, cfg_gap_min} <= d;
                    A_IMASK:    imask <= d[14:0];
                    A_LOGKIND:  lg_kind <= d[10:0];
                    A_JOBZ:     rj_zones <= d;
                    A_SCRATCH:  scratch <= d;
                    default:    ;
                endcase
        end

    // no reset: "shall be retained across all reset conditions"
    logic fresh;                                // in a reset and in the first cycle after it
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) fresh <= 1'b1;
        else        fresh <= 1'b0;
    always_ff @(posedge clk)
        if (fresh && cold)                       lockout <= 1'b0;
        else if (wr && a == A_LOCKOUT && d[0])   lockout <= 1'b1;

    // ------------------------------------------------------------ reading: 16 rows of 16 registers
    logic [255:0][31:0] w;
    always_comb begin
        w = '0;
        w[A_BUCCAP_0[9:2]] = I_BUCCAP_0;
        w[A_BUCCAP_1[9:2]] = I_BUCCAP_1;
        w[A_VS[9:2]]       = I_VS;
        w[A_BUCC[9:2]]     = {4'd0, mocs, ssg, 8'd0, cfg_wls, 5'd0, en};
        w[A_BUCSTS[9:2]]   = {28'd0, shst, fatal, run && !severe && !shutdown};
        w[A_BUCR[9:2]]     = {30'd0, rb_type};
        w[A_TMON[9:2]]     = {30'd0, light, ces};
        w[A_FIOSZ_0[9:2]]  = QUART;
        w[A_FIOSZ_1[9:2]]  = QUART;
        w[A_FIOSZ_2[9:2]]  = QUART;
        w[A_FIOSZ_3[9:2]]  = QUART;
        w[A_SMSZ_0[9:2]]   = I_SMSZ_0;
        w[A_SMSZ_1[9:2]]   = I_SMSZ_1;
        w[A_VSTSZ_0[9:2]]  = {lg_interval, I_VSTSZ_0[15:0]};
        w[A_VSTSZ_1[9:2]]  = I_VSTSZ_1;
        w[A_ESZ_0[9:2]]    = I_ESZ_0;
        w[A_ESZ_1[9:2]]    = I_ESZ_1;
        w[A_ENC[9:2]]      = I_ENC;
        w[A_TMR0[9:2]]     = tmr0;
        w[A_TMR1[9:2]]     = tmr1;
        w[A_LOCKOUT[9:2]]  = {31'd0, lockout};
        w[A_MAXPEC[9:2]]   = 32'(PEC_LIMIT);
        w[A_AVGPEC[9:2]]   = st_avg;
        w[A_REDCAP[9:2]]   = {31'd0, st_retired != '0};
        w[A_TTTEMP[9:2]]   = {8'd0, cfg_tttemp};
        w[A_VID[9:2]]      = I_VID;
        w[A_GEO_R1[9:2]]   = 32'd4;
        w[A_GEO_R2[9:2]]   = 32'(1 << (PL_LG - 2));
        w[A_GEO_R3[9:2]]   = 32'(1 << BLK_LG);
        w[A_GEO_R4[9:2]]   = I_GEO_R4;
        w[A_GEO_R5[9:2]]   = 32'(1 << PL_LG);
        w[A_MAXDLU[9:2]]   = I_MAXDLU;
        w[A_ZONES[9:2]]    = 32'(1 << (LB_W - ZB_LG));
        w[A_ZONESZ[9:2]]   = 32'(1 << (ZB_LG + PL_LG + BLK_LG));
        w[A_ADMID[9:2]]    = 32'(ADM_ID);
        w[A_RDCFG[9:2]]    = {21'd0, cfg_cecc_thr, 1'b0, cfg_max_lvl, 3'd0, cfg_retry_host};
        w[A_BLKCFG[9:2]]   = {26'd0, cfg_lost_limit, 3'd0, cfg_keep};
        w[A_RDLIM[9:2]]    = 32'(cfg_rd_limit);
        w[A_WRCFG[9:2]]    = {8'd0, cfg_max_erase, cfg_max_prog, cfg_max_units};
        w[A_THCFG[9:2]]    = {8'd0, cfg_prop, cfg_step, cfg_shut};
        w[A_THPER[9:2]]    = {8'd0, cfg_period};
        w[A_THGAP[9:2]]    = {cfg_gap_max, cfg_gap_min};
        w[A_STAT[9:2]]     = {12'd0, dead, rst_wanted, 2'd0, st_safe, st_start, shst,
                              rd_wait, stop_req, shutdown, severe, light, fatal, en, run};
        w[A_TEMP[9:2]]     = {st_share, 8'd0, st_tj};
        w[A_COPY[9:2]]     = st_copy;
        w[A_JOB[9:2]]      = {job_erase, job_remap, st_erase, st_reg, 10'd0, ad_left};
        w[A_PECNOW[9:2]]   = {16'd0, st_pec_max};
        w[A_BLOCKS[9:2]]   = {st_bad, st_retired};
        w[A_SPARE[9:2]]    = {29'd0, st_spare_min};
        w[A_ISTAT[9:2]]    = {17'd0, istat};
        w[A_IMASK[9:2]]    = {17'd0, imask};
        w[A_LOGKIND[9:2]]  = {21'd0, lg_kind};
        w[A_NERR[9:2]]     = lg_count[0];
        w[A_NLINK[9:2]]    = lg_count[1];
        w[A_NSNAP[9:2]]    = lg_count[2];
        w[A_NLOST[9:2]]    = lg_count[3];
        w[A_TIME[9:2]]     = lg_count[4];
        w[A_JOBZ[9:2]]     = rj_zones;
        w[A_SCRATCH[9:2]]  = scratch;
    end
    logic [15:0][31:0] row;
    always_ff @(posedge clk) begin
        for (int i = 0; i < 16; i++) row[i] <= w[{4'(i), rg_addr[5:2]}];
        rg_rdata <= row[rg_addr[9:6]];
    end
endmodule
`default_nettype wire
