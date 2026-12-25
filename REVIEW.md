# Review guide

For anybody who reviews this design, human or agent. You need this repository, the public specification and three Python packages; nothing else.
State of 25 December 2026. **Part of the HBF base die is still being written.** The table below says which part, so that you do not lose time on it.

## 1. What this is

Large MoE models read almost all of their weights in every step. This design keeps the weights in High Bandwidth Flash (HBF) and reads them at the full speed of the
specification, 3.07 TB/s per stack, without a copy in expensive HBM.

- **NPU**: reads flash pages, buffers them in a ring in HBM while attention needs the compute units, multiplies in FP4, runs attention in FP8.
- **HBF base die**: the logic die under 16 flash dies. 16 channels of 192 GB/s, error correction, block management, registers, start-up. Follows OCP HBF v0.7.0.
- **UCIe** is the only connection between the two: 16 modules per stack, AXI carried over UCIe.
- **Real circuits (RTL)**: everything of NPU and HBF base die. **Models only**: HBM4, the flash cells, the UCIe PHY.

Two reference models: MiniMax M4 and DeepSeek-V4.1-Flash. Pictures: `docs/img/hbf_base_die.png` (blocks), `docs/img/hbf_base_die_floorplan.png`, `docs/img/dataflow.png`.

## 2. State of every block

"Planted bugs": one fault at a time is put into the RTL, and the tests have to notice it. "Second engineer": somebody else wrote a reference and a bench of their own.

| Block | Files | State | Evidence so far | Second engineer |
|---|---|---|---|---|
| **HBF base die** | | | | |
| Read path | `rtl/hbf/hbf_rd_*.sv` | finished, then changed for the write path | 192.0 GB/s at tR 2 µs; 26 tests with up to 100 seeds, 47 of 47 planted bugs (before the change); 28 tests x 3 seeds after it | not yet |
| Error correction | `rtl/hbf_ecc/` | finished | BCH, 6 wrong cells in 576; 21 of 22 planted bugs, the missed one only costs power | in progress: own encoder and decoder in C++, no wrong answer so far (`results/ecc_ind*.json`) |
| Block management | `rtl/hbf/hbf_blk*.sv`, `hbf_cmd.sv` | functions complete, tests going on | random traffic and resets, 50 of 50 runs; command sequencer 80 of 80 | not yet |
| Commands, registers, log | `hbf_route*.sv`, `hbf_csr*.sv`, `hbf_log.sv` | functions complete, tests going on | newest runs of every group pass; older failures stay listed in `results/hbf_csr_tests.json` | not yet |
| Start-up, saved tables, heat | `hbf_boot*.sv`, `hbf_therm.sv` | functions complete, **tests with loss of power fail today** | `results/hbf_boot_tests.json` | not yet |
| **Write path** | `hbf_wr_*.sv`, `hbf_scr.sv` | **being written.** `hbf_wr_core.sv` is a port list with outputs tied to 0; its parts lie next to it | none | - |
| One channel | `hbf_channel.sv`, `hbf_pins.sv` | wired; runs with a stand-in for the write path (`tb/hbf_top/wr_easy.sv`) | a new device starts, takes data and returns them; other tests fail today | - |
| Die level | `hbf_base_die*.sv`, `hbf_aon.sv`, `hbf_rst.sv`, `hbf_sbreg*.sv`, `hbf_sync*.sv` | functions complete, **random tests fail with some seeds today** | `results/hbf_die_tests.json` | - |
| **Between the dies** | | | | |
| AXI over UCIe | `rtl/link/`, open core in `third_party/` | finished | 219.4 GB/s of read data per module; one planted bug not noticed: "ready before the other die" | not yet |
| Die-to-die adapter: CRC, retry | `rtl/ucie/ucie_adapter*.sv` | finished, last tests running | 67 tests; 42 of 47 planted bugs, the five missed ones are in section 6 | not yet |
| PHY logic | `rtl/ucie/ucie_logphy*.sv`, `ucie_sideband_*.sv`, `ucie_phy_pkg.sv` | **put aside unfinished, please skip** | - | - |
| **NPU** | | | | |
| Flash reader | `rtl/hbf_rd_lane.sv` | finished; changed on 25 December: asks again for pages the die refuses for a while, and gives up a flash that never answers as a whole instead of page by page (found by an outside review) | 12 tests with two sets of parameters, 8 more behind the real HBF read path; 8 of 8 planted bugs in the changed part | outside review: this one fault |
| Ring in HBM, FP4 tile, expert path | `rtl/weight_stage.sv`, `m4_slice.sv`, `mac_tile_fp4.sv`, `pe_row_fp4.sv` | finished; the outside review found that the last word of a group could be read from the HBM before it was written, repaired on 25 December | experts of nine open models at real size, every result exact (`results/open_models.json`, before the repair); after it 20 of 20 tests of the small model, the ring alone (`tb/run.py stage`), and the ring on the real HBM4 controller with 8 seeds without a wrong word. **Known gap:** a slot number is free again as soon as the last weights of a part have left for the tile, so results must not be named by it alone; test `table_full` shows this and is marked as expected to fail | outside review: one fault repaired, one gap written down |
| FP8 matrix and attention tile | `rtl/attn/` | finished | bit for bit equal to an exact reference; 35 of 35 planted bugs run so far | not yet |
| SwiGLU, norm, block choice, expert routing | `rtl/vec/` | finished | 95 tests, 46 of 46 planted bugs | not yet |
| HBM4 controller | `rtl/hbm/`, device model in `tb/hbm/` | works, being simplified | every command of the long runs checked by a second rule checker (`tb/hbm/trace_check.py`) | not yet |
| Expert engine, 4 channels | `wip/expert_engine/` | being finished; has versions of its own of three files | 190.9 to 192.2 of 192 GB/s per channel | - |
| INT tile | `rtl/mac_tile.sv`, `pe_row.sv`, `npu_hbf_slice.sv` | first version, kept for comparison | 7 tests | - |
| Control processors, on-die network | `docs/notes/notes_soc_*.md`, `studies/` | study only, no RTL | - | - |

