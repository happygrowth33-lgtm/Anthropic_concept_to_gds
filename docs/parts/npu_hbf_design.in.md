<!-- Template of docs/npu_hbf_design.md: change the text here, then run tools/filldoc.py, which puts in the numbers, the tables and the parts (@@...@@). -->

# NPU, HBM and HBF designed together: public models read at up to 3.07 TB/s per stack

Updated 2026-12-26. `ontology/` links every value to its source and its evidence file. Open `ontology/index.html` in a browser for a visual version. [hbf_sg3_plan.md](../hbf_sg3_plan.md) sums up the HBF specification, and [hbf_base_die.md](../hbf_base_die.md) describes the logic die under the flash dies. Two pages explain the most important calculations: [heat.md](../heat.md), how fast a stack can be read for hours, and [step_model.md](../step_model.md), how long a whole step takes.

## 1. Conclusion

- **The circuit keeps up with 3.07 TB/s per stack, but heat stops it after {{heat.ms}} ms.** One HBF channel reads 192.0 GB/s in RTL simulation, and a stack has 16 channels. The conditions are a flash that reads a page in 2 µs, at least 94 planes per channel, circuits at 1 GHz, and a flash that is still cool. At this speed, the hottest place of a stack with 16 dies reaches 85 °C after {{heat.ms}} ms. One step of MiniMax M4 takes {{m.base.ms}} ms.
- **For hours, such a stack can be read at about {{heat.16}} TB/s** ({{heat.16.low}} to {{heat.16.high}}), a fifth of the peak. This is calculated with 8 pJ per bit read; nobody has published a measurement. A separate program gets the same speed from the same inputs, but less with its own ones: {{third.half}} TB/s ({{third.low}} to {{third.high}}, [heat.md](../heat.md)). Earlier versions of this document said 0.94.
- **Stacks of 8 dies bring most of the speed back for M4.** They can be read at {{heat.8}} TB/s each ({{heat.8.low}} to {{heat.8.high}}). Eight of them hold the same 2 TiB as four stacks of 16 dies and give 9.6 TB/s per package instead of 2.4. The price: only four HBM4 stacks have a place beside them, the interposer grows by a tenth, and the flash wears out faster (section 10).
- **A model that fits into HBM keeps most of its experts there.** With {{v.hotpins.pins}} of the 384 experts of every layer in HBM, V4.1-Flash loses only a tenth of its speed to heat.

Both models in the same package, 4 HBF and 8 HBM4 stacks, 128 requests at once, a context of 294K tokens. All values in tokens per second, all calculated:

| | M4 (2.74T): one user | M4: whole package | V4.1-Flash (552B): one user | V4.1-Flash: whole package |
|---|---|---|---|---|
| If heat were no limit | {{m.base.user}} | {{m.base.all}} | {{v.base.user}} | {{v.base.all}} |
| **For hours, hottest flash at 85 °C** | **{{m.hot.user}}** ({{m.hotlow.user}} to {{m.hothigh.user}}) | {{m.hot.all}} | {{v.hot.user}} ({{v.hotlow.user}} to {{v.hothigh.user}}) | {{v.hot.all}} |
| For hours, spare HBM filled with experts | {{m.hotpins.user}} | {{m.hotpins.all}} | **{{v.hotpins.user}}** ({{v.hotpinslow.user}} to {{v.hotpinshigh.user}}) | {{v.hotpins.all}} |
| For hours, eight stacks of 8 dies and 4 HBM4 | **{{m.low8.user}}** ({{m.low8low.user}} to {{m.low8high.user}}), {{m.low8.n}} requests | {{m.low8.all}} | {{v.low8pins.user}}, spare HBM filled | {{v.low8pins.all}} |
| For hours at up to 105 °C, if a flash maker confirms it, spare HBM filled | {{m.warmpins.user}} | {{m.warmpins.all}} | {{v.warmpins.user}} | {{v.warmpins.all}} |

