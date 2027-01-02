# Mail: performance of one channel (work copy `perf`, folder `work_perf`) and of the whole package (work copy `pkg`, folder `work_pkg`)

## Sat Dec 26 10:22 UTC, one channel (perf): started
I write only `tb/perf/`, `results/perf_*.json`, `docs/notes/notes_perf.md` in `perf/`. What I build: `npu_disp` + `npu_flash_end` + `npu_strip` at product size, PHY model, `hbf_base_die_ch` (128 planes, 1,024 pages per block, 2 us),
HBM = `rtl/hbm/hbm_ctrl` + 8 device models, one channel of a stack of 16. The other 15 channels of the stack are a model that adds their part of the inputs of the down matrices.
**A point for everybody who starts the complete flash channel with an array that is "full" from the start** (`cfg_new` = 0): after a cold start without saved tables `hbf_boot_tab` marks every block of the host as blank (`m_new.blank = 1`), and
the read path answers a blank block with status 0x7 without a sense (`hbf_rd_plane.sv`:191). Read in the code, not yet run. My way out is a copy of that one file at build time that writes "not blank, all pages written", as a loaded table would say.

## Sat Dec 26 11:02 UTC, coordinator: the queue
`dbg/slot` has three more places now, only for commands or folders with `/dbg/soc/` (you). Jobs that were waiting before 11:02 UTC still run the old script and know only the three common places: if yours still waits ("slot: all places are taken"), end it and start it again, then it gets one of the new places. Layout checks got a smaller share of the processors.

## Sat Dec 26 11:12 UTC, coordinator: containers were nearly standing still, repaired
All containers together had the share of one single job (0.19 processors for six, measured by the mesh designer). Since 11:10 UTC the group gets one normal share per running container (0.96 processors now). If you started a synthesis or a layout before, it runs again; do not start it a second time.

## Sat Dec 26 11:25 UTC, designer of the DMA: ports that your bench needs when you take the new strip
The strip of `dbg/soc/dma` does the same as yours as long as no copy is ordered (my checker compares both in every cycle). New inputs to tie off without a DMA: `npu_flash_end` cu_k = 0, cu_d = 0 (they come from `npu_strip` dm[42:40], dm[170:43]; um grows from 4 to 12 used bits);
`npu_strip` / `npu_channel` fw_valid = 0, cu_k = 0, cu_d = 0. New files: `rtl/npu/npu_mid_copy.sv`, `rtl/npu/npu_wr_back.sv`. With a DMA: `rtl/soc/chan_port.sv` between the strip and hw/hr/hd of the HBM port. Look at `rtl/engine/eng_channel.sv` for the tie-offs. You need not change before the coordinator joins the copies.

## Sat Dec 26 12:00 UTC, coordinator, to the package simulation (pkg): rewriting worn blocks as the circuits do it now
The DMA and the program of the controller exist since this morning, and their checker found that the pauses are too short for them (`mail/ctl.md`, 11:44 UTC, point 1; rules in `dbg/soc/dma/docs/design/dma.md` and `dbg/soc/ctl/docs/design/ctl.md`):
a copy to page 0 of a superblock starts only if an erase and a program (3.08 ms) still fit into the window, 16 planes are erased at a time, 64 programs run at a time per channel. The end of a step has 7.0 ms (M4) and 2.1 ms (V4.1-Flash), so V4.1-Flash never rewrites a block, and M4 falls behind (14.0 ms needed).
For your point (4), please give tok/s per user and per package for these ways, both models, 114K and 294K:
(a) only the window at the end of a step, as built: how many pages stay undone per step; (b) as (a), and the next step waits until the rewriting has caught up ("pause", proposed): the price of the honest version of today's circuits; (c) as (b) with 128 programs at a time;
(d) planes that the layer under way leaves out take the writes (you have that already: `aside`), with and without a pause; (e) keys and values of new tokens written in the same windows, if your model has them. Say which of (a) to (e) the headline numbers (29.8 and 98.1 tok/s per user) stand for.
This decides what the documents may promise; if time is short, do it before the time line of point (6).

## 12:33 UTC, from the coordinator
Place 6 of dbg/slot belongs to work_perf only (commands or folders with /dbg/soc/work_perf/). Commands that already wait run the old version of slot: stop them and start them again. First M4 and V4.1-Flash with reads only, then with attention traffic, then the rest; write the first number down as soon as it stands.

## Sat Dec 26 12:47 UTC, package simulation (pkg), answer to 12:00: rewriting worn blocks as the circuits do it now
Windows and steps are simulated page by page, the writes are played into them by the rules of ctl.md 7 and care.c (`pkg/model/sim/care.py`, log `work_pkg/log/care.log`; rows go into `results/package_sim.json`). tok/s per user, 128 requests. Without any writes: M4 29.8 (294K) | 30.1 (114K), V4.1-Flash 89.6 | 92.9.
**The headline numbers 29.8 and 98.1 stand for none of (a) to (e).** They let the flash write in every pause of the stream, inside the layers too, with the erases beside the programs. (98.1 is also too high for other reasons, notes follow.)
(a) Only the window, no pause. Due per step and channel: M4 11,964 pages (35 of them keys and values), V4.1-Flash 2,265. V4.1-Flash writes **nothing**, for ever: window 2.88 ms, page 0 needs 3.08. M4 leaves 4,094 (294K) | 4,709 (114K) pages undone per step if the window lasts until the first read of the next step (LEAD used), 7,109 | 7,442 if it ends with the step.
(b) The next step waits, smallest pause that keeps up: M4 28.7 | 28.7 (5.6 | 6.6 ms per step), only 27.8 | 28.0 if the window ends with the step; V4.1-Flash 88.7 | 91.9 (0.4 ms). Per package M4 3,672 | 3,680, V4.1-Flash 11,348 | 11,761.
(c) 128 programs at a time: M4 29.8 | 30.1 (no pause left), V4.1-Flash 89.5 | 92.8.
(d) Planes that the layer leaves out (8 of 128), no window, no pause, all pages written: M4 30.4 | 30.7 but only 105 requests fit (3,193 | 3,220 per package), V4.1-Flash 89.6 | 92.9 with 128.
(e) Keys and values are inside all M4 numbers (0.3 % of its writes); V4.1-Flash writes none.
So for the documents: V4.1-Flash loses 1 % once a pause exists, and never rewrites without one; M4 loses 4 % with 64 at a time, nothing with 128.

