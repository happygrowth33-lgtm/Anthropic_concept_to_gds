# Chip level: what has been tested with both dies, and what has not

State: files of 26 December 2026, 09:01 UTC (commit 9073af5). Every line was checked in the benches, their lists of source files and the stored
results; where a document said something else, the files won. A second engineer then attacked the page and ran parts of it again; this version holds the
corrections. Runs that ended after 09:01 UTC stand in section 1a and nowhere else.

## 1. "Did you test full chip level including two die test?"

**No.** No simulation has ever contained a whole chip, and none contained both dies complete. With real circuits on both sides, only the link and the
reading of one channel have been tested. The compute die does not exist as a whole: most of what joins its units has no circuit yet.

| Question | Answer |
|---|---|
| A whole chip in one simulation? | No. The compute die still lacks its network, control processor, vector units and the ways to the host and to the second compute die |
| Base die and compute die together, both complete? | No. Since 10:49 UTC two of the 16 channels run together with small sizes: everything of the base die, and of the compute die the expert engine, see 1a |
| The link between them, real circuits at both ends? | Yes, for one or two channels. 1,024 starts, no link stayed dead. In these runs the wires between the dies are a model |
| Data from the flash cells to the compute die, both sides real? | Yes, one channel, reading only: 4.2 million words, none wrong, 219 GB/s. The bench is in the repository since 26 December (`python tb/npu/run.py cells`, `long`, `faults`: 12 of 12 planted faults found). An outside review did the same before on older circuits; its bench is not here |
| The complete base die? | Yes, at small sizes and behind the real link, with a generator of traffic in place of the compute die: with 2 channels (3 random starts) and since 26 December, 16:38 UTC, with all 16 real channels (one random start, shorter flash times), see 1a. One flash channel with all its parts passes 35 of 35 tests by itself |
| All 16 channels of a stack at once? | Yes, 3,509 GB/s through the real link ends of both dies; the flash channels are stand-ins, and a generator of traffic plays the rest of the compute die. With 16 complete channels (line above) the data have been checked, not the speed: they had 16 planes instead of 128 |
| Four flash stacks, eight HBM stacks, two compute dies? | No |
| The complete strip of a channel on the compute die? | It exists as a circuit and has never been simulated |
| Loading a model from the compute die into the flash? | Cannot be tested: the compute die has no way to write to flash yet. In the runs with both dies the bench wrote the weights |
| HBM, attention, router, expert units? | Each alone or with models around it. On the circuits of 09:01 UTC never together with the real flash side; the expert units since then, see 1a |
| A link that is lost while data are under way? | Tested, and it fails: the readers of that channel wait until the whole strip is reset; a reset of link and adapter does not help. With both dies the whole engine of the stack stood still, in 5 of 5 runs. The fault is known, a repair is proposed and not in the circuits yet |
| The speed of a model such as MiniMax M4? | Calculated for whole steps; none has ever run in circuits. Whole expert layers of M4 and V4.1-Flash have run in one channel with the circuits of both dies, see 1a |
| A whole die in the layout? | No. Only single blocks are finished; one die is a drawing with outlines, the other a plan of its areas |

## 1a. What has run since, 26 December, 09:01 to 15:30 UTC

**The second look is not finished.** Two engineers began it at 15:29 UTC: one repeats the speed of the channel, the other looks for what the bench of both dies
hides; what they have confirmed so far stands in the lines below. The runs of the complete base die have had no second look yet. All benches are in the repository.
The runs passed, except for the lost link; what failed before was the bench, as far as it is known today.

