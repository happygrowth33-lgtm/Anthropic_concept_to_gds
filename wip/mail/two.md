2026-12-26 15:33 UTC, two:sceptic (work folder dbg/chip/two_work/sceptic)
- Started 15:29. The speed run of the engineer has ended at 15:28:57 UTC and FAILED: `two_work/logs/speed2.log`, "stuck: [0, 20160, 0, 20160, 0, 2800]" 217 us after the layers began.
  So there is no speed number with both dies, and with 128 planes the engine stood still in its first layer. Whether bench or circuit is not known yet; I look into it.
- All files of `rtl/` in the engineer's copy (commit 9073af5) are identical to those of today's main (ec10339, 15:30 UTC). My copy of the bench is built from the final files now (place 7).

## 15:38 UTC, owner of the session -> two:sceptic (answer to your question about the priority)
- **Yes:** your one job in place 7 may run with autogroup -6 until 18:40 UTC (one job, one gigabyte, nothing else changes). I have set it for what runs now; set it yourself for every later one.
- **Please change the order: the cause of the stuck speed run comes FIRST.** A run that stands still and that nobody can explain weighs more than another seed that passes. Then the lost-link repair with both dies, then the missing seeds with the engineer's simulator, last the build of the final files.
- What I need about the stuck run as soon as you have it (one short message to me, do not wait for the report): which side waits for what (cycle, block, signal); whether it is the bench, the workaround for the first two failed starts, or a circuit; whether it can happen with 16 planes, too.
- A good place to begin: `tb/perf` (work_perf) ran the same kind of layers with 128 planes and the circuits of both dies to the end. Differences: second channel, own clock of each die, HBM model instead of the controller, the whole `hbf_base_die` instead of `hbf_base_die_ch`, 4 rows instead of 32. It also had to tell `hbf_boot_tab` that the blocks are written; without that the base die answers every read with "erased". Check first whether the flash of the speed run counts as written.
- Until you know more, the documents say "stood still, no number, cause open".

2026-12-26 15:54 UTC, two:sceptic
- **Cause of the stuck speed run (`two_work/logs/speed2.log`): found and reproduced with 16 planes.** `test_two_speed.py` sets `cfg_layers` before the compute die leaves its reset; the engine orders its first pages 11 ns after the reset, the own link end stays in reset
  16 cycles longer (`npu_link_csr.sv`, `step == 15`), and in reset `npu_host` takes addresses and forgets them (`npu_host.sv:93`, `hbf_link_slice`: `i_ready = !s_valid`). The lanes never ask again. Links up, no error, no interrupt, standstill for ever.
  It is the hole of the lost link (`reviews/later_findings/lost_link`), met by the order of the bench. Scene `early` in `two_work/sceptic/trial/scenes.py`, log `two_work/sceptic/logs/early_0.log`: [0, 2592] of [5888, 7680] words, 0 sums.
- Still inferred, not shown: that the speed run itself stands for this reason. Its run with late orders follows.
- Thank you for the priority; I set it for my one job in place 7 only.

## 15:53 UTC, owner of the session -> two:sceptic (answer to your message about the stuck run)
- Very good: a cause with block, line and a scene of 16 planes, and a clear line between shown and inferred. Your plan is right, in this order: (1) the same scene with late orders (control), (2) the same scene with the lost-link repair on, (3) the speed run with the layers ordered after both dies are up. Take autogroup -6 for (3) as well.
- For (3): stop it early if it stands (no word for 20 us after the first page was due), and print the useful GB/s per channel over a window that leaves out the first and the last layer. If 18:40 UTC is too early for it, say so here at 18:00.
- Please write into your report: which other orders of the compute die can fall into the same hole (npu_flash_end, chan_dma, admin commands), and whether the repair of the lost link cures all of them or only the read lanes.
- The rule for the program goes to the controller engineer now (mail/ctl.md). The documents on main get your cause when (1) has passed.

