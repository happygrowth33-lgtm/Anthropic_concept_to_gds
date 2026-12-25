> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Part `top`: one complete channel `hbf_channel`, read path, tests of the assembled channel (owner top) - 22:50

Files: `rtl/hbf/hbf_channel.sv`, `hbf_pins.sv`, `hbf_rd_*.sv` (since 04:55) with their tests `tb/hbf`; tests of the channel `tb/hbf_top`; results `results/hbf_top_*.json`, `results/hbf_read_*.json`. "Spec" = OCP HBF v0.7.0.
Files that belong to a channel: lists `PKG` and `PART` in `tb/hbf_top/run.py`. No part of the channel is a stand-in; the core dies are `tb/hbf_boot/nand_full.sv`, the always-on registers ten lines in `tb/hbf_top/tb_hbf_top.sv`.

All results below belong to one set of files, the frozen merged set from which the layouts are made; its mark is the field `rtl` of every row (digest over the circuits of the channel): **809346c3**. Before it the same list passed on the files before the merge (32 of 32, d115e35f)
and on the merged set with the older `hbf_boot` and `hbf_wr_ld` (33 of 33, a967be70, 19:45).

## 1. Interface changes, newest first
0. **Merged set (17:51):** `hbf_channel` has two more outputs `pins_clk[2]`, `pins_rst_n[2]` (clock and reset for the registers below the strip) and a parameter `UN_LG` (6: 2**UN_LG pages may wait in the write path); STAGES = 0 in the layout of the strip, there the band of the die holds the registers.
   No pin changed its meaning; commands to the core dies (`nc_*`) come one cycle later than before the merge (register `hbf_way_vr` in `hbf_dat`, 19:04). Inside, the write core is split into `hbf_wr_ctl` and `hbf_dat` (`hbf_wr_dat`, `hbf_cmd`, `hbf_boot_dat`), the registers stand in `hbf_mgt` (`hbf_csr`, `hbf_log`, `hbf_therm`), with `hbf_way*` registers on the long ways.
1. **`hbf_channel` has one more input: `first` (12:53, errata 12:47 and 13:42).** 1 from the time the supplies are in doubt until the channel has been out of its reset for 128 of its own cycles; it falls while the channel lives, and no later reset raises it. It goes to the pin
   `cold` of `hbf_csr`, `hbf_log` and `hbf_therm` (LOCKOUT, CES, logs and counters outlive every reset but the first); `hbf_boot` alone keeps `cold` ("the tables are not valid"). Made in `hbf_base_die_ch`. Changed with it: `tb_hbf_top.sv`, `tb/hbf_die/channel_light.sv`, `tb/hbf_client/hbf_side.sv`.
2. **Read core (11:50, outside review 2.1 and 2.7), no port changed.** It takes commands also in severe heat and refuses them with 0x9; the door of the channel is that of `hbf_route` alone (two doors one behind the other were a dead-lock). An address that is not on 64 bytes gets 0x3, for writes too (wr, 12:00).
3. **`hbf_rd_core` judges a page as a whole (09:31, errata 08:38), no port changed.** With RETRY_HOST = 1 a page is shown when all of it is there; one word that cannot be corrected below the last level gives 0x6 with the next level at every beat. Changed: `hbf_rd_{dir,plane,port,fill}`.
   At the last level every beat has its own status. **For hosts: one beat with 0x4 means the whole page has to be thrown away.** Price: the first data come 31 cycles later than before in this mode, no rate.
4. `st_safe` of `hbf_boot` goes to `hbf_csr` (09:47): STAT bit 13 SAFE = stopped and the copy of the tables written, the power may go.
5. Port list of `hbf_channel` as published 04:10: names of the plan (3.1, 3.4 to 3.7), `quiet` left out, plus `flush` in, `flushing` out (errata 13: the die closes the link side, holds `flush` for a cycle or longer, waits until `flushing` is low), `lk_stat[8][32]` in
   (counters of the link for ADMIN 0x09 and log page 2). Parameters PL_LG 7, BLK_LG 10, LB_W 6, SPARES 4, STAGES 4 (registers each way to the core dies). The block of the tables is number 2**LB_W + SPARES of its plane.
6. `hbf_rd_core` against the first version (23:00): in `lk_blank pw_part inv_block fw_valid fw_tag fw_pair fw_there fw_data`, out `pw_tag fw_ready`, `ue_page[2][23]` in place of `ue_block`; `ue_retire` is tied to 0 (a read never gives a block up);
   parameter SCR (1; 0 = array data not scrambled, only for the old model `tb/hbf/nand_model.sv`). Inside the channel: `rd_hold rd_none rd_idle` (zone exchange waits for older reads), `rd_pend` (write path), `ad_stop` = `stop_req`, `tab_dirty` -> hbf_boot.