| Bench | Real circuits | Stand-ins and models | Result |
|---|---|---|---|
| New: `tb/two_die`, 2 channels, small sizes | The complete base die. Of the compute die the expert engine with two strips: link end, readers, HBM staging, FP4 tiles, SwiGLU, sums. Each die has its own clock | Wires and PHYs, flash cells, HBM. The bench writes the weights at the write wires of the readers, because the compute die cannot; it plays controller, router and receiver as well | Cold start of both dies (links up after 1.6 µs, READY after 139 µs), experts written into the flash, three layers of six experts: all 12,288 sums and 46,080 words right, seeds 1 to 4. The same with 468 to 517 damaged packets per channel, wrong cells and links that trained again: right, seeds 1 and 2. **A link that is lost, or a channel that is reset, under reads stops the engine for ever, 5 of 5 runs;** after a reset of the whole engine all layers are right. 21 of 22 planted faults caught |
| New: `tb/perf`, one channel at the size of the product, 128 planes ([notes](../notes/notes_perf.md)) | Compute die: dispatcher, link end, readers, strip with staging, two FP4 tiles, SwiGLU, sums. HBM4 controller. Base die: adapter, link end, complete flash channel | HBM4 memory with its timing rules, flash cells, PHY. The rows of the FP4 tile and the decoder are programs of the same timing. Attention is a pause with its reads from HBM; the other 15 channels answer exactly in step. Random numbers as weights | Whole layers with the shapes, the number of tokens and choices and the pauses of 128 requests; which expert a token takes is drawn. **Behind the pause, 96 experts: M4 1,061.5 µs, calculated 917.8 with the same link rate (219.4 GB/s); V4.1-Flash 290.8 µs, calculated 276.9.** Whole layers with the given pauses: 2,002.9 and 667.0 µs, 8 and 2 % longer than calculated. The layer of V4.1-Flash was repeated by a second engineer to the cycle. 1,555,936 sums compared, none wrong. With 1 page in 1,000 read twice V4.1-Flash takes 5 % longer |
| `tb/hbf_die/run.py whole`, 2 channels, small sizes | The complete base die behind the real link core | Compute side = traffic generator; wires, flash cells. One clock is forced, because the simulator hands it on too late between parts that are compiled separately; an assertion compares it | `test_whole` seeds 1 to 3, `test_whole_severe` (heat), link counters, always-on registers, start and heat with the real sensor logic seed 1 |
| **the same with all 16 channels**, flash times of 150, 500 and 800 cycles for read, program and erase instead of 300, 3,000 and 5,000 | The complete base die: 16 strips with adapter, link end, sideband registers and complete flash channel, the part that is always on, the registers towards the core dies | As above. 16 planes, 16 pages per block, 6 blocks per plane. Both ends of a link share one clock | **Passed, one random start (16:38 UTC).** All 16 channels start together, READY 140.9 µs after the links. 55.7 MB written, at least 47.3 MB read back and compared with address and version, none wrong. Three channels are reset at the same time in the three ways (BUCR 00, 01, 10) while the other 13 go on writing and reading; afterwards all 16 read earlier pages, write and read again. 63 min of processor time |
| `tb/hbf_die/run.py npu`, 16 channels | Die level with 16 strips, adapters, the link ends of both dies | Flash channels | 3,509.9 GB/s, one seed |
| the same with 2 channels | as before | as before | All 6 tests, seeds 1 to 4. 768 more starts of the link, none dead. Through one port of the compute die's end a channel takes writes at 15.9 GB/s (pages) or 12.8 (single beats), through four ports at 63.2 |

To repeat the run with 16 channels: `sed "s/16'd300)/16'd150)/; s/32'd3000)/32'd500)/; s/32'd5000)/32'd800)/" tb/hbf_die/dies_real.sv > short.sv`, then `SWAP=dies_real=$PWD/short.sv TESTCASE=test_whole python tb/hbf_die/run.py whole NCH=16 PL_LG=4 BLK_LG=4 LB_W=2 SPARES=2
AREA_LG=10 BOOT_LIMIT=200000 STAGES=4`. `run.py` stores no row for a run with a swapped file.

Not finished: the same with 4 channels, and `test_real_resets` and `test_real_marks` with 2 (the restart of the machine at 13:45 UTC cut them off; none had shown an error); 16 channels with the usual flash times (stopped at 11:22 UTC, too slow). Nobody has planted faults into the complete die yet, and no page is written a second time in these runs.

**Speed through both dies** (`python tb/two_die/run.py speed`, 26 December, 16:20 UTC, run by the second engineer): 128 planes, 2 µs for a page, shapes of M4 with 6 experts, 3 layers, 23.5 % pause for attention, a third of the weights
through HBM. **217.0 GB/s useful per channel, 107.0 µs per layer**; 1,095,532 words per channel compared, none wrong, no page lost. That is 98.9 % of the 219.4 GB/s that the link carries; M4 needs 191.5.
Not in it: the other 14 channels, sums (tiles, SwiGLU and HBM are stand-ins with the timing of the originals), wrong cells, damaged packets, a second random start. The contents of the flash repeat every 256 pages, so a page from a wrong block would
not be noticed.
The first try (15:29 UTC) stood still for ever: the bench ordered its layers before the compute die had left its reset. The engine then asks for pages 11 ns after the reset, while its own link end stays in reset for 16 more cycles, says "ready" there and
forgets what it takes. Only the order was changed for the second run. It is the known hole of the lost link (finding 3 below), met at the start: no error, no interrupt. So the program may order no layer and no copy before the links are up.

