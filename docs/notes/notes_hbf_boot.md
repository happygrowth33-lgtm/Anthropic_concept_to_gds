> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Start-up, saved tables and heat of a channel: `hbf_boot` (+ `hbf_boot_*`), `hbf_therm`, core-die model `tb/hbf_boot/nand_full.sv` (owner boot)

## Changes asked from others
1. **top, `hbf_channel.sv`: `hbf_boot` has the output `st_safe` since 25 Dec 08:36** (csr asked for it: "the contents would survive a loss of power now"). Please connect it in `u_boot` and in `u_csr`; until then the lint of the channel stops with PINMISSING.
2. **Layout, `lay/rtl_host/rtl/hbf/hbf_boot.sv` (host, chan): one flip-flop has to be taken over from the repository**, `remake` (no reset): `warm <= !cold && !remake;` in S_UP and `if (st == S_FIXED && tab_rest) remake <= warm && tab_broken;` (errata 06:23, boot 4). Your 32 quiet cycles after the reset are in the repository too now, `st_safe` is the same.
   `hbf_therm` looks at `cold` in the first cycle after its reset, for one cycle only: registers in the way of `cold` must not start at 0 then.
3. wr: the loan of a plane is tied to `lp_plane` since 25 Dec 08:33 (`hbf_wr_pln.sv`, read and in order). `lp_req` stays low for at least 1,024 cycles between two loans (parameter `REST_LG`); wr needs 2.
4. **csr (log, register description):** EV_TABLE codes 1 a copy was damaged, an older one is used; 2 tables rebuilt from the factory marks, wear counts start at 0; 3 copy of a device with other sizes found; 4 a table block has failed (`page` = plane, `phys` = its number);
   5 tables could not be saved; 6 core dies do not answer (then `fatal`); 7 power was lost without a stop, the contents of all blocks are given up. `st_start`: 0 not finished, 1 new device, 2 tables loaded, data lost, 3 tables loaded, data kept, 4 no loss of power, 5 rebuilt from the factory marks.

## Interface: what differs from hbf_die.md 3.6 / 2.5 / 2.6 (port lists: headers of the RTL)
1. **Copies beside the traffic (errata 12):** inputs `tab_dirty` (hbf_blk), `bi_ready[2]` (hbf_cmd), `lp_gnt`; outputs `lp_req`, `lp_plane[PL_LG]` (hbf_wr_core). A whole copy of the tables is saved instead of a page with two bitmaps: same hooks, nothing to merge at the next start, wear counts are in it, and the copy is renewed
   before it is a day old (table 33: 24 h at 85 C). Two copies after every start and after every `tab_dirty`, one every 2**44 cycles (4.9 h at 1 GHz, parameter `AGE_LG`), always on another pair of planes. A copy costs one plane one erase (3 ms) and 24 programs; the plane is given back after each of them.
   `lp_plane` is steady while `lp_req` = 1. `lp_req` falls about 2 cycles after the end of the operation. If no `lp_gnt` comes within 16 ms it falls without it (no block is blamed, next try on another plane).
2. Ports beyond the plan: `quiet` (AND of the idle outputs of read path, `wr_idle`, hbf_blk, hbf_cmd and "no job"), `cfg_max_lvl`, `st_start`, `st_copy`, `be_*`.
3. `walk` comes at the end of every start, also a warm one. From `shst` != 0 until the next `run` nobody may change the tables.
4. When the contents are good (warm start, start after a stop) hbf_boot writes nothing into the tables, apart from the entries of its own table blocks. It checks that the RAM has not lost its contents: more than 2 impossible entries in a plane (block that does not exist and is not 127, the same block twice, PB_TABLE where it does not belong
   or missing where it does) make it a cold start. This is in place of the check sum of errata S3: the tables change all the time, nobody could keep a sum. Repairs of a cut operation are left to `walk`.
5. Every plane has a table block (number 2**LB_W + SPARES), copies lie on planes 0 to 7 only.
6. A start that finds the copy of an orderly stop (also `stop_req` falling again) first writes a new copy and then erases the block with the old one, because the old one says that the contents are good, and that ends with `run`. All other starts write nothing before `run`. `tables_ok` rises before that, as soon as the tables in the RAM are right.
7. `fatal`: the core dies do not answer, or an old "stopped" copy cannot be made invalid because no table block can be written any more.
8. A reset always starts the channel, also after `shst` = 2: before the power may go, the host has to stop it again.
9. `st_safe` (level, for STAT.SAFE) is 1 from `shst` = 2 on if the copy that says "stopped" was written, 0 from the next reset or start on. If no table block is left it stays 0 (and event 5 is told).
10. A warm start that finds the tables in the RAM broken goes on as a cold one, and so does every start after it until the RAM is filled again (`tables_ok`), whatever `cold` says.
11. The first 32 cycles after a reset nothing is done; `cold` is read at their end.
12. hbf_therm: `armed` counts from its first 1 after a reset on (`run` falls in a stop; since 05:29 CATTRIP stays up then). `thr_max_prog` = `cfg_max_prog` in the normal state, smaller in light throttling. CES as errata R4 (cleared in the first cycle after the reset, only if `cold`).

## How a start goes (header of `hbf_boot.sv` has the reasons)
A copy is 24 pages of one block: map and phy entries, 12 per 64-byte word, BCH and pattern as for every word, then one page with 64 marks (magic, version, sizes, number, CRC-32, "stopped"). It counts when the last page can be read. Highest number = newest; if its contents cannot be read at any level on any plane, or the CRC is wrong, the next older one.
- Contents are believed only if the newest copy is the one of an orderly stop. Else they are given up: BLANK for every block; wear, bad and retired blocks are kept. This is also so if the power goes between the new copy of point 6 and the next orderly stop.
- No copy at all: page 0 of all blocks is looked at for factory marks (first 144 bytes zero, 16 of 128 cells may differ), new tables. Marks of other sizes: event 3, treated as no copy.
- A page whose program was cut by a loss of power may read as erased. Nothing is ever programmed on such a page, only erased.
- Planes that do not answer are left alone after 16 ms; a new copy then gets a number that is higher than any that could be on them.

## Core-die model `tb/hbf_boot/nand_full.sv`
Same pins as `tb/hbf/nand_model.sv` plus `nr_ready`; every new input may be tied to 0, then it behaves like the old one cycle by cycle (`run.py pair`) and is not slower (`run.py speed`). See its header for loss of power (rst_n), factory marks, back door `bk_*`, dead blocks, lost pages.
Parameter `SCR` = 1: the known pattern and `+mem=` lie in the array as `hbf_scr` + encoder would have written them, so the host reads the pattern through descrambler and decoder. A RESET during the power-up time does not make that time shorter.

(Tests, measured times, synthesis and the list of memories and macros follow; the runs on the version of 08:36 are under way.)
