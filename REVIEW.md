# Review guide

For anybody who reviews this design, human or agent. You need this repository, the public specification and the tools named in section 3.
State of 26 December 2026, 12:40 UTC. [HANDOVER.md](HANDOVER.md) says what is not finished: layouts, some repeats of tests, most planted faults, and two known faults in circuits (its section 6). The circuits have not changed since commit 50a63f3; other agents go on with the layouts, so name the commit that you review.

## 1. What this is

Large MoE models read almost all of their weights in every step. This design keeps the weights in High Bandwidth Flash (HBF) and reads them at the full speed of the
specification, 3.07 TB/s per stack, without a copy in expensive HBM.

- **NPU**: reads flash pages, buffers them in a ring in HBM while attention needs the compute units, multiplies in FP4, runs attention in FP8.
- **HBF base die**: the logic die under 16 flash dies. 16 channels of 192 GB/s, error correction, block management, registers, start-up. Follows OCP HBF v0.7.0.
- **UCIe** is the only connection between the two: 16 modules per stack, AXI carried over UCIe.
- **Real circuits (RTL)**: the NPU from the flash reader to the function units, the HBF base die, and the link down to the adapter. Control processors and on-die network have no RTL yet; a plan is written
  and was checked and repaired. **Models only**: HBM4, the flash cells, the UCIe PHY.
- In the runs that gave the speeds of the NPU, the NPU side is the circuit. The whole flash side, link included, is one behavioral model (`tb/hbf_ch_model.sv`). The read path of the base die has a run of its own
  with the NPU's flash readers: 192.0 GB/s per channel as well (`results/hbf_read_bandwidth.json`).

The whole design with its targets and what it misses: `docs/npu_hbf_design.md`. The link between the dies: `docs/hbf_sg3_plan.md`, section 5.

Two reference models: MiniMax M4 and DeepSeek-V4.1-Flash. Pictures: `docs/img/hbf_base_die.png` (blocks), `docs/img/hbf_channel_floorplan.svg` (one channel of the base die), `docs/img/npu_die_floorplan.svg` (compute die), `docs/img/dataflow.png`.

## 2. The blocks

**[docs/block_status.md](docs/block_status.md) shows the state of every block**, from the package down to the hard macros: RTL, tests, planted faults found, layout, and what is open
([docs/block_status.html](docs/block_status.html) is the same as a page). [docs/floorplan_status.md](docs/floorplan_status.md) compares the floor plans of both dies with the layouts, and `python3 tools/floorplan_check.py` repeats the comparison in seconds. The table below says where to look.