**What the runs with both dies found** (nothing of it is repaired in the repository):

1. **No circuit of the compute die writes the flash.** The write wires are tied to 0 (`rtl/npu/npu_rd_core.sv`, lines 44 and 73; `npu_edge_a.sv`, line 21; `npu_strip.sv`, line 74). The bench writes in their place. The DMA in work closes this gap.
2. **The complete strip `npu_channel` is used nowhere:** `rtl/engine/expert_engine.sv`, line 153, still takes `eng_channel`. So there is no complete compute die to simulate, not even without network and processor.
3. **The lost link** (line 10 of section 3.2) stops the whole engine. Place: `rtl/hbf_rd_lane_ctl.sv`, lines 218 to 223; the addresses are swallowed in `rtl/link/npu_host.sv`, line 93. `reviews/later_findings/lost_link/proposal.patch` passes the small benches: 10,240 of 10,240 words arrive instead of 4,096. It has not run with both dies.
4. **Nothing on the compute die drives RESETSB_n and RESETBD_n or reads READY and CATTRIP**, and `soc.md` does not name them.
5. **The order of a channel reset in [notes_hbf_die.md](../notes/notes_hbf_die.md) is wrong if the link is already down:** the link comes up and drops again a microsecond later, because the base die's reset comes only then. The own reset has to wait for it: read register 0x25C, or wait 5 µs.
6. **The model of the PHY damages only the first half of a packet** (`tb/hbf_die/phy_model.sv`, lines 158 and 159). That is why the planted fault 12, a wrong checksum of the second half, was not caught here; `tb/ucie/adapter` finds it.
7. Administration commands cannot be sent from `npu_channel` (line 41 of section 3.5), and `LB_W=1` cannot be built (the product has 6).

## 2. How to read the map

- **both real**: the circuits of both dies that take part stand in one simulation.
- **one side model**: the other side is a model, a stand-in with the same ports, or a test program.
- **never run**: the circuits exist, but no test joins them. **calculated**: a formula or a model program. **no circuit**: there is nothing to test yet.
- Models in every run of these tables except those of `tb/ucie/phy`: the PHY between the dies (put aside by decision), the flash cells and the HBM cells.
- "Fits today?": *yes* = a stored verdict exists and its digest is the one of today's files; *older* = a file has changed since; *none* = no stored verdict.
- `rst`, `review`, `func`, `stack`, `npu`, `real`, `whole` are kinds of `tb/hbf_die/run.py`, the bench for the die level of the base die.
- **Channel** = `tb/hbf_top/run.py`: one complete flash channel, a test program at its four ports. **Flash end** = `tb/npu/run.py model`: link and readers of the
  compute die against the base die's end of the link.
- **Joined bench** = `tb/npu/run.py cells` and `long`: the flash-end bench with the real read path in place of the flash model. A first form ran on 26 December,
  03:14 to 03:27 UTC, for the [answers to the outside review](../../reviews/2026-12-26_answers_to_the_later_findings.md) (section 8); the form in the repository
  stops a test that is too slow, starts all registers with random values and runs with either die repeating the reads that fail.
