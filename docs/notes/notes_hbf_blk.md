> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block management of a channel: `hbf_blk` (+ `hbf_blk_*`) and `hbf_cmd` (owner blk) - WORK IN PROGRESS, ports are published

## Interface: what differs from hbf_die.md 3.2 / 3.3 (port lists: headers of rtl/hbf/hbf_blk.sv, hbf_cmd.sv)
1. **New between the two:** `ev_ready[2]`: a read is never lost in the counters.
2. **To wr (errata 3): `ib_valid ib_ready ib_block[LB_W+PL_LG]`** from hbf_blk: the contents of this block of the host are gone (Secure Erase, zone swap). Drop its waiting units, answer them, send
   `inv_block`, then `ib_ready`. The table has changed before `ib_valid` rises. The job ends (`ad_done`) only after the last `ib_ready`. Go on serving `wa_*` while `ib_valid` stands, or both wait for each other.
   **To top:** `inv_block` must also spoil a page of the block that is on its way from the array into a buffer.
3. **To csr:** `bq_*` as wanted. `ad_dop[2]` = op of the job that `ad_done` belongs to: the others are taken while an AD_ERASE runs (errata 4), except in its first part (at most some 100 us). `ad_op` 3 = your AD_FREE (K10).
   `ad_status`: 1 no such zone, 2 a block could not be erased and is out of use now, 3 only blocks that were out of use before could not be erased, 4 cut short by `ad_stop` (`ad_left` says how much is missing).
4. **To boot:** `idle` of hbf_blk and of hbf_cmd belong into `quiet`. Blocks nobody points to become free in `walk`, whatever their state says; `walk` also repairs the rest of what a reset left behind (below).
   **Wrong in hbf_boot_tab.sv (seen 04:10):** an entry with `failed` = 1 may well point to a block in state PB_BAD: that is how a failed program is kept until page 0 comes again (errata 6), its pages below `next` are still read from there. FIX takes such an entry
   for broken (`p_free <= good[m_phys] && ...`), blanks it, and two of them in a plane count as "the RAM has lost its contents": a warm reset after two failed programs would give up all data of the channel. Please let `failed` entries point to bad blocks.
5. **To die:** the reset of a channel has to fall in step with its clock (one flip-flop), or the RAM word that is being written may be torn.
6. **New 25 Dec 04:20 (errata K7, K10, K4, 12, R3), ports of hbf_blk:** `ue_page[2][23]` instead of `ue_block` (top). Input `ad_stop` = `stop_req` (top): a running AD_ERASE ends after the erases under way. After AD_SWAP both zones are BLANK, also a block whose partner is retired.
   Output pulse `tab_dirty` (boot): a block has become bad or retired. **`tb_*` reads are answered while own = 0, too** (one table entry each, some hundred cycles at worst): read the two bitmaps that way; writes still need own = 1.
   **hbf_cmd:** `bc_*` (PROG, ERASE) and `bi_*` go through while own = 0 wherever the write path leaves a cycle free; new output `bi_ready[2]` (1 while own = 1): a beat counts only with it. No reads (`bd_*`, SENSE) while own = 0.
   What is missing for "one page while run = 1" is that the write path lends the plane. Proposal to wr and boot: `lp_req, lp_plane[PL_LG] -> lp_gnt`; the write path treats it like a unit that does nothing: `wr_busy` up, `rd_lat` low,
   `lp_gnt` = 1 until `lp_req` falls. Boot then sends its 32 beats and PROG through hbf_cmd and looks at `np_idle_o`/`np_fail` of that plane.

## What the write path has to keep to
- Order per page: OPEN -> (erase if `wa_erase`) -> program -> DONE or FAIL. **At most one page 0 per plane between OPEN and DONE/FAIL** (a second one is answered with 0x4), one page per block.
- Keep the plane (`wr_busy`) until DONE has been answered, then take the page (page 0: the block) out of the read buffers: a sense looks the table up when it is sent.
- Any answer but 0 to OPEN or ERFAIL ends the unit: hand `wa_status`/`wa_info` to the host. After a page 0 that was not opened only page 0 may follow (0x6/2), the old contents stay readable.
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

