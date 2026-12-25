// hbf_wr_ctl: the host's half of the write path: commands, pages that wait, answers, and their tables. See hbf_wr_core.
//
// It stands beside hbf_route, hbf_wr_dat with the data memory beside hbf_cmd, about 1,000 um away. What goes from one to the other
// (cd_*, dc_*) is a pulse with its data, never an answer in the same cycle, so any number of registers may stand on the way:
// every signal of one direction with the same number of them.
`default_nettype none
// In the layout hbf_wr_dir is a macro of one size and knows no parameters.
`ifdef SYNTHESIS
`define SIZE(p)
`else
`define SIZE(p) #p
`endif
module hbf_wr_ctl
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_wr_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6,
    parameter int CM_LG  = 10,
    parameter int OID_W  = 12
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            wr_idle,

    input  wire  [7:0]                      cfg_max_units,
    input  wire  [31:0]                     cfg_t_collect,
    input  wire                             cfg_severe,
    input  wire                             stop,
    input  wire                             flush,

    // host
    input  wire  [3:0]                      aw_valid,
    output logic [3:0]                      aw_ready,
    input  wire  [3:0][ID_W-1:0]            aw_id,
    input  wire  [3:0][ADDR_W-1:0]          aw_addr,
    input  wire  [3:0][7:0]                 aw_len,
    input  wire  [3:0][USER_W-1:0]          aw_user,
    input  wire  [3:0]                      w_valid,
    output logic [3:0]                      w_ready,
    input  wire  [3:0][511:0]               w_data,
    output logic [3:0]                      b_valid,
    input  wire  [3:0]                      b_ready,
    output logic [3:0][ID_W-1:0]            b_id,
    output logic [3:0][2:0]                 b_resp,
    output logic [3:0][USER_W-1:0]          b_user,

    // read path; hit and part 4 cycles after pw_valid
    input  wire                             pw_valid,
    input  wire  [PAGE_W-1:0]               pw_page,
    input  wire  [PL_LG:0]                  pw_tag,
    output logic                            pw_hit,
    output logic                            pw_part,
    output logic                            inv_valid,
    output logic [PAGE_W-1:0]               inv_page,
    output logic                            inv_block,

    // hbf_blk
    output logic                            wb_valid,
    input  wire                             wb_ready,
    output logic [2:0]                      wb_op,
    output logic [LB_W+PL_LG-1:0]           wb_block,
    output logic [BLK_LG-1:0]               wb_page,
    input  wire                             wa_valid,
    input  wire  [3:0]                      wa_status,
    input  wire  [2:0]                      wa_info,
    input  wire  [PB_W-1:0]                 wa_phys,
    input  wire                             wa_erase,
    input  wire  [NEXT_W-1:0]               wa_next,
    input  wire                             ib_valid,
    output logic                            ib_ready,
    input  wire  [LB_W+PL_LG-1:0]           ib_block,
    output logic [31:0]                     st_units,

    // to hbf_wr_dat, all of them registers
    output logic [3:0]                      cd_v,           // {rel, go, fq, bt}: one of the following is there, one cycle
    output logic [511:0]                    cd_data,        // bt: a beat for the data memory
    output logic [UN_LG+7:0]                cd_bt,          // {first one of its page, does not count, page, beat}
    output logic [UN_LG+PL_LG:0]            cd_fq,          // a read wants what is there of a page: {page, page buffer}
    output logic [PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go,    // program a page: {first erase its block, physical block, page here, page}
    output logic [PL_LG-1:0]                cd_rel,         // give this plane back
    // from hbf_wr_dat
    input  wire  [3:0]                      dc_v,           // {rp, fd: one cycle; room for one more page, idle}
    input  wire  [UN_LG-1:0]                dc_fd,          // the data of this page are no longer needed for reads
    input  wire  [UN_LG+1:0]                dc_rp           // {page, what became of it}
);
    localparam int X_W = UN_LG + BEAT_W;        // {page, beat}

    // ------------------------------------------------------------ registers on the way to and from hbf_wr_dat
    logic                       bt_valid, bt_junk, fq_valid, go_valid, go_erase, rel_valid, dat_idle, pl_room, fd_valid, rp_valid;
    logic [X_W-1:0]             bt_x;
    logic [511:0]               dm_wdata;
    logic [63:0]                ar_wmask, unused_wdata;
    logic [UN_LG-1:0]           fq_unit, go_unit, fd_unit, rp_unit, unused_waddr;
    logic [PL_LG:0]             fq_tag;
    logic [LB_W+BLK_LG+PL_LG-1:0] go_page;
    logic [PB_W-1:0]            go_phys;
    logic [PL_LG-1:0]           rel_plane;
    logic [1:0]                 rp_kind, unused_we;
    logic [X_W-2:0]             unused_a;
    logic                       unused_ar;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cd_v <= '0;
            {rp_valid, fd_valid, pl_room, dat_idle} <= '0;
        end else begin
            cd_v <= {rel_valid, go_valid, fq_valid, bt_valid};
            {rp_valid, fd_valid, pl_room, dat_idle} <= dc_v;
        end
    always_ff @(posedge clk) begin
        if (bt_valid) begin
            cd_data <= dm_wdata;
            cd_bt   <= {ar_wmask[1:0] == 2'b11, bt_junk, bt_x};     // ar_wmask: this beat, or for the first one all
        end
        if (fq_valid)  cd_fq  <= {fq_unit, fq_tag};
        if (go_valid)  cd_go  <= {go_erase, go_phys, go_unit, go_page};
        if (rel_valid) cd_rel <= rel_plane;
        fd_unit            <= dc_fd;
        {rp_unit, rp_kind} <= dc_rp;
    end

    // Look-ups of the read path: the answer stands at the pins 4 cycles after the question, as hbf_rd_core counts it. One register behind
    // the pins, one cycle in hbf_wr_dir, two registers on the way back.
    logic                       q_valid, d_hit, d_part, m_hit, m_part;
    logic [PAGE_W-1:0]          q_page;
    logic [PL_LG:0]             q_tag;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q_valid, m_hit, m_part, pw_hit, pw_part} <= '0;
        else        {q_valid, m_hit, m_part, pw_hit, pw_part} <= {pw_valid, d_hit, d_part, m_hit, m_part};
    always_ff @(posedge clk) {q_page, q_tag} <= {pw_page, pw_tag};

    // ------------------------------------------------------------ host's side
    logic                       up, cm_valid, cm_take, vd_valid, vd_ref, ivo_valid, ivo_done, pw_in;
    logic [1:0]                 cm_port, vd_port;
    cmd_t                       cm;
    logic [X_W-1:0]             vd_x;
    logic [7:0]                 vd_len;
    logic [PAGE_W-1:0]          ivo_page;
    logic [3:0]                 rf_valid, rf_ready;
    logic [3:0][X_W-1:0]        rf_x;
    logic [3:0][CM_LG-1:0]      rf_slot;
    logic                       in_idle, ans_idle, dir_idle;
    hbf_wr_in #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .X_W(X_W)) u_in (
        .clk, .rst_n, .up, .flush, .idle(in_idle),
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid, .w_ready, .w_data,
        .inv_valid, .inv_page, .inv_block, .pw_page(q_page), .pw_in,
        .cm_valid, .cm_port, .cm, .cm_take, .vd_valid, .vd_port, .vd_ref, .vd_x, .vd_len,
        .ivo_valid, .ivo_page, .ivo_done, .bt_valid, .bt_x, .bt_junk,
        .dm_we(unused_we), .dm_waddr(unused_a), .dm_wdata, .rf_valid, .rf_slot(rf_x), .rf_ready);
    always_comb for (int p = 0; p < 4; p++) rf_slot[p] = rf_x[p][CM_LG-1:0];

    // ------------------------------------------------------------ pages that wait
    logic                       fs_valid, low, al_valid, al_ready, al_ref, al_first, un_done;
    logic                       cl_we, cl_re, tm_we, tm_re;
    logic [UN_LG-1:0]           al_unit, un_unit, un_dunit;
    logic [UN_LG-1:0]           cl_waddr, cl_raddr, tm_waddr, tm_raddr;
    logic [CM_LG-1:0]           fs_slot, al_prev;
    logic [1:0]                 al_port;
    logic [ID_W-1:0]            al_id;
    code_t                      al_code, un_code;
    logic [(1<<UN_LG)-1:0]      rq;
    logic [CM_LG+63:0]          cl_wdata, cl_rdata;
    logic [31:0]                tm_wdata, tm_rdata;
    hbf_wr_dir `SIZE((.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .UN_LG(UN_LG), .CM_LG(CM_LG))) u_dir (
        .clk, .rst_n, .idle(dir_idle), .cfg_max_units, .cfg_t_collect, .cfg_severe, .stop, .flush,
        .cm_valid, .cm_port, .cm, .cm_take, .vd_valid, .vd_port, .vd_ref, .vd_x, .vd_len, .ivo_valid, .ivo_page, .ivo_done,
        .bt_valid, .bt_x, .bt_junk,
        .pw_valid(q_valid), .pw_page(q_page), .pw_tag(q_tag), .pw_in, .pw_hit(d_hit), .pw_part(d_part), .fq_valid, .fq_unit, .fq_tag, .fd_valid, .fd_unit,
        .fs_valid, .fs_slot, .low, .al_valid, .al_ready, .al_port, .al_id, .al_ref, .al_code, .al_unit, .al_first, .al_prev,
        .rq, .un_unit, .un_code, .un_done, .un_dunit,
        .wb_valid, .wb_ready, .wb_op, .wb_block, .wb_page, .wa_valid, .wa_status, .wa_info, .wa_phys, .wa_erase, .wa_next,
        .ib_valid, .ib_ready, .ib_block,
        .pl_room, .go_valid, .go_unit, .go_page, .go_phys, .go_erase, .rel_valid, .rel_plane, .rp_valid, .rp_unit, .rp_kind,
        .cl_we, .cl_waddr, .cl_wdata, .cl_re, .cl_raddr, .cl_rdata, .tm_we, .tm_waddr, .tm_wdata, .tm_re, .tm_raddr, .tm_rdata,
        .ar_we(unused_ar), .ar_waddr(unused_waddr), .ar_wmask, .ar_wdata(unused_wdata), .st_units);
    ram_1r1w #(.AW(UN_LG), .DW(CM_LG+64)) u_claim (.clk, .we(cl_we), .waddr(cl_waddr), .wdata(cl_wdata),
                                                   .re(cl_re), .raddr(cl_raddr), .rdata(cl_rdata));
    ram_1r1w #(.AW(UN_LG), .DW(32)) u_time (.clk, .we(tm_we), .waddr(tm_waddr), .wdata(tm_wdata),
                                            .re(tm_re), .raddr(tm_raddr), .rdata(tm_rdata));

    // ------------------------------------------------------------ answers
    logic                       who_we, who_re, st_we, st_re, un_we, un_re, idn_we, idn_re, la_we, la_re, uf_we, uf_re, fr_we, fr_re;
    logic [CM_LG-1:0]           who_waddr, who_raddr, st_waddr, st_raddr, un_waddr, un_raddr, un_wdata, un_rdata;
    logic [CM_LG-1:0]           idn_waddr, idn_raddr, idn_wdata, idn_rdata, uf_wdata, uf_rdata, fr_waddr, fr_raddr, fr_wdata, fr_rdata;
    logic [ID_W+1:0]            who_wdata, who_rdata;
    logic [8:0]                 st_wdata, st_rdata;
    logic [OID_W+1:0]           la_waddr, la_raddr;
    logic [CM_LG:0]             la_wdata, la_rdata;
    logic [UN_LG-1:0]           uf_waddr, uf_raddr;
    hbf_wr_ans #(.CM_LG(CM_LG), .UN_LG(UN_LG), .OID_W(OID_W), .KEEP(CM_LG > 6 ? 32 : 8)) u_ans (
        .clk, .rst_n, .up, .idle(ans_idle),
        .fs_valid, .fs_slot, .low, .al_valid, .al_ready, .al_port, .al_id, .al_ref, .al_code, .al_unit, .al_first, .al_prev,
        .rf_valid, .rf_slot, .rf_ready, .rq, .un_unit, .un_code, .un_done, .un_dunit,
        .b_valid, .b_ready, .b_id, .b_resp, .b_user,
        .who_we, .who_waddr, .who_wdata, .who_re, .who_raddr, .who_rdata, .st_we, .st_waddr, .st_wdata, .st_re, .st_raddr, .st_rdata,
        .un_we, .un_waddr, .un_wdata, .un_re, .un_raddr, .un_rdata, .idn_we, .idn_waddr, .idn_wdata, .idn_re, .idn_raddr, .idn_rdata,
        .la_we, .la_waddr, .la_wdata, .la_re, .la_raddr, .la_rdata, .uf_we, .uf_waddr, .uf_wdata, .uf_re, .uf_raddr, .uf_rdata,
        .fr_we, .fr_waddr, .fr_wdata, .fr_re, .fr_raddr, .fr_rdata);
    ram_1r1w #(.AW(CM_LG), .DW(ID_W+2)) u_who (.clk, .we(who_we), .waddr(who_waddr), .wdata(who_wdata),
                                               .re(who_re), .raddr(who_raddr), .rdata(who_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(9)) u_st (.clk, .we(st_we), .waddr(st_waddr), .wdata(st_wdata), .re(st_re), .raddr(st_raddr), .rdata(st_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(CM_LG)) u_un (.clk, .we(un_we), .waddr(un_waddr), .wdata(un_wdata),
                                             .re(un_re), .raddr(un_raddr), .rdata(un_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(CM_LG)) u_idn (.clk, .we(idn_we), .waddr(idn_waddr), .wdata(idn_wdata),
                                              .re(idn_re), .raddr(idn_raddr), .rdata(idn_rdata));
    ram_1r1w #(.AW(CM_LG), .DW(CM_LG)) u_free (.clk, .we(fr_we), .waddr(fr_waddr), .wdata(fr_wdata),
                                               .re(fr_re), .raddr(fr_raddr), .rdata(fr_rdata));
    ram_1r1w #(.AW(UN_LG), .DW(CM_LG)) u_first (.clk, .we(uf_we), .waddr(uf_waddr), .wdata(uf_wdata),
                                                .re(uf_re), .raddr(uf_raddr), .rdata(uf_rdata));
    // last command of every class of IDs, one bank per port
    logic [3:0][CM_LG:0]        la_q;
    logic [1:0]                 la_b;
    for (genvar p = 0; p < 4; p++) begin : last
        ram_1r1w #(.AW(OID_W), .DW(CM_LG+1)) u_la (
            .clk, .we(la_we && la_waddr[OID_W+1:OID_W] == 2'(p)), .waddr(la_waddr[OID_W-1:0]), .wdata(la_wdata),
            .re(la_re && la_raddr[OID_W+1:OID_W] == 2'(p)), .raddr(la_raddr[OID_W-1:0]), .rdata(la_q[p]));
    end
    always_ff @(posedge clk) if (la_re) la_b <= la_raddr[OID_W+1:OID_W];
    assign la_rdata = la_q[la_b];

    // While anything is on its way to hbf_wr_dat or back, hbf_wr_dir still has the page, or hbf_wr_dat is not idle.
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) wr_idle <= 1'b0;
        else        wr_idle <= in_idle && ans_idle && dir_idle && dat_idle && aw_valid == '0;
endmodule
`default_nettype wire
