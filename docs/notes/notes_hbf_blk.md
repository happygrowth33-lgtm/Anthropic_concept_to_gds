> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block management of a channel: `hbf_blk` (+ `hbf_blk_*`) and `hbf_cmd` (owner blk)

RTL: `rtl/hbf/hbf_blk.sv` (memories, port list, rules) with `hbf_blk_core` (all logic) = `hbf_blk_look` (look-ups with a fixed latency), 2 x `hbf_blk_rdc` (read counters), `hbf_blk_eng` (everything else, one step at a time); `hbf_blk_ram`; `rtl/hbf/hbf_cmd.sv`.
Tests: `tb/hbf_blk` (`run.py`, `mutate.py`, `synth.py`); results `results/hbf_blk_*.json`. Sources of a channel: packages, `hbf_fifo`, `hbf_rr`, `hbf_blk_ram`, `hbf_blk_rdc`, `hbf_blk_look`, `hbf_blk_eng`, `hbf_blk_core`, `hbf_blk`, `hbf_cmd`.

## Interface: what differs from hbf_die.md 3.2 / 3.3 (rules in full: headers of hbf_blk.sv and hbf_cmd.sv)
1. **Between the two:** `ev_ready[2]`: a read is never lost in the counters.
2. **wr: `ib_valid ib_ready ib_block[LB_W+PL_LG]`** (errata 3): the contents of this block of the host are gone (Secure Erase, zone swap, AD_FREE). Drop its waiting units, answer them, send `inv_block`, then `ib_ready`. The table has changed before
   `ib_valid` rises; `ad_done` comes after the last `ib_ready`. Go on serving `wa_*` while `ib_valid` stands, or both wait for each other.
3. **csr:** `ad_dop[2]` = op of the job that `ad_done` belongs to: the others are taken while an AD_ERASE runs (errata 4), except in its first part (at most some 100 us). **`ad_op` 3 = AD_FREE** (errata K10; not in `hbf_mgt_pkg`): ends the rewrites with KEEP
   of the zones. Settings (`cfg_*`) may change at any moment and come any number of cycles late (one register in `hbf_blk`): each decision counts with what stands there in its cycle. **`bq_req bq_block -> bq_ack bq_map bq_phy`**: both table entries of one block, for the vendor registers. `ad_status`: 1 no such zone, 2 a block could not be erased and is out of use now, 3 only blocks that were out of use before could not be erased, 4 cut short by `ad_stop` (`ad_left` says how much is missing).
4. **boot, top:** `idle` of both modules belongs into `quiet`. **Pulse `tab_dirty`**: a block has become bad or retired (errata 12). `tb_*` reads are answered while own = 0, too (one entry each, some hundred cycles at worst); writes need own = 1.
   `walk` after every start: blocks nobody points to become free, whatever their state says; what a reset cut in two is repaired. An entry with `failed` = 1 may point to a block in state PB_BAD (its pages below `next` are still read from there).
5. **top:** `ue_page[2][23]` instead of `ue_block` (errata K7); `ad_stop` = `stop_req`: a running AD_ERASE ends after the erases under way (errata R3).
   **New since 07:20 (errata 06:37, data 3): a read never gives a block up, `ue_retire` is always 0.** `dd_*` of the read path and the 0x8 of reads are not needed any more. EV_RETIRE comes only from a page 0 (0x8/1).
6. **boot:** `hbf_cmd` lets `bc_*` (PROG, ERASE) and `bi_*` through while own = 0 wherever the write path leaves a cycle free: a beat counts only with the new `bi_ready[2]` (1 while own = 1), and PROG may follow only when the last beat has been taken.
   No reads (`bd_*`, SENSE) while own = 0. The plane is lent by the write path (`lp_*`).
7. **Everybody:** look at `np_idle_o` of `hbf_cmd`, never at the pins. After a reset, beats that were asked for before it may still come for TDL + 2 x STAGES cycles. The reset has to fall in step with `clk` (die: done), or the word that is just being written may be torn.

