# Handover: how to go on with this design

For whoever continues, human or agent. State of 26 December 2026, 12:40 UTC. [REVIEW.md](REVIEW.md) explains the design and where to look for faults; this page says **what is finished, what is not, and what to do next, with commands**.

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
| 16 channels through the real link | **3,509 GB/s of the 3,072 wanted**, lowest channel 215.6 GB/s, no dead link; while 3 channels are reset the other 13 go on with 2,847 GB/s. On today's files. Real: adapters, base die's end of the link. The flash behind them is a stand-in, at the compute side stands a generator of traffic with the open link core, the PHY is a model | `results/hbf_die_stack.json`, [die](docs/handover/die.md) |
| Link start | Found and repaired on 25 December: about one start in 120 stayed dead for ever. 1,280 starts since then, none dead. Proven formally for 32 cycles after a reset and short wires only | [link](docs/handover/link.md), [formal](docs/handover/formal.md) |
| Layouts | **22 blocks and a test piece have passed every check** on 26 December, 10:46 UTC ([current list](docs/layout_state.md)): thirteen of the base die and nine of the NPU (`hbf_wr_ctl`, `hbf_blk`, `hbf_cmd`, `hbf_sbreg`, `hbf_rd_port`, `hbf_rd_dir`, `hbf_ecc_dec` with one exception, section 6, `hbf_wr_dir`, `hbf_die_aon`, `hbf_base_die_fdi`, `hbf_mgt`, `hbf_boot`, `hbf_die_pins`, `hbf_sbreg_host`, `swiglu_lane`, `fp8_row_core`, `eng_reduce`, `npu_disp`, `router_top4`, `block_topk`, `attn_head`, `norm_rope_unit`; the last two by the word of the agent that finished them, we are repeating the checks). `attn_spine`, `attn_turn` and `pe_row_fp4` are routed, too, and wait for their reading test; one band of the die and `attn_trunk` are routed and need a change. All others are placed, and most have their clock tree. Another agent brought fifteen of the blocks to their stage on 26 December: `attn_tile` and `npu_channel` (wires drawn, commit 8df81cc), `npu_rd_lane`, `npu_hbm_end`, `npu_edge_a` and `mac_tile_fp4_core` (clock tree, 0c6bf9b), `hbf_mgt` (adeb909), `eng_reduce` (5c7ac70), `npu_disp` (6f5e069), `router_top4` (ebc5aec), `hbf_boot` (fc1516a) and `block_topk` (53ec802), these six routed and checked, and `hbf_die_pins` (routed, fc1516a), all with their reports. Three of them were repaired afterwards (section 4, step 3): in `hbf_mgt` and `npu_disp` some straps of the supply grid ended too early, `hbf_die_pins` needed 118 more of them; `hbm_ctrl_ram` and `router_unit` (clock tree, a8b6a1c) stand here as reported, without reports and databases. Table with stage and violations of every block: [docs/layout_state.md](docs/layout_state.md), pictures of all of them: [docs/block_status.html](docs/block_status.html) and `docs/img/layouts/` | `lay/`, `gds/`, [sign-off](docs/handover/sign.md) |
| Whole channel, clock | 795 MHz typical, 538 MHz slow corner: estimate with the real pins of all nine blocks. Two connections between blocks need a register stage each before 1 GHz is possible | [chan](docs/handover/chan.md) |
| Performance | Whole steps are calculated, no simulation stands beside them. **Heat sets the speed for hours: about 0.6 of 3.07 TB/s per stack.** All speeds count on rewrites of worn blocks that are placed into the pauses between reads; nothing does that yet (section 6) | [docs/step_model.md](docs/step_model.md), [docs/heat.md](docs/heat.md) |
| Rules | 245 rules compared with RTL, benches, models, documents and layouts; 39 places differ or have no result yet | `rules/`, [rules](docs/handover/rules.md) |
| Outside review (pull request 1, merged on 26 December) | Every finding has an answer. First three documents: 59 answers, 34 findings repaired after them, 20 before, 3 were no fault, 2 are open. [Two later documents](reviews/2026-12-26_answers_to_the_later_findings.md): 98 answers, 12 repaired on 26 December, 35 before, 18 were no fault, 5 do not concern this design, **28 are open**, most of them missing checks. The two open faults in circuits stand in section 6 | [all documents and answers](reviews/README.md) |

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
- **Placed databases** (OpenROAD, one archive per block) are in the separate branch `layout-databases`. They save the first phase, a few minutes to half an hour per block. Its README says how to unpack them. Tried on 26 December in an empty folder: `attn_trunk` went on from its archive after 20 seconds and was routed without a violation seven minutes later. A finished block can also be checked again from there: `router_top4` with its archive and its GDS from `gds/`, sign-off in three corners and all six steps of `lay.py check`, every value the same. The archives leave out the extracted wires (`6_final.spef`); sign-off and voltage drop extract them again since then, before that the first took an estimate without a word and the second stopped.
- Paths in the working notes: `$S` or `@ROOT@` is the folder that holds `lay/`; put your own there in the helper scripts (`grep -rl @ROOT@ lay | xargs sed -i "s|@ROOT@|$PWD|g"`).

