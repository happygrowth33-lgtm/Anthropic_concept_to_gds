# An NPU that reads its weights from HBF: concept to GDS

**Reviewing this design? Start with [REVIEW.md](REVIEW.md).** It says where everything is, how to run every block and where to look first. The design itself is described in
[docs/npu_hbf_design.md](docs/npu_hbf_design.md) (NPU and package) and [docs/hbf_base_die.md](docs/hbf_base_die.md) (logic die of the flash stack). **[docs/block_status.md](docs/block_status.md) shows the state of every block**,
from the package down to the hard macros: what is done, under way or not started.

This repository designs an NPU that reads model weights from High Bandwidth Flash (HBF). It covers the concept, the performance model, RTL, verification, and place and route (GDS), all with open-source tools. The reference model is MiniMax M4. DeepSeek-V4.1-Flash is calculated along with it, in the same package. The weights of the MoE experts are spread over 4 HBF stacks, and every step reads all of them in a fixed order.

## Results so far

**Corrected on 25 December.** A review of our own found several numbers too high or given without their conditions. This page has the corrected values, and [reviews/2026-12-25_own_roofline_review.md](reviews/2026-12-25_own_roofline_review.md) says what was wrong and why.
`docs/npu_hbf_design.md`, `ontology/` and the roofline picture still show the old values for a whole step. A new model of a whole step, in which the steps of a layer wait for each other, is being finished and will replace them.

| What | MiniMax M4 | DeepSeek-V4.1-Flash | How it was obtained |
|---|---|---|---|
| Expert weights read in every step | 1.53 TB | 0.29 TB | Calculated from the published shapes, page padding included |
| Reading one HBF stack. Conditions: NAND read time (tR) 2 µs, 94 planes or more per channel, circuits at 1 GHz, a cooled stack | 3.07 TB/s | 3.07 TB/s | RTL simulation, one channel × 16. The NPU side is the circuit; flash and link are a behavioral model (`tb/hbf_ch_model.sv`) |
| The same while attention holds up every layer for this share of its read time | 23.5 %: 3.07 TB/s through HBM, 2.5 without HBM | 18 %: 3.07 TB/s through HBM, 2.6 without HBM | Model of one channel (`model/attention_gap.py`). RTL runs of four short layers gave 3.07 through HBM, 2.64 and 2.73 without. They are faster without HBM because nothing holds up their first layer. The values through HBM need 205 GB/s of HBM per channel. The base configuration has 173 GB/s left with M4 while attention runs: 3.00 TB/s |
| The same with half of the experts pinned in HBM | – | 33 %: 3.8 TB/s per stack, half of it from HBF | As above. RTL runs of eight short layers gave 4.0. This is shown for short runs of one channel only, not for a whole step |
| **A whole step**, 128 requests, context of 294K tokens | **2.81 to 2.87 TB/s, 30.6 to 31.3 tok/s per user, 3,920 to 4,010 tok/s per package** | **2.06 to 2.25 TB/s, 100 to 109 tok/s per user, 12,800 to 14,000 tok/s per package** | Calculated, with the pauses for attention from the newest plan of the compute die (64 attention tiles per die). The rewrites that frequent reading makes necessary must fit into the pause between two steps. No simulation of a whole step stands beside it, and prompts are not modeled |

The package is two compute dies, 8 HBM4 and 4 HBF stacks. The FP4 units reach 4.2 PFLOPS. In today's plan of the compute dies, 128 attention tiles have a place: 1.8 PFLOPS of FP8 in use, 2.1 at the peak. All rates are for a clock of 1 GHz. `model/explore.py` compared the package with others: 5,200 designs were calculated. At most 1,768 of them fit once the area of the compute dies counts; `results/explore.json` does not count it yet and says 2,992.