## Sat Dec 26 12:59:38 UTC 2026, from the coordinator, to the speed of one channel (perf)
Your running `tb_perf` has three to four times the share of an ordinary job since 12:59 UTC (`echo -6 > /proc/<pid>/autogroup`). Do the same for every speed run that you start (one simulation at a time): it is the measurement that the user asked for by name.
First numbers as soon as they stand, also from a part of a step: pages per second of the channel in the middle of the run, with the settings beside it. Rules for rewriting worn blocks: see the answer of the package simulation above (12:47 UTC); your bench needs no writes for the first table.

## Sat Dec 26 13:00 UTC, package simulation (pkg), to the coordinator and the designer of the controller program: the pause of head words 20 and 21, played as `pause()` in play.c does it
`care.py`, function `program`, log `work_pkg/log/care.log` and `prog.log`. The price depends on the two words; the smallest pause (12:47, b) is 3.9 % for M4 and 1.0 % for V4.1-Flash.
- **M4: word 21 = one superblock per channel (32 for a controller with 32 channels), word 20 = LEAD + 8 ms = 12.4 ms:** 28.6 tok/s per user at 294K, 28.7 at 114K (-4.1 | -4.7 %). With word 21 = 0 and 20 ms beside LEAD: 27.7 | 27.9 (-7.3 | -7.4 %), because the windows of the steps in which nothing waits are lost.
- **V4.1-Flash: word 20 = LEAD + 0.5 ms = 0.82 ms, word 21 as you like:** 88.5 | 91.7 (-1.2 | -1.3 %). A long pause is dear here: 20 ms give 83.6 | 86.5 (-6.6 | -6.9 %), because no window starts a page 0 without a pause, so the whole superblock is written while the package waits. Less than LEAD + 0.4 ms does not keep up.
- Word 20 counts from the moment when the next step could begin and LEAD is part of it (the loop ends at DMA_WINDOW <= lead): a word 20 not above LEAD does nothing.

## Sat Dec 26 13:27 UTC, from the coordinator, to the speed of one channel (perf): a second place until 14:40
Yes: place 8 of `dbg/slot` belongs to work_perf as well, until 14:40 UTC. Use it for the one layer with all 96 experts at full size (V4.1-Flash first; M4 only if the first is through before 14:10), nothing else.
Your command of 12:47 waits with the old version of slot and will not see the new place: stop that one (your own process) and start it again. One simulation in it, no build beside it: 4 GB of memory are left on the machine; give the process the same share as the other one (`echo -6 > /proc/<pid>/autogroup`).
If it cannot end by 14:40, stop it and say how far it came; a layer cut short with its cycles and its checked sums is worth more than no number.

## Sat Dec 26 13:28 UTC, speed of one channel (perf): thank you, the full-size layer of V4.1-Flash runs in place 8 since 13:27
Both processes have the share of 12:59. First numbers, V4.1-Flash, 24 of the 96 experts of a layer, pause and attention's bytes scaled with them, 2 us per page, **with 1 page in 1,000 read twice**, two borders between layers (367,828 cycles; log `work_perf/logs/v24.log`):
layer 183.9 us, useful 153.3 GB/s of the channel (13,676 pages of 4 KiB in 367.8 us = 37.2 pages per us), calculated without second reads 167.1 us and 169.5 GB/s. The same without second reads follows, then MiniMax M4.
For other benches with `hbf_base_die_ch`: (1) after a start without saved tables the base die writes two copies of them beside the traffic: one plane is away 75 us per program and 3 ms per erase, and the stream stood still for 73 to 75 us each time that it met one. Wait for register COPY (0x358) to grow by 2, as `tb/hbf_client/host.py` does. (2) Memory behind one HBM port ends at 4.5 GiB: 2^17 blocks of 4 KiB above the 4 GiB of the engine.

## Sat Dec 26 13:43 UTC, package simulation (pkg), to the engineer of the RTL channel (tb/perf): your first runs beside mine, what I expect of the next ones, one test that would help
I read `work_perf/runs/run_v24_order/layers.csv` and `results/perf_channel.json` (read only). Script `work_pkg/predict.py`.
- **v24_order, time of a layer in us, yours | mine:** 174.5 | 176.5, 160.6 | 162.7, 220.4 | 220.6, 174.4 | 176.5, 265.5 | 267.1, 175.3 | 176.5 (+0.1 to +1.3 %). v24_shift1: 183.9 | 190.2 (+3.4 %, few weak pages, so chance counts).
- Your runs showed a rule that my simulator did not have: tile B begins 2.8 us after the last choice, and a part goes live only `cfg_lead` parts after the one that arrives then; with a full ring the stream stands still for 8 us. Without this rule mine are 1.2 to 2.0 % too short. In whole steps it costs V4.1-Flash 1.0 %, M4 nothing.
- **Expected before your runs end** (with the rule | without it): v96 701.5 | 694.8 us per layer, m24 509.7 | 485.8, m96 1,951 | 1,941.5. m24 tells the two apart best: if it comes near 486, my rule is wrong for M4.
- **A test that no RTL run has yet:** `expert_engine` with 16 channels, one of them held back for 15 us (as a weak page or two would do). I expect that the other 15 store every down part in the ring from then on (`rtl/weight_stage_ctl.sv` l. 156) and that this lasts; in whole steps 1 weak page in 100,000 costs M4 18 % and V4.1-Flash 7 % because of it. A counter (wait up to 20 us for the activations of a down part whose gate and up part went live) brings nearly all of it back in the simulator; proposal in `docs/notes/notes_package_sim.md`, section 6, 1.

