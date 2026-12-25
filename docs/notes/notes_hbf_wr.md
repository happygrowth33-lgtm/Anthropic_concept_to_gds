> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Write path of a channel: `hbf_wr_core` (+ `hbf_wr_*`) and `hbf_scr` (owner wr) - final, 25 Dec

RTL `rtl/hbf/`: `hbf_wr_pkg` (codes), `hbf_wr_core` (wrapper with all memories; port list and rules in its header) = `hbf_wr_in` + `hbf_wr_dir` + `hbf_wr_ans` + `hbf_wr_pln` + `hbf_wr_ld` + `hbf_wr_fw`; `hbf_scr`. Tests: `tb/hbf_wr` (`run.py`, `mutate.py`, `synth.py`, `scr_check.py`), results: `results/hbf_wr_*.json`. Sources of a channel besides these: packages, `hbf_fifo`, `hbf_rr`, `ram_1r1w`, `hbf_ram_bw`, `bch_enc`.

**Last changes of the RTL, all on 25 Dec, no port changed** (the layout engineer `write` has taken all of them over at 12:35; `hbf_wr_core.sv` changed in comments only).
- 12:00 `hbf_wr_in`: a write to an address that is not on 64 bytes (AWADDR[5:0] != 0) gets 0x3; before, it was taken for the address below (outside review 2.7).
- 11:17 `hbf_wr_dir`: **a hole found by top with the whole channel is closed.** When a block was retired at the OPEN of its page 0 (0x8/1), its other pages stayed in the read buffers and could be read with status 0, even after a Secure Erase. Now every answer of hbf_blk that says "retired" sends `inv_block` out first, then the answer to the host.
  This holds for 0x1 under a page that is being programmed as well. Why my tests had not seen it: my model of the read path kept no pages. It has two buffers per plane now, and every read from a buffer is judged in every test.
- Outside review (pull request 1; answers in `$S/pr1/answers/wr.json`): 1.2, 1.4 and 2.3 were right for the state of 05:34 and had been repaired before, 1.5 and 2.7 are the first two points here. The old state of each is planted as a fault.
- 11:20 `hbf_wr_pln`: the register `s_ok` of the layout engineer taken over (cuts the worst path of the data half; the limits are looked at one cycle earlier). 08:33: `n_take` counts a plane until its first command has really begun: with all planes at once a plane was away for its program + 185 cycles, now + 147 at most over all runs (limit 200).
- 10:24 `hbf_wr_dir`: with the largest time limit (`cfg_t_collect` all ones) a page that never becomes complete was never given up. `hbf_wr_ans`: `p2_free` is declared before its use; `al_ready` no longer depends on `al_valid`: same behaviour, but the longest path of the layout, out of `hbf_wr_dir` and back into it, loses its first half.