A step reads all expert weights: 1.53 TB with M4, 0.29 TB with V4.1-Flash. A simulation of whole steps, page by page, which a second engineer has checked on 26 December, gives 29.1 and 87.6 instead of the calculated 29.8 and 97.8 of this document, and 79.8 for V4.1-Flash with the two result ports that the layouts have ([README](../../README.md#results-so-far)). The model of one channel behind them agrees with all {{check.runs}} RTL runs within {{check.worst}} %, and within {{check.mean}} % on average. For V4.1-Flash they assume that the FP8 units can do its attention, too. The circuits of today cover attention only in the form that M4 needs (section 11).

**The table counts on four more conditions that are not met yet:** rewrites of worn blocks that are placed into the pauses between the reads, eight result ports per attention tile (the circuit has two), no page that has to be read a second time (section 10), and an HBM controller that reads pieces of 512 bytes (today's reads whole blocks of 4 KiB; that costs V4.1-Flash 9 % and M4 nothing; the change is being built). If the rewrites come at any moment, M4 falls to {{m.free.user}} tok/s per user or less and V4.1-Flash to {{v.free.user}}; for hours it is {{m.freehot.user}} and, with experts in HBM, {{v.freehotpins.user}} (section 11).

- **The condition is the NAND.** The base configuration assumes 128 planes per channel and a read time (tR) of 2 µs, as the SK hynix America paper does. In the cautious case of 3 µs, the read time in the HyPAIC paper (SK hynix is a co-author), a stack gives 2.80 TB/s if the experts are stored in the order in which they are read. With the 114 planes of published size that fit on a die it is 2.49 TB/s (calculated). No vendor has published the real values of NAND made for HBF.
- **With M4, reading from HBF sets the speed, not compute.** Without the heat limit, the flash is busy for {{m.base.use}} % of a step, and the FP4 units use only {{m.base.fp4}} % of their peak. With V4.1-Flash, attention and HBM set it: the flash is busy for {{v.base.use}} % of the time.
- **HBF pays off for models that do not fit into HBM.** The experts of M4 take 1.52 TB. With HBM4 alone, that would need 43 stacks of 36 GB. For V4.1-Flash, several GPUs that hold the model in HBM are faster per chip (section 11).
- **Lifetime and the clock in the slow corner are not solved either** (section 10). At the speeds "for hours", frequent reading uses up the flash in {{m.hot.years}} years with M4, because blocks must be written again after so many reads. With the block size and the read limit that have been published it would be {{m.hot.years_pub}} years. The base die is built for larger blocks and a lower limit.
- **Under way:** the last tests of the HBF base die, and its layout. The complete base die has run with all 16 real channels at small sizes, and every line read back was right. Its link has carried 3,509 GB/s with stand-ins for the flash channels; in both runs a generator of traffic plays the compute die (section 8). **Not started:** on-die network and control processors of the compute die. A plan for them is written, checked and repaired (section 11).

## 2. Roofline

![roofline](../../results/roofline.png)

- The horizontal axis is the number of operations done with 1 byte read from HBF. The vertical axis is the compute rate of one stack. **The thick line is measured in RTL**, one channel times 16. The horizontal part is the sum of the FP4 multipliers, 1,049 TFLOPS (4,096 rows of 128 multipliers, 1 GHz). With the shapes of the real experts, M4 can use 932 of them and V4.1-Flash 987.
- The thin lines are what is left with flash of 3 µs and as many planes as fit on a die, and with chips from the slow corner. **The orange band is what heat allows for hours.** Above it, a stack gets too hot; at the peak this takes {{heat.ms}} ms.
- The filled marks are experts of both models in the RTL, with 1 to 32 tokens per expert. Even with 32, M4 gets to 113 operations per byte and 348 TFLOPS. That is far from the bend, so HBF is the limit.
- The open marks are whole steps, calculated. They include attention, the draft model and the LM head. Experts kept in HBM move a mark to the right: they are computed without a read from HBF. For V4.1-Flash, this is how a fifth of the read speed still gives nine tenths of the tokens.

## 3. How the targets were derived

| Requirement | Basis | Formula | Now |
|---|---|---|---|
| Stack read speed of 3.07 TB/s | [OCP HBF v0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf/), speed grade 3 | 32 GT/s × 64 bits × 75 % × 16 channels | 3.07 at tR 2 µs, 2.80 at 3 µs with 128 planes (RTL). For hours {{heat.16}} (calculated) |
| Data that last 24 hours at 85 °C | Specification, table 33 | Hottest flash at 85 °C or less | {{heat.16}} TB/s with 16 dies, {{heat.8}} with 8 |
| 16 UCIe modules | NPU and HBF meet only through UCIe. The specification has one module per channel | 16 modules × 192 GB/s = 3.07 TB/s | All 16 together: {{mod16.2us}} TB/s, at 3 µs {{mod16.3us}} TB/s (RTL of both ends of the link and of the readers, 25 December; flash, adapters and PHY were models). With the adapters, on today's circuits: 3.51 TB/s (section 8) |
| NAND reads as fast as the link | Pages of 4 KiB; every plane gives one page per tR | planes × 4 KiB ÷ tR ≥ 192 GB/s | 94 per channel needed (2 µs), or 141 (3 µs) |
| Experts and key/value cache of 128 requests fit into HBF | [M4 report](https://arxiv.org/abs/2612.11484): 384 × 64 experts of 61.9 MB, 256 bytes of cache per token in each of 68 layers | (1.527 TB in whole pages + 128 × 5.12 GB) ÷ 0.55 TB = 3.97 | 4 needed, 4 used, if a stack holds the 512 GiB of the specification. The 114 planes of published size that fit on a die hold 457 GiB: room for {{m.fit3.n}} requests |
| The compute tile takes in all that arrives | Tile input of 256 bytes per cycle | 256 B × clock ≥ 192 GB/s | 750 MHz or more needed |
| Reading goes on during attention | Amount of attention compute in M4, [MFlashKV](https://arxiv.org/abs/2612.09588) | blocked share of time ≤ 1 ÷ (1 + 192 ÷ HBM bandwidth per channel) | 51 % by the formula. 45 % still gives 3.07 TB/s, in RTL and in the calculation with layers of real size (128 places in the table of the ring). At 50 %, a short RTL run gave {{gap.half}}. This needs 205 GB/s of HBM per channel; the 173 that the base configuration has left with M4 give 3.00 (calculated) |
| Attention within 1/4 of the read time | 554M MACs per token that block, 1,024 tokens | 2 × 554M × 1,024 ÷ (0.24 × 1.94 ms) | 2.44 PFLOPS of FP8 needed. Today's plan of the compute dies has room for 128 tiles, 1.78. Attention then holds up every layer for {{m.base.held}} % of its read time; M4 still loses little, because the ring hides it |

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
| Key/value cache of one request, 294K tokens | {{m.kv_flash}} GB in HBF. HBM keeps {{m.kv}} GB of it: the index and the blocks that are used most | {{v.kv}} GB, all in HBM |
| Also kept in HBF | – | Lookup table (Engram) of 197 billion parameters: 768 million rows of 264 bytes make 203 GB, or 210 GB in whole pages of 4 KiB (15 rows each) |

**Everything is read, in a fixed order.** With 128 requests, 93 to 99.8 % of the experts of a layer are used at least once (calculated from published traces of other expert models). So the design does not pick what it needs and wait for it. It streams all experts in the order in which they are stored. The first two parts of the next expert come before the third part of this one, because the third part can only be computed when the other two are done. At a tR of 3 µs this order decides over 2.80 or 2.62 TB/s. What will be read is known in advance, so the NAND latency of several µs does not show. Three principles come from [MFlashKV](https://arxiv.org/abs/2612.09588): settle early what will be read, read whole 4 KiB pages, and separate sending commands from receiving results.

**The key/value cache of M4 lives in HBF.** With 128 requests it takes {{m.kv_all}} GB, and together with the experts it fills four stacks to {{m.fill}} %. There is room for {{m.max_n}} requests at 294K tokens; 192 would take {{m.kv_192}} % of the four stacks. The cache hardly costs any read speed: [MFlashKV](https://arxiv.org/abs/2612.09588) reads 205.9 MB from flash per step for 128 requests, 0.01 % of what a step reads anyway. New keys and values are written in the pauses between the reads; the model of a whole step counts them.

**HBM fills the gaps that attention leaves.** The experts of a layer can only be computed once the attention of that layer has finished. The weights that arrive in the meantime go into a ring buffer in HBM. Of the two compute tiles, one works on what comes straight from HBF and the other on what comes from HBM.

Read speed of one channel in GB/s:

{{table.gap}}

- "Every layer" is the case that counts: attention holds up each layer for this share of the time it takes to read the layer. It is calculated with the model of one channel and layers of real size (`model/attention_gap.py`). In the RTL runs, nothing holds up the first of the four layers, so they are faster without HBM. On all stored runs, the model is within {{check.worst}} %.
- To reach the values with HBM, the ring needs room for half a layer (11.9 GB for M4, 3.6 GB for V4.1-Flash), and HBM must set aside 205 GB/s for every channel. With 128 GB/s and attention at 23.5 %, the read speed drops to {{gap.hbm128}} GB/s.

**HBM does not deliver its pin speed.** At pin speed, every HBF channel would get 300 GB/s. With the controller RTL on the HBM4 model, the measured rate is {{hbm.r}} GB/s for reads only and {{hbm.w}} GB/s for writes only. When reads and writes are mixed, they share the time. This is with 2.5 ns between reads in the same bank group (tCCD_L), the slower of two published values. With the faster one, reads reach {{hbm.r_fast}} GB/s, too. The package calculation uses the slower one. While attention runs in the base configuration, the ring can take in {{m.ring}} GB/s per channel with M4. With V4.1-Flash it is {{v.ring}} GB/s in most of the 40 layers and {{v.ring_few}} GB/s in {{v.few}} of them: the first one of a step, and the four that search a list of 16,384 candidates in the index.

**What keeps a whole step below 3.07 TB/s, even if heat were no limit** (calculated with all work in its real order, [step_model.md](../step_model.md)):

| | M4 | V4.1-Flash |
|---|---|---|
| Length of a step | {{m.base.ms}} ms | {{v.base.ms}} ms |
| Attention and routing hold up a layer for this share of its read time | {{m.base.held}} % | {{v.base.held}} % |
| The end of a step (LM head, draft model, dense layers) holds up the next one for | {{m.base.end}} ms | {{v.base.end}} ms |
| Worn blocks that are written again and do not fit into the pauses | {{m.base.writes}} ms | – |
| **The flash is busy for** | **{{m.base.use}} %** of the step | **{{v.base.use}} %** of the step |

With M4, the ring in HBM hides the pauses of attention. What is lost is lost between two steps. With V4.1-Flash, attention holds up a layer for longer than the ring can hide with the HBM that is left. Its layers are small: reading one takes less than a third of the time that a layer of M4 takes. No schedule could be faster than {{m.user}} tok/s per user with M4 and {{v.user}} with V4.1-Flash; this is the result if all work of a layer overlaps (`model/package_model.py`).

**When tokens crowd onto one expert, it is read again from HBM.** A tile takes up to 32 tokens at a time. If more tokens want an expert, one copy of it stays in the HBM ring and is computed several times, 32 tokens at a time. An expert that nobody wants is dropped as soon as it arrives. Even when one in eight experts of M4 size had four lots of tokens, HBF was still read at 192 GB/s (RTL, four layers, attention at 23.5 %). If the tokens are drawn at random from a Zipf distribution (exponent 0.5 to 1.0), 4 to 18 % of a layer is computed again. In the test above it was 37.5 %, which is more than that.

**Some of the experts are pinned in spare HBM.** Pinned experts are not read from HBF. The tile in charge of the weights from HBM computes them whenever it has time. In this table, attention holds up every layer for a third of the time it takes to read all its experts.

{{table.pinned}}

Half in HBM is no faster than a third. Pinned experts, too, can only be computed once attention is done, and then the tile for the weights from HBM and the HBM itself are busy to the end of the layer. The short runs do not show this clearly, because nothing holds up their first layer.

Filling the spare HBM of the base configuration pins {{m.pinned.pins}} of the 384 experts of every layer with M4 and {{v.pinned.pins}} with V4.1-Flash. If heat were no limit, this would change little: {{m.pinned.user}} instead of {{m.base.user}} tok/s per user with M4, {{v.pinned.user}} instead of {{v.base.user}} with V4.1-Flash. For hours, it decides the speed of V4.1-Flash: with {{v.hotpins.pins}} experts of every layer in HBM, one user gets {{v.hotpins.user}} instead of {{v.hot.user}} tok/s. M4 is too large for this. All of these are whole steps, calculated.

## 6. Package and search over configurations

The base configuration is a 2.5D package with 2 compute dies, 8 HBM4 stacks (288 GB, 19.2 TB/s) and 4 HBF stacks (2.2 TB, 12.3 TB/s) on a silicon interposer.

| Item | Value | Basis |
|---|---|---|
| Interposer | (52 + 2 × 16) × (33 + 2 × 13) = 4,956 mm² | HBF: 10.975 × 16 mm from the specification. HBM4: 11 × 13 mm, [assumption of a paper](https://arxiv.org/abs/2510.15893) |
| Place of the HBF stacks | Two each at the left and right edges of the compute dies | UCIe-A reaches only 2 mm ([2510.06513](https://arxiv.org/abs/2510.06513)) |
| UCIe modules | 16 UCIe-A x64 modules per HBF stack, the same number on the base die and on the compute die. 64 in all on the NPU side | One module is 388.8 µm wide. The bump map of the specification puts the 16 in four groups of four that take 9.4 mm of the 10.975 mm edge. The modules of the compute die must stand opposite |
| FP4 compute | 1,049 TFLOPS per stack (4,096 rows of 128 multipliers) | From 7 nm place and route: {{fp4.stack_mm2}} mm² per stack, {{fp4.all_mm2}} mm² for four stacks |
| FP8 compute (attention) | 1.78 PFLOPS effective, 2.10 at the peak: 128 tiles, 348 mm². This is what today's plan of the compute dies has room for | Formula in section 3 |
| Size of the FP8 units | {{fp8.rows}} rows, {{fp8.mm2}} mm² for the rows alone; a tile of 128 rows with memories and network is planned with 2.72 mm² | 64 multipliers per row, 7 nm place and route, {{fp8.use}} % utilization |
| HBM in use | M4 {{m.hbm_gb}} GB, V4.1-Flash {{v.hbm_gb}} GB | Key/value cache (with M4 only its index and the blocks used most), weights that stay in HBM, ring buffer |
| HBF in use | M4 {{m.hbf_gb}} GB ({{m.fill}} %), V4.1-Flash {{v.hbf_gb}} GB ({{v.fill}} %) | Experts; with M4 also the key/value cache, with V4.1-Flash the lookup table |

{{designs}} configurations were calculated over both models: 1 to 8 HBF stacks, 2 to 8 HBM4 stacks, 1 to 10 PFLOPS of FP8, 32 to 256 requests and four NAND conditions (`model/explore.py`). Each was calculated twice, with the spare HBM left empty and with experts pinned in it. Left out were those whose stacks do not fit along the die edge, whose blocks have no place on the compute dies, or whose HBM or HBF is too small; {{designs.fit}} remain. `results/explore.json` holds all of them, each twice, and a few more for a context of 114K tokens: {{rows.all}} designs, of which {{rows.fit}} fit. The search uses the fast model in which all work of a layer overlaps. Its values are upper ends; they serve to compare packages with each other. The best designs were calculated once more with the exact model that plays all work in its real order (the fields `real_…`).

{{table.config}}

- **If heat were no limit, more flash stacks would not help.** Six stacks with their FP4 units leave room for only 1 PFLOPS of FP8 on the compute dies. Attention then sets the pace, and the flash is read during {{big.util}} % of the time. With 128 requests, no design of this search is faster than the base configuration with experts pinned in spare HBM, for either model. All designs of the search have two FP4 tiles per flash channel, as the circuit does today. With one tile per channel and attention tiles in the place of the other, six flash stacks would give M4 33.5 tok/s per user, 5 % more than the base configuration with pinned experts. This is calculated (`python model/whole_step.py minimax-m4 ctx=294000 requests=128 flash=6 hbm=6 fp4=1 tiles=80`); the circuit does not exist.
- V4.1-Flash also runs with 1 HBF and 2 HBM4 stacks. With 128 requests, that gives {{small.user}} tok/s per user at {{small.watt}} W.

**For hours, other packages win.** Here every stack is read only as fast as heat allows with 85 °C at its hottest place. The model is the slower, more exact one that plays all work in its real order (`model/explore.py --lasting`, `results/lasting.json`). 128 requests, HBM4 stacks of 36 GB, two FP4 tiles per flash channel as in today's circuit, spare HBM filled with experts where that helps. [step_model.md](../step_model.md#which-package-keeps-its-speed-for-hours) has the same table with one tile per channel where that is faster:

{{table.lasting}}

- The life of the flash is given twice: with the base die as built (blocks of 1,024 pages, 500,000 reads) and with [published values](https://arxiv.org/abs/2611.36929) (256 pages, 1 million reads).
- **M4 gains from lower stacks.** Eight stacks of 8 dies are the fastest package: {{m.p88.36.user}} tok/s per user from the same 2 TiB of flash, against {{m.p416.36.user}} in the base configuration. They do not last 5 years: {{m.p88.36.years_pub}} with the published values. **Eight stacks of 12 dies are the fastest package that does,** {{m.p812.36.user}} tok/s and {{m.p812.36.years_pub}} years. With the base die as built, no package gives M4 more than {{m.five}} tok/s for 5 years: smaller blocks and flash that bears more reads come before the shape of the package.
- **V4.1-Flash gains nothing.** It fits into HBM, and eight HBM4 stacks hold more of its experts than four.
- The price of eight HBF stacks: half of the HBM bandwidth, an interposer of 5,460 instead of 4,956 mm², and a new floor plan of the compute dies, because half of the UCIe modules move to other edges and other numbers of tiles have a place. With four HBM4 stacks of 36 GB there is room for {{m.p88.36.n}} requests of M4; with 48 GB it is all 128.

**Power** of the base configuration, averaged over a step, if heat were no limit:

{{table.power}}

- The value for on-chip wiring is a lower limit, because only straight wires were measured. The published wire energy is 0.15 to 0.25 pJ/bit/mm, which is {{wire.times}} times as much. With these values, the wiring alone takes {{wire.lit}} W.
- For hours, heat allows a fifth of these reads. The power of flash, link and FP4 units falls with them.
- **The sum is a lower end.** SRAM and control circuits are missing, because the public process kits contain no real SRAM. The four base dies are missing, too: together {{m.base_w}} W at this speed with M4 ({{heat.rest_w}} W each at rest and {{heat.per_tbs}} W per TB/s). About a fifth of that is their end of the link, which the row UCIe already counts.
- **No power limit for the package is settled.** Neither the HBF specification nor this design names one. The largest of all calculated cases of this package is {{peak.w}} W, with M4, {{peak.n}} requests and {{peak.ctx}}K tokens each: roughly {{peak.kw}} kW with the base dies.

## 7. Circuits

@@RTL@@

## 8. Verification

@@VERIFY@@

## 9. GDS

@@GDS@@

## 10. What still falls short

| Item | Calculated now | What is needed |
|---|---|---|
| Heat | At 3.07 TB/s, a stack gives off 197 W in the flash and 30 W in the base die, and the hottest flash reaches 85 °C after {{heat.ms}} ms. For hours, {{heat.16}} TB/s are possible ({{heat.16.low}} to {{heat.16.high}}, calculated, [heat.md](../heat.md)): {{m.hot.user}} tok/s per user with M4, {{m.hot.all}} per package | Stacks of 8 dies for models that do not fit into HBM ({{heat.8}} TB/s each); most experts in HBM for models that fit; reads with less energy; flash that may get hotter than 85 °C |
| Clock | All rates are for 1 GHz. After layout in 7 nm, every finished block reaches at least 1.002 GHz in the typical corner, but most of them only 0.67 to 0.87 GHz in the slow one (section 9). Three parts whose layout is not finished still miss 1 GHz in the estimate: the whole channel of the base die with 0.80 GHz, and in the compute die the read lane with 0.92 and the middle of a strip with 0.95. A sign-off with reserves takes away another 7 to 9 %. The base die runs on the clock of the UCIe PHY, so a slow one falls back to the next speed grade, 16 GT/s: 1.54 TB/s per stack at the most. With slow compute dies as well, M4 gets {{m.slow.user}} tok/s per user and V4.1-Flash {{v.slow.user}} | Blocks that reach 1 GHz in the slow corner, too, or a data path of twice the width at half the clock |
| Read disturb and lifetime | A block must be written again after a number of reads: 1 million in a [published study](https://arxiv.org/abs/2611.36929), 500,000 in the base die, which also has blocks of 1,024 pages instead of 256. The rewrites use up the flash (100,000 writes per block, taking turns through the whole stack). At the speeds of section 1 for hours, it lasts {{m.hot.years}} years with M4, {{v.hotpins.years}} with V4.1-Flash and experts in HBM, and {{m.low8.years}} with M4 on eight stacks of 8 dies. With the published block size and limit it is {{m.hot.years_pub}}, {{v.hotpins.years_pub}} and {{m.low8.years_pub}} years. The target is 5. With the 50,000 writes per block that the register MAXPEC of the base die promises, all these years halve | Smaller blocks, cells that withstand read disturb, experts that are read often moved to HBM. Flash with one bit per cell: with the 1,000 writes that are usual for four bits per cell, it would be worn out within days with today's blocks |
| Error rate of the flash | The base die corrects flash with up to 7.5 × 10⁻⁵ wrong cells per page. The usual 1-bit mode of today's chips has [more](https://arxiv.org/abs/2209.05566) | Flash that is written with a wide gap between its two states. Nobody has shown it yet at the program time of 75 µs that we assume |
| Number of planes | With the [published plane](https://arxiv.org/abs/2607.10186) (1.43 mm², 256 MiB), about 114 fit on one die. The 94 planes needed at a tR of 2 µs fit; the 128 of the base configuration and the 141 needed at 3 µs do not. 114 planes hold 457 of the 512 GiB. The circuits know only powers of two, so today it would be 64 planes and 2.10 TB/s, and M4 would not fit into four stacks | An address map for 96 to 114 planes; a plane of 256 MiB on at most 1.28 mm² for 128 of them. A serializer for the vertical connections: at 1 Gb/s per line they take 72 mm² |
| Interposer size | 4,956 mm², 5.8 reticles. With eight stacks of 8 dies 5,460 mm², 6.4 reticles | 5.5 reticles (4,719 mm²) are in volume production, 9.5 are announced for 2027. Both were confirmed only through search excerpts |
| Format of the expert inputs | The FP4 tiles take the inputs in FP4, too. DeepSeek's engine uses FP8 inputs | No publication was found on the accuracy of V4.1-Flash with FP4 inputs |
| Weights | Run with random values of the same size and shape. The weights of M4 have not been published | A verification that runs the whole model with real weights |

Not included in the calculation: the first pass over a long prompt, the power of SRAM and control circuits, the heat of the HBM stacks, and refresh of old data. **Second reads are not included either.** A page whose read voltage has moved is sensed up to three more times, and the stream of its channel waits. One such page in 1,000 takes 8 to 9.5 % of the rate of a channel (199 to 202 instead of 219 GB/s), 20 in 1,000 take 44 to 46 % (simulated from the flash cells to the compute die, [results](../../results/flash_end_tests.json); a shorter run had given 15 and 48 %). No flash maker has published how often it happens. A [study](https://arxiv.org/abs/2611.14776) counts on 1 read in 10,000. A stack loses far more than a channel, because one late channel holds up the other 15: with the circuits of today 1 such page in 100,000 takes V4.1-Flash from 87.6 to 63.0 tokens per second and user (first simulation of whole steps, [README](../../README.md#results-so-far)); a repair is being built. New requests that arrive all the time bring 650 input tokens for every 770 tokens of an answer. With them, M4 gets {{m.new.user}} instead of {{m.base.user}} tok/s per user and V4.1-Flash {{v.new.user}} instead of {{v.base.user}}, if heat were no limit.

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

**A plan for the rest is written** ([soc.md](../design/soc.md)). It adds an on-die network with two planes, one small RISC-V controller per compute die, and more general attention tiles. A model then becomes a file, and new ideas can be tried in the same way. An independent check found mistakes in the first version; the plan has been repaired since:

- All 35 models and three invented future ones run as tables on the same circuits with the same firmware, for 56 mm² of cells and memories per compute die (6.5 %).
- The way back for the sums of the experts now carries 28 GB/s per stack. M4 needs 5.0 and V4.1-Flash 9.7.
- 64 attention tiles per die have a place in the floor plan, not 96. With all work in its real order, M4 then keeps the flash busy for {{m.base.use}} % of the time and V4.1-Flash for {{v.base.use}} %, if heat were no limit.
- **These values count on eight result ports per attention tile; the circuit has two today.** With two, a product with fewer than 4,864 inputs waits until its results have left. M4 has next to none that short and stays at {{m.ports2.user}} tok/s per user. V4.1-Flash falls from {{v.base.user}} to {{v.ports2.user}}, and for hours from {{v.hotpins.user}} to {{v.ports2hotpins.user}}. The number of ports is a setting of the circuit; the finished layout of the block that holds them (`attn_head`) has two, so it and the wires of the tile have to be laid out again for eight. With eight ports, products of 19, 40 and 80 beats ran at 128 rows without a lost cycle (26 December, simulation).
- **They also count on rewrites that somebody places into the pauses.** A block has to be written again after so many reads (section 10). The base die only reports which block is due. Placing the rewrite between the reads is a task for the control processor, and neither the processor nor its program is built. If the rewrites come at any moment, each one stops the stream of its channel: M4 falls from {{m.base.user}} to {{m.free.user}} tok/s per user or less, V4.1-Flash from {{v.base.user}} to {{v.free.user}}. For hours it is {{m.freehot.user}} instead of {{m.hot.user}} and {{v.freehotpins.user}} instead of {{v.hotpins.user}}.

All of this is calculated, and none of it is built. The studies behind the plan are in [docs/notes/](../notes/) (`notes_soc_*.md`).

**Other chips** (PF: PFLOPS).

| | FP8 | FP4 | HBM | HBF |
|---|---|---|---|---|
| **This design (base configuration)** | 1.8 PF effective, 2.1 at the peak | 4.2 PF | 288 GB, 19.2 TB/s | 2.2 TB, 12.3 TB/s |
| NVIDIA B300 | 5 PF | 15 PF | 279 GB, 8 TB/s | – |
| NVIDIA Rubin | 17.5 PF | 35 PF | 288 GB, 19.2 TB/s | – |
| OpenAI Jalapeño (search excerpt) | 3.4 PF | 13.4 PF | 216 GB, 15.4 TB/s | – |

- This design has less compute than a B300 and more than 7 times its memory capacity. Its place is to run a model of 1.5 TB in a single package.
- Its 12.3 TB/s of HBF hold only while the flash is cool. For hours, heat allows about 2.4 TB/s (calculated, [heat.md](../heat.md)).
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

The commands are in [README.md](../../README.md), those for each block in [REVIEW.md](../../REVIEW.md). Place and route is run like this:

```bash
# one block: layout, sign-off at every corner, design rule check
flow/run_orfs.sh pe_row_fp4 asap7 1000 60 finish && flow/signoff.sh pe_row_fp4 asap7 1000 && flow/drc.sh pe_row_fp4 1000
# the FP4 row as a macro with clock gates
export FILES=rtl/pe_row_fp4.sv GATE=1 HARD="92.016 91.8" IO_LATENCY=140
flow/run_orfs.sh pe_row_fp4 asap7 800 0 generate_abstract && flow/signoff.sh pe_row_fp4 asap7 800_cg_hard
```

For 3 nm, first fetch the kit with `flow/platforms/gt3/get_gt3.sh`.