The key/value cache of M4 lies in HBF next to the weights, 5.12 GB per request at 294K tokens. With 128 requests, weights and cache fill the four stacks to 99 % of the 512 GiB that the specification gives a stack. The one plane whose size is published (1.43 mm², 256 MiB) is not enough for that: 114 fit on a die and hold 457 GiB per stack, room for 85 requests and 2,707 tok/s per package. The much smaller cache of V4.1-Flash stays in HBM.

At a tR of 3 µs, a stack gives 2.80 TB/s with 128 planes per channel if the experts are stored in the order in which they are read (RTL), and 2.49 TB/s with the 114 planes that fit (calculated).

**What misses its target:**

- **Heat.** For hours at a time, heat sets the speed and not the circuit. With the published heat model and 8 pJ/bit, a stack must stay below 0.94 TB/s to keep within 85 °C. This value assumes cooling water of about 22 °C and a base die of 5.6 W. Both are too kind, and a new calculation is under way. At 0.94 TB/s, a whole step of M4 gives about a third of the value above: 10.2 tok/s per user and 1,300 per package. V4.1-Flash suffers less if most of its experts stay in spare HBM.
- **Clock.** After layout in 7 nm, the blocks reach 0.99 to 1.23 GHz in the typical corner, but only 0.67 to 0.81 GHz in the slow corner. A sign-off with reserves takes away another 7 to 9 %. The base die runs on the clock of the UCIe PHY, so a slow one falls back to the next speed grade, 16 GT/s: 1.54 TB/s per stack, 16 to 18 tok/s per user with M4 and 71 to 80 with V4.1-Flash.
- **Planes.** The circuits of the base die know only powers of two. 128 planes of the published size do not fit on a flash die, and 64 give 2.10 TB/s. An address map for 96 to 114 planes is still missing. The vertical connections would also need 72 mm² at 1 Gb/s per line; with a serializer for 4 Gb/s, which is not designed, they fit.
- **Lifetime.** A block must be written again after about 1 million reads. When every step reads everything, these rewrites use up the flash in about 1.6 years with M4 and 2.2 with V4.1-Flash if a block has 256 pages. The base die is built for 1,024 pages per block and starts with a limit of 500,000 reads: 0.2 and 0.3 years. The target is 5 years.
- **Package size.** The interposer takes 4,956 mm². The largest size announced for production is 4,719 mm² (5.5 reticles).

All targets and how far they are met are in `ontology/`.

**What the numbers rest on:**

- The base configuration assumes 128 planes per channel and a tR of 2 µs, as the SK hynix America paper does. 3 µs, the read time in the HyPAIC paper (SK hynix is a co-author), is the cautious case. No vendor has published either value for flash made for HBF.
- Both models run with random values of the same size and shape. The weights of M4 have not been published, and those of V4.1-Flash were not downloaded.
- If more than 32 tokens crowd onto one expert, its weights stay in HBM and are used for several lots of tokens. Even when one expert in eight had four lots, the stack was still read at 3.07 TB/s (RTL, M4).
- The FP4 tiles take the inputs of the experts in FP4, too. DeepSeek's engine keeps the inputs in FP8, and vLLM's Ascend implementation keeps them in FP4. No published figure was found for the difference in accuracy between the two on V4.1-Flash.
- **Experts of other models.** The path that reads expert weights and multiplies with them is not tied to one model. The experts of eight open models (gpt-oss-120b, DeepSeek-V4-Flash, V4.1-Flash and V4-Pro, Qwen3.5-397B, GLM-5.3, Kimi-K2.7-Code, Kimi-K3) and of MiniMax M4, whose weights are not published, ran through the same circuit at their real size, with only the settings changed. Every result was exactly right (RTL, random values, `results/open_models.json`). In these runs of four layers with a gap of 23.5 %, the experts were read at 3.07 TB/s through HBM and at 2.63 to 2.65 TB/s without it; if every layer has the gap, it is about 2.5. The test covers only this path. Attention, routing and the function between the two products of an expert are not part of it.
  - The experts must lie in flash back to back, without gaps, and in the order in which they are read: the first two parts of the next expert come before the third part of this one. At a tR of 3 µs this order gives 2.80 TB/s. Expert behind expert, it is 2.69 with M4 and 2.62 with V4.1-Flash, and 2.60 if every expert starts at the same plane (RTL, `results/m4_ROWS2_HA_W17_MEM_LG21_3us_*.json`, `results/m4_ROWS2_HA_W17_base3.json`).
  - The expert engine in `wip/`, which sorts the tokens to their experts, is narrower: it has fields for 8 choices per token and 512 experts per layer. Qwen3.5 (10 choices) and Kimi-K3 (16 choices, 896 experts) do not fit it as it is.
  - The experts of gpt-oss-120b (2,880 × 2,880) are not multiples of 512 and 256, so they were padded with zeros. 12 % of what is read is padding.