**Tests** run without Docker: `python tb/quick.py --list`, and `merge/queue_rest.txt` for the long ones. A run has passed when its return code is 0 and the last lines say `FAIL=0` or `failed: none`.

## 4. What to do next, in this order

Costs are measured on this machine in processor minutes (pm) and peak memory, or marked as an estimate.

1. **Finish the common set.** `merge/queue_rest.txt` holds the 35 runs that had not been repeated on it on 25 December, 23:24 UTC. Today 74 stored results that the documents use come from older files; `python rules/rerun.py --list` names them, the most important first. First of all
   `python tb/ucie/adapter/run.py link`, then `whole NCH=2` (the complete base die; at the compute side adapter, open link core and a generator of traffic; PHY and flash dies are models). It ran for the first time on 26 December and passed, with a repair of the bench that is not in the repository yet ([chip_level](docs/handover/chip_level.md), section 1a). The run with 16 channels has passed on them (23:26). Repeat the starts of the link with the open core as the other end up to 1,024 (256 are done), then freeze the 49 files of `merge/frozen/die.candidate.md5`.
2. **Planted faults on the frozen files.** "All tests pass" says little before that: `tb/hbf_top/mutate.py` (62, 60 to 90 pm), `tb/hbf_boot/mutate.py` (101; the 37 of the heat control have run and are found, 64 are left), `tb/hbf_die/mutate.py` (90), `tb/hbf_blk/mutate.py` (75). A fault that is not found means a better test, not a shorter list.
3. **Layouts.** [docs/handover/waiting.md](docs/handover/waiting.md) has the 30 layouts that wait, base die and NPU together, in the order in which to take them: what each needs first, its cost, and an estimated chance to pass. Routing takes about 0.7 to 1.4 pm per 1,000 cells and up to 4 GB each.
   **These can be routed as they are:** `hbf_route`, `hbf_link_dev` (its global routing is done and stored; give it 4 GB); `ucie_adapter_wrap` probably, its own global routing decides within half an hour. `attn_spine`, `attn_turn` and `pe_row_fp4` (group, tile, strip and channel wait for it) are routed since 26 December, 10:58, 11:33 and 12:22 UTC, without violations; each waits for its reading test only. `attn_trunk` and the even band of the base die are routed without a violation, too, but need a change first: the trunk misses its result pins by 174 ps and has three slow edges, a third of the band's output pins is too slow for the wire of the neighbour ([waiting](docs/handover/waiting.md), 22 and 23; corrected at 12:35 UTC, this line had said that only the reading test is missing). `npu_link_host` has been routed by the other agent and is refused so far: 153 open places, and 19 functions that the proof against the circuit calls different (`flow/plan/judged.md`).
   **Wait with these, their circuits are being changed right now** for the DMA of the compute die and the processor of the base die: both bands (`hbf_die_band`), `npu_edge_a`, `npu_edge_b`, `npu_mid_core`, `npu_hbm_end`, `npu_flash_end`, `npu_strip`, `npu_channel`. Of the accepted layouts only `hbf_die_aon` will change. The unfinished files stand on the branch `work/cpu-mesh-dma` (`WIP.md` there).
   **`mac_tile_fp4_core`, `npu_edge_a` and `npu_mid_core` need a change of their flow files before they are laid out again:** as stored, 13,105 of the 66,004 wires between the cores of the strip end up to 0.43 µm beside their partner. Causes and patch: [waiting](docs/handover/waiting.md), top.
   **These do not get through the global router of the flow with its present settings:** `npu_act_seg`, `npu_hbm_end`, `npu_edge_a`, `npu_edge_b`, `hbf_dat`. A second router of the same tool finds a track for practically every wire of `npu_act_seg`, so give that block one try with `GLOBAL_ROUTE_USE_CUGR=1` (corrected on 26 December, 12:30 UTC: this list had said "no room"). The other four are short of 41 to 675 tracks; three of them wait for the ports of the DMA, `hbf_dat` for a new synthesis. Table: [waiting](docs/handover/waiting.md), top. `bash flow/room.sh <run>` asks a stored clock tree within minutes to an hour whether the wires find room, `CUGR=1 bash flow/room.sh <run>` asks the second router: ask before every routing, first of all for `attn_group`, `npu_mid_core`, `npu_rd_lane` and `hbf_rd_core`, where it is open.
   **Do not route the bands as they are stored** (`hbf_die_band`): a third to half of their output pins are too slow for the wire of the neighbour. The repair is in `flow/hbf_die_band_grt.tcl`; copy it into the odd band's archive before you go on, and start the even band anew. Steps: [laydie](docs/handover/laydie.md), first section after the state.
   **`hbf_die_pins` is finished** (26 December, 09:28 UTC): its upper edge got 118 more pieces of supply strap, the supplies lost 72 mV there, now 28, and 35 are allowed. For the same gap elsewhere there is `python3 flow/lay.py straps <run>`; none of the layouts named first here has it (`hbf_route` and `pe_row_fp4` have no M6 straps of their own). Details: [laydie](docs/handover/laydie.md), section on this block.
   **Supply straps that end too early** (rule V5.M5.EN.1 of the kit wants 11 nm more metal behind the last via) stand in eight stored databases, 1,211 places. A layout that starts with a new floorplan has none, `flow/pdn_post.tcl` sees to it. So only `ucie_adapter_wrap` (162) goes on with them: route it, then `python3 flow/lay.py ends <run>`. It makes these straps 12 nm longer within minutes, moves no cell and no signal, and runs sign-off and checks again as `<run>_e1`; `hbf_mgt` and `npu_disp` were cured that way, their clocks the same to the last digit.
   Notes: [host](docs/handover/host.md), [link](docs/handover/link.md), [write](docs/handover/write.md), [read](docs/handover/read.md), [laydie](docs/handover/laydie.md).
