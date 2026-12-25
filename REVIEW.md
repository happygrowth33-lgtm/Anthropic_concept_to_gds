# Review guide

For anybody who reviews this design, human or agent. You need this repository, the public specification and the tools named in section 3.
State of 25 December 2026, 09:30 UTC. **Parts of the HBF base die are still under way.** [docs/block_status.md](docs/block_status.md) says which, so that you do not lose time on them.

## 1. What this is

Large MoE models read almost all of their weights in every step. This design keeps the weights in High Bandwidth Flash (HBF) and reads them at the full speed of the
specification, 3.07 TB/s per stack, without a copy in expensive HBM.

- **NPU**: reads flash pages, buffers them in a ring in HBM while attention needs the compute units, multiplies in FP4, runs attention in FP8.
- **HBF base die**: the logic die under 16 flash dies. 16 channels of 192 GB/s, error correction, block management, registers, start-up. Follows OCP HBF v0.7.0.
- **UCIe** is the only connection between the two: 16 modules per stack, AXI carried over UCIe.
- **Real circuits (RTL)**: the NPU from the flash reader to the function units, the HBF base die, and the link down to the adapter. Control processors and on-die network have no RTL yet: a study is
  finished, and a plan is written and being checked. **Models only**: HBM4, the flash cells, the UCIe PHY.
- In the runs that gave the speeds of the NPU, the NPU side is the circuit. The whole flash side, link included, is one behavioral model (`tb/hbf_ch_model.sv`). The read path of the base die has a run of its own
  with the NPU's flash readers: 192.0 GB/s per channel as well (`results/hbf_read_bandwidth.json`).

The whole design with its targets and what it misses: `docs/npu_hbf_design.md`. The link between the dies: `docs/hbf_sg3_plan.md`, section 5.

Two reference models: MiniMax M4 and DeepSeek-V4.1-Flash. Pictures: `docs/img/hbf_base_die.png` (blocks), `docs/img/hbf_base_die_floorplan.png`, `docs/img/dataflow.png`.

## 2. The blocks

**[docs/block_status.md](docs/block_status.md) shows the state of every block**, from the package down to the hard macros: RTL, tests, planted faults found, layout, and what is open
([docs/block_status.html](docs/block_status.html) is the same as a page). The table below says where to look.

| Block | Files | Stored results, and what to know |
|---|---|---|
| **HBF base die** |  |  |
| Read path | `rtl/hbf/hbf_rd_*.sv` | `results/hbf_read_*.json`: 192.0 GB/s at a tR of 2 µs. The planted faults were run before the write path was connected |
| Error correction | `rtl/hbf_ecc/` | `results/ecc_*.json`: BCH, 6 wrong cells in 576. One planted fault is not noticed; it only costs power |
| Write path | `hbf_wr_*.sv`, `hbf_scr.sv` | `results/hbf_wr_tests.json`, `hbf_wr_bugs.json`: 48 of 49 planted faults found; the missed one only costs speed |
| Block management, command bus | `hbf_blk*.sv`, `hbf_cmd.sv` | `results/hbf_blk_*.json`; the tests file also keeps older failures |
| Commands, registers, log | `hbf_route*.sv`, `hbf_csr*.sv`, `hbf_log.sv` | `results/hbf_csr_*.json`; the tests file also keeps older failures |
| Start-up, saved tables, heat control | `hbf_boot*.sv`, `hbf_therm.sv` | `results/hbf_boot_*.json` |
| One channel | `hbf_channel.sv`, `hbf_pins.sv` | It runs with all its real parts now and reads 192.0 GB/s with 128 planes. The stored runs in `results/hbf_top_tests.json` are older and used a stand-in for the write path; the new ones follow |
| Die level | `hbf_base_die*.sv`, `hbf_aon.sv`, `hbf_rst.sv`, `hbf_sbreg*.sv`, `hbf_sync*.sv` | `results/hbf_die_tests.json`. Tested with 3 channels that are stand-ins; 16 channels together come next |
| **Between the dies** |  |  |
| AXI over UCIe | `rtl/link/`, open core in `third_party/` | `results/link_*.json`: 219.4 GB/s of read data per module. For the layout its buffers are being moved from flip-flops into memories |
| Die-to-die adapter: CRC, retry | `rtl/ucie/ucie_adapter*.sv` | `results/ucie_adapter_*.json` |
| PHY logic | `rtl/ucie/ucie_logphy*.sv`, `ucie_sideband_*.sv`, `ucie_phy_pkg.sv` | Unfinished, put aside: **please skip** |
| **NPU** |  |  |
| Flash reader | `rtl/hbf_rd_lane.sv` | Asks again for pages that the base die cannot give yet. The outside review found that a dead flash was given up page by page; repaired on 25 December |
| Ring in HBM | `rtl/weight_stage.sv` | The outside review found that the last word of a group could be read before it was written; repaired on 25 December. **Known gap:** a slot number can be used again too early (test `table_full` fails). The version in the expert engine is safe against that |
| FP4 tile, expert path | `mac_tile_fp4.sv`, `pe_row_fp4.sv`, `m4_slice.sv` | Experts of eight open models and of MiniMax M4 at real size, every result exact (`results/open_models.json`) |
| FP8 matrix and attention tile | `rtl/attn/` | Bit for bit equal to an exact reference (`results/attn_*.json`) |
| SwiGLU, norm, block choice, expert routing | `rtl/vec/` | `results/vec_*.json` |
| HBM4 controller | `rtl/hbm/`, device model in `tb/hbm/` | Every command of the long runs was checked by a second rule checker (`tb/hbm/trace_check.py`) |
| Expert engine, 4 channels | `wip/expert_engine/` | Has versions of its own of three files. 190.9 to 192.2 of 192 GB/s per channel, with stand-ins for FP4 tiles, SwiGLU and HBM that keep the timing but do no arithmetic (`wip/expert_engine/results/engine_speed.json`) |
| INT tile | `rtl/mac_tile.sv`, `pe_row.sv`, `npu_hbf_slice.sv` | First version, kept for comparison |
| Control processors, on-die network | `docs/design/soc.md`, `docs/notes/notes_soc_*.md`, `studies/` | No RTL yet. Study finished; the plan that follows from it also covers other models and is being checked |