| Block | Files | Stored results, and what to know |
|---|---|---|
| **HBF base die** |  |  |
| Read path | `rtl/hbf/hbf_rd_*.sv` | `results/hbf_read_*.json`: 192.0 GB/s at a tR of 2 µs. 19 of 60 planted faults have been tried, all 19 were found |
| Error correction | `rtl/hbf_ecc/` | `results/ecc_*.json`: BCH, 6 wrong cells in 576. One planted fault is not noticed; it only costs power |
| Write path | `hbf_wr_*.sv`, `hbf_scr.sv` | `results/hbf_wr_tests.json`, `hbf_wr_bugs.json`: all 55 planted faults found, 3.48 GB/s of writes per channel of the 3.50 that the program time allows |
| Block management, command bus | `hbf_blk*.sv`, `hbf_cmd.sv` | `results/hbf_blk_*.json`; the tests file also keeps older failures |
| Commands, registers, log | `hbf_route*.sv`, `hbf_csr*.sv`, `hbf_log.sv` | `results/hbf_csr_*.json`; the tests file also keeps older failures |
| Start-up, saved tables, heat control | `hbf_boot*.sv`, `hbf_therm.sv` | `results/hbf_boot_*.json` |
| One channel | `hbf_channel.sv`, `hbf_pins.sv` | All real parts together: 35 of 35 tests on the final files (small size, one seed each), also with failing blocks, power cuts and flash dies that do not answer (`results/hbf_top_tests.json`). 192.0 GB/s with 128 planes. Only 2 of 62 planted faults have been tried on these files, both were found |
| Die level | `hbf_base_die*.sv`, `hbf_aon.sv`, `hbf_rst.sv`, `hbf_sbreg*.sv`, `hbf_sync*.sv` | `results/hbf_die_tests.json`. All 16 channels read at the same time, through the real adapters and the base die's real end of the link: 3,509 GB/s on today's files (`results/hbf_die_stack.json`). In this run the channels behind the link are stand-ins, at the compute side stands a generator of traffic with the open link core (with the compute die's own link end the numbers are the same), and the PHY is a model. The complete base die with all 16 real channels passed once at small sizes on 26 December: right data, not speed. Which tests had the real circuits of both dies: [chip_level](docs/handover/chip_level.md) |
| **Between the dies** |  |  |
| AXI over UCIe | `rtl/link/`, open core in `third_party/` | `results/link_*.json`: 219.4 GB/s of read data per module. For the layout, the data path was written anew with memories instead of flip-flops; only the start of the link still uses parts of the open core |
| From the flash cells to the readers of the compute die, one channel | `tb/npu/` (`python tb/npu/run.py cells`, `long`, `faults`) | `results/flash_end_tests.json`, `flash_end_bugs.json`: 4.2 million words through the circuits of both dies, none wrong, 219.4 GB/s; 12 of 12 planted faults found. Models: wires, PHY, flash cells. The other tests with both dies: [chip_level.md](docs/handover/chip_level.md) |
| Die-to-die adapter: CRC, retry | `rtl/ucie/ucie_adapter*.sv` | `results/ucie_adapter_*.json` |
| PHY logic | `rtl/ucie/ucie_logphy*.sv`, `ucie_sideband_*.sv`, `ucie_phy_pkg.sv` | Unfinished, put aside: **please skip** |
| **NPU** |  |  |
| Flash reader | `rtl/hbf_rd_lane.sv` | Asks again for pages that the base die cannot give yet. The outside review found that a dead flash was given up page by page; repaired on 25 December |
| Ring in HBM | `rtl/weight_stage.sv` | The outside review found that the last word of a group could be read before it was written; repaired on 25 December. It now tracks 128 parts instead of 64: with 64, a layer of real size fell to 176 GB/s when attention held it up for 45 % of its read time. The test `table_full` fills that table and passes |
| FP4 tile, expert path | `mac_tile_fp4.sv`, `pe_row_fp4.sv`, `m4_slice.sv` | Experts of eight open models and of MiniMax M4 at real size, every result exact (`results/open_models.json`) |
| FP8 matrix and attention tile | `rtl/attn/` | Bit for bit equal to an exact reference (`results/attn_*.json`) |
| SwiGLU, norm, block choice, expert routing | `rtl/vec/` | `results/vec_*.json` |
| HBM4 controller | `rtl/hbm/`, device model in `tb/hbm/` | Every command of the long runs was checked by a second rule checker (`tb/hbm/trace_check.py`) |
| Expert engine, 4 channels | `rtl/engine/` | 191.3 (V4.1-Flash) and 191.5 (M4) of 192 GB/s per channel, with stand-ins for FP4 tiles, SwiGLU and HBM that keep the timing but do no arithmetic (`results/engine_speed.json`). With the real tiles it ran with 2 channels of 4 rows |
| INT tile | `rtl/mac_tile.sv`, `pe_row.sv`, `npu_hbf_slice.sv` | First version, kept for comparison |
| Control processors, on-die network | `docs/design/soc.md`, `docs/notes/notes_soc_*.md`, `studies/` | No RTL on the main branch yet; unfinished files stand on the branch `work/cpu-mesh-dma`. An independent check found mistakes in the first plan; `docs/design/soc.md` is the repaired one |
| **Several blocks together** |  |  |
| Both dies, 2 of 16 channels, small sizes | `tb/two_die/` | `results/two_die_*.json`: cold start, writing, three layers of experts; 21 of 22 planted faults. The stored tests hold one seed each of two scenes, the others ran with earlier files of the bench ([chip_level](docs/handover/chip_level.md), section 1a). Not checked by a second engineer yet |
| One channel of both dies at the size of the product, with the shapes of the real models | `tb/perf/` | `results/perf_channel.json` (measured), `results/perf_compare.json` (beside the calculated values), [notes](docs/notes/notes_perf.md). Two of the long runs were cut by a restart of the machine and judged from their files; the notes say which. A second engineer has repeated the full layer of V4.1-Flash to the cycle and corrected what the numbers mean ([step_model.md](docs/step_model.md#how-far-it-is-tested)); the rest is being checked |

**Second engineer.** For every block somebody else is to write a reference and a bench of their own. So far that has begun for error correction: an encoder and a decoder in C++, no wrong answer so far (`results/ecc_ind*.json`).

`tb/quick.py` makes one short run per block and writes the results, with the commit they were made on, to `results/quick.json`. That file is not in the repository. 74 stored results that the documents use come from files older than today's (`python rules/rerun.py --list` names them).

## 3. Run it

Needed: Linux, g++ 13 or newer with C++20 coroutines, make, perl (starts the simulator), cc (compiles `model/channel.c`), Python 3.11 or newer. Tested with g++ 13.3 and Python 3.13.
For the text of the specification: `pdftotext` (section 4).

```bash
python3 -m venv venv && . venv/bin/activate && pip install verilator==5.54.0 cocotb==2.1.0 numpy
export PATH="$(python -c 'import os, verilator; print(os.path.dirname(verilator.__file__))')/bin:$PATH"      # the package does not do that
python tb/quick.py --list          # one short command per block
JOBS=4 python tb/quick.py          # run them all, four at a time; result in results/quick.json
python tb/quick.py hbf_csr         # only the blocks whose name starts like that
```

- Every block has its own `tb/<block>/run.py`; the text at its top explains all commands. `SEED=1-20` runs twenty seeds, `CASE=<pattern>` picks tests.
- `tb/<block>/mutate.py` plants the faults, one at a time, and looks whether the tests notice them. It takes long, since every fault is a build of its own.
- Most of the time goes into the builds. On a busy machine, the short run of `npu_reader` took 21 minutes. The first build of `link` takes ten minutes or more, because the open core becomes 50 MB of C++;
  so do the full tests of `ucie_adapter` and `hbf_die` that include the link.
- `python tb/hbf/run.py stale` lists the stored results that were made from older files than those of today. `tb/hbf_csr/run.py` and `tb/hbf_client/run.py` have the same command.
- `python model/package_model.py --check` compares the performance model of one channel with its RTL runs; `python model/explore.py` searches the configurations.
- Synthesis and layout need Docker and the image `openroad/orfs`; see the text at the top of `flow/run_orfs.sh`.

## 4. The specification

OCP HBF Architecture Specification v0.7.0, [free PDF](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf) (sha256
`307531eb8053f00cbeccbc907ddff0a9c4fe6f9d0066a077ce33b0ac99312da3`). It is not in this repository. Comments such as "l. 2269" mean lines of its text:

```bash
pdftotext -layout ocp-hbf.pdf spec.txt     # 5,439 lines
```

`docs/hbf_spec_coverage.md` lists 50 requirements of the specification with the module that should meet them.

## 5. Reading order for the base die

1. `docs/hbf_base_die.md`: what happens to a read, a write, a rewrite, a failing block, a loss of power. Ten minutes.
2. `docs/design/hbf_die.md`: the plan with all interfaces, then `docs/design/hbf_die_errata.md`: the corrections of a reviewer of the plan, as numbered points, and the dated decisions above them.
   **The corrections win over the plan, and of two that contradict each other the newest one wins.**
3. `docs/notes/notes_hbf*.md`: what each designer did differently.
4. `rtl/hbf/hbf_pkg.sv`, `hbf_mgt_pkg.sv` (codes and table entries), `hbf_channel.sv` (how the parts are connected), then the part you want to look at. Every file starts with its contract.

`docs/design/` and `docs/notes/` are working papers of the designers. They may name files and folders (`$S/...`) that are not here.

## 6. Where a review helps most

Ordered by the damage that a mistake would do.

1. **Corrections that never arrived.** Take `hbf_die_errata.md`, that is the numbered points and the dated decisions above them (the newest one wins), one by one and look whether the RTL does what they ask.
2. **Wrong data with a good status.** The table of blocks changes while reads are on their way: `hbf_blk*` (switch), `hbf_rd_*` (buffers, `inv_*`, `pw_hit`), `hbf_wr_*`. Can a read
   ever get old data after its write was answered, or data of another block?
3. **Loss of power.** `hbf_boot*`: is there any moment at which a cut leaves saved tables that look valid but are not? Are bad blocks ever forgotten?
4. **Dead-lock between parts.** `wr_busy`, `rd_lat`, `lp_*`, `ib_*`, `flush`/`flushing`, `quiet`: who waits for whom, also during reset, severe heat and a lost link?
5. **Order of answers.** `hbf_route_ord.sv`, `hbf_route_join.sv`: answers with the same AXI ID stay in order across flash and administration commands.
6. **Clock crossings and resets.** `hbf_sync*.sv`, `hbf_aon.sv`, `hbf_rst.sv`, `hbf_base_die_ch.sv`. No commercial tool for clock crossings was run on them.
7. **Our reading of the specification.** Status codes (tables 12 and 13), power-up order (l. 3465 to 3648), registers (tables 15 and 16). `docs/notes/notes_hbf_csr.md` lists choices.
   The header, the flit numbers and the CRC of the UCIe adapter were written from memory: check everything marked `[mem]` in `rtl/ucie/ucie_adapter_pkg.sv` if you have the UCIe specification.
8. **Two ends that wait for each other.** On 25 December a run with 16 channels showed that a link could stay dead for ever, about one start in 120: each end waited for the other one, and no register said so
   (`rtl/link/hbf_link_rx.sv`, signal `pending`). It is repaired. Is there any other place where one side waits for the other without a time limit or an error bit?
9. **The numbers.** Start with our own review, [reviews/2026-12-25_own_roofline_review.md](reviews/2026-12-25_own_roofline_review.md): it lists what was too high and what replaced it. `docs/heat.md` and `model/heat.py` hold the assumptions about heat, `docs/bus_widths.md` and `model/bus_widths.py` compare the width of every bus with what the models ask for, `docs/step_model.md` and `model/whole_step.py`
   those about a whole step. Nothing is measured or simulated beside either of them. `model/heat_3d.py` is a third calculation of the heat; an independent one of the whole step would help. `docs/notes/notes_soc_models.md` is about other models.

## 7. Known, no need to report

- 128 planes per channel and a read time of 2 µs are assumptions from published papers. No vendor has published them. At 3 µs a stack gives 2.80 TB/s if the parts of the experts are stored in the order in which they are read, and 2.79 with the read path of the base die.
- **Planes.** 128 planes of the only published size (1.43 mm², 256 MiB) do not fit on a flash die; 114 do. They give 3.07 TB/s at 2 µs and 2.49 at 3 µs, but hold only 457 of the 512 GiB per stack. The address map knows only powers of two, and 64 planes give 2.10 TB/s.
- **Heat.** For hours, a stack of 16 dies can be read at about 0.6 TB/s (0.47 to 0.79) if its hottest place is to stay at 85 °C, one of 8 dies at about 1.2. This is calculated, nothing is measured ([docs/heat.md](docs/heat.md)). A second program of our own gives less with its own inputs: 0.31 (0.07 to 0.50) with 16 dies. At 3.07 TB/s, 85 °C are reached after 29 ms. Older texts that still say 0.94 TB/s are wrong.
- **Clock.** All rates are for 1 GHz. After layout in 7 nm, every finished block reaches at least 1.002 GHz in the typical corner, but most of them only 0.67 to 0.87 GHz in the slow one. A whole channel is slower: 795 MHz in the typical corner and 538 MHz in the slow one, estimated with the real pins of all nine blocks. Two connections between blocks set this limit. Each of them needs a register stage; until then, a channel runs at the next lower speed grade even with typical chips. The base die runs on the clock of the UCIe PHY, so a slow one falls back to 16 GT/s: 1.54 TB/s per stack.
- **Lifetime.** The rewrites that read disturb forces use up the flash. With the 1,024 pages per block and the limit of 500,000 reads of today's base die, it lasts 1.4 years with M4 at the speed that heat allows for hours, and 0.4 years on eight stacks of 8 dies. With 256 pages and 1 million reads it is 11 and 3 years. The target is 5 years. These years count with 100,000 writes per block; the register MAXPEC promises 50,000, which halves them.
- **Error rate of the flash.** The error correction bears 7.5 × 10⁻⁵ wrong cells in any page (`model/ecc_limit.py`). The usual 1-bit mode of today's chips has more, so the flash must be written with a wide gap between its two states. Nobody has shown that at a program time of 75 µs.
- **Package size.** The interposer takes 4,956 mm² (5.8 reticles). 5.5 reticles are in volume production; 9.5 are announced for 2027.
- A run in which attention holds up only some of its layers is faster than a step in which it holds up all of them. The rates of such short runs always stand with their number of layers; `model/attention_gap.py` gives the rate for all layers.
- **A whole step** is calculated (`model/whole_step.py`): 29.8 tok/s per user with M4 and 97.8 with V4.1-Flash if heat were no limit, 6.5 and 29.1 for hours, 90.8 with V4.1-Flash if most of its experts stay in HBM. A simulation of whole steps, page by page, checked by a second engineer on 26 December, gives 29.1 and 87.6 instead of 29.8 and 97.8, for hours 6.4 and 28.3, and with experts in HBM 73.8 to 76.3 instead of 90.8 ([README](README.md#results-so-far)). `model/package_model.py` lets all work of a layer overlap; its 31.2 and 128.4 are upper limits. `model/explore.py` compares packages with that faster model. Three conditions stand behind the values: rewrites of worn blocks are placed into the pauses between reads (nothing does that yet; without it 6.7 and 26.2 instead of 29.8 and 97.8), every attention tile has eight result ports (the circuit has two; V4.1-Flash then gets 86.5), and no page is read a second time (1 page in 1,000 with a moved read voltage costs a channel 15 %).
- **Expert formula checked against `model/channel.c`.** After adding the expected wait for late second parts of experts, the closed-form formula in `model/step/step.py` stays within 1.2 % of `model/channel.c` across all tested packages, including 6 flash stacks of 16 dies with 6 HBM4 and 8 flash stacks of 16 dies with 4 HBM4 at full flash speed (down from up to 6.9 % too fast).
- The first pass over a long prompt is not modeled. New requests of 650 tokens and the writes of the key/value cache are part of `model/whole_step.py`.
- Attention, index, router and the function inside an expert exist as circuits only in the form that M4 needs. The whole step of V4.1-Flash is calculated as if the FP8 units could do its attention as well. The plan for
  on-die network, control processors and more general attention tiles would close this gap; none of it is built.
- **Order of reads and writes** (5.4.3): once the write path has taken a write, a read behind it never gets the old data. The other direction is not kept: a read that still waits for a page buffer can get the data of a write that came after it. The host has to wait for its reads before it writes a block anew.
- **Batch reads** (5.3.2.2) wait for the timer if both page buffers of their plane are taken. Only if the host sets the timer; it costs time, not data.
- The flash dies need 2,810 signals per channel; at 1 Gb/s per line their area is several times what was published. A serializer is not designed.
- The link implements the Basic Profile of AXI over UCIe, not the HBF profile: 14-bit IDs and 3-bit answers travel in free bits, there is no path for `irq`.
- Test port (IEEE 1500), self test and repair of vertical connections come in a second round. Scratchpad and security are left out; the specification makes them optional.
- Memories are behavioral. The open 7 nm kit has no two-port RAM; areas use 1.5 times its one-port placeholder.
- All layouts use predictive kits that nobody can manufacture. `hbf_rd_lane` in `gds/` is older than the RTL.
- Model weights are random numbers of the right size and shape. MiniMax M4's weights are not published.
- **One known way to wrong data after a restart.** It needs three faults at once: six of the eight table planes do not answer at a start, no other copy of the tables can be read, and on both remaining planes a last page is reported as programmed but cannot be read. If the planes then answer again and the power is switched, an outdated copy is believed. Reading every new copy back before the channel runs is planned for the second round.

## 8. How to report

One file per review, `reviews/<date>_<name>.md`, by pull request, or one issue per finding. For each finding:

```
### <one sentence: what goes wrong>
Severity:  data loss | wrong answer | dead-lock | against the specification | timing or area | clarity
Where:     rtl/hbf/hbf_blk_eng.sv:210
Scenario:  the exact order of events or inputs, and what comes out
Source:    line or table of the specification, or the contract in the file header that is broken
Shown by:  reading | test (command and seed)
```

A test that fails is worth more than a paragraph. New tests go next to the block's own, in `tb/<block>/`. Please also say what you looked at and found in order.
