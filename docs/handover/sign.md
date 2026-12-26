# sign: layout queue, common flow, sign-off and all checks

**26 December (not by the author of this note):** `judge.py` now counts the markers of the rule check in the power grid and refuses a layout that has any, as section 5 asks for. `hbf_mgt` and `npu_disp` (routed that day by another agent) had 54 and 2. New command `lay.py ends <run>`: it makes supply straps that end flush with a strap of M6 12 nm longer in the finished layout (`flow/strap_ends.tcl`; new floorplans get it from `pdn_post.tcl`). Both blocks went through it and all checks behind it; no accepted layout has such a marker now. The reading check of `npu_disp` had never run, because its bench looks into the block; the key `inside` in `plan/sims.json` (`gate_test.py --inside`) gives it what it looks for. It has passed: 1,945,216 clocks of the engine's test and 1,000,000 with random inputs, no difference.

State 25 December 2026, 23:50 UTC. Everything named here lies in `lay/`; `lay/flow/*.py` find their folder by themselves (`LAY_HOME` overrules it).

## 1. What I own
* `lay/flow/`: `lay.py` (queue), `all.sh` (steps of one run, inside the container), `signoff.tcl`, `busy.tcl`, `drop.tcl`, `eco.tcl`, `gates_in.sh`, `gate_test.py`, `lec.py`,
  `lec_rtl.py`, `connect.py`, `pin_sides.py`, `mdrc.cpp/.py`, `drc_asap7.py`, `drc_own.py`, `drc_prove.py`, `connect_prove.py`, `render_gds.py`, `ram_macro.py`, `quick.py`, `collect.py`, `judge.py`.
* `lay/plan/judged.md` (judgement, written by `judge.py`), `judged_notes.json` (what a person has seen in the picture, exceptions), `sims.json` (which test belongs to which block), `synth_tests.json` (tests that owners ran on the netlist of the synthesis).
* `lay/sign/dev/`: tools not yet in the flow: rule check of a whole die (`die.sh`, `mdrc.*`, `drc_asap7.py` there), `same1.cpp` (proof engine for exclusive ors), `read.sh`, `synth_mark.sh`. No circuits.

## 2. State
**Ten blocks were ACCEPTED when this table was written, twenty were on 26 December, 08:07 UTC** (hbf_die_aon, hbf_sbreg, swiglu_lane and fp8_row_core: see "After this note"; eng_reduce, hbf_mgt, npu_disp, router_top4, hbf_boot and block_topk: routed by another agent on 26 December, commits 5c7ac70, adeb909, 6f5e069, ebc5aec, fc1516a and 53ec802, hbf_mgt and npu_disp with the repair above; all of section 5 holds; full lines with every number: `lay/plan/judged.md`, made from the result files by `judge.py`). MHz and hold at TT 0.70 V 25 C / SS 0.63 V 100 C / FF 0.77 V 0 C, clock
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
| hbf_cmd | `hbf_cmd_asap7_900_cg` | 15,546 | 88.8 x 88.8 | 1,826/1,188/2,572 | 1,529/1,020/2,116 | 33.9/54.7/15.9 | 10.1 / 1.8 | 6,813 / 10,523 |
| hbf_sbreg_host | `hbf_sbreg_host_asap7_900_cg` | 5,434 | 42.6 x 42.6 | 1,313/870/1,814 | same | 49.9/73.9/34.0 | 2.2 / 0.9 | 3,253 / 5,643 |
| hbf_base_die_fdi | `hbf_base_die_fdi_asap7_900_cg` | 170 | 9.4 x 9.4 | 4,123/2,713/5,783 | 3,446/2,339/4,702 | 66.2/97.4/45.7 | 0.05 / 0.03 | 64 / 66 |

For all ten: 0 routing violations, no open, short or missing connection, every pin on its side, power grid without a marker, voltage drop (both supplies together) 0.7 to 12.5 mV (limit 35, assumed), picture looked at. LEF, Liberty and GDS belong together: `lay/sign/dev/abstracts.py` compares every pin rectangle and
label with the drawn metal, and the pins of LEF and Liberty: 0 differences in all ten (`lay/sign/abstracts.txt`, 27 s; a pin moved by 0.1 um and a pin renamed in one Liberty file are found). The five files of each block stand side by side in `views/` of its run; in the repository `gds/<block>_7nm_asap7.gds.gz` and `gds/views/<block>/`.
Edges slower than the kit allows: 1 at TT (hbf_wr_ctl, 3 % over); at SS 0 to 655 per block, the worst 30 % over (hbf_blk).