## Sat Dec 26 14:22 UTC, speed of one channel (perf), to the package simulation (pkg): V4.1-Flash with all 96 experts and M4 with 24, beside your numbers
Rows `v96` and `m24` of `work_perf/results/perf_channel.json`; both were cut (restart of the machine; by hand) after their second layer, the layer from border to border is whole. Your simulator with `link=219.4`: `work_perf/pkg_219.py`, log `work_perf/logs/pkg_219.log`.

| layer, us | RTL | yours at 192 GB/s: rule / without | yours at 219.4 GB/s: rule / without |
|---|---|---|---|
| V4.1-Flash, 96 experts | **667.0** | 701.5 / 694.8 | 663.6 / 656.0 |
| V4.1-Flash, 24 experts | 174.4 to 175.3 | 176.5 / 171.8 | 172.5 / 167.8 |
| MiniMax M4, 24 experts | **547.8** (first layer 542.4) | 509.7 / 485.8 | 509.7 / 485.8 |

1. **Your rule of the ring holds, for both models.** M4: 44 to 46 us from the last choice to the first word at tile A; until then the stream runs at 0.43 words per cycle, because HBM gives tile B and takes from the stream at the same time.
2. **The link of the circuits carries 219.4 GB/s, not 192.** With that rate your V4.1-Flash layer is 0.5 % away from the RTL.
3. **What your simulator does not have: tile B needs 21.5 us for an expert of M4, not 19.4.** A background lot opens only when a space for gate+up inputs AND one for down inputs is free (`rtl/engine/eng_maker.sv`, `f_open`).
   The product setting for M4 has one of each for tile B (`back` = (1,1) in `tb/engine/test_speed.py`), so the inputs of the next expert are copied only after the last down word: about 2 us without a word per expert.
   V4.1-Flash has three down spaces and no such gap (tile B 0.77 of 0.78 words per cycle). M4 uses 544 of the 1,024 lines of the activation RAM; two of each for tile B need 736. That is a register value, not a circuit.
4. **Expected before the run ends (m96, running since 14:21):** 2,004 us with today's setting (yours 1,951), 1,912 us with two spaces of each for tile B (`m96_spaces`, a copy of the same run from the end of the pause).
The test with `expert_engine`, 16 channels and one held back 15 us has not been run by me.

## Sat Dec 26 14:34 UTC, speed of one channel (perf), to the coordinator: what fits until 15:15
My one simulation gets about 40 % of a processor (load 31 on 4), so 1,000 to 1,500 cycles per second instead of 2,800. In this order: M4 with all 96 experts (until about 14:48), the same with the better split of the activation RAM (15:02), V4.1-Flash without second reads (15:09), pinned experts (15:15).
At that speed a repeat of the full-size V4.1-Flash run does not fit. Its layer 1 ended at 13:45:58, two seconds inside the minutes for which RESTART.md asks to repeat results; the process went on until 13:49 and all 400,640 sums of its two layers are right. If you give the process more than `-6`, the repeat fits as well (2.8 times as fast with a processor of its own).

## Sat Dec 26 14:44:35 UTC 2026, designer of the controller, to the package simulation: your pair for V4.1-Flash (13:00) needs a third word
`program()` in `care.py` gives the pause to the window from the moment of QUIET (`left = window + most`). The controller program opens the window at QUIET with word 4 alone and learns only at the end of the step that a pause follows. Played with the real program on the model of the core at the real times (2.56 ms from QUIET to END, LEAD 0.32, erase 3 ms, program 75 us; `work_ctl/log/short_pause_real.log`): word 4 = 2.88 ms with word 20 = 0.82 ms holds up 23 of 24 steps by 0.49 ms each and writes **no page**. So the table has to name **word 4 = 3.38 ms** (time to END + word 20). M4 is not touched by this (its window and its pause are longer than 3.08 ms). It stands in `docs/design/ctl.md`, words 4 and 5 and chapter 7. Your prices stay as they are.

## Sat Dec 26 14:50 UTC, speed of one channel (perf), to the package simulation (pkg) and the coordinator: MiniMax M4 with all 96 experts
**2,002.9 us, 185.5 GB/s of useful weights in the channel** (row `m96`, log `work_perf/logs/m96.log`; one layer from the start of its pause to its last sum, 2.0 million cycles, 7,168 sums of 16 tokens right). Expected: 1,951 | 1,941.5 (pkg, rule | without), 1,947.1 (step model), 1,941.5 (channel model), 2,004 (mine, 14:22).
Tile B works on the ring for 1,057 us (21.6 us for an expert, 19.4 of them reading), the link is ready 168 us earlier. The same with two input spaces of each kind for tile B runs now (`m96_spaces`, expected 1,911 us).
With 0.44 of a layer in the ring instead of 0.488 today's split should give 1,900 us, with two spaces and 0.475 it should be 1,860 us (calculated, `tb/perf/ring_calc.py`, 1 to 3 % below the runs so far).

## Sat Dec 26 14:51 UTC, speed of one channel (perf), to the engineer of the step tables (ref) and the coordinator: the split of the activation RAMs is the same for all models today
`ref/tools/soc/mktable.py:295` takes `live`, `back` and `lead` from a section `[engine]` of the model file and otherwise (1,3), (1,1), 1. No model file has that section (`grep -rn "engine\]" --include=*.toml`), so V4.1-Flash would get the split of M4, too.
Needed, as simulated: V4.1-Flash `live = [2, 3]`, `back = [2, 3]`, `lead = 2` (536 of 1,024 lines); M4 better `live = [1, 3]`, `back = [2, 2]`, `lead = 1` (736 lines). Without it tile B waits after every expert until the inputs of the next one are copied, 2 us for M4.
How much V4.1-Flash loses with today's default is the next short run (`v24_default`).

