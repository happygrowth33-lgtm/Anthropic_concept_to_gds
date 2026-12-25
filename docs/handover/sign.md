# sign: layout queue, common flow, sign-off and all checks

State 25 December 2026, 23:05 UTC. Everything named here lies in `lay/`; `lay/flow/*.py` find their folder by themselves (`LAY_HOME` overrules it).

## 1. What I own
* `lay/flow/`: `lay.py` (queue), `all.sh` (steps of one run, inside the container), `signoff.tcl`, `busy.tcl`, `drop.tcl`, `eco.tcl`, `gates_in.sh`, `gate_test.py`, `lec.py`,
  `lec_rtl.py`, `connect.py`, `pin_sides.py`, `mdrc.cpp/.py`, `drc_asap7.py`, `drc_own.py`, `drc_prove.py`, `connect_prove.py`, `render_gds.py`, `ram_macro.py`, `quick.py`, `collect.py`, `judge.py`.
* `lay/plan/judged.md` (judgement, written by `judge.py`), `judged_notes.json` (what a person has seen in the picture, exceptions), `sims.json` (which test belongs to which block), `synth_tests.json` (tests that owners ran on the netlist of the synthesis).
* `lay/sign/dev/`: tools not yet in the flow: rule check of a whole die (`die.sh`, `mdrc.*`, `drc_asap7.py` there), `same1.cpp` (proof engine for exclusive ors), `read.sh`, `synth_mark.sh`. No circuits.

## 2. State
**Seven blocks of the base die are ACCEPTED** (all of section 5 holds; full lines with every number: `lay/plan/judged.md`, made from the result files by `judge.py`). MHz and hold at TT 0.70 V 25 C / SS 0.63 V 100 C / FF 0.77 V 0 C, clock
1,000 MHz at TT, extracted wires. "Pins" = with 200 ps for the neighbour at every pin. mW at TT with every input and register switching at an assumed activity / with only the clock running. Functions = compared formally, finished netlist against netlist of the synthesis / that against the RTL.

| Block | run | cells | um | MHz inside | MHz with pins | hold ps | mW | functions |
|---|---|---|---|---|---|---|---|---|
| hbf_blk | `hbf_blk_asap7_1000_cg_v3` | 30,293 + 15 memories | 146.9 x 518.4 | 1,094/738/1,499 | same | 13.2/26.3/2.6 | 19.6 / 13.6 (old memory energy) | 9,430 / 14,794 |
| hbf_rd_dir | `hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3` | 28,098 | 86.4 x 86.4 | 1,203/793/1,705 | 880/696/1,029 (own, stricter budgets; +218.7 ps with 200 ps) | 52.2/77.3/35.4 | 11.0 / 4.7 | 9,500 / 13,217 |
| hbf_rd_port | `hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3` | 42,707 | 105.8 x 86.4 | 1,103/734/1,490 | 1,020/734/1,113 | 25.3/40.3/14.0 | 19.6 / 9.7 | 21,283 / 35,995 |
| hbf_wr_dir | `hbf_wr_dir_asap7_900_cg_hard_v4` | 41,558 | 130.9 x 70.2 | 1,261/841/1,709 | 1,100/792/1,384 | 25.1/42.2/13.1 | 15.4 / 8.2 | 18,002 / 23,227 |
| hbf_wr_ctl | `hbf_wr_ctl_asap7_1000_cg_v2_e1` | 22,927 + 13 macros | 190.1 x 241.9 | 1,164/793/1,533 | same | 23.9/47.4/6.8 | 30.2 / 12.9 | 9,629 / 14,482 |
| hbf_ecc_dec | `hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2` | 83,780 | 105.8 x 237.6 | 1,039/690/1,421 | same | 23.9/47.0/7.1 | 52.9 / 3.1 | 15,459 / undecided, see (a) |
| hbf_sync_all | `hbf_sync_all_asap7_900` | 1,374 | 21.7 x 21.7 | 3,270/2,226/4,475 | same | 46.9/67.5/32.0 | 0.6 / 0.4 | 892 / 1,200 |

