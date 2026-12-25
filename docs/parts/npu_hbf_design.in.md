<!-- Template of docs/npu_hbf_design.md: change the text here, then run tools/filldoc.py, which puts in the numbers, the tables and the parts (@@...@@). -->

# NPU, HBM and HBF designed together: reading public models at 3.07 TB/s per stack

Updated 2026-12-25. `ontology/` links every value to its source and its evidence file. Open `ontology/index.html` in a browser for a visual version. [hbf_sg3_plan.md](../hbf_sg3_plan.md) sums up the HBF specification, and [hbf_base_die.md](../hbf_base_die.md) describes the logic die under the flash dies.

**The numbers for a whole step on this page are upper ends.** They come from a model in which all work of a layer overlaps. A [review of our own](../../reviews/2026-12-25_own_roofline_review.md) found on 25 December that the steps wait for each other. A new model with these waiting times is being finished. Until it is in, use the row "steps one after another" in section 1.

## 1. Conclusion

- **The circuit keeps up with 3.07 TB/s per stack**, if the flash reads a page in 2 µs, a channel has at least 94 planes, the circuits run at 1 GHz and the stack is cooled. One HBF channel reads 192.0 GB/s in RTL simulation at a clock of 1 GHz, and a stack has 16 channels. The speed holds even if attention blocks 45 % of the time, because the weights that arrive meanwhile wait in HBM. For layers of real size this needs 128 places in the table of the ring; with the 64 of the first version a stack fell to 2.8 TB/s. In these runs the NPU side is the circuit. One model stands for flash, base die and link, another one for HBM. The base die's own read path reaches 192.0 GB/s as well (section 8).
- **The condition is the NAND.** The base configuration assumes 128 planes per channel and a read time (tR) of 2 µs, as the SK hynix America paper does. In the cautious case of 3 µs, the read time in the HyPAIC paper (SK hynix is a co-author), a stack gives 2.80 TB/s if the experts are stored in the order in which they are read. With the 114 planes of published size that fit on a die it is 2.49 TB/s (calculated). No vendor has published the real values of NAND made for HBF.
- **Both models were calculated with the same package and the same number of compute units.** With 4 HBF and 8 HBM4 stacks, 128 requests at once and a context of 294K tokens:

| | MiniMax M4 (2.74T) | DeepSeek-V4.1-Flash (552B) |
|---|---|---|
| Expert weights read in every step | 1.53 TB | 0.29 TB |
| **Steps one after another** (review of 25 December): stack read speed | 2.81 to 2.87 TB/s | 2.06 to 2.25 TB/s |
| One user | **30.6 to 31.3 tok/s** | **100 to 109 tok/s** |
| Whole package | 3,920 to 4,010 tok/s | 12,800 to 14,000 tok/s |
| Upper end, all work of a layer overlaps: stack read speed | {{m.tbs}} TB/s ({{m.util}} %) | {{v.tbs}} TB/s ({{v.util}} %) |
| One user | {{m.user}} tok/s | {{v.user}} tok/s |
| Whole package | {{m.all}} tok/s | {{v.all}} tok/s |
| HBF in use | {{m.hbf_gb}} GB ({{m.fill}} %) | {{v.hbf_gb}} GB ({{v.fill}} %) |
| Power of the package (memory, compute, wiring) | {{m.watt}} W | {{v.watt}} W |

The values for a whole step are calculated. The model of one channel behind them agrees with all {{check.runs}} RTL runs within {{check.worst}} %, and within {{check.mean}} % on average; a whole step has not been simulated. For V4.1-Flash they assume that the FP8 units can do its attention, too. The circuits of today cover attention only in the form that M4 needs (section 11).

- **With M4, reading from HBF sets the speed, not compute.** The FP4 units use only {{m.fp4use}} % of their peak. To go faster, the package needs more HBF stacks. With V4.1-Flash, attention sets it: the flash is busy for 67 to 73 % of the time.
- **HBF pays off for models that do not fit into HBM.** The experts of M4 take 1.52 TB. With HBM4 alone, that would need 43 stacks of 36 GB. For V4.1-Flash, several GPUs that hold the model in HBM are faster per chip (section 11).
- **Heat, lifetime and the clock in the slow corner are not solved yet** (section 10). With the published heat model and 8 pJ/bit, a stack must stay below 0.94 TB/s to keep within 85 °C for hours. This value assumes cooling water of about 22 °C and a base die of 5.6 W, and a new calculation with less friendly values is under way. At 0.94 TB/s, a whole step of M4 gives {{m.heat}} tok/s per user, about a third.
- **Under way:** the last tests of the HBF base die, and its layout. The 16 channels of a stack have not run all together yet (section 8). **Not started:** on-die network and control processors of the compute die. A plan for them is written, checked and repaired (section 11).

