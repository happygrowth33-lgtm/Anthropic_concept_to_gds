# Our own review of the roofline and of the matrix behind it

25 December 2026, on commit `3d981e5`. Four reviewers had one question each: are the numbers right, does the model match the circuit, does the evidence carry the claims, do the physical limits hold?
A second reader then tried to refute every finding. This page gives the result, with the new calculations that followed. Everything marked *calculated* has no simulation behind it.

## In short

- **3.07 TB/s per stack holds, under four conditions:** flash that reads a page in 2 µs, at least 94 planes per channel, parts that run at 1 GHz, and flash that is still cool. The result table in the README named only the first. The last one ends after 29 ms.
- **For hours at a time, heat decides, not the circuit: about 0.6 TB/s** (0.47 to 0.79, calculated twice). We had said 0.94, with cooling water of about 22 °C and a base die of 5.6 W. Both were too kind.
- **MiniMax M4 stays close to the value we gave as long as heat is no limit:** 29.8 instead of 31.4 tok/s per user for a whole step (calculated). For hours it is 6.5, or 24.8 with eight stacks of 8 dies instead of four with 16.
- **DeepSeek-V4.1-Flash does not:** 98.1 instead of 133.8 tok/s per user (calculated). The old value let all work of a layer overlap and counted FP8 units that have no place on the die. For hours it keeps 90.8 if most of its experts stay in HBM.
- **The matrix could turn green for the wrong reason.** Of 43 wrong inputs that a reviewer planted, 40 went through without a message. It is being rebuilt so that a missing or old result is an error.

## What a stack can give, and under which condition

