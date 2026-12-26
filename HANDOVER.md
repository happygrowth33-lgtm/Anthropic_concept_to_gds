# Handover: how to go on with this design

For whoever continues, human or agent. State of 26 December 2026, 03:05 UTC. [REVIEW.md](REVIEW.md) explains the design and where to look for faults; this page says **what is finished, what is not, and what to do next, with commands**.

**What held the work back was processor time, not open questions.** Everything here was made on 4 processors with 16 GB that layouts and tests shared. A layout got about a third of a processor: 12 hours of computing took 40 hours.
Most of the steps below only need a bigger machine.

## 1. The goal

- An NPU that reads the weights of large MoE models straight from High Bandwidth Flash (HBF) at the full speed of the specification, 3.07 TB/s per stack. Reference models: MiniMax M4 and DeepSeek-V4.1-Flash (only this one of the DeepSeek models).
- **Real circuits down to GDS** for the NPU and for the logic die under the flash stack (base die). HBM4, the flash cells and the UCIe PHY are models only; the PHY is put aside for now.
- NPU and flash stack meet **only through UCIe**: 16 modules per stack, AXI carried over UCIe.
- Open tools and open process kits only. Layouts are made in 7 nm (ASAP7).
- Every number leads back to a test, a layout or a source ([ontology/index.html](ontology/index.html)). Numbers that nobody has measured say so.

## 2. State

| Part | State | Where |
|---|---|---|
| Circuits | One common set of 530 files. The 59 files of a flash channel are frozen: only wrong data or a dead channel may change them. Die level, link and adapter (49 files) are not frozen yet, see step 1 | `rtl/`, `merge/frozen/`, [merge notes](docs/handover/merge.md) |
| Complete flash channel | 35 of 35 tests and 192.0 of 192 GB/s on the frozen files. Only 2 of 62 planted faults have been tried on them, both were caught | [top](docs/handover/top.md) |
| 16 channels through the real link | **3,509 GB/s of the 3,072 wanted**, lowest channel 215.6 GB/s, no dead link; while 3 channels are reset the other 13 go on with 2,847 GB/s. On today's files, link and adapter real, the flash behind them a stand-in, PHY a model | `results/hbf_die_stack.json`, [die](docs/handover/die.md) |
| Link start | Found and repaired on 25 December: about one start in 120 stayed dead for ever. 1,280 starts since then, none dead. Proven formally for 32 cycles after a reset and short wires only | [link](docs/handover/link.md), [formal](docs/handover/formal.md) |
| Layouts | **thirteen blocks have passed every check** (`hbf_wr_ctl`, `hbf_blk`, `hbf_cmd`, `hbf_sbreg`, `hbf_rd_port`, `hbf_rd_dir`, `hbf_ecc_dec`, `hbf_wr_dir`, `hbf_die_aon`, `hbf_base_die_fdi`, `hbf_sbreg_host`, `swiglu_lane`, `fp8_row_core`), two more are routed without a violation, all others are placed and most have their clock tree. Five of the blocks came from another agent on 26 December (commits a8b6a1c and 8df81cc): `attn_tile` and `npu_channel` with drawn wires, their files and reports are here; `hbm_ctrl_ram` and `router_unit` with their clock tree and `mac_tile_fp4_core` as a floor plan, without reports and databases. Table with stage and violations of every block: [docs/layout_state.md](docs/layout_state.md), pictures of all of them: [docs/block_status.html](docs/block_status.html) and `docs/img/layouts/` | `lay/`, `gds/`, [sign-off](docs/handover/sign.md) |
| Whole channel, clock | 795 MHz typical, 538 MHz slow corner: estimate with the real pins of all nine blocks. Two connections between blocks need a register stage each before 1 GHz is possible | [chan](docs/handover/chan.md) |
| Performance | Whole steps are calculated, no simulation stands beside them. **Heat sets the speed for hours: about 0.6 of 3.07 TB/s per stack** | [docs/step_model.md](docs/step_model.md), [docs/heat.md](docs/heat.md) |
| Rules | 243 rules compared with RTL, benches, models, documents and layouts; 31 places differ or have no result yet | `rules/`, [rules](docs/handover/rules.md) |
| Outside review (pull request 1, merged on 26 December) | 59 answers to its first three documents: 34 findings repaired after it, 20 before, 3 were no fault, 2 are open. The findings of its two later documents are being compared with today's circuits. | [all documents and answers](reviews/README.md) |

## 3. Set up a machine

Recommended: 32 processors and 128 GB. 4 processors and 16 GB work, as slowly as here.

