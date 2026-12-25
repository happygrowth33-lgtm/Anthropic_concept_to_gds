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
endmodule
`default_nettype wire