## Interface: what differs from hbf_die.md 3.4
1. **Input `rd_pend[NP]`** (in the list of 3.4, left out of my first port list; connected in `hbf_channel` since 07:23). A plane that was given back is not taken again before a read that waits for it has had its turn (at most 3 to 4 x 2**16 cycles; review "data", finding 7). Default 0: such a read then has 64 cycles. Any fixed number of registers up to about 30 does no harm.
2. **Loans to hbf_boot:** `lp_req` stays low for 2 cycles or more between two requests.
3. **Inputs** `stop` (EN = 0 or stop_req), `flush` (`flushing` of hbf_route), `ib_valid ib_block -> ib_ready` (hbf_blk), `lp_req lp_plane -> lp_gnt` (hbf_boot); **output** `wr_idle` (into `quiet`).
4. **Look-up of the read path**: `pw_valid pw_page pw_tag[PL_LG+1]` together with `lk_block`; one cycle later `pw_hit`, `pw_part`. `pw_tag` = the page buffer that waits; it comes back with the data. With registers on the ways the question may reach this block at any time before it reaches `hbf_blk`, or up to 7 cycles after it: so long a finished page is found in both.
5. **Data of a waiting page** `fw_valid fw_ready fw_tag fw_pair[5] fw_there[2] fw_data[2][512]`: 32 pairs in order, only after `pw_hit` with `pw_part` = 1, not scrambled. `fw_there` = 0: this beat gets 0xA. `pw_hit` with `pw_part` = 0: all beats get 0xA, nothing follows. Nothing of such a page may be kept for later reads.
6. `inv_block` = 1: every page of the block of `inv_page`; it goes out when the block has been written anew from page 0, taken away or retired, before anybody gets an answer that says so. `inv_page` goes out exactly 2 cycles after AWREADY, for every command, also for a refused one.
7. `cfg_max_prog` <- `thr_max_prog` of hbf_therm, `cfg_severe` <- its `severe`. 0 in `cfg_max_prog` or `cfg_max_erase` counts as 1. `cfg_t_collect`: steps of 1,024 cycles, 0 = no limit (errata R6).
8. `np_data` is not needed. `np_idle` = `np_idle_o` of hbf_cmd, `np_fail` from the pins. `st_units st_pages st_erases` have 32 bits and count from the reset on.
9. To hbf_blk: the plane is given back at the end of the program; for page 0 only after DONE has been answered and `inv_block` is out. `ib_ready` comes when the waiting pages of the block have their code and `inv_block` is out.
10. `WB_WAIT` (parameter of `hbf_wr_pln`, default 5): cycles from `wr_busy` to the first look at `rd_lat`. Layout: the way there and back plus 1.

## Requirements, where they come from, what proves them (tests of `test_hbf_wr.py`, with * `test_wr_places.py`; all are also in the random tests `storm_*`)
| what (lines: spec.txt) | proof |
|---|---|
| one answer per command, only when the page is in the array; 4 KiB are collected (5.4.1, l.2266-2271); pieces over any port (l.612-616) | one_page, singles, all_planes; every test reads the array back |
| pages of a block in order up to the last one, page 0 erases (5.4.1, l.2272-2275, 2285); a new page 0 while older ones wait | chain, last_page (1,024 pages at full size), rounds |
| 0x1 outside or retired; 0x2 there already, waiting or written; 0x3 field, address not on 64 bytes, or over the end of a page (11.5.2.1-3, l.5131-5156; AWUSER l.1408-1416; l.546) | fields, given_up; twice |
| 0x4 more pages than allowed, pieces of waiting pages still go in (l.2280, 5157-5168); also from OPEN (table 13, l.2454-2458) | limit, limit_small, limit_edge, many_commands, no_block_now; all places taken: no_places*, places_come_back* |
| 0x5 not complete in time (l.2276-2279, 5170-5174), up to the largest limit | late, late_long |
| 0x6/1 page before it missing, 0x6/2 page before it failed, at once for all behind it (l.5176-5192) | skipped, program_fails |
| 0x7 program error, block starts again with page 0 (l.5194-5207); failed erase: another block; 0x8/1 none left, then 0x1 (l.5210-5218) | program_fails, erase_fails |
| 0x9/1 severe heat, data are still taken (l.2533-2537, 4681-4684); 0xD/3 the channel stops (vendor code; errata 11) | severe, stopped |
| read after write to 64 bytes: the data, or 0xA for what is missing (5.4.3, l.2304-2310), nothing of the time before a reset | look, look_often, storm_reads, warm_reset |
| answers with one ID in order, others free (l.1461); a port that takes no answers holds up nobody as long as places for commands are left | same_id, one_id, port_blocked |
| made-up beats after a lost link never reach the array (errata 13); blocks taken away (errata 3); loans (errata 04:10) | flushed, taken_away, jobs, lend_busy |
| nothing that is over is read from a page buffer once the host knows (l.2269, 5266-5268; errata 3, 8) | gone_block, storm_worn; judged in every test with reads |
| a plane is away for its program + 200 cycles at most (plan, section 4); reads get their turn (review "data" 7) | checked in every test; at_once, busy_planes, turns, stuck_planes |
| not more planes program or erase than hbf_therm allows; every setting may change at any moment (plan 3.4) | limits, limits_moving, storm_settings |
| write rate within 3 % of min(pages, planes) x 4 KiB / tPROG (plan, section 4); `hbf_pins` STAGES 0 to 8 (errata 04:00) | all 46 tests with 0, 45 with 8, 25 at full size and the rates with 4 |