- **Outside run** = the [outside review's](../../reviews/2026-12-25_whole_system_verification_report.md) own bench of 25 December (its part L2), the widest
  chain so far: expert slice, HBM controller, link, adapters and read path, 8 runs, all outputs right. Its circuits are older than today's, and it is not in the
  repository. Two other headings of that report sound like chip tests and are none: "Transformer Layer" (L4) is six blocks tested one by one, "Dual-Die" (L5) is
  a calculation.
- "All 16 channels" and "through the real link" in other documents of this repository mean line 9 below, with its stand-ins.
- Age of the results: `python tb/hbf_die/run.py check`, `python tb/hbf_client/run.py stale` (the same in `tb/hbf`, `hbf_blk`, `hbf_csr`, `hbf_wr`) and
  `python rules/rerun.py --list`. The benches in `tb/engine`, `tb/link`, `tb/hbm`, `tb/stage` and `tb/attn` store no verdict of their own;
  for them counts `merge/results/runs.json`.

## 3. Every function that exists only at the level of a die or of both dies

### 3.1 Power-up, resets, clocks

| # | Function | Covered by | Real circuits | Stand-ins and models | Fits today? | Verdict |
|---|---|---|---|---|---|---|
| 1 | Base die: supplies, pins and resets in any order | `rst` (9 tests), `review` (2), `func` (23) | Always-on part, resets, strips of 3 channels with their adapters | Link, flash channels; compute die = test program | Yes; `func` at 1,000, 500 and 250 MHz | **one side model** |
| 2 | The same with a complete flash channel | `real`: test_real_start, test_real_resets. Channel: first_start, stop_and_start, warm_resets | Flash channel; in `real` also the die level | Link; compute die | `real`: none. Channel: yes | **one side model** |
| 3 | Compute die: its power-up and the order of its resets | – | – | – | – | **no circuit**. A strip has one reset input; nothing drives it |
| 4 | Both ends of the link start in any order | test_link_start of `npu` (1,024 starts) and `stack` (256), 2 channels, one end up to 4 µs after the other | Die level, adapters, both link ends; the compute die's own end in `npu` only | Flash channels; resets of the compute side = test program | Yes, none dead (`results/hbf_die_starts.json`) | **both real**, link only |
| 5 | After a channel reset the compute die has to wait until its link has left Active, then reset adapter, link and readers | The test program does it in the runs of lines 4 and 11 | Base die | Compute side | – | **no circuit** on the compute die. Rule: `docs/notes/notes_hbf_die.md`, "What the NPU has to do" |
| 6 | The two dies on clocks of their own | None with a link: in every bench with a link, an adapter or readers both ends hang on one clock (`tb/hbf_die/tb_die.sv`, line 154; `tb/npu/tb_flash_end.sv`, line 5). Only `tb/ucie/phy` (digital part of the PHY at both ends, nothing else) gives each die its own phase and lets the forwarded clocks drift | – | – | Crossings inside the base die are checked by a program: 292 kinds, all with a method (`results/hbf_die_cdc.json`). The compute die's end is not checked | **never run** |
| 7 | Clock and reset all over a die | – | Base die: `hbf_rst`, line 1 | – | – | **no circuit** on the compute die (text: `docs/design/soc.md`, section 15) |

### 3.2 Link, registers and pins between the dies

| # | Function | Covered by | Real circuits | Stand-ins and models | Fits today? | Verdict |
|---|---|---|---|---|---|---|
| 8 | The link comes up; damaged packets are sent again | Flash end: comes_up_and_reads, rough_wire | Compute die: adapter, link end, link registers, 4 readers. Base die: adapter, keeper, link end | Flash channel; the rest of the strip | Yes: 6 of 6, 25 December 22:01 UTC (`merge/results/runs.json`, npu.flash2) | **both real**, one channel |
| 9 | 16 channels at once, then 3 of them reset while 13 go on | test_stack of `stack` with 16 channels | Die level with 16 strips, adapters at both ends, the base die's link end | Flash channels; compute side = traffic generator with the open link core, not the compute die's own end | Yes: 25 December 23:26 UTC, one seed, 3,509 GB/s, lowest channel 215.6 (`results/hbf_die_stack.json`) | **one side model** |
| 10 | The link is lost and comes back | Flash end: base_die_goes_away. `reviews/later_findings/lost_link/run.py` | As line 8 | As line 8 | Yes, if nothing is under way | **both real**. With reads under way it **fails**: the readers wait until the whole strip of the channel is reset |
| 11 | Channel reset and link error with commands under way, single writes, rates | test_link_bucr, test_link_error, test_link_single_writes, test_link_rate of `stack` and `npu`, 2 channels. Flash end: adapter_alone (reset of adapter and wires, nothing under way). `tb/ucie/adapter/run.py link func` (33 tests) and `tb/link` | As line 4 | As line 4 | `stack`: older, from before the repair of the link. `npu`: none. adapter_alone: yes | **both real**, but with commands under way not on today's files |
| 12 | Training of the wires, broken lanes, slower speed grades | `tb/ucie/phy/run.py train` (16 tests) and `data` (9 tests) | Digital part of the PHY (`rtl/ucie/ucie_logphy*.sv`, sideband) at both ends | Wires and front end (`tb/ucie/lane_model.sv`). In all other benches the whole PHY is a model, ready after 48 cycles | No stored verdict; put aside by decision. Six of the 25 tests were run again on these files and passed (seed 6) | **both real**, digital part of the PHY only, without adapter and link |
| 13 | Registers of the base die over the sideband | Flash end: registers_of_the_base_die. `func`: six tests (test_always_on_registers, test_maddr, test_sideband_packets, _order and _errors, test_both_ways) | Register ends of both dies; in `func` also the always-on registers | Registers of the flash channel | Yes. With the channel's real registers behind them (`real`: test_real_always_on): none | **both real** up to the register end |
| 14 | Interrupt of the base die | Flash end: registers_of_the_base_die. `func`: test_interrupt | Register ends of both dies | What raises it; who serves it | Yes | **both real** up to the pin of the strip. Nobody serves it |
| 15 | Pins beside the link: two resets, straps, chip number, reference clock, READY, CATTRIP, temperature range | `rst`. `func`: test_straps, test_ready, test_heat | Base die | Compute die = test program | Yes | **one side model**. The compute die has no circuit for them, and its plan does not name them |

Two older runs with a flash model joined parts that no run of today joins, both on circuits of 25 December, 04:59 UTC or before: 16 link modules with four
readers each, link circuits at both ends (the open core at the compute side) and no adapters (`results/link_stack.json`, 3.48 TB/s), and the expert slice
behind the link (`results/link_slice.json`; its bench is not in the repository).

### 3.3 Flash: loading, reading, rewriting, faults, heat

| # | Function | Covered by | Real circuits | Stand-ins and models | Fits today? | Verdict |
|---|---|---|---|---|---|---|
| 16 | Loading a model into the flash | Channel: weights | Flash channel | Writer = test program | Yes | **no circuit** on the compute die: "nobody writes to flash from here yet" (`rtl/npu/npu_edge_a.sv`, line 21), and `npu_flash_end` has no input for data |
| 17 | Reading experts, from the flash cells to the readers | Joined bench, 12 runs and 2 long ones | Flash end of the compute die, both adapters, both link ends, read path with 4 decoders | The rest of the strip; registers | Yes (`results/flash_end_tests.json`). 4,198,400 words, none wrong; 219.4 GB/s at a read time of 2 µs, 173.5 at 3 µs. If 1 page in 1,000 can only be read at another level: 198.6 and 202.2 GB/s, depending on the pages; with 20 in 1,000 119.2 to 123.3. 12 of 12 planted faults found (`results/flash_end_bugs.json`). Settings: one clock for both dies, data not scrambled; pages from 0 and from 1,100,000 of each lane on | **both real**, one channel, read path only |
| 18 | The same with the complete base die: block management, start-up, registers, writes beside the reads | test_whole of `whole`, 2 channels | Base die with everything; adapter and open link core at the compute side | Compute side = traffic generator | None. Never built on the common set | **never run** |
| 19 | Reading experts into the multipliers | `tb/hbf_client/run.py experts`. `tb/engine/run.py engine`. Outside run | Readers, HBM staging and FP4 tiles in front of the read path; or the whole engine, 2 channels with 4 rows | In both no link between the dies and HBM = model; in the second flash = model, too | First: older. Second: stores no verdict. Outside run: older circuits. `tb/run.py slice ROWS=16` (readers and FP8/INT4 tile behind a flash model): 7 passed, fits today, 25 December 21:27 UTC | **one side model** |
| 20 | Four stacks for one package | – | – | – | One stack times four | **calculated** |
| 21 | Rewriting worn blocks while they are read | Channel: refresh, refresh_fails, read_among_rewrites, block_counters | Flash channel | Who orders a rewrite = test program | Yes | **one side model**. When to rewrite: no circuit and no program, the cost is calculated. Open fault NEW-RD-1: a page that moves during a repeated read is answered as lost |
| 22 | Wrong cells and damaged packets on the whole way | Joined bench | As line 17 | As line 17 | Yes, as line 17. 75 of 100,000 cells wrong, ten times what the flash may have: 219.4 GB/s. 1 packet in 1,000 damaged: 213.3 GB/s. No wrong word. Which pages count as moved is a fixed function of the page number: the speed with moved pages rests on a few pages | **both real**, read path only |
| 23 | A page that cannot be corrected | Flash end: lost_page. Channel: lost_pages | Each side by itself | The other side | Yes, both | **one side model**. Repeating the step: no circuit |
| 24 | Heat: slow down, stop, shut down | `tb/hbf_boot/run.py therm`. Channel: heat. `func`: test_heat. `tb/hbf_boot/heat_loop.py` | Heat control, with the flash channel or the die level | Temperature = first-order model or test program; compute die | Yes, but the digest of `heat_loop.py` is unknown. Over the link (`whole`: test_whole_severe) and with the real sensor logic in the die (`real`: test_real_heat): none | **one side model** |
| 25 | Orderly stop before the supplies go away | Channel: stop_and_start. `func`: test_power_down | Base die | Who orders it = test program | Yes | **one side model**. Nobody orders it on the compute die |
| 26 | Keys and values that live in the flash | – | – | – | – | **no circuit** (`docs/design/soc.md`, section 6.5) |

### 3.4 Units of the compute die that meet only in a whole die

| # | Function | Covered by | Real circuits | Stand-ins and models | Fits today? | Verdict |
|---|---|---|---|---|---|---|
| 27 | The ring of weights through HBM | `tb/stage/run.sh -r +shape=0` and `+shape=2` | Staging circuit and HBM controller with one of 8 pseudo-channels | Flash side; the seven others | Yes, 25 December 21:17 UTC (`merge/results/runs.json`, stage.hbm) | **one side model**. The strip with its new HBM end has only met the simple `tb/hbm_model.sv` |
| 28 | Weights, keys and values share the HBM | `tb/hbm/run.py m4`, `eff`, `soak` | In `m4`: readers, staging, FP4 tiles and the HBM controller with all 8 pseudo-channels | Flash side = `tb/hbf_ch_model.sv`; attention = generator of reads | Older: stored on 25 December, 09:27 UTC (`results/hbm_m4.json`: 192.0 GB/s of weights beside 119 GB/s of attention reads); controller, staging circuit and tile have changed since. The full width has to be repeated (`docs/block_status.md`) | **one side model** |
| 29 | Attention with keys and values out of HBM | `tb/attn/run.py tile`, 18 tests at 8, 16, 32 and 128 rows; `perf` | Attention tile | Memory and receiver of the results = test program | Verdicts only in `docs/notes/notes_attn.md`, 26 December. Speed: yes (`results/attn_performance.json`) | **one side model**. The way out for its results has no circuit |
| 30 | The router chooses, the experts follow | `tb/vec/run.py router` and `expert`; `tb/engine/run.py engine` | Each unit by itself, small (router with 40 experts and 4 rows, expert unit with 4 rows) | The engine gets its choices from the test program | Yes for the units, 25 December 21:45 to 21:49 UTC | **one side model** |
| 31 | Sums across channels, stacks and both compute dies | `tb/engine/run.py out`, 3 tests | The sum of one channel | – | Yes, 25 December 21:36 UTC | **no circuit** beyond one channel |
| 32 | The complete strip of a channel (`rtl/npu/npu_channel.sv`) | Lint only | – | – | – | **never run**. 2,516 wires join its two halves, and no test has seen them |
| 33 | Network on the die, vector tiles | – | – | – | – | **no circuit** |
| 34 | A whole step of a model | `model/whole_step.py` | – | Everything | Yes; `results/package_model.json`, on which other tables rest, is older | **calculated** |

### 3.5 Whole die and package

| # | Function | What exists | Verdict |
|---|---|---|---|
| 35 | Control processor and its program: loading, rewrites, heat, lost pages, links | A plan (`docs/design/soc.md`, section 13) | **no circuit** |
| 36 | Way to the host | A plan (section 12) | **no circuit** |
| 37 | Both compute dies as one machine | A plan (section 12) | **no circuit** |
| 38 | Test and repair: test port, self test, spare connections, dead tiles | Base die: planned for the second round ([round2.md](../design/round2.md), point 10). Compute die: nothing | **no circuit** |
| 39 | Supply and clock of a whole die in the layout | Base die: a drawing with outlines, its wires between the parts without shorts or opens; voltage drop estimated (12 to 19 mV). Compute die: a plan of the areas | **calculated** |
| 40 | Heat of the package | `model/heat.py`, `model/heat_3d.py`, 26 December 03:43 UTC, today's files | **calculated** |

**Count of the 40 lines** at 09:01 UTC: both real 9 (4, 8, 10 to 14, 17, 22; all with one or two channels, line 12 without a link), one side model 13, never
run 3 (6, 18, 32), calculated 4 (20, 34, 39, 40), no circuit 11 (3, 5, 7, 16, 26, 31, 33, 35 to 38). Since then lines 6, 18 and 19 have had their first runs (1a).

**Two lines were missing** and were found by the second engineer:

| # | Function | What exists | Verdict |
|---|---|---|---|
| 41 | Administration commands over the link: Secure Erase, error log, bitmap of retired blocks, link counters | The base die answers them (`tb/hbf_csr`, `tb/hbf_die`). The readers of the compute die fix AxUSER[1:0] to 00 (`rtl/hbf_rd_lane_ctl.sv`, line 231): only a test program can send them | **one side model**, no circuit on the compute die |
| 42 | Start-up and training of the HBM stacks, power-down, refresh management | Not in the HBM controller (`docs/notes/notes_hbm.md`, line 75), and in no plan | **no circuit** |

## 4. What a simulation of the full chip needs and does not have

The plan is [soc.md](../design/soc.md); its own text says that nothing of its new parts exists as a circuit. The size classes are an estimate made for this
page from the tasks named there: *small* = up to 300 lines like `hbf_sbreg`, *middle* = up to 1,000 like `weight_stage` with its control, *large* = more, in
several files, like the HBM controller (1,900) or the attention tile (2,400).

| What | Number | Which (step of soc.md, section 17) |
|---|---|---|
| New circuits, small | 4 | `ss_link`, `gray_link`, the packer (2), `ring_link` (6) |
| New circuits, middle | 10 | `mesh_router` (3), `mem_end` (4), `tile_out` (5), `chan_mem` (6), `eng_adapter` (7), `pkt_if` (8), `bridge`, `host_link` (10), `list_unit` (15), `eng_copy` (18) |
| New circuits, large | 3 | `mem_node` (4), `tile_ctl` (5), `vec_tile` with its mover (9) |
| Cores to take over from outside | 2 | Ibex as control processor (8), Spatz for the vector tiles (17) |
| Changes of circuits that exist | 7 | Wider expert engine (13), general attention (14), scan mode (15), pieces of 512 bytes in `hbm_ctrl` (16), `norm_rope_q8` (17), single pages in `hbf_rd_lane` (18), state mode (19) |
| Pieces missing where the two dies meet | 5 | (a) an input for write data in `npu_edge_a`, `npu_rd_core` and `npu_flash_end`; (b) readers that end their pages when the link goes down; (c) gates and checks at the clock crossings of the compute die's end; (d) somebody who drives the base die's resets, straps and reference clock and reads READY and CATTRIP; (e) clock source, clock stations and order of the resets on the compute die |
| Base die, test and repair | 3 | Test port, self test, spare connections |
| Tops | 3 | Attention tile with its network parts, compute die, package |
| Programs | 5 | Table maker with checker, reference of a layer (1), program of the controller: start, loading, play, rewrites, faults (11), programs of the vector tiles (9), plan for keys and values (18) |
| Models for the bench | 3 | Wires with a clock for each die, host with AXI4, board (supplies, reference clock, temperatures) |
| Found by the second engineer | 3 | (f) start-up and training of the HBM stacks; (g) administration commands from the compute die; (h) who writes the base die's registers after the start, above all which die repeats a failed read (register RDCFG, bit `RETRY_HOST`: 0 after a reset, the base die repeats; the joined bench runs with both, `tb/hbf_client/hbf_side.sv` has 1, the compute die repeats) |
| **Sum** | **48** | The 17 new circuits are roughly as much RTL as the compute die has today (about 13,900 lines) |

**The five pieces between the dies.** For (a), the plan names the user, `eng_copy`, but not the way through the strip. (b) and (c) are open findings with a
described repair ([answers](../../reviews/2026-12-26_answers_to_the_later_findings.md), "Read lanes after a lost link" and "Crossings at the compute die's
end"). (d) stands in no plan. (e) has a text (soc.md, section 15) and no step that builds it.

**The smallest chain that deserves the name "chip"** is the demonstrator of soc.md, section 18: half a compute die with small sizes and all blocks real. It
needs 23 of the first 45: 15 new circuits (all but `list_unit` and `eng_copy`), Ibex, 2 tops, 4 programs (all but the plan for keys and values) and the wires with
two clocks. It needs none of the 7 changes, and the bench loads the flash. As planned, it takes flash and HBM as models. For the question at the top of this
page at least one run has to take the real base die instead (section 5, step 13).

**How often each part stands in a package:** two compute dies with 157 tiles each (32 channel strips, 64 attention tiles, 8 vector tiles, 32 memory nodes, 16
HBM ends, 2 engine adapters, bridge, host link, controller), four base dies with 16 channels each, 8 HBM stacks and 64 pairs of flash links.

**Nobody will simulate that at full size.** The run with 16 channels and stand-in flash took 4.0 minutes for 24.9 µs of the chip. A step of V4.1-Flash with
294K tokens per request takes 36 ms, which makes one to four days for one stack without any compute die, depending on the machine (calculated). So three kinds of runs have to carry the
proof together: small sizes for the function of everything, full sizes for one channel and one stack, and the step model for the rest, checked against the
first two.

**Being built since 26 December, 10:08 UTC** (branch [`work/cpu-mesh-dma`](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/tree/work/cpu-mesh-dma), unfinished):
the links with their own clock, the packer, `mesh_router` and `mesh_node`, `pkt_if` with Ibex and its program, `chan_mem` and the DMA of a flash channel, which is piece (a),
and the small processor of the base die. For (h) the setting after a reset is kept: the base die repeats, because only that way the proposed repair of NEW-RD-1 works.

## 5. In which order to add the tests

Steps 1 to 4 and 6 to 9 need no new circuit of the chip, step 5 needs one repair; from step 10 on circuits are missing.
The numbers in brackets are the lines of section 3 that a step moves.

| Step | Bench | Real parts | What it catches and no test of today does |
|---|---|---|---|
| 1 (17, 22) | **Done on 26 December.** The joined bench as a second flash side in `tb/npu/run.py`, with a test that can fail and with pages from the whole range of addresses: `tb/hbf/hbf_ch_real.sv` and `nand_model.sv` in place of `tb/hbf_ch_model.sv`, same ports | Flash end, both adapters and link ends, read path, decoders | Beats or repeats in the wrong order between the read path and the readers; speed lost by second reads |
| 2 (11) | `npu` and `stack` with 2 channels, all tests; `tb/ucie/adapter/run.py link` | Die level, adapters, both link ends | Resets and link errors with commands under way at the compute die's own end, on the repaired link |
| 3 (2, 18, 24) | `real`, all 6 tests, once also with STAGES=4; then `whole` with 2 channels | The complete base die | A reset, a stop or heat while the flash works and answers wait in the link; registers of the channel over the sideband |
| 4 (17, 18, 23) | New: flash end of the compute die, wires, complete base die with 2 channels, flash loaded before the start | Both sides of a channel, complete but for the strip behind the readers | What the real flash channel answers besides good data (page lost, too hot, half written, stopped, moved during a repeated read) at the real readers |
| 5 (10) | The three tests of `reviews/later_findings/lost_link` in `tb/npu` and on the bench of step 4, after the repair of `hbf_rd_lane_ctl` | As step 4 | Readers that wait for ever; old data that end up in a new order |
| 6 (32) | `npu_channel` in place of `npu_flash_end` in the benches of steps 1 and 4 | The complete strip | Two exchanged bundles among 2,516 wires |
| 7 (3 to 6) | Bench of step 4 with a clock for each die and every order of supplies and resets, also the compute die alone | As step 4; model of the wires with two clocks | Crossings at the compute die's end that nothing gates or checks; a reset that ends too early |
| 8 (19, 27, 31) | `expert_engine` with 2 channels; its strips hang on the base die of step 4, its HBM ports on `hbm_ctrl` with the device model | From the flash cell to the sum of a channel | Readers, link, ring and HBM refresh that stop each other; a wrong address that shows only in the sum |
| 9 (9) | `npu` with 16 channels, then `whole` with 16, one seed. Measure memory and time first | Whole stack, the compute die's own link ends | What 16 real channels do to the parts they share: sideband, READY, all of them starting at once |
| 10 (16, 21) | Bench of step 4; the compute die loads the flash over the link. Needs piece (a) and `eng_copy` | Write path of both dies | Order of writes and reads across the link; a program that fails while packets are sent again |
| 11 (5, 14, 15, 21 to 25, 35) | Controller with `pkt_if` and its program on the bench of step 10 | Program, sideband, base die | Whether rewrites fit into the pauses (all speeds count on it, today only calculated); interrupts, heat, a repeated step, the order of resets |
| 12 (28, 29) | Attention tile, `tile_ctl`, `tile_out`, `mem_node`, `mem_end`, `hbm_ctrl` | Attention and HBM | Words that come late or in another order because of refresh and of the ring beside them; results without a place |
| 13 (30, 31, 33, 34) | Demonstrator of soc.md, section 18; for some seeds with the base die of step 4 | Half a compute die, small sizes | Everything between the units: router to experts, sums across channels, counters. First check of the calculated step |
| 14 (20, 26, 37) | Two demonstrators over `bridge`, each with its base dies; keys and values in the flash | Both compute dies | Sums in another order on the two dies; stops with both directions full; an old entry that comes back from the flash |
| 15 (3, 7, 36) | Step 14 with `host_link`: cold start, load a small model, one request | Everything but wires, cells and host | The order of the whole start, and the first wrong table |

Each of these benches has to store a verdict with the digest of its sources, name every stand-in in its row, run with at least two seeds, and find ten planted
faults at its joints (exchanged bundles, a credit too few, a reset that ends too early, an answer code that is ignored). Without that, "passed" says little.