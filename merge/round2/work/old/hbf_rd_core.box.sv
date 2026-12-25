// hbf_rd_core: read path of the HBF base die for one host channel of 32 GiB.
//
//   4 x AXI read ports                                              2 x core-die channel
//   hbf_rd_port 0..3 -- questions --> hbf_rd_dir 0..3 --> hbf_rd_sense --> SENSE commands
//        |   ^            (hbf_rd_xbar)   |      ^               (throttling, look-ups, counters)
//        |   |                            v      |
//        |   +---- page buffers 0..3 <-- hbf_rd_fill 0..1 <-- 2 decoders each <-- 128 bytes per ns
//        +-------- beats, 64 bytes per ns and port
//
// Planes fall into four groups by plane[1:0]; group g has its own directory and its own
// page buffers and sits on core-die channel g[0]. Pages that are interleaved over the four
// ports in steps of 4 KiB keep port and group together, so nothing is shared on that path.
//
// This is the wrapper with the memories; the units inside are what gets hardened:
//   8 x (planes * 16) x 514   page buffers, two pages per plane, even and odd beats apart
//   4 x (planes * 32) x 27    commands that wait for a page
//   8 x 512 x 32              which AXI IDs are in use, written with bit enables
//
// What the core dies must keep to: np_idle of a plane is low for at least one cycle after a
// SENSE was taken, np_data for at least one cycle between two pages. Registers on the way do no harm.
//
// What the write path must keep to: to use a plane raise wr_busy, wait 8 cycles (4 without the
// registers of the layout), then until rd_lat of the plane is low. From then on reads start no sense there and leave the latches
// alone, until wr_busy falls again. Whoever needs older reads to finish first waits for
// rd_pend before that. inv_* takes a page out of the cache, or with inv_block every page of its block: it
// has to come after the last moment at which the old contents could still be sensed. Reads under way keep
// the old data.
// For a page with pw_hit = 1 nothing is sensed, all its beats get 0xA. With pw_part = 1 as well, 32 pairs of
// beats have to follow on fw_* for the page buffer pw_tag; only those without fw_there get 0xA (5.4.3).
// lk_*, pw_hit and pw_part answer LK_LAT cycles after lk_valid at the pins. ue_retire is looked at only with UE_RET = 1:
// since hbf_blk never gives a block up for a read (07:15), the layout leaves it out (no 0x8 for reads).
// bq_sel / bq_data: hbf_boot reads the last beat of a core-die channel, 72 bits at a time, two cycles after bq_sel;
// while bq_own = 1 the core dies belong to hbf_boot and nothing that arrives counts here.
//
// Layout (floor plan of the core, from the top): small memories, 4 ports, crossbar and look-ups, 4 directories,
// the field of 32 page-buffer memories (groups 0, 1 above its middle, 2, 3 below), fills and senses, 4 decoders,
// the registers of nq_data. The parameters below put registers on every way that crosses the field (1.3 mm).
`default_nettype none
// In the layout ports, directories and decoders are macros of one size (PL_LG 7, XD 3; PL_LG 7, NP_Q 0, LAT_Q 0; TAG_W 7,
// as the defaults of this module want them) and know no parameters.
`ifdef SYNTHESIS
`define RD_MACRO(p)
`else
`define RD_MACRO(p) #p
`endif
module hbf_rd_core
    import hbf_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes that sense independently, 4..8
    parameter int BLK_LG = 10,                  // pages of a plane that are erased together, 4 MiB
    parameter int LST_LG = PL_LG - 1,           // 2**LST_LG lists of 64 waiting commands per port
    parameter bit SCR    = 1,                   // the data in the array are scrambled with hbf_scr
    // registers of the layout; in brackets the timing of the first version (the tests take both)
    parameter int XD     = 3,                   // (0) cycles more for a beat on its way through the field
    parameter int XQ_LO  = 1,                   // (0) of these behind the memories of groups 2 and 3
    parameter int CH_D   = 1,                   // (0) registers between the directories at the top and fills, senses at the bottom
    parameter bit W_UP   = 1,                   // (0) a register from a fill to the page buffers of groups 0 and 1
    parameter bit PIN_R  = 1,                   // (0) a register at the pins of the flat logic (not lk_*, pw_*, fw_*, nc_*, nd_*, nq_*)
    parameter int RST_D  = 4,                   // (0) cycles from the release of rst_n to that of every unit, the same everywhere
    parameter int LK_LAT = 4,                   // (1) cycles from lk_valid at the pins to lk_*, pw_hit, pw_part at the pins
    parameter bit UE_RET = 0                    // (1) look at ue_retire, one cycle after ue_valid at the pins (needs CH_D = PIN_R = 0)
) (
    input  wire                             clk,
    input  wire                             rst_n,

    // settings, steady while commands are under way
    input  wire                             cfg_retry_host, // a failed read is repeated by 1: the host, 0: the base die
    input  wire  [2:0]                      cfg_max_lvl,    // last read-retry stage
    input  wire  [2:0]                      cfg_cecc_thr,   // corrected cells in 64 bytes that mean "refresh", 7: never
    input  wire  [15:0]                     cfg_batch_wait, // cycles a read without batch hint may wait for others
    input  wire  [15:0]                     cfg_thr_gap,    // light throttling: cycles between two senses
    input  wire                             thr_severe,     // severe throttling
    output logic                            idle,

    // host, four AXI read ports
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

    // read counters and retired blocks: question, answer LK_LAT cycles later
    output logic                            lk_valid,
    output logic [PAGE_W-BLK_LG-1:0]        lk_block,       // {row / block size, plane}
    input  wire                             lk_retired,
    input  wire                             lk_over,        // read more often than the threshold: 0x5 with good data
    input  wire                             lk_blank,       // nothing in it: 0x7 without a sense
    // uncorrectable at the last stage: is the block given up? answer one cycle later
    output logic [1:0]                      ue_valid,
    output logic [1:0][PAGE_W-1:0]          ue_page,
    input  wire  [1:0]                      ue_retire,
    // every page that arrived, for the logs
    output logic [1:0]                      pe_valid,
    output logic [1:0][PAGE_W-1:0]          pe_page,
    output logic [1:0][2:0]                 pe_lvl,
    output logic [1:0][2:0]                 pe_ncorr,
    output logic [1:0]                      pe_uecc,
    output logic [1:0]                      pe_erased,
    // write path
    output logic [PAGE_W-1:0]               pw_page,        // asked together with lk_block
    output logic [PL_LG:0]                  pw_tag,         // the page buffer that waits for it
    input  wire                             pw_hit,         // one cycle later: a write to it is not finished,
    input  wire                             pw_part,        // and the pieces that are there come on fw_*
    input  wire                             fw_valid,       // stays until fw_ready
    output logic                            fw_ready,
    input  wire  [PL_LG:0]                  fw_tag,
    input  wire  [4:0]                      fw_pair,
    input  wire  [1:0]                      fw_there,       // even beat, odd beat
    input  wire  [1:0][511:0]               fw_data,        // not scrambled
    input  wire                             inv_valid,      // forget the copy of inv_page,
    input  wire  [PAGE_W-1:0]               inv_page,
    input  wire                             inv_block,      // or of every page of its block
    input  wire  [(1<<PL_LG)-1:0]           wr_busy,
    output logic [(1<<PL_LG)-1:0]           rd_pend,
    output logic [(1<<PL_LG)-1:0]           rd_lat,

    // core dies, two channels, plane p on channel p[0]
    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][PAGE_W-PL_LG-1:0]    nc_row,
    output logic [1:0][2:0]                 nc_lvl,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    output logic [1:0]                      nd_valid,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    output logic [1:0]                      nd_free,
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][2*CW_W-1:0]          nq_data,
    // hbf_boot: the core dies are its own; it reads the last beat of a channel through here
    input  wire                             bq_own,
    input  wire  [4:0]                      bq_sel,         // {channel, piece of 72 bits}
    output logic [71:0]                     bq_data
);
endmodule
`default_nettype wire
