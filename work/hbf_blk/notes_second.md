
## How to run, and what it proves (`export PATH=$S/eda/bin:$PATH`)
`python tb/hbf_blk/run.py <kind> PL_LG=..`, results in `results/hbf_blk_*.json`; `run.py stale` lists stored results that belong to older files. **blk**: @N_BLK@ tests of `hbf_blk` against `model.py`, a model of the tables written from the brief and the specification (by the same author as the RTL); 16 planes, 8 + 2 blocks, 8 pages. The bench looks at every cycle: each look-up (flags; both core-die channels) has to give the
entry before or after a change, each answer, event, release, erase and statistic what the model says; in quiet moments all tables are read by way of `tb_*` and compared. Settings change in any cycle; each decision is judged by what the engine sees in its own. **cmd**: @N_CMD@ tests of `hbf_cmd` with the pin registers and the core-die model `tb/hbf_boot/nand_full.sv`.
**reset**: a reset in every step of the engine; walks over arbitrary tables that more resets cut short in every step, and the last one has to leave what a single one would. **size**: full size, how long everything takes. **wear**: 10^5 rewrites. `COVER=1` in front of a run: which lines and branches it reaches. `python tb/hbf_blk/mutate.py`: planted bugs. `python tb/hbf_blk/synth.py`: synthesis.

## Results
@TESTS@
@READ@**A fault of the design, found and repaired today** (kind `reset`, seed 3): a Secure Erase of a zone that does not exist, as the first one after the start or after one that a reset had ended, could erase a block that nobody could read, and answered before that erase was over. No data were at risk.
@SAME@ Tests `erase_of_no_zone` and `reset`, one planted bug.
**Three faults of the bench, found today:** (1) "resets, seed 7": reads on their way to the counters were judged by a limit that had just changed. (2) A reset that is low from time 0 has no falling edge: registers kept random contents until the first clock edge; `start.py` gives it one. The same start
(`began`) stands in ten benches of others: harmless unless something of theirs looks before that edge. (3) The model took the erase of an old block without contents for a mistake while page 0 was on its way to another one (`any_mix`, seed 11). Test `old_block_is_erased_meanwhile`; both real dangers beside it are planted and caught.
**Outside review** (1.1 block side, 1.9, 1.10, 1.11, 1.15): four were right for the state of 05:34 and had been repaired by 07:19, 1.9 is no fault. Reasons, tests, planted faults: `$S/pr1/answers/blk.json`; tests `page_0_refused`, `two_lost_pages`, `limit_lowered`, `jobs`.

## Times at full size, in cycles of 1 ns
@TIMES@

## Wear levelling (10^5 rewrites, 16 planes, 64 + 4 blocks; all 1,088 counters equal to the rule in Python)
@WEAR@

## Synthesis
@SYNTH@

## Memories and macros: 876,288 bits per channel
All with 1 read + 1 write port, a read takes 1 cycle, no bit enables, never the same word read and written in a cycle. Contents survive every reset but a loss of power. Per core-die channel: `u_map` 4,096 x 31 (entries of the host's blocks), and as copies for
the look-ups alone `u_fl` 4,096 x 3 (flags) and `u_mpl` 4,096 x 26 (both numbers, `next`); `u_pst` 4,096 + 512 words x 21 (state, lost pages, erase counter of the physical blocks; the 512 for the spare ones), `u_rdc` as many x 20 (their read counters).
Once: `u_plr` 128 x 54, what is kept per plane (page 0 under way, Secure Erase, spare blocks, last lost page).
**One macro:** `hbf_blk` with its memories (146.88 x 518.4 um, 15 memory macros in the layout). `hbf_cmd` is none: it stands with the data path of the writes beside the pins of the core dies.
Paths from an input through logic to an output of `hbf_blk`: `own` -> `wb_ready`, `tb_ready`; `ad_op` -> `ad_ready`; `walk`, `tb_valid`, `bm_req`, `bq_req` -> `tb_ready` (for a user that waits anyway). `hbf_cmd`: `own` -> all four `*_ready`, `wc_valid` -> `bc_ready`,
`wi_valid` -> `bi_ready`: hbf_boot sees in the same cycle that the write path goes first.

## Open points
1. @OPEN0@
2. The base die levels the wear only among blocks that are written. A block that is never written again keeps its physical block at a low count; moving it would take a copy inside the die, which the specification leaves to the host (ADMIN 0x08).
3. A lost page is recognised only if it is the last one counted in its plane: two lost pages of a plane read in turns count every time, and every start counts them once more. A count too many costs the block at its next page 0, never any data.
4. A reset loses reads on their way to the counters (at most 7 per core-die channel), a lost page on its way, and the marks "erased by a Secure Erase and not used since" (the next one erases those blocks once more). `ad_left` has no reset: an arbitrary number from power-up to the first Secure Erase (JOB.LEFT; JOB.SE = 0 tells it). Old values in the other registers without a reset do no harm: with random contents in all 105 of them during every reset (`$S/work_hbf_blk/scramble.py`, a scratch copy) 15 of 15 test runs pass; with the file from before the repair above `erase_of_no_zone` fails 3 of 3 times.
5. No parity or error correction on the tables: a flipped bit in an entry sends reads to a wrong block with a good status, and the scrambling does not notice it (it depends on page and plane only). One parity bit per word would cost 43,136 bits (4.9 %, calculated).
6. Random traffic and resets run at small sizes (16 planes x 8 + 2 blocks x 8 pages; 32 x 16 + 3 x 16), the full size only in the tests of `size` and in four of `hbf_cmd`.
7. `hbf_cmd`: a plane whose `np_idle` never falls after a command (a broken core die) keeps `idle`, and with it `quiet`, at 0 until OP_RESET or a reset. **The chip gets another form of the file** (frozen common set, 2f098b04): MR_LAT = cycles from `mp_valid` to `mr_phys`, one data bus for both core-die channels; read through, the same cycle by cycle at MR_LAT = 2, one run of its 8 tests (all passed); the runs and planted bugs above belong to the older form.

## Wishes to the others
**csr:** text of BLKCFG.LOST_LIMIT, half a sentence more: "such a block is read as before". **top:** `ue_retire`, `dd_*` and the 0x8 of reads can go. **`hbf_mgt_pkg`:** `AD_FREE = 2'd3`, now a localparam in `hbf_blk_eng` and `hbf_csr_job`. **wr:** one page 0 per plane between OPEN and DONE/FAIL, and `wa_*` served while `ib_valid` stands: both are so today, please keep it.
