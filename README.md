# An NPU that reads its weights from HBF: concept to GDS

**Reviewing this design? Start with [REVIEW.md](REVIEW.md).** It says what is finished, what is still being written, how to run every block and where to look first.

This repository designs an NPU that reads model weights from High Bandwidth Flash (HBF). It covers the concept, the performance model, RTL, verification, and place and route (GDS), all with open-source tools. The reference model is MiniMax M4. DeepSeek-V4.1-Flash is calculated along with it, on the same circuit and in the same package. The weights of the MoE experts are spread over 4 HBF stacks, and every step reads all of them in a fixed order.

## Results so far

| What | MiniMax M4 | DeepSeek-V4.1-Flash | How it was obtained |
|---|---|---|---|
| Expert weights read in every step | 1.53 TB | 0.29 TB | calculated from the published shapes, page padding included |
| Reading one HBF stack, NAND read time (tR) 2 µs | 3.07 TB/s | 3.07 TB/s | RTL simulation, one channel × 16 |
| When attention blocks part of the time | 23.5 %: 2.64 TB/s, through HBM 3.07 TB/s | 18 %: 2.73 TB/s, through HBM 3.07 TB/s | as above |
| When half of the experts are pinned in HBM | – | 4.04 TB/s per stack (HBF 2.02 + HBM 2.02) | as above, 12 experts per layer |
| A whole step, 128 requests, context of 294K tokens | 2.93 TB/s, 31.9 tok/s per user, 4,081 tok/s per package | 2.75 TB/s, 133.2 tok/s per user, 17,052 tok/s per package | performance model with the HBM rates measured on our controller (agrees with the RTL measurements within 1.5 %) |

The package is two compute dies, 8 HBM4 and 4 HBF stacks, 2.5 PFLOPS of FP8 and 4.2 PFLOPS of FP4.

At a tR of 3 µs, the read speed of a stack drops to 2.80 TB/s (RTL). The whole step then reaches 29.4 tok/s per user with M4 and 124.5 with V4.1-Flash. With the published heat model and 8 pJ/bit, a stack can be read at 0.94 TB/s without a break if it must stay within 85 °C.

- The 128 planes per channel and the tR of 2 to 3 µs are assumptions from the SK hynix America paper. The values of real products have not been published.
- Both models run with random values of the same size and shape. The weights of M4 have not been published, and those of V4.1-Flash were not downloaded.
- If more than 32 tokens crowd onto one expert, its weights stay in HBM and are used for several lots of tokens. Even when one expert in eight had four lots, the stack was still read at 3.07 TB/s (RTL, M4).
- The FP4 tiles take the inputs of the experts in FP4, too. DeepSeek's engine keeps the inputs in FP8, and vLLM's Ascend implementation keeps them in FP4. No published figure was found for the difference in accuracy between the two on V4.1-Flash.
- The path that reads expert weights and computes with them is not tied to one model. The experts of 9 public models (gpt-oss-120b, DeepSeek-V4-Flash, V4.1-Flash and V4-Pro, Qwen3.5-397B, GLM-5.3, Kimi-K2.7-Code, Kimi-K3, MiniMax M4) ran through the same circuit at their real size, with only the settings changed. When attention blocks 23.5 % of the time, they reach 2.63 to 2.65 TB/s without HBM and 3.07 TB/s through HBM, and every result was exactly right (RTL, random values, `results/open_models.json`). This test covers only the path of the expert weights. Attention and routing are not part of it.
  - The experts must lie in flash back to back, without gaps. If every expert starts at the same plane, Kimi-K3 drops to 2.98 TB/s.
  - The experts of gpt-oss-120b (2,880 × 2,880) are not multiples of 512 and 256, so they were padded with zeros. 12 % of what is read is padding.
- What misses its target (heat, lifetime under read disturb, package size and others) is recorded as it is in `ontology/`.

## HBF base die

The logic die under the flash dies is being built in RTL after the OCP specification: read path, write path, error correction, block management, registers, start-up, 16 channels.
[docs/hbf_base_die.md](docs/hbf_base_die.md) explains it, [docs/hbf_spec_coverage.md](docs/hbf_spec_coverage.md) goes through the specification point by point. The write path is not finished; the UCIe PHY is
left out for now.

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
| `tb/` | Models of flash, HBM4 and link, cocotb tests per block, planted bugs (`mutate.py`), `quick.py` = one short run of every block |
| `model/` | Performance model of the package for both models (`package_model.py`), search over configurations (`explore.py`), size and upper limit of other public models (`open_models.py`) |
| `flow/` | OpenROAD place and route, sign-off, DRC, pictures of the GDS |
| `gds/` | Results of place and route (7 nm, 3 nm, 2 nm). KLayout opens the `.gds.gz` files directly |
| `results/` | Values from tests and from place and route, figures |
| `docs/` | Base die, coverage of the specification; `design/` tasks given to the designers, `notes/` what they report |
| `studies/`, `third_party/` | Studies for control processors, network and other models; code of others |
| `NPU_HBF_공동설계.md`, `HBF_SG3_구현계획.md` | First design documents, in Korean. They assumed DeepSeek-V3 and 64 banks per channel; English versions follow |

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
python model/package_model.py --check && python model/explore.py           # compares the model with the RTL, then searches the configurations
python ontology/build.py && python ontology/page.py                        # fills in the metrics again and builds the page
python ontology/coverage.py                                                # specification of the base die: requirement, module, test
```

Place and route runs in the Docker image `openroad/orfs` (`flow/run_orfs.sh`). The text of the specification is available from [OCP](https://www.opencompute.org/) (it is not in this repository).

All three processes (ASAP7, GT3, GT2N) are **predictive PDKs for research that cannot be manufactured**. The standard cells in the `gds/` layouts belong to these PDKs and are under the BSD-3 license (`gds/LICENSE.*`).