## 2. Roofline

![roofline](../../results/roofline.png)

- The horizontal axis is the number of operations done with 1 byte read from HBF. The vertical axis is the compute rate of one stack. The slanted lines are the read speeds measured in RTL for each NAND condition. The horizontal line is the sum of the FP4 multipliers, 1,049 TFLOPS (4,096 rows of 128 multipliers, 1 GHz). With the shapes of the real experts, M4 can use 932 of them and V4.1-Flash 987.
- Even if 32 tokens share every expert, M4 gets to 114 operations per byte and 348 TFLOPS. That is short of the bend at 303 operations per byte (932 TFLOPS), so HBF is the limit.
- The rings are calculated values for a whole step. They include attention, the draft model and the LM head.

## 3. How the targets were derived

| Requirement | Basis | Formula | Now |
|---|---|---|---|
| Stack read speed of 3.07 TB/s | [OCP HBF v0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf/), speed grade 3 | 32 GT/s × 64 bits × 75 % × 16 channels | 3.07 at tR 2 µs, 2.80 at 3 µs with 128 planes (RTL) |
| 16 UCIe modules | NPU and HBF meet only through UCIe. The specification has one module per channel | 16 modules × 192 GB/s = 3.07 TB/s | All 16 together: {{mod16.2us}} TB/s, at 3 µs {{mod16.3us}} TB/s (RTL) |
| NAND reads as fast as the link | Pages of 4 KiB; every plane gives one page per tR | planes × 4 KiB ÷ tR ≥ 192 GB/s | 94 per channel needed (2 µs), or 141 (3 µs) |
| Experts and key/value cache of 128 requests fit into HBF | [M4 report](https://arxiv.org/abs/2612.11484): 384 × 64 experts of 61.9 MB, 256 bytes of cache per token in each of 68 layers | (1.527 TB in whole pages + 128 × 5.12 GB) ÷ 0.55 TB = 3.97 | 4 needed, 4 used, if a stack holds the 512 GiB of the specification. The 114 planes of published size that fit on a die hold 457 GiB: room for 85 requests |
| The compute tile takes in all that arrives | Tile input of 256 bytes per cycle | 256 B × clock ≥ 192 GB/s | 750 MHz or more needed |
| Reading goes on during attention | Amount of attention compute in M4, [MFlashKV](https://arxiv.org/abs/2612.09588) | blocked share of time ≤ 1 ÷ (1 + 192 ÷ HBM bandwidth per channel) | Up to 51 %. At 45 %, 3.07 holds with layers of real size and 128 places in the table of the ring (RTL). It needs 205 GB/s of HBM per channel; the 173 that the base configuration has left with M4 give 3.00 (calculated) |
| Attention within 1/4 of the read time | 554M MACs per token that block, 1,024 tokens | 2 × 554M × 1,024 ÷ (0.24 × 1.94 ms) | 2.44 PFLOPS of FP8 needed, rounded up to 2.5. Today's plan of the compute dies has room for 128 tiles, 1.78. Attention then takes 46 to 50 % of the read time; M4 still loses little, because the ring hides it |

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
| Tokens computed per request and step → accepted | 8 → 4.16 (assumption) | 6 → 3.5 |
| Weights that stay in HBM | 37.8 GB | 18.8 GB |
| Key/value cache of one request, 294K tokens | {{m.kv_flash}} GB in HBF. HBM keeps {{m.kv}} GB of it: the index and the blocks that are used most | {{v.kv}} GB, all in HBM |
| Also kept in HBF | – | Lookup table (Engram) of 197 billion parameters: 768 million rows of 264 bytes make 203 GB, or 210 GB in whole pages of 4 KiB (15 rows each) |

**Everything is read, in a fixed order.** With 128 requests, 93 to 99.8 % of the experts of a layer are used at least once (calculated from published traces of other expert models). So the design does not pick what it needs and wait for it. It streams all experts in the order in which they are stored. The first two parts of the next expert come before the third part of this one, because the third part can only be computed when the other two are done. At a tR of 3 µs this order decides over 2.80 or 2.62 TB/s. What will be read is known in advance, so the NAND latency of several µs does not show. Three principles come from [MFlashKV](https://arxiv.org/abs/2612.09588): settle early what will be read, read whole 4 KiB pages, and separate sending commands from receiving results.

**The key/value cache of M4 lives in HBF.** With 128 requests it takes {{m.kv_all}} GB, and together with the experts it fills four stacks to {{m.fill}} %. There is room for {{m.max_n}} requests at 294K tokens; 192 would take {{m.kv_192}} % of the four stacks. The cache hardly costs any read speed: [MFlashKV](https://arxiv.org/abs/2612.09588) reads 205.9 MB from flash per step for 128 requests, 0.01 % of what a step reads anyway. Writing the cache is not part of the calculation.

**HBM fills the gaps that attention leaves.** The experts of a layer can only be computed once the attention of that layer has finished. The weights that arrive in the meantime go into a ring buffer in HBM. Of the two compute tiles, one works on what comes straight from HBF and the other on what comes from HBM.

Read speed of one channel in GB/s:

{{table.gap}}

- "Every layer" is the case that counts: attention holds up each layer for this share of the time it takes to read the layer. It is calculated with the model of one channel and layers of real size (`model/attention_gap.py`). In the RTL runs, nothing holds up the first of the four layers, so they are faster without HBM. On all stored runs, the model is within {{check.worst}} %.
- To reach the values with HBM, the ring needs room for half a layer (11.9 GB for M4, 3.6 GB for V4.1-Flash), and HBM must set aside 205 GB/s for every channel. With 128 GB/s and attention at 23.5 %, the read speed drops to {{gap.hbm128}} GB/s.

**HBM does not deliver its pin speed.** At pin speed, every HBF channel would get 300 GB/s. With the controller RTL on the HBM4 model, the measured rate is {{hbm.r}} GB/s for reads only and {{hbm.w}} GB/s for writes only. When reads and writes are mixed, they share the time. This is with 2.5 ns between reads in the same bank group (tCCD_L), the slower of two published values. With the faster one, reads reach {{hbm.r_fast}} GB/s, too. The package calculation uses the slower one. While attention runs in the base configuration, the ring can take in {{m.ring}} GB/s per channel with M4. With V4.1-Flash it is {{v.ring}} GB/s in most of the 40 layers and {{v.ring_few}} GB/s in {{v.few}} of them: the first one of a step, and the four that search a list of 16,384 candidates in the index.

**What keeps a whole step below 3.07 TB/s** (calculated).

| Share of the read speed that is lost | M4 | V4.1-Flash |
|---|---|---|
| At the end of a step: LM head, draft model and dense layers hold up reading for longer than the ring can hide | {{m.lost_end}} % | {{v.lost_end}} % |
| In the four layers that search the whole index | – | {{v.lost_scan}} % |
| Because attention leaves the ring less of HBM than the link delivers | {{m.lost_hbm}} % | {{v.lost_hbm}} % |
| **All together** | **{{m.lost}} %** | **{{v.lost}} %** |

The parts influence each other, so their sum is a little smaller than the whole. Without all of them, nothing would be lost.

**When tokens crowd onto one expert, it is read again from HBM.** A tile takes up to 32 tokens at a time. If more tokens want an expert, one copy of it stays in the HBM ring and is computed several times, 32 tokens at a time. An expert that nobody wants is dropped as soon as it arrives. Even when one in eight experts of M4 size had four lots of tokens, HBF was still read at 192 GB/s (RTL, four layers, attention at 23.5 %). If the tokens are drawn at random from a Zipf distribution (exponent 0.5 to 1.0), 4 to 18 % of a layer is computed again. In the test above it was 37.5 %, which is more than that.

**Some of the experts are pinned in spare HBM.** Pinned experts are not read from HBF. The tile in charge of the weights from HBM computes them whenever it has time. In this table, attention holds up every layer for a third of the time it takes to read all its experts.

{{table.pinned}}

Half in HBM is no faster than a third. Pinned experts, too, can only be computed once attention is done, and then the tile for the weights from HBM and the HBM itself are busy to the end of the layer. The short runs do not show this clearly, because nothing holds up their first layer.

Filling the spare HBM of the base configuration pins {{mp.pins}} of the 384 experts of every layer with M4 and raises the speed per user from {{m.user}} to {{mp.user}} tok/s. With V4.1-Flash it pins {{vp.pins}} and raises the speed from {{v.user}} to {{vp.user}} tok/s (calculated with the package model).

## 6. Package and search over configurations

The base configuration is a 2.5D package with 2 compute dies, 8 HBM4 stacks (288 GB, 19.2 TB/s) and 4 HBF stacks (2.2 TB, 12.3 TB/s) on a silicon interposer.

| Item | Value | Basis |
|---|---|---|
| Interposer | (52 + 2 × 16) × (33 + 2 × 13) = 4,956 mm² | HBF: 10.975 × 16 mm from the specification. HBM4: 11 × 13 mm, [assumption of a paper](https://arxiv.org/abs/2510.15893) |
| Place of the HBF stacks | Two each at the left and right edges of the compute dies | UCIe-A reaches only 2 mm ([2510.06513](https://arxiv.org/abs/2510.06513)) |
| UCIe modules | 16 UCIe-A x64 modules per HBF stack, the same number on the base die and on the compute die. 64 in all on the NPU side | One module is 388.8 µm wide. The bump map of the specification puts the 16 in four groups of four that take 9.4 mm of the 10.975 mm edge. The modules of the compute die must stand opposite |
| FP4 compute | 1,049 TFLOPS per stack (4,096 rows of 128 multipliers) | From 7 nm place and route: {{fp4.stack_mm2}} mm² per stack, {{fp4.all_mm2}} mm² for four stacks |
| FP8 compute (attention) | 2.5 PFLOPS effective in this calculation. Today's plan of the compute dies has room for 1.78 (128 tiles, 348 mm²) | Formula in section 3 |
| Size of the FP8 units | {{fp8.rows}} rows, {{fp8.mm2}} mm² for the rows alone; a tile of 128 rows with memories and network is planned with 2.72 mm² | 64 multipliers per row, 7 nm place and route, {{fp8.use}} % utilization |
| HBM in use | M4 {{m.hbm_gb}} GB, V4.1-Flash {{v.hbm_gb}} GB | Key/value cache (with M4 only its index and the blocks used most), weights that stay in HBM, ring buffer |
| HBF in use | M4 {{m.hbf_gb}} GB ({{m.fill}} %), V4.1-Flash {{v.hbf_gb}} GB ({{v.fill}} %) | Experts; with M4 also the key/value cache, with V4.1-Flash the lookup table |

{{designs}} configurations were calculated over both models: 1 to 8 HBF stacks, 2 to 8 HBM4 stacks, 1 to 10 PFLOPS of FP8, 32 to 256 requests and four NAND conditions (`model/explore.py`). Each was calculated twice, with the spare HBM left empty and with experts pinned in it. Those whose stacks do not fit along the die edge, or whose HBM or HBF is too small, were left out of the comparison; {{designs.fit}} remain. The area of the compute dies is not checked yet: with it, at most 1,768 remain, and the last two rows of the table below need more area than the dies have. `results/explore.json` holds all of them, each twice, and a few more for a context of 114K tokens: {{rows.all}} designs, of which {{rows.fit}} fit.

{{table.config}}

- More stacks make it faster, but HBF utilization falls to {{big.util}} % and the interposer grows to {{big.mm2}} mm².
- V4.1-Flash also runs with 1 HBF and 2 HBM4 stacks. With 128 requests, that gives {{small.user}} tok/s per user at {{small.watt}} W.

**Power** of the base configuration, averaged over a step:

{{table.power}}

- The value for on-chip wiring is a lower limit, because only straight wires were measured. The published wire energy is 0.15 to 0.25 pJ/bit/mm, which is {{wire.times}} times as much. With these values, the wiring alone takes {{wire.lit}} W.
- SRAM is not included. The public process kits contain no real SRAM.

## 7. Circuits

@@RTL@@

## 8. Verification

@@VERIFY@@

## 9. GDS

@@GDS@@

## 10. What still falls short

| Item | Calculated now | What is needed |
|---|---|---|
| Heat | 197 W per stack at 8 pJ/bit. Converted with the [published heat model](https://arxiv.org/abs/2608.11668), less than 0.94 TB/s are possible at 85 °C. This value assumes cooling water of about 22 °C and a base die of 5.6 W, both too kind; it is being calculated again. At 0.94, a whole step gives {{m.heat}} tok/s per user with M4 ({{m.heat_all}} per package), about a third of the value in section 1 | Most experts of V4.1-Flash in spare HBM, stacks with 8 dies instead of 16, cheaper reads (published: 6.1 to 20 pJ/bit) |
| Clock | All rates are for 1 GHz. After layout in 7 nm, the blocks reach 0.99 to 1.23 GHz in the typical corner, but only 0.67 to 0.81 GHz in the slow one (section 9). A sign-off with reserves takes away another 7 to 9 %. The base die runs on the clock of the UCIe PHY, so a slow one falls back to the next speed grade, 16 GT/s: 1.54 TB/s per stack, 16 to 18 tok/s per user with M4 and 71 to 80 with V4.1-Flash | Blocks that reach 1 GHz in the slow corner, too, or a data path of twice the width at half the clock |
| Read disturb and lifetime | A block must be rewritten after 1 million reads ([HBFresh](https://arxiv.org/abs/2611.36929)). If the same place is rewritten every time, the flash lasts about 1.5 years with M4 and 0.3 years with V4.1-Flash. When the rewrites take turns through the free space, V4.1-Flash gets to about 2 years. M4 gains nothing that way, because its experts and key/value cache fill the stacks (blocks of 256 pages, 100,000 writes). The base die is built for blocks of 1,024 pages and starts with a limit of 500,000 reads: 0.2 and 0.3 years. The target is 5 years | Smaller blocks, cells that withstand read disturb, experts that are read often moved to HBM |
| Number of planes | With the [published plane](https://arxiv.org/abs/2607.10186) (1.43 mm², 256 MiB), about 114 fit on one die. The 94 planes needed at a tR of 2 µs fit; the 128 of the base configuration and the 141 needed at 3 µs do not. 114 planes hold 457 of the 512 GiB. The circuits know only powers of two, so today it would be 64 planes and 2.10 TB/s | An address map for 96 to 114 planes; a plane of 256 MiB on at most 1.28 mm² for 128 of them. A serializer for the vertical connections: at 1 Gb/s per line they take 72 mm² |
| Interposer size | 4,956 mm², 5.8 reticles | The size announced for volume production is 5.5 reticles, 4,719 mm². This was confirmed only through a search excerpt |
| Format of the expert inputs | The FP4 tiles take the inputs in FP4, too. DeepSeek's engine uses FP8 inputs | No publication was found on the accuracy of V4.1-Flash with FP4 inputs |
| Weights | Run with random values of the same size and shape. The weights of M4 have not been published | A verification that runs the whole model with real weights |

Not included in the calculation: prompts (prefill), writing the key/value cache into the flash, the power of SRAM, control circuits and the HBF base die, the power for reading again from HBM when the use of the experts is uneven, and the rewrites that frequent reading makes necessary. If these fit into the pause between two steps they cost nothing; with the block size of today's base die they cost 3 to 7 %, and 40 % or more if nobody plans them.

## 11. Other models, other chips

**Other public models.** Upper limit when 4 HBF stacks read all experts in every step (`model/open_models.py`). With a draft model, multiply this by the number of accepted tokens.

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
- 64 attention tiles per die have a place in the floor plan, not 96. Played one step after another, M4 then keeps the flash busy for 0.89 of the time or more, V4.1-Flash for 0.67 to 0.75.

All of this is calculated, and none of it is built. The studies behind the plan are in [docs/notes/](../notes/) (`notes_soc_*.md`).

**Other chips** (PF: PFLOPS).

| | FP8 | FP4 | HBM | HBF |
|---|---|---|---|---|
| **This design (base configuration)** | 1.8 PF effective, 2.1 at the peak | 4.2 PF | 288 GB, 19.2 TB/s | 2.2 TB, 12.3 TB/s |
| NVIDIA B300 | 5 PF | 15 PF | 279 GB, 8 TB/s | – |
| NVIDIA Rubin | 17.5 PF | 35 PF | 288 GB, 19.2 TB/s | – |
| OpenAI Jalapeño (search excerpt) | 3.4 PF | 13.4 PF | 216 GB, 15.4 TB/s | – |

- This design has less compute than a B300 and more than 7 times its memory capacity. Its place is to run a model of 1.5 TB in a single package.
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
export FILES=wip/fp4_tile/rtl/pe_row_fp4.sv GATE=1 HARD="92.016 91.8" IO_LATENCY=140
flow/run_orfs.sh pe_row_fp4 asap7 800 0 generate_abstract && flow/signoff.sh pe_row_fp4 asap7 800_cg_hard
```

For 3 nm, first fetch the kit with `flow/platforms/gt3/get_gt3.sh`.