| Per stack | Condition | Obtained by |
|---|---|---|
| 3.07 TB/s | Read time 2 µs, 94 planes or more per channel, 1 GHz, cooled | RTL, one channel × 16 |
| 2.80 TB/s | Read time 3 µs, 128 planes, pages stored in the order in which they are read | RTL, one channel × 16 |
| 2.49 TB/s | Read time 3 µs, 114 planes: as many of the [published plane](https://arxiv.org/abs/2607.10186) (1.43 mm²) as fit on a die of 10.975 × 16 mm | Calculated |
| 2.36 TB/s | Read time 2 µs, 72 planes: what is left if the vertical connections run at 1 Gb/s per line and take 72 mm² | Calculated |
| 2.10 TB/s | Read time 2 µs, 64 planes. Our address map knows only powers of two, and 128 published planes do not fit | Calculated |
| 1.54 TB/s | Slow parts. The base die runs on the clock of the UCIe PHY; if it cannot follow 1 GHz, the next speed grade is 16 GT/s | Specification |
| About 0.6 TB/s | For hours, 16 dies, hottest flash at 85 °C | Calculated with two programs ([heat.md](../docs/heat.md)) |

## A whole step

128 requests, 294K tokens of context, 2 µs, 128 planes. All of it is calculated. The new model plays all work in its real order (`model/whole_step.py`).

| | Before | Now, heat no limit | For hours | Why |
|---|---|---|---|---|
| M4, tok/s per user | 31.4 | 29.8 | 6.5 (5.1 to 8.5) | Attention holds up a layer for 50 % of its read time, not 23.5 %. The ring in HBM hides that, but only with 128 slots. The end of a step and worn blocks that are written again cost the rest |
| M4, tok/s per package | 4,014 | 3,818 | 833 | |
| M4, flash in use | 2.88 TB/s | 2.74 TB/s | 0.60 TB/s | |
| V4.1-Flash, tok/s per user | 133.8 | 98.1 | 29.1; 90.8 with 280 of 384 experts per layer in HBM | Attention holds up a layer for 78 % of its read time, not 18 %: 64 attention tiles fit on a compute die, not 90, and the steps wait for each other |
| V4.1-Flash, tok/s per package | 17,125 | 12,555 | 3,719; 11,623 | |
| V4.1-Flash, flash in use | 2.76 TB/s | 2.03 TB/s | 0.60; 0.51 TB/s | |

Before the new model existed, this page gave 30.6 to 31.3 for M4 and 100 to 109 for V4.1-Flash. New requests that arrive all the time lower the values further, to 25.7 with M4 and 75.0 with V4.1-Flash if heat were no limit. Tokens that crowd onto few experts cost up to 9 % with M4 and up to 20 % with V4.1-Flash.
One thing raises them: M4's report measures 4.2 to 4.6 accepted tokens per step where we count 4.16.

## Claims that were wrong or incomplete

| Claim | Right value | State |
|---|---|---|
| The ring keeps 192 GB/s while attention blocks 45 % of the time | True for short layers. A real layer (96 experts per stack) ran at 176 GB/s, because the ring could track only 64 parts | **Repaired:** 128 parts, 192.0 GB/s, 0 wrong of 350,208 results (RTL) |
| At 3 µs a stack gives 2.80, but experts only 2.60 TB/s | The order of storage was the cause. In reading order experts reach 2.80; expert behind expert 2.69 (M4) and 2.62 (V4.1-Flash); all from one plane 2.60 | Measured in RTL, results stored |
| Weights and cache of 128 requests of M4 fill four stacks | With the published plane, 114 planes per die hold 457 GiB per stack. That is enough for 85 requests: 2,557 tok/s per package at 2 µs. Speed and capacity ask for two different flash dies | Condition added |
| If every circuit ran at 739 MHz, M4 would reach 26.9 tok/s | This working point does not exist, see slow parts above: 15.8 (M4), 64.1 (V4.1-Flash) | Corrected |
| The blocks reach 1.1 to 1.2 GHz, 0.73 to 0.82 in the slow corner | 0.99 to 1.26 GHz and 0.67 to 0.84. A sign-off with reserves takes another 7 to 9 % | Corrected |
| 2.5 PFLOPS of FP8 | 128 tiles have a place: 1.78 PFLOPS in use, 2.10 at the peak | Corrected |
| 2,992 of 5,200 packages fit | At most 1,768, once the area of the compute dies counts | Search is being repeated |
| Lifetime 1.5 years (M4) and 2 (V4.1-Flash) | At full speed 0.3 and 0.4 years with the base die as built: 1,024 pages per block, rewrite after 500,000 reads. 2.5 and 3.4 with 256 pages and 1 million reads. At the speed for hours 1.4 and 11 years with M4 | Corrected; block size to be decided |
| At the heat limit a step gives a third of its speed | A fifth with M4 (6.5 tok/s per user), 30 % with V4.1-Flash (29.1). V4.1-Flash keeps nine tenths (90.8) if 280 of 384 experts per layer stay in the free HBM: the flash is then read at 0.51 TB/s only | Corrected |
| Pinned experts lift the speed above the limit of the flash | Shown for short runs of one channel, not for a whole step | Corrected |
| The FP4 rows take in 192 GB/s in the slow corner | The row that ran in the tests reaches 730 of the 750 MHz it needs. The newer one reaches 812 | Corrected |
| Model and circuit agree within 1.5 % | Within 2.2 % over all 109 runs, 0.3 % on average. The old check left 45 runs out without saying so | **Repaired** |

## The matrix

- **What was wrong:** a missing file counted as "not measured", a missing field got its default ("0 wrong results"), and removing a bad run made a requirement greener. Stored speed runs were older than the last repairs of the circuit.
- **What changes:** missing, old or failed results become errors, every row carries a digest of the sources it was made from, and a requirement is green only if a run of today's circuit meets it. Under these rules one of seven green requirements stays green for now.
- **Link to the specification:** none of the 50 requirements named a test. They are now split into single statements, each with the test that would fail if the circuit broke it. A second reader tries to refute every link. Two of three groups are through: of 212 statements, 179 have such a test, 18 have a weak one and 15 none.

## What was confirmed

- The arithmetic of the headline numbers: a reviewer's own program gives 31.3 and 133.2 tok/s from the same assumptions.
- 192.0 GB/s per channel at 2 µs, for both models, with the repaired circuit.
- 219.4 GB/s of read data per UCIe module, 16 modules per stack.
- Error correction: an independent program found no wrong word among 1.8 million, and the same strength as we had calculated.

## Still open

- Nobody has simulated a whole step, 16 channels at once, or NPU, link, base die and HBM controller in one run.
- The base die corrects raw error rates up to 7.5 × 10⁻⁵ in any page. A [measurement of chips in their usual 1-bit mode](https://arxiv.org/abs/2209.05566) found 1.2 × 10⁻⁴ to 3.0 × 10⁻³. Two calculations, the second one made to refute the first, come to the same end: no code that fits on the base die
  makes up for that mode, so the flash has to be written with a wide gap between its two states. In the same measurement that removed every error that could be seen. The code stays as it is, and the demand on the flash is now written in [hbf_base_die.md](../docs/hbf_base_die.md). A stronger code is a reserve until a flash maker names error rate, spare bytes and rewrites.
- All flash values are published assumptions. No vendor has given a read time or a number of planes for HBF.

How to check: the whole step is `python model/whole_step.py --check`, heat is `python model/heat.py --check`. The ring is in `results/m4_ROWS2_HA_W18_PART_LG6_slots6.json` (64 parts) and `..._PART_LG7_slots7.json` (128), the order of storage in `results/m4_ROWS2_HA_W17_MEM_LG21_3us_*.json`, the comparison of model and circuit is `python model/package_model.py --check`.
