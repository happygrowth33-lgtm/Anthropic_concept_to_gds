# An NPU that reads its weights from HBF: concept to GDS

**[V10.1 · Physical design and PPA](ontology/mapping/README.md#v101--physical-design-and-ppa)** · [English dashboard](ontology/mapping/physical.html) · [SQLite inventory](ontology/mapping/physical.sqlite) · [NPU and HBF cell counts](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/physical/index.md)

**[Micro Architecture Planning](ontology/mapping/README.md#micro-architecture-planning)** · [Plan index](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/microarchitecture/index.md) · [DMA recovery](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/microarchitecture/MA-DMA.md)

**[V8.1 · Sync Status](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/V8.1.md)** · [Requirement versions](ontology/mapping/mapwork/sdd/sync81.json) · [SDD dashboard](ontology/mapping/index.html#sdd/sys/S31)

**[V8 revalidation queue](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/V8.md)** · [Result format](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/V8-guide.md) · [Dashboard instructions](ontology/mapping/README.md)

**[SDD and firmware dashboard](ontology/mapping/README.md)** · [SoC Knowledge Space](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/SDD.md) · [Trace a DMA link loss](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/sdd/SYS.md#ip-sys-s31)

Follow the same requirement from the architecture review to RTL, firmware and verification. The [crosswalk](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/sdd.csv) links 200 reviewed IPs and keeps 62 proposed checks separate.

**Continuing the work? Start with [HANDOVER.md](HANDOVER.md):** what is finished, what is not, the next steps with their commands and how to set up a machine. **Reviewing it? Start with [REVIEW.md](REVIEW.md):** it says where everything is, how to run every block and where to look first. The design itself is described in
[docs/npu_hbf_design.md](docs/npu_hbf_design.md) (NPU and package) and [docs/hbf_base_die.md](docs/hbf_base_die.md) (logic die of the flash stack). **[docs/block_status.md](docs/block_status.md) shows the state of every block**,
from the package down to the hard macros. **[docs/layout_state.md](docs/layout_state.md) shows the layout of every block** as a picture, with the stage it has reached and its violations. **[docs/floorplan_status.md](docs/floorplan_status.md) compares the floor plans of both dies with these layouts**, block by block.

This repository designs an NPU that reads model weights from High Bandwidth Flash (HBF). It covers the concept, the performance model, RTL, verification, and place and route (GDS), all with open-source tools. **It is a study:** the process kits are predictive ones for research, no factory can make these layouts, and nothing here is ready for manufacture. The reference model is MiniMax M4. DeepSeek-V4.1-Flash is calculated along with it, in the same package. The weights of the MoE experts are spread over 4 HBF stacks, and every step reads all of them in a fixed order.

## Results so far

**Corrected on 25 December.** A review of our own found several numbers too high or given without their conditions. The values below are the corrected ones; [reviews/2026-12-25_own_roofline_review.md](reviews/2026-12-25_own_roofline_review.md) says what was wrong and why.

**The short version: the circuits read an HBF stack at 3.07 TB/s, but heat allows that for only 29 ms. For hours, it is about 0.6 TB/s.** Stacks of 8 dies instead of 16 bring most of the speed back for MiniMax M4. A model that fits into HBM keeps most of its experts there.

![Roofline](results/roofline.png)

**Whole steps**, 128 requests with a context of 294K tokens, in tokens per second. **Simulated:** every page of 4 KiB moves from the 64 flash channels through both dies and HBM to the sums, with the rules of our circuits and of the HBM4 standard (`model/sim`, [notes](docs/notes/notes_package_sim.md)). A second engineer has checked it on 26 December: all runs repeat to the digit, and a program of their own gives 1.4 % more for M4 and 5 % more for V4.1-Flash. Nothing is measured, and no flash maker confirms the 128 planes and the 2 µs per page.

| | M4: one user | M4: whole package | V4.1-Flash: one user | V4.1-Flash: whole package |
|---|---|---|---|---|
| With the circuits of the expert engine, the attention tile and the HBM controller as they stand | 26.0 | 3,333 | 72.6 | 9,296 |
| **With everything that is planned** | **29.1** | 3,724 | **90.2** | 11,551 |
| The same with the two result ports of today's layouts | 29.1 | 3,726 | 81.4 | 10,418 |
| The same with the 8-bit activations of V4.1-Flash's model file | - | - | 87.6 | 11,213 |
| For hours, hottest flash at 85 °C (0.60 TB/s per stack) | 6.4 | 818 | 28.3 | 3,628 |
| For hours, spare HBM filled with experts | 6.9 | 882 | 73.8 to 76.3 | 9,441 to 9,765 |

The first three rows have V4.1-Flash with 4-bit activations, because today's expert tiles take no others; whether the model stays good with them is open. All other values have 8 bits. **The plan counts on eight result ports per attention tile; the layouts that another agent finished until 30 December take the two of today's circuit** ([HANDOVER.md](HANDOVER.md)), and nobody has decided between two, four and eight. With two result ports the 8-bit rows give 79.8 instead of 87.6 and, for hours with experts in HBM, 66.4 instead of 73.8. The five runs with two or four ports and 4 bits were added on 2 January and played once. The first row is an upper value: with today's settings the simulator is 1 to 6 % faster than the circuits of one channel. The parts that join the blocks (network, control processor, copy engine) count as planned in every row; they are being built.

What is planned, and what each part is worth in the same simulation (one at a time, tokens per second and user):

| | V4.1-Flash without it, instead of 87.6 | M4 without it, instead of 29.1 | State |
|---|---|---|---|
| HBM gives single entries of keys and values in pieces of 512 bytes, not in blocks of 4 KiB | 80.1 | the same | being built ([soc.md](docs/design/soc.md), step 16) |
| Eight result ports per attention tile, not two; with four: 86.6 | 79.8 | the same | **the layouts take two** since 30 December (`attn_head` and `attn_trunk` are accepted with two); four or eight need new layouts of head, group and trunk; the decision is open |
| A second store for the sums at the HBM port | 83.0 | 28.2 | being built |
| Better values for the registers of the expert engine | 74.2 | 26.7 | found and tried, only values |
| The index of M4 sends the largest of 4 scores, not every score | - | 27.5 | planned (soc.md, section 9) |
| Worn blocks are written again in the pauses between the reads, not at any moment | 19.1 | 8.2 | the base die reports which block is due, nothing places the rewrites yet |

- **One flash channel that is late once holds up the other 15 channels of its stack.** If 1 page in 100,000 has to be read twice, M4 falls to 20.3 and V4.1-Flash to 63.0; with 1 in 1,000 to 16.7 and 57.6. A bound that keeps the channels together brings back 29.0 and 88.1, and 21.5 and 76.9. It is built and being tested. The effect was seen on the circuits with four channels, too: 8 µs late made a layer 72 µs longer. No flash maker has published how often a page needs a second read.
- With the 114 planes per channel that fit on our die V4.1-Flash does not change (88.6), and M4 reaches 26.9, because only 85 requests fit.

**The older calculation** (`model/whole_step.py`, [how](docs/step_model.md)) puts the work in its real order too, but not every page. It gives more, 2 % for M4 and 12 % for V4.1-Flash. Its values still stand in many places of the documents:

| Calculated | M4: one user | M4: whole package | V4.1-Flash: one user | V4.1-Flash: whole package |
|---|---|---|---|---|
| If heat were no limit | 29.8 | 3,818 | 97.8 | 12,514 |
| **For hours**, hottest flash at 85 °C | **6.5** (5.1 to 8.5) | 833 | 29.1 (22.8 to 38.1) | 3,719 |
| For hours, spare HBM filled with experts | 7.0 | 897 | **90.8** (81.1 to 93.9) | 11,623 |
| For hours, eight stacks of 8 dies and 4 HBM4 (not simulated) | **24.8** (19.1 to 25.4), 96 requests | 2,385 | 88.2, spare HBM filled | 11,285 |

It counts on the same conditions. If the rewrites come at any moment, M4 falls from 29.8 to 6.7 or less and V4.1-Flash from 97.8 to 26.2 or less, for hours from 6.5 to 3.2 and from 90.8 to 47.5. If the attention tiles keep two result ports, V4.1-Flash then reaches 86.5 instead of 97.8, and 81.3 instead of 90.8 for hours.

**Also new on 26 December, repeated by a second engineer: whole layers of experts in the circuits of one channel.** One of the 64 flash channels ran at the size of the product, with the circuits of both dies and of the HBM4 controller and with models of the flash, the HBM4 memory and the PHYs. Two blocks of arithmetic (the rows of the FP4 tile and the decoder of the error correction) ran as programs with the same timing. The load was that of 128 requests: the real shapes, the real number of tokens and choices, and attention's reads from HBM. Which expert a token chooses was drawn at random, all equally likely, and the weights were random numbers ([notes](docs/notes/notes_perf.md)). Two conditions differ from the table above: 114,400 tokens per request instead of 294,000, and V4.1-Flash with 4-bit activations, which the tile takes, instead of the 8-bit ones of its model file; with 8 bits, one expert in ten would have to be computed in two passes.

| One layer, 96 experts per stack | Pause of attention: given, not measured | Experts behind it, in the circuits | Calculated, link at the 192 GB/s of the standard | Calculated, link at the 219 GB/s that its circuits carry | Weights per channel over the whole layer |
|---|---|---|---|---|---|
| MiniMax M4 | 941 µs | 1,061 µs | 1,006 µs | 918 µs | 186 GB/s |
| DeepSeek-V4.1-Flash | 376 µs | 291 µs | 317 µs | 277 µs | 169 GB/s |

- **With the same link the circuits need longer than calculated:** the experts 5 % (V4.1-Flash) and 16 % (M4), a whole layer 2 % and 8 %. The first tile waits at the start of every layer, which the calculation leaves out, and the register values that our tests use for M4 are too small: better ones are being tried.
- These are times of one channel. The other 15 of its stack count as exactly in step; the simulation of whole steps says what it costs when they are not. Attention, the network, rewrites, second reads and wrong cells were not in these runs, and no whole step has run in the circuits.
- All 1.56 million sums that were compared are right to the last bit. The layer of V4.1-Flash was repeated to the cycle, that of M4 not yet.
- **Both dies have run together for the first time** ([chip_level.md](docs/handover/chip_level.md#1a-what-has-run-since-26-december-0901-to-1530-utc)): two of the 16 channels with small sizes, from the cold start over writing the flash to the finished sums, all right. The test also shows what is missing: no circuit of the compute die can write the flash yet, and after one lost link the whole engine of that stack has to be reset. **A second run measures the speed through both dies: 217 GB/s per channel**, 99 % of what the link carries, with 128 planes and the timing of the product (two channels, three short layers of M4, 2.19 million words, none wrong; the arithmetic is replaced by circuits of the same timing). Its first try had stood still: the engine had asked for pages while its own end of the link was still in reset, and such a request is lost.

**Read speed of one stack**

| Condition | TB/s | How it was obtained |
|---|---|---|
| Peak: NAND read time (tR) 2 µs, 94 planes or more per channel, circuits at 1 GHz, flash still cool | 3.07 | RTL simulation, one channel × 16. The NPU side is the circuit; flash and link are a behavioral model (`tb/hbf_ch_model.sv`) |
| **For hours, 16 dies, hottest flash at 85 °C** | **0.6** (0.47 to 0.79) | Calculated with 8 pJ per bit read, not measured. A second program gets the same speed from the same inputs, but less with its own ones: 0.31 (0.07 to 0.50) ([docs/heat.md](docs/heat.md)) |
| For hours, 8 dies | 1.2 (0.91 to 1.49) of 1.54 | Calculated in the same way, not measured. With its own inputs, the second program gives 0.98 where ours gives 1.37 (every input at its middle value) |
| tR 3 µs, 128 planes / the 114 planes that fit on a die | 2.80 / 2.49 | RTL, experts stored in the order in which they are read / calculated |
| Chips from the slow corner, link at half speed | 1.54 | Next speed grade of the specification |
| Attention holds up every layer for 23.5 % of its read time (M4) | 3.07 through HBM, 2.5 without HBM | Model of one channel (`model/attention_gap.py`). RTL runs of four short layers gave 3.07 and 2.64. The value through HBM needs 205 GB/s of HBM per channel. The base configuration has 173 GB/s left with M4 while attention runs: 3.00 TB/s |

A step reads all expert weights: 1.53 TB with M4, 0.29 TB with V4.1-Flash.

The package is two compute dies, 8 HBM4 and 4 HBF stacks. The FP4 units reach 4.2 PFLOPS. In today's plan of the compute dies, 128 attention tiles have a place: 1.8 PFLOPS of FP8 in use, 2.1 at the peak. All rates are for a clock of 1 GHz. `model/explore.py` compared the package with others: 6,560 designs were calculated, and 1,666 of them fit along the die edge, on the compute dies and into HBM and HBF. With 128 requests and cool flash, none of them is faster. For hours, packages with more and lower flash stacks are faster for M4 ([table](docs/npu_hbf_design.md#6-package-and-search-over-configurations)).

The key/value cache of M4 lies in HBF next to the weights, 5.12 GB per request at 294K tokens. With 128 requests, weights and cache fill the four stacks to 99 % of the 512 GiB that the specification gives a stack. The one plane whose size is published (1.43 mm², 256 MiB) is not enough for that: 114 fit on a die and hold 457 GiB per stack, room for 85 requests. The much smaller cache of V4.1-Flash stays in HBM.

**What misses its target:**

- **Heat.** For hours at a time, heat sets the speed and not the circuit: 0.6 TB/s per stack with 16 dies, calculated with cooling liquid of 35 °C at the stack and 8 pJ per bit read. Earlier versions of this page said 0.94. Eight stacks of 8 dies hold the same 2 TiB and can be read at 9.6 TB/s in all instead of 2.4. They leave room for only four HBM4 stacks and need a new floor plan of the compute dies.
- **Clock.** After layout in 7 nm, every finished block reaches at least 1.002 GHz in the typical corner, but most of them only 0.67 to 0.87 GHz in the slow corner. A sign-off with reserves takes away another 7 to 9 %. A whole channel is slower: 795 MHz in the typical corner and 538 MHz in the slow one, estimated with the real pins of all nine blocks. Two connections between blocks set this limit. Each of them needs a register stage; until then, a channel runs at the next lower speed grade even with typical chips. The base die runs on the clock of the UCIe PHY, so a slow one falls back to the next speed grade, 16 GT/s: 1.54 TB/s per stack at the most. With slow compute dies as well, that is 15.8 tok/s per user with M4 and 63.8 with V4.1-Flash.
- **Planes.** The circuits of the base die know only powers of two. 128 planes of the published size do not fit on a flash die, and 64 give 2.10 TB/s. An address map for 96 to 114 planes is still missing. The vertical connections would also need 72 mm² at 1 Gb/s per line; with a serializer for 4 Gb/s, which is not designed, they fit.
- **Lifetime.** Blocks must be written again after a number of reads, and that uses up the flash. The base die is built for blocks of 1,024 pages and a limit of 500,000 reads. At the speeds above for hours, the flash then lasts 1.4 years with M4, 1.7 with V4.1-Flash and experts in HBM, and 0.4 with M4 on eight stacks of 8 dies. With the block size and limit of a [published study](https://arxiv.org/abs/2611.36929) (256 pages, 1 million reads) it is 11, 13 and 3 years. The target is 5 years. All these years count with 100,000 writes per block, taken from the same study; the register MAXPEC of the base die promises only 50,000, and with that they halve.
- **Package size.** The interposer takes 4,956 mm² (5.8 reticles), with eight stacks of 8 dies 5,460 mm² (6.4). 5.5 reticles are in volume production; 9.5 are announced for 2027.

All targets and how far they are met are in `ontology/`.

**What the numbers rest on:**

- The base configuration assumes 128 planes per channel and a tR of 2 µs, as the SK hynix America paper does. 3 µs, the read time in the HyPAIC paper (SK hynix is a co-author), is the cautious case. No vendor has published either value for flash made for HBF.
- The base die can correct flash with up to 7.5 × 10⁻⁵ wrong cells per page. The usual fast 1-bit mode of today's chips has [more, 1.2 × 10⁻⁴ to 3.0 × 10⁻³](https://arxiv.org/abs/2209.05566); the same chips stay far below it when they are programmed longer, with a wide gap between the two states. HBF has to be built that way. Nobody has shown it yet at the program time that we assume ([details](docs/hbf_base_die.md#not-built-and-assumptions)).
- Both models run with random values of the same size and shape. The weights of M4 have not been published, and those of V4.1-Flash were not downloaded.
- If more than 32 tokens crowd onto one expert, its weights stay in HBM and are used for several lots of tokens. Even when one expert in eight had four lots, the stack was still read at 3.07 TB/s (RTL, M4).
- The FP4 tiles take the inputs of the experts in FP4, too. DeepSeek's engine keeps the inputs in FP8, and vLLM's Ascend implementation keeps them in FP4. No published figure was found for the difference in accuracy between the two on V4.1-Flash.
- **Experts of other models.** The path that reads expert weights and multiplies with them is not tied to one model. The experts of eight open models (gpt-oss-120b, DeepSeek-V4-Flash, V4.1-Flash and V4-Pro, Qwen3.5-397B, GLM-5.3, Kimi-K2.7-Code, Kimi-K3) and of MiniMax M4, whose weights are not published, ran through the same circuit at their real size, with only the settings changed. Every result was exactly right (RTL, random values, `results/open_models.json`). In these runs of four layers with a gap of 23.5 %, the experts were read at 3.07 TB/s through HBM and at 2.63 to 2.65 TB/s without it; if every layer has the gap, it is about 2.5. The test covers only this path. Attention, routing and the function between the two products of an expert are not part of it.
  - The experts must lie in flash back to back, without gaps, and in the order in which they are read: the first two parts of the next expert come before the third part of this one. At a tR of 3 µs this order gives 2.80 TB/s. Expert behind expert, it is 2.69 with M4 and 2.62 with V4.1-Flash, and 2.60 if every expert starts at the same plane (RTL, `results/m4_ROWS2_HA_W17_MEM_LG21_3us_*.json`, `results/m4_ROWS2_HA_W17_base3.json`).
  - The expert engine, which sorts the tokens to their experts, is narrower: it has fields for 8 choices per token and 512 experts per layer. Qwen3.5 (10 choices) and Kimi-K3 (16 choices, 896 experts) do not fit it as it is.
  - The experts of gpt-oss-120b (2,880 × 2,880) are not multiples of 512 and 256, so they were padded with zeros. 12 % of what is read is padding.
- **All the rest of other models.** Attention, index, router and the function inside an expert exist as circuits only in the form that M4 needs. Of 35 public models that were examined, these units cover only M4 completely. For 19 others, V4.1-Flash among them, they cover the experts but not the rest. 3 need wider fields in the expert engine. The remaining 12 need other functions inside their experts, or have no experts.
  - The whole step of V4.1-Flash is therefore calculated as if the FP8 units could do its attention as well as they do that of M4. 30 other public models are calculated in the same way (`results/whole_step.json`).
  - A plan for on-die network, control processors and more general attention tiles is written. An independent check found mistakes in it, and it has been repaired since. All 35 models run in it as tables. None of it is built. Since 26 December, 10:08 UTC, control processor, network, DMA and a simulation of whole steps are being built and tested; nothing of it is finished.

## HBF base die

The logic die under the flash dies is being built in RTL after the OCP specification: read path, write path, error correction, block management, registers, start-up, 16 channels.
[docs/hbf_base_die.md](docs/hbf_base_die.md) explains it, [docs/hbf_spec_coverage.md](docs/hbf_spec_coverage.md) goes through the specification point by point. The RTL is written,
except for test port and self test, which are not started, and the UCIe PHY, which is put aside for now. A whole channel passes all 35 tests. The complete base die has run with all 16 real channels at once: 55.7 MB written, 47.3 MB read back and compared, none wrong, while three channels were reset (26 December; small sizes, one random start, a generator of traffic in place of the compute die). Its speed is shown with stand-ins for the flash channels, 3,509 GB/s through the real link. What has been tested with both dies, and what has not: [chip_level](docs/handover/chip_level.md). Layout: every block of the base die is placed and has its clock tree. On 26 December, 15:30 UTC, twenty-six blocks met all criteria, fourteen of the base die and twelve of the NPU; [docs/layout_state.md](docs/layout_state.md) has the current list.

![Block diagram of the base die](docs/img/hbf_base_die.png)

## Folders

| Folder | Content |
|---|---|
| `ontology/` | Objects and links that lead from sources to decisions, requirements, components, verification and metrics. Open `index.html` in a browser for a visual version |
| [`ontology/mapping/`](ontology/mapping/) | See [SoC progress](ontology/mapping/soc-progress.csv), [firmware procedures](ontology/mapping/fw-steps.csv), [registers and RV32 ABI](ontology/mapping/fw-interface.json), and [firmware tests](ontology/mapping/fw-tests.csv). Follow [ARD, SoC, subsystem and IP requirements](ontology/mapping/sdd-review.csv) through [read, write, block erase and secure erase checks](ontology/mapping/sdd-operations.csv). Inspect [200 evaluation criteria](ontology/mapping/requirement-register.csv) for HBF, NPU, UCIe, [NAND, TSV and system qualification](ontology/mapping/qualification-review.csv), [implementation and verification rates](ontology/mapping/acceptance-scope.csv) and 2,137 SoC specification candidates at `c7a3497`. Download the [dashboard](ontology/mapping/index.html) and open it locally, or use the [mapping](ontology/mapping/mapping.csv), [SQLite database](ontology/mapping/trace.sqlite) and [workbook](ontology/mapping/SoC-mapping.xlsx). Links to tests do not establish acceptance. |
| `HANDOVER.md`, `docs/handover/` | Guide for whoever continues; one note per area by the engineer who did it |
| `REVIEW.md`, `reviews/` | Guide for reviewers; reviews |
| `rtl/` | NPU: flash reader, ring in HBM, FP4 and INT tiles; `engine/` expert engine, `npu/` flash end of the compute die, `attn/` FP8 matrix and attention tile, `vec/` SwiGLU, norm, block choice, routing, `hbm/` HBM4 controller |
| `rtl/hbf/`, `rtl/hbf_ecc/` | HBF base die |
| `rtl/link/`, `rtl/ucie/` | AXI over UCIe and the die-to-die adapter; the files of the PHY are unfinished |
| `tb/` | Models of flash, HBM4 and link, cocotb tests per block, planted faults (`mutate.py`), `quick.py` = one short run of every block |
| `model/` | **Whole steps with all work in its real order (`whole_step.py`, model files in `step/models/`)**, what heat allows for hours (`heat.py`, and `heat_3d.py` as a second opinion), upper limit of the package (`package_model.py`), read speed when every layer waits for attention (`attention_gap.py`), search over configurations (`explore.py`), size and upper limit of other public models (`open_models.py`), error rate that the base die can correct (`ecc_limit.py`), the roofline picture (`plot_roofline.py`) |
| `flow/` | OpenROAD place and route, sign-off, DRC, pictures of the GDS |
| `lay/` | Queue of the layouts: a job file for every run, scripts of the engineers |
| `gds/` | Results of place and route (7 nm, 3 nm, 2 nm). KLayout opens the `.gds.gz` files directly. `views/` holds LEF and Liberty of the finished blocks |
| `merge/`, `formal/`, `rules/`, `work/` | Which version of every circuit was taken and why; proofs; rules that compare circuits, tests, models and documents; unfinished work |
| `results/` | Values from tests and from place and route, figures |
| `docs/` | Design of NPU and package (`npu_hbf_design.md`), plan for speed grade 3 and the UCIe link (`hbf_sg3_plan.md`), heat (`heat.md`), width of every bus (`bus_widths.md`), base die, coverage of the specification, state of every block; `parts/` templates of the first three; `design/` tasks given to the designers, `notes/` what they report |
| `tools/` | Fill the first three documents with the values in `results/` |
| [`fpga/kv260_glm/`](fpga/kv260_glm/README.md) | Test on real hardware that the owner asked for on 2 January 2027: these circuits at small sizes on a KV260 board, an SSD in place of the flash cells, GLM-5.3-Flash as model. The plan is decided ([PLAN.md](fpga/kv260_glm/PLAN.md)); on main so far the plan, the study behind it and one script that measures what the board and the SSD can do, without writing to the disk |
| `studies/`, `third_party/` | Studies for control processors, network and other models; code of others |
| `hbf_bw_model.py` | First estimate: read speed of a stack over speed grade, number of banks and read time |

## Run it

```bash
pip install verilator==5.54.0 cocotb==2.1.0 numpy
export PATH="$(python -c 'import os, verilator; print(os.path.dirname(verilator.__file__))')/bin:$PATH"
JOBS=4 python tb/quick.py                                                 # one short run of every block
NAME=skh_2us TR=2000 SENSE=0,0 python tb/run.py bandwidth BANK_LG=5        # channel bandwidth
ATT=0.235 RING=0.5 LAYERS=4 EXPERTS=8 python tb/run.py m4 ROWS=2 HA_W=17   # M4 experts, through HBM and without it
MODEL=v41f ATT=0.18 RING=0.5 LAYERS=4 EXPERTS=26 python tb/run.py m4 ROWS=2 HA_W=17    # DeepSeek-V4.1-Flash experts
PACK=48 MODEL=v4pro ATT=0,0.235 RING=0.5 LAYERS=4 EXPERTS=12 python tb/run.py m4 ROWS=2 HA_W=17 MEM_LG=21    # another public model
MODEL=v41f HRATE=231 RING=0.3 ATT=0.5 RES=4 LAYERS=8 EXPERTS=12 python tb/run.py m4 ROWS=2 HA_W=17    # 1/3 of the experts pinned in HBM
python tb/mutate.py                                                        # plants one fault at a time to see whether the tests catch it
python model/package_model.py --check && python model/package_model.py     # compares the model with the RTL, then calculates the main cases
python model/attention_gap.py && python model/explore.py                   # read speed when every layer waits for attention; search over the configurations
python ontology/build.py && python ontology/page.py                        # fills in the metrics again and builds the page
python ontology/coverage.py                                                # specification of the base die: requirement, module, test
python tools/filldoc.py                                                    # fills the design documents again from docs/parts/ and results/
```

Place and route runs in the Docker image `openroad/orfs` (`flow/run_orfs.sh`). The text of the specification is available from [OCP](https://www.opencompute.org/) (it is not in this repository).

All three processes (ASAP7, GT3, GT2N) are **predictive PDKs for research that cannot be manufactured**. The standard cells in the `gds/` layouts belong to these PDKs and are under the BSD-3 license (`gds/LICENSE.*`).

No license has been chosen yet. Code and numbers of others keep their own; [third_party/README.md](third_party/README.md) lists them.