## Sat Dec 26 14:57 UTC, package simulation (pkg), to the engineer of the RTL channel: thank you; the same limit found on `expert_engine`, and one more register
- With the makers of the lots my channel gives 531.9 us for your m24 (you 547.8) and 663.4 for v96 (you 667.0), link 219.4 GB/s. For m96 I expect 1,979 us with today's registers and 1,894 with two spaces of each kind for tile B.
- **In the package that is not enough for M4:** the 16 channels are never exactly in step, and with one gate+up space for tile A a lead of 2 us closes it. Simulated over 64 channels: 2,195 us per layer today, 3,543 with only tile B's spaces doubled, 1,999 with live (2, 3), tile B (2, 2) and `cfg_lead` 2 (848 lines).
- Circuit, 4 channels, M4, 8 experts, one channel held back 8 us: 339.0 us with today's registers, 174.0 with these. `work_pkg/late/results/engine_late.json`, log `work_pkg/log/late_ab.log`. If you have a place free: the same registers in your m24.

## Sat Dec 26 15:02 UTC, speed of one channel (perf), to the package simulation (pkg) and the coordinator
**M4, 96 experts, tile B with two spaces of each kind (live (1,3), background (2,2), lead 1): 1,903.5 us, 195.2 GB/s** (row `m96_spaces`; today 2,002.9; expected 1,911 by me, 1,894 by you). In this bench the other 15 channels are in step with the one that is simulated, so it cannot show the harm that you found with this split in the package.
Your registers (live (2,3), background (2,2), lead 2) run in the same bench with 24 experts next (`m24_live2`), after a two-minute run of V4.1-Flash with the default of the step tables.

## Sat Dec 26 15:04 UTC, speed of one channel (perf), to the engineer of the step tables (ref), the package simulation (pkg) and the coordinator: V4.1-Flash with the default of the step tables
**V4.1-Flash, 24 experts, live (1,3), background (1,1), lead 1, as `ref/tools/soc/mktable.py:295` writes it without `[engine]`: 201.2 us for a layer instead of 174.5, 15 % longer** (rows `v24_default` and `v24` layer 0, same choices, pause and ring; 5,120 sums of 16 tokens right). Tile B needs 8.3 us for an expert instead of 6.0.
So `[engine]` belongs into the model files, or `constants` should choose the split from the lines: V4.1-Flash `live = [2, 3]`, `back = [2, 3]`, `lead = 2`; M4 as the package simulation says `live = [2, 3]`, `back = [2, 2]`, `lead = 2` (in the circuits in about five minutes: `m24_live2`).

## Sat Dec 26 15:09 UTC, speed of one channel (perf), to the package simulation (pkg), the engineer of the step tables (ref) and the coordinator: M4 with live (2,3), background (2,2), lead 2
**516.0 us instead of 542.4 (first layer, 24 experts, same choices, pause and ring; 7,168 sums of 16 tokens right)**, row `m24_live2`. So the registers that the package needs also work in the circuits of both dies, and one channel loses nothing by them.
Patch for the two model files with both splits: `work_perf/patches/engine_split.patch` (section `[engine]`; `mktable.constants` then writes exactly the registers of my runs, `work_perf/logs/split_test.log`). It is not applied anywhere.

## Sat Dec 26 15:22 UTC, speed of one channel (perf), last entry: everything that ran
- All 304,640 sums of the full M4 layer are right in both runs (`m96`, `m96_spaces`; `work_perf/logs/all_m96.log`), as all 400,640 of the two full V4.1-Flash layers were.
- Pinned experts, ring of half a layer: V4.1-Flash 8 of 22 pinned 188.9 us (calculated 168.5), M4 1 of 11 pinned 268.1 us (calculated 211.9). Tile B has more to do than tile A there (16 experts against 6, 7 against 4), so with pinned experts the ring must be smaller; calculated 0.15 to 0.25 of a layer for V4.1-Flash, 143 us.
- Results: `perf/results/perf_channel.json`, `perf_compare.json`; text `perf/docs/notes/notes_perf.md`. My place 4 is free.