## How it works
```
AW, W --> hbf_wr_in --command--> hbf_wr_dir  <--wb_ wa_ ib_--> hbf_blk          hbf_wr_ans --> B
(4 ports)   |   \--inv_*         table of 64 pages, <--pw_*--- read path             ^ order of answers, 1,024 commands
            v beats              one step at a time ---al_*, code of a page ---------+
    2 x 2,048 x 512                  | go_*, rel_*  ^ rp_*
      |        |                     v              |
      |        +--> hbf_wr_fw   hbf_wr_pln: planes, <--> wr_busy rd_lat rd_pend np_idle np_fail; er_* ed_* (hbf_blk); lp_* (hbf_boot)
      |        fw_* to read path     | load, erase
      +--> hbf_wr_ld <---------------+   scramble (hbf_scr), encode (2 bch_enc), 128 bytes per cycle --> wi_* wc_* to hbf_cmd
```
- **Search:** one step at a time, 4 cycles for the first command of a page, 6 for each further one. 64 comparators for "same block", "page kp" and "page behind k" end in 3 x 64 flip-flops; the next cycle puts them together. "The page before it" is the same search with kp = page - 1. A new page 0 "closes" the older pages of its block: they are finished first, commands do not meet them any more.
- **Answers:** chains for the commands of a page and for those of a class {port, ID}. A finished page is walked along once; a command behind another one of its class keeps its code and follows as soon as that one is answered. Answers for a port that takes none go into a list of its own.
- **A page fails:** 0x7 for its commands; all pages of the block behind it get their code in the same step, whatever is missing of them; beats that still come are swallowed, answers wait for them.
- **Planes:** `wr_busy` up, 5 cycles, then rd_lat = 0 and np_idle = 1 are waited for, so a sensed page is always fetched first. At most 4 planes are taken without working yet. A plane that the read path does not give for 4,096 to 8,192 cycles is given up for now, others go first.
- **Read of a waiting page:** 32 pairs with one bit per beat. Two generations of a page: the younger one counts.

## Limits a host sees
- `cfg_max_units` pages (64 at most), one more gets 0x4. A page counts until its last answer is known, so the next page may follow in the cycle after that answer.
- 992 commands of a channel wait at a time, one more gets 0x4 (32 places are kept for refused ones). A port takes further commands as long as fewer than 8 of its bursts wait for their beats.
- **All 1,024 places taken:** a refused command keeps its place while an older one of its port with the same ID has no answer. With 32 of them AWREADY stays low for all four ports until an answer goes out; if every waiting page misses a piece, until the time limit ends (`cfg_t_collect`; 1 ms after a reset, register TMR0; without a limit for ever). Behind `hbf_link_dev` it cannot happen: it lets 128 writes per port through, 512 per channel.
- IDs of one port that differ only in bits 13:12 are answered in order, too (parameter OID_W = 12; 14 costs 541 kbit more per channel and 4 times the start time). AWREADY comes 2**(OID_W+2) = 16,384 cycles after a reset: the tables of the IDs are cleared.

