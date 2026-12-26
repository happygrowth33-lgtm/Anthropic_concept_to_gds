> **Notes of the designer of this block**, written for the other designers while the work went on. The tables between the marks are written by `python3 model/sim/package_sim.py notes`; change the rest by hand.

# The whole package over whole steps, page by page (model/sim)

(S) simulated here, (M) measured in our RTL, (C) calculated, (A) assumed. "Calculated" in the tables is always `model/whole_step.py`, row of the same name in `results/whole_step.json`.

## 1. Answer
@@ANSWER@@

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

A step has 128 requests x 8 tokens (MiniMax M4) or x 6 (DeepSeek-V4.1-Flash). Because nearly all layers of a kind are alike, most runs play one of 4 (V4.1-Flash) or one of 10 (M4) layers of every kind, and these count for the others. Whole steps differ from that by @@SHORT@@ (section 4).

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
| Engine of a stack, 16 channels, one layer (`results/engine_speed.json`) | 2 | time of the layer 0.0 % | part of the weights that goes through the ring 8 and 14 % too low |

@@FULL@@

**What decides most in DeepSeek-V4.1-Flash, pieces of 512 bytes at the port of attention, does not exist in RTL at all** (section 5, 1): both models use 9 ns per row for them.

## 4. Results
Contexts of 8K, 114K and 294K tokens, 128 requests unless the row says otherwise. "The link waits" = time without a page on the wire, per layer of experts.

<!-- cases: begin -->
| model | context | case | tok/s per user: calculated | simulated | difference | package | step, ms | TB/s per stack used | the link waits per layer, us: ring or activations / HBM / planes |
|---|---|---|---|---|---|---|---|---|---|
| MiniMax M4 | 294K | base | 29.8 | 29.1 | -2.3 % | 3,724 | 143.0 | 2.67 | 0 / 58 / 0 |
| MiniMax M4 | 294K | pinned experts | 31.8 | 30.1 | -5.3 % | 3,856 | 138.1 | 2.56 | 66 / 77 / 0 |
| MiniMax M4 | 114K | no writes | - | 30.1 | - | 3,857 | 138.1 | 2.77 | 0 / 52 / 0 |
| MiniMax M4 | 294K | no writes | - | 29.8 | - | 3,819 | 139.4 | 2.74 | 0 / 58 / 0 |
| DeepSeek-V4.1-Flash | 294K | base | 98.1 | 89.5 | -8.8 % | 11,452 | 39.2 | 1.85 | 273 / 101 / 0 |
| DeepSeek-V4.1-Flash | 294K | pinned experts | 101.3 | 90.2 | -11.0 % | 11,540 | 38.9 | 1.18 | 544 / 39 / 0 |
| DeepSeek-V4.1-Flash | 294K | 3 us, 114 planes | 92.9 | 84.7 | -8.8 % | 10,841 | 41.4 | 1.75 | 186 / 147 / 89 |
| DeepSeek-V4.1-Flash | 294K | heat limit on average, pinned experts | 90.8 | 76.6 | -15.6 % | 9,810 | 45.8 | 0.43 | 496 / 413 / 0 |
| DeepSeek-V4.1-Flash | 114K | no writes | - | 92.8 | - | 11,885 | 37.8 | 1.92 | 198 / 104 / 0 |
| DeepSeek-V4.1-Flash | 294K | no writes | - | 89.6 | - | 11,463 | 39.2 | 1.85 | 271 / 101 / 0 |
<!-- cases: end -->

Base case with other seeds, several steps in a row, and whole steps (all layers played):

<!-- steps: begin -->
| model | context | seed | steps x layers played | every step, ms | tok/s per user | package | use of the flash |
|---|---|---|---|---|---|---|---|
| MiniMax M4 | 294K | 1 | 1 x 8 | 142.97 | 29.1 | 3,724 | 87 % |
| DeepSeek-V4.1-Flash | 294K | 1 | 1 x 13 | 39.23 | 89.5 | 11,452 | 60 % |
<!-- steps: end -->

Layers of the base case and with experts in HBM (294K):

<!-- layers: begin -->
| model | case | layer | how many | from its start to the activations, us: calculated / simulated | whole layer, us: calculated / simulated | shortest and longest layer |
|---|---|---|---|---|---|---|
| MiniMax M4 | base | experts (with 4 dense ones before it), the first one with the end of the step before | 1 | 4,525 / 4,427 | 13,337 / 17,012 | 17,012 to 17,012 |
| MiniMax M4 | base | experts | 63 | 968 / 929 | 1,984 / 1,999 | 1,995 to 2,003 |
| MiniMax M4 | pinned experts | experts (with 4 dense ones before it), the first one with the end of the step before | 1 | 4,479 / 4,427 | 13,301 / 15,718 | 15,718 to 15,718 |
| MiniMax M4 | pinned experts | experts | 63 | 860 / 859 | 1,861 / 1,942 | 1,941 to 1,945 |
| DeepSeek-V4.1-Flash | base | window of 1,024, the first one with the end of the step before | 2 | 334 / 323 | 1,751 / 2,120 | 772 to 3,468 |
| DeepSeek-V4.1-Flash | base | lists of their own | 3 | 860 / 868 | 1,245 / 1,315 | 1,315 to 1,315 |
| DeepSeek-V4.1-Flash | base | lists used again | 30 | 366 / 420 | 751 / 829 | 819 to 844 |
| DeepSeek-V4.1-Flash | base | lists of their own, first | 1 | 1,354 / 1,331 | 1,738 / 1,733 | 1,733 to 1,733 |
| DeepSeek-V4.1-Flash | base | again, new lists | 4 | 689 / 708 | 1,074 / 1,111 | 1,111 to 1,111 |
| DeepSeek-V4.1-Flash | pinned experts | window of 1,024, the first one with the end of the step before | 2 | 334 / 318 | 1,739 / 2,156 | 790 to 3,521 |
| DeepSeek-V4.1-Flash | pinned experts | lists of their own | 3 | 860 / 859 | 1,234 / 1,346 | 1,346 to 1,346 |
| DeepSeek-V4.1-Flash | pinned experts | lists used again | 30 | 343 / 379 | 717 / 808 | 787 to 836 |
| DeepSeek-V4.1-Flash | pinned experts | lists of their own, first | 1 | 1,354 / 1,332 | 1,727 / 1,786 | 1,786 to 1,786 |
| DeepSeek-V4.1-Flash | pinned experts | again, new lists | 4 | 683 / 692 | 1,057 / 1,136 | 1,136 to 1,136 |
<!-- layers: end -->

