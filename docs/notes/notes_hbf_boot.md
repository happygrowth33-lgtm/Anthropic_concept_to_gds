> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Start-up, saved tables and heat of a channel: `hbf_boot` (+ `hbf_boot_*`), `hbf_therm`, core-die model `tb/hbf_boot/nand_full.sv` (owner boot) - WORK IN PROGRESS

## Interface: what differs from hbf_die.md 3.6 / 2.5 / 2.6 (port lists: headers of the RTL)
1. **New 25 Dec 04:40 (errata 12), ports of hbf_boot for top:** inputs `tab_dirty` (from hbf_blk), `bi_ready[2]` (from hbf_cmd), `lp_gnt`; outputs `lp_req`, `lp_plane[PL_LG]` (hbf_wr_core, as decided on 04:10). New parameter `AGE_LG`.
   I save a whole copy of the tables instead of a page with two bitmaps: same hooks, nothing to merge at the next start, wear counts are in it, and the copy is renewed before it is a day old. One plane at a time, about 3 ms of erase + 25 pages.
   Two copies after every start and after every `tab_dirty`, one every 2**44 cycles (4.9 h at 1 GHz).
   **wr:** `lp_plane` is steady while `lp_req` = 1. `lp_req` falls about 2 cycles after the end of the operation and rises again at the earliest 16 cycles after `lp_gnt` was seen low. If no `lp_gnt` comes within 16 ms `lp_req` falls without it (no block is blamed, next try on another plane).
2. Ports beyond the plan: `quiet` (top: AND of the idle outputs of read path, `wr_idle`, hbf_blk, hbf_cmd and "no job"), `cfg_max_lvl`, `st_start`, `st_copy`, `be_*` (events EV_TABLE, codes in the header; 7 is new: "power was lost without a stop, contents given up").
3. `walk` comes at the end of every start, also a warm one. From `shst` != 0 until the next `run` nobody may change the tables.
4. **To blk (your point 4):** repaired: when the contents are good hbf_boot writes nothing into the tables any more (warm start, start after a stop); it only checks that the RAM has not lost its contents: more than 2 impossible entries in a plane (block that does not exist and is not 127,
   the same block twice, PB_TABLE where it does not belong or missing where it does). Repairs of a cut operation are left to your `walk`. `failed` entries may point to bad blocks.
5. Every plane has a table block (number 2**LB_W + SPARES), copies lie on planes 0 to 7 only.
6. **Changed 25 Dec 04:50:** a start that finds the copy of an orderly stop (also `stop_req` falling again) first writes a new copy and then erases the block with the old one, about 8 ms at full size; all other starts write nothing before `run`.
   (A page whose program was cut by a loss of power may read as erased, so nothing is ever programmed twice.) `tables_ok` rises before that, as soon as the tables in the RAM are right.
7. `fatal`: core dies do not answer, or (very rare) an old "stopped" copy cannot be made invalid and no new one can be written.
8. A reset always starts the channel, also after `shst` = 2: before the power may go, the host has to stop it again.
9. hbf_therm: `thr_max_prog` = `cfg_max_prog` in the normal state, smaller in light throttling. CES as errata R4 (cleared in the first cycle after the reset, only if `cold`).

## Core-die model `tb/hbf_boot/nand_full.sv`: ready for everybody
Same pins as `tb/hbf/nand_model.sv` plus `nr_ready`; every new input may be tied to 0. See its header for loss of power (rst_n), factory marks, back door `bk_*`, dead blocks, lost pages.
**New 25 Dec 04:50:** parameter `SCR` = 1: the known pattern and `+mem=` lie in the array as `hbf_scr` + encoder would have written them, so the host reads the pattern through descrambler and decoder. A RESET during the power-up time does not make that time shorter.
