> **Notes of the designer of this block**, written for the other designers while the work went on. The tables between the marks are written by `python3 model/sim/package_sim.py notes`; change the rest by hand.

# The whole package over whole steps, page by page (model/sim)

(S) simulated here, (M) measured in our RTL, (C) calculated, (A) assumed. "Calculated" in the tables is always `model/whole_step.py`, row of the same name in `results/whole_step.json`.

## 0. What a second engineer found (26 December 2026, 17:06 UTC)
All values of section 1 repeat to the digit. A program of their own for the same steps, without rows and queues of HBM, agrees with this one within 1 % when these are left out here too; with everything it gives 1.4 % more for M4 and 5 % more for V4.1-Flash. **The values to use are those of `results/package_sim_checked.json`** (`python3 model/sim/rows.py`, 75 runs of the second engineer and 5 added later, see the end of this section), 128 requests of 294K tokens, nothing measured:

| | tok/s per user | per package | TB/s per stack |
|---|---|---|---|
| M4, everything planned, engine registers live (3, 4), background (1, 2), lead 2 | 29.1 (114K: 29.2) | 3,724 | 2.67 |
| V4.1-Flash, everything planned, 8-bit activations | 87.6 (90.8) | 11,213 | 1.81 |
| V4.1-Flash, everything planned, 4-bit activations | 90.2 (93.7) | 11,551 | 1.86 |
| M4, circuits of today | 26.0 (25.4) | 3,333 | 2.39 |
| V4.1-Flash, circuits of today, 4-bit activations, which their tiles need | 72.6 (73.9) | 9,296 | 1.50 |

- **The limit on open lots of tokens belongs in every row.** The tables between the marks below, `results/package_sim.json` and section 5 were made without it: V4.1-Flash 89.5 there is 87.6 with it. Sections 1 and 2 have it where they say so.
- **M4 needs live (3, 4), background (1, 2), not (2, 3), (2, 2)** as section 6 says: with those the speed depends on where in the 20 µs of an expert the choices arrive (29.1 with 294,912 tokens, 25.9 with 286,720). With (3, 4), (1, 2) it is 29.1 at every length and draw tried; one channel in RTL gives the same time for both.
- **One assumption was missing:** the index of M4 sends one score per unit of 4 keys. `docs/design/soc.md` had promised that only for units of 8 keys and more. If every score leaves the tile, M4 falls to 27.5. Decided: two maxima of 4 keys per group of 8 rows.
- Two values of section 4 change: M4 with experts in HBM 29.8, not 30.1; 1 weak page in 10,000 costs 41 and 33 %, not 20 and 14. `ctx=114` means 114 tokens in this program, not 114K: write 114688.
- Beside the circuits of one channel (`python3 model/sim/one_channel.py`, seven runs) the simulator is 0.5 to 1.5 % too fast with the new registers and 1 to 6 % with today's. Two tests with four channels and 12 experts of M4 are 21 and 23 % off, with registers that nobody will use; the reason is not known.
- The ring of V4.1-Flash stays at 0.33 of a layer: 0.48, which is better for one channel behind a given pause, gives 82.6 instead of 87.6 here, because its writes take HBM's time from attention.
- Of the planted errors (section 9) two change these results by less than 1 % and would not be seen.
- **Added on 2 January 2027.** The layouts that were finished until 30 December take the two result ports of today's attention tile; the plan counts on eight. Five more runs of the same simulator, played once and not repeated by the second engineer: V4.1-Flash with everything else as planned and 4-bit activations reaches 81.4 tokens per second and user with two ports and 88.2 with four (90.2 with eight; with 8 bits 79.8, 86.6 and 87.6). For hours at 0.60 TB/s per stack: 28.4 without experts in HBM, with them 75.2 and 67.4 with two ports (8 bits: 73.8 and 66.4). M4 does not feel the ports (29.1).

## 1. Answer
Whole steps of the real models (128 requests of 294K tokens), every page moved:

| | tok/s per user | per package | calculated until now | use of the flash | what the step waits for |
|---|---|---|---|---|---|
| **MiniMax M4** | **29.1** | 3,724 | 29.8, 3,818 (-2.3 %) | 87 %, 2.67 TB/s per stack | the flash: a layer lasts 1,999 us, its pages alone 1,942 |
| the same with a ring of 0.7 of a layer in HBM instead of 0.5 (there is room for it) | **29.8** | 3,809 | the same number | 89 % | the flash |
| base case, writes as the circuits and the controller program do them now | 28.6 | 3,662 | - | - | 6 ms pause per step for the rewriting |
| **DeepSeek-V4.1-Flash** | **89.5** | 11,452 | 98.1, 12,555 (-8.8 %) | 60 %, 1.85 TB/s per stack | HBM: rows for single entries, sums; and the attention between two layers |
| base case, writes as above | 88.5 | 11,325 | - | - | 0.5 ms pause per step |
| base case with the two result ports that an attention tile has today (the base case assumes eight) | 80.4 | 10,293 | 86.7, 11,101 (-7.3 %) | 54 % | attention between two layers |

- **The calculated speeds of V4.1-Flash are too high by 7 to 11 %**, also with experts in HBM (101.3 -> 90.2) and with circuits of two result ports (86.7 -> 80.4). Reasons in section 5; three of them are faults of the calculation, with a patch for two.
- **Experts in spare HBM bring less than promised:** M4 30.1 instead of 31.8, V4.1-Flash 90.2 instead of 101.3 tok/s per user, that is 3.5 and 0.8 % more than without; the best number for V4.1-Flash is 30 (92.4). Only under the heat limit they are worth it for V4.1-Flash (28.4 -> 74 to 79; calculated 90.8), for M4 they are not (6.4 -> 6.9).
- **Nobody rewrites a worn block of V4.1-Flash without a pause** (section 7), and M4 falls behind by a third of its writes per step. With the pause that the controller program has since today the price is 1 and 4 %.
- **M4 needs other registers for its lots of tokens.** With those of `tb/engine` a step takes 155.6 ms, 26.7 tok/s per user and 3,422 per package, with the new ones 143.0 ms, 29.1 and 3,724; all other M4 numbers of this page need the registers of section 6, 1, which cost nothing but RAM lines that are there.
- **Weak pages cost much more than their time**, because one late channel stops tile A in all 16 channels for the rest of the layer (seen on the circuit, section 6, 1). With 1 page in 100,000 a layer of V4.1-Flash is 46 % longer in the simulator, and whole steps take 55.7 ms (V4.1-Flash, 63.0 tok/s per user) and 184.6 ms (M4 with the new registers, 22.5).
- **V4.1-Flash loses 2 % to the limit on open lots:** 40.07 ms, 87.6 tok/s per user and 11,213 per package with the makers (294K), instead of the 89.5 of the table.
- A bound of the lead between the channels brings the loss by weak pages back to 0.5 % (V4.1-Flash) and 6 % (M4); this is not in RTL.
- **Paging keys and values of M4** between flash and HBM costs 2 % if the units are chosen two layers ahead (28.5 tok/s per user), 4 % if the layer waits for them (28.0), both with a ring of 0.4 of a layer.

## 2. What it is
`model/sim` moves every page of a step through all 64 flash channels: from the planes over the link into the lanes, into tile A or into the ring in HBM, from there into tile B, the sums, and the work of all 128 attention tiles, 16 vector tiles and 64 HBM ports between two layers of experts.
It shares the data of `model/step` (shapes of the models, times measured in RTL), but no formula. The core is C++ (`main.cpp`, `step.h`, `chain.h`, `channel.h`), compiled at the first use; one simulated millisecond needs about 0.34 s of a processor.