7. `np_idle` of everybody is `np_idle_o` of `hbf_cmd`, never the pins. `quiet` = a register behind the AND of `fl_idle`, `rd_idle`, `wr_idle` and the `idle` of hbf_blk and hbf_cmd. `armed` of hbf_therm = `run` or `fatal`.

## 2. What a host has to know (die, client, documents)
- **Reads for the full rate:** 4 KiB bursts. The link hands on 64 reads per port (BUCCAP.MOCS = 7, 256 per channel). Single 64-byte reads cannot do it: 256 under way give 7.7 GB/s (measured, see 3). A read whose AXI ID is still in use at its port waits: hand out the IDs in turn, not at random.
- **T4, an assumption of ours:** every port takes every address of the channel (the specification does not say it). Nothing here depends on "port p = plane group p", but with it the four ports never get in each other's way.
- **Limits of writes:** 64 pages begun and not answered in the channel (WRCFG.MAX_UNITS), 992 commands, else 0x4.
- **A trap:** pieces of more than two pages mixed on one port. With N commands under way per port the last piece of page 0 can wait behind pieces of later pages of the same block, and these wait for page 0: nothing moves until TMR0 has passed (0x5, then 0x6). Finish a page, at most two at a time per port.
- **Order:** a read behind an accepted write of the same port never gets the old data (it waits up to 256 cycles in `hbf_route`, then 0xA). Between ports, and for writes that still wait in the link, only the answer to the write says that the new data are there. A read and a write taken in the same cycle have no order.
- **KEEP** is made for writing the SAME contents again (refresh). When page 0 is begun again after a failure, all pages behind it show the contents from before the rewrite once more, also those that had been answered (errata 6; test `refresh_fails`).
- **Stop:** wait for STAT.SAFE, then the power may go. EN set again before the stop has ended: the pieces of one page can fall on both sides of the stop, the first ones get 0xD, the rest 0x5 after TMR0.
- **Core dies that do not answer at a start:** at most 16 ms for every silent plane that could have a copy of the tables and 2 ms for every other one, then BUCFS = 1, RDY = 0, one interrupt; flash commands are refused, registers can be read. After BUCR the channel tries again; when the core dies are back the data of the last stop are there.
- **A plane that falls silent while the channel works** (the specification has no rule for it): its reads and the page that is being written to it never get an answer, and a stop does not end; all other planes go on. A host whose own time limit has passed writes BUCR;
  the channel was back after 16,662 cycles in the test. A time limit inside the channel is round two, point 18.
- **Heat:** in severe throttling the four AXI ports close 4,096 cycles after the last flash command and open when it is cooler (9.2, l. 4680-4684); ADMIN commands stop with them, the registers can be read over the sideband. No register or log is lost by a reset, only by a loss of power.
- After a Zone Remap both zones are blank (0x7); the data word is `a | b << 16`. A Secure Erase, a Remap and a refresh cost reads only the time of their planes.

## 3. Numbers (measured on the assembled channel unless marked; `results/hbf_top_rate.json`)
`python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4`: 128 planes, tR 2,000 ns, blocks of 1,024 pages, 4 of the 64 blocks of a plane; 16 pages of every plane are written and read.
| What (host with 64 reads open per port) | Result |
|---|---|
| 4 KiB bursts, planes in turn: retries by the host / by the base die | 192.0 / 192.0 GB/s of 192 |
| 4 KiB bursts, runs of 236 pages that begin anywhere, retries by the host / by the base die | 192.0 / 192.0 GB/s |
| one pass over all pages alone / with 2,330 register reads and 48 ADMIN commands beside it | 192.0 / 191.9 GB/s |
| every beat of a page a 64-byte read of its own, 64 open per port, as many as the link hands on | 7.7 GB/s (256 x 64 bytes in 2,114 ns are 7.75) |
| every beat of a page a 64-byte read of its own, no limit in the host | 122.8 GB/s (`hbf_route` counts up to 1,022 per port: 4 x 1,022 x 64 bytes in 2,114 ns are 123.7) |
| latency without tR, 4 KiB, first / last beat, retries by the host: from the array; page is in a buffer | 114 to 147 / 177 to 210 ns; 23 / 86 ns |
| the same for one 64-byte read | 114 / 114 ns; 23 / 23 ns |
| latency without tR, 4 KiB, first / last beat, retries by the base die: from the array; page is in a buffer | 114 to 147 / 177 to 210 ns; 23 / 86 ns |
| the same for one 64-byte read | 114 / 114 ns; 23 / 23 ns |
| refresh with KEEP beside reads, one page of every plane, 64 planes at a time, tPROG 75 us | reads end 140.7 us later per 512 KiB, 9.22 s per day for a channel that is rewritten once a day (calculated) |