## What the write path has to keep to (assertions `w_*`; mistakes get an answer and do no harm, test `write_path_out_of_order`)
- Order per page: OPEN -> (erase if `wa_erase`) -> program -> DONE or FAIL. **At most one page 0 per plane between OPEN and DONE/FAIL** (a second one gets 0x4), one page per block.
- Keep the plane (`wr_busy`) until DONE has been answered, then take the page (page 0: the block) out of the read buffers: a sense looks the table up when it is sent.
- Any answer but 0 to OPEN or ERFAIL ends the unit: hand `wa_status`/`wa_info` to the host. After a page 0 that was not opened only page 0 may follow (0x6/2), the old contents stay readable: otherwise page 1 of the refused contents could go behind the old page 0.
- ASK judges by the table alone; a page that waits behind other pages, or behind a page 0, in the write path is yours to know.

## States of a block of the host (`map_t`) and what a read of page p gets
| state | blank failed retired busy keep | next | read of page p |
|---|---|---|---|
| BLANK | 1 0 0 0 0 | 0 | 0x7 without a sense. `phys` stays with the block, its contents are stale |
| FILLED | 0 0 0 0 0 | 1..N | p < next: phys; above: erased page |
| REWRITE (KEEP) | 0 0 0 0 1 | 1..N-1 | p < next: phys (new); p >= next: old |
| PROGRAM | as FILLED / REWRITE, busy = 1 | page under way | as before |
| MOVING, page 0 on its way to another block | entry as before OPEN, busy = 1 | as before | as before OPEN. The new number is in a list of its own, one place per plane |
| IN PLACE, page 0 on its way to the same block | 1 0 0 1 0 | 0 | 0x7 |
| FAILED | 0 1 0 0 0/1, or 1 1 0 0 0 | page that failed | as before the failure (phys is bad, but its pages stay readable; errata 6) |
| RETIRED | 1 - 1 0 0 | - | 0x1 |

`over` is set by a read beyond the limit, cleared when nothing is read from the old block any more. Physical blocks: FREE -> USED (chosen) -> FREE or BAD (released); any -> BAD (a program or an erase failed). Bad is final. "Weak" = `cfg_lost_limit` lost
pages: read as before, but bad once it is released or its next page 0 comes; the count stays with a block for its life (only AD_CLEAR forgets it). When the limit is lowered, a block that is free at that moment is used once more, or found bad at the next start. The same lost page read again and again counts once: every plane remembers physical block and page of the last one it
has counted, until the block gets new contents, AD_CLEAR or a reset. "Healthy" = not bad, not weak, not in the hands of a Secure Erase. An erase cycle is counted when it is decided. "spare" of a plane = physical blocks that are not bad - blocks of the host that
are not retired (4 when new; 0: the next failure costs capacity).