`over` is set by a read beyond the limit, cleared when nothing is read from the old block any more. Physical blocks: FREE -> USED (chosen) -> FREE or BAD (released); any -> BAD (program or
erase failed, given up by a read). Bad is final. "Weak" = `cfg_lost_limit` lost pages: read as before, but bad once it is released or rewritten. An erase cycle is counted when it is decided.
"spare" of a plane = physical blocks that are not bad - blocks of the host that are not retired (4 when new, 0: the next failure costs capacity).

| event | from | to, and what else happens | answer |
|---|---|---|---|
| ASK p | RETIRED / FAILED, p > 0 / else | - | 0x1 / 0x6.2 / 0 with next (0 while page 0 is on its way) |
| OPEN p > 0 | FILLED, REWRITE, p = next | PROGRAM | 0, phys |
| | p != next / FAILED / RETIRED | - | 0x6.1 / 0x6.2 / 0x1 |
| OPEN 0 | WLS = 10b, no KEEP wanted, own block healthy | IN PLACE, a second block (REWRITE) is released | 0, phys, erase |
| | a free block | MOVING to the free block with the fewest erase cycles | 0, new, erase |
| | none free, REWRITE or FAILED with a healthy `old` | gives up `old` and MOVES there; pages >= next: erased page | 0, old, erase |
| | none free, own block healthy | IN PLACE (KEEP is off for this time: event EV_SPARE.1) | 0, phys, erase |
| | none free, own block bad, spare >= 0 (others hold two blocks) | failed = 1, else as before | 0x4: later again |
| | none free, own block bad, spare < 0 | RETIRED, event | 0x8.1, then 0x1 |
| DONE p > 0 | PROGRAM | FILLED / REWRITE, next = p+1; last page of a REWRITE: FILLED, `old` released | 0 |
| DONE 0 | MOVING | KEEP wanted and there were contents: REWRITE, next = 1; else FILLED, next = 1, what it had is released; reads = 0 | 0 |
| | IN PLACE | FILLED, next = 1, reads = 0 | 0 |
| FAIL p | PROGRAM / MOVING / IN PLACE | FAILED; the block that was programmed is BAD; MOVING: old contents as before OPEN | 0x7 |
| ERFAIL | MOVING, IN PLACE | that block is BAD, then as OPEN 0 | as OPEN 0 |
| lost page, few reads | any with a healthy block | lost + 1 for the block the page is read from | ue_retire = 0 |
| | at rest, limit reached and spare <= 0 | RETIRED, block BAD, event | ue_retire = 1 |
| swap of zones | both at rest | both BLANK, each with the physical block of the other one, `old` released, `ib_*`. If one is RETIRED the other one is BLANK and keeps its block. Waits for PROGRAM, MOVING, IN PLACE | ad_done |
| AD_FREE | REWRITE, at rest | FILLED (or FAILED), `old` released, `ib_*`: nothing is left behind `next` | ad_done |
| Secure Erase | all but RETIRED, at rest | 1. every block of the zones: BLANK, `old` released, `ib_*`. 2. every plane by itself: erase what is free or stale, and what was used and is bad | ad_done |
| | a page 0 that comes meanwhile | as always, but the block that is being erased is not chosen | |
| reset, then walk | PROGRAM, MOVING, IN PLACE | FAILED, contents as in the row of the state; the new block of MOVING is FREE | - |
| | swap cut in two (two entries with one number) | the one with the higher number: BLANK + failed without a block (127), finds one at its next page 0 | - |

KEEP: the entry can only name two blocks. When a rewrite that failed starts again, pages 1.. come from `old` again once the new page 0 is in the array (errata 6).