## 4. Requirements and tests (`tb/hbf_top/test_hbf_top.py`, one simulation each, results `results/hbf_top_tests.json`)
Run: `python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`, `CASE=<name>`, `SEED=<n>`. Sizes run: the whole list with 16 planes, blocks of 16 pages, 4 blocks and 2 spare ones per plane, seed 1. `silent` and `half_silent` with `BOOT_LIMIT=60000` and STAGES = 0. Seven tests each with 0 registers on that way (32 planes, seed 2) and with 8 (blocks of 8 pages, 8 blocks per plane, seed 3) have not been run on the frozen files.
| Requirement | Source | Test | State |
|---|---|---|---|
| Power-up to the first data, new device | 7.4 | `first_start` | passed |
| Orderly stop, power cut, start again; power cut without a stop; EN set again during a stop | 7.6, 5.9.2.3 | `stop_and_start`, `stop_taken_back` | passed |
| Warm reset at any moment, host sends open pages again | 7.3 | `warm_resets` | passed |
| Reset before the first start is over: LOCKOUT, CES and the logs stay, a loss of power clears them | errata R4, review 2.9 | `reset_before_ready` | passed |
| Core dies that do not answer: BUCFS without RDY within BUCCAP.TO, one interrupt, one log entry, every flash command refused, both ways to the registers alive, start with BUCR when they are back, data of the last stop kept, also after a reset in the middle of such a start; the same with core dies that answer but cannot erase; two silent planes cost only themselves | l. 2968, 3088, 3551; errata 17:28 a | `silent` (hbf_boot with 60,000 in place of 16,000,000 cycles per answer) | passed |
| A new device with one silent plane in every pair: the start ends after the calculated time (4.5 limits here, 184 ms with 128 planes), the partners of the silent planes with tables work; the partners of the others are given up too (round two, 20) | l. 2968; own rule | `half_silent` (`test_hbf_top_start.py`) | passed |
| Loss of the link without a reset | errata 13 | `link_lost` | passed |
| Data written on four ports in every form, read back against a model outside the design | 5.3, 5.4 | `weights` | passed |
| Every status of reads with its information, the case 0x8 left out (never comes, see 7) | table 12 | `read_codes`, `lost_pages`, `weak_blocks`, `heat`, `unfinished`, `wrong_level` | passed |
| Every status of writes with its information | table 13 | `write_codes`, `no_spares_left`, `failures`, `heat`, `silent` | passed |
| Refresh with KEEP and without, under reads; a program fails in the middle of it | 11.5.1.4, 11.5.2.7, errata 6 | `refresh`, `refresh_fails` | passed |
| All spare blocks of a plane used up: SPARE counts down with every failed erase, entry (kind 6) and interrupt when the last one goes, only then the first 0x8; also after a new start | 11.5.2.8, 5.2.4.7, errata 17:28 c | `no_spares_left`, `weak_blocks` | passed |
| Failing programs and erases, all planes at the same time | 11.5.2.7 | `failures`, `all_fail` | passed |
| Lost pages and retries by the base die and by the host | 5.3.1 rule 9 | `lost_pages`, `wrong_level` | passed |
| Reads that meet a page being written; a read behind a long chain of writes to its page (0xA after 256 cycles) | 5.4.3 | `unfinished`, `mixture`, `data_held_back` | passed |
| Smart log against the log of the core dies: pages read, retried, lost, programs, erases, failures; against the registers; no number smaller after a reset, zero after a loss of power, wear kept | 5.2.4.4, errata 17:28 b | `failures`, `lost_pages`, `block_counters`, `warm_resets` | passed |
| ADMIN commands, logs and registers beside reads; Secure Erase and Zone Remap under reads | 5.2.4, 5.9.2, table 16 | `admin_beside_reads`, `erase_under_reads`, `zones_under_reads`, `exchange_cut_short`, `new_contents_under_reads` | passed |
| Heat: light, severe, shutdown; CATTRIP stays | 9.2 | `heat`, `read_among_rewrites` | passed |
| Refused bursts still in the queues when it gets too hot: the stop ends, tables saved, CATTRIP also in the stopped channel | 9.2, 7.6, review 2.1, 2.4 | `refused_then_shutdown` | passed |
| New rules for retries (RDCFG) at any moment beside reads: one rule per page | errata R15, review 1.13 | `settings_beside_reads` | passed |
| Waiting time of regular reads (TMR1), batch reads, from the register to the core dies | 5.3.2 | `batch_wait` | passed |
| A host with one or two AXI ports: every block, 48 GB/s per port at least | table 4 | `fewer_ports` | passed |
| Read count, erases, next page of a block, erases of a zone, average and maximum, against the log of the core dies; after an exchange of zones, after a loss of power | 11.5, 11.4.1, 5.9.2.18 | `block_counters` | passed |
| Core dies with blocks that their maker has marked as bad, more in a plane than it has spares | 4.1 (l. 560), 5.2.4.7 | `bad_from_the_maker` | passed |
| Everything at once at random | - | `mixture` | passed |