```bash
git clone --single-branch -b main https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds && cd Anthropic_concept_to_gds
python3 -m venv venv && . venv/bin/activate && pip install verilator==5.54.0 cocotb==2.1.0 numpy klayout==0.30.14
export PATH="$(python -c 'import os, verilator; print(os.path.dirname(verilator.__file__))')/bin:$PATH"
docker pull openroad/orfs@sha256:c59dbb4f1be9b72262dc51ce06c172f912ba67629b324e441da5382ecbaa0bad      # 4.2 GB: OpenROAD, Yosys with slang, KLayout, ASAP7
docker tag  openroad/orfs@sha256:c59dbb4f1be9b72262dc51ce06c172f912ba67629b324e441da5382ecbaa0bad openroad/orfs:latest
export LAY_HOME=$PWD/lay LAY_MOST=16                                                                      # layouts at once; 7 on a small machine
```

Tried word for word on 26 December in a fresh copy from GitHub: `python tb/quick.py` ran `hbf_blk_cmd`, `hbf_blk`, `hbf_csr_log`, `hbf_ecc` and `attn_exp`, 73 of 73 tests passed. `python3 rules/check.py` ends with 1 there as here, because of the places listed in `rules/matrix.md`.

Python 3.13 and g++ 13 were used. The tests of layouts look for `eda/bin/verilator` beside `lay/`: `mkdir -p eda && ln -s "$(dirname "$(which verilator)")" eda/bin`.

**Layout queue** (`flow/lay.py`; its first lines explain every command):

```bash
python3 flow/lay.py again hbf_sync_all_asap7_900 --src .        # a run from its job file alone; this one needs a minute and shows that the set-up works
setsid nohup python3 -u flow/lay.py daemon >> lay/daemon.log 2>&1 &
python3 flow/lay.py status
```
- The daemon starts **every** run that waits. One alone, without the daemon: `python3 -B -c 'import sys, json; sys.path.insert(0, "flow"); import lay; lay.start(json.loads((lay.JOBS / "<run>.json").read_text()))'`; its progress is in `lay/runs/<run>/state`.

- `lay/jobs/<run>.json` holds the settings of every run; `again <run>` makes it anew from today's circuits. Runs that are macros inside another one (`MACROS` in its job file) come first. Jobs with `.read`, `.check` or `.sim` in the name are made by the queue itself.
- Reports of all runs so far: `results/layout_runs/<run>/`. LEF and Liberty of the finished blocks: `gds/views/`.
- **Placed databases** (OpenROAD, one archive per block) are in the separate branch `layout-databases`. They save the first phase, a few minutes to half an hour per block. Its README says how to unpack them. Tried on 26 December in an empty folder: `attn_trunk` went on from its archive after 20 seconds and was routed without a violation seven minutes later.
- Paths in the working notes: `$S` or `@ROOT@` is the folder that holds `lay/`; put your own there in the helper scripts (`grep -rl @ROOT@ lay | xargs sed -i "s|@ROOT@|$PWD|g"`).

**Tests** run without Docker: `python tb/quick.py --list`, and `merge/queue.txt` for the long ones. A run has passed when its return code is 0 and the last lines say `FAIL=0` or `failed: none`.

## 4. What to do next, in this order

Costs are measured on this machine in processor minutes (pm) and peak memory, or marked as an estimate.

1. **Finish the common set.** `merge/queue.txt` holds 35 runs that have not been repeated on it; 114 stored results that the documents use come from older files (`merge/results/old_rows.md`). First of all
   `python tb/ucie/adapter/run.py link`, then `whole NCH=2` (everything real except PHY and flash dies; never built on the merged set). The run with 16 channels has passed on them (23:26). Repeat the starts of the link with the open core as the other end up to 1,024 (256 are done), then freeze the 49 files of `merge/frozen/die.candidate.md5`.
2. **Planted faults on the frozen files.** "All tests pass" says little before that: `tb/hbf_top/mutate.py` (62, 60 to 90 pm), `tb/hbf_boot/mutate.py` (101; the 37 of the heat control have run and are found, 64 are left), `tb/hbf_die/mutate.py` (90), `tb/hbf_blk/mutate.py` (75). A fault that is not found means a better test, not a shorter list.
3. **Layouts of the base die**, about 0.8 to 1.3 pm per 1,000 cells for routing and up to 3 GB each: hbf_link_dev, hbf_mgt and hbf_die_pins first: their global routing is done and stored, the detailed routing comes next (give the link 4 GB). Then hbf_boot (the tightest, 1,000 MHz), ucie_adapter_wrap, hbf_route and the second band, then hbf_rd_core (158,000 cells; look at the congestion after the global routing first, whether it can be routed is open).
   **hbf_dat needs a change before it can be routed**: after an hour of global routing, 398 places still want one or two wires more than there is room for, although the layers as a whole are only 36 % full (`results/layout_runs/hbf_dat_asap7_1000_cg_v4/congestion.rpt`). Most lie in the channel of 5.2 µm between the two columns of data memories (283 of them at x 100 to 118, y 200 to 250 µm). The two memories fill the width of the block, so either the pins of the memories move (their outlines are our own) or the block gets wider. Details: [write](docs/handover/write.md), last section.
   Notes: [host](docs/handover/host.md), [link](docs/handover/link.md), [write](docs/handover/write.md), [read](docs/handover/read.md), [laydie](docs/handover/laydie.md).