## Scrambler `hbf_scr` (final): `pg[10] plane[8] beat[6] -> pat[512]`, purely combinational, at most 8 inputs per bit
Place in the block, filled up with zeros from above. `python tb/hbf_wr/scr_check.py` (20:15, 19 s) puts all 2^24 inputs on the RTL -> `results/hbf_wr_scr.json`: any two patterns differ in 60 to 512 bits, two pages of a block in 136 to 371; the same as `ref_wr.py`, a second implementation of my own formula, not an outside reference. Data in the NAND = encode(data of the host XOR pat); behind the decoder XOR the same pat, but leave erased and lost beats at zero. In Python, and test values (bit 511 on the left):
```
def scr(pg, plane, beat):                              # -> list of 512 bits, bit 0 first
    k = pg << 14 | plane << 6 | beat; out = []
    for j in range(512):
        h = (j + 1) * 0xB5F55337 & 0xFFFFFFFF; h ^= h >> 16
        m = (1 + h % 3) << 14
        for t in (2, 6, 10):
            if (h >> t) % 9 < 8: m ^= 1 << 16 + (h >> t) % 9
        m ^= 1 << 6 + (h >> 14) % 8
        for t in (17, 20):
            if (h >> t) % 7 < 6: m ^= 1 << (h >> t) % 7
        out.append((bin(h).count("1") + bin(k & m).count("1")) & 1)
    return out
pg 0 plane 0 beat 0     d535335318170fbc993df0e808ca498da23bd28ebc3b9faed2287151619b8e92e9e7681a3da39d63f3008a09df64d0d45b2a493ebd04fdacac4a56a7c786f473
pg 0 plane 0 beat 1     d56f33e308172f35d82ff2cc0ccb51afd2ff130fbf3bd9b65e116131615a1f15caeb280a2d83b922bb829a0dd9e4ddd4092ac97fbca474ecbcca7eb7d7aed623
pg 72 plane 209 beat 22 baaf8899dde2b43e9febbf33ade4d4aa3b5fd7daf172af521307edec669a3ec03306bffec7d0393f02f843518a4db882e058af84ce2a4bd0d6b79e6c254b570f
```

## Measured
Before every command: `export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/hbf_wr JOBS=1`. Function: 16 planes, 8 pages per block, 8 blocks per plane unless the command says something else, 64 pages waiting; own models of hbf_blk and of the read path, real `hbf_cmd` and `hbf_pins`, NAND model `tb/hbf_boot/nand_full.sv`, memories that return wrong data for a word that is written in the same cycle.
| command | result | simulated |
|---|---|---|
| `SEED=1 python tb/hbf_wr/run.py write` | 46 passed, 0 failed | 3.62 ms |
| `SEED=1 python tb/hbf_wr/run.py write STAGES=8` | 45 passed, 0 failed | 3.62 ms |
| `SEED=1-2 CASE=last_page\|rounds python tb/hbf_wr/run.py write PL_LG=7 BLK_LG=10 LB_W=6 STAGES=4` | 4 passed, 0 failed | 0.88 ms |
| `SEED=1-2 CASE=no_places\|places_come_back python tb/hbf_wr/run.py places` | 4 passed, 0 failed | 0.22 ms |
| `SEED=1-2 CASE=one_page\|gone_block\|singles\|chain\|rounds\|fields\|twice\|skipped\|limit$\|late$\|program_fails\|erase_fails\|given_up\|taken_away\|same_id\|one_id\|look$\|storm python tb/hbf_wr/run.py write PL_LG=7 BLK_LG=10 LB_W=6 STAGES=4` | 48 passed, 0 failed | 4.34 ms |
| `SEED=1-2 python tb/hbf_wr/run.py places UN_LG=3 CM_LG=8 OID_W=4` | 10 passed, 0 failed | 1.14 ms |
| `SEED=11-12 CASE=storm_settings LONG=4 python tb/hbf_wr/run.py write` | 2 passed, 0 failed | 1.23 ms |
| `SEED=13-14 CASE=storm LONG=4 python tb/hbf_wr/run.py write` | 14 passed, 0 failed | 8.76 ms |
| `SEED=2 python tb/hbf_wr/run.py write` | 45 passed, 0 failed | 3.78 ms |