## 5. Planted bugs
62 places at the borders of the blocks are marked in `tb/hbf_top/mutate.py` (at least 12 were asked for), all built into one simulator, one switched on per run (`+bug=<n>`). **State at 22:50: 2 of 62 have run, 2 were caught: order to the block management not there a cycle before its valid (erase_under_reads, a_ad_op); time of TMR1 does not reach the reads (batch_wait).** The rest is a step for the next engineer (`KEEP=1 python tb/hbf_top/mutate.py`):
the tests of a bug have to pass with all bugs off first, 5 of 29 have.
Real faults as a check: on the files from before the repairs of 11:50 to 12:53 the tests `refused_then_shutdown`, `reset_before_ready`, `read_codes` and `write_codes` failed, as they must (review 2.1, 2.7, 2.9).

## 6. Found in the parts of others, each shown in the assembled channel
Open, agreed for round two, no wrong data in any of them:
- **boot (20:36, point 20):** on a new device a silent plane with a number above 7 takes the other plane of its pair along: `hbf_boot` goes on with the next pair as soon as the first sense has ended late, and the partner is saved as bad for good (`half_silent`: 12 planes given up in place of 8).
  Its two-line cure, tried in the whole channel in a copy (21:12): 8 planes given up, `run` after 5.85 time limits in place of 6.31, the partners take and give data.
- **route (17:30, point 15)** and **a plane that falls silent while the channel works (19:15, point 18):** see 2 and 7.

Solved:
- **boot (19:16), channel dead until the power goes, no wrong data:** all eight planes with tables silent at a start after power-up gives BUCFS, as it must; when they answered again, BUCR gave BUCFS again, for ever (`silent`). The start had rebuilt the tables from the factory marks with every block of the silent planes bad,
  and the next one believed them although it had just read the good copy of the stop. Solved 20:10: such tables are not believed before the channel has run.
- **boot, split circuits only (19:57), start given up much too late:** with both planes of a pair silent every block of the pair cost a whole time limit when the factory marks are read (a sense without a plane, which `hbf_boot_dat` never answers): 36 limits in place of 8 in the small bench,
  4.4 s in place of 0.13 s at full size (calculated), BUCCAP.TO allows 0.5 s. Solved 20:10 (`silent`, `half_silent`); a factory mark also costs only an eighth of the limit now.
- **wr (10:46), old data after 0x8:** a page 0 that got 0x8 at the OPEN did not take its block out of the read buffers: after a Secure Erase two pages of it still came with status 0 and 64 old beats each (`weak_blocks`). Solved 11:17 (review 1.5).
- **csr (06:37), wrong data with status 0:** with the `hbf_route` of 05:17 a read behind a write that had waited there longer than 256 cycles got the old page (`mixture`, seed 1: write to page 0x102 taken in cycle 259,425, read in 259,687, old contents in 259,965). Since 06:29: 0xA.
- **wr (05:00):** the time to collect a page was judged with the age of the wrong place: every page got 0x5 after about 250 cycles. Solved 05:08. **wr (05:23):** a host with 64 pages open that sent the next one right after the last answer got 0x4. Solved 06:02.
- **wr (07:20):** `p2_free` in `hbf_wr_ans.sv` used before its declaration; a strict front end refuses the file. Solved 10:22.
- **blk (04:48):** a Secure Erase never ended, the free blocks were erased again and again. Solved the same hour.
- **Bench:** `nand_full` stops a simulation when a command that waits at its pins vanishes with a reset of the base die alone (errata 10:31). A real core die does not see that reset, so a holder stands between pins and model in `tb/hbf_top/tb_hbf_top.sv`.