## 5. Calculated and simulated: which of the two is wrong
@@REASONS@@

One thing changed at a time, layers of one kind in a row, 294K (`python3 model/sim/package_sim.py why`, list `one_change` of `results/package_sim.json`):

<!-- why: begin -->
| case | what is changed | a layer, us | from its start to the activations | the link waits, us: ring or activations / HBM / planes | part of the weights that goes through the ring |
|---|---|---|---|---|---|
<!-- why: end -->

## 6. For the designers of circuits and programs
@@FINDINGS@@

## 7. Writing worn blocks again
@@CARE@@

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
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 64 at a time, as built | 11,964 | 7,109 | 10.02 | 29.8 -> 27.8 (-6.7 %) | 3,563 |
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 128 at a time | 11,964 | 3,779 | 3.18 | 29.8 -> 29.2 (-2.2 %) | 3,734 |
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 64 at a time, erases beside programs | 11,964 | 6,711 | 8.53 | 29.8 -> 28.1 (-5.8 %) | 3,599 |
| MiniMax M4 | 294K | only the end of a step: 6.98 ms | 128 at a time, erases beside programs | 11,964 | 2,231 | 1.38 | 29.8 -> 29.5 (-1.0 %) | 3,782 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 64 at a time, as built | 11,964 | 4,094 | 5.60 | 29.8 -> 28.7 (-3.9 %) | 3,672 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 128 at a time | 11,964 | 0 | 0.00 | 29.8 -> 29.8 (-0.0 %) | 3,819 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 64 at a time, erases beside programs | 11,964 | 3,413 | 4.11 | 29.8 -> 29.0 (-2.9 %) | 3,710 |
| MiniMax M4 | 294K | up to the first read of the next step: 11.41 ms | 128 at a time, erases beside programs | 11,964 | 0 | 0.00 | 29.8 -> 29.8 (-0.0 %) | 3,819 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 64 at a time, as built | 2,265 | 2,265 | 0.71 | 92.9 -> 91.2 (-1.8 %) | 11,668 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 128 at a time | 2,265 | 2,265 | 0.08 | 92.9 -> 92.7 (-0.2 %) | 11,861 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.43 | 92.9 -> 91.8 (-1.1 %) | 11,752 |
| DeepSeek-V4.1-Flash | 114K | only the end of a step: 2.55 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.08 | 92.9 -> 92.7 (-0.2 %) | 11,861 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 64 at a time, as built | 2,265 | 2,265 | 0.40 | 92.9 -> 91.9 (-1.1 %) | 11,761 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 128 at a time | 2,265 | 2,265 | 0.03 | 92.9 -> 92.8 (-0.1 %) | 11,875 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.13 | 92.9 -> 92.5 (-0.3 %) | 11,846 |
| DeepSeek-V4.1-Flash | 114K | up to the first read of the next step: 2.88 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.03 | 92.9 -> 92.8 (-0.1 %) | 11,875 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 64 at a time, as built | 2,265 | 2,265 | 0.71 | 89.6 -> 88.0 (-1.8 %) | 11,262 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 128 at a time | 2,265 | 2,265 | 0.08 | 89.6 -> 89.4 (-0.2 %) | 11,441 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.43 | 89.6 -> 88.6 (-1.1 %) | 11,340 |
| DeepSeek-V4.1-Flash | 294K | only the end of a step: 2.55 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.08 | 89.6 -> 89.4 (-0.2 %) | 11,441 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 64 at a time, as built | 2,265 | 2,265 | 0.40 | 89.6 -> 88.7 (-1.0 %) | 11,348 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 128 at a time | 2,265 | 2,265 | 0.03 | 89.6 -> 89.5 (-0.1 %) | 11,454 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 64 at a time, erases beside programs | 2,265 | 2,265 | 0.13 | 89.6 -> 89.3 (-0.3 %) | 11,427 |
| DeepSeek-V4.1-Flash | 294K | up to the first read of the next step: 2.88 ms | 128 at a time, erases beside programs | 2,265 | 2,265 | 0.03 | 89.6 -> 89.5 (-0.1 %) | 11,454 |
<!-- care: end -->

## 8. Second reads, keys and values from flash
@@RETRY@@

## 9. Tests of the simulator itself
@@TESTS@@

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