| event | from | to, and what else happens | answer |
|---|---|---|---|
| ASK p | RETIRED / FAILED, p > 0 / else | - | 0x1 / 0x6.2 / 0 with next (0 while page 0 is on its way) |
| OPEN p > 0 | FILLED, REWRITE, p = next | PROGRAM | 0, phys |
| | p != next / FAILED / RETIRED | - | 0x6.1 / 0x6.2 / 0x1 |
| OPEN 0, the first row that fits | another page 0 of the plane is MOVING (mistake of the write path) | FAILED, contents and block as before | 0x4: later again |
| | WLS = 10b, no KEEP wanted, own block (or `old`) healthy | IN PLACE, a second block (REWRITE) is released | 0, phys, erase |
| | BLANK, own block healthy and not more worn than the best free one | IN PLACE | 0, phys, erase |
| | a free block | MOVING to the free block with the fewest erase cycles | 0, new, erase |
| | none free, REWRITE or FAILED with a healthy `old` | gives up `old` and MOVES there; pages >= next: erased page (KEEP wanted: event EV_SPARE.1) | 0, old, erase |
| | none free, own block healthy | IN PLACE (KEEP wanted: event EV_SPARE.1) | 0, phys, erase |
| | none free, own block bad or weak (now bad), spare >= 0: others hold two blocks | FAILED, contents and block as before | 0x4: later again |
| | none free, own block bad or weak (now bad), spare < 0 | RETIRED, event. The only way to lose a block | 0x8.1, then 0x1 |
| DONE p > 0 | PROGRAM | FILLED / REWRITE, next = p+1; last page of a REWRITE: FILLED, `old` released | 0 |
| DONE 0 | MOVING | KEEP wanted and there were contents: REWRITE, next = 1; else FILLED, next = 1, what it had is released; reads = 0 | 0 |
| | IN PLACE | FILLED, next = 1, reads = 0 | 0 |
| FAIL p | PROGRAM / MOVING / IN PLACE | FAILED; the block that was programmed is BAD; MOVING: old contents as before OPEN | 0x7 |
| ERFAIL | MOVING, IN PLACE | that block is BAD, then as OPEN 0 | as OPEN 0 |
| lost page | contents, `over` = 0, block not bad | lost + 1 for the block that the page is read from, but not twice for the same page | - |
| swap of zones | both at rest | both BLANK, each with the physical block of the other one, `old` released, `ib_*`. If one is RETIRED the other one is BLANK and keeps its block. Waits for PROGRAM, MOVING, IN PLACE. **No read of the zones may be under way**, its look-up would find the block of the other zone: `hbf_csr_job` holds reads back and waits for older ones | ad_done |
| AD_FREE | REWRITE, at rest | FILLED (or FAILED), `old` released, `ib_*`: nothing is left behind `next` | ad_done |
| Secure Erase | all but RETIRED, at rest | 1. every block of the zones: BLANK, `old` released, `ib_*`. 2. every plane by itself: erase every block that may hold data nobody can read any more: free, blank, bad ones that were good once. What was erased this way and not used since is left alone the next time (the mark is lost at a reset: then all of them once more). If one of the zones named does not exist (only with LB_W < 6): nothing happens, status 1 | ad_done |
| | a page 0 that comes meanwhile, or is on its way to another block | as always, but the block that is being erased is not chosen; the old block of a BLANK one is erased like any other, the new one never | |
| reset, then walk | PROGRAM, MOVING, IN PLACE | FAILED, contents as in the row of the state; the new block of MOVING is FREE | - |
| | swap cut in two (two entries with one number) | the one with the higher number: BLANK + failed without a block (127), finds one at its next page 0 | - |

KEEP is for writing the **same** contents again, a refresh (errata 06:37, data 2). The entry can only name two blocks: when a rewrite starts again at page 0, for whatever reason, pages 1.. show the contents from before the rewrite as soon as the new page 0 is in the array,
also those that had been answered as written. With new contents a host has to read what it still needs before it writes page 0 again. KEEP wins over WLS = 10b (errata K2).
What is atomic: every step changes the entry of the host's block in one cycle; what a reset leaves behind are blocks nobody points to, and the walk sets them free.
Who wins: look-ups have RAMs with a read port of their own (copies of the bits they need), so they never wait and never disturb the engine; one bank per core-die channel. Read counters: read, +1, write back, one event per cycle and channel; the engine gets their RAM when nothing is under way.
Engine: lost pages first, then the write path and all others in turn. Choice of a block: a look at all 68 blocks of the plane, one per cycle.

## How to run, and what it proves (`export PATH=$S/eda/bin:$PATH`)
`python tb/hbf_blk/run.py <kind> PL_LG=..`, results in `results/hbf_blk_*.json`; `run.py stale` lists stored results that belong to older files. **blk**: 28 tests of `hbf_blk` against `model.py`, a model of the tables written from the brief and the specification (by the same author as the RTL); 16 planes, 8 + 2 blocks, 8 pages. The bench looks at every cycle: each look-up (flags; both core-die channels) has to give the
entry before or after a change, each answer, event, release, erase and statistic what the model says; in quiet moments all tables are read by way of `tb_*` and compared. Settings change in any cycle; each decision is judged by what the engine sees in its own. **cmd**: 8 tests of `hbf_cmd` with the pin registers and the core-die model `tb/hbf_boot/nand_full.sv`.
**reset**: a reset in every step of the engine; walks over arbitrary tables that more resets cut short in every step, and the last one has to leave what a single one would. **size**: full size, how long everything takes. **wear**: 10^5 rewrites. `COVER=1` in front of a run: which lines and branches it reaches. `python tb/hbf_blk/mutate.py`: planted bugs. `python tb/hbf_blk/synth.py`: synthesis.