## 7. Decisions and what is not covered
- **A read never gives a block up** (rule of blk): `ue_retire` is always 0, so 0x8 of table 12 never comes. A lost page is told with 0x4 and counts for its physical block; with LOST_LIMIT lost pages the next page 0 goes to another block.
- **Wrong word with a good status:** a page read at the wrong level is full of words that cannot be corrected, and one of them is enough to throw the whole page away. What is left: a page just at the limit of the code at the last level, at worst one page in 290,000 (calculated from `results/ecc_strength.json`, 1 wrong cell in 217). A host must throw a page away when any beat of it has 0x4.
- **Only in the tests of the blocks:** damaged copies of the tables (tb/hbf_boot), words that decode to other valid words (`cfg_alias` in tb/hbf). A stop at full size within 500 ms (l. 2971) is only calculated (boot: 9.67 ms for the tables, 215 ms for a whole channel).
- **A read behind a chain of writes** of its port to the same page is refused as a whole with 0xA after 256 cycles (`hbf_route`), also for the beats that are there; 5.4.3 allows less (64 bytes). Never wrong data. Round two, point 15.
- **Not needed yet, but built:** a port of the read core keeps 4,096 waiting reads, the link hands on 64 (MOCS); 0.44 Mbit per channel could go in a later round (errata 08:50, point 10).
- **New retry settings (RDCFG, TMR1)** go out only when no read is under way. A host that never pauses never gets them; STAT bit 7 says that they wait.
- `lay/rtl_read` is another version of the read core (more registers): it has to pass tb/hbf itself. The coverage limit of `unfinished_writes` in tb/hbf was lowered from 100 to 40 cases when pages began to be judged as a whole (09:31).
- **Known deviations of the read path, left for round two** (errata 15:50, `brief/round2.md` points 1, 4, 7, 8): a write that comes BEHIND a read of the same page can change what this read gets (new data or 0xA), so wait for the answers to the reads of a block before writing its page 0 with other contents; a batch read that finds no free page buffer waits for TMR1 (only if TMR1 > 0); a hit behind an older command of its port with another ID waits for it (latency only).
- **Text only, round two:** `hbf_channel.sv` uses `ic_valid`, `ic_ready` and `ic_block` in line 356 and declares them in line 383. Verilator and the reader of the layout flow (slang with `--compat=vcs`) take it, a strict reader refuses it (seen 20:28).
- **Not explained:** some 4 KiB reads from the array take 33 ns longer than the others (first beat after 114 to 147 ns without tR, 64-byte reads always 114). It costs no rate.
- **Not finished:** lint of `hbf_channel` alone with 0 stages at full size (the bench with the whole channel at full size gives no warning).

## 8. RAMs and macros of one channel, full size (`python tb/hbf_top/rams.py` -> `results/hbf_top_rams.json`)
53 memories of 26 kinds, 11,973 Kibit per channel; all have one read and one write port (parameters {'PL_LG': 7, 'BLK_LG': 10, 'LB_W': 6}).
| Block | Name: words x bits, count (e = with bit enables) |
|---|---|
| hbf_blk | `u_fl` 4096x3, 2; `u_map` 4096x31, 2; `u_mpl` 4096x26, 2; `u_plr` 128x54, 1 |
| hbf_blk_ram | `u_extra` 512x20, 2; `u_extra` 512x21, 2; `u_main` 4096x20, 2; `u_main` 4096x21, 2 |
| hbf_mgt | `u_log_ram` 256x128, 1 |
| hbf_rd_core | `u_buf` 2048x514, 8; `u_id_ar` 512x32e, 4; `u_id_r` 512x32e, 4; `u_list` 4096x27, 4 |
| hbf_wr_ctl | `u_claim` 64x74, 1; `u_first` 64x10, 1; `u_free` 1024x10, 1; `u_idn` 1024x10, 1; `u_la` 4096x11, 4; `u_st` 1024x9, 1; `u_time` 64x32, 1; `u_un` 1024x10, 1; `u_who` 1024x16, 1 |
| hbf_wr_dat | `u_data` 2048x512, 2; `u_flist` 256x14, 1; `u_info` 256x29, 1; `u_there` 64x64e, 1 |
Macros (count): hbf_route, hbf_mgt, hbf_csr, hbf_log, hbf_therm, hbf_boot, hbf_blk, hbf_dat, hbf_cmd, hbf_boot_dat, hbf_pins, hbf_rd_core, hbf_rd_port x4, hbf_rd_dir x4, hbf_rd_xbar, hbf_rd_sense, hbf_rd_fill x2, bch_dec x4, bch_dec_seq, bch_enc x3, hbf_scr x8, hbf_wr_ctl, hbf_wr_dat, hbf_wr_in, hbf_wr_dir, hbf_wr_pln, hbf_wr_ld, hbf_wr_ans, hbf_wr_fw.