| Part | How it is played | Numbers from |
|---|---|---|
| Planes | 128 per channel, each busy with one read, program or erase at a time; a weak page is read 2 to 4 times; two reads may wait for a plane; pages in the order of the stream G0 G1 D0 G2 D1 ... over all planes | `docs/design/hbf_channel.md`, `model/step/package.py`: 2 us, 75 us, 3 ms (A) |
| Link and lanes | 192 GB/s per channel, 64 pages ahead per lane, window of 8 pages out of order; a second mode sends flit by flit with credits | `tb/link`, `results/link_bandwidth.json` |
| Stage | parts of experts wait in 128 slots; a part goes to tile A if its activations are there, else into the ring in HBM; experts with more tokens than the tile has rows go through HBM for every further lot | `rtl/weight_stage_ctl.sv`, `rtl/weight_stage.sv` |
| FP4 tiles | A takes the live stream, B only words from HBM (ring, experts that stay in HBM); 32 rows each, 16 with FP8 activations; one word per cycle | `rtl/engine`, `results/engine_speed.json` |
| Sums | a down part starts when all 16 channels of a stack have their gate and up results, about 1 us later; its results are written to and read from HBM, one group after the other | `rtl/engine/eng_reduce.sv` |
| HBM ports | bank pairs, one row operation every 9 ns, refresh, phases of writes and reads, cost of a change of direction, guaranteed share for attention, 4 KiB blocks and pieces of 512 bytes | `rtl/hbm`, `tb/hbm/hbm4_params.json`, `results/hbm_*.json` |
| Attention and vector tiles | every matrix, list and sum of a layer as records on 4 halves with 32 + 4 tiles; a record begins when the one before is stored; some waves of tokens follow each other | shapes: `model/step/models/*.toml`; rules: `docs/design/soc.md` |
| Network, second die | 0.47 us from record to record beside the ways that are played (together the 0.8 us that `model/step` assumes), 236 GB/s over the bridge | `docs/design/soc.md` (A) |
| Choices | drawn for every token and layer, all experts equally likely; the barrier after a layer waits for the slowest of 64 channels | `docs/design/soc.md` |

A step has 128 requests x 8 tokens (MiniMax M4) or x 6 (DeepSeek-V4.1-Flash). Because nearly all layers of a kind are alike, most runs play one of 4 (V4.1-Flash) or one of 10 (M4) layers of every kind, and these count for the others. Whole steps differ from that by 0.1 % for V4.1-Flash and 0.3 to 0.7 % for M4 (section 4).

**Off in the tables:** the limit on open lots of tokens (`rtl/engine/eng_maker.sv`; settings `makers`, `spaces`, `live_lead`). It changes M4 if the registers stay as they are, and every row with weak pages (section 6, 1).

**Not in it:** the messages of the controller and the events between the nodes (60 us per step for all of it, A), queues in the mesh (only delays and widths of the ports), the reads that copies of worn blocks need (0.2 % of the stream, C), heat over time, bit errors of the links, choices of experts that go together.

## 3. Checked against the circuits
`python3 model/sim/check_parts.py` plays 202 rows of the stored RTL runs and writes `results/package_sim_parts.json`.

| Part | Rows | Rates and times: error in the middle | worst |
|---|---|---|---|
| One channel, HBM as a plain rate (`results/m4_*.json`) | 82, of them 51 rates | 0.2 % | 1.2 % (parts of the stream that go through the ring: up to 8 %) |
| One channel with the HBM4 controller (`results/hbm_m4.json`) | 32 | 0.2 % | 4.4 % (rate of the attention blocks; the stream itself 0.9 %) |
| HBM port alone (`results/hbm_efficiency.json`, `model/step/hbm_share`) | 58 | 0.5 % and 1.1 % | 8.2 % if attention has a share of 32/256 or more. **Without a share the model is wrong by up to 100 %** (what attention gets then: 61.6 instead of 35.6 GB/s); the package never runs so |
| Link with credits (`results/link_bandwidth.json`) | 14 | 0.0 % | 1.2 % (wires of 40 cycles) |
| 16 link modules with all planes (`results/link_stack.json`) | 4 | 0.7 % | 0.8 % at 16, 24 and 32 GT/s; +12.4 % at 8 GT/s, reason not found, speed not used |
| Engine of a stack, 4 channels, pause 0.235, ring 0.5 (`results/engine_speed.json`) | 2 | time of the layer 0.0 % | part of the weights that goes through the ring 8 and 14 % too low |