## Results
| kind | runs (`results/hbf_blk_tests.json`) | tests passed | failed | simulated cycles |
|---|---|---|---|---|
| **blk** | `SEED=1-10 resets`; `SEED=1-3`; `SEED=1-4 any_mix\|old_block\|erase_of_no PL_LG=5 LB_W=4 BLK_LG=4 SPARES=3`; `SEED=1-6 any_mix SPARES=1`; `SEED=11-14 random\|resets\|settings`; `SEED=4-10 random\|settings_at`; `SEED=4-20 any_mix` | 159 | 0 | 6,357,349 |
| **cmd** | `SEED=1-2 every_cycle\|reads_first\|held_back\|never_shut_out PL_LG=7 STAGES=4`; `SEED=1-2 STAGES=4`; `STAGES=0`; `STAGES=8`; `PL_LG=5 STAGES=0` (files before the last change; not repeated since) | 48 | 0 | 302,281 |
| **reset** | `SEED=1-6` (files before the last change; not repeated since) | 17 | 1 | 1,671,342 |
| **size** | `PL_LG=7` (files before the last change; not repeated since) | 3 | 0 | 997,792 |
| **wear** | `all` (files before the last change; not repeated since) | 1 | 0 | 36,055,779 |

The run with all tests of `hbf_blk` counts 81 different transitions and answers. Resets: 607 in the run of the kind `reset`, in 34 of the 42 states of the engine, each time a whole walk and a comparison of all tables behind them.
**Planted bugs: 73 of 73 caught** (5 in `hbf_blk_look.sv`, 6 in `hbf_blk_rdc.sv`, 51 in `hbf_blk_eng.sv`, 11 in `hbf_cmd.sv`), one at a time. Earlier runs had missed twelve in all (ten of 61, one of 66, one of 68): each led to a better test.
**Lines and branches reached** (`COVER=1`, one seed, `results/hbf_blk_cover.json`): 412 of 414 in `hbf_blk*`, 48 of 48 in `hbf_cmd`. Never reached: `hbf_blk_eng.sv:240`, `hbf_blk_eng.sv:822` (a `return` in a loop that the counter misses, test `jobs` gets the answer that only it can give; and the `default` of the state machine, for codes that it never takes). The first measurement had shown two places without a test: `both_blocks_weak` and `tables_that_disagree` came from it, with a planted bug each. Expressions and signals (toggles) were not measured
**Simulator and synthesis read the RTL alike:** the design as slang has read it for the synthesis stood beside the RTL, every register, array and output compared at every clock, no difference. Small size (random mixes, jobs, a reset in every step): 9 tests, 255,912 clocks in the longest and 1,000,000 with random inputs, 239 registers, 2,905 of 3,298 bits seen at 0 and at 1; full size, final RTL beside the design of layout v3 (kind `size`, the same times as below): 3 tests, 997,788 clocks in the longest, 336 registers, 2,208 of 5,418 bits seen at 0 and at 1.
**A fault of the design, found and repaired today** (kind `reset`, seed 3): a Secure Erase of a zone that does not exist, as the first one after the start or after one that a reset had ended, could erase a block that nobody could read, and answered before that erase was over. No data were at risk.
At full size it cannot happen (LB_W = 6: all 32 zones exist), and the logic is the same before and after the repair (4,965 statements of `hbf_blk_eng` as the synthesis reads it, compared one by one). Tests `erase_of_no_zone` and `reset`, one planted bug.
**Three faults of the bench, found today:** (1) "resets, seed 7": reads on their way to the counters were judged by a limit that had just changed. (2) A reset that is low from time 0 has no falling edge: registers kept random contents until the first clock edge; `start.py` gives it one. The same start
(`began`) stands in ten benches of others: harmless unless something of theirs looks before that edge. (3) The model took the erase of an old block without contents for a mistake while page 0 was on its way to another one (`any_mix`, seed 11). Test `old_block_is_erased_meanwhile`; both real dangers beside it are planted and caught.
**Outside review** (1.1 block side, 1.9, 1.10, 1.11, 1.15): four were right for the state of 05:34 and had been repaired by 07:19, 1.9 is no fault. Reasons, tests, planted faults: `$S/pr1/answers/blk.json`; tests `page_0_refused`, `two_lost_pages`, `limit_lowered`, `jobs`.