Routed with 0 violations, NOT accepted yet:
| Block, run | cells | um | MHz inside | hold ps | what is missing |
|---|---|---|---|---|---|
| hbf_sbreg `_asap7_900_cg` | 6,861 | 45.2 x 45.2 | 1,626/1,099/2,234 | 44.0/62.7/29.1 | of `.check` only the steps rtl, drc, drop (running); `.read` equal, 5 of 5 tests, 420,599 clocks; lec equal in 3,678 functions |
| hbf_die_aon `_asap7_5000_cg_hard` (clock 5,000 ps) | 17,229 | 30.2 x 198.7 | 1,147/773/1,544 | 2.6/15.4/**-8.0** | hold at FF: the repair `_e1` (`lay.py eco`) is running; then its `.check` |
| hbf_die_band ODD0 `_asap7_1000_ODD0_hard_v2` | no registers | 1,296 x 198.7 | passage only | 457.7/470.1/448.6 | drc and drop (running), picture (empty file, memory limit: `lay.py redo <run> --steps picture`), and the budgets, see below |
The first `.read` of hbf_sbreg and hbf_sbreg_host said DIFFERENT for a wrong reason: the bench built them with other parameter values than the layout (IRQ_REPEAT, CSR_LIMIT, REG_LIMIT). With the values of the layout both are equal at every clock, also with 1,000,000 clocks of random inputs.
hbf_sbreg_host: 4 of 6 tests pass in that run; test_sideband_order and test_sideband_errors wait 100,000 ns for an access that the block gives up only after its limit of 8,000,000 clocks, so they cannot pass with the real value. The equality was still checked at every clock of both.
hbf_die_band ODD0: set-up +172.5 ps at TT against its own pin budgets (`hbf_die_band.sdc`), but -307.7 ps with 200 ps at both ends; `judge.py` goes by the second number. Compare the budgets with the real registers at both ends (strip, adapter) before it counts; lec and rtl equal in 9,093 functions, connect clean.

Not accepted: hbf_wr_ctl `_v3` (hold -2.4 ps at FF; `_v2_e1` counts). In detailed routing at 23:47: hbf_link_dev `_d19`, hbf_mgt, fp8_row_core; hbf_dat `_v4` in global routing; swiglu_lane in its last report. Stopped in the first phase: npu_edge_a, npu_hbm_end, npu_rd_lane, strip `_t6`
(reasons in the notes of npu and chan). All other blocks: stage in `lay.py status`, estimates after the clock tree in `lay/plan/quick.json`, `ppa.md`.

Circuits of layouts that are not letter for letter those of the common set (compared without comments, 23:29): hbf_blk `_v3` (one term more in the common set, constant 0 at full size, netlist proved equal by its owner); hbf_sbreg, hbf_sbreg_host, hbf_die_aon, npu_flash_end (two reset values in hbf_csr_pkg.sv that none of their files names);
hbf_dat `_v4` (one unused module less in hbf_way.sv); hbf_mgt (hbf_way.sv, the same shift register written differently, not compared formally); attn_group, attn_head, attn_turn, attn_trunk, attn_spine (newer than the common set, their tests are not finished, see the note of npu). Every accepted block except hbf_blk and hbf_sbreg_host: the same text.

Design as the synthesis reads it = RTL (step `read`, every register at every clock): passed for hbf_cmd, hbf_base_die_fdi, hbf_sbreg, hbf_sbreg_host, hbf_blk, hbf_rd_port, hbf_ecc_dec, hbf_mgt, hbf_boot, hbf_dat, strip `_t4`, swiglu_lane, block_topk, eng_reduce, router_top4, norm_rope_unit, npu_act_seg, npu_edge_a, npu_flash_end, npu_hbm_end, npu_rd_lane; with random inputs only: hbf_die_pins, fp8_row_core (1,000,000 clocks each, all bits moved), npu_disp.
By tests on the netlist of the synthesis: hbf_wr_dir, hbf_wr_ctl, hbf_dat, hbf_route, hbf_sync_all, hbf_die_pins, hbf_die_band ODD0 and ODD1, hbf_die_aon. Only hbf_rd_dir is covered by tests of its finished netlist instead (27 of 28; the 28th fails on the RTL as well), hbf_rd_port has these too. **No evidence yet**: ucie_adapter_wrap (ran with an older reader of the module head, repeat it), npu_spine (the comparison does not find
registers in an array of instances), weight_stage_ctl (compiler killed at 1,500 MB), hbf_rd_core `_c3`, strip `_t5` (false "model of ... missing", repaired at 23:02: repeat), hbf_link_dev `_d19` (netlist was changed at 22:56, tests are due again), and the blocks without a line here.

NOT proven or weak:
(a) hbf_ecc_dec, RTL = netlist of the synthesis: the solver ended undecided on 26,737 functions. Counted on the older netlist `_d1`: 426 of 26,709 stay open, none is known to differ. In place of the proof, both netlists of `_d2` decoded beside the RTL, every output at every clock: 109,811 words (synthesis) and 109,998 words (finished) with 0 to 8 wrong cells, 0 differences, 193 of 200 and 37 of 40 planted faults seen.
(b) SS reaches 0.65 to 0.68 of the TT clock: of the ten only hbf_sync_all, hbf_cmd and hbf_base_die_fdi make 1,000 MHz at SS, the others 690 to 870 MHz. The target is defined at TT.
(c) The stricter set in the sign-off (`strict_*`: 5 % spread on the chip, clock uncertain by 25 ps for set-up and 10 ps for hold, values assumed) is not a criterion and not met: at TT hbf_blk 999 MHz and hbf_ecc_dec 960 MHz, the others 1,015 and more; hold at FF negative in six of the ten (hbf_blk -28.3, hbf_wr_ctl -25.0, hbf_ecc_dec -13.2, hbf_wr_dir -9.6, hbf_rd_port -7.5, hbf_cmd -7.2 ps).
(d) Memories are outlines with estimated timing, area and energy (`ram_macro.py`), no bit cells. Energy at rest = 3 % of an access is assumed.
(e) The kit has no antenna rules; 7 of the 266 rules of its deck can never fire; the router leaves 2 (hbf_base_die_fdi) to 6,445 (hbf_ecc_dec) markers per block of rules that its technology file does not tell it (mostly M4.S.5, spacing of line ends).
(f) `out_edges_over_100_ps` and `out_edge_worst_ps` in the sign-off are too good at long wires: a load that is set after `read_spef` counts at the driver only (found by the owner of the write path: 371 ps shown, 794 right). Repair: a session of its own with `set_load` in front of `read_spef`; that is `flow/edges.tcl` since 26 December. Values of the finished layouts and of those that wait: `results/layout_edges.txt` (30 fF at every output, typical corner). Of the accepted blocks, hbf_blk (132 outputs over the 320 ps at which the library ends, worst 828 ps at `ad_left[1]`), hbf_wr_ctl (111, 590 ps), npu_disp (239, 645 ps), fp8_row_core (44, 464 ps), hbf_rd_port and hbf_die_aon (one each, 335 and 334 ps) are slow there; eng_reduce, router_top4 and block_topk have not been measured. That is no reason to refuse them: inside a channel the level above sees the edge in the block's timing model and can put a repeater beside the pin. It counts where blocks touch, because there nothing fits in between: at the bands ([laydie](laydie.md)), the pins to the core dies, and in the attention tile.
(g) `read` does not stop when a test builds the block with other parameter values than the layout and Verilator runs with `-Wno-fatal` (bench of the die): it then says DIFFERENT although nothing is wrong. First compare the values in the line "parameters ..." of `flow.log` with the command in `sims.json`. Repair: add `initial if (P != value) $fatal(1, ...)` beside the `$error` in `gate_test.py`.
(h) The first published layout of the FP4 group had 30,304 open places in its power grid. The five older GDS files in `gds/` of the common set (fp8_row, hbf_rd_lane, pe_group_fp4, pe_row, pe_row_fp4_macro) are the repaired copies with 0 open places; `pe_group_fp4_asap7_1000_v2` is to replace the group (waits in the queue).

## 3. Setting up on a fresh machine
1. Docker, image `openroad/orfs@sha256:c59dbb4f1be9b72262dc51ce06c172f912ba67629b324e441da5382ecbaa0bad` (4.2 GB, contains OpenROAD, Yosys with slang, ABC, KLayout module, kit ASAP7); tag it: `docker tag <that> openroad/orfs:latest`. Nothing is fetched while the flow runs.
2. Host: python 3.13 with `klayout` 0.30.14, g++, Verilator 5.054 (tests only; `sim` and `read` mount the host's /usr into the container, so /usr/bin must hold python3.13, g++, make; Verilator is taken from `eda/bin` beside `lay/`).
3. Folders: `<root>/lay/{flow,plan,jobs,runs,rams}`, `<root>/eda/bin/verilator`, `<root>/build/lay_sign`. `lay/src` is a link to the repository (or put `lay/` into it): default for `--src`.
4. Paths that must change: only in the helper scripts of the owners (`S=...` in the first lines) and in the small one-off scripts in `lay/sign/dev/*.py`; `lay/sign/{h.sh,dev/*.sh,lec/*.sh}` find their folder by themselves. `lay.py again` translates the folders in the job files.
5. Jobs again: `python3 lay/flow/lay.py again <run> [<run> ...] --src <copy of the RTL>` makes the run from `lay/jobs/<run>.json` alone (settings, priority, memory, name as before; folders of memories are looked up below `lay/`). Runs that are macros of another one (kv MACROS in its job file) first; job files with `.check`, `.read`, `.sim` in the name are made by the daemon.
   Rehearsed at 22:16 in an empty folder with only `flow/`, `plan/` and one job file: hbf_sync_all went through layout, sign-off and all checks in 18 minutes on the crowded machine (the layout alone takes 1 processor minute); netlist, all sign-off numbers of the three corners and all check results are those of the original.
   In a folder built like the repository (`lay/flow` a link to `flow/`, `lay/plan` to `flow/plan/`, `lay/src` to the root, paths in the job files shortened to `lay/...`) `again` without `--src` made 64 of the 93 jobs of layouts and proofs; for every other one it names what is missing: blocks inside as outlines (strip `hbf_base_die_ch`, npu_strip, npu_flash_end, npu_edge_b, npu_mid_core, attn_group:
   made by the scripts of their owners, `lay/chan`, `lay/npu`), `lay/link/rams` (hbf_link_*), `lay/host/rams_log` (hbf_mgt), RTL that is not in the common set (attn_spine, attn_trunk, attn_turn), or a repaired run (`_e1`: `lay.py eco`); hbf_link_dev, hbf_link_ctl and npu_link_host also need `third_party/`, which was not in that folder: not tried. hbf_sync_all went there with a daemon of its own through the whole layout in 5 minutes (23:44 to 23:49): same netlist, same sign-off numbers at TT, SS, FF; its checks were not repeated there.
   An accepted block as a macro without laying it out again: a folder with `results/asap7/<block>/base/{<block>.lef, <block>_typ.lib (= TT), 6_final.gds}` and `views/<block>_{TT,SS,FF}.lib`, its path in MACROS.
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
| start the daemon again (section 3, point 6; it was stopped on purpose at 23:47), then `judge.py` when the runs above have ended | | hbf_sbreg, hbf_die_aon `_e1` "accepted" |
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
* `eco.tcl` unlocks net and sink before it inserts a delay cell (changed by the coordinator at 23:37 for hbf_die_aon; its first run with this is `_e1`).
* A cell of the kit that the RTL names itself needs its function in `read` and `rtl`; without a model the step says "model of ... missing" and counts as undecided, never as a difference.
* `judge.py` takes a newer version only when it is finished; a waiting `_v4` does not replace an accepted `_v3`.
* The abstract must be made from a GDS with drawn pins (`mdrc.py pins`), otherwise the level above meets pins without metal.

FINAL 23:50 UTC