`results/quick.json` (written by `tb/quick.py`) holds one short run per block and the commit it was made on. A block that is missing there has not been run on a clean clone yet.

## 3. Run it

Needed: Linux, g++ 13 or newer with C++20 coroutines, make, Python 3.11 or newer. Tested with g++ 13.3 and Python 3.13.

```bash
python3 -m venv venv && . venv/bin/activate && pip install verilator==5.54.0 cocotb==2.1.0 numpy
export PATH="$(python -c 'import os, verilator; print(os.path.dirname(verilator.__file__))')/bin:$PATH"      # the package does not do that
python tb/quick.py --list          # one short command per block
JOBS=4 python tb/quick.py          # run them all, four at a time; result in results/quick.json
python tb/quick.py hbf_csr         # only the blocks whose name starts like that
```

- Every block has its own `tb/<block>/run.py`; the text at its top explains all commands. `SEED=1-20` runs twenty seeds, `CASE=<pattern>` picks tests.
- `tb/<block>/mutate.py` plants the bugs. It takes long, since every bug is a build of its own.
- The first build of `link`, `ucie_adapter` and `hbf_die` takes ten minutes or more: the open core becomes 50 MB of C++.
- `python model/package_model.py --check` compares the performance model with the RTL measurements; `python model/explore.py` searches the configurations.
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
2. `docs/design/hbf_die.md`: the plan with all interfaces, then `docs/design/hbf_die_errata.md`: 47 corrections by a reviewer of the plan. **The corrections win over the plan.**
3. `docs/notes/notes_hbf*.md`: what each designer did differently.
4. `rtl/hbf/hbf_pkg.sv`, `hbf_mgt_pkg.sv` (codes and table entries), `hbf_channel.sv` (how the parts are connected), then the part you want to look at. Every file starts with its contract.

`docs/design/` and `docs/notes/` are working papers of the designers. They may name files and folders (`$S/...`) that are not here.

## 6. Where a review helps most

Ordered by the damage that a mistake would do.

1. **Corrections that never arrived.** Take the 47 findings of `hbf_die_errata.md` one by one and look whether the RTL does what they ask.
2. **Wrong data with a good status.** The table of blocks changes while reads are on their way: `hbf_blk*` (switch), `hbf_rd_*` (buffers, `inv_*`, `pw_hit`), later `hbf_wr_*`. Can a read
   ever get old data after its write was answered, or data of another block?
3. **Loss of power.** `hbf_boot*`: is there any moment at which a cut leaves saved tables that look valid but are not? Are bad blocks ever forgotten?
4. **Dead-lock between parts.** `wr_busy`, `rd_lat`, `lp_*`, `ib_*`, `flush`/`flushing`, `quiet`: who waits for whom, also during reset, severe heat and a lost link?
5. **Order of answers.** `hbf_route_ord.sv`, `hbf_route_join.sv`: answers with the same AXI ID stay in order across flash and administration commands.
6. **Clock crossings and resets.** `hbf_sync*.sv`, `hbf_aon.sv`, `hbf_rst.sv`, `hbf_base_die_ch.sv`. No tool for clock crossings was run on them.
7. **Our reading of the specification.** Status codes (tables 12 and 13), power-up order (l. 3465 to 3648), registers (tables 15 and 16). `docs/notes/notes_hbf_csr.md` lists choices.
8. **Weak tests of the adapter.** These planted bugs were not noticed: any number accepted as an acknowledgement; a repeat that begins before the last flit is in the buffer; an
   acknowledgement taken as sent by a flit that does not carry it; still in step after a retrain; answers before the protocol layer listens.
9. **The numbers.** `model/package_model.py`: assumptions about HBM time, attention and ring. `docs/notes/notes_soc_models.md` on other models.

## 7. Known, no need to report

- 128 planes per channel and a read time of 2 µs are assumptions from published papers. No vendor has published them. At 3 µs a stack gives 2.80 TB/s.
- With the published heat model a stack can only be read at 0.94 TB/s for good if it must stay below 85 °C.
- The flash dies need 2,810 signals per channel; at 1 Gb/s per line their area is several times what was published. A serialiser is not designed.
- The link implements the Basic Profile of AXI over UCIe, not the HBF profile: 14-bit IDs and 3-bit answers travel in free bits, there is no path for `irq`.
- Test port (IEEE 1500), self test and repair of vertical connections come in a second round. Scratchpad and security are left out; the specification makes them optional.
- Memories are behavioural. The open 7 nm kit has no two-port RAM; areas use 1.5 times its one-port placeholder.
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