## Times at full size, in cycles of 1 ns
| `wb_valid` -> `wa_valid`, longest | nothing else to do | everybody else asks all the time |
|---|---|---|
| ASK; OPEN, page > 0 | 5 | 24 |
| **OPEN, page 0**: a look at all 68 blocks (aim: 100) | 80 | 102 |
| DONE, page > 0 | 5 | 17 |
| DONE, page 0 | 11 | 43 |
| FAIL | 10 | 22 |
| ERFAIL | 83 | 95 |
| 512 bits of the bitmap (aim: 600) | 578 | 3,302 |

"Everybody": reads over the limit on both channels, lost pages, a zone swap or clear, a Secure Erase, the bitmap and questions of the registers without a pause; no real traffic comes near to that. Walk after a start or reset 42,115. Zone swap 4,869. Secure Erase: first part 2,560 per zone; then, right after a start, all 8,704 blocks of the channel, one per plane at a time, at most
1,480 between two erases of a plane; 25,404 if nothing has been written since the last one. `hbf_cmd`: 5 cycles from the read path to the pins, 2 for programs and erases, one command per cycle and channel with 128 planes; at most 16 reads overtake a program.

## Wear levelling (10^5 rewrites, 16 planes, 64 + 4 blocks; all 1,088 counters equal to the rule in Python)
| blocks that are rewritten | mean | sigma | fewest..most erases | compare |
|---|---|---|---|---|
| at random, WLS = 01b | 91.91 | 6.05 | 69..102 | theory: sigma 5.47 (fewest erases first, many blocks); 8.95 if spare blocks were used in turn |
| at random, WLS = 10b (stay in place) | 97.66 | 10.05 | 63..130 | theory: sigma 9.8 |
| one of ten gets nine of ten rewrites, 01b | 91.91 | 34.52 | 12..163 | most 1,013 without levelling |
| always the same one of a plane, 01b | 91.91 | 326.27 | 0..1,279 | most 6,394 without levelling: it shares with the 4 spare ones only |

The spread stops growing: sigma 5.6 / 8.41 / 10.76 / 10.07 after 6,250 / 25,000 / 100,000 / 400,000 rewrites per plane (the rule alone, in Python; theory in the long run 8.5). The theory holds for many blocks per plane; with 68 it is 10 to 25 % off, therefore every counter is also compared with the rule itself.