4. **The channel at 1 GHz.** Build and test the two register stages (`tb_ready` between hbf_blk and hbf_boot, the command handshake between hbf_rd_core and hbf_dat); they change the frozen `hbf_channel.sv`. Then the trial `t6` of the strip, then the strip with nine finished blocks, then the die. [chan](docs/handover/chan.md), section 4.
5. **Layouts of the NPU.** [npu](docs/handover/npu.md), section 3; the order stands in step 3. The strip waits for seven cores, and none of them can be routed for good today. Begin with `pe_group_fp4`, now that its row is routed (the longest chain), and with `weight_stage_ctl`: it leaves npu_mid_core (949 MHz) 334 ps where that needs 380. Then room for the wires of the other cores, `npu_spine` last. npu_rd_lane (916 MHz) needs a planned clock tree; its logic is fast enough.
   The new attention tile stands in `rtl/attn/` since 26 December (commit a8b6a1c) and passes its 18 tests with 8, 16, 32 and 128 rows, its full size (`tb/attn/run.py tile ROWS=128`). **It has too few exits for its results**: with the two of today a product runs at full speed only from 4,864 inputs on, so V4.1-Flash falls from 98.1 to 86.7 tokens per second and user (calculated; M4 loses nothing). Eight exits (`NR=16`) cure it and pass the same 18 tests; only `attn_head` (accepted with the two of today, 26 December, 10:13 UTC) and the wires of the tile would have to be laid out again ([notes](docs/notes/notes_attn.md)). Its layout: `flow/attn_tile_wires.tcl` draws the wires between its 34 blocks (`gds/attn_tile_7nm_asap7.gds.gz`). Every signal is connected; VDD and VSS lie in four pieces each until the level above joins them on M9. Its clock is not known: the timing report finds no path but the reset. Probable reason: in the models of the outlines a clock output (`ck_c` of `attn_trunk`, `clk_f` of `npu_strip`) hangs on `clk` like the output of a register. `create_generated_clock` at these outputs, as in `flow/hbf_base_die_ch.sdc`, should help; nobody has tried it. The same holds for `npu_channel`.