For all seven: 0 routing violations, no open, short or missing connection, every pin on its side, power grid without a marker, voltage drop 1.4 to 12.5 mV (limit 35, assumed), picture looked at. LEF, Liberty and GDS belong together: `lay/sign/dev/abstracts.py` compares every pin rectangle and
label with the drawn metal; result `lay/sign/abstracts.txt` (hbf_sync_all, hbf_rd_dir and hbf_wr_dir passed when this was written, the other four were running).
Not accepted: hbf_wr_ctl `_v3` (hold -2.4 ps at FF; `_v2_e1` counts). All other blocks have no finished layout yet; stage of each one: `lay.py status`, estimates after the clock tree: `lay/plan/quick.json`, `ppa.md`.

Design as the synthesis reads it = RTL (step `read`, every register at every clock): passed for hbf_blk, hbf_rd_port, hbf_ecc_dec, hbf_mgt, hbf_boot, hbf_dat, strip `_t4`, swiglu_lane, block_topk, eng_reduce, router_top4, norm_rope_unit, npu_act_seg, npu_edge_a, npu_flash_end, npu_hbm_end, npu_rd_lane; with random inputs only: hbf_die_pins, fp8_row_core (1,000,000 clocks each, all bits moved), npu_disp.
By tests on the netlist of the synthesis: hbf_wr_dir, hbf_wr_ctl, hbf_dat, hbf_route, hbf_sync_all, hbf_die_pins, hbf_die_band ODD0 and ODD1, hbf_die_aon. **No evidence yet**: hbf_cmd (its bench does not compile in the copy of the run: `rst_i` in tb_hbf_cmd.sv:70), ucie_adapter_wrap (ran with an older reader of the module head, repeat it), npu_spine (the comparison does not find
registers in an array of instances), weight_stage_ctl (compiler killed at 1,500 MB), hbf_rd_core `_c3`, strip `_t5` (false "model of ... missing", repaired at 23:02: repeat), hbf_link_dev `_d19` (netlist was changed at 22:56, tests are due again), and the blocks without a line here.

NOT proven or weak:
(a) hbf_ecc_dec, RTL = netlist of the synthesis: the solver ended undecided on 26,737 functions. Counted on the older netlist `_d1`: 426 of 26,709 stay open, none is known to differ. In place of the proof, both netlists of `_d2` decoded beside the RTL, every output at every clock: 109,811 words (synthesis) and 109,998 words (finished) with 0 to 8 wrong cells, 0 differences, 193 of 200 and 37 of 40 planted faults seen.
(b) SS reaches about 0.68 of the TT clock in every block: 1,000 MHz holds at TT only.
(c) With 5 % spread on the chip and 10 ps uncertainty ("strict" in the sign-off) hold at FF is negative in five of the seven blocks (down to -28 ps in hbf_blk).
(d) Memories are outlines with estimated timing, area and energy (`ram_macro.py`), no bit cells. Energy at rest = 3 % of an access is assumed.
(e) The kit has no antenna rules; 7 of the 266 rules of its deck can never fire; the router leaves 39 (hbf_sync_all) to 6,445 (hbf_ecc_dec) markers per block of rules that its technology file does not tell it (mostly M4.S.5, spacing of line ends).
(f) `out_edges_over_100_ps` and `out_edge_worst_ps` in the sign-off are too good at long wires: a load that is set after `read_spef` counts at the driver only (found by the owner of the write path: 371 ps shown, 794 right). Repair: a session of its own with `set_load` in front of `read_spef`.
(g) The published FP4 group (`fp4_pe_group`, older grid) has 30,304 open places in its supply; do not use it, `pe_group_fp4_asap7_1000_v2` is to replace it (waits in the queue).