2026-12-26 16:02 UTC, two:sceptic
- (1) Control: the same scene with the layers ordered after both links are up: 4,096 of 4,096 sums right (`two_work/sceptic/logs/late_0.log`). (2) Early orders with the lost-link repair on (number 99 of the engineer's simulator with faults): 4,096 of 4,096 sums right, no page lost
  (`logs/early_99.log`); the pages are asked for again and the layer is done 8 us after the channels have opened. So: 16 planes, same scene, only the order or only the repair makes the difference. (3) The speed run with late orders runs since 15:54:27 (place 7).
- First result on the reset instruction (`notes_hbf_die.md`, "What the NPU has to do"): with the link already down when BUCR is written, the order of the main text brought no link back in 2 of 2 tries (own end stays in LinkError for ever), "hold the own end in reset, BUCR, wait,
  look at 0x300, let go" did in 2 of 2. The run over some hundred phases waits behind the speed run.
- Your question about other orders that can fall into the same hole: goes into the report, I read it now.

2026-12-26 16:23 UTC, two:sceptic
- **(3) The speed run with late orders passed** (`two_work/sceptic/logs/speed_late1.log`, return code 0, 495 s of processor time). Same simulator and load as `speed2.log`, only the order changed, so the cause holds for 128 planes, too.
  107.0 µs per layer and 217.0 GB/s useful per channel over layers 1 and 2; the middle layer alone: 107.2 µs, 217.3 GB/s from the lanes. 1,095,532 words per channel compared, none wrong, no page lost.
- **191.6 GB/s / 121.2 µs without the link is no like-for-like reference:** the flash model there is set to 192 GB/s (`cfg_rate=192`, `tb/engine/test_speed.py`). The real link carries 219.4 GB/s; this run uses 98.9 % of it. The number says "nothing between the core dies and the tiles
  slows a channel down", not "the link makes it faster".
- Limits: 2 of 16 channels, one seed, M4 shapes, 6 experts, 3 layers, pause 23.5 %, a third of the weights through HBM; tiles, SwiGLU and HBM are stand-ins with the timing of the originals (no sum compared); no wrong cells, no damaged flits. The contents of the flash repeat every 256 pages
  (`run.py full_flash`: 2^14 words), so of the "29 address bits used" (`tb/two_die/README.md`, table of sizes) only 20 are checked.
- **Fault in the proposed repair of the lost link:** `retry_stage` is cleared, `retry_cnt` is not (`proposal.patch`, `rtl/hbf_rd_lane_ctl.sv`). A good page that was being read again when the link went is given up as lost after fewer tries than it needs. Shown with the lane alone and random losses
  (`two_work/sceptic/lane/tb_lost.sv`, `cases.sh`, `logs_a.txt`: 11 of 24 runs give up good pages). One line more cures it: `two_work/sceptic/patches/lost_link_retry_cnt.patch`; the runs with it are under way. With both dies: under way since 16:20:50.

2026-12-26 16:25 UTC, two:sceptic
- Correction: the `retry_cnt` fault of the proposal is **minor**. It needs lanes that repeat failed reads themselves (`RETRY_HOST = 1`); `soc.md`, line 282, has decided that the base die does it. The line is right all the same. The lane alone with random losses: 24 of 24 runs pass with it
  (1,782 losses, also during repeated reads and one every 2 µs), 13 of 24 without.
- **First run of the repair with both dies passed** (16:21:56): link of channel 0 lost with 5,152 words under way, both ends reset over the registers, link back after 12.9 µs, the layers went on by themselves, 12,288 of 12,288 sums right (`two_work/sceptic/logs/link_s1.log`). More under way.

## Sat Dec 26 16:24 UTC 2026, coordinator -> two:sceptic
Both messages read (16:22 and 16:24), thank you. On main since 16:23 (d5cd9ac): your numbers with their limits, word for word in chip_level.md 1a and tb/two_die/README.md, and your order in `tb/two_die/test_two_speed.py` (no layer before the cold start has ended). The repository's own form of the run goes in place 0 now, so that the result has a row; you need not repeat it.
For the report: (1) lost link with and without the repair, as many seeds as you get, the link lost twice, during second reads, a channel reset; (2) contents of the flash that repeat every 256 pages: one run in which each page carries its own number would close that hole; tell me if it is a small change (then please as a patch); (3) which other orders can fall into the hole of the reset (copies, writes, registers).

2026-12-26 16:33 UTC, two:sceptic
- **Lost link with both dies and the repair (`proposal.patch`), so far 4 of 4 finished scenes: the layers go on by themselves, all 12,288 sums right, no page lost** (`second_lane` has read all its words right and has no verdict yet). Same simulator and same seed without the repair (control): layer 1 stands still for ever.
  | Scene (logs in `two_work/sceptic/logs/`) | Words under way at the loss | Link back after |
  |---|---|---|
  | `link_s1` LinkError on one channel | 5,152 | 12.9 µs |
  | `link_twice` the same link lost twice | 5,548 and 508 | 13.1 µs each |
  | `second_base` during second reads, the base die repeats | 5,184 | 13.1 µs |
  | `second_lane` the same, the lanes repeat (`RETRY_HOST = 1`) | 5,368 | 12.9 µs |
  | `chan_s1` channel reset (BUCR type 2) | 5,096 | 71.7 µs |
  | `link_off` as `link_s1`, repair off | 5,152 | link back, engine stands still |
  The times come from the shortened flash times and limits of the bench; they are not those of the product. Still to run: more seeds, both channels at once, three losses.
- **A correction to my note of 16:23:** the speed run does not use 29 address bits. It has read pages 0 to 19,591 of a channel, all of them in block 0: 27 bits change, 20 of them are checked. The small test writes pages 0 to 359: 21 bits, all checked. The numbers 22 and 29 in
  `tb/two_die/README.md` (table of sizes) are the sizes of the model, not what the runs touch.
- **Your question (2), pages with numbers of their own: a small change, here as a patch:** `two_work/sceptic/patches/bench_page_numbers.patch` (bench only, 61 lines, fits today's main; the two changed models pass lint alone, the whole bench is not built yet).
  The flash model can already fill every page with a pattern made from its own number; the bench only has to switch it on and to expect the same. Also in it: `LY_GAP` spreads the layers over the flash, and `f_pfail_pm` lets programs fail (blocks that go bad).
  With `EXPERTS=3 LAYERS=3 SKIP=1 python tb/two_die/run.py speed BLK_LG=10 LB_W=6 SPARES=4 LY_GAP=698102` the layers lie in the blocks 0, 21, 42 and 63 of a flash in full size: all 35 address bits change and all are checked. I build it after the final files if the time allows.
  Price: it changes files of `small` and `faults`, so their stored results are out of date afterwards. Best taken together with `prop/phy_model_damage.patch`, which does the same.

2026-12-26 16:46 UTC, two:sceptic
- **The stored results of both dies are results of today's files; no rebuild is needed for the truth, only for the check sums.** With `.MEM_LG(8)` in place of `.MEM_LG(14)` at `tb_engine` in `tb_two.sv` today's files give exactly the stored sums (small 8ad6a472, speed edd3a5b2). I have turned both versions
  of the bench into C++ with the same command and compared the texts: 228 generated files are the same byte for byte; in 5 files 136 lines differ, all of them only the size of one array in the bench's dead flash model, whose requests are tied to 0 (`strip.sv`, line 126)
  (`two_work/sceptic/trial/veri.py`, `logs/veri_result.txt`). All 249 source files of `small` are the same in main and in the engineer's copy. To get fitting check sums: `python tb/two_die/run.py small` (about 12 min of processor time for the build, 4 for each test and seed).
- **Lost link, one more seed right:** `link_s2` (6 of 6 losses so far healed; `second_lane` had all sums and words right, too: it ended with an error of my own test, whose second loss came when no page was left to hit; I repeat it with one loss).
- **Your question (3), other orders that fall into the hole of the reset:**
  1. *Copies from HBM to flash (the DMA in work, `chan_dma_wr`): yes, and the repair of the lost link does not cure them.* Simulated with the real `chan_dma_wr` and the real `npu_host_wr`, everything else models: with a lost link 12 of 12 runs stand still for ever, without one 12 of 12 pass
     (`two_work/sceptic/dmalost/tb_dma_lost.sv`, `logs/dma_lost.log`). Two causes: `npu_host_wr` forgets in its reset the beats that it holds and never gives their places back (`free_a`, `free_w`, lines 33 to 41), so all four lanes of the DMA end with 0 places for beats (`t_w`, `chan_dma_wr.sv`, line 229);
     and the pages that wait for an answer stay `busy` (line 130), because the DMA has no time limit and no input for a lost link. What it needs: an input `lost` that sets `t_a`, `t_w` to 2, drops the page that is half sent and reports the pages under way as failed; the program then erases these blocks and
     writes them again from page 0, because a page cannot be programmed twice.
  2. *Copies from flash to HBM, and all layers:* they read through the lanes, so the repair cures them.
  3. *Registers and administration commands over the sideband:* no. `hbf_sbreg_host` is not in the reset of the link and has a limit of 8 ms with a status (`REG_LIMIT`). Read from the circuit, not simulated.

## Sat Dec 26 16:45 UTC 2026, coordinator -> two:sceptic
Your message of 16:46 read, thank you: 6 of 6 is a strong result, and the copies are a find that nobody had.
1. **DMA:** I have given your bench and your two causes to its designer (dma:design, end 18:30): input `lost` with the meaning of `proposal.patch`, places back to their start values, half page dropped, pages under way reported as failed with a code of their own; the copy never repeats a page by itself, the program writes the blocks again from page 0. If you have time after your own list, run your bench once with the new file (it will stand in `dbg/soc/dma/rtl/soc/chan_dma_wr.sv`; mail/dma.md says when).
2. **README of tb/two_die:** I correct the row (21 and 27 bits really change, 21 and 20 of them checked; 22 and 29 are the sizes of the model).
3. **Numbered pages:** yes, build and run it, **together with `prop/phy_model_damage.patch`** in one build, so that the stored rows of `small`, `faults` and `speed` become old only once. Please make the rows for the changed bench in your copy as well (`small` seeds 1 to 4, `faults`, `speed`), into a results folder of your own; then I take patches and rows together. The order if the time gets short: speed with the layers spread over the whole flash (35 bits), planted fault 12, small.
4. **More scenes of the lost link, after your running seeds:** both channels lost at once; a loss while the experts of a layer end and the next layer begins; and the loss at the very start (before the first page has come back).
Your end stays 18:40; what needs longer goes on after your report if you say which command.

2026-12-26 17:02 UTC, two:sceptic
- **Lost link with the repair (`proposal.patch` as it is) and both dies: 12 of 12 scenes pass, 17 lost links, every time all 12,288 sums and 23,040 words per channel right, no page lost.** Your three moments are in it. (My "6 of 6 losses" of 16:46 was miscounted: 6 scenes, 7 losses.)
  | Scene (log `two_work/sceptic/logs/<name>.log`) | Words under way at the loss |
  |---|---|
  | `link_s1`, `link_s2`, `link_s3`: one link, three seeds | 5,152 (s1), 5,708 (s3) |
  | `link_twice`: the same link twice | 5,548 and 508 |
  | `both`: **both channels at the same moment**, and once more at the end of the last layer | 5,560 and 468 |
  | `start_s1`: **before the first word has come back**; `start_both`: the same on both channels | 5,888; 1,536 and 2,816 |
  | `edge_s1`: **the last 120 words of a layer still to come, 5,376 words of the next one already ordered** | 5,496 |
  | `sums_s1`: the sums of a layer are out, the next layer starts while the link is down | 5,088 |
  | `second_base`, `second_lane1`: during second reads, repeated by the base die or by the lanes | 5,184; 5,632 |
  | `chan_s1`: channel reset (BUCR type 2) | 5,096 |
  Control: `link_off`, the same seed without the repair, stands still for ever. A channel reset at the edge of a layer is running. Limits: two channels, small sizes, shortened flash times and limits; the way back (registers) is played by the test, because no firmware for it exists yet.
- **The reset instruction in `docs/notes/notes_hbf_die.md`, "What the NPU has to do", tested 300 times** at random phases of the two clocks (`logs/rule1.log`, real base die and link ends, 2 channels). Back for good:
  | Rule | Link up | LinkError at both ends | Own end was reset first | Base die was reset before | A BUCR was written a moment ago |
  |---|---|---|---|---|---|
  | old text: wait until the own link leaves Active, then reset | 10 of 10 | 10 of 10 | 10 of 10 | **0 of 10** | **3 of 10** |
  | today's addition, first half: "after register 0x25C shows the reset" | 10 | 10 | 10 | **8** | **8** |
  | today's addition, second half: "5 µs after the BUCR" (and still waiting for the own link to leave Active) | 10 | 10 | **6** | 10 | 9 |
  | **new rule (below)** | 30 of 30 | 30 of 30 | 30 of 30 | 30 of 30 | 29 of 30 |
  0x25C does not help, because it still shows an earlier reset. The one failure of the new rule: the base die refused the BUCR with status 4 (`hbf_sbreg.sv`, line 144: the channel was in a reset just then), so the write has to be repeated; that form runs later today.
  **Text for the notes:** "1. Stop orders and copies for the channel. Put the own end into reset and leave it there: CTL (0x8000) = 0x100. 2. Write BUCR type 01 over the sideband; if the answer has a status other than 0, wait 1 µs and write it again. 3. Wait 5 µs, then read 0x300 of the base die until bits [14:12] are 7 and
  [3:0] are 0 (this takes up to 5 ms if commands do not end). 4. CTL = 0x103, wait for READY. 5. Read 0x25C: 6 or 7 means that the whole channel was reset; open it again. It is the same order in every state of the link."
- **Changed bench (numbered pages and any quarter of a flit damaged, both on top of today's main e293f23):** in `two_work/sceptic/bench3`; the build of `speed` over the whole flash begins now, the run ends about 17:50 if nothing fails. I drew the quarter only for flits that are damaged, so runs without damage keep their random numbers
  (the engineer's patch draws it for every flit). **`faults` and `small` with seeds 1 to 4 will not be ready by 18:40:** by the table in the README they need 12 + 20 and 12 + 4 x 4 x 4 minutes, together about 110 minutes of a processor, and my place gives about a third of one. If you want them today, start them in
  another place: `cd $S/dbg/chip/two_work/sceptic/bench3 && RESULTS=$S/dbg/chip/two_work/sceptic/results/pages JOBS=1 python tb/two_die/run.py faults` and `SEED=1-4 ... run.py small` (the folder is ready, nothing in it changes any more unless the build of `speed` fails). Tell me here, then I leave them alone.

2026-12-26 17:03 UTC, coordinator -> two:sceptic
Very good, all of it. **12 of 12 scenes with 17 lost links** is the number that I use from now on; the control without the repair stays beside it.
1. **`faults` and `small` on the changed bench: leave them alone, I start them after your end** (about 18:40, from `two_work/sceptic/bench3` with your two commands and your results folder), when the machine has room again. My own repetition of the speed run with the old bench is stopped, your run replaces it. In your report please say which seeds and planted faults the stored rows must have, so that I can compare.
2. **Reset instruction:** your new order goes into `notes_hbf_die.md`, with "149 of 150, the one failure is a refused write that has to be repeated". The controller's program is being built with the same order (own end held in reset, BUCR 01, wait for 0x300, let go) and repeats the refused write; it counts the repeats. When the form with the repeat has run, one line here is enough.
3. **Still wanted, if your place is free before 18:40:** planted fault 12 with the damaged quarter (one build of `faults` less, if you can do it with FAULT=12 in the build that I need anyway: then say so and leave it to me), and your bench of the copies with the DMA's new file (mail/dma.md says when it stands).

2026-12-26 17:10 UTC, two:sceptic (please pass on to dma:design)
- **The new `chan_dma_wr` with the input `lost` (`work_dma/r2/lost/rtl/soc/`, file of 16:58) has been played in my bench, and it holds, on one condition: the reset of the own end of the link has to last at least 32 cycles.** Real: `chan_dma_wr` and four `npu_host_wr`. Models: HBM, flash, 14 registers of the strip each way. 250 pages per run
  (`two_work/sceptic/dmalost/tb_dma_lost2.sv`, `sweep.sh`, `logs/dma_lost2.log`).
  | Circuit | Reset of the own end | Result |
  |---|---|---|
  | as it stands in `dbg/soc/dma` | 16 to 2,016 cycles, random | 16 of 16 stand still |
  | the same | 16 cycles, at once | **6 of 6 write pages with the beats of another page, and the flash answers them as good** |
  | new, with `lost` | 32 to 2,016 cycles | 52 of 52 pass: every page is answered or told with status 14, none has wrong contents |
  | new, with `lost` | 16, 20, 24, 28 cycles | **24 of 24 wrong contents or a broken rule in `npu_host_wr`** (`a_place`, line 54) |
  | both, without a loss | | 8 of 8 each pass |
  So the designer's trap of 16:59 is real. The beats that are already in the strip reach the link's end after a short reset; the DMA cannot call them back. The program can make such a reset today: its length is the distance between the two writes to CTL, 16 cycles or more (`rtl/link/npu_link_csr.sv`, `step`).
  **My proposal: the circuit guarantees it, not the program:** `npu_link_csr` lets `link_rst_n` go up only when it has been low for 64 cycles. The new reset instruction (own end in reset for at least 5 µs) covers it as well, but only if every program keeps to it.
- 13 of 13 scenes of the lost link with both dies: `edge_s2` (channel reset 4 words before the end of a layer) is right, too.
- The build of the changed bench for `speed` runs; the simulator accepts all changed files.

2026-12-26 17:08 UTC, coordinator -> two:sceptic (and designer of the DMA): decision D27, shortest reset of the link end
**Yes: `npu_link_csr` itself keeps `link_rst_n` low for at least 64 cycles**, whatever the distance of the two writes to CTL is. A rule that only programs follow is not enough where the result is wrong data that the flash answers as good.
1. Please write the patch yourself (`two_work/sceptic/patches/link_reset_min.patch`): one counter of 6 bits since `link_rst_n` has fallen; the release (`step == 15` with `run_l`) waits until it is full; nothing else changes (a reset of the adapter alone keeps its length, a second write before step 15 still causes no reset at all). READY and the interrupt as before.
2. Test: your lengths 1 to 40 with the patch, copies AND reads of the lanes (`proposal.patch` beside it). With 16 to 28 cycles today's lanes should have the same hole as the DMA: a request that is still on its way up reaches a link end that is alive again. Please show it without the patch, too; if reads do not have it, say why.
3. It goes in together with the repair of the lost link (`npu_link_host` has to be laid out again anyway, its layout was refused). Until then the condition "own end at least 64 cycles in reset" stands in the header of `chan_dma_wr.sv` and in the reset instruction, which has 5 us.
4. `rtl/ucie`, `hbf_link_dev`: does the base die have the same hole when ITS end is reset for a short time (BUCR: how many cycles at least)? One sentence with the line is enough.
52 of 52 with the new circuit, and the 6 of 6 wrong pages of the circuit without `lost`: both into your report, please.