**Second engineer.** For every block somebody else is to write a reference and a bench of their own. So far that has begun for error correction: an encoder and a decoder in C++, no wrong answer so far (`results/ecc_ind*.json`).

`tb/quick.py` makes one short run per block and writes the results, with the commit they were made on, to `results/quick.json`. That file is not in the repository yet.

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
8. **Weak tests of the adapter.** These planted faults were not noticed: any number accepted as an acknowledgement; a repeat that begins before the last flit is in the buffer; an
   acknowledgement taken as sent by a flit that does not carry it; still in step after a retrain; answers before the protocol layer listens.
9. **The numbers.** `model/package_model.py`: assumptions about HBM time, attention, ring and key/value cache. A whole step is calculated, and no simulation stands beside it.
   `docs/notes/notes_soc_models.md` on other models.

## 7. Known, no need to report

- 128 planes per channel and a read time of 2 µs are assumptions from published papers. No vendor has published them. At 3 µs a stack gives 2.80 TB/s with the model of the flash side and 2.79 with the read path of the base die.
- **Heat.** With the published heat model a stack can only be read at 0.94 TB/s for good if it must stay below 85 °C. A whole step then reaches about a third of its speed: 10.2 instead of 31.4 tok/s per user with M4,
  45.2 instead of 133.8 with V4.1-Flash.
- **Clock.** All rates are for 1 GHz. After layout in 7 nm, the blocks reach 1.1 to 1.2 GHz in the typical corner and 0.73 to 0.82 GHz in the slow one (FP4 row 812 MHz, FP8 row 739 MHz, first blocks of the base die 736 to 794 MHz).
  With every circuit at 739 MHz, a whole step would give 26.9 tok/s per user with M4 and 112.3 with V4.1-Flash.
- **Lifetime.** The rewrites that read disturb forces use up the flash in about 1.5 years with M4. The target is 5 years.
- **Package size.** The interposer takes 4,956 mm². The largest size announced for production is 4,719 mm² (5.5 reticles).
- A run in which attention holds up only some of its layers is faster than a step in which it holds up all of them. The rates of such short runs always stand with their number of layers; `model/attention_gap.py` gives the rate for all layers.
- Prompts are not modeled, and neither are the writes of the key/value cache to the flash.
- Attention, index, router and the function inside an expert exist as circuits only in the form that M4 needs. The whole step of V4.1-Flash is calculated as if the FP8 units could do its attention as well. The plan for
  on-die network, control processors and more general attention tiles would close this gap; none of it is built.
- The flash dies need 2,810 signals per channel; at 1 Gb/s per line their area is several times what was published. A serializer is not designed.
- The link implements the Basic Profile of AXI over UCIe, not the HBF profile: 14-bit IDs and 3-bit answers travel in free bits, there is no path for `irq`.
- Test port (IEEE 1500), self test and repair of vertical connections come in a second round. Scratchpad and security are left out; the specification makes them optional.
- Memories are behavioral. The open 7 nm kit has no two-port RAM; areas use 1.5 times its one-port placeholder.
- All layouts use predictive kits that nobody can manufacture. `hbf_rd_lane` in `gds/` is older than the RTL.
- Model weights are random numbers of the right size and shape. MiniMax M4's weights are not published.
- `wip/expert_engine` and `wip/fp4_tile` hold newer versions of some files in `rtl/`. They will be merged.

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