**A complete channel in RTL** (`tb/perf`: tiles with 32 rows, staging, sums, HBM controller with the attention's reads, link, base die, flash cells) ran today for the first time; the bench is still under test by its designer. DeepSeek-V4.1-Flash, 24 of the 96 experts, ring of 0.464 of a layer, seven layers with the pauses of a real step, us per layer:

| pause | RTL | simulated with the rule for the start of the experts | without it |
|---|---|---|---|
| 76.8 | 160.6 | 162.7 (+1.3 %) | 158.0 (-1.6 %) |
| 90.6 | 174.5, 174.4, 175.3 | 176.5 (+0.7 to +1.2 %) | 171.8 (-1.5 to -2.0 %) |
| 134.7 | 220.4 | 220.6 (+0.1 %) | 216.0 (-2.0 %) |
| 165.5 | 250.3 | 251.5 (+0.5 %) | 246.8 (-1.4 %) |
| 181.1 | 265.5 | 267.1 (+0.6 %) | 262.4 (-1.2 %) |
| 90.6, a second read for 1 page in 1,000 | 183.9 (two layers) | 190.2 (+3.4 %) | 186.0 (+1.1 %) |

The rule came out of this comparison: tile B begins 2.8 us after the last choice, and a part goes straight into tile A only if it comes `cfg_lead` parts after the one that arrives then. It is a setting (`start`, `live_lead`), off in the tables below; it takes 1.0 % from V4.1-Flash and nothing from M4 (row "start of the experts as in the full channel").
When `results/perf_channel.json` of that bench is in the repository, `check_parts.py` compares all its runs.
With the makers of the lots (setting `makers`) and the 219.4 GB/s that the link of the circuits carries, a layer of V4.1-Flash with all 96 experts takes 663.4 us (RTL 667.0) and one of M4 with 24 experts 531.9 (RTL 547.8; without the makers 485.8).

**What decides most in DeepSeek-V4.1-Flash, pieces of 512 bytes at the port of attention, does not exist in RTL at all** (section 5, 1): both models use 9 ns per row for them.

## 4. Results
Contexts of 8K, 114K and 294K tokens, 128 requests unless the row says otherwise. "The link waits" = time without a page on the wire, per layer of experts.

<!-- cases: begin -->
| model | context | case | tok/s per user: calculated | simulated | difference | package | step, ms | TB/s per stack used | the link waits per layer, us: ring or activations / HBM / planes |
|---|---|---|---|---|---|---|---|---|---|
| MiniMax M4 | 8K | base | 30.1 | 29.2 | -2.9 % | 3,742 | 142.3 | 2.68 | 0 / 46 / 0 |
| MiniMax M4 | 114K | base | 30.1 | 29.2 | -3.1 % | 3,733 | 142.6 | 2.68 | 0 / 52 / 0 |
| MiniMax M4 | 294K | ring of 0.7 of a layer | 29.8 | 29.8 | -0.1 % | 3,809 | 139.8 | 2.73 | 0 / 58 / 0 |
| MiniMax M4 | 294K | two result ports per attention tile | 29.8 | 29.1 | -2.3 % | 3,726 | 142.9 | 2.67 | 0 / 56 / 0 |
| MiniMax M4 | 294K | pinned experts | 31.8 | 30.1 | -5.3 % | 3,856 | 138.1 | 2.56 | 66 / 77 / 0 |
| MiniMax M4 | 294K | 3 us, 114 planes | 24.9 | 24.8 | -0.6 % | 2,103 | 168.1 | 2.27 | 0 / 0 / 436 |
| MiniMax M4 | 294K | heat limit | 6.5 | 6.4 | -1.8 % | 816 | 652.5 | 0.58 | 0 / 0 / 0 |
| MiniMax M4 | 294K | heat limit, pinned experts | 7.0 | 6.9 | -1.7 % | 881 | 604.5 | 0.58 | 0 / 0 / 0 |
| MiniMax M4 | 114K | no writes | - | 30.1 | - | 3,857 | 138.1 | 2.77 | 0 / 52 / 0 |
| MiniMax M4 | 294K | no writes | - | 29.8 | - | 3,819 | 139.4 | 2.74 | 0 / 58 / 0 |
| MiniMax M4 | 114K | writes spread over the planes | - | 30.7 | - | 3,220 | 135.6 | 2.81 | 0 / 28 / 0 |
| MiniMax M4 | 294K | writes spread over the planes | 30.8 | 30.4 | -1.3 % | 3,193 | 136.8 | 2.79 | 0 / 31 / 0 |
| MiniMax M4 | 294K | writes at any moment, page by page | 6.7 | 8.4 | +24.9 % | 1,071 | 497.1 | 0.77 | 190 / 5300 / 0 |
| MiniMax M4 | 294K | writes at any moment, 64 pages at once | - | 14.4 | - | 1,849 | 288.0 | 1.33 | 1469 / 638 / 476 |
| MiniMax M4 | 294K | a second read for 1 page in 100,000 | - | 23.9 | - | 3,061 | 174.0 | 2.19 | 280 / 184 / 0 |
| MiniMax M4 | 294K | a second read for 1 page in 10,000 | - | 23.4 | - | 3,001 | 177.4 | 2.15 | 115 / 413 / 0 |
| MiniMax M4 | 294K | a second read for 1 page in 1,000 | - | 23.4 | - | 2,991 | 178.1 | 2.14 | 15 / 540 / 0 |
| MiniMax M4 | 294K | a second read for 1 page in 100 | - | 19.1 | - | 2,450 | 217.3 | 1.76 | 0 / 1106 / 0 |
| MiniMax M4 | 294K | the stage waits for late activations (proposed) | - | 28.9 | - | 3,701 | 143.9 | 2.65 | 13 / 58 / 0 |
| MiniMax M4 | 294K | the stage waits (proposed), 1 page in 100,000 | - | 28.8 | - | 3,688 | 144.4 | 2.64 | 13 / 64 / 0 |
| MiniMax M4 | 294K | start of the experts as in the full channel | - | 29.1 | - | 3,724 | 143.0 | 2.67 | 0 / 58 / 0 |
| MiniMax M4 | 294K | units of keys and values from flash, the layer waits | - | 28.0 | - | 3,582 | 148.6 | 2.57 | 38 / 113 / 0 |
| MiniMax M4 | 294K | units of keys and values from flash, chosen two layers ahead | - | 28.5 | - | 3,652 | 145.8 | 2.62 | 0 / 106 / 0 |
| DeepSeek-V4.1-Flash | 8K | base | 108.6 | 97.3 | -10.4 % | 12,457 | 36.1 | 2.01 | 129 / 115 / 0 |
| DeepSeek-V4.1-Flash | 114K | base | 102.3 | 92.8 | -9.3 % | 11,882 | 37.8 | 1.92 | 199 / 104 / 0 |
| DeepSeek-V4.1-Flash | 294K | base | 98.1 | 89.5 | -8.8 % | 11,452 | 39.2 | 1.85 | 273 / 101 / 0 |
| DeepSeek-V4.1-Flash | 294K | two result ports per attention tile | 86.7 | 80.4 | -7.3 % | 10,293 | 43.6 | 1.66 | 463 / 25 / 0 |
| DeepSeek-V4.1-Flash | 294K | 30 experts in HBM | - | 92.4 | - | 11,828 | 38.0 | 1.31 | 522 / 8 / 0 |
| DeepSeek-V4.1-Flash | 294K | pinned experts | 101.3 | 90.2 | -11.0 % | 11,540 | 38.9 | 1.18 | 544 / 39 / 0 |
| DeepSeek-V4.1-Flash | 294K | 3 us, 114 planes | 92.9 | 84.2 | -9.3 % | 10,783 | 41.7 | 1.74 | 183 / 145 / 90 |
| DeepSeek-V4.1-Flash | 294K | heat limit | 29.1 | 28.4 | -2.6 % | 3,629 | 123.8 | 0.58 | 40 / 0 / 0 |
| DeepSeek-V4.1-Flash | 294K | heat limit, pinned experts | 90.8 | 74.3 | -18.1 % | 9,513 | 47.2 | 0.42 | 347 / 0 / 0 |
| DeepSeek-V4.1-Flash | 294K | heat limit on average, pinned experts | 90.8 | 76.6 | -15.6 % | 9,810 | 45.8 | 0.43 | 496 / 413 / 0 |
| DeepSeek-V4.1-Flash | 294K | heat limit on average, 64 experts in HBM | - | 79.0 | - | 10,106 | 44.5 | 0.54 | 495 / 346 / 0 |
| DeepSeek-V4.1-Flash | 114K | no writes | - | 92.8 | - | 11,885 | 37.8 | 1.92 | 198 / 104 / 0 |
| DeepSeek-V4.1-Flash | 294K | no writes | - | 89.6 | - | 11,463 | 39.2 | 1.85 | 271 / 101 / 0 |
| DeepSeek-V4.1-Flash | 114K | writes spread over the planes | - | 92.9 | - | 11,889 | 37.8 | 1.92 | 198 / 104 / 0 |
| DeepSeek-V4.1-Flash | 294K | writes spread over the planes | 98.1 | 89.6 | -8.7 % | 11,464 | 39.2 | 1.85 | 271 / 101 / 0 |
| DeepSeek-V4.1-Flash | 294K | writes at any moment, page by page | 26.2 | 22.2 | -15.3 % | 2,840 | 158.2 | 0.46 | 1968 / 1063 / 398 |
| DeepSeek-V4.1-Flash | 294K | writes at any moment, 64 pages at once | - | 28.9 | - | 3,697 | 121.5 | 0.60 | 1662 / 278 / 527 |
| DeepSeek-V4.1-Flash | 294K | a second read for 1 page in 100,000 | - | 82.9 | - | 10,616 | 42.3 | 1.71 | 342 / 104 / 0 |
| DeepSeek-V4.1-Flash | 294K | a second read for 1 page in 10,000 | - | 76.6 | - | 9,804 | 45.8 | 1.58 | 382 / 150 / 0 |
| DeepSeek-V4.1-Flash | 294K | a second read for 1 page in 1,000 | - | 75.0 | - | 9,597 | 46.8 | 1.55 | 336 / 219 / 0 |
| DeepSeek-V4.1-Flash | 294K | a second read for 1 page in 100 | - | 69.5 | - | 8,900 | 50.5 | 1.44 | 237 / 388 / 0 |
| DeepSeek-V4.1-Flash | 294K | the stage waits for late activations (proposed) | - | 89.5 | - | 11,454 | 39.2 | 1.85 | 272 / 101 / 0 |
| DeepSeek-V4.1-Flash | 294K | the stage waits (proposed), 1 page in 100,000 | - | 89.1 | - | 11,410 | 39.4 | 1.84 | 276 / 102 / 0 |
<!-- cases: end -->

Base case with other seeds, several steps in a row, and whole steps (all layers played):

<!-- steps: begin -->
| model | context | seed | steps x layers played | every step, ms | tok/s per user | package | use of the flash |
|---|---|---|---|---|---|---|---|
| MiniMax M4 | 8K | 1 | 1 x 8 | 142.28 | 29.2 | 3,742 | 87 % |
| MiniMax M4 | 114K | 1 | 1 x 8 | 142.64 | 29.2 | 3,733 | 87 % |
| MiniMax M4 | 294K | 1 | 1 x 8 | 142.97 | 29.1 | 3,724 | 87 % |
| MiniMax M4 | 294K | 1 | 1 x 17 | 142.55 | 29.2 | 3,735 | 87 % |
| MiniMax M4 | 294K | 1 | 3 x 3 | 144.50, 142.17, 142.16 | 29.1 | 3,725 | 87 % |
| MiniMax M4 | 294K | 2 | 1 x 8 | 143.01 | 29.1 | 3,723 | 87 % |
| MiniMax M4 | 294K | 3 | 1 x 8 | 142.97 | 29.1 | 3,725 | 87 % |
| DeepSeek-V4.1-Flash | 8K | 1 | 1 x 13 | 36.07 | 97.3 | 12,457 | 65 % |
| DeepSeek-V4.1-Flash | 114K | 1 | 1 x 13 | 37.81 | 92.8 | 11,882 | 62 % |
| DeepSeek-V4.1-Flash | 294K | 1 | 1 x 13 | 39.23 | 89.5 | 11,452 | 60 % |
| DeepSeek-V4.1-Flash | 294K | 1 | 1 x 40 | 39.27 | 89.4 | 11,441 | 60 % |
| DeepSeek-V4.1-Flash | 294K | 1 | 3 x 13 | 39.27, 39.30, 39.31 | 89.3 | 11,434 | 60 % |
| DeepSeek-V4.1-Flash | 294K | 2 | 1 x 13 | 39.11 | 89.8 | 11,489 | 60 % |
| DeepSeek-V4.1-Flash | 294K | 3 | 1 x 13 | 39.29 | 89.3 | 11,434 | 60 % |
<!-- steps: end -->

Layers of the base case and with experts in HBM (294K):

<!-- layers: begin -->
| model | case | layer | how many | from its start to the activations, us: calculated / simulated | whole layer, us: calculated / simulated | shortest and longest layer |
|---|---|---|---|---|---|---|
<!-- layers: end -->

## 5. Calculated and simulated: which of the two is wrong
**DeepSeek-V4.1-Flash is calculated too fast by 7 to 11 % (18 % at the heat limit with experts in HBM), MiniMax M4 by 2 to 3 % (5 % with experts in HBM).**

MiniMax M4, base case (143.0 against 139.5 ms, -2.3 %; -3.1 % at 114K, -2.9 % at 8K), has two reasons, and **the calculation is too optimistic in both**:
- Writing worn blocks costs 3.6 ms per step here and 1.1 ms in the calculation (4.6 and 3.4 ms at 114K). Both write in the window at the end of a step first. The calculation then stretches the pauses of 42 us inside the layers until a program of 75 us fits, which no circuit does; here the rest waits before the first layer. **With a ring of 0.7 of a layer this goes away** (139.8 ms, 29.8 tok/s per user, the calculated number; found by the designer of the bus widths with this program): more of the first layer is read before the writes begin.
- A layer lasts 15 us longer (47 us at 114K), because the link waits 50 to 60 us per layer for the HBM port, which has blocks of attention and changes of direction beside the ring. The calculation compares amounts only. The layers are bound by the flash in both (1,942 us to read them).

DeepSeek-V4.1-Flash, base case (39.2 against 35.8 ms): end of the step 0.7 ms (reason 5), sums 0.4 ms (3), rows for single entries about 1.5 ms (1), the rest about 0.8 ms has no single reason (below). All reasons, the largest first:

1. **Rows of HBM for single entries (V4.1-Flash; the calculation is too low).** 30 of the 40 layers read 512 chosen entries of 288 bytes per token, each as a piece of 512 bytes in a row of its own: 6,144 rows per port and layer at 9 ns (10.1 ns with the refresh, which works on the same rows). In the calculation this costs 32 us per layer (its rows set free: 751 -> 719 us). In the simulation it costs 76 us (845 -> 770 us), because the port opens one row at a time while attention, sums and the ring wait for it together, and the slowest of 64 ports counts. **No circuit for these pieces exists**, so nobody has measured the 9 ns: this is the number to check first, because both models stand on it.
2. **The best ring is smaller than the calculation allows (M4 with experts in HBM; the calculation is wrong).** It lets the ring grow until the rest of the stream takes as long as the other parts: 0.444 of a layer. In the simulation 0.4 is the most that runs well; at 0.5 the channels fall out of step and stay so (section 6, 1). Without the ring a larger part of the stream comes after the gap: 1,942 instead of 1,861 us per layer.
3. **Sums of the down results (V4.1-Flash; the calculation is wrong).** `model/step/step.py` l. 91 counts one row for reading per pair of token and expert. `rtl/engine/eng_reduce.sv` reads one group after the other over all terms (`docs/design/soc.md` 11.2), so a pair opens as many rows for reading as for writing: 3 at V4.1-Flash, 4 at M4. Put into the calculation this makes a step 36.2 instead of 35.8 ms (98.1 -> 96.9 tok/s per user), with 35 experts in HBM 35.5 instead of 34.6 ms (101.3 -> 99.0). In the simulation the sums cost 18 and 63 us per layer; for M4 nothing.
4. **HBM behind the gap with 35 experts in HBM (V4.1-Flash).** The calculation just fits all reads of tile B, second lots (13 % of the parts have more tokens than the 16 rows of a tile) and sums into the 374 us that the stream still needs. In the simulation they need 460 us: the second lots alone cost 97 us, because their weights are written and read again between the other traffic. So 35 experts, the best number of the calculation, bring almost nothing here.
5. **End of a step (V4.1-Flash; the calculation has left something out).** 2.75 instead of 2.06 ms. The matrices behind the lookup tables ([table] in `model/step/models/deepseek-v4.1-flash.toml`, 6,144 x 25,600, two per token) are computed on the attention tiles at the start of a step, 0.33 ms; `end()` and `memory()` in `model/step/step.py` do not know them. 0.2 ms are the draft model, played here as 12 matrices one after the other (A), 0.1 ms the output matrix. With reasons 3 and 5 repaired the calculation says 96.1 instead of 98.1 tok/s per user, with 35 experts 98.2 instead of 101.3; M4 does not change (31.7 instead of 31.8 with 7 experts).
6. **Heat limit with 70 experts in HBM (V4.1-Flash, "for hours": 90.8 calculated, 74.3 simulated).** The calculation lets both tiles of a channel take rows of the same part (`joined`, planned in `docs/design/soc.md` 11.3, not in RTL). Without it, it says 83.0 itself (42.3 instead of 38.7 ms). Then the limit is not the flash at all: tile B, second lots, sums and rows of HBM need 989 us per layer, the flash at its heat limit only 819. So 70 experts are too many for the circuits of today: with 64 the simulation gives 78.5 tok/s per user if the limit holds on average over a step, with 70 it gives 76.6. If the base die spaces the reads evenly, as its light throttling does (`thr_gap` in `rtl/hbf/hbf_therm.sv`), it is 74.3 with 70. **The calculation is wrong for the circuits of today**; with `joined` (32 rows), free sums and rows of 9 ns the simulation comes to 826 us per layer, the calculation says 818.
7. **Writes at any moment.** `unplanned` in `model/step/flash.py` stops the stream during every program and counts one channel. In the simulation the stream runs on until it meets the busy plane (64 pages are on their way per lane), which helps M4 (8.4 instead of 6.7); but every layer waits for the slowest of 64 channels, which costs V4.1-Flash more (22.2 instead of 26.2). Programs that come 64 at a time, one per plane, cost less: V4.1-Flash 28.9, M4 14.4. The simulation is right in both, as far as the 75 us are. Either way half of the speed or more is lost: writes have to be planned.

8. **Two result ports, 3 us with 114 planes (V4.1-Flash, -7.3 and -9.3 %)** have the same reasons 1, 3, 4 and 5; the parts are in the table below. With 114 planes of 3 us the planes themselves hold the link back for 82 us per layer.

9. **Start of the experts (V4.1-Flash; both are wrong).** The first runs of a channel with all its circuits (`tb/perf`, section 3) show that tile B begins 2.8 us after the last choice, and that a part goes straight into tile A only if it comes at least two parts (`cfg_lead`; M4: one) after the one that arrives then. If the ring is full at this moment, the stream stands still for about 8 us. Neither the calculation nor the rows of the table have this rule. Played with it, a layer of V4.1-Flash is 1.1 % longer (848 instead of 839 us, 8 layers in a row).

What is left, about 30 us in front of the activations and 20 us behind them per layer of V4.1-Flash, has no single reason: four waves of tokens meet at tiles, vector tiles and ports that work in a fixed order. Delays between the records are not it: without any of them a layer is 4 us shorter.

One thing changed at a time, layers of one kind in a row, 294K (`python3 model/sim/package_sim.py why`, list `one_change` of `results/package_sim.json`):

<!-- why: begin -->
| case | what is changed | a layer, us | from its start to the activations | the link waits, us: ring or activations / HBM / planes | part of the weights that goes through the ring |
|---|---|---|---|---|---|
| V4.1-Flash base | as it is | 845 ± 6 | 419 | 141 / 112 / 0 | 0.41 |
| V4.1-Flash base | a row takes 9 ns with the refresh in it | 826 ± 5 | 408 | 137 / 98 / 0 | 0.41 |
| V4.1-Flash base | rows open at once | 770 ± 2 | 365 | 150 / 30 / 0 | 0.41 |
| V4.1-Flash base | 32 rows in a tile | 821 ± 1 | 421 | 120 / 111 / 0 | 0.34 |
| V4.1-Flash base | sums cost HBM nothing | 828 ± 2 | 420 | 127 / 111 / 0 | 0.41 |
| V4.1-Flash base | 9 ns, 32 rows, no sums | 808 ± 0 | 410 | 122 / 97 / 0 | 0.34 |
| V4.1-Flash base | no pause of the port at a change to attention | 840 ± 5 | 414 | 146 / 102 / 0 | 0.41 |
| V4.1-Flash base | the stream waits up to 20 us for a down part | 862 ± 2 | 420 | 162 / 110 / 0 | 0.41 |
| V4.1-Flash base | ring of 0.15 of a layer | 904 ± 2 | 394 | 266 / 49 / 0 | 0.25 |
| V4.1-Flash base | ring of 0.5 of a layer | 951 ± 11 | 425 | 95 / 241 / 13 | 0.57 |
| V4.1-Flash base | ring of 0.7 of a layer | 1,076 ± 6 | 426 | 0 / 340 / 97 | 0.69 |
| V4.1-Flash 35 experts in HBM | as it is | 839 ± 8 | 379 | 414 / 41 / 0 | 0.16 |
| V4.1-Flash 35 experts in HBM | a row takes 9 ns with the refresh in it | 820 ± 8 | 369 | 402 / 36 / 0 | 0.16 |
| V4.1-Flash 35 experts in HBM | rows open at once | 734 ± 8 | 335 | 347 / 11 / 0 | 0.16 |
| V4.1-Flash 35 experts in HBM | 32 rows in a tile | 742 ± 0 | 378 | 366 / 1 / 0 | 0.06 |
| V4.1-Flash 35 experts in HBM | sums cost HBM nothing | 776 ± 7 | 378 | 388 / 10 / 0 | 0.16 |
| V4.1-Flash 35 experts in HBM | 9 ns, 32 rows, no sums | 731 ± 0 | 369 | 355 / 1 / 0 | 0.06 |
| V4.1-Flash 35 experts in HBM | no pause of the port at a change to attention | 838 ± 8 | 378 | 413 / 41 / 0 | 0.16 |
| V4.1-Flash 35 experts in HBM | the stream waits up to 20 us for a down part | 831 ± 8 | 378 | 428 / 24 / 0 | 0.15 |
| V4.1-Flash 35 experts in HBM | ring of 0.2 of a layer | 893 ± 7 | 384 | 350 / 138 / 0 | 0.30 |
| V4.1-Flash 35 experts in HBM | ring of 0.33 of a layer | 948 ± 7 | 396 | 287 / 236 / 0 | 0.41 |
| V4.1-Flash 35 experts in HBM | ring of 0.6 of a layer | 1,058 ± 6 | 421 | 137 / 459 / 0 | 0.66 |
| V4.1-Flash 70 experts in HBM, heat limit on average | as it is | 1,006 ± 8 | 378 | 418 / 320 / 0 | 0.16 |
| V4.1-Flash 70 experts in HBM, heat limit on average | a row takes 9 ns with the refresh in it | 987 ± 8 | 369 | 408 / 308 / 0 | 0.16 |
| V4.1-Flash 70 experts in HBM, heat limit on average | rows open at once | 901 ± 8 | 335 | 368 / 191 / 0 | 0.16 |
| V4.1-Flash 70 experts in HBM, heat limit on average | 32 rows in a tile | 902 ± 1 | 378 | 380 / 206 / 0 | 0.07 |
| V4.1-Flash 70 experts in HBM, heat limit on average | sums cost HBM nothing | 941 ± 8 | 379 | 416 / 245 / 0 | 0.16 |
| V4.1-Flash 70 experts in HBM, heat limit on average | 9 ns, 32 rows, no sums | 826 ± 0 | 369 | 331 / 3 / 0 | 0.07 |
| V4.1-Flash 3 us 114 planes | as it is | 909 ± 5 | 426 | 63 / 161 / 82 | 0.52 |
| V4.1-Flash 3 us 114 planes | a row takes 9 ns with the refresh in it | 891 ± 5 | 417 | 67 / 140 / 82 | 0.52 |
| V4.1-Flash 3 us 114 planes | rows open at once | 794 ± 5 | 372 | 55 / 46 / 95 | 0.52 |
| V4.1-Flash 3 us 114 planes | 32 rows in a tile | 832 ± 0 | 426 | 17 / 138 / 81 | 0.46 |
| V4.1-Flash 3 us 114 planes | sums cost HBM nothing | 845 ± 5 | 426 | 26 / 142 / 80 | 0.52 |
| V4.1-Flash 3 us 114 planes | 9 ns, 32 rows, no sums | 822 ± 0 | 417 | 24 / 122 / 80 | 0.46 |
| V4.1-Flash 3 us 114 planes | ring of 0.33 of a layer | 922 ± 2 | 424 | 120 / 116 / 92 | 0.41 |
| V4.1-Flash two result ports | as it is | 940 ± 6 | 519 | 321 / 27 / 0 | 0.41 |
| V4.1-Flash two result ports | a row takes 9 ns with the refresh in it | 924 ± 6 | 510 | 312 / 21 / 0 | 0.41 |
| V4.1-Flash two result ports | rows open at once | 884 ± 2 | 481 | 292 / 2 / 0 | 0.41 |
| V4.1-Flash two result ports | 32 rows in a tile | 919 ± 0 | 519 | 306 / 23 / 0 | 0.34 |
| V4.1-Flash two result ports | sums cost HBM nothing | 922 ± 2 | 519 | 308 / 24 / 0 | 0.41 |
| V4.1-Flash two result ports | 9 ns, 32 rows, no sums | 910 ± 0 | 511 | 302 / 18 / 0 | 0.34 |
| V4.1-Flash two result ports | ring of 0.5 of a layer | 1,033 ± 5 | 529 | 246 / 155 / 11 | 0.56 |
| M4 base | as it is | 2,000 ± 1 | 929 | 0 / 57 / 0 | 0.46 |
| M4 base | a row takes 9 ns with the refresh in it | 1,990 ± 1 | 928 | 0 / 47 / 0 | 0.47 |
| M4 base | sums cost HBM nothing | 2,000 ± 1 | 930 | 0 / 57 / 0 | 0.46 |
| M4 base | no pause of the port at a change to attention | 1,968 ± 1 | 915 | 0 / 26 / 0 | 0.47 |
| M4 base | the stream waits up to 20 us for a down part | 2,050 ± 1 | 930 | 49 / 58 / 0 | 0.46 |
| M4 base | ring of 0.35 of a layer | 2,187 ± 0 | 922 | 193 / 52 / 0 | 0.36 |
| M4 base | ring of 0.7 of a layer | 2,000 ± 1 | 929 | 0 / 57 / 0 | 0.46 |
| M4 7 experts in HBM | as it is | 1,942 ± 0 | 859 | 65 / 77 / 0 | 0.41 |
| M4 7 experts in HBM | a row takes 9 ns with the refresh in it | 1,941 ± 1 | 858 | 72 / 68 / 0 | 0.41 |
| M4 7 experts in HBM | sums cost HBM nothing | 1,942 ± 0 | 860 | 64 / 77 / 0 | 0.41 |
| M4 7 experts in HBM | the stream waits up to 20 us for a down part | 1,977 ± 0 | 860 | 99 / 78 / 0 | 0.41 |
| M4 7 experts in HBM | ring of 0.3 of a layer | 2,121 ± 0 | 857 | 261 / 60 / 0 | 0.31 |
| M4 7 experts in HBM, ring of half a layer | as it is | 2,280 ± 96 | 858 | 184 / 208 / 0 | 0.48 |
| M4 7 experts in HBM, ring of half a layer | the stream waits up to 20 us for a down part | 1,921 ± 1 | 859 | 36 / 84 / 0 | 0.45 |
<!-- why: end -->

## 6. For the designers of circuits and programs
1. **Limited spaces for activations and one late channel: seen on the circuit.** `rtl/engine/eng_maker.sv` opens a lot of tokens only when a space for its gate+up inputs and one for its down inputs is free, and a space is free again only when ALL channels of the stack have its results.
   If one channel is late, the early ones meet parts whose activations are not there; `rtl/weight_stage_ctl.sv` l. 156 stores them in the ring at once. Their tile B has to read them back, but writes to HBM take nearly all of the port (50 of 800 words per us are left for reads), so the spaces stay taken, no further lot opens for tile A, and tile A stands still until the layer is over.
   Real RTL of dispatcher, stage and sums, four channels, stand-in tiles (`tb/engine/test_late.py`, results in `results/engine_late.json`; both on the branch `work/cpu-mesh-dma`, not on main), channel 0 gets no words for 8 us in the pause of a layer:

   | | undisturbed layer | with the 8 us, circuit | with the 8 us, simulator with the makers | the layer after it, circuit / simulator |
   |---|---|---|---|---|
   | DeepSeek-V4.1-Flash, 16 experts, pause 0.4 | 98.8 us | 170.3 | 168.6 | 104.6 / 130.6 |
   | MiniMax M4, 8 experts, registers of `tb/engine` (one space per kind for tile B, one gate+up space for tile A, lead 1) | 164 (simulated) | 339.0 | 266.6 | - |
   | MiniMax M4, 8 experts, registers live (2, 3), tile B (2, 2), lead 2 | 164 (simulated) | 174.0 | 172.1 | - |

   So 8 us cost 70 to 175 us, in this one layer; the next layer is nearly normal again. An earlier version of this page said that it lasts for the rest of the step: that was the simulator without the makers, and it is wrong.
   **M4: change the registers, not the circuit.** Live spaces (2, 3), spaces of tile B (2, 2), `cfg_lead` 2: 848 of the 1,024 lines of the activation RAM (544 today).
   Without them a layer of M4 lasts 2,195 us instead of 2,000 even without any weak page, because attention delays the 16 channels differently (simulated, 12 layers in a row): 26.7 instead of 29.1 tok/s per user.
   **V4.1-Flash: a bound of the lead** (proposed, simulated only, setting `ahead`): while the experts of a layer run, a channel waits as soon as it is more than one part ahead of the slowest channel of its stack; the engine has the count (`n_gone`). The 8 us then cost 8 us; with 1 page in 100,000 a layer lasts 853 us instead of 1,240 (848 without weak pages), one of M4 with the new registers 2,116 instead of 2,490 (2,000).
   A counter that only lets down parts wait (first proposal, `weight_stage_wait.patch`) is not enough: 135 us. **All rows with weak pages in the table above are made without the makers and are too good**; with them 1 page in 100,000 makes a layer of V4.1-Flash 46 % longer and one of M4 25 % (with the new registers).

2. **`cfg_ring` has to be set per model and case.** More ring is not always better: every stored word is written and read once more, and tile B computes it. Best of what was tried, in parts of a layer: M4 0.7 (29.8 tok/s per user; 0.5, used in the tables because the calculation has it: 29.1; 0.35: 9 % slower layers), with 7 experts in HBM 0.4 (0.3: 9 % slower; 0.5: the slow state of point 1), with units of keys and values from flash 0.4 (0.45: the slow state); V4.1-Flash 0.33 (0.15: 7 % slower, 0.5: 12 %, 0.7: 27 %), with 35 experts in HBM 0.05 (0.33: 13 % slower).
3. **Rows for single entries are what V4.1-Flash waits for** (section 5, 1). If the port of attention could open two rows at a time (18 ns per row, two at once), a step would be 5.6 % shorter (`test_sim.py more`, "rows twice as fast"). That is worth more than any other resource; 20 % faster tiles and vector units give 5.7 %, a bridge ten times as wide 2.1 %, a faster flash nothing.
4. **Sums:** if the words of all choices of a token lay beside each other in a row ({layer, token, group / 4, choice}), reading would open one row per token instead of one per choice: 15 us of 845 per layer of V4.1-Flash.
5. **Light throttling of the base die costs some speed when the heat limits an average.** Evenly spaced reads keep the link busy during the gap, when only the ring can take the words. If the compute die holds the reads back itself, at full speed after the activations are there, the same average gives 76.6 instead of 74.3 tok/s per user (V4.1-Flash, 70 experts in HBM), and 78.5 with 64 experts.

## 7. Writing worn blocks again
A block of 1,024 pages has to be written again after 500,000 reads: 11,929 pages per step and channel at M4 and 35 more for the keys and values of the new tokens (17,408 bytes each), 2,265 at V4.1-Flash.
The circuits and the controller program of today do it so (`docs/design/ctl.md` 7 and `docs/design/dma.md` on the branch `work/cpu-mesh-dma`, `sw/ctl/care.c`): one row of 128 blocks after the other, in chunks of 8 pages per block, only in a window in which nothing reads the flash; 64 programs at a time per channel; a block needs an erase
before its page 0, 16 planes at a time, and a page 0 starts only if 3.08 ms of the window are left. `model/sim/care.py` plays these rules into the windows that the page simulator gives (rows "no writes" above).

**What the numbers of the documents stand for:** the calculated 29.8 and 98.1 tok/s per user are none of the ways below. They let the flash write in every pause of the stream, also inside the layers, and erase beside the programs. No circuit does that today; one window per step is what exists.

- **(a) Only the window at the end of a step, no pause.** V4.1-Flash never writes a block again: its window is 2.88 ms, a page 0 needs 3.08 ms, so all 2,265 pages per step and channel stay undone. M4 leaves 4,094 of 11,964 undone (34 %) if the window lasts until the first read of the next step (LEAD in ctl.md), 7,109 (59 %) if it ends with the step.
- **(b) The next step waits until the writes keep up.** M4 294K: 5.6 ms more per step, 28.7 instead of 29.8 tok/s per user (-3.9 %); 27.8 (-6.7 %) if the window ends with the step. V4.1-Flash: 0.40 ms, 88.7 instead of 89.6 (-1.0 %).
- **(c) As (b) with 128 programs at a time:** no pause is left for M4, 0.03 ms for V4.1-Flash. With 64 at a time and pages of other planes beside the erases (order of blocks proposed in dma.md) the price of M4 is 2.9 instead of 3.9 %.
- **(d) Planes that a layer leaves out take the writes** (8 of 128, the same ones for 2 layers of M4 and 4 of V4.1-Flash), without a pause: M4 30.4 with the 105 requests for which the calculation has its 30.8 (3,193 per package), V4.1-Flash 89.6. All pages that are due are written (M4 3,736 of 3,737 pages in 20 layers in a row, V4.1-Flash 452 of 453 in 20). This needs a map of the planes and an order of pages in flash that no circuit has yet.
- **(e) Keys and values** of new tokens are in all M4 numbers; they are 0.3 % of its writes. V4.1-Flash writes none.

The page simulator itself plays the writes of the base case as follows: whatever is due is programmed before the first layer, 64 pages at a time with 16 erases beside them, and the stream waits for the end of it; pages also go into pauses of the layers that are long enough. That costs M4 3.5 ms per step, close to the 4.1 ms of the same way in the table, and V4.1-Flash nothing.

The pauses of the first rows are the smallest ones, the same in every step, that let a row of blocks end before the next one is due.

**The pause of the controller program** (head words 20 and 21 of its table, `pause` in `sw/ctl/play.c`, since today) is taken when more blocks wait than allowed. It costs nearly the same if the two words are right, and up to twice as much if not:
- M4: one row per channel may wait (word 21 = 1 per channel that the controller serves, so 32), pause of at most 8 ms: 28.6 tok/s per user (-4.1 %). With word 21 = 0 and 20 ms it is 27.7 (-7.3 %), because the windows of the steps in which nothing waits are lost.
- V4.1-Flash: at most 0.5 ms: 88.5 (-1.2 %). With 20 ms it is 83.6 (-6.6 %): its windows never start a page 0 without a pause, so a long pause writes the whole row while the package waits. Less than 0.4 ms does not keep up.
- Word 20 counts from the moment when the next step could begin and LEAD is part of it: 12.4 ms for M4 (LEAD 4.4 + 8), 0.82 ms for V4.1-Flash (0.32 + 0.5).

<!-- care: begin -->
| model | context | window | writes | pages due per step and channel | left undone without a pause | pause per step, ms | tok/s per user without any writes -> with them | package |
|---|---|---|---|---|---|---|---|---|
| MiniMax M4 | 114K | only the end of a step: 6.46 ms | 64 at a time, as built | 11,964 | 7,442 | 10.54 | 30.1 -> 28.0 (-7.1 %) | 3,583 |
| MiniMax M4 | 114K | only the end of a step: 6.46 ms | 128 at a time | 11,964 | 4,453 | 3.68 | 30.1 -> 29.3 (-2.6 %) | 3,756 |
| MiniMax M4 | 114K | only the end of a step: 6.46 ms | 64 at a time, erases beside programs | 11,964 | 7,016 | 9.04 | 30.1 -> 28.3 (-6.1 %) | 3,620 |
| MiniMax M4 | 114K | only the end of a step: 6.46 ms | 128 at a time, erases beside programs | 11,964 | 2,887 | 1.88 | 30.1 -> 29.7 (-1.3 %) | 3,805 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | 64 at a time, as built | 11,964 | 4,709 | 6.64 | 30.1 -> 28.7 (-4.6 %) | 3,680 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | 128 at a time | 11,964 | 9 | 0.03 | 30.1 -> 30.1 (-0.0 %) | 3,856 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | 64 at a time, erases beside programs | 11,964 | 4,088 | 5.14 | 30.1 -> 29.0 (-3.6 %) | 3,718 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | 128 at a time, erases beside programs | 11,964 | 0 | 0.00 | 30.1 -> 30.1 (-0.0 %) | 3,857 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | pause of the program: at most 8 ms, one row may wait in a channel | 11,964 | 4,709 | 6.76 | 30.1 -> 28.7 (-4.7 %) | 3,677 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | pause of the program: at most 8 ms, no row may wait in a channel | 11,964 | 4,709 | 7.31 | 30.1 -> 28.6 (-5.0 %) | 3,663 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | pause of the program: at most 20 ms, one row may wait in a channel | 11,964 | 4,709 | 6.83 | 30.1 -> 28.7 (-4.7 %) | 3,675 |
| MiniMax M4 | 114K | up to the first read of the next step: 10.37 ms | pause of the program: at most 20 ms, no row may wait in a channel | 11,964 | 4,709 | 10.96 | 30.1 -> 27.9 (-7.4 %) | 3,573 |
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 64 at a time, as built | 11,964 | 7,109 | 10.02 | 29.8 -> 27.8 (-6.7 %) | 3,563 |
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 128 at a time | 11,964 | 3,779 | 3.18 | 29.8 -> 29.2 (-2.2 %) | 3,734 |
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 64 at a time, erases beside programs | 11,964 | 6,711 | 8.53 | 29.8 -> 28.1 (-5.8 %) | 3,599 |
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 128 at a time, erases beside programs | 11,964 | 2,231 | 1.38 | 29.8 -> 29.5 (-1.0 %) | 3,782 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 64 at a time, as built | 11,964 | 4,094 | 5.60 | 29.8 -> 28.7 (-3.9 %) | 3,672 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 128 at a time | 11,964 | 0 | 0.00 | 29.8 -> 29.8 (-0.0 %) | 3,819 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 64 at a time, erases beside programs | 11,964 | 3,413 | 4.11 | 29.8 -> 29.0 (-2.9 %) | 3,710 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 128 at a time, erases beside programs | 11,964 | 0 | 0.00 | 29.8 -> 29.8 (-0.0 %) | 3,819 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | pause of the program: at most 8 ms, one row may wait in a channel | 11,964 | 4,094 | 5.98 | 29.8 -> 28.6 (-4.1 %) | 3,662 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | pause of the program: at most 8 ms, no row may wait in a channel | 11,964 | 4,094 | 7.00 | 29.8 -> 28.4 (-4.8 %) | 3,637 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | pause of the program: at most 20 ms, one row may wait in a channel | 11,964 | 4,094 | 6.04 | 29.8 -> 28.6 (-4.2 %) | 3,661 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | pause of the program: at most 20 ms, no row may wait in a channel | 11,964 | 4,094 | 10.96 | 29.8 -> 27.7 (-7.3 %) | 3,541 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 64 at a time, as built | 2,265 | 2,265 | 0.71 | 92.9 -> 91.2 (-1.8 %) | 11,668 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 128 at a time | 2,265 | 2,265 | 0.08 | 92.9 -> 92.7 (-0.2 %) | 11,861 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.43 | 92.9 -> 91.8 (-1.1 %) | 11,752 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.08 | 92.9 -> 92.7 (-0.2 %) | 11,861 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 64 at a time, as built | 2,265 | 2,265 | 0.40 | 92.9 -> 91.9 (-1.1 %) | 11,761 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 128 at a time | 2,265 | 2,265 | 0.03 | 92.9 -> 92.8 (-0.1 %) | 11,875 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.13 | 92.9 -> 92.5 (-0.3 %) | 11,846 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.03 | 92.9 -> 92.8 (-0.1 %) | 11,875 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | pause of the program: at most 0.5 ms, one row may wait in a channel | 2,265 | 2,265 | 0.48 | 92.9 -> 91.7 (-1.3 %) | 11,736 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | pause of the program: at most 0.5 ms, no row may wait in a channel | 2,265 | 2,265 | 0.48 | 92.9 -> 91.7 (-1.3 %) | 11,736 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | pause of the program: at most 20 ms, one row may wait in a channel | 2,265 | 2,265 | 2.79 | 92.9 -> 86.5 (-6.9 %) | 11,070 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | pause of the program: at most 20 ms, no row may wait in a channel | 2,265 | 2,265 | 2.79 | 92.9 -> 86.5 (-6.9 %) | 11,070 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 64 at a time, as built | 2,265 | 2,265 | 0.71 | 89.6 -> 88.0 (-1.8 %) | 11,262 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 128 at a time | 2,265 | 2,265 | 0.08 | 89.6 -> 89.4 (-0.2 %) | 11,441 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.43 | 89.6 -> 88.6 (-1.1 %) | 11,340 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.08 | 89.6 -> 89.4 (-0.2 %) | 11,441 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 64 at a time, as built | 2,265 | 2,265 | 0.40 | 89.6 -> 88.7 (-1.0 %) | 11,348 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 128 at a time | 2,265 | 2,265 | 0.03 | 89.6 -> 89.5 (-0.1 %) | 11,454 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.13 | 89.6 -> 89.3 (-0.3 %) | 11,427 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.03 | 89.6 -> 89.5 (-0.1 %) | 11,454 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | pause of the program: at most 0.5 ms, one row may wait in a channel | 2,265 | 2,265 | 0.48 | 89.6 -> 88.5 (-1.2 %) | 11,325 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | pause of the program: at most 0.5 ms, no row may wait in a channel | 2,265 | 2,265 | 0.48 | 89.6 -> 88.5 (-1.2 %) | 11,325 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | pause of the program: at most 20 ms, one row may wait in a channel | 2,265 | 2,265 | 2.79 | 89.6 -> 83.6 (-6.6 %) | 10,703 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | pause of the program: at most 20 ms, no row may wait in a channel | 2,265 | 2,265 | 2.79 | 89.6 -> 83.6 (-6.6 %) | 10,703 |
<!-- care: end -->

## 8. Second reads, keys and values from flash
A page whose read level has moved is read one, two or three times more (each equally likely, as `tb/hbf/nand_model.sv` draws it), and the stream, which is used in order, waits for it once the 64 pages per lane that are on their way have come.
One channel alone, link of 219.5 GB/s: 1 such page in 1,000 leaves 186.0 GB/s (-15.3 %), 20 in 1,000 117.8 GB/s (-46 %). The RTL gave 186 of 219 GB/s and -48 % (`docs/npu_hbf_design.md`, section 10).

In whole steps much more is lost, because the 16 channels of a stack wait for each other (section 6, 1): at 1 page in 1,000 M4 makes 23.4 and V4.1-Flash 75.0 tok/s per user (-19.7 % and -16.2 %), at 1 in 100 19.1 and 69.5 (-34.2 % and -22.3 %). Even 1 page in 100,000 costs -17.8 % and -7.3 %; at 1 in 1,000,000 M4 makes 28.7 (-1.3 %).

Keys and values of M4 paged between flash and HBM, 12 pages per channel and layer (`docs/design/soc.md`: use of the flash 0.908 if the layer waits for them, 0.934 if they are chosen two layers ahead; C), with a ring of 0.4 of a layer:
- The layer waits: 28.0 tok/s per user, 3,582 per package, 148.6 ms per step; a layer lasts 2,092 us, 0.93 of it is reading.
- Chosen two layers ahead: 28.5, 3,652, 145.8 ms; a layer lasts 2,048 us, 0.95 of it is reading.
- With the ring of half a layer the stack falls into the slow state of section 6, 1.

## 9. Tests of the simulator itself
`python3 model/sim/test_sim.py`:
- **More of any resource never makes a step longer:** V4.1-Flash, 12 resources, none longer than +0.00 %. Rows of HBM twice as fast -5.6 %, tiles and vector units 20 % faster -5.7 %, columns of HBM 20 % faster -2.5 %, bridge ten times as wide -2.1 %, no refresh -1.7 %, link of 240 GB/s -0.4 %, no delay in the network -0.2 %; twice the planes, half the read time, wider ports, faster expert tiles: nothing. M4: link of 240 GB/s -2.7 %, columns of HBM -2.9 %, rows -1.9 %.
- **Everything but the flash 20 to 50 times as fast = the pages alone on the link:** V4.1-Flash 23.65 against 23.59 ms (+0.2 %), M4 124.24 against 124.26 ms (0.0 %).
- **Planted errors** are seen by the comparison with the RTL rows (the test ends with return code 1 because of the four that are missed; with the 234 rows of circuits that main has on 2 January 2027 the same four are missed): 11 of 15 are seen, for example "tR 10 % longer" in 6 of 202 rows, "5 % more credits" in 4, "writes of the next layer do not wait" in 15. **Missed are four:** pages only in order (the error of one row grows from 5.2 to 6.4 %), the ring gives its room back only per expert (0.4 to 2.5 %), no refresh and rows twice as fast. No stored RTL run has the rows of HBM as its limit, so nothing in RTL would notice a wrong row time, on which V4.1-Flash stands (section 5, 1).
Ring size is not in the first test on purpose: more ring can make a layer longer (section 6, 2).

## 10. Commands
```
python3 model/sim/package_sim.py table                         # all cases with one seed into results/package_sim.json, about 7 minutes of a processor
python3 model/sim/package_sim.py table name=base model=minimax-m4 seed=2 part=1 steps=3      # one case: three whole steps, 2.5 minutes of a processor
python3 model/sim/package_sim.py try model=minimax-m4 retry=.00001 ring=.4      # one run by hand, nothing is stored; every setting of `Case` and of channel.h
python3 model/sim/package_sim.py why                           # one thing changed at a time
python3 model/sim/care.py                                      # rewriting worn blocks as the circuits do it
python3 model/sim/package_sim.py layers                        # the layers of the calculated step beside them
python3 model/sim/package_sim.py show                          # calculated, simulated, difference
python3 model/sim/package_sim.py notes                         # writes the tables of this page
python3 model/sim/package_sim.py details model=... ctx=...     # times of every record of a chain
python3 model/sim/package_sim.py trace                         # time line of one step: results/package_sim_trace.json
python3 model/sim/check_parts.py                               # rows of the RTL runs: results/package_sim_parts.json
python3 model/sim/test_sim.py more | roof | planted            # tests of the simulator
```