4. **The channel at 1 GHz.** Build and test the two register stages (`tb_ready` between hbf_blk and hbf_boot, the command handshake between hbf_rd_core and hbf_dat); they change the frozen `hbf_channel.sv`. Then the trial `t6` of the strip, then the strip with nine finished blocks, then the die. [chan](docs/handover/chan.md), section 4.
5. **Layouts of the NPU.** [npu](docs/handover/npu.md), section 3: repair the hold of the memories in npu_hbm_end and npu_edge_a and the two cells of npu_rd_lane, speed up npu_mid_core (949 MHz in the estimate after its clock tree), then route the cores, the strip and the attention tile.
   The new attention tile stands in `rtl/attn/` since 26 December (commit a8b6a1c) and passes its 18 tests with 8, 16 and 32 rows. At full size, 128 rows, it has not been run yet. Its layout: `flow/attn_tile_wires.tcl` draws the wires between its 34 blocks (`gds/attn_tile_7nm_asap7.gds.gz`). Every signal is connected; VDD and VSS lie in four pieces each until the level above joins them on M9. Its clock is not known: the timing report (`results/layout_runs/attn_tile_asap7_1000_cg/6_finish.rpt`) finds no path but the reset. Probable reason: in the models of the outlines a clock output (`ck_c` of `attn_trunk`, `clk_f` of `npu_strip`) hangs on `clk` like the output of a register, so the clock ends in the first block. `create_generated_clock` at these outputs, as in `flow/hbf_base_die_ch.sdc`, should help; nobody has tried it. The same holds for `npu_channel`. The FP4 tile waits for its routed row and group.
6. **Proofs that no longer cover today's circuits**: `hbf_route` and `weight_stage` were rebuilt for the layout; adapt their checkers in `formal/props` and repeat `route` and `stage`. Then the link start with longer wires. [formal](docs/handover/formal.md)
7. **Second round of the base die**: [docs/design/round2.md](docs/design/round2.md), 23 points. Point 6 first (read counters per 1 MiB instead of 4 MiB: lifetime), then 5 (96 or 112 planes), 18, 19 and 23. Then test port, self test and repair of vertical connections (point 10).
8. **Step model**: its formula for the experts is up to 6.9 % too fast for 8 flash stacks of 16 dies with 4 HBM stacks at full flash speed. No design named in the documents is affected by more than 1.6 %. A half-finished repair and a design with one FP4 tile per channel (3 to 4 % faster) are in `work/step_model/`. [architect](docs/handover/architect.md)
9. Not begun: control processors, on-die network and attention tiles for other models (plan: [docs/design/soc.md](docs/design/soc.md)).

**When is a layout accepted?** 0 routing violations; set-up at least 0 at 1,000 ps in the typical corner with 200 ps left for the neighbour at every pin; hold at least 0 in all three corners; no slew or load over its limit; connections, pin sides, both formal comparisons and the reading test clean;
rule check without a new kind of marker; voltage drop below 35 mV; and somebody has looked at the picture. `python3 flow/judge.py` writes the verdicts to `flow/plan/judged.md`.

## 5. Decisions that hold

1. `docs/design/hbf_die_errata.md` wins over the plan `docs/design/hbf_die.md`; of two entries that contradict each other the newest wins.
2. The error correction stays as it is (6 wrong cells in 576). The demand goes to the flash instead: at most 7.5 × 10⁻⁵ wrong cells per page. Two extra check words per page were calculated and not adopted.
3. The address map stays at powers of two in the first round. [docs/design/planes.md](docs/design/planes.md) is the plan for 96 and 112 planes.
4. Hierarchical layout: hard macros, a clock tree of its own in every one, 200 ps for the neighbour at every pin.
5. HBM is a model after the HBM4 specification; nothing of it is built.

## 6. Known faults and open proofs

