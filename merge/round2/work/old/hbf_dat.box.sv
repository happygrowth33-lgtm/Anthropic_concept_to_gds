// hbf_dat: all of a channel that stands at the core dies beside hbf_rd_core, in one core of the layout, 210 x 804 um:
// hbf_wr_dat (data memory of the write path, planes, encoders), hbf_cmd (the only one that talks to the core dies) and
// hbf_boot_dat (the wide end of the narrow link of hbf_boot).
//
// The memories fill the upper 690 um, the logic stands below them. What comes in or leaves at the upper edge therefore goes
// through one register there; pairs of valid and ready through hbf_way_vr. Every output of the lower edge comes out of a
// register but np_idle_o (one gate behind it), every input goes into one but rc_*; nc_ready only decides about the last stage
// of the commands.
//   mp_*, mr_phys   the question goes to hbf_blk one cycle after hbf_cmd has it, the answer to hbf_cmd two cycles after it is
//                   here: MR_WAY = cycles from mp_valid to mr_phys at the pins of this module
//   np_*            one register, as if hbf_pins had one stage more on the way back
//   nc_*            one stage behind hbf_cmd, as if hbf_pins had one stage more for the commands (data may overtake them)
// The registers of the die below the strip get their clock from here: ck_th only passes, pins_rst_n rises with it.
`default_nettype none
module hbf_dat
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6,
    parameter int MR_WAY = 2,
    parameter int WB_WAIT = 13                  // rd_lat answers to wr_busy after so many cycles at most, 13 is the last value for 4 bits per plane
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             ck_th_i,
    output logic [1:0]                      ck_th_o,
    output logic [1:0]                      pins_rst_n,
    input  wire  [7:0]                      cfg_max_prog,
    input  wire  [7:0]                      cfg_max_erase,

    // hbf_wr_ctl, by way of hbf_wr_way
    input  wire  [3:0]                      cd_v,
    input  wire  [511:0]                    cd_data,
    input  wire  [UN_LG+7:0]                cd_bt,
    input  wire  [UN_LG+PL_LG:0]            cd_fq,
    input  wire  [PB_W+UN_LG+LB_W+BLK_LG+PL_LG:0] cd_go,
    input  wire  [PL_LG-1:0]                cd_rel,
    output logic [3:0]                      dc_v,
    output logic [UN_LG-1:0]                dc_fd,
    output logic [UN_LG+1:0]                dc_rp,

    // hbf_rd_core
    output logic                            fw_valid,
    input  wire                             fw_ready,
    output logic [PL_LG:0]                  fw_tag,
    output logic [4:0]                      fw_pair,
    output logic [1:0]                      fw_there,
    output logic [1:0][511:0]               fw_data,
    output logic [(1<<PL_LG)-1:0]           wr_busy,
    input  wire  [(1<<PL_LG)-1:0]           rd_lat,
    input  wire  [(1<<PL_LG)-1:0]           rd_pend,
    input  wire  [1:0]                      rc_valid,
    output logic [1:0]                      rc_ready,
    input  wire  [1:0][2:0]                 rc_op,
    input  wire  [1:0][2:0]                 rc_lvl,
    input  wire  [1:0][PL_LG-1:0]           rc_plane,
    input  wire  [1:0][PAGE_W-PL_LG-1:0]    rc_row,
    input  wire  [1:0]                      rd_valid,
    input  wire  [1:0]                      rd_free,
    input  wire  [1:0][PL_LG-1:0]           rd_plane,
    input  wire  [1:0][4:0]                 rd_beat,
    output logic [(1<<PL_LG)-1:0]           np_idle_o,
    output logic                            bq_own,     // own, when it counts here: what the core dies send is not for the read path
    output logic [4:0]                      bq_sel,
    input  wire  [71:0]                     bq_data,

    // hbf_blk, hbf_boot, hbf_mgt
    input  wire                             er_valid,
    output logic                            er_ready,
    input  wire  [PL_LG-1:0]                er_plane,
    input  wire  [PB_W-1:0]                 er_phys,
    output logic                            ed_valid,
    output logic                            ed_fail,
    output logic [PL_LG-1:0]                ed_plane,
    output logic [1:0]                      mp_valid,
    output logic [1:0][LB_W+PL_LG-1:0]      mp_block,
    output logic [1:0][BLK_LG-1:0]          mp_page,
    input  wire  [1:0][PB_W-1:0]            mr_phys,
    output logic [1:0]                      ev_valid,
    input  wire  [1:0]                      ev_ready,
    output logic [1:0][LB_W+PL_LG-1:0]      ev_block,
    output logic [1:0][PB_W-1:0]            ev_phys,
    input  wire                             lp_req,
    input  wire  [PL_LG-1:0]                lp_plane,
    output logic                            lp_gnt,
    input  wire                             own,        // 1: the core dies belong to hbf_boot
    input  wire                             bl_v,       // narrow link of hbf_boot, see hbf_boot_pkg and hbf_boot_dat
    input  wire  bl_op_t                    bl_op,
    input  wire  [PC_W-1:0]                 bl_d,
    output logic                            bu_ack,
    output logic [1:0]                      bu_left,
    output logic                            bu_v,
    output logic [PC_W-1:0]                 bu_d,
    output logic [1:0]                      bu_idle,
    output logic [1:0]                      bu_data,
    output logic [1:0]                      bu_fail,
    output logic [1:0]                      bu_rdy,
    output logic                            bu_calm,
    output logic                            idle,       // of hbf_cmd
    output logic                            we_valid,
    input  wire                             we_ready,
    output event_t                          we_event,
    output logic [31:0]                     st_pages,
    output logic [31:0]                     st_erases,

    // core dies
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    input  wire  [1:0]                      nr_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][2:0]                 nc_lvl,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     nc_row,
    output logic [1:0]                      nd_valid,
    output logic [1:0]                      nd_free,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    input  wire  [1:0]                      nq_valid,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    output logic [1:0]                      ni_valid,
    output logic [1:0][PL_LG-1:0]           ni_plane,
    output logic [1:0][4:0]                 ni_beat,
    output logic [2*CW_W-1:0]               ni_data     // the same wires for both core-die channels
);
endmodule
`default_nettype wire
