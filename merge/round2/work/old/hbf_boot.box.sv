// hbf_boot: start of one HBF channel after power-up or a reset, orderly stop, and the copies of the block
// tables in the NAND (7.3, 7.4, BUCSTS in 5.9.2.4). hbf_boot_pkg says what a copy looks like.
//
//   reset -> RESET of the core dies -> which copies are there?
//     cold   newest copy that is whole, else (new device, or none can be read) factory marks and new tables
//     warm   the tables in the RAM are good; if they are not after all, as cold. From then on every start is cold until
//            the RAM is filled again: a reset in between would find older tables that look good. The same until the
//            channel has run if the contents had to be given up while a plane with table blocks did not answer: at the
//            next start it may answer and have the copy of the stop
//   -> tables checked, consistent -> [new copy, or two] -> [old copies of a stop erased] -> walk -> run
//   stop_req -> all is quiet -> copy, "stopped" -> shst = 2 -> stop_req falls -> new copy -> as above -> run
//   run -> copies beside the traffic: two after a start, two when a block has become bad or retired, one when the
//   newest copy is old
//
// Which copy counts, and are the contents of the blocks still good?
// - A copy counts if its page D can be read. The highest number is the newest. If its contents cannot be read or the
//   check sum is wrong, one of the same number on another pair is taken, then the next older one.
// - Contents are good if the newest copy is the one of an orderly stop. If not they are given up: writes may have moved
//   blocks. Wear, bad and retired blocks count in any case.
// - Before run comes there is no copy of a stop any more that could be believed later. A copy without `stopped` is
//   written first, on another pair of planes, then the block with the old one is erased; also every block whose page D
//   holds something that cannot be read. Nothing is ever programmed on top of a page whose program may have been cut.
// - If a plane with table blocks does not answer, a new copy has to be there before run as well, with a number far above
//   any that could be on that plane, should it come back.
// - Every save goes to another pair of planes, so the newest whole copy survives a loss of power during a save. If a
//   single pair is left its planes take turns, if a single plane is left the copy is overwritten.
// - A block that cannot be erased may keep the copy of a stop, a plane that does not answer as well. From the next run on
//   that copy lies, so there is always a newer one: with a single plane left nothing is saved any more then, the last copy
//   stays. And before run there are two newer ones on two pairs, if there is a second pair: the next plane that does not
//   answer may be the one that has the first.
// - A copy of a stop whose last page has failed may be readable all the same. Before run it is outnumbered like one that is
//   whole. Everything that one stop tries has the same number: until the next run all of it is true.
// - The same if a damaged copy had to be left aside while there is one of a stop. The damaged one is not overwritten before
//   the new one is there: nothing else may outnumber the copy of the stop.
// - Which table blocks have failed, and how often the others have been erased, is known until the power goes: these
//   registers, as the RAM, are not touched by a reset, which begins in step with clk (hbf_sync_rst). If all have failed
//   a reset tries them once more: perhaps only the supply for erase and program was missing.
//
// What the others have to keep to:
// - own = 1: hbf_cmd takes commands from here only. It is 1 from the reset on, falls with run, and rises again in a stop
//   once everything has been quiet for a while. While own = 0 tb_* only reads, and commands (ERASE, PROG) go to a plane
//   that hbf_wr_core has lent (lp_*).
// - stop_req is a level: BUCC.EN went from 1 to 0, or the shutdown of 9.2; it falls when EN is set again.
//   After a reset with EN = 0 it is 0. A reset always starts the channel, also one that was stopped.
// - quiet: no AXI command, no program, no erase and no job is under way, and the read buffers may be emptied.
// - From shst != 0 until the next run nobody changes an entry of the tables, or the saved copy of an orderly stop
//   would no longer fit to them.
// - walk is raised at the end of every start, cold or not, when all entries are in their place, and stays up until
//   walk_done. hbf_blk repairs then what a reset has cut short, counts free blocks and fills its st_*.
// - block 2**LB_W + SPARES of every plane belongs to hbf_boot, state PB_TABLE (or PB_BAD). Copies lie on the first
//   2**TP_LG planes: on both planes 2j, 2j+1, or if the channel was running on one of them.
`default_nettype none
module hbf_boot
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, 4..8
    parameter int BLK_LG = 10,                  // 2**BLK_LG pages of a block, 3..10; a copy of the tables fits in one
    parameter int LB_W   = 6,                   // 2**LB_W blocks of a plane that the host sees
    parameter int SPARES = 4,                   // blocks behind them; the next one holds tables
    parameter int TP_LG  = 3,                   // 2**TP_LG planes hold copies of the tables, 2..3
    parameter int LIMIT  = 16_000_000,          // cycles that a core die may take for an answer
    parameter int AGE_LG = 44,                  // a copy is renewed after 2**AGE_LG cycles, 4.9 h at 1 GHz, 19.5 h at 250 MHz: at 85 C data
                                                // are promised for a day
    parameter int CALM   = 32,                  // cycles without any activity before a stop goes on
    parameter int REST_LG = 10                  // 2**REST_LG cycles between two loans of a plane
) (
    input  wire                             clk,
    input  wire                             rst_n,

    input  wire                             cold,       // steady after reset: the tables in hbf_blk are not valid
    output logic                            tables_ok,  // they are now; to hbf_aon, which keeps it (cold = !kept value)
    input  wire                             stop_req,   // level: orderly stop wanted
    input  wire                             quiet,      // level: nothing under way in the channel
    output logic                            own,        // tables and core dies belong to hbf_boot
    output logic                            run,        // flash commands are welcome (BUCSTS.RDY)
    output logic [1:0]                      shst,       // BUCSTS.SHST: 0 none, 1 stopping, 2 stopped
    output logic                            fatal,      // BUCSTS.BUCFS: run never comes. The core dies do not answer, or
                                                        // no copy of the tables can be written
    input  wire                             tab_dirty,  // pulse: a block has become bad or retired. Saved at once
    output logic [2:0]                      st_start,   // how this start went: 0 not finished, 1 new device, 2 tables loaded,
                                                        // data lost, 3 tables loaded, data kept, 4 no loss of power,
                                                        // 5 no copy was readable: rebuilt from the factory marks. What
                                                        // has gone bad since and all wear counts are forgotten
    output logic [31:0]                     st_copy,    // number of the newest copy of the tables
    output logic                            st_safe,    // level: stopped, and the copy that says so is written. The contents
                                                        // of the blocks would survive a loss of power now
    input  wire  [2:0]                      cfg_max_lvl,// last read-retry stage

    // tables in hbf_blk: sel 0 map_t, 1 phy_t (right-aligned); addr = {block, plane}; answers in order
    output logic                            tb_valid,
    input  wire                             tb_ready,
    output logic                            tb_we,
    output logic                            tb_sel,
    output logic [LB_W+PL_LG:0]             tb_addr,
    output logic [39:0]                     tb_wdata,
    input  wire                             tb_rvalid,
    input  wire  [39:0]                     tb_rdata,
    output logic                            walk,       // level until walk_done
    input  wire                             walk_done,

    // core dies, by way of hbf_boot_dat and hbf_cmd. Any number of registers in these wires, all of one direction the same
    output logic [99:0]                     bl_o,       // bl_dn_t, the rest is 0
    input  wire  [89:0]                     bl_i,       // bl_up_t
    // hbf_wr_core lends a plane while the channel runs. lp_plane is steady while lp_req is high; the plane is ours from
    // lp_gnt until lp_req falls. lp_req may fall without an answer. It rises again 2**REST_LG cycles later or more, and
    // not before lp_gnt has been low for 16 cycles; often for another plane
    output logic                            lp_req,
    output logic [PL_LG-1:0]                lp_plane,
    input  wire                             lp_gnt,

    // events for hbf_log, kind EV_TABLE; code: 1 a copy was damaged, an older one is used, 2 tables rebuilt
    // from the factory marks: wear counts start at 0, blocks that have gone bad since are forgotten, 3 copy of a
    // device with other sizes found, 4 a table block has failed (page = plane), 5 tables could not be saved, 6 core
    // dies do not answer, 7 power was lost without a stop, the contents of all blocks are given up
    output logic                            be_valid,
    input  wire                             be_ready,
    output event_t                          be_event
);
endmodule
`default_nettype wire