- **One way to wrong data is known.** It needs three faults at once after a power-up (REVIEW.md, section 7; round two, point 19).
- A plane that falls silent while the channel works keeps an orderly stop waiting for ever (round two, point 18). 13 waits have no limit and no bit that the host can read; two of them can stop both ends of the link without a sign (`docs/notes/notes_hbf_die.md`).
- The decoder is not proven equal to its RTL by a formal step: 426 of 26,709 functions stay open. In its place, 219,507 words were decoded by both without a difference. None of them was found to be different; the rest costs only processor time ([sign-off](docs/handover/sign.md), last section).
- `hbf_cmd.sv` in its final form has one run in its own bench. Its planted faults ran on the version before.
- At one broken flit in 30, the last adapter moves 0.37 to 0.40 flits per cycle, the version before it 0.42 to 0.44. The cause is not known. From one in 100 on there is no difference.
- Everything marked `[mem]` in `rtl/ucie/ucie_adapter_pkg.sv` was written from memory: compare it with the UCIe specification before the adapter meets a foreign one.
- With reserves of 5 % for spread on the chip and 10 ps, eight of the fourteen finished layouts miss hold in the fast corner by up to 28 ps, and hbf_blk and hbf_ecc_dec reach 999 and 960 MHz in the typical one.
- The rule for the speed of a stack (`stack_bw`) stands as missed although 3.072 TB/s are measured, because one stored row holds a failure that is none: `half_silent` in an older form. Repeat `CASE='\.silent$' python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=0 BOOT_LIMIT=60000` (more than an hour here), take the old row out of `results/hbf_top_tests.json`, then run `rules/` and `ontology/build.py` again.
- Faults in the layout tools that are known and not repaired: [sign-off](docs/handover/sign.md), points (a) to (g).
- Nothing was measured on real HBF. Heat, lifetime and whole steps are calculated. Memories are outlines with estimated timing.

## 7. Questions only the owner can answer

- A license for this repository.
- Which package: today's (4 HBF stacks of 16 dies, 8 HBM4), or 8 stacks of 8 or 12 dies with 4 HBM4 for MiniMax M4? The compute dies would need a new floor plan.
- One or two FP4 tiles per flash channel?
- May the chips of a stack get up to 105 °C if the maker of the flash allows it? The hottest flash then has about 102 instead of 85 °C, and a stack gives about 0.9 instead of 0.6 TB/s for hours.
- Writes that a block bears: the lifetime counts with 100,000, the register MAXPEC says 50,000. The lower value halves all years.
- Block size and reads per block, and the number of planes (96, 112 or 114).

## 8. Traps that cost hours

- `x[2'(i + k)]` with an int: synthesis and simulator read different elements. Write `x[(i + k) % 4]`. The step `read` of the queue finds such places.
- `Error 247` or `137` in a layout is the memory limit of its container. The peaks come in global routing and in the final report: 4.3 GB for a band of the die.
- Files of different age: `make` in the flow repeats what is older than its sources. Keep file times when you copy a run (`cp -a`, `tar`).
- A test that is marked to be skipped runs all the same in cocotb 2.1 when it is called by name.
- Verilator 5.054 never ends on `hbf_aon.sv` with one channel. Build `stack`, `npu` and `whole` with two or more.
- Changing one byte of a circuit makes every stored result of that set "older". Collect changes, then repeat once.

## 9. Where everything is

| Folder | Content |
|---|---|
| [docs/handover/](docs/handover/) | One note per area by the engineer who did it: files, state, next commands with cost, traps. [adapter](docs/handover/adapter.md), [architect](docs/handover/architect.md), [blk](docs/handover/blk.md), [boot](docs/handover/boot.md), [chan](docs/handover/chan.md), [dec](docs/handover/dec.md), [die](docs/handover/die.md), [formal](docs/handover/formal.md), [host](docs/handover/host.md), [laydie](docs/handover/laydie.md), [link](docs/handover/link.md), [merge](docs/handover/merge.md), [npu](docs/handover/npu.md), [read](docs/handover/read.md), [rules](docs/handover/rules.md), [sign](docs/handover/sign.md), [top](docs/handover/top.md), [write](docs/handover/write.md) |
| `flow/`, `lay/` | Layout flow, plans of dies and strips, queue with all jobs, memories, scripts of the engineers. `lay/flow` and `lay/plan` are links to `flow/` and `flow/plan/` |
| `merge/` | Which version of every file was taken and why, checksums, runs still to be repeated |
| `results/`, `results/layout_runs/` | Stored test results; reports of every layout run |
| `work/` | Unfinished work that is not part of the common set |
| `formal/`, `rules/`, `ontology/` | Proofs; rules; objects and links from source to metric |
| `docs/design/`, `docs/notes/` | Orders to the engineers and their notes |
| `tools/handover/` | Scripts that put this repository together |