6. **Proofs that no longer cover today's circuits**: `hbf_route` and `weight_stage` were rebuilt for the layout; adapt their checkers in `formal/props` and repeat `route` and `stage`. Then the link start with longer wires. [formal](docs/handover/formal.md)
7. **Second round of the base die**: [docs/design/round2.md](docs/design/round2.md), 23 points. Point 6 first (read counters per 1 MiB instead of 4 MiB: lifetime), then 5 (96 or 112 planes), 18, 19 and 23. Then test port, self test and repair of vertical connections (point 10).
8. **Step model**: its formula for the experts is up to 6.9 % too fast for 8 flash stacks of 16 dies with 4 HBM stacks at full flash speed. No design named in the documents is affected by more than 1.6 %. A half-finished repair and a design with one FP4 tile per channel (3 to 4 % faster) are in `work/step_model/`. [architect](docs/handover/architect.md)
9. **No simulation has contained a whole chip.** [docs/handover/chip_level.md](docs/handover/chip_level.md) says for 42 functions what has been tested with the real circuits of both dies, what against a model and what never, which 48 pieces are missing, and in which 15 steps the tests should be added. Steps 1 to 4 and 7 are in work in the session that wrote this page.
10. **Without these no model runs** (plan: [docs/design/soc.md](docs/design/soc.md)). In work in the session that wrote this page since 26 December, 10:08 UTC, each with an independent checker; nothing of it is finished: control processor (RISC-V) with the program that places the rewrites, on-chip network with clocks sent along, DMA between flash and HBM with the write path to flash, processor and copies on the side of the base die, one complete channel of both dies in RTL with the HBM4 model and the shapes of the real models, a simulation of whole steps, the widths of all buses, floor plans against the real layouts. **Please do not start the same.** Their files, unfinished and not accepted, are saved on the branch [`work/cpu-mesh-dma`](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/tree/work/cpu-mesh-dma); its `WIP.md` says what stands. Decided so far for the base die: no copy engine (it would save 0.2 % of the link and no time; the DMA of the compute die writes worn blocks again), but one small processor for temperature, updates and self test. Not begun: the top of the compute die, the sum across both dies, clock, reset and test of the die, the interface to the host, attention tiles for other models.

**When is a layout accepted?** 0 routing violations; set-up at least 0 at 1,000 ps in the typical corner with 200 ps left for the neighbour at every pin; hold at least 0 in all three corners; no slew or load over its limit; connections, pin sides, both formal comparisons and the reading test clean;
rule check without a new kind of marker and without any in the supply grid (`flow/judge.py` counts these since 26 December); voltage drop below 35 mV; and somebody has looked at the picture. `python3 flow/judge.py` writes the verdicts to `flow/plan/judged.md`. The lines of runs that you have not unpacked stay as they are, and `flow/collect.py` does the same with the rows of `results/layout.json`.

## 5. Decisions that hold

1. `docs/design/hbf_die_errata.md` wins over the plan `docs/design/hbf_die.md`; of two entries that contradict each other the newest wins.
2. The error correction stays as it is (6 wrong cells in 576). The demand goes to the flash instead: at most 7.5 × 10⁻⁵ wrong cells per page. Two extra check words per page were calculated and not adopted.
3. The address map stays at powers of two in the first round. [docs/design/planes.md](docs/design/planes.md) is the plan for 96 and 112 planes.
4. Hierarchical layout: hard macros, a clock tree of its own in every one, 200 ps for the neighbour at every pin.
5. HBM is a model after the HBM4 specification; nothing of it is built.

