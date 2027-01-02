<!-- Made by tools/filldoc.py from docs/parts/npu_hbf_design.in.md. Change the text there. -->

# NPU, HBM and HBF designed together: public models read at up to 3.07 TB/s per stack

Updated 2026-12-26. `ontology/` links every value to its source and its evidence file. Open `ontology/index.html` in a browser for a visual version. [hbf_sg3_plan.md](hbf_sg3_plan.md) sums up the HBF specification, and [hbf_base_die.md](hbf_base_die.md) describes the logic die under the flash dies. Two pages explain the most important calculations: [heat.md](heat.md), how fast a stack can be read for hours, and [step_model.md](step_model.md), how long a whole step takes.

## 1. Conclusion

- **The circuit keeps up with 3.07 TB/s per stack, but heat stops it after 29 ms.** One HBF channel reads 192.0 GB/s in RTL simulation, and a stack has 16 channels. The conditions are a flash that reads a page in 2 µs, at least 94 planes per channel, circuits at 1 GHz, and a flash that is still cool. At this speed, the hottest place of a stack with 16 dies reaches 85 °C after 29 ms. One step of MiniMax M4 takes 139 ms.
- **For hours, such a stack can be read at about 0.6 TB/s** (0.47 to 0.79), a fifth of the peak. This is calculated with 8 pJ per bit read; nobody has published a measurement. A separate program gets the same speed from the same inputs, but less with its own ones: 0.31 TB/s (0.07 to 0.50, [heat.md](heat.md)). Earlier versions of this document said 0.94.
- **Stacks of 8 dies bring most of the speed back for M4.** They can be read at 1.2 TB/s each (0.91 to 1.49). Eight of them hold the same 2 TiB as four stacks of 16 dies and give 9.6 TB/s per package instead of 2.4. The price: only four HBM4 stacks have a place beside them, the interposer grows by a tenth, and the flash wears out faster (section 10).
- **A model that fits into HBM keeps most of its experts there.** With 280 of the 384 experts of every layer in HBM, V4.1-Flash loses only a tenth of its speed to heat.

Both models in the same package, 4 HBF and 8 HBM4 stacks, 128 requests at once, a context of 294K tokens. All values in tokens per second, all calculated:

| | M4 (2.74T): one user | M4: whole package | V4.1-Flash (552B): one user | V4.1-Flash: whole package |
|---|---|---|---|---|
| If heat were no limit | 29.8 | 3,818 | 97.8 | 12,514 |
| **For hours, hottest flash at 85 °C** | **6.5** (5.1 to 8.5) | 833 | 29.1 (22.8 to 38.1) | 3,719 |
| For hours, spare HBM filled with experts | 7.0 | 897 | **90.8** (81.1 to 93.9) | 11,623 |
| For hours, eight stacks of 8 dies and 4 HBM4 | **24.8** (19.1 to 25.4), 96 requests | 2,385 | 88.2, spare HBM filled | 11,285 |
| For hours at up to 105 °C, if a flash maker confirms it, spare HBM filled | 10.4 | 1,330 | 93.9 | 12,017 |