- **All the rest of other models.** Attention, index, router and the function inside an expert exist as circuits only in the form that M4 needs. Of 35 public models that were examined, these units cover only M4 completely. For 19 others, V4.1-Flash among them, they cover the experts but not the rest. 3 need wider fields in the expert engine. The remaining 12 need other functions inside their experts, or have no experts.
  - The whole step of V4.1-Flash is therefore calculated as if the FP8 units could do its attention as well as they do that of M4.
  - A plan for on-die network, control processors and more general attention tiles is written. An independent check found mistakes in it, and it has been repaired since. All 35 models run in it as tables. None of it is built.

## HBF base die

The logic die under the flash dies is being built in RTL after the OCP specification: read path, write path, error correction, block management, registers, start-up, 16 channels.
[docs/hbf_base_die.md](docs/hbf_base_die.md) explains it, [docs/hbf_spec_coverage.md](docs/hbf_spec_coverage.md) goes through the specification point by point. The RTL is written,
except for test port and self test, which are not started, and the UCIe PHY, which is put aside for now. The tests of a whole channel are being repeated on the final files, and the layout is under way: the first blocks meet all criteria, and a whole channel has been placed for the first time.

![Block diagram of the base die](docs/img/hbf_base_die.png)

## Folders

| Folder | Content |
|---|---|
| `ontology/` | Objects and links that lead from sources to decisions, requirements, components, verification and metrics. Open `index.html` in a browser for a visual version |
| `REVIEW.md`, `reviews/` | Guide for reviewers; reviews |
| `rtl/` | NPU: flash reader, ring in HBM, FP4 and INT tiles; `attn/` FP8 matrix and attention tile, `vec/` SwiGLU, norm, block choice, routing, `hbm/` HBM4 controller |
| `rtl/hbf/`, `rtl/hbf_ecc/` | HBF base die |
| `rtl/link/`, `rtl/ucie/` | AXI over UCIe and the die-to-die adapter; the files of the PHY are unfinished |
| `wip/` | Expert engine and grouped FP4 tile, not merged yet |
| `tb/` | Models of flash, HBM4 and link, cocotb tests per block, planted faults (`mutate.py`), `quick.py` = one short run of every block |
| `model/` | Performance model of the package for both models (`package_model.py`), read speed when every layer waits for attention (`attention_gap.py`), search over configurations (`explore.py`), size and upper limit of other public models (`open_models.py`) |
| `flow/` | OpenROAD place and route, sign-off, DRC, pictures of the GDS |
| `gds/` | Results of place and route (7 nm, 3 nm, 2 nm). KLayout opens the `.gds.gz` files directly |
| `results/` | Values from tests and from place and route, figures |
| `docs/` | Design of NPU and package (`npu_hbf_design.md`), plan for speed grade 3 and the UCIe link (`hbf_sg3_plan.md`), base die, coverage of the specification, state of every block; `parts/` templates of the first two; `design/` tasks given to the designers, `notes/` what they report |
| `tools/` | Fill the first two documents with the values in `results/` |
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