Long random runs with seeds 11 and 12 (14 runs) stopped twice in `storm_settings`, both times through my bench, not the circuit: a waiting time of 0, and a setting of 255 pages taken for the limit although there are 64 places. Repaired at 16:02; the other 13 runs had passed, `storm_settings` passes with both seeds since. Rows with `made_with` in the result files ran before this repair and before `last_page` was added; neither can change a run that passed.
Planted bugs (`python tb/hbf_wr/mutate.py`, the last files, in three parts on one copy): 55 of 55 caught, each switched on alone in the same simulator; without a bug the copy passes all tests. One more by hand: a step machine that waits for a free place instead of going on is seen by no_places. **The synthesis reads the files as the simulation does** (the trap that `link` reported at 16:46): all my files as Yosys with slang reads them, written back as one netlist, pass the first 14 tests and five of the random ones (small sizes), and every test ends at the same nanosecond with the same numbers of every kind of answer as with the RTL (`$S/work_hbf_wr/asread/`); none of the 67 indices that are guarded can leave its range. The layout engineer's synthesised netlists pass 19 of 19 of my tests at full size, `hbf_wr_ctl` v2 with `hbf_wr_dir` v4 (15:48) and `hbf_dat` v3 (`$S/lay/write/gates_synth_hbf_dat.log`). One name, `ok1` in `hbf_wr_ans.sv`, is declared and never used; it goes with the next change of the file.
Write rate (`python tb/hbf_wr/run.py rate PL_LG=7 BLK_LG=10 LB_W=6 STAGES=4`, full size, 4 KiB bursts; 0.1 us shows what the logic can do by itself):
| | rate, share of the ideal | plane away beyond its program, mean / most, ns | answer after |
|---|---|---|---|
| 64 pages open, 128 planes, tPROG 75 us | 3.481 GB/s of 3.495 (99.6 %) | 54 / 89 | 75.6 us |
| 64 pages open, 128 planes, tPROG 50 us | 5.210 GB/s of 5.243 (99.4 %) | 53 / 89 | 50.6 us |
| 64 pages open, 128 planes, tPROG 75 us, planes read 1/4 of the time | 3.429 GB/s of 3.495 (98.1 %) | 52 / 89 | 76.1 us |
| 64 pages open, 128 planes, tPROG 0.1 us | 64.125 GB/s of 2621.440 (2.4 %) | 53 / 79 | 2.2 us |

Synthesis at full size, 7 nm predictive kit, typical, no wires unless said; aim 870 ps. "own": `python tb/hbf_wr/synth.py <unit>` (1,000 ps, 200 ps taken at each port); "layout": `$S/lay/runs/<unit>_asap7_900_cg_syn/synth_sta.txt` of the layout engineer (900 ps, 180 ps, clock gates). My own runs of the last files were stopped, the layouts need the processors.
| unit | um2 | shortest period, ps | run, and what has changed in the file since |
|---|---|---|---|
| `hbf_wr_in` | 1,114 | 579 | layout 06:18; one OR gate more in front of the command register |
| `hbf_wr_dir` | 5,035 | 793 with real wires, 909 at the pins with 200 ps for the neighbour | **finished layout of the last file**, `hbf_wr_dir_asap7_900_cg_hard_v4` (layout engineer, 16:05; `signoff_TT.txt`): 0 rule violations of the router, proved equal to the RTL; own synthesis, file of 06:02: 5,582 and 853 |
| `hbf_wr_ans` | 580 | 639 | layout 06:19; `al_ready` without `al_valid` |
| `hbf_wr_pln` | 3,313 | 718 | own 10:00; register `s_ok`, takes the worst path away |
| `hbf_wr_ld` with 2 `hbf_scr`, 2 `bch_enc` | 3,498 | 415 | layout 06:22; nothing |
| `hbf_wr_fw` | 421 | 468 | layout 06:19; nothing |
| `hbf_scr` alone | 150 | 602, port to port | own 10:01; nothing |

No input of `hbf_wr_core` reaches an output without a register (checked on the netlist of 10:51; the lines changed since end in registers). `hbf_wr_dir` as a macro of its own has such ways: `al_ready` -> `cm_take vd_valid cl_we tm_we`, `un_unit` -> `un_code`, `cm fs_slot` -> `vd_* al_* cl_wdata`, `bt_*` -> `ar_*`. Both ends are registers of its neighbours inside the core; a register there would cost a cycle in every step.