A step reads all expert weights: 1.53 TB with M4, 0.29 TB with V4.1-Flash. A simulation of whole steps, page by page, which a second engineer has checked on 26 December, gives 29.1 and 87.6 instead of the calculated 29.8 and 97.8 of this document, and 79.8 for V4.1-Flash with the two result ports that the layouts have ([README](../README.md#results-so-far)). The model of one channel behind them agrees with all 113 RTL runs within 2.2 %, and within 0.3 % on average. For V4.1-Flash they assume that the FP8 units can do its attention, too. The circuits of today cover attention only in the form that M4 needs (section 11).

**The table counts on four more conditions that are not met yet:** rewrites of worn blocks that are placed into the pauses between the reads, eight result ports per attention tile (the circuit has two), no page that has to be read a second time (section 10), and an HBM controller that reads pieces of 512 bytes (today's reads whole blocks of 4 KiB; that costs V4.1-Flash 9 % and M4 nothing; the change is being built). If the rewrites come at any moment, M4 falls to 6.7 tok/s per user or less and V4.1-Flash to 26.2; for hours it is 3.2 and, with experts in HBM, 47.5 (section 11).

- **The condition is the NAND.** The base configuration assumes 128 planes per channel and a read time (tR) of 2 µs, as the SK hynix America paper does. In the cautious case of 3 µs, the read time in the HyPAIC paper (SK hynix is a co-author), a stack gives 2.80 TB/s if the experts are stored in the order in which they are read. With the 114 planes of published size that fit on a die it is 2.49 TB/s (calculated). No vendor has published the real values of NAND made for HBF.
- **With M4, reading from HBF sets the speed, not compute.** Without the heat limit, the flash is busy for 89 % of a step, and the FP4 units use only 10 % of their peak. With V4.1-Flash, attention and HBM set it: the flash is busy for 66 % of the time.
- **HBF pays off for models that do not fit into HBM.** The experts of M4 take 1.52 TB. With HBM4 alone, that would need 43 stacks of 36 GB. For V4.1-Flash, several GPUs that hold the model in HBM are faster per chip (section 11).
- **Lifetime and the clock in the slow corner are not solved either** (section 10). At the speeds "for hours", frequent reading uses up the flash in 1.4 years with M4, because blocks must be written again after so many reads. With the block size and the read limit that have been published it would be 11.4 years. The base die is built for larger blocks and a lower limit.
- **Under way:** the last tests of the HBF base die, and its layout. The complete base die has run with all 16 real channels at small sizes, and every line read back was right. Its link has carried 3,509 GB/s with stand-ins for the flash channels; in both runs a generator of traffic plays the compute die (section 8). **Not started:** on-die network and control processors of the compute die. A plan for them is written, checked and repaired (section 11).

## 2. Roofline

![roofline](../results/roofline.png)

- The horizontal axis is the number of operations done with 1 byte read from HBF. The vertical axis is the compute rate of one stack. **The thick line is measured in RTL**, one channel times 16. The horizontal part is the sum of the FP4 multipliers, 1,049 TFLOPS (4,096 rows of 128 multipliers, 1 GHz). With the shapes of the real experts, M4 can use 932 of them and V4.1-Flash 987.
- The thin lines are what is left with flash of 3 µs and as many planes as fit on a die, and with chips from the slow corner. **The orange band is what heat allows for hours.** Above it, a stack gets too hot; at the peak this takes 29 ms.
- The filled marks are experts of both models in the RTL, with 1 to 32 tokens per expert. Even with 32, M4 gets to 113 operations per byte and 348 TFLOPS. That is far from the bend, so HBF is the limit.
- The open marks are whole steps, calculated. They include attention, the draft model and the LM head. Experts kept in HBM move a mark to the right: they are computed without a read from HBF. For V4.1-Flash, this is how a fifth of the read speed still gives nine tenths of the tokens.

## 3. How the targets were derived

| Requirement | Basis | Formula | Now |
|---|---|---|---|
| Stack read speed of 3.07 TB/s | [OCP HBF v0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf/), speed grade 3 | 32 GT/s × 64 bits × 75 % × 16 channels | 3.07 at tR 2 µs, 2.80 at 3 µs with 128 planes (RTL). For hours 0.6 (calculated) |
| Data that last 24 hours at 85 °C | Specification, table 33 | Hottest flash at 85 °C or less | 0.6 TB/s with 16 dies, 1.2 with 8 |
| 16 UCIe modules | NPU and HBF meet only through UCIe. The specification has one module per channel | 16 modules × 192 GB/s = 3.07 TB/s | All 16 together: 3.48 TB/s, at 3 µs 2.79 TB/s (RTL of both ends of the link and of the readers, 25 December; flash, adapters and PHY were models). With the adapters, on today's circuits: 3.51 TB/s (section 8) |
| NAND reads as fast as the link | Pages of 4 KiB; every plane gives one page per tR | planes × 4 KiB ÷ tR ≥ 192 GB/s | 94 per channel needed (2 µs), or 141 (3 µs) |
| Experts and key/value cache of 128 requests fit into HBF | [M4 report](https://arxiv.org/abs/2612.11484): 384 × 64 experts of 61.9 MB, 256 bytes of cache per token in each of 68 layers | (1.527 TB in whole pages + 128 × 5.12 GB) ÷ 0.55 TB = 3.97 | 4 needed, 4 used, if a stack holds the 512 GiB of the specification. The 114 planes of published size that fit on a die hold 457 GiB: room for 85 requests |
| The compute tile takes in all that arrives | Tile input of 256 bytes per cycle | 256 B × clock ≥ 192 GB/s | 750 MHz or more needed |
| Reading goes on during attention | Amount of attention compute in M4, [MFlashKV](https://arxiv.org/abs/2612.09588) | blocked share of time ≤ 1 ÷ (1 + 192 ÷ HBM bandwidth per channel) | 51 % by the formula. 45 % still gives 3.07 TB/s, in RTL and in the calculation with layers of real size (128 places in the table of the ring). At 50 %, a short RTL run gave 2.90. This needs 205 GB/s of HBM per channel; the 173 that the base configuration has left with M4 give 3.00 (calculated) |
| Attention within 1/4 of the read time | 554M MACs per token that block, 1,024 tokens | 2 × 554M × 1,024 ÷ (0.24 × 1.94 ms) | 2.44 PFLOPS of FP8 needed. Today's plan of the compute dies has room for 128 tiles, 1.78. Attention then holds up every layer for 50 % of its read time; M4 still loses little, because the ring hides it |

The full list of formulas and states is in `ontology/objects.toml`.

## 4. NAND conditions

Read speed × 16, measured with the RTL of one channel connected to a NAND model.

| Planes per channel | Read time | Where the values come from | Stack read (TB/s) |
|---|---|---|---|
| 128 | 2 µs | **Base configuration.** Assumption of the [SK hynix America](https://arxiv.org/abs/2612.04793) paper | **3.07** |
| 128 | 3 µs | **Cautious case.** Read time of the [HyPAIC](https://arxiv.org/abs/2611.04144) paper (SK hynix is a co-author), number of planes as above. The experts are stored in the order in which they are read; expert behind expert gives 2.69 with M4 and 2.62 with V4.1-Flash | **2.80** |
| 114 | 2 µs / 3 µs | As many planes of the published size (1.43 mm²) as fit on a die. Calculated; the circuits need an address map for this number | 3.07 / 2.49 |
| 64 | 2 µs | The largest power of two that fits. Calculated | 2.10 |
| 128 | 4 µs | Our own slower case | 2.10 |
| 64 | 3 µs | Both values from the HyPAIC paper | 1.40 |
| 16 | 250/350 ns for reading on within the same block | Measured by [HBFound](https://arxiv.org/abs/2612.39128) on real NAND. With overlapping commands | 3.05 (in order), 2.64 (random) |
| 16 | as above, commands one at a time | as above | 1.83 |
| 16 | 2 µs | Number of banks in the table of the specification, one plane in each | 0.52 |
| 128 | 20 µs | Read time of ordinary NAND in SLC mode, but with 128 planes per channel | 0.42 |

- **No vendor has published the read time or the number of planes of NAND made for HBF.** The values in the table are assumptions, from the papers named there or our own. Only those of HBFound were measured, on real 3D NAND.
- **NAND is used best when reads go on within the same block.** On real NAND, opening a different block takes 4 to 6 µs, but the next page of an open block takes only 250 to 350 ns. This design reads the experts in the order in which they are stored, so almost every read is of the short kind. That is why 3.05 TB/s is possible even with the mere 16 planes per channel in the table of the specification. The condition is that the core dies (the NAND dies of the stack) accept overlapping commands. If they take only one at a time, the speed is 1.83 TB/s.
- **Ordinary NAND will not do.** A published SK hynix TLC die of 1 Tb with 300 layers or more has only a few planes. With its values, a stack 16 dies high comes to 0.02 to 0.05 TB/s. The 0.42 TB/s in the table is a different case: it assumes 128 planes per channel and only the read time is that of ordinary NAND. HBF needs a die of its own, divided into many small planes that read quickly.
- **Writing.** The base die is tested with 75 µs to program a page and 3 ms to erase a block. The 75 µs come from [arXiv 2607.10186](https://arxiv.org/abs/2607.10186). It takes them, together with a read time of 4 µs, from a published chip with 1 bit per cell. The 3 ms are our own assumption. The SK hynix America paper assumes 100 µs and 1 ms and says that the real values are not public.
- The table in the specification lists 16 banks per channel and 256 per stack. The rest of the parallelism must come from the planes inside a bank. The first version of this repository followed the example in section 4.6 of the specification and calculated with 64 banks. Those values were removed here.
- The first generation of HBF, as announced by SanDisk, has 512 GB and 1.6 TB/s. More than 3 TB/s is the goal for the 3rd generation.

## 5. How the two models are read

| | MiniMax M4 | DeepSeek-V4.1-Flash |
|---|---|---|
| Layers with experts × number of experts | 64 × 384 | 40 × 384 |
| Experts chosen by one token | 4 | 6 |
| One expert | 110 million weights, 61.9 MB | 35.39 million weights, 18.8 MB |
| Weight format | FP4, one scale for every 16 weights | FP4 (MXFP4), one scale for every 32 weights |
| Tokens computed per request and step → accepted | 8 → 4.16 (simulated in [MFlashKV](https://arxiv.org/abs/2612.09588); the [report](https://arxiv.org/abs/2612.11484) measures 4.23 to 4.6) | 6 → 3.5 |
| Weights that stay in HBM | 37.8 GB | 18.8 GB |
| Key/value cache of one request, 294K tokens | 5.12 GB in HBF. HBM keeps 0.79 GB of it: the index and the blocks that are used most | 0.26 GB, all in HBM |
| Also kept in HBF | – | Lookup table (Engram) of 197 billion parameters: 768 million rows of 264 bytes make 203 GB, or 210 GB in whole pages of 4 KiB (15 rows each) |

**Everything is read, in a fixed order.** With 128 requests, 93 to 99.8 % of the experts of a layer are used at least once (calculated from published traces of other expert models). So the design does not pick what it needs and wait for it. It streams all experts in the order in which they are stored. The first two parts of the next expert come before the third part of this one, because the third part can only be computed when the other two are done. At a tR of 3 µs this order decides over 2.80 or 2.62 TB/s. What will be read is known in advance, so the NAND latency of several µs does not show. Three principles come from [MFlashKV](https://arxiv.org/abs/2612.09588): settle early what will be read, read whole 4 KiB pages, and separate sending commands from receiving results.

**The key/value cache of M4 lives in HBF.** With 128 requests it takes 655 GB, and together with the experts it fills four stacks to 99 %. There is room for 131 requests at 294K tokens; 192 would take 114 % of the four stacks. The cache hardly costs any read speed: [MFlashKV](https://arxiv.org/abs/2612.09588) reads 205.9 MB from flash per step for 128 requests, 0.01 % of what a step reads anyway. New keys and values are written in the pauses between the reads; the model of a whole step counts them.

**HBM fills the gaps that attention leaves.** The experts of a layer can only be computed once the attention of that layer has finished. The weights that arrive in the meantime go into a ring buffer in HBM. Of the two compute tiles, one works on what comes straight from HBF and the other on what comes from HBM.

Read speed of one channel in GB/s:

| Attention takes this share | Without HBM: every layer (calculated) | four layers (RTL) | Through HBM: every layer (calculated) | four layers (RTL) |
|---|---|---|---|---|
| 10 % (M4) | 174.5 | 180.5 | 192.0 | 192.0 |
| 18 % (V4.1-Flash) | 163.1 | 170.8 | 192.0 | 192.0 |
| 23.5 % (M4) | 155.5 | 164.9 | 192.0 | 192.0 |
| 35 % (M4) | 142.2 | 153.5 | 192.0 | 192.0 |
| 45 % (M4) | 132.4 | 144.8 | 192.0 | 192.0 |
| 50 % (M4) | 128.0 | 140.8 | 192.0 | 181.2 |
| 60 % (M4) | 120.0 | 133.5 | 174.5 | 169.4 |

- "Every layer" is the case that counts: attention holds up each layer for this share of the time it takes to read the layer. It is calculated with the model of one channel and layers of real size (`model/attention_gap.py`). In the RTL runs, nothing holds up the first of the four layers, so they are faster without HBM. On all stored runs, the model is within 2.2 %.
- To reach the values with HBM, the ring needs room for half a layer (11.9 GB for M4, 3.6 GB for V4.1-Flash), and HBM must set aside 205 GB/s for every channel. With 128 GB/s and attention at 23.5 %, the read speed drops to 177.9 GB/s.

**HBM does not deliver its pin speed.** At pin speed, every HBF channel would get 300 GB/s. With the controller RTL on the HBM4 model, the measured rate is 200 GB/s for reads only and 256 GB/s for writes only. When reads and writes are mixed, they share the time. This is with 2.5 ns between reads in the same bank group (tCCD_L), the slower of two published values. With the faster one, reads reach 256 GB/s, too. The package calculation uses the slower one. While attention runs in the base configuration, the ring can take in 196 GB/s per channel with M4. With V4.1-Flash it is 178 to 211 GB/s in most of the 40 layers and 155 GB/s in 1 of them: the first one of a step, and the four that search a list of 16,384 candidates in the index.

**What keeps a whole step below 3.07 TB/s, even if heat were no limit** (calculated with all work in its real order, [step_model.md](step_model.md)):

| | M4 | V4.1-Flash |
|---|---|---|
| Length of a step | 139 ms | 36 ms |
| Attention and routing hold up a layer for this share of its read time | 50 % | 78 % |
| The end of a step (LM head, draft model, dense layers) holds up the next one for | 7.8 ms | 2.1 ms |
| Worn blocks that are written again and do not fit into the pauses | 11.4 ms | – |
| **The flash is busy for** | **89 %** of the step | **66 %** of the step |

With M4, the ring in HBM hides the pauses of attention. What is lost is lost between two steps. With V4.1-Flash, attention holds up a layer for longer than the ring can hide with the HBM that is left. Its layers are small: reading one takes less than a third of the time that a layer of M4 takes. No schedule could be faster than 31.2 tok/s per user with M4 and 128.4 with V4.1-Flash; this is the result if all work of a layer overlaps (`model/package_model.py`).

**When tokens crowd onto one expert, it is read again from HBM.** A tile takes up to 32 tokens at a time. If more tokens want an expert, one copy of it stays in the HBM ring and is computed several times, 32 tokens at a time. An expert that nobody wants is dropped as soon as it arrives. Even when one in eight experts of M4 size had four lots of tokens, HBF was still read at 192 GB/s (RTL, four layers, attention at 23.5 %). If the tokens are drawn at random from a Zipf distribution (exponent 0.5 to 1.0), 4 to 18 % of a layer is computed again. In the test above it was 37.5 %, which is more than that.

**Some of the experts are pinned in spare HBM.** Pinned experts are not read from HBF. The tile in charge of the weights from HBM computes them whenever it has time. In this table, attention holds up every layer for a third of the time it takes to read all its experts.

| Experts of V4.1-Flash size | All from HBF | 1/3 in HBM | Half in HBM |
|---|---|---|---|
| Experts computed, whole stack, every layer held up (calculated) | **3.07 TB/s** | **3.85 TB/s** | **3.83 TB/s** |
| The same in a short RTL run | 3.07 TB/s | 3.70 TB/s | 3.97 TB/s |
| Read from HBF in this run, one channel | 192.0 GB/s | 154.1 GB/s | 124.1 GB/s |
| Time for the eight layers of this run | 595 µs | 500 µs | 465 µs |

Half in HBM is no faster than a third. Pinned experts, too, can only be computed once attention is done, and then the tile for the weights from HBM and the HBM itself are busy to the end of the layer. The short runs do not show this clearly, because nothing holds up their first layer.

Filling the spare HBM of the base configuration pins 28 of the 384 experts of every layer with M4 and 140 with V4.1-Flash. If heat were no limit, this would change little: 31.8 instead of 29.8 tok/s per user with M4, 101.2 instead of 97.8 with V4.1-Flash. For hours, it decides the speed of V4.1-Flash: with 280 experts of every layer in HBM, one user gets 90.8 instead of 29.1 tok/s. M4 is too large for this. All of these are whole steps, calculated.

## 6. Package and search over configurations

The base configuration is a 2.5D package with 2 compute dies, 8 HBM4 stacks (288 GB, 19.2 TB/s) and 4 HBF stacks (2.2 TB, 12.3 TB/s) on a silicon interposer.

| Item | Value | Basis |
|---|---|---|
| Interposer | (52 + 2 × 16) × (33 + 2 × 13) = 4,956 mm² | HBF: 10.975 × 16 mm from the specification. HBM4: 11 × 13 mm, [assumption of a paper](https://arxiv.org/abs/2510.15893) |
| Place of the HBF stacks | Two each at the left and right edges of the compute dies | UCIe-A reaches only 2 mm ([2510.06513](https://arxiv.org/abs/2510.06513)) |
| UCIe modules | 16 UCIe-A x64 modules per HBF stack, the same number on the base die and on the compute die. 64 in all on the NPU side | One module is 388.8 µm wide. The bump map of the specification puts the 16 in four groups of four that take 9.4 mm of the 10.975 mm edge. The modules of the compute die must stand opposite |
| FP4 compute | 1,049 TFLOPS per stack (4,096 rows of 128 multipliers) | From 7 nm place and route: 35 mm² per stack, 138 mm² for four stacks |
| FP8 compute (attention) | 1.78 PFLOPS effective, 2.10 at the peak: 128 tiles, 348 mm². This is what today's plan of the compute dies has room for | Formula in section 3 |
| Size of the FP8 units | 16,360 rows, 94 mm² for the rows alone; a tile of 128 rows with memories and network is planned with 2.72 mm² | 64 multipliers per row, 7 nm place and route, 85 % utilization |
| HBM in use | M4 150.5 GB, V4.1-Flash 56.3 GB | Key/value cache (with M4 only its index and the blocks used most), weights that stay in HBM, ring buffer |
| HBF in use | M4 2,182 GB (99 %), V4.1-Flash 500 GB (23 %) | Experts; with M4 also the key/value cache, with V4.1-Flash the lookup table |

3,200 configurations were calculated over both models: 1 to 8 HBF stacks, 2 to 8 HBM4 stacks, 1 to 10 PFLOPS of FP8, 32 to 256 requests and four NAND conditions (`model/explore.py`). Each was calculated twice, with the spare HBM left empty and with experts pinned in it. Left out were those whose stacks do not fit along the die edge, whose blocks have no place on the compute dies, or whose HBM or HBF is too small; 806 remain. `results/explore.json` holds all of them, each twice, and a few more for a context of 114K tokens: 6,560 designs, of which 1,666 fit. The search uses the fast model in which all work of a layer overlaps. Its values are upper ends; they serve to compare packages with each other. The best designs were calculated once more with the exact model that plays all work in its real order (the fields `real_…`).

| Configuration (tR 2 µs, 128 requests) | M4: tok/s per user / in total | M4: HBF utilization | M4: power | V4.1-Flash: tok/s per user / in total | V4.1-Flash: HBF utilization | Interposer |
|---|---|---|---|---|---|---|
| **Base: 4 HBF, 8 HBM4, 1.78 PFLOPS** | 31.2 / 3,991 | 93 % | 1,422 W | 128.4 / 16,437 | 86 % | 4,956 mm² |
| Base, tR 3 µs | 28.5 / 3,654 | 94 % | 1,293 W | 119.2 / 15,256 | 88 % | 4,956 mm² |
| Base, reading only up to the heat limit | 6.5 / 830 | 99 % | 382 W | 29.0 / 3,708 | 100 % | 4,956 mm² |
| Base, experts pinned in spare HBM | 33.4 / 4,275 | 92 % | 1,491 W | 156.5 / 20,032 | 52 % | 4,956 mm² |
| 6 HBF, 6 HBM4, 1 PFLOPS | 27.9 / 3,571 | 56 % | 1,234 W | 117.0 / 14,972 | 52 % | 5,460 mm² |

- **If heat were no limit, more flash stacks would not help.** Six stacks with their FP4 units leave room for only 1 PFLOPS of FP8 on the compute dies. Attention then sets the pace, and the flash is read during 52 to 56 % of the time. With 128 requests, no design of this search is faster than the base configuration with experts pinned in spare HBM, for either model. All designs of the search have two FP4 tiles per flash channel, as the circuit does today. With one tile per channel and attention tiles in the place of the other, six flash stacks would give M4 33.5 tok/s per user, 5 % more than the base configuration with pinned experts. This is calculated (`python model/whole_step.py minimax-m4 ctx=294000 requests=128 flash=6 hbm=6 fp4=1 tiles=80`); the circuit does not exist.
- V4.1-Flash also runs with 1 HBF and 2 HBM4 stacks. With 128 requests, that gives 34.8 tok/s per user at 398 W.

**For hours, other packages win.** Here every stack is read only as fast as heat allows with 85 °C at its hottest place. The model is the slower, more exact one that plays all work in its real order (`model/explore.py --lasting`, `results/lasting.json`). 128 requests, HBM4 stacks of 36 GB, two FP4 tiles per flash channel as in today's circuit, spare HBM filled with experts where that helps. [step_model.md](step_model.md#which-package-keeps-its-speed-for-hours) has the same table with one tile per channel where that is faster:

| Package | Flash | Read for hours | Interposer | M4: one user | M4: whole package | M4: the flash lasts | V4.1-Flash: one user | V4.1-Flash: the flash lasts |
|---|---|---|---|---|---|---|---|---|
| **Base: 4 stacks of 16 dies, 8 HBM4** | 2 TiB | 2.4 TB/s | 4,956 mm² | 7.0 | 897 | 1.4 / 11.4 years | 90.8 | 1.7 / 13.4 years |
| 6 stacks of 16 dies, 6 HBM4 | 3 TiB | 3.6 TB/s | 5,460 mm² | 9.6 | 1,224 | 1.5 / 11.8 years | 70.5 | 1.8 / 14.5 years |
| 8 stacks of 16 dies, 4 HBM4 | 4 TiB | 4.8 TB/s | 5,460 mm² | 11.9 (96 requests) | 1,146 | 1.6 / 12.4 years | 52.3 | 2.1 / 16.8 years |
| 8 stacks of 12 dies, 4 HBM4 | 3 TiB | 6.4 TB/s | 5,460 mm² | 17.4 (96 requests) | 1,667 | 0.80 / 6.4 years | 87.9 | 0.96 / 7.7 years |
| 8 stacks of 8 dies, 4 HBM4 | 2 TiB | 9.6 TB/s | 5,460 mm² | 24.8 (96 requests) | 2,385 | 0.37 / 3.0 years | 88.2 | 0.62 / 5.0 years |

- The life of the flash is given twice: with the base die as built (blocks of 1,024 pages, 500,000 reads) and with [published values](https://arxiv.org/abs/2611.36929) (256 pages, 1 million reads).
- **M4 gains from lower stacks.** Eight stacks of 8 dies are the fastest package: 24.8 tok/s per user from the same 2 TiB of flash, against 7.0 in the base configuration. They do not last 5 years: 3.0 with the published values. **Eight stacks of 12 dies are the fastest package that does,** 17.4 tok/s and 6.4 years. With the base die as built, no package gives M4 more than 3.8 tok/s for 5 years: smaller blocks and flash that bears more reads come before the shape of the package.
- **V4.1-Flash gains nothing.** It fits into HBM, and eight HBM4 stacks hold more of its experts than four.
- The price of eight HBF stacks: half of the HBM bandwidth, an interposer of 5,460 instead of 4,956 mm², and a new floor plan of the compute dies, because half of the UCIe modules move to other edges and other numbers of tiles have a place. With four HBM4 stacks of 36 GB there is room for 96 requests of M4; with 48 GB it is all 128.

**Power** of the base configuration, averaged over a step, if heat were no limit:

| Item | M4 | V4.1-Flash | Basis |
|---|---|---|---|
| HBF reads | 732 W | 680 W | 8 pJ/bit ([2607.10186](https://arxiv.org/abs/2607.10186)), measured on another flash chip. Other papers use 3 to 30 ([heat.md](heat.md)) |
| UCIe | 28 W | 26 W | 0.3 pJ/bit ([2510.06513](https://arxiv.org/abs/2510.06513)) |
| HBM4 | 398 W | 369 W | Calculated from the commands counted in the controller test: writes 2.9, reads 4.2 to 5.0 pJ/bit, 8.4 W per stack at rest. Compute die side: 0.9 pJ/bit |
| FP4 units | 66 W | 69 W | 7 nm place and route. Includes the power of idle rows |
| FP8 units | 161 W | 158 W | 7 nm place and route. Includes the power of idle rows |
| Wiring on the compute dies | 38 W | 34 W | 0.024 pJ/bit/mm, from 7 nm place and route |
| **Total** | **1,422 W** | **1,335 W** | |

- The value for on-chip wiring is a lower limit, because only straight wires were measured. The published wire energy is 0.15 to 0.25 pJ/bit/mm, which is 6 to 11 times as much. With these values, the wiring alone takes 240 to 410 W.
- For hours, heat allows a fifth of these reads. The power of flash, link and FP4 units falls with them.
- **The sum is a lower end.** SRAM and control circuits are missing, because the public process kits contain no real SRAM. The four base dies are missing, too: together 114 W at this speed with M4 (5.4 W each at rest and 8.1 W per TB/s). About a fifth of that is their end of the link, which the row UCIe already counts.
- **No power limit for the package is settled.** Neither the HBF specification nor this design names one. The largest of all calculated cases of this package is 1,578 W, with M4, 192 requests and 114K tokens each: roughly 1.7 kW with the base dies.

## 7. Circuits

One channel was written in synthesizable SystemVerilog. A stack consists of 16 such channels, the package of 4 stacks. The sign ═ marks a model.

```
 compute die                                                             HBF base die                       core dies
 router → expert lists → activations
                            ↓
 sums ← SwiGLU ← FP4 tiles A, B ← staging ← 4 read lanes ← UCIe module ═ UCIe module ← page buffers ← ECC ═ NAND cells
                                     ↕
         FP8 attention tile ← HBM4 controller ═ HBM4
```

**Compute die and link.** Area and maximum clock are for 7 nm in the typical corner. They were taken after synthesis, without wires and without RAM, unless “layout” stands behind them. A dash means that there is no value yet.

| Block | What it does | Folder | Area | Maximum clock |
|---|---|---|---|---|
| Read lane | Keeps 64 commands for 4 KiB pages in flight and puts the answers, which arrive out of order, in their place. Repeats reads that failed, and asks again later for pages that the base die cannot give yet | `rtl/hbf_rd_lane.sv` | 6,629 µm² (layout) | 1,107 MHz (layout) |
| Weight staging circuit | Sends weights straight to the tile if their tokens are ready, and to the HBM ring if not. Weights that are used several times and experts pinned in HBM are also fetched here | `rtl/weight_stage.sv` | – | – |
| FP4 tile | Multiplies the weights by 32 tokens while they stream past. The sums are integers without any rounding. A tile has 4 lanes with 32 rows each; one row serves one token | `rtl/mac_tile_fp4.sv`, `rtl/pe_group_fp4.sv`, `rtl/pe_row_fp4.sv` | 8,447 µm² per row (layout) | 1,232 MHz (row, layout) |
| Expert engine | Turns the choices of the router into a list for each expert, hands the activations out to the channels, and does everything up to SwiGLU and the sum per token. Runs with 4 channels if stand-ins without arithmetic take the place of the tiles, and with 2 channels of 4 rows with the real ones | `rtl/engine/` | – | – |
| SwiGLU, norm, block choice, routing | Five separate units for everything around the matrix products | `rtl/vec/` | 261 to 14,662 µm² per unit | 1,176 MHz (slowest unit) |
| FP8 attention tile | 128 rows with 64 multipliers each. The same rows do matrix products and sparse attention (scores, softmax, sum of the values) | `rtl/attn/` | 5,761 µm² per row (layout), 0.52 mm² for the logic of a whole tile | 1,090 MHz (row, layout), 1,229 MHz (slowest part of the tile) |
| HBM4 controller | Drives 8 pseudo channels as a group and mixes writes and reads of the ring, reads for attention, and refresh | `rtl/hbm/` | – | – |
| UCIe protocol layer | Packs the AXI channels into flits and adds the ID and user bits that HBF requires. Our own circuit, with an end of its own for each die; only the start of the link and its registers use parts of the [open AXI over UCIe core](https://github.com/tenstorrent/tt-oca-harness-aou). Both ends must be ours | `rtl/link/` | – | – |
| UCIe adapter | Fills in the header and CRC of every 256-byte flit, and sends damaged flits again | `rtl/ucie/ucie_adapter*.sv` | 7,871 µm² | 1,277 MHz |

The 7 nm layout of the read lane comes from the outside review and belongs to the circuit of 25 December, 05:34 UTC. Since then the lane has been cut into control and data path, and its rules for repeated reads were repaired.

**HBF base die.** It has grown far beyond the read path. [hbf_base_die.md](hbf_base_die.md) explains what happens to a command and gives area and clock of the blocks. They are in `rtl/hbf/` and `rtl/hbf_ecc/`:

- **Read path** (`hbf_rd_*`): 4 AXI ports, 2 page buffers per plane, order of the NAND reads, reading again with shifted levels when a page cannot be corrected.
- **Error correction** (`bch_dec`, `bch_enc`): a BCH code for every 512 bits. It corrects up to 6 wrong bits and detects 7.
- **Write path** (`hbf_wr_*`): collects the pieces of a 4 KiB page, scrambles them, encodes them and has them programmed. The circuit is frozen, and its 46 tests pass.
- **Block management** (`hbf_blk*`, `hbf_cmd`): table of all blocks with 4 spare ones per plane, wear, count of the reads, and the command bus to the NAND dies.
- **Commands and registers** (`hbf_route*`, `hbf_csr*`, `hbf_log`): keeps data and administration commands apart, holds the registers and logs of the specification, raises the interrupt.
- **Start-up** (`hbf_boot*`): resets the NAND dies, finds bad blocks, and saves and restores the tables, also after a loss of power.
- **Heat** (`hbf_therm`): lets fewer reads through as the temperature rises.
- **Die level** (`hbf_base_die*`, `hbf_aon`, `hbf_rst`, `hbf_sbreg*`, `hbf_sync*`): 16 channels with a clock of their own each, the part that is always on, resets, registers over the UCIe sideband.

**The compute die and HBF are connected only through UCIe modules.** There is one module per channel, 16 per stack. A module consists of protocol layer, adapter and PHY, and both dies have the same number of them. [hbf_sg3_plan.md](hbf_sg3_plan.md), section 5, describes the link.

Three things are models. The NAND cells imitate read time and bit errors, the HBM4 device the banks and timing rules, and the PHY of UCIe delay and bit errors. A PHY of our own was started and put aside; its unfinished files are in `rtl/ucie/`.

The on-die network and the control processors of the compute die are not started. Section 11 says what is planned.

## 8. Verification

- **What is a circuit and what is a model.** In the runs that gave the speeds of the NPU, everything from the read lanes to the FP4 tiles is the circuit. One behavioral model stands for the whole flash side, link included (`tb/hbf_ch_model.sv`), another one for HBM. The read path of the base die has been run as a circuit, with the NPU's read lanes at its ports and a model only for the NAND: 192.0 GB/s per channel at a tR of 2 µs, 174.6 GB/s at 3 µs (`results/hbf_read_bandwidth.json`).
- **A whole step is calculated.** The model of one channel agrees with all 113 RTL runs within 2.2 %, 0.3 % on average (`model/package_model.py --check`). `model/whole_step.py` builds a step from it, with all work in its real order: attention, routing, HBM, and what lies between two steps. A first simulation of whole steps gives less ([README](../README.md#results-so-far)).
- **Heat is calculated three times.** `model/heat.py` contains two methods, which agree for a stack that stands alone. A separate program for the whole package ([model/heat_3d.py](../model/heat_3d.py)) gives the same speed with the same inputs. With its own, less favorable inputs, it gives 0.35 TB/s instead of 0.71, with every value at its middle ([heat.md](heat.md)). Section 1 names the middle of random draws instead, 0.31 and 0.6. Nothing is measured.
- **References of our own.** Every block is compared with a reference that shares no code with the circuit, in most cases written in Python and bit for bit. The tests are written with cocotb and run on Verilator.
- **Random traffic.** Each block runs with several seeds, with stalls in random places, reads that fail, flits that get lost, and resets in the middle of the work.
- **Real sizes.** The experts of nine models ran through the weight path at their real size, with random numbers as weights. Every result was exactly right (section 11).
- **Gates.** The netlists after routing were simulated in place of the RTL, for the INT4/INT8 row in all three processes and for our own layouts of the read lane in 7 and 2 nm. There was no difference.
- **HBM4 commands.** A second rule checker, written separately, went through every command of the long runs of the HBM4 controller. It found no violation, and no word was wrong.
- **Planted faults.** One fault at a time is put into the circuit, and the tests must notice it. The stored runs found 36 of 36 in the FP8 attention tile, and 46 of 46 in SwiGLU, norm, block choice and routing. In the read path of the base die 19 of 60 have been tried so far, and all of these were found. In error correction they found 35 of 36; the one left only costs power. In the UCIe adapter they found 91 of 91.

[block_status.md](../docs/block_status.md) shows the state of every block, with its tests, planted faults and layout.

**Under way**

- Every block gets an independent check, with a second reference and a second test bench. For error correction, this is an encoder and a decoder in C++; it has found no wrong answer so far. The checks of the other blocks are not finished.
- Reviewers read the whole design, starting from a clean copy of the repository. Their reports go into [reviews/](../reviews/README.md).

**What has not been verified**

- The final version of the base die beyond small sizes. One channel with all its real parts has passed all 35 tests on the final files, a random mixture of all commands among them, but at a small size and with one random start each. It also reads at the full rate with 128 planes. Only 2 of its 62 planted faults have been tried on these files; both were found.
- A whole stack, the whole chip or a whole step in one simulation. The largest runs are the complete base die with all 16 real channels at small sizes (55.7 MB written, 47.3 MB read back, none wrong, while three channels were reset; a generator of traffic in place of the compute die), 16 channels at full speed through the real adapters and the link ends of both dies (3,509 GB/s; with stand-ins for the flash channels, and the PHY is a model), one flash channel with all its real parts, and an expert engine with 4 channels whose tiles were stand-ins without arithmetic (2 channels of 4 rows with the real ones). On 26 December: both dies together with 2 of the 16 channels, at small sizes with all sums and at the timing of the product without arithmetic (a second engineer is checking them), and one channel of both dies at the size of the product with whole expert layers of both models ([notes](../docs/notes/notes_perf.md)). [chip_level.md](../docs/handover/chip_level.md) lists for every function whether the real circuits of both dies, one of them or none took part.
- Clock crossings, with a commercial tool.
- The PHY of UCIe, which is only a model, and the adapter against the text of the UCIe specification.
- The layouts against their circuits with a public rule set (LVS): there is none for these processes. A program of our own stands in for it on the base die (section 9).
- The weights of a real model. All runs use random numbers of the right size and shape.

## 9. GDS

Place and route was done for blocks that are copied unchanged all over the stack, and is now being done for every block of the HBF base die. Most blocks contain logic only. Of the finished ones, `hbf_wr_ctl`, `hbf_blk` and `hbf_mgt` in the base die and `npu_disp` in the NPU also hold memories, for which the kit has only dummy macros. No whole chip has been laid out yet. One whole channel of the base die has been placed with its long wires and has its clock tree, but it is not routed.

![layout](../results/layout.png)

| Block | Process | Clock asked for | Maximum clock, typical | Slow corner | Area | Power at 1 GHz, busy / idle | Violations reported by the router |
|---|---|---|---|---|---|---|---|
| Read lane | 7 nm | 1,000 ps | 1,107 MHz | 725 MHz | 6,629 µm² | 16.6 / 11.6 mW | 0 |
| Read lane | 2 nm | 900 ps | 1,139 MHz | – | 2,682 µm² | 8.0 / 6.0 mW | 0 |
| INT4/INT8 row | 7 nm | 1,000 ps | 1,212 MHz | 798 MHz | 7,112 µm² | 18.0 / 4.6 mW | 0 |
| INT4/INT8 row | 3 nm | 1,000 ps | 1,274 MHz | – | 2,987 µm² | – | 0 |
| INT4/INT8 row | 2 nm | 1,000 ps | 1,735 MHz | – | 2,986 µm² | 12.3 / 3.4 mW | 0 |
| FP4 row, first version | 7 nm | 1,000 ps | 1,092 MHz | 730 MHz | 7,578 µm² | 19.3 / 7.1 mW | 0 |
| FP4 row, first version | 2 nm | 1,000 ps | 1,556 MHz | – | 3,308 µm² | 12.1 / 4.5 mW | 0 |
| FP4 row, macro with clock gates, version before | 7 nm | 800 ps | 1,232 MHz | 812 MHz | 8,447 µm² | 19.6 / 2.2 mW | 0 |
| FP4 row, macro with clock gates | 7 nm | 800 ps | 1,247 MHz | 828 MHz | 8,447 µm² | 19.9 / 2.2 mW | 0 |
| Group of 32 FP4 rows, built from the macro | 7 nm | 1,000 ps | – | – | 289,215 µm² | – | 0 |
| FP8 row with clock gates | 7 nm | 860 ps | 1,128 MHz | 739 MHz | 6,291 µm² | 19.9 / 4.3 mW | 0 |
| SwiGLU, one lane (`swiglu_lane`) | 7 nm | 900 ps | 1,124 MHz | 748 MHz | 5,644 µm² | 12.5 / 5.2 mW | 0 |
| FP8 row of today's circuits (`fp8_row_core`) | 7 nm | 900 ps | 1,090 MHz | 720 MHz | 5,761 µm² | 19.4 / 4.1 mW | 0 |
| Attention tile: clock, reset and results along its edge; refused, its results are inverted (`attn_trunk`) | 7 nm | 1,000 ps | 2,188 MHz | 1,705 MHz | 16,251 µm² | 3.1 / 0.9 mW | 0 |
| Attention tile: clock and reset for two groups (`attn_spine`) | 7 nm | 1,000 ps | – | – | 5,760 µm² | 0.2 / 0.2 mW | 0 |
| Attention tile: takes the buses from one column to the next (`attn_turn`) | 7 nm | 1,000 ps | – | – | 27,729 µm² | 20.6 / 0.0 mW | 0 |
| Attention tile: its sequencer, the buffer for keys and values, the dividers (`attn_head`) | 7 nm | 1,000 ps | 1,041 MHz | 700 MHz | 49,885 µm² | 85.3 / 26.5 mW | 0 |
| Vector unit: norm and position code, with its memories (`norm_rope_unit`) | 7 nm | 1,000 ps | 1,003 MHz | 658 MHz | 67,991 µm² | 37.2 / 18.2 mW | 0 |
| Every kind of clock crossing once, a test piece (`hbf_sync_all`) | 7 nm | 900 ps | 3,270 MHz | 2,226 MHz | 469 µm² | 0.6 / 0.4 mW | 0 |
| Expert engine: sum over the experts of a token (`eng_reduce`) | 7 nm | 900 ps | 1,249 MHz | 830 MHz | 8,951 µm² | 17.3 / 6.7 mW | 0 |
| Compute die: dispatcher and the lists of the layers (`npu_disp`) | 7 nm | 1,000 ps | 1,139 MHz | 779 MHz | 45,865 µm² | 12.0 / 7.4 mW | 0 |
| Expert engine: which four experts a token goes to, with what weight (`router_top4`) | 7 nm | 900 ps | 1,121 MHz | 746 MHz | 9,723 µm² | 23.3 / 10.9 mW | 0 |
| Attention: best blocks of a query token (`block_topk`) | 7 nm | 900 ps | 1,186 MHz | 783 MHz | 17,546 µm² | 37.3 / 13.5 mW | 0 |
| UCIe adapter with its buffer for repeats (`ucie_adapter_wrap`) | 7 nm | 950 ps | 1,024 MHz | 681 MHz | 37,623 µm² | 13.1 / 6.4 mW | 0 |
| Link: keeps the protocol layer alive while the adapter is reset (`hbf_base_die_fdi`) | 7 nm | 900 ps | 4,123 MHz | 2,713 MHz | 88 µm² | 0.1 / 0.0 mW | 0 |
| NPU end of the registers over the sideband (`hbf_sbreg_host`) | 7 nm | 900 ps | 1,313 MHz | 870 MHz | 1,819 µm² | 2.2 / 0.9 mW | 0 |
| Base die, read path: state of a quarter of the planes (`hbf_rd_dir`) | 7 nm | 900 ps | 1,203 MHz | 793 MHz | 7,465 µm² | 11.0 / 4.7 mW | 0 |
| Base die, read path: one AXI port (`hbf_rd_port`) | 7 nm | 900 ps | 1,103 MHz | 734 MHz | 9,145 µm² | 19.6 / 9.8 mW | 0 |
| Base die, error correction: one encoder with clock gates (`bch_enc`) | 7 nm | 1,000 ps | 1,550 MHz | 1,023 MHz | 2,901 µm² | 7.2 / 0.4 mW | 0 |
| Base die, error correction: one decoder (`hbf_ecc_dec`) | 7 nm | 900 ps | 1,039 MHz | 690 MHz | 25,148 µm² | 52.9 / 3.1 mW | 0 |
| Base die, write path: list of the waiting pages (`hbf_wr_dir`) | 7 nm | 900 ps | 1,261 MHz | 841 MHz | 9,189 µm² | 15.4 / 8.2 mW | 0 |
| Base die, write path: control of the planes (`hbf_wr_pln`) | 7 nm | 900 ps | 1,092 MHz | 736 MHz | 5,216 µm² | 11.6 / 5.6 mW | 0 |
| Base die, write path: control, with 13 memories (`hbf_wr_ctl`) | 7 nm | 1,000 ps | 1,164 MHz | 793 MHz | 45,984 µm² | 30.2 / 12.9 mW | 0 |
| Base die: block management (`hbf_blk`) | 7 nm | 1,000 ps | 1,094 MHz | 738 MHz | 76,143 µm² | 19.6 / 13.6 mW | 0 |
| Base die: command bus to the NAND dies (`hbf_cmd`) | 7 nm | 900 ps | 1,826 MHz | 1,188 MHz | 7,888 µm² | 10.2 / 1.8 mW | 0 |
| Base die: split of data and administration commands (`hbf_route`) | 7 nm | 900 ps | 1,027 MHz | 709 MHz | 28,453 µm² | 24.9 / 8.9 mW | 0 |
| Base die: registers over the sideband (`hbf_sbreg`) | 7 nm | 900 ps | 1,626 MHz | 1,099 MHz | 2,046 µm² | 2.3 / 1.0 mW | 0 |
| Base die: registers, log, control of the heat (`hbf_mgt`) | 7 nm | 900 ps | 1,204 MHz | 795 MHz | 13,960 µm² | 11.8 / 6.7 mW | 0 |
| Base die: part that is always on (`hbf_die_aon`) | 7 nm | 5,000 ps | 1,147 MHz | 773 MHz | 6,009 µm² | – | 0 |
| Base die: start-up and saved tables (`hbf_boot`) | 7 nm | 900 ps | 1,014 MHz | 669 MHz | 24,112 µm² | 5.6 / 3.3 mW | 0 |
| Base die: one step of the registers on the way to the vertical connections (`hbf_die_pins`) | 7 nm | 1,000 ps | 1,003 MHz | 869 MHz | 194,649 µm² | 61.5 / 0.9 mW | 0 |
| `hbf_die_band` | 7 nm | 1,000 ps | – | – | 257,541 µm² | 143.0 / 0.0 mW | 0 |
| `hbf_link_dev` | 7 nm | 1,000 ps | 1,002 MHz | 748 MHz | 184,265 µm² | 139.8 / 36.2 mW | 0 |
| `npu_link_host` | 7 nm | 1,000 ps | 1,115 MHz | 744 MHz | 88,743 µm² | 25.5 / 10.4 mW | 0 |
| `router_unit` | 7 nm | 1,000 ps | 1,060 MHz | 708 MHz | 56,758 µm² | 27.7 / 10.4 mW | 0 |

- **The FP4 row was laid out twice.** The first version belongs to an earlier state of `rtl/pe_row_fp4.sv`. The macro belongs to today's: the clock of its registers is switched off when they have nothing to do, and its pins stand where the next row needs them. Placing 32 of these macros together shows that a tile can be built this way: a group consists of 4 lanes with 8 rows each, and four groups make a tile. The areas and power values of the FP4 units in this document come from the macro.
- **Two layouts of the outside review.** It made the encoder of the error correction, whose circuit has not changed since, and the read lane in 7 nm as it was on 25 December, 05:34 UTC. This read lane takes the place of our own, which belonged to a still older circuit. Neither has been compared with the RTL: their netlists are not in the repository.
- **Slow corner.** The typical corner is 0.70 V and 25 °C. Only 7 nm has a slow corner, 0.63 V and 100 °C, and only the smallest blocks (command unit, encoder of the error correction, sideband registers, keeper of the link) reach there the 1 GHz that all rates in this document assume: the FP4 macro stops at 812 MHz (first version 730 MHz), the read lane at 725 MHz, the FP8 row at 720 MHz. To carry 192 GB/s, an FP4 tile needs 750 MHz. The first version, which ran in the streaming tests, misses that. The whole base die runs on the clock of the UCIe PHY and needs 1 GHz. Section 10 says what a whole step loses otherwise.
- **Blocks that are finished.** A block counts as finished only if it meets all of these: no routing violation, 1 GHz in the typical corner, hold time in all three corners, no slow edges, the same circuit as the RTL (proved for all inputs), clean connections, pins where the floor plan wants them. On 26 December, 15:30 UTC, twenty-six blocks did, fourteen of the base die and twelve of the NPU (the current list is in `docs/layout_state.md`): `hbf_blk`, `hbf_cmd`, `hbf_ecc_dec` (426 of its 26,709 functions are not proved; instead, the netlist of the synthesis decoded 219,507 words beside the RTL without a wrong answer, and the finished one 109,998), `hbf_rd_dir`, `hbf_rd_port`, `hbf_wr_dir`, `hbf_wr_ctl` (one edge is 3 % too slow), `hbf_sbreg`, `hbf_die_aon`, `hbf_base_die_fdi`, `hbf_mgt` (registers, log and heat control), `hbf_boot` (start-up and saved tables), `hbf_die_pins` (registers on the way to the flash dies) and `hbf_route` (sends what arrives to the read path, the write path or the registers); the SwiGLU lane (`swiglu_lane`), the FP8 row (`fp8_row_core`), the choice of the experts for a token (`router_top4`), the sum over them (`eng_reduce`), the best blocks of a query token (`block_topk`), the dispatcher (`npu_disp`), the registers at the NPU's end of the link (`hbf_sbreg_host`), one row of the FP4 multipliers (`pe_row_fp4`), two parts of the attention tile that hold wires and repeaters (`attn_spine`, `attn_turn`), its head (`attn_head`; it has two result ports, with the eight that the tile needs for its full speed it will be laid out once more, if the owner decides for eight), and one whose checks a second party has not repeated yet: the unit for norms and positions (`norm_rope_unit`). All other blocks are placed, and most have their clock tree. [layout_state.md](layout_state.md) shows every one of them with its violations, and [hbf_base_die.md](hbf_base_die.md#floor-plan-of-a-channel) has the floor plan of a channel.

- **Reserves.** The clocks in the table above come without reserves. A second set takes 25 ps off the clock period and 10 ps off the hold time, lets the delays of the clock tree differ by 5 % and loads every output with 5 fF (assumed values). It costs 7 to 9 % of the clock, and hold time is then missing in most blocks.
- **The group of 32 FP4 rows** meets 1 GHz in the typical corner, but 13 ps of hold time are missing in the fast corner between neighbouring rows, because the clock reaches them up to 96 ps apart. Row, group and tile are laid out again with a clock tree that is built by hand. In a trial with estimated wires all 32 rows then tick within 9 ps, and hold time is met in all corners.
- **Gap at the pins, repaired.** In the first versions of all ten files in `gds/`, the metal of the pins was missing in the drawing: only the shape that marks a pin covered it. Where a block holds others, up to 16 nm of metal were missing between its wires and the inner pins. The step that writes the GDS file now draws the pins, and all ten files were corrected on 25 December, the two of the outside review on 26 December. Nothing else in them changed.
- **Power grid.** The recipe of the kit for the power grid breaks rules of the kit itself. The new grid (`flow/pdn.tcl`, `flow/pdn_post.tcl`) breaks none of the 266 rules in any of the finished blocks. In `hbf_mgt` and `npu_disp`, both routed by another agent on 26 December, it first broke one rule in 54 and 2 places: where the last strap of the grid lies beyond the last row of cells, the straps below it ended 11 nm too early. A step of the flow now makes them longer (`flow/strap_ends.tcl`), in a new layout from the start and in a finished one afterwards, without moving a cell or a signal. The voltage drops by at most 12.5 mV on both supplies together, 1.8 % of 0.70 V. This is the worst of the finished blocks, `hbf_wr_ctl`, at 1 GHz with random data and with an ideal supply above the block.
- The 2 nm and 3 nm kits have no rules for extracting wires, so the wire delay was estimated from the length. The standard cells of the two kits have the same size, so the areas are almost the same, too. The 3 nm power was left out because the power tables of the library are wrong.
- The power values assume that all data change at random in every cycle. Glitches are left out.
- There are no public rules to compare a layout with its circuit (LVS) for these processes. For the INT4/INT8 row and our own layouts of the read lane, the netlist after routing was simulated and compared with the RTL, without any difference. For the base die, a program of our own (`flow/connect.py`) follows the metal shapes in the GDS file and compares every connection with the netlist: no open and no short inside the blocks. The first version did not see the missing metal at the pins; the present one does. It was tried with 150 planted errors and gave the same answer as KLayout each time.

**Design rule check (DRC).** For ASAP7 there is a public KLayout rule file with 266 rules. It now runs on every routed layout of the base die and on the finished blocks of the NPU, independently of the router; the table shows two of them. **The number of violations is not 0.** The FP4 row of the first version gives 6,009 markers in cells of the kit, 14,784 in vias of the old power grid and 845 at the signal wiring ([report](../results/layout/pe_row_fp4_drc.json)). The first version of the FP8 row (`fp8_row`) and the review's read lane have not been checked this way yet; the column "Read lane" belongs to our earlier layout of it. The review counted 9,375 markers in its encoder.

| Where from | INT4/INT8 row | Read lane | `hbf_wr_dir`, grid of the kit | `hbf_die_aon`, new grid | Reference design gcd | Rules |
|---|---|---|---|---|---|---|
| Standard cells of the kit | 3,852 | 16,979 | 28,948 | 17,016 | 68 | GATE.ACTIVE.S.4, GATE.S.1, LIG.LISD.S.7, LIG.S.4-5, LIG.SDT.S.8, V0.S.1, V1.S.4 |
| Vias of the power grid | 13,365 | 11,760 | 33,357 | **0** | 180 | V2.M3.AUX.2, V4.M5.AUX.2, V6.S.1-2-3 |
| Signal wiring | 644 | 1,974 | 4,186 | 497 | 18 | M1.S.2, M1.S.6, M4.S.3, M4.S.4, M4.S.5, M5.S.5, V1.S.4 |

- The first two rows come not from our design but **from the kit**: flip-flops and tie cells that fail even when one cell is checked alone, and vias of the power grid that the platform lays down. Their numbers also match the numbers of such cells and vias in the blocks. The ORFS reference design gcd fails in the same way.
- Most violations of the signal wiring concern rules that are missing in the kit file that the router reads (LEF), or are looser there. For a real tape-out, these rules would have to be added and the routing done again.
- From a transistor to its well tap, the longest distance is 12.5 µm. That is within the latch-up limit of 30 µm.
- The rule files for 3 nm and 2 nm are made for commercial tools, so these layouts could not be checked.
- [gds/README.md](../gds/README.md) lists the files.

## 10. What still falls short

| Item | Calculated now | What is needed |
|---|---|---|
| Heat | At 3.07 TB/s, a stack gives off 197 W in the flash and 30 W in the base die, and the hottest flash reaches 85 °C after 29 ms. For hours, 0.6 TB/s are possible (0.47 to 0.79, calculated, [heat.md](heat.md)): 6.5 tok/s per user with M4, 833 per package | Stacks of 8 dies for models that do not fit into HBM (1.2 TB/s each); most experts in HBM for models that fit; reads with less energy; flash that may get hotter than 85 °C |
| Clock | All rates are for 1 GHz. After layout in 7 nm, every finished block reaches at least 1.002 GHz in the typical corner, but most of them only 0.67 to 0.87 GHz in the slow one (section 9). Three parts whose layout is not finished still miss 1 GHz in the estimate: the whole channel of the base die with 0.80 GHz, and in the compute die the read lane with 0.92 and the middle of a strip with 0.95. A sign-off with reserves takes away another 7 to 9 %. The base die runs on the clock of the UCIe PHY, so a slow one falls back to the next speed grade, 16 GT/s: 1.54 TB/s per stack at the most. With slow compute dies as well, M4 gets 15.8 tok/s per user and V4.1-Flash 63.8 | Blocks that reach 1 GHz in the slow corner, too, or a data path of twice the width at half the clock |
| Read disturb and lifetime | A block must be written again after a number of reads: 1 million in a [published study](https://arxiv.org/abs/2611.36929), 500,000 in the base die, which also has blocks of 1,024 pages instead of 256. The rewrites use up the flash (100,000 writes per block, taking turns through the whole stack). At the speeds of section 1 for hours, it lasts 1.4 years with M4, 1.7 with V4.1-Flash and experts in HBM, and 0.37 with M4 on eight stacks of 8 dies. With the published block size and limit it is 11.4, 13.4 and 3.0 years. The target is 5. With the 50,000 writes per block that the register MAXPEC of the base die promises, all these years halve | Smaller blocks, cells that withstand read disturb, experts that are read often moved to HBM. Flash with one bit per cell: with the 1,000 writes that are usual for four bits per cell, it would be worn out within days with today's blocks |
| Error rate of the flash | The base die corrects flash with up to 7.5 × 10⁻⁵ wrong cells per page. The usual 1-bit mode of today's chips has [more](https://arxiv.org/abs/2209.05566) | Flash that is written with a wide gap between its two states. Nobody has shown it yet at the program time of 75 µs that we assume |
| Number of planes | With the [published plane](https://arxiv.org/abs/2607.10186) (1.43 mm², 256 MiB), about 114 fit on one die. The 94 planes needed at a tR of 2 µs fit; the 128 of the base configuration and the 141 needed at 3 µs do not. 114 planes hold 457 of the 512 GiB. The circuits know only powers of two, so today it would be 64 planes and 2.10 TB/s, and M4 would not fit into four stacks | An address map for 96 to 114 planes; a plane of 256 MiB on at most 1.28 mm² for 128 of them. A serializer for the vertical connections: at 1 Gb/s per line they take 72 mm² |
| Interposer size | 4,956 mm², 5.8 reticles. With eight stacks of 8 dies 5,460 mm², 6.4 reticles | 5.5 reticles (4,719 mm²) are in volume production, 9.5 are announced for 2027. Both were confirmed only through search excerpts |
| Format of the expert inputs | The FP4 tiles take the inputs in FP4, too. DeepSeek's engine uses FP8 inputs | No publication was found on the accuracy of V4.1-Flash with FP4 inputs |
| Weights | Run with random values of the same size and shape. The weights of M4 have not been published | A verification that runs the whole model with real weights |

Not included in the calculation: the first pass over a long prompt, the power of SRAM and control circuits, the heat of the HBM stacks, and refresh of old data. **Second reads are not included either.** A page whose read voltage has moved is sensed up to three more times, and the stream of its channel waits. One such page in 1,000 takes 8 to 9.5 % of the rate of a channel (199 to 202 instead of 219 GB/s), 20 in 1,000 take 44 to 46 % (simulated from the flash cells to the compute die, [results](../results/flash_end_tests.json); a shorter run had given 15 and 48 %). No flash maker has published how often it happens. A [study](https://arxiv.org/abs/2611.14776) counts on 1 read in 10,000. A stack loses far more than a channel, because one late channel holds up the other 15: with the circuits of today 1 such page in 100,000 takes V4.1-Flash from 87.6 to 63.0 tokens per second and user (first simulation of whole steps, [README](../README.md#results-so-far)); a repair is being built. New requests that arrive all the time bring 650 input tokens for every 770 tokens of an answer. With them, M4 gets 25.7 instead of 29.8 tok/s per user and V4.1-Flash 75.0 instead of 97.8, if heat were no limit.

## 11. Other models, other chips

**Other public models.** Upper limit when 4 HBF stacks read all experts in every step at 3.07 TB/s, so without the heat limit (`model/open_models.py`). With a draft model, multiply this by the number of accepted tokens.

| Model | Expert weights (FP4) | Stacks needed for the experts alone | Steps per second |
|---|---|---|---|
| gpt-oss-120b | 61 GB | 1 | 201.7 |
| DeepSeek-V4-Flash | 147 GB | 1 | 83.5 |
| Qwen3.5-397B-A17B | 205 GB | 1 | 59.8 |
| DeepSeek-V4.1-Flash | 289 GB | 1 | 42.6 |
| GLM-5.3 | 385 GB (own calculation) | 1 | 31.9 |
| Kimi-K2.7-Code | 539 GB | 1 | 22.8 |
| DeepSeek-V4-Pro | 822 GB | 2 | 14.9 |
| Kimi-K3 | 1,447 GB | 3 | 8.5 |
| MiniMax M4 | 1,522 GB | 3 | 8.1 |

The first eight are open models; the weights of MiniMax M4 have not been published. The experts of all nine ran through the same circuit at their real size, with only the settings changed, and every result was exactly right. With attention at 23.5 %, these runs of four layers reach 3.07 TB/s through HBM and 2.63 to 2.65 TB/s without it (`results/open_models.json`). If attention holds up every layer, it is about 2.5 TB/s without HBM. M4 with 128 requests needs a fourth stack for its key/value cache.

**The expert engine is narrower than this path.** It has fields for 8 choices per token and 512 experts per layer. Qwen3.5 (10 choices) and Kimi-K3 (16 choices, 896 experts) therefore run through the weight path, but not through the engine as it is.

**Everything around the weight path is made for M4.** That is attention, the index, the router and the function inside an expert. A study compared these circuits with 35 public models:

| What the circuits of today cover | Models |
|---|---|
| Everything | 1 (MiniMax M4) |
| The experts, but not the rest | 19 (V4.1-Flash is one of them) |
| The experts only with wider fields in the engine | 3 |
| Not even the experts: they need another function, or there are none | 12 |

**A plan for the rest is written** ([soc.md](design/soc.md)). It adds an on-die network with two planes, one small RISC-V controller per compute die, and more general attention tiles. A model then becomes a file, and new ideas can be tried in the same way. An independent check found mistakes in the first version; the plan has been repaired since:

- All 35 models and three invented future ones run as tables on the same circuits with the same firmware, for 56 mm² of cells and memories per compute die (6.5 %).
- The way back for the sums of the experts now carries 28 GB/s per stack. M4 needs 5.0 and V4.1-Flash 9.7.
- 64 attention tiles per die have a place in the floor plan, not 96. With all work in its real order, M4 then keeps the flash busy for 89 % of the time and V4.1-Flash for 66 %, if heat were no limit.
- **These values count on eight result ports per attention tile; the circuit has two today.** With two, a product with fewer than 4,864 inputs waits until its results have left. M4 has next to none that short and stays at 29.8 tok/s per user. V4.1-Flash falls from 97.8 to 86.5, and for hours from 90.8 to 81.3. The number of ports is a setting of the circuit; the finished layout of the block that holds them (`attn_head`) has two, so it and the wires of the tile have to be laid out again for eight. With eight ports, products of 19, 40 and 80 beats ran at 128 rows without a lost cycle (26 December, simulation).
- **They also count on rewrites that somebody places into the pauses.** A block has to be written again after so many reads (section 10). The base die only reports which block is due. Placing the rewrite between the reads is a task for the control processor, and neither the processor nor its program is built. If the rewrites come at any moment, each one stops the stream of its channel: M4 falls from 29.8 to 6.7 tok/s per user or less, V4.1-Flash from 97.8 to 26.2. For hours it is 3.2 instead of 6.5 and 47.5 instead of 90.8.

All of this is calculated, and none of it is built. The studies behind the plan are in [docs/notes/](notes/) (`notes_soc_*.md`).

**Other chips** (PF: PFLOPS).

| | FP8 | FP4 | HBM | HBF |
|---|---|---|---|---|
| **This design (base configuration)** | 1.8 PF effective, 2.1 at the peak | 4.2 PF | 288 GB, 19.2 TB/s | 2.2 TB, 12.3 TB/s |
| NVIDIA B300 | 5 PF | 15 PF | 279 GB, 8 TB/s | – |
| NVIDIA Rubin | 17.5 PF | 35 PF | 288 GB, 19.2 TB/s | – |
| OpenAI Jalapeño (search excerpt) | 3.4 PF | 13.4 PF | 216 GB, 15.4 TB/s | – |

- This design has less compute than a B300 and more than 7 times its memory capacity. Its place is to run a model of 1.5 TB in a single package.
- Its 12.3 TB/s of HBF hold only while the flash is cool. For hours, heat allows about 2.4 TB/s (calculated, [heat.md](heat.md)).
- These results have been published: M4 runs at 1,589 tok/s per chip on Ascend 950DT (100 tok/s per user). V4.1-Flash runs at 23,910 tok/s per chip on 64 NVIDIA GPUs that only decode (187 tok/s per user, context of 131K). Context length and setup differ, so the figures cannot be compared directly.
- **One simulation also says that HBF does not win for models that fit into HBM.** [QuettaSim](https://arxiv.org/abs/2612.15798) attached four 512 GB HBF stacks (6.1 or 12.3 TB/s in all) to a Rubin and used them only for weights. With Qwen3.8-Flash-Next, V4.1-Flash and GLM-5.3, this gave fewer tokens per dollar than HBM alone. It did not cover models like M4 that do not fit into HBM.
- The values of B300 and Rubin are from [arXiv 2609.26829](https://arxiv.org/abs/2609.26829). For Jalapeño the original could not be opened, so its values were confirmed only through excerpts of articles in the search results.

## 12. Processes (PDKs)

| Process | PDK | What it offers | Limits |
|---|---|---|---|
| 7 nm | **ASAP7** (used unless another process is named) | Slow, typical and fast corners, wire extraction, KLayout DRC | SRAM only as dummy macros. Estimates of RAM area take their density, 0.043 µm² per bit, as a lower bound |
| 3 nm | GT3 | 66 kinds of standard cells | Typical corner only, no extraction rules and no public DRC, errors in the power tables |
| 2 nm | GT2N | Backside power, 5 threshold voltages (Vt) | Typical corner only, no extraction rules and no public DRC |

All three are **predictive PDKs** under the BSD-3 license and cannot be manufactured. They serve to compare structures and timing. Real area and power must be checked again with the PDK of a foundry.

## 13. How to run it again

The commands are in [README.md](../README.md), those for each block in [REVIEW.md](../REVIEW.md). Place and route is run like this:

```bash
# one block: layout, sign-off at every corner, design rule check
flow/run_orfs.sh pe_row_fp4 asap7 1000 60 finish && flow/signoff.sh pe_row_fp4 asap7 1000 && flow/drc.sh pe_row_fp4 1000
# the FP4 row as a macro with clock gates
export FILES=rtl/pe_row_fp4.sv GATE=1 HARD="92.016 91.8" IO_LATENCY=140
flow/run_orfs.sh pe_row_fp4 asap7 800 0 generate_abstract && flow/signoff.sh pe_row_fp4 asap7 800_cg_hard
```

For 3 nm, first fetch the kit with `flow/platforms/gt3/get_gt3.sh`.
