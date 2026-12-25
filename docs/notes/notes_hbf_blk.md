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
| Secure Erase | all but RETIRED, at rest | 1. every block of the zones: BLANK, `old` released, `ib_*`. 2. every plane by itself: erase every block that may hold data nobody can read any more: free, blank, bad ones that were good once. What was erased this way and not used since is left alone the next time (the mark is lost at a reset: then all of them once more) | ad_done |
| | a page 0 that comes meanwhile | as always, but the block that is being erased is not chosen | |
| reset, then walk | PROGRAM, MOVING, IN PLACE | FAILED, contents as in the row of the state; the new block of MOVING is FREE | - |
| | swap cut in two (two entries with one number) | the one with the higher number: BLANK + failed without a block (127), finds one at its next page 0 | - |

KEEP is for writing the **same** contents again, a refresh (errata 06:37, data 2). The entry can only name two blocks: when a rewrite starts again at page 0, for whatever reason, pages 1.. show the contents from before the rewrite as soon as the new page 0 is in the array,
also those that had been answered as written. With new contents a host has to read what it still needs before it writes page 0 again. KEEP wins over WLS = 10b (errata K2).
What is atomic: every step changes the entry of the host's block in one cycle; what a reset leaves behind are blocks nobody points to, and the walk sets them free.
Who wins: look-ups have RAMs with a read port of their own (copies of the bits they need), so they never wait and never disturb the engine; one bank per core-die channel. Read counters: read, +1, write back, one event per cycle and channel; the engine gets their RAM when nothing is under way.
Engine: lost pages first, then the write path and all others in turn. Choice of a block: a look at all 68 blocks of the plane, one per cycle.