## 3. Setting up on a fresh machine
1. Docker, image `openroad/orfs@sha256:c59dbb4f1be9b72262dc51ce06c172f912ba67629b324e441da5382ecbaa0bad` (4.2 GB, contains OpenROAD, Yosys with slang, ABC, KLayout module, kit ASAP7); tag it: `docker tag <that> openroad/orfs:latest`. Nothing is fetched while the flow runs.
2. Host: python 3.13 with `klayout` 0.30.14, g++, Verilator 5.054 (tests only; `sim` and `read` mount the host's /usr into the container, so /usr/bin must hold python3.13, g++, make; Verilator is taken from `eda/bin` beside `lay/`).
3. Folders: `<root>/lay/{flow,plan,jobs,runs,rams}`, `<root>/eda/bin/verilator`, `<root>/build/lay_sign`. `lay/src` is a link to the repository (or put `lay/` into it): default for `--src`.
4. Paths that must change: only in the helper scripts of the owners (`S=...` in the first lines). `lay.py again` translates the folders in the job files.
5. Jobs again: `python3 lay/flow/lay.py again <run> [<run> ...] --src <copy of the RTL>` makes the run from `lay/jobs/<run>.json` alone (settings, priority, memory, name as before; folders of memories are looked up below `lay/`). Runs that are macros of another one (kv MACROS in its job file) first; job files with `.check`, `.read`, `.sim` in the name are made by the daemon.
   Rehearsed at 22:16 in an empty folder with only `flow/`, `plan/` and one job file: hbf_sync_all went through layout, sign-off and all checks in 17 minutes on the crowded machine (1 processor minute) and gave the same numbers in every corner as the original.
6. Queue: `setsid nohup python3 -u lay/flow/lay.py daemon >> lay/daemon.log 2>&1 &`. It starts what fits into memory (1,100 MB stay free, `LAY_MOST` = containers at once, default 7; on 32 cores and 128 GB set 16 and `CORES=8` in the jobs), kills a run above 1.5 x its `--mem`, and finds its containers again after a restart.

## 4. Commands and steps
`lay.py add | again <run> --src <RTL> | status [text] | show <run> | wait <run> --max 540 | stop <run> | redo <run> --steps "signoff" | check <run> [--steps "lec"] | read <run> | sim <run> | eco <run> [--hold 6] | quick | tidy <run> | stale | size`; the head of the file explains each one.
Steps of `all.sh`, in this order: `synth`, `quick` (up to the clock tree, a few minutes, every waiting layout gets it first), `finish` (routing, fill, extraction, GDS, pins drawn as metal), `abstract` (LEF), `signoff` (3 corners with extracted wires, `signoff_<corner>.txt`, Liberty per corner in `views/`), `gates` (netlist as one flat Verilog file), `picture`.
Jobs of their own, added by the daemon: `<run>.read` right after the synthesis (design as slang read it beside the RTL in the block's tests, then up to 1,000,000 clocks of random inputs; every register compared), `<run>.check` after the layout: `connect` (layout = netlist, supplies), `sides` (pins), `lec` (finished netlist = netlist of the synthesis, formal), `rtl` (netlist of the synthesis = RTL, formal), `drc`, `drop`.
Priorities: base die 80 to 95, checks 82, reading 94, NPU 30. `python3 lay/flow/judge.py` writes the judgement, `FLOW_ROOT=lay/runs python3 lay/flow/collect.py` the table `lay/results/layout.json`.

## 5. Acceptance list
0 routing violations; set-up >= 0 at TT for 1,000 ps with 200 ps left at every pin (or the pin budgets in the block's `.sdc`); hold register to register >= 0 in TT, SS and FF; no slew or load violation at TT; `connect` clean; `sides` 0 wrong; `lec` and `rtl` equal, planted faults found; `read` equal, or tests on the netlist of the synthesis entered in `synth_tests.json`;
`drc`: 0 on the wires we draw apart from the two known groups (inside cells of the kit; router patterns that the kit's own reference shows as well), 0 in the supply grid; voltage drop below 35 mV; RTL still that of the repository (`lay.py stale`); picture looked at. A strict sign-off (5 % late, 5 % early, 10 ps) is reported, not required.

## 6. Next steps
| Command | needs | passed when |
|---|---|---|
| `lay.py add` or `again` for hbf_link_dev, hbf_dat, hbf_rd_core, hbf_mgt, hbf_route, ucie_adapter_wrap, hbf_boot, hbf_die_* with the settings in their job files | see the owners' notes | `judge.py` writes "accepted" |
| `lay.py read hbf_rd_core_asap7_1000_cg_c3 hbf_base_die_ch_asap7_1000_STAGES0_t5 fp8_row_core_asap7_900_cg_hard ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard` | memory as the job announces it; 1 to 35 processor minutes, most of it the build | `read.json` says equal true |
| `lay.py redo <accepted run> --steps signoff`, then `lay.py check <run> --steps drop` for hbf_blk | 1,700 MB, 5 min | power of the memories with the new energy; everything else unchanged |
| repair (f) in `signoff.tcl` | one hour of work | ad_left[1] of hbf_blk shows about 794 ps with 30 fF |
| proof of the decoder: `lay/sign/dev/lecnew/lec.py` (own engine `same1.cpp` in front of ABC, both limited by processor time), `KEEP_TMP=1 PY=<that folder> lay/sign/lec/rtl.sh <run>` | 1,000 to 2,700 MB, 20 min | open functions named one by one. The engine agreed with the full truth on 36,000 outputs of random networks and with ABC on 200 changed real ones; it is not in the flow yet |
| rule check of the whole die: `lay/sign/dev/die.sh all` | not measured yet | 0 on metals M4 to M9; a window of 300 x 300 um gave 0 in 2 s |
| voltage drop of blocks above 0.3 mm2 (hbf_rd_core) | coarser grid, not written | |

Measured per layout, processor minutes / peak MB (3 threads): hbf_sync_all 1/640, hbf_rd_dir 24/960, hbf_blk 24/1,700, hbf_wr_ctl 30/1,610, hbf_rd_port 36/1,200, hbf_wr_dir 47/1,230, hbf_ecc_dec 66/2,400; hbf_link_dev 3,050 MB in global routing; hold repair of hbf_wr_ctl 11/1,660. Checks 5 to 15 processor minutes, up to 1,650 MB. One processor shared by thirty people made hours of this; on a free machine these are minutes.

## 7. Traps
* Every routed block needed `HOLD_SLACK_MARGIN` about 45 ps, else FF ends below 0; `lay.py eco` repairs a finished one in minutes.
* The peak of memory comes in the global routing and in the report at the end, not in the long detailed routing. `Error 247` = the container's limit.
* The proof against the RTL compares with the RTL as slang read it. `x[2'(i+k)]` with int variables: slang and Verilator take different elements. That is why `read` exists.
* Names of kept modules: `u/a` after OpenROAD, `u.a` after Yosys (`lec.py` makes one form). Kit cells named in the RTL need their Liberty functions (`read`, `rtl` take them).
* A block's `.sdc` runs at global level in the sign-off: never use the names of `signoff.tcl`; it protects its own since 20:54.
* `make` in the container repeats only what is older than its sources: times of files are kept by `lay.py add`; do not `touch`.
* After `add`, `.check`, `.read` and `.sim` of that run are deleted, they belong to the old layout.
* Never change `all.sh` inside a running run; replace common files by writing a new file and moving it (a running bash reads on in the old one).
* A cell of the kit that the RTL names itself needs its function in `read` and `rtl`; without a model the step says "model of ... missing" and counts as undecided, never as a difference.
* `judge.py` takes a newer version only when it is finished; a waiting `_v4` does not replace an accepted `_v3`.
* The abstract must be made from a GDS with drawn pins (`mdrc.py pins`), otherwise the level above meets pins without metal.