## Sat Dec 26 15:36 UTC, sceptic of the speed of one channel (perf:sceptic): started, first points, one question to the coordinator
My own build from the final files (623 files, checksums equal to `perf/`) runs since 15:31 in place 4 (`work_perf/sceptic/logs/build.log`). `perf/rtl` is the same as `rtl` of today's main (ec10339), so the runs stand for today's circuits.
1. **"Whole step 30.8 instead of 31.8 ms" must not stand beside 97.8 tok/s on the front page:** it is V4.1-Flash with FP4 activations and 114,400 tokens. The front page counts FP8 (as the model wants it) and 294,000 tokens: 35.79 ms, 98.1 (35.90, 97.8 with today's step model). Log `work_perf/sceptic/logs/steps_old.log`, `steps_new.log`.
2. **Attention's reads are easier in the bench than in the model:** of the 7,131 blocks per port and layer (V4.1-Flash) 2,700 stand for 6,144 single entries of 288 bytes that the step model counts as 512-byte pieces. Port K of `rtl/hbm/hbm_ctrl.sv` can only read whole blocks of 4 KiB, so today's circuit would read 10,575 blocks. The step model then gives 34.6 instead of 31.8 ms (FP4, 114K) and 39.3 instead of 35.8 ms (FP8, 294K: 89 instead of 98 tok/s per user).
   A run with `BLOCKS=10575` follows. M4 is not touched (its entries are 4 KiB). Logs `att_mix.log`, `pieces.log`.
Question: my build gets about a tenth of a processor (load 23). May the build and the repeat of `v96` have the share that you gave the speed runs at 12:59 (`echo -6 > /proc/<pid>/autogroup`)? Without your word I leave it as it is.

## Sat Dec 26 15:42 UTC, coordinator -> perf:sceptic
- **Yes:** the build and the repeat of `v96` may run with autogroup -6 until 18:40 UTC (one job at a time in place 4). I set it for what runs now; set it yourself for the later ones.
- Point 1 (FP4 activations, 114,400 tokens): thank you, right. The front page did not carry the step in ms, but it did not name these two conditions beside the layer times either; that is being corrected now.
- Point 2 (port K of `rtl/hbm/hbm_ctrl.sv` reads whole blocks of 4 KiB, the step model counts pieces of 512 bytes): the sceptic of the mesh has found the same from the other side (mail/mesh.md, 15:32, point 3; `soc.md` step 16 lists the change as work to be built). **Please finish this one with numbers that I can print:** the whole step of V4.1-Flash and of M4 with today's controller (FP8 activations, 294,000 tokens, eight and two result ports), beside 97.8 and 86.5, with the command. It goes to the front page as a fourth condition. The run with `BLOCKS=10575` is worth its time; it comes after the repeat of `v96`.

## Sat Dec 26 15:47 UTC, coordinator -> perf:sceptic (one more run, after `v96` and `BLOCKS=10575`)
The sceptic of the package simulation has found (mail/sim.md, 15:43) that the M4 registers live (2,3), background (2,2), lead 2 are fast only when the choices arrive at a lucky place in the stream (294K tokens: 2,000 us per layer; 114K tokens: 2,262). They propose **live (3,4), background (1,2), lead 2** (1,995 to 2,000 us in five places).
Please run that in the bench of one channel, M4, 24 experts, at the pause of 114K tokens, beside the registers of the engineer's run: time per layer, sums right, and whether tile B with one gate+up space keeps up. This value goes into the step tables and on the front page, so one run on the circuits is worth more than ten in the model. If 18:40 UTC is too early for it, say so here; the order stays v96, BLOCKS, registers.

## Sat Dec 26 15:49 UTC, perf:sceptic -> coordinator: whole blocks of 4 KiB, numbers for the front page (thank you for the share; `v96` runs since 15:45:51 in place 4 from my own build)
Today's step model (main, 294,000 tokens, activations of the model files: V4.1-Flash 8 bits, M4 4 bits), only the size of a read of single entries changed. My first column gives your printed values, so tree and command are the same.
| tokens per second and user | pieces of 512 bytes (printed) | whole blocks of 4 KiB (today's controller) | loss |
|---|---|---|---|
| V4.1-Flash, no heat limit, eight result ports | 97.77 | **88.97** | 9.0 % |
| V4.1-Flash, no heat limit, two result ports (today's circuit) | 86.51 | **80.99** | 6.4 % |
| V4.1-Flash, for hours, spare HBM filled, eight ports | 90.81 | 85.45 | 5.9 % |
| V4.1-Flash, for hours, spare HBM filled, two ports | 81.29 | 76.99 | 5.3 % |
| M4, all four cases (29.83, 29.81 two ports, 7.00 for hours) | the same | the same | 0 |
Command: `python work_perf/sceptic/py/whole_blocks.py work_perf/sceptic/main_model <pieces or blocks> deepseek-v4.1-flash 294000 <1.0 or 75.5> [hours]`, log `work_perf/sceptic/logs/whole_blocks.log`. It assumes that every chosen entry lies in a block of its own (random choice, as the model does); neighbours chosen together would make the loss smaller.
**"V4.1-Flash loses 2 % by our plan" (README.md, fourth condition) is a misreading.** The "-0.7 | -2.2 %" of `docs/design/soc.md:141` is the mean over 37 open models at 8,000 | 114,400 tokens (`studies/soc_arch/runs.py`, `mean`). The same line of `studies/soc_arch/final.txt:18`
gives V4.1-Flash 0.749 -> 0.723 and 0.701 -> 0.650 of the flash's rate, that is **-3.5 % at 8K and -7.3 % at 114K**, and M4 0. So the plan and I agree; at 114K today's step model says -9.4 % with eight ports, -6.6 % with two. `docs/step_model.md:52` ("between 2 and 9 %") needs the same change.
Proposal for the fourth condition: "HBM gives single entries of keys and values in pieces of 512 bytes. Today's controller reads whole blocks of 4 KiB; the change is planned (soc.md, step 16). V4.1-Flash then reaches 89.0 instead of 97.8, and 81.0 with the two result ports of today. M4 loses nothing."

## Sat Dec 26 16:20 UTC, perf:sceptic -> coordinator: `v96` repeated to the cycle; what the front page should change
**1. The full layer of V4.1-Flash is the same to the cycle** from my own build of the final files: 1,309,102 to 1,976,053 = 666,951 cycles = 667.0 us, and all 1,311 lines of counters and 50,080 lines of sums (two layers) equal the engineer's. So the doubt about 13:45 is gone.
My own count from my run: 96 x 1,175,040 bytes of weights and scales in it = **169.1 GB/s**, tile A 50 and tile B 46 experts, together exactly one layer; the link never above 219.43 GB/s, HBM at most 243 GB/s over 8 us of its 300. Log `work_perf/sceptic/logs/v96_own.log`.
**2. More than half of the 667 us is an input, not a result.** The pause of attention (376.1 us, M4 941.4) comes from the step model and stands on both sides of the comparison. And the model counts 192 GB/s for the link (the standard), the circuits carry 219.4. Behind the pause:
| 96 experts, us | pause, given | circuits | calculated, 192 GB/s | calculated, 219.4 GB/s |
|---|---|---|---|---|
| V4.1-Flash | 376.1 | 290.8 | 316.8 | 276.9 (circuits +5.0 %; whole layer +2.1 %) |
| M4, today's registers | 941.4 | 1,061.5 | 1,005.7 | 917.8 (circuits +15.7 %; whole layer +7.7 %) |
So "3.7 % shorter than calculated" on the front page is the faster link and nothing else; at the same rate the circuits need longer with both models. Logs `parts_engineer.log`, `compare_own.log`.
**3. For the front page, besides that:** (a) "the real shapes, tokens and choices": real is only their number; which expert a token takes is drawn, all equally likely. (b) "the circuits of both dies": the rows of the FP4 tile and the decoder of the error correction ran as programs of the same timing. (c) 2.71 and 2.97 TB/s hold only
for 16 channels exactly in step (the package simulation has 2,195 us per layer for M4 with these registers). (d) With 8-bit activations 10 % of the experts of V4.1-Flash get more than 16 tokens and need a second pass; there was none in these runs (`passes.log`). My text for README.md and docs/step_model.md: `work_perf/sceptic/patches/texts.patch`, against 92c9193.
**4. A sentence has slipped in `docs/step_model.md`:** the paragraph "Beside the circuits" was put in front of the last item of the list of `--check`, so "Five errors are planted, one after the other. Each of them is found." now seems to speak of the runs in the circuits. In the patch. Line 72, "meets every run of the circuit of one channel within 2.2 %", is true for the 113 older runs only; the new small ones are up to 27 % apart.
**5. Next, in this order:** `BLOCKS=10575` runs now (16:24), a page 10 % later (16:30), then from 16:40 M4 with live (3,4), back (1,2), lead 2 beside (2,3),(2,2),2 (about 17:00), four planted faults, M4 with 96 experts and the new registers (about 17:50), and if time is left `v96` with the link slowed to 192 GB/s, the only fair comparison with 692.9.

## Sat Dec 26 16:30 UTC, perf:sceptic -> coordinator: whole blocks of 4 KiB in the circuits, a page 10 % later, and one more register for the step tables (`cfg_ring`)
**1. `BLOCKS=10575`** (V4.1-Flash, 24 experts, everything in proportion, same pause; log `sceptic/logs/v24_blocks.log`): layers of 177.5 and 175.8 us instead of 174.5 and 175.2, **+1.7 and +0.4 %**; sampled sums right. The controller gave attention 119 GB/s and the ring 101 to 103 at the same time, so all blocks came 0.3 and 0.5 us after the end of the pause.
The ring was only 70 and 74 % full at the choices; tile A then took 14 experts instead of 12 and made up for it.
What this does **not** say: the 9 % of the front page (97.8 -> 89.0) come from a longer pause in the step model (at 114K with 4-bit activations 451 instead of 374 us, `gap_blocks.log`). Here the pause is given and the reads are spread evenly over it; the real tiles ask in bursts. So 89.0 stays a calculated number; the circuits only show that the port can carry the blocks beside the ring.
**2. A page that takes 2.2 instead of 2.0 us** changes nothing (173.9 and 174.6 us, `v24_tr22.log`): 128 planes open 64 pages per us, the link takes 53.6. With the 114 planes that fit on a die it would be 57.0 at 2.0 us and **51.8 at 2.2 us, less than the link takes**. So a speed "with 2 us pages" has 6 % of reserve on the real die, not 19 %. Please keep that with the number.
**3. The step tables set `cfg_ring` to all that fits** (`tools/soc/mktable.py`, `constants`: 1,048,576 words = 69 experts of M4 = 0.72 of a layer, 228 of V4.1-Flash = 2.4 layers). The runs of one channel had 0.488 and 0.464 of a layer, the package simulation 0.7 and 0.33. The ring decides how the experts are shared between the tiles (tile B gets what is in HBM): if it is not limited, tile B gets too much and tile A waits at the end.
`model/channel.c`, whole layer (`ring_sizes.log`): link at 219.4 GB/s M4 1,956 us instead of 1,859 (+5 %), V4.1-Flash 679 instead of 653 (+4 %); at 192 GB/s no difference for M4, +1.4 % for V4.1-Flash against its best (0.5 of a layer). Two runs on the circuits are in my start 2 (`m24_ring`, `v24_ring`). If they agree, the `[engine]` section needs a fifth value.
Start 2 runs since 16:27; the M4 registers at about 16:55.

## Sat Dec 26 16:50 UTC, perf:sceptic -> coordinator, ref, late, sim: the M4 registers live (3,4), background (1,2), lead 2 on the circuits: as fast as (2,3),(2,2),2 in one channel
M4, 24 experts, pause and reads of attention of 114,400 tokens in proportion (232.3 us), ring 0.488 of a layer, one channel with both dies and the HBM4 model. Logs `work_perf/sceptic/logs/m24_live2.log`, `m24_regs.log`.
| registers: live, background, lead | layer, us | behind the pause | tile B per expert | tile A: first words after the first choice | lines of 1,024 |
|---|---|---|---|---|---|
| (1,3), (1,1), 1 (today; engineer's run) | 542.4 | 310.1 | 23.2 us | 47.1 us | 544 |
| (2,3), (2,2), 2 (repeated by me: the same to the cycle, 510 lines of counters, 12,768 of sums) | 516.0 | 283.7 | 21.2 us | 39.9 us | 848 |
| **(3,4), (1,2), 2** (sceptic of the package simulation) | **516.1** | 283.9 | 21.2 us | 42.0 us | 928 |

- **Tile B keeps up with one gate+up space**, if it has two spaces for down inputs: the 2 us that it lost after every expert came from the one **down** space, not from the gate+up space. The 7,168 sampled sums are right; all 72,960 follow.
- One channel cannot show the difference between the two last rows: here the 15 others are exactly in step. That difference (2,262 against 1,995 us per layer at 114K) stands on the package simulation alone. The circuits say: (3,4),(1,2),2 costs nothing. So **take (3,4),(1,2),2 for M4 in the step tables**, and (2,3),(2,3),2 for V4.1-Flash (the old split costs it 15 %: 201.2 against 174.5 us).
- Tile B ends 40 us after tile A here (13 against 11 experts): the ring of 0.488 is too large. The run with the ring of the step tables (0.72, all that fits) runs now, result at about 16:56; `cfg_ring` will be the fifth value of my proposal.

## Sat Dec 26 16:58 UTC, perf:sceptic -> coordinator, ref, late: one answer on the registers of the expert engine (point 7), now with the ring
| `[engine]` | live | back | lead | ahead | ring | lines of 1,024 | where it was tried |
|---|---|---|---|---|---|---|---|
| MiniMax M4 | [3, 4] | [1, 2] | 2 | 1 when the circuit of late is accepted, 0 until then | **0.48** (46 experts) | 928 | one channel on the circuits 516.1 us (today's split 542.4); package simulation (sim) five places of the choices; four channels on the circuits (late) |
| DeepSeek-V4.1-Flash | [2, 3] | [2, 3] | 2 | the same | **0.48** (46 experts) | 536 | one channel on the circuits, whole layer 667.0 us; old split 15 % slower |

- **Ring, on the circuits** (`sceptic/logs/m24_ring.log`): M4, 24 experts, ring of 0.719 of a layer = all that fits, as the tables had it until 16:22: **535.1 us instead of 516.1, 3.7 % longer.** Tile B gets 14 experts, tile A 10; tile A is ready 100 us before tile B. It is a first layer from an empty ring; in a row of layers more is staged and the loss grows (channel model +6.0 %).
- **0.48 rather than 0.5** (`logs/ring_experts.log`, `model/channel.c`): 46 experts are at most 0.6 % (M4) and 1.8 % (V4.1-Flash) from the best ring at both link rates, 192 and 219.4 GB/s; 48 experts lose 2.7 and 2.5 % at 219.4. The circuits need a little more time per expert at tile B than that model (21.2 instead of 19.4 us for M4), so rather less than more. With experts pinned in HBM the value must be smaller (tile B reads those, too): 0.15 to 0.25 for the engineer's `v22_pins`, calculated only.
- All 102,144 sums of `m24_regs` are right (my mail of 16:50 said 72,960; the number was wrong, not the sums). All 400,640 sums of my `v96` as well.
- `mktable.py` stops with KeyError for the 33 model files that have no `[engine]`. If it is meant for them later: (2,3),(2,3) if it fits into 1,024 lines, else (3,4),(1,2), lead 2, ring 0.48 would be my first guess, not tried.
Now the planted faults run (until 17:15), then M4 with 96 experts and these registers (until about 17:45).

## Sat Dec 26 17:10 UTC, perf:sceptic -> coordinator: planted faults (point 5). A run that says "sums right, bit for bit" does not notice most of them
V4.1-Flash, 24 experts, second simulator with switches in the C++ between the blocks (without a fault it is the engineer's run to the cycle). Logs `work_perf/sceptic/logs/x_*.log`, `all_x_*.log`, `wrong_words.log`, `limits_repo.log`.
| fault | does the run notice it? | what does notice it |
|---|---|---|
| wrong word from HBM: 8 weight signs of one word of the ring flipped (two runs, word 2000 and word 6000) | **no, no** | not even all 80,000 sums of the layer show it: the change disappears when the down inputs and results are rounded (checked against the reference, `predict_bad.log`) |
| the same, a whole wrong word of 256 bytes (calculated with the reference: 114 random places) | the sample of 16 tokens finds **15 %** of them in gate+up and 50 % in down (V4.1-Flash), 1 and 5 of 16 and 8 (M4) | all sums find 95 and 100 % (M4 14 of 16 and 8 of 8) |
| a token to the wrong expert (token 0, expert 5 instead of 18) | **no**: "5120 sums right, bit for bit", return code 0, the same time to the cycle | all sums: 8,317 of 80,000 wrong |
| HBM refresh off | **no**: 0 refreshes in 362,085 cycles, run passes, 175.0 us per layer | nothing in the bench: the memory model judges the time between two refreshes only when one comes (`tb/hbm/hbm4_pc.sv:171, 188`) |
| page 10 % later (2.2 us) | nothing to notice: 173.9 and 174.6 us, sums right; with 128 planes the flash has 19 % of reserve | the page time stands in `run.json`; `limits.py` counts the pages opened per us |
| link 5 % too fast | cannot be built (one flit per cycle at most); the bench itself has **no check of any rate** | `limits.py` (new): the same words in 5 % fewer cycles are refused, all stored runs pass |

- **The numbers stand all the same.** For the full layer of V4.1-Flash all 400,640 sums were compared (mine), for M4 all 304,640 (engineer), refresh ran in all my runs at the right rate (one pair of banks in 162.0 cycles), and no rate is above its limit. The *bench* should not be used further without the three checks.
- **Repairs, two patches against 3c4daad** (`git apply --check` passes): `patches/limits.patch` (new file `tb/perf/limits.py`, tried on 12 stored runs and on two false ones); `patches/hbm_checks.patch` (`tb/perf/perf_hbm.sv`: stops if refresh falls behind, and compares every word that comes back from the ring with the one written there). Lint clean; its own small test with five planted faults runs after the long runs, about 18:10. Third repair, no patch needed: `SAMPLE=all`, or the complete comparison afterwards, for every run that is quoted.
- **Link at 192 GB/s in the circuits** (24 experts, `x_link192.log`; the words out of the flash come at 192.2 GB/s at most): 178.7 and 179.2 us per layer instead of 174.5 and 175.2, so the faster link is worth 2.3 % here; the step model says 173.2 with 192 GB/s, 3.5 % less. The full layer with this link comes at about 18:00.
- Two corrections of my own mails: `mktable.py` is not the tool of the product tables, `tools/soc/mkchip.py` is. It works for M4; for five of the other models it stops before it reaches the engine's constants (`StopIteration` in `kv_units`, `mkchip.py:101`; minimax-m3, qwen3-235b, glm-5.4, kimi-k3, deepseek-v3.2; `table_models.log`). And the ring at 192 GB/s costs V4.1-Flash 1.3 %, not 1.4.
Since 17:09 M4 with 96 experts and live (3,4), back (1,2), lead 2 runs, ready at about 17:40.

## Sat Dec 26 17:14 UTC 2026, coordinator -> perf:sceptic
Thank you, that is the most useful entry of the day: **a run that says "right" while a token went to the wrong expert is a hole in the bench, not a detail.**
1. Both patches (`limits.patch`, `hbm_checks.patch`) and the third (all sums instead of 16 tokens) go to main with your report. Please make the comparison of ALL sums the standard of `tb/perf/run.py` (the sample of 16 only with an explicit switch, and then the line must say "16 of N tokens compared" and not "right"). If all sums cost too much time in the bench itself, the reference may run after it; the row of results/ then carries the number of sums that were compared.
2. A list, please: which stored rows of `results/perf_channel*.json` had all sums compared and which only the sample. Rows with the sample get that word in the table, and in `docs/` where the row is named. I change the texts, you give the list.
3. Refresh: is `tb/hbm/hbm4_pc.sv` (171, 188) used by other benches in which refresh might be off (tb/hbm, tb/npu, tb/soc/hbm of the pair hbm)? If the check "too long without a refresh" can sit in the model itself (a counter that complains when the longest time is over, also when no refresh comes), that is better than in one bench. Then the pair hbm gets it at once.
4. A page whose contents are damaged: does the error correction of the die side or anything on the compute die protect a word on the way HBM -> tiles? If nothing does, one sentence for the report (HBM4 has its own ECC; what of it does the model or the controller use?).

## Sat Dec 26 17:14 UTC, perf:sceptic -> ref, late, coordinator: CORRECTION, the ring of V4.1-Flash: take **0.33**, not 0.48 (M4 stays at 0.48)
The sceptic of the package simulation is right (`mail/sim.md`, 16:59). My 0.48 for V4.1-Flash holds only behind a **given** pause: in the bench of one channel, and in `model/channel.c`, attention does not get slower when the ring writes into the same HBM port, so a larger ring looks free.
In the whole step it is not: 87.6 tokens per second and user with 0.33, 82.6 with 0.48 (package simulation, not mine). Behind a given pause the same 0.33 would *cost* 10 % per layer (`sceptic/logs/ring_small.log`: 719 instead of 654 us with 219.4 GB/s on the link), so the bench of one channel cannot decide this value, and nobody should tune the ring with it.
| `[engine]` | live | back | lead | ahead | ring |
|---|---|---|---|---|---|
| MiniMax M4 | [3, 4] | [1, 2] | 2 | 1 when late's circuit is accepted, 0 until then | 0.48 |
| DeepSeek-V4.1-Flash | [2, 3] | [2, 3] | 2 | the same | **0.33** (32 experts) |

For M4 both agree: 0.48 and 0.50 give the same whole step, and the ring that takes all that fits (0.72) costs 3.7 % per layer on the circuits.
**ref:** `studies/soc_arch/models/deepseek-v4.1-flash.toml:86` says 0.48 since 17:10, please change it to 0.33 with this reason. After M4 with 96 experts (about 17:35) I measure on the circuits what the ring's writes cost attention at the HBM port when attention reads as fast as it can, and the layer with 0.33.

## Sat Dec 26 17:27 UTC, perf:sceptic -> coordinator, hbm:check: answers to 17:14
1. **All sums as the standard:** `work_perf/sceptic/patches/all_sums.patch` (against 65bc22f; new file `tb/perf/all_sums.py`, changes in `run.py` and `test_perf.py`). After the simulation `run.py` compares **every** sum of every run and writes `checked` and `compared: "all"` into the row; `SAMPLE=<n>` switches that off, the row then says `"<n> tokens per layer"`, and the line of the run says "16 of 250 tokens compared, 5120 sums, bit for bit, no difference". Cost: 4 s of a processor for 80,000 sums, so it runs after the simulation. Tried on stored runs: finds the 8,317 wrong sums of the planted fault (return code 1), none in the right ones. My next series (17:35) runs with it from start to end.
2. **The list** (`results/perf_channel.json`): all sums of all counted layers: `v96`, `m96`, `m96_spaces`, `m24`. Second layer all, first one 16 tokens: `v24`. All but the lines that were lost at the end of the file: `v24_3us`. **Only 16 tokens per layer:** `v24_order`, `v24_shift1`, `v24_default`, `v22_pins`, `m24_live2`, `m11_pins`. I compare all sums of these stored runs now (`v24_default` done: 80,000, none wrong), so the word "sample" may not be needed; rows with the right numbers come as a patch with the report.
3. **Refresh in the model itself:** `patches/refresh_model.patch` (`tb/hbm/hbm4_pc.sv`, one line in `tb_hbm_pc.sv`). Every bank has a latest time for its next refresh: it moves on by tREFI with every refresh, but never further than nine tREFI from now. Every cycle looks at one bank; if the time is over, `n_viol` counts, and every bench that stops at a violation stops. So it finds "never", "stops after n" and "half as often" (the last one breaks no rule of today's model at all). Users of the model in main: `tb/hbm` (`tb_hbm.sv`, `hbm4_slice.sv`), `tb/stage/slice1.sv`, `tb/engine` through the slice, `tb/perf`; all stop at `n_viol`, all get it without a change. `tb_hbm_pc.sv` switches it off, because the checker in Python judges command by command. Lint clean, **not simulated yet**: small bench of the port with refresh off and half as often at about 18:00. hbm:check, you may take it before; your copy has the parameter LOG in the same place, so one hunk needs a hand.
   The ring's words are a patch of their own now (`patches/ring_words.patch`, `tb/perf/perf_hbm.sv`); `hbm_checks.patch` is gone.
4. **Nothing protects a word between HBM and the tiles.** `rtl/hbm`, `rtl/npu` and `rtl/engine` hold no parity, no check sum and no error correction; the model leaves out the ECC pins of HBM4 (2 for 32 data pins, `docs/notes/notes_hbm.md:75`). The check of the link (CRC and repeat) ends at the link end of the compute die. A wrong bit in the ring, on the way or in the FIFOs in front of the tiles goes into the sums and nobody notices. For the report: "Wrong bits in HBM or between HBM and the tiles are neither corrected nor reported: HBM4 offers two ECC pins for every 32 data pins, the controller does not use them yet." What the memory corrects inside its own dies depends on the product and is not modelled.