## Synthesis
`results/hbf_blk_synth.json`: PL_LG = 7, ASAP7 typical, clock 1,000 ps, 200 ps taken at each port (also for the memories, an assumption), no wires.
`hbf_blk_core` (all logic of `hbf_blk`): 2,391.9 um2, of it 976.9 flip-flops, shortest period **857 ps** (aim: 870), slowest path `u_eng.q_dec -> u_eng.st_pec_sum[29]`. `hbf_cmd`: 2,495.1 um2, of it 1,039.4 flip-flops, shortest period **585 ps** (aim: 870), slowest path `own -> bi_ready[0]`.
Layout of `hbf_blk` with its memories (`lay/runs/hbf_blk_asap7_1000_cg_v3` and `.check`; the logic of today's files): 1,094 MHz at the typical corner with 200 ps taken at every pin, 738 slow, 1,499 fast; hold met (least 2.6 ps); 19.566 mW busy, 13.619 at rest, both with an access in every memory at every clock edge (that is how the model of the memories counts, at rest as well).
**It is not clean yet.** 1 GHz is met at the typical corner only. In the stricter set (assumed jitter, 5 % spread, load) 999 MHz typical, 683 slow, and hold is missed at every corner, by up to 28.3 ps. Signal edges that are too slow: 0 typical, 12 at the slow corner.
The router reports no errors, the rule check of the kit 11,596 markers, 1,577 of them on wires. Netlist = RTL: proved for the finished layout (14,794 functions, 2 of 2 planted faults found).

## Memories and macros: 876,288 bits per channel
All with 1 read + 1 write port, a read takes 1 cycle, no bit enables, never the same word read and written in a cycle. Contents survive every reset but a loss of power. Per core-die channel: `u_map` 4,096 x 31 (entries of the host's blocks), and as copies for
the look-ups alone `u_fl` 4,096 x 3 (flags) and `u_mpl` 4,096 x 26 (both numbers, `next`); `u_pst` 4,096 + 512 words x 21 (state, lost pages, erase counter of the physical blocks; the 512 for the spare ones), `u_rdc` as many x 20 (their read counters).
Once: `u_plr` 128 x 54, what is kept per plane (page 0 under way, Secure Erase, spare blocks, last lost page).
**One macro:** `hbf_blk` with its memories (146.88 x 518.4 um, 15 memory macros in the layout). `hbf_cmd` is none: it stands with the data path of the writes beside the pins of the core dies.
Paths from an input through logic to an output of `hbf_blk`: `own` -> `wb_ready`, `tb_ready`; `ad_op` -> `ad_ready`; `walk`, `tb_valid`, `bm_req`, `bq_req` -> `tb_ready` (for a user that waits anyway). `hbf_cmd`: `own` -> all four `*_ready`, `wc_valid` -> `bc_ready`,
`wi_valid` -> `bi_ready`: hbf_boot sees in the same cycle that the write path goes first.

## Open points
1. OPEN of a page 0 takes up to 102 cycles when everybody else asks without a pause (aim: 100), 80 otherwise. The erase that follows takes milliseconds.
2. The base die levels the wear only among blocks that are written. A block that is never written again keeps its physical block at a low count; moving it would take a copy inside the die, which the specification leaves to the host (ADMIN 0x08).
3. A lost page is recognised only if it is the last one counted in its plane: two lost pages of a plane read in turns count every time, and every start counts them once more. A count too many costs the block at its next page 0, never any data.
4. A reset loses reads on their way to the counters (at most 7 per core-die channel), a lost page on its way, and the marks "erased by a Secure Erase and not used since" (the next one erases those blocks once more). It also ends AD_CLEAR wherever it is: the blocks it has not reached keep their lost pages, and of a block that is being rewritten with KEEP perhaps only the old physical one (new and old are cleared in two steps). JOB.CJ reads 0 after every reset, whether a clear was under way or not. So only a host that had ordered a clear and had not read JOB.CJ = 2 before the reset writes CTRL.CLEAR once more. A host that repeats it after every reset wipes the counts of lost pages each time, and weak blocks stay in use. `ad_left` has no reset: an arbitrary number from power-up to the first Secure Erase (JOB.LEFT; JOB.SE = 0 tells it). Old values in the other registers without a reset do no harm: with random contents in all 105 of them during every reset (`$S/work_hbf_blk/scramble.py`, a scratch copy) 15 of 15 test runs pass; with the file from before the repair above `erase_of_no_zone` fails 3 of 3 times.
5. No parity or error correction on the tables: a flipped bit in an entry sends reads to a wrong block with a good status, and the scrambling does not notice it (it depends on page and plane only). One parity bit per word would cost 43,136 bits (4.9 %, calculated).
6. Random traffic and resets run at small sizes (16 planes x 8 + 2 blocks x 8 pages; 32 x 16 + 3 x 16), the full size only in the tests of `size` and in four of `hbf_cmd`.
7. `hbf_cmd`: a plane whose `np_idle` never falls after a command (a broken core die) keeps `idle`, and with it `quiet`, at 0 until OP_RESET or a reset. **The chip gets another form of the file** (frozen common set, 2f098b04): MR_LAT = cycles from `mp_valid` to `mr_phys`, one data bus for both core-die channels; read through, the same cycle by cycle at MR_LAT = 2, one run of its 8 tests (all passed); the runs and planted bugs above belong to the older form.

## Wishes to the others
**csr:** text of BLKCFG.LOST_LIMIT, half a sentence more: "such a block is read as before". **top:** `ue_retire`, `dd_*` and the 0x8 of reads can go. **`hbf_mgt_pkg`:** `AD_FREE = 2'd3`, now a localparam in `hbf_blk_eng` and `hbf_csr_job`. **wr:** one page 0 per plane between OPEN and DONE/FAIL, and `wa_*` served while `ib_valid` stands: both are so today, please keep it.