## Assumed, and open points
- Assumed: the time limit begins with the first command of a page. AWUSER[2] means nothing for a write and is accepted. Program and erase times come from the NAND model (75 us, 3 ms). `np_fail` stands until the next command of the plane.
- **Layout** (all numbers from the layout engineer): `hbf_wr_dir` with the last file reaches 1,261 MHz typical, 841 MHz in the slow corner. `hbf_wr_ctl` v2 (last files; `hbf_wr_in`, `hbf_wr_ans`, their memories and the finished `hbf_wr_dir`): 1,162 MHz typical, 791 slow, 1,533 fast, not accepted because of 11 ps of hold in the fast corner; v3 (same RTL) and `hbf_dat` v4 are queued. Their set of files has its own `hbf_wr_core`, `hbf_wr_ld` and `hbf_wr_fw` (data memory read in 3 cycles); it replaces mine with the merged set.
- **Known deviation** (errata 15:50, point 1; round two, point 7): a read that was accepted before a write to the same page but is looked up after it gets the new data or 0xA, not the old data. A host that wants the old data waits for them before it writes page 0 again.
- **Known gap** (errata 19:26; round two, point 18): a plane that falls silent while it programs or erases never ends; the commands of its page get no answer and a stop does not end. The other planes go on, BUCR brings the channel back.
- With nothing but 64-byte writes only 512 commands = 8 pages are open behind the link: 0.44 GB/s at 75 us; the write path alone takes 992 = 15 pages, 0.85 GB/s (calculated). `hbf_wr_dir` itself takes 64 of them in 382 cycles (10.7 GB/s, calculated).
- While the channel is throttled, up to 8 opened pages may rest behind waiting reads and hold up the others (parameter WAIT of `hbf_wr_pln`).
- At full size 25 of the 46 tests have run (and the rates); the others only with 16 planes. For small tables (UN_LG 3, CM_LG 8) use kind `places`: at least 13 tests of kind `write` ask for more pages or commands than there are places then. The 64 single writes of a page come in random orders, not in all. The real hbf_blk and read path run only in the tests of the channel (top).

## Memories and macros
All memories are instances in `hbf_wr_core`, 1 write + 1 read port, one clock, read in one cycle; a word that is read in the cycle in which it is written never counts (the tests run with memories that return wrong data then). Full size (PL_LG 7, UN_LG 6, CM_LG 10, OID_W 12), 2,356,224 bits:

| name | words x bits | how many | bit enables | what |
|---|---|---|---|---|
| u_data | 2,048 x 512 | 2 | no | beats of the pages that wait, even and odd |
| u_la | 4,096 x 11 | 4 | no | last command of an ID, one per port |
| u_who | 1,024 x 16 | 1 | no | port and ID of a command |
| u_st | 1,024 x 9 | 1 | no | code of a command |
| u_un, u_idn, u_free | 1,024 x 10 | 1 each | no | next command of the page, next one with the ID, free places |
| u_claim | 64 x 74 | 1 | no | pieces that are announced, last command |
| u_there | 64 x 64 | 1 | **yes** (`hbf_ram_bw`) | pieces that have come in |
| u_time | 64 x 32 | 1 | no | when the page began |
| u_first | 64 x 10 | 1 | no | first command of a page |
| u_info | 256 x 29 | 1 | no | what is to be done on a plane |
| u_flist | 256 x 14 | 1 | no | reads that want pieces |

Macros of the layout: `hbf_wr_in`, `hbf_wr_dir`, `hbf_wr_ans` (answers and tables, near the host side) and `hbf_wr_pln`, `hbf_wr_ld` with 2 x `hbf_scr` and 2 x `bch_enc`, `hbf_wr_fw` (data, near the core dies): only narrow buses run between the two groups, except for the beats (4 x 512 bits).