## 6. Known faults and open proofs

- **Open fault in the base die: a good page can be answered as lost (0x4) while its block is being rewritten**, and a healthy block can be taken out of service. No wrong data pass unmarked. The repair is ten lines and tried ([NEW-RD-1](reviews/2026-12-26_answers_to_the_later_findings.md#new-rd-1-a-page-moves-to-another-block-while-its-read-is-being-repeated), [patch and tests](reviews/later_findings/README.md)). It changes three frozen files; hbf_rd_dir, hbf_wr_dir and hbf_wr_ctl have to be laid out again. Until then the reader repeats such a page once.
- **Open fault in the compute die: a link that is lost while pages are under way leaves the read lanes of its channel waiting** until the whole flash end is reset. Test and place: [later_findings](reviews/later_findings/README.md#read-lanes-after-a-lost-link).
- **Nobody places the rewrites yet.** Reading wears blocks out, and each has to be written again after 500,000 reads (value after reset). All speeds in the documents count on this work being put into the pauses between reads. The base die only reports which block is due; the program that acts on it belongs to the control processor, which is a plan. Without it: MiniMax M4 6.7 instead of 29.8 tokens per second and user or less, V4.1-Flash 26.2 instead of 98.1 (calculated).
- **Second reads are in no speed of ours.** If 1 page in 1,000 needs another read voltage, a channel gives 186 instead of 219 GB/s, with 20 in 1,000 it gives 114 (simulated). How many need one is a number for a flash maker.
- **One way to wrong data is known.** It needs three faults at once after a power-up (REVIEW.md, section 7; round two, point 19).
- A plane that falls silent while the channel works keeps an orderly stop waiting for ever (round two, point 18). On a new device, a silent plane with a number above 7 takes its partner along: both are given up (point 20; a cure is tried, [top](docs/handover/top.md)). 13 waits have no limit and no bit that the host can read; two of them can stop both ends of the link without a sign (`docs/notes/notes_hbf_die.md`).
- **Six proofs of accepted blocks are being repeated** (hbf_sbreg, hbf_mgt, eng_reduce, hbf_boot, router_top4, swiglu_lane). One step of `flow/lec.py` could call a function equal that differs; it had decided 5 to 140 of their 6,217 to 25,661 functions. The script is repaired. hbf_sbreg, eng_reduce, hbf_mgt and hbf_boot have passed again. In swiglu_lane the repaired script leaves 2 of 11,068 functions open (time ran out, no difference found); router_top4 is still open: its run was stopped, it will be made with the joined scripts, see the point on `attn_head` and `norm_rope_unit` below (26 December, 11:15 UTC; [sign-off](docs/handover/sign.md), section 2, point (n)).
- The decoder is not proven equal to its RTL by a formal step: 426 of 26,709 functions stay open. In its place, the netlist of the synthesis decoded 219,507 words beside the RTL without a wrong answer, and the finished one 109,998 without a difference. None of them was found to be different; the rest costs only processor time ([sign-off](docs/handover/sign.md), last section).
- `hbf_cmd.sv` in its final form has one run in its own bench. Its planted faults ran on the version before.
- At one broken flit in 30, the last adapter moves 0.37 to 0.40 flits per cycle, the version before it 0.42 to 0.44. The cause is not known. From one in 100 on there is no difference.
- Everything marked `[mem]` in `rtl/ucie/ucie_adapter_pkg.sv` was written from memory: compare it with the UCIe specification before the adapter meets a foreign one.
- With reserves of 5 % for spread on the chip and 10 ps, seventeen of the twenty-three finished layouts of 26 December, 10:46 UTC (with the test piece `hbf_sync_all`) miss hold in the fast corner by up to 38 ps, and hbf_blk, hbf_ecc_dec, attn_head, hbf_boot and norm_rope_unit reach 999, 960, 950, 935 and 928 MHz in the typical one.
- **The checks of the two newest accepted layouts, `attn_head` and `norm_rope_unit`, have not been repeated by a second party yet**; the first one is being repeated now. Their proof "RTL = netlist of the synthesis" comes from a version of `flow/lec_rtl.py` and `flow/lec.py` (b243d4a) in which our tests found four kinds of real differences that it calls equal (open wires, a register on the falling clock edge, and, when the first try gives no answer, a sum against a difference). The repaired scripts are being joined; all proofs will then run once more.
- Faults in the layout tools that are known and not repaired: [sign-off](docs/handover/sign.md), points (a) to (n).
- Nothing was measured on real HBF. Heat, lifetime and whole steps are calculated. Memories are outlines with estimated timing.

## 7. Questions only the owner can answer

- A license for this repository.
- Which package: today's (4 HBF stacks of 16 dies, 8 HBM4), or 8 stacks of 8 or 12 dies with 4 HBM4 for MiniMax M4? The compute dies would need a new floor plan.
- One or two FP4 tiles per flash channel?
- May the chips of a stack get up to 105 °C if the maker of the flash allows it? The hottest flash then has about 102 instead of 85 °C, and a stack gives about 0.9 instead of 0.6 TB/s for hours.
- Writes that a block bears: the lifetime counts with 100,000, the register MAXPEC says 50,000. The lower value halves all years.
- Block size and reads per block, and the number of planes (96, 112 or 114).
- When does the repair of the first fault in section 6 go in? By our own rule frozen files wait unless data are wrong or a channel is dead, so it is planned for the second round. Earlier means three layouts again.

## 8. Traps that cost hours

- `x[2'(i + k)]` with an int: synthesis and simulator read different elements. Write `x[(i + k) % 4]`. The step `read` of the queue finds such places.
- `Error 247` or `137` in a layout is the memory limit of its container. The peaks come in the global routing (up to 4 GB) and in the final report with its voltage drop: 9.6 GB for `hbf_die_pins`, and the check of the voltage drop of a band was killed at 9. `PWR_NETS_VOLTAGES=` and `GND_NETS_VOLTAGES=` (both empty) in the job leave the voltage drop out of the report: 987 MB and 37 s instead of 9,587 MB and 13 minutes. `lay.py check` measures it anyway.
- Files of different age: `make` in the flow repeats what is older than its sources. Keep file times when you copy a run (`cp -a`, `tar`).
- A test that is marked to be skipped runs all the same in cocotb 2.1 when it is called by name.
- Verilator 5.054 never ends on `hbf_aon.sv` with one channel. Build `stack`, `npu` and `whole` with two or more.
- Changing one byte of a circuit makes every stored result of that set "older". Collect changes, then repeat once.

## 9. Where everything is

| Folder | Content |
|---|---|
| [docs/handover/](docs/handover/) | One note per area by the engineer who did it: files, state, next commands with cost, traps. [waiting](docs/handover/waiting.md): the layouts that wait, in their order. [chip_level](docs/handover/chip_level.md): what has been tested with both dies, and what has not. [adapter](docs/handover/adapter.md), [architect](docs/handover/architect.md), [blk](docs/handover/blk.md), [boot](docs/handover/boot.md), [chan](docs/handover/chan.md), [dec](docs/handover/dec.md), [die](docs/handover/die.md), [formal](docs/handover/formal.md), [host](docs/handover/host.md), [laydie](docs/handover/laydie.md), [link](docs/handover/link.md), [merge](docs/handover/merge.md), [npu](docs/handover/npu.md), [read](docs/handover/read.md), [rules](docs/handover/rules.md), [sign](docs/handover/sign.md), [top](docs/handover/top.md), [write](docs/handover/write.md) |
| `flow/`, `lay/` | Layout flow, plans of dies and strips, queue with all jobs, memories, scripts of the engineers. `lay/flow` and `lay/plan` are links to `flow/` and `flow/plan/` |
| `merge/` | Which version of every file was taken and why, checksums, runs still to be repeated |
| `results/`, `results/layout_runs/` | Stored test results; reports of every layout run |
| `work/` | Unfinished work that is not part of the common set |
| `formal/`, `rules/`, `ontology/` | Proofs; rules; objects and links from source to metric |
| `docs/design/`, `docs/notes/` | Orders to the engineers and their notes |
| `tools/handover/` | Scripts that put this repository together. A record of how it was done; `snapshot2.py` does not run, because its own cleaning of the texts went over its patterns, too |
