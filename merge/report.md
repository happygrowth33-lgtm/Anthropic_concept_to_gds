# One set of circuits and test benches: what was merged

Written by `merge/report.py`, 25 December 23:09 UTC, from `merge/table.toml`; the set is `merge/repo` (git, nothing pushed).

## What is open, and with whom

| point | owner | state |
|---|---|---|
| Part 2 of the freeze (level of the die, link, adapter; 49 files, `frozen/die.candidate.md5`) | die bench, coordinator | waits for 1,024 starts with the open core as the other end (256 done; 1,024 with `npu_host` done; none dead) and the run with 16 channels on the repaired files, which has not run |
| The link after the repair | link | done by its owner (22:12): 36 of 36 with the open core and with `npu_host`, 34 of 34 with the model, wire format 14, bandwidth 12, 300 random starts, 50 of 50 planted bugs; of these the merge has repeated the wire format (14 of 14) and the function against the model (35 of 36: `second_session` is not made for this model and is started by its name although it is marked to be skipped); of the 18 planted bugs of the open core's end 14 are caught; the four others lie, by its owner's note, in parts that only the open core's own device end used |
| Rows of `tb/hbf_die` on the set: none yet | die bench | running; the folder in the set is theirs of 22:03 (`work_hbf_die/mrg`) |
| `tb/hbf_boot` on the set | boot | first start, service, warm start, power cuts and silent planes passed (its note); open: 22 older tests (passed on the state before the last change), `time` at full size, all 76 planted bugs |
| `tb/hbf_strip` (strip of the channel against the RTL) | chan | not finished, not in the set |
| New attention tile (`attn_turn`, `attn_spine`, `attn_trunk`, new `attn_group`, `attn_head`, `attn_tile`) | npu | not in the set; its layouts of 21:17 were made from it. The set holds the older tile with its bench; `tb/attn/synth.py` names two files that no longer exist (`fp8_row`, `attn_gather`) |
| Text-only patch for round two (`round2/text_only.patch`, 8 files) | integration | ready; the synthesis reads the same circuit before and after (`round2/proof.json`); not simulated |
| Register JOB bits 15:0 show left-overs until the first Secure Erase | csr | round two: show 0 while SE = 0 |
| A copy of the tables is not read back after it was written; a silent plane takes its partner along | boot | round two, points 19 and 20; two marked tests show them (`known_*`) |
| `rules/evidence.py`: the class for `tb/hbf_csr` takes no notice of `MGT=`; `load()` does not find neighbours of a bench (`as_read`) | rules | not repaired; `rows.py` works around both |
| 114 stored results (60 files) ran on older circuits | owners of the benches | list below; four that decide confirmed requirements are in the queue |
| `results/link_slice.json` decides a requirement, its bench is not in the repository | npu | bench to be found, or the requirement judged from another result |
| Planted bugs on the set | each block | every planted text is found exactly once in the set; no list has run on it as a whole |
| Shared folder: 30 of the 59 files of the channel stand there in an older form | coordinator | settled when the set becomes the content of `main` |
| `tb/hbf_ecc/gates_ind.py` | dec | left out on its owner's word |

## False alarms of the simulator

- An assertion that joins two properties with `and` is not switched off by `disable iff` if both halves fail at the first clock edge (Verilator 5.054): `hbf_csr.sv` line 742, `hbf_wr_ld.sv` line 173. Split in the round-two patch.
- `tb/hbf/run.py read` with SEED=2 stops at 1,000 ps in `hbf_rd_dir.sv` line 261: random values before the first clock edge.

| run | command | state of the set | verdict | tests | time | on the files of the set (a95cbcf)? |
|---|---|---|---|---|---|---|
| top.build | `BUILD_ONLY=1 python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4` | 9ddfa77, 25 17:51 UT | passed | 0 passed, 0 failed | 2468 s | older: hbf_csr_pkg.sv, hbf_dat.sv, hbf_wr_ld.sv, hbf_boot.sv, hbf_boot_io.sv, hbf_therm.sv and 5 more |
| top.first_start | `CASE=\.first_start$ python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4` | 9ddfa77, 25 18:33 UT | passed | 1 passed, 0 failed | 163 s | older: hbf_csr_pkg.sv, hbf_dat.sv, hbf_wr_ld.sv, hbf_boot.sv, hbf_boot_io.sv, hbf_therm.sv and 5 more |
| top.mixture | `CASE=\.mixture$ python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4` | 9ddfa77, 25 18:35 UT | passed | 1 passed, 0 failed | 747 s | older: hbf_csr_pkg.sv, hbf_dat.sv, hbf_wr_ld.sv, hbf_boot.sv, hbf_boot_io.sv, hbf_therm.sv and 5 more |
| link.model | `python3 tb/link/run.py model` | afb2bf7, 25 18:48 UT | passed | 14 passed, 0 failed | 293 s | older: hbf_link_rx.sv, d2d_model.sv, tb_link.sv, link_lib.py, test_link.py |
| link.fmodel | `python3 tb/link/run.py func HOST=model` | afb2bf7, 25 18:53 UT | passed | 33 passed, 0 failed | 107 s | older: hbf_link_rx.sv, d2d_model.sv, tb_link.sv, link_lib.py, test_link.py |
| csr.parts | `python3 tb/hbf_csr/run.py regs,cmd,route,log,all PL_LG=4` | afb2bf7, 25 18:54 UT | passed | 0 passed, 0 failed | 620 s | older: bench.py, test_log.py |
| read.sw | `DEC=sw python3 tb/hbf/run.py read PL_LG=4` | afb2bf7, 25 19:24 UT | passed | 30 passed, 0 failed | 883 s | yes, circuits e719bae2593c |
| link.func | `python3 tb/link/run.py func` | afb2bf7, 25 20:05 UT | FAILED | 0 passed, 0 failed | 117 s | older: hbf_link_rx.sv, d2d_model.sv, tb_link.sv, link_lib.py, test_link.py |
| blk.cmd | `python3 tb/hbf_blk/run.py cmd PL_LG=4 STAGES=4 MR_LAT=2` | db4ba0b, 25 20:07 UT | passed | 8 passed, 0 failed | 260 s | yes, circuits 87cbaa6ced25 |
| csr.mgt2 | `python3 tb/hbf_csr/run.py regs,cmd,route,log,all PL_LG=4 MGT=2` | db4ba0b, 25 20:12 UT | passed | 63 passed, 0 failed, 1 skipped | 641 s | yes, circuits 427fca705aac |
| wr.write | `python3 tb/hbf_wr/run.py write PL_LG=4 BLK_LG=3 LB_W=3` | db4ba0b, 25 20:22 UT | passed | 46 passed, 0 failed | 759 s | yes, circuits e9f6855dd44c |
| npu.flash | `python3 tb/npu/run.py` | db4ba0b, 25 20:43 UT | passed | 6 passed, 0 failed | 512 s | older: hbf_link_rx.sv, npu_host_rx.sv |
| npu.stage | `python3 tb/run.py stage` | 492bd44, 25 20:51 UT | passed | 2 passed, 0 failed, 1 skipped | 136 s | yes, circuits ee13aa876f59 |
| stage.all | `bash merge/stage_all.sh` | 492bd44, 25 20:53 UT | FAILED | 33 passed, 2 failed | 437 s | older: tb_stage.sv |
| wr.dat | `DAT=1 python3 tb/hbf_wr/run.py write PL_LG=4 BLK_LG=3 LB_W=3` | 492bd44, 25 21:01 UT | passed | 46 passed, 0 failed | 585 s | yes, circuits 371b446ca6cd |
| npu.channel | `python3 tb/run.py channel BANK_LG=4` | 492bd44, 25 21:10 UT | passed | 10 passed, 0 failed, 2 skipped | 140 s | yes, circuits ee13aa876f59 |
| stage.hbm | `bash merge/work/stage_hbm.sh` | 9de903b, 25 21:17 UT | passed | 4 passed, 0 failed | 134 s | yes, circuits 3c39b73997fe |
| npu.fp4 | `python3 tb/run.py fp4 ROWS=8` | 9de903b, 25 21:20 UT | passed | 8 passed, 0 failed | 458 s | yes, circuits ee13aa876f59 |
| npu.slice | `python3 tb/run.py slice ROWS=16` | 9de903b, 25 21:27 UT | passed | 7 passed, 0 failed | 550 s | yes, circuits ee13aa876f59 |
| eng.out | `python3 tb/engine/run.py out` | 9de903b, 25 21:36 UT | passed | 3 passed, 0 failed | 61 s | yes, circuits 1e98609b7f66 |
| eng.lists | `python3 tb/engine/run.py lists` | 9de903b, 25 21:38 UT | passed | 6 passed, 0 failed | 28 s | yes, circuits 1e98609b7f66 |
| vec.swiglu | `python3 tb/vec/run.py swiglu` | 9de903b, 25 21:38 UT | passed | 7 passed, 0 failed | 141 s | yes, circuits 3b65bae2db6a |
| vec.norm | `python3 tb/vec/run.py norm AW=7` | 9de903b, 25 21:40 UT | passed | 7 passed, 0 failed | 160 s | yes, circuits 3b65bae2db6a |
| vec.topk | `python3 tb/vec/run.py topk K=32` | 712fde2, 25 21:43 UT | passed | 6 passed, 0 failed, 1 skipped | 70 s | yes, circuits 3b65bae2db6a |
| vec.router | `python3 tb/vec/run.py router EXPERTS=40 TOK_W=4 ROWS=4` | 712fde2, 25 21:45 UT | passed | 7 passed, 0 failed | 90 s | yes, circuits 3b65bae2db6a |
| vec.fn | `python3 tb/vec/run.py fn` | 712fde2, 25 21:46 UT | passed | 3 passed, 0 failed | 155 s | yes, circuits 3b65bae2db6a |
| vec.expert | `python3 tb/vec/run.py expert ROWS=4` | 712fde2, 25 21:49 UT | passed | 1 passed, 0 failed | 767 s | yes, circuits 617a0f8669cf |
| npu.flash2 | `python3 tb/npu/run.py` | 712fde2, 25 22:01 UT | passed | 6 passed, 0 failed | 851 s | yes, circuits 32fadce4ae74 |
| link.model2 | `python3 tb/link/run.py model` | 712fde2, 25 22:16 UT | passed | 14 passed, 0 failed | 778 s | older: test_link.py |
| link.fmodel2 | `python3 tb/link/run.py func HOST=model` | a95cbcf, 25 22:34 UT | FAILED | 35 passed, 1 failed | 619 s | yes, circuits 7beb7f9418fc |
| attn.exp | `python3 tb/attn/run.py exp` | a95cbcf, 25 22:45 UT | passed | 4 passed, 0 failed | 168 s | yes, circuits 4c782ddb3c40 |
| attn.norm | `python3 tb/attn/run.py norm` | a95cbcf, 25 22:47 UT | passed | 1 passed, 0 failed | 105 s | yes, circuits 4c782ddb3c40 |

## Counts

| files | number |
|---|---|
| files | 535 |
| one version | 302 |
| several versions | 224 |
| one side, the others are older states | 60 |
| one side, which holds what the others have | 78 |
| made of two or more sides | 86 |
| left out | 9 |

## Files with more than one version

`-a +b`: a lines of this version do not stand in the set, b lines of the set do not stand in this version. "older state": the version is an earlier state of the shared folder or the repository, so nothing of its own is lost.

### Files that are not in the common set

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/attn/attn_gather.sv | shared, repository, read, write, host, link, dec, die, chan | - | npu's layout version has fp8_row_core.sv and attn_group.sv in their place, nobody instantiates them any more |
| rtl/attn/fp8_row.sv | shared, repository, read, write, host, link, dec, die, chan | - | npu's layout version has fp8_row_core.sv and attn_group.sv in their place, nobody instantiates them any more |
| rtl/lay/strip_boxes.sv | chan | - | made by lay/chan/outline.py for the synthesis of the strip; belongs to the flow, not to the circuits |
| tb/hbf_ecc/gates.sh | read, host, link, dec, die, npu | - | deleted in the shared folder, only old states of it have it |
| tb/hbf_ecc/gates_ind.py |  | - | dec has dropped it (18:39), power_layout.py does not need it any more |
| tb/hbf_top/wr_easy.sv | read, host, link, die, npu | - | deleted in the shared folder, only old states of it have it |
| tb/old_hbf_die/lint.vlt | die | - | die's copy of the bench of the die before the layout; every test of it stands in tb/hbf_die |
| tb/old_hbf_die/run.py | die | - | die's copy of the bench of the die before the layout; every test of it stands in tb/hbf_die |
| tb/old_hbf_die/tb_die.sv | die | - | die's copy of the bench of the die before the layout; every test of it stands in tb/hbf_die |

### rtl

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/hbf_rd_lane.sv | shared, write, host, die, chan: -382 +35; repository: older state, -379 +47; read, link, dec: older state, -378 +47; npu: -1 +15; adapter: -349 +49 | both, 2adb0086  | npu's version of the layout (split into macros, ports for the engine) with what the repository and the review have changed since (merge/npu.py) |
| rtl/m4_slice.sv | shared, write, host, die, chan: -17 +57; repository: older state, -16 +56; read, link, dec: older state, -24 +87; npu: -2 +2; adapter: older state, -18 +58 | both, 747f5482  | npu's version of the layout (split into macros, ports for the engine) with what the repository and the review have changed since (merge/npu.py) |
| rtl/mac_tile_fp4.sv | shared, read, write, host, link, dec, die, chan: -90 +126; repository, adapter: older state, -78 +106; npu: -0 +2; tile: **taken** | 5b94173b from tile | newest FP4 tile and its test (folder tile4, named by npu 18:50) on the version of the repository |
| rtl/pe_row_fp4.sv | shared, repository, write, host, die, chan: -5 +32; read, link, dec, adapter: older state, -6 +33; npu, tile: -1 +1 | both, 83c4d8b7  | tile4's rows of the layout (results climb in two halves) and the corrected remark of the repository |
| rtl/weight_stage.sv | shared, write, host, die, chan: -413 +31; repository: older state, -412 +30; read, link, dec: older state, -330 +69; npu: -5 +6; adapter: older state, -408 +37 | both, 7a07e472  | npu's version of the layout (split into macros, ports for the engine) with what the repository and the review have changed since (merge/npu.py) |

### rtl/attn

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/attn/attn_load.sv | shared, repository, read, write, host, link, dec, die, chan: -23 +26; npu: **taken** | c8751bfa from npu | npu's version of the layout, ready (npu 18:50); the other versions are the state before the split into macros |
| rtl/attn/attn_norm.sv | shared, repository, read, write, host, link, dec, die, chan: -26 +35; npu: **taken** | 124f5391 from npu | npu's version of the layout, ready (npu 18:50); the other versions are the state before the split into macros |
| rtl/attn/attn_tile.sv | shared, repository, read, write, host, link, dec, die, chan: -154 +69; npu: **taken** | d1d2f713 from npu | npu's version of the layout, ready (npu 18:50); the other versions are the state before the split into macros |

### rtl/hbf

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/hbf/gen_csr.py | shared, write, die, chan: -9 +10; repository, host: -3 +3; read: -17 +22; link, npu: older state, -24 +39; dec: -10 +12 | both, 8327e3ab  | csr's file of 19:38 on the shared version: reset values of the heat control (errata 18:20) and the texts of BUCCAP.MOCS and MAXDLU for the reworked link; makes the hbf_csr_pkg.sv of the set byte for byte |
| rtl/hbf/hbf_aon.sv | shared, host, die: **taken**; repository, write, chan: older state, -2 +9; read, npu: -6 +33; link: older state, -7 +35; dec: older state, -8 +28 | ae2c70f9 from shared | shared folder is the newest; no copy has a line of its own, the others are older or intermediate states of it |
| rtl/hbf/hbf_base_die.sv | shared: -49 +100; repository: older state, -50 +106; read: -50 +106; write, host, chan: older state, -50 +105; link: older state, -48 +108; dec: older state, -52 +108; die: -1 +6; npu: -49 +106 | both, 68597c01  | die's split into the macros of the layout, all of the shared version is in it (read line by line by die 18:55); comment at tj of 18:55 (errata 18:20) |
| rtl/hbf/hbf_base_die_ch.sv | shared, repository, host: -17 +37; read: -43 +82; write: -25 +48; link: older state, -45 +90; dec: older state, -42 +80; die: -18 +34; chan, chan_own: **taken**; npu: -44 +87 | 561fb0ad from chan | shared version of 15:56 plus chan's layout: gate copied to every port, reset by hbf_rst_way, G_WAIT waits for flushing, clock and reset for hbf_die_chain; die's version has only the last of these |
| rtl/hbf/hbf_base_die_fdi.sv | shared, repository, write, host, die, chan, npu: **taken**; read, link, dec: older state, -7 +20 | 5d62f96e from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_blk.sv | shared, repository, write, host, die, chan: **taken**; read, link, npu: older state, -20 +33; dec: older state, -4 +12 | 2b31eb90 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_blk_core.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -11 +3 | a8eceb2d from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_blk_eng.sv | shared, write, host, die, chan: **taken**; repository, dec: older state, -3 +4; read, link, npu: older state, -131 +75 | 01037ce5 from shared | shared file of 17:11, final (blk 18:08): one term (ej_bad where sc_ok is set) against 4558e6f8 of write's copy. Proof, gate test and layout (hbf_blk_asap7_1000_cg_v3) were made with the older file; at full size the logic is the same (blk 18:26: both read by slang, 4,965 equal statements), in the small sizes of the tests it is not |
| rtl/hbf/hbf_blk_look.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -31 +10 | 5a4d4271 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_blk_rdc.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -2 +3 | 949db1b8 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_boot.sv | shared: -27 +13; repository: older state, -45 +51; read, link, npu: older state, -90 +161; write, die: older state, -36 +29; host, chan: -3 +4; dec: -80 +114 | both, 2a0d4e7d  | host's layout version (hbf_boot_dat outside, way registers) with boot's changes of 17:42 (second copy on another pair), 19:45 (errata 19:26: tables given up while table planes were silent are not believed by the next start) and 20:11 (no sense for a pair of which nobody is left); boot's own merged file, equal to my three-way merge |
| rtl/hbf/hbf_boot_io.sv | shared: -139 +131; repository, read, write, link, dec, die, npu: older state, -142 +141; host, chan: -2 +9 | both, 8adab787  | host's layout version with boot's change of 20:11 (an eighth of the time limit for factory marks, assertion a_side); boot's own merged file, equal to my three-way merge |
| rtl/hbf/hbf_boot_pkg.sv | shared, repository, read, link, dec, die, npu: -0 +40; write, host, chan: **taken** | 7204bb61 from host | host's layout version; the shared version has not changed since it was taken over (base = shared) |
| rtl/hbf/hbf_channel.sv | shared, repository, write, host, die: -150 +218; read, link, npu: older state, -147 +220; dec: older state, -147 +219; chan, chan_own: **taken** | 4172ebd8 from chan | chan's strip (18:19): the file of 17:26 plus the assertion for the two-cycle way ad_op -> ad_ready (his line of 18:07); shared version = the same circuit without the split into macros |
| rtl/hbf/hbf_cmd.sv | shared, repository, read, link, dec, die, npu: -34 +38; write, host, chan: **taken** | 2f098b04 from host | host's layout version; the shared version has not changed since it was taken over (base = shared) |
| rtl/hbf/hbf_csr.sv | shared, repository, die: -97 +118; read: -101 +132; write: -101 +124; host, chan: **taken**; link, npu: older state, -107 +141; dec: older state, -99 +125 | b4add034 from host | host's layout version (serial link, settings of the read path change with cfg_ask and cfg_free); cold, rd_hold, rd_none, rd_idle and st_safe of the shared version are in it |
| rtl/hbf/hbf_csr_job.sv | shared, repository, host, die, chan: **taken**; read: -8 +38; write: -2 +2; link, npu: older state, -12 +43; dec: older state, -2 +7 | 3f66b286 from shared | shared folder is the newest; no copy has a line of its own, the others are older or intermediate states of it |
| rtl/hbf/hbf_csr_pkg.sv | shared, repository, read, write, dec, die, chan, npu: -2 +2; host: **taken**; link: older state, -4 +4 | both, abd6a108  | csr's file of 18:31 (work_hbf_csr/heat) on the shared version: reset values of the heat control, errata 18:20, decided by main; the shared folder gets it with the merged set |
| rtl/hbf/hbf_csr_regs.sv | shared, repository, host, die, chan: **taken**; read, dec: older state, -3 +4; write: -2 +2; link, npu: older state, -3 +5 | de93bde5 from shared | shared folder is the newest; no copy has a line of its own, the others are older or intermediate states of it |
| rtl/hbf/hbf_log.sv | shared, repository, host, die, chan: **taken**; read, link, dec, npu: older state, -5 +6; write: -2 +3 | c6cc8981 from shared | shared folder is the newest; no copy has a line of its own, the others are older or intermediate states of it |
| rtl/hbf/hbf_rd_core.sv | shared, repository, write, host, die: -52 +246; read, chan: **taken**; link, npu: older state, -61 +251; dec: -54 +248 | 48d1bf89 from read | read's layout version; every repair of the shared version since 05:34 stands in it (compared line by line) |
| rtl/hbf/hbf_rd_dir.sv | shared, repository, write, host, dec, die: -12 +25; read, chan: **taken**; link, npu: older state, -36 +39 | 787c9aa8 from read | read's layout version; every repair of the shared version since 05:34 stands in it (compared line by line) |
| rtl/hbf/hbf_rd_fill.sv | shared, repository, write, host, link, dec, die, npu: -15 +42; read: **taken**; chan: -11 +19 | 78f34fdc from read | read's layout version of 16:25, chan has the one before; the shared version has not changed since the layout began |
| rtl/hbf/hbf_rd_plane.sv | shared, repository, write, host, dec, die: -7 +9; read, chan: **taken**; link, npu: older state, -10 +11 | ef405085 from read | read's layout version; every repair of the shared version since 05:34 stands in it (compared line by line) |
| rtl/hbf/hbf_rd_port.sv | shared, repository, write, host, die: -25 +74; read, chan: **taken**; link, npu: older state, -76 +100; dec: -41 +86 | 13289d48 from read | read's layout version; every repair of the shared version since 05:34 stands in it (compared line by line) |
| rtl/hbf/hbf_rd_sense.sv | shared, repository, write, host, die: -11 +44; read: **taken**; link, dec, npu: older state, -25 +48; chan: -1 +4 | d5d09950 from read | read's version of the layout; the shared version has nothing that is missing in it; newest change only in an assertion (nothing before the first reset) |
| rtl/hbf/hbf_rd_xbar.sv | shared, repository, write, host, link, dec, die, npu: -34 +146; read, chan: **taken** | 13feb548 from read | read's layout version; every repair of the shared version since 05:34 stands in it (compared line by line) |
| rtl/hbf/hbf_route.sv | shared, repository, write, die: -88 +168; read: -91 +183; host, chan: **taken**; link, npu: older state, -92 +187; dec: -93 +173 | 234ecfae from host | host's layout version (serial link to hbf_csr, registers at the pins); rd_hold and rd_none for the exchange of two zones, waiting behind a write to the same page, flush and severe are in it |
| rtl/hbf/hbf_route_join.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -1 +3 | 9312f1b0 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_route_ord.sv | shared, repository, read, write, host, dec, die, chan: **taken**; link, npu: older state, -5 +10 | ad0a38de from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_rst.sv | shared, repository, write, host, die, chan: **taken**; read, npu: -12 +28; link: older state, -24 +50; dec: older state, -8 +20 | 174cc16e from shared | shared folder is the newest; no copy has a line of its own, the others are older or intermediate states of it |
| rtl/hbf/hbf_sbreg.sv | shared, host, die: **taken**; repository, write, chan, npu: older state, -1 +1; read, link, dec: older state, -7 +7 | f4a445ae from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_sbreg_host.sv | shared, host, die: **taken**; repository, write, chan, npu: older state, -3 +4; read, link, dec: older state, -9 +22 | 25b019a3 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_sbreg_mux.sv | shared, host, die: **taken**; repository, chan: older state, -17 +26; read, link, dec: older state, -28 +76; write, npu: -31 +53 | 098476e4 from shared | shared folder is the newest; no copy has a line of its own, the others are older or intermediate states of it |
| rtl/hbf/hbf_sbreg_pkg.sv | shared, repository, write, host, die, chan, npu: **taken**; read, link, dec: older state, -3 +5 | b3339e8c from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_sync.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -13 +28 | 06b9618d from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_sync_rst.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -18 +5 | 0a6615a0 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_therm.sv | shared, chan: **taken**; repository, die: older state, -4 +9; read, link, dec, npu: older state, -6 +13; write, host: older state, -3 +8 | 3e425b14 from shared | shared folder is the newest; the other versions are older states of it |
| rtl/hbf/hbf_way.sv | write: -0 +14; host: -4 +17; chan, chan_own: **taken** | f948a0b1 from chan | chan's strip: the macros of the layout and the registers between them; all wires of the shared hbf_channel are in it; hbf_way of write and host are older states of chan's |
| rtl/hbf/hbf_wr_ans.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -4 +5 | 3816eea1 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_wr_core.sv | shared, repository, host, die: -150 +38; read, link, npu: older state, -155 +46; write, chan: **taken**; dec: older state, -153 +41 | bcb98899 from write | write's layout version = shared version + lay/write/patches; the shared version has not changed since (base = shared) |
| rtl/hbf/hbf_wr_dir.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -5 +10 | 99b59a0b from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_wr_fw.sv | shared, repository, read, host, link, dec, die, npu: -12 +13; write, chan: **taken** | 3370a5cb from write | write's layout version = shared version + lay/write/patches; the shared version has not changed since (base = shared) |
| rtl/hbf/hbf_wr_in.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -1 +1 | f837beb3 from shared | all other versions are older states of the shared folder |
| rtl/hbf/hbf_wr_ld.sv | shared, repository, read, host, link, dec, die, npu: -14 +33; write: **taken**; chan: -4 +6 | 90eddafc from write | write's layout version = shared version + lay/write/patches; since 19:16 the scrambler pattern of the pair of beats has a register of its own, same behaviour at every pin in every cycle, proven with Yosys (write, lay/write/ld_proof); final |
| rtl/hbf/hbf_wr_pln.sv | shared, repository, write, host, die, chan: **taken**; read, link, npu: older state, -32 +58; dec: older state, -4 +4 | 7cd02147 from shared | all other versions are older states of the shared folder |

### rtl/hbf_ecc

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/hbf_ecc/bch_dec.sv | shared, repository, write, host, link, die, chan, npu: -40 +23; read: -4 +17; dec: **taken** | 2d9fc2ab from dec | dec2 (second layout of the decoder); read has the first one; the shared version has not changed |
| rtl/hbf_ecc/bch_root.sv | read: -4051 +6949; dec: **taken** | 5410d1d3 from dec | dec2 (second layout of the decoder); read has the first one; the shared version has not changed |

### rtl/hbm

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/hbm/hbm_cols.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -2 +3 | 8e336f63 from shared | all other versions are older states of the shared folder |
| rtl/hbm/hbm_ctrl.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -0 +2 | 6950ccd6 from shared | all other versions are older states of the shared folder |
| rtl/hbm/hbm_front.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -4 +11 | 19f75c73 from shared | all other versions are older states of the shared folder |
| rtl/hbm/hbm_rows.sv | shared, repository, write, host, die, chan: **taken**; read, link, npu: older state, -8 +11; dec: -2 +4 | 186e575f from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |

### rtl/link

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/link/hbf_link_cfg.sv | shared, repository, read, write, host, dec, die, adapter: -14 +53; link, chan, npu: **taken** | 7bfe3c07 from link | link's layout version; the shared version has not changed since it was taken over |
| rtl/link/hbf_link_core.sv | shared, repository, read, write, host, dec, die, adapter: -8 +10; link, chan: **taken** | 35f1ffa1 from link | link's layout version; the shared version has not changed since it was taken over |
| rtl/link/hbf_link_dev.sv | shared, repository, read, write, host, dec, die, adapter: -48 +79; link, chan: **taken** | 48ef54e9 from link | link's layout version; the shared version has not changed since it was taken over |
| rtl/link/hbf_link_rx.sv | link: **taken**; die, chan: older state, -1 +10 | 37ed890f from link | link 21:29: dead start repaired, one line (pending without pl_valid and fv), 34 of 34 with it; final for the base die's end |
| rtl/link/hbf_link_rxq.sv | link: **taken**; chan: -1 +1 | e92fcd54 from link | link of 16:29 with the index (i + k) % 4; chan still has the one before |
| rtl/link/npu_host_rx.sv | die: older state, -1 +8; npu: **taken** | d3bf79f7 from npu | link 21:35: the same cure as in hbf_link_rx.sv at the compute die's end (pending without pl_valid and fv), 34 of 34; final |

### rtl/ucie

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/ucie/ucie_adapter.sv | repository, chan: older state, -8 +9; host, npu, adapter: **taken** | aec6b7e2 from adapter | ucie_adapter final (layout_news 17:21) |
| rtl/ucie/ucie_adapter_lsm.sv | repository, chan: older state, -18 +54; host, npu, adapter: **taken** | 3172a28a from adapter | ucie_adapter final (layout_news 17:21) |
| rtl/ucie/ucie_adapter_pkg.sv | repository, chan: older state, -0 +8; host, npu, adapter: **taken** | d1f06573 from adapter | ucie_adapter final (layout_news 17:21) |
| rtl/ucie/ucie_adapter_rx.sv | repository: older state, -1 +2; host, chan, npu, adapter: **taken** | b434a51c from adapter | ucie_adapter final (layout_news 17:21) |
| rtl/ucie/ucie_adapter_sb.sv | repository, chan: older state, -6 +15; host, npu, adapter: **taken** | 1b3e5de1 from adapter | ucie_adapter final (layout_news 17:21) |
| rtl/ucie/ucie_adapter_tx.sv | repository: older state, -19 +36; host, chan, npu, adapter: **taken** | d1773439 from host | final sender: host's change of 17:45 (header stage loads with pl_trdy) on the adapter's final file of 17:21, proven the same at every pin (host 18:25), read by the adapter's engineer (18:23) |

### rtl/vec

| file | versions | in the set | decision |
|---|---|---|---|
| rtl/vec/swiglu_q4.sv | shared, repository, read, write, host, link, dec, die, chan: -30 +7; npu: **taken** | 581efbf3 from npu | npu's version of the layout, ready (npu 18:50); the other versions are the state before the split into macros |

### tb

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_ch_model.sv | shared, read, write, host, link, dec, die, chan, adapter: -4 +23; repository, npu: **taken** | d6cdb22c from repository | the repository is newer than the shared folder here, whose file is that of 24 Dec (found by older.py; until 18:55 the set had the old one) |
| tb/hbm_model.sv | shared, read, write, host, link, dec, die, chan: -5 +10; repository, npu, adapter: **taken** | c9812b08 from repository | the repository is newer than the shared folder here, whose file is that of 24 Dec (found by older.py; until 18:55 the set had the old one) |
| tb/m4.py | shared, read, write, host, link, dec, die, chan: -37 +98; repository: **taken**; npu, adapter: -9 +29 | 36cdd752 from repository | repository is the newest; npu, ucie and the shared folder have older states |
| tb/mutate.py | shared, read, write, host, link, dec, die, chan: -19 +64; repository: -38 +38; npu: -32 +51; adapter: -31 +51 | both, bec59650  | the planted bugs of the owners, file names and texts of the split circuits (merge/adapt_npu.py) |
| tb/run.py | shared, read, write, host, link, dec, die, chan: -10 +43; repository: older state, -3 +5; npu: -4 +19; adapter: -7 +33; tile: -4 +20 | both, 2bb6256f  | npu's version of the layout (split into macros, ports for the engine) with what the repository and the review have changed since (merge/npu.py) |
| tb/tb_channel.sv | shared, read, write, host, link, dec, die, chan, adapter: -4 +8; repository, npu: **taken** | 11ba1692 from repository | the repository is newer than the shared folder here, whose file is that of 24 Dec (found by older.py; until 18:55 the set had the old one) |
| tb/tb_fp4.sv | shared, read, write, host, link, dec, die, chan: -0 +1; repository, npu, adapter: **taken** | 2492dec6 from repository | the repository is newer than the shared folder here, whose file is that of 24 Dec (found by older.py; until 18:55 the set had the old one) |
| tb/tb_m4.sv | shared, read, write, host, link, dec, die, chan: -35 +144; repository: older state, -4 +12; npu: -11 +22; adapter: older state, -15 +34 | both, 821c29ea  | npu's ports of the slice on the newest bench of the repository |
| tb/tb_stage.sv | repository: older state, -1 +1; npu: **taken** | f0719b3b from npu | npu's version of the layout, ready (npu 18:50); the other versions are the state before the split into macros |
| tb/test_channel.py | shared, read, write, host, link, dec, die, chan, adapter: -3 +69; repository: **taken**; npu: -7 +11 | 0e29ab9d from repository | repository is the newest; npu, ucie and the shared folder have older states |
| tb/test_fp4.py | shared, read, write, host, link, dec, die, chan: -5 +33; repository, npu, adapter: older state, -1 +7; tile: **taken** | 3abbe674 from tile | newest FP4 tile and its test (folder tile4, named by npu 18:50) on the version of the repository |
| tb/test_m4.py | shared, write, host, die, chan: -25 +57; repository: **taken**; read, link, dec: older state, -25 +57; npu: -8 +11; adapter: -5 +11 | 426c5eee from repository | repository is the newest; npu, ucie and the shared folder have older states |
| tb/test_stage.py | repository: older state, -8 +5; npu: **taken** | e2c6044b from npu | npu's version of the layout, ready (npu 18:50); the other versions are the state before the split into macros |

### tb/attn

| file | versions | in the set | decision |
|---|---|---|---|
| tb/attn/mutate.py | shared, repository, read, write, host, link, dec, die, chan, npu: -4 +4 | both, 33afd9b5  | the planted bugs of the owners, file names and texts of the split circuits (merge/adapt_npu.py) |
| tb/attn/run.py | shared, repository, write, host, dec, die, chan: -5 +7; read, link: older state, -5 +10; npu: -0 +3 | both, ca9c53d8  | npu's parts of the attention tile on the runner of the repository |
| tb/attn/synth.py | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -1 +1 | 12bf9554 from shared | all other versions are older states of the shared folder |
| tb/attn/tb_attn_norm.sv | shared, repository, read, write, host, link, dec, die, chan: -14 +17; npu: **taken** | 9f7655c0 from npu | npu's version of the layout, ready (npu 18:50); the other versions are the state before the split into macros |

### tb/engine

| file | versions | in the set | decision |
|---|---|---|---|
| tb/engine/mutate.py | npu: -5 +5 | both, b7bb2b6a  | the planted bugs of the owners, file names and texts of the split circuits (merge/adapt_npu.py) |

### tb/hbf

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf/hbf_ch_real.sv | shared, repository, write, host, link, dec, die, chan, npu: -2 +2; read: **taken** | d9c414e2 from read | read's bench of the layout version; nothing of the shared version is missing in it (compared line by line) |
| tb/hbf/mutate.py | shared, repository, write, host, die, chan: -5 +5; read, dec: -41 +65; link, npu: older state, -42 +67 | both, 4402393c  | shared version with the places of the layout version (merge/adapt.py) |
| tb/hbf/nand_model.sv | shared, repository, read, write, host, dec, die, chan: **taken**; link, npu: older state, -3 +22 | e07fe20c from shared | all other versions are older states of the shared folder |
| tb/hbf/ref.py | shared, repository, read, write, host, die, chan: **taken**; link, npu: older state, -8 +15; dec: -2 +5 | 3f1b778e from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf/run.py | shared, repository, write, host, link, die, chan, npu: -2 +2; read, dec: -1 +1 | both, 11af918d  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/hbf/tb_hbf_rd.sv | shared, repository, write, host, dec, die, chan: -19 +72; read: **taken**; link, npu: older state, -20 +73 | f0ead13b from read | read's bench of the layout version; nothing of the shared version is missing in it (compared line by line) |
| tb/hbf/test_hbf_read.py | shared, repository, host, die, chan: -8 +18; read: -0 +36; write: -8 +54; link, npu: older state, -32 +109; dec: older state, -31 +108 | both, eefbae0f  | three-way: read and M on 2ef8d9385f85, no conflict |

### tb/hbf_blk

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_blk/bench.py | shared, repository, write, host, die, chan: **taken**; read, link, npu: older state, -51 +52; dec: older state, -20 +28 | db3147cf from shared | all other versions are older states of the shared folder |
| tb/hbf_blk/fields.py | shared, repository, write, host, die, chan: **taken**; read: -1 +1; link, npu: older state, -2 +2; dec: older state, -1 +1 | a9e242bb from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_blk/model.py | shared, write, chan: **taken**; repository: older state, -1 +4; read, npu: -87 +94; host, die: older state, -1 +3; link: older state, -91 +96; dec: older state, -25 +51 | 82db5adb from shared | shared folder is the newest; the other versions are older states of it |
| tb/hbf_blk/mutate.py | shared, write, host, die, chan: -1 +1; repository: older state, -2 +4; read: -18 +40; link, npu: older state, -19 +41; dec: older state, -2 +13 | both, 573932df  | shared version with the places of the layout version (merge/adapt.py) |
| tb/hbf_blk/run.py | shared, die: -1 +1; repository, write, chan: older state, -3 +5; read, link, npu: older state, -16 +69; host: **taken**; dec: older state, -19 +60 | d2f52791 from host | three-way: host and M on b_host, no conflict |
| tb/hbf_blk/synth.py | shared, repository, write, host, die, chan: **taken**; read, link, npu: older state, -3 +3; dec: older state, -1 +1 | 6b5214ef from shared | all other versions are older states of the shared folder |
| tb/hbf_blk/tb_hbf_blk.sv | shared, repository, write, host, die, chan: **taken**; read, link, npu: older state, -17 +22; dec: older state, -16 +22 | 24866290 from shared | all other versions are older states of the shared folder |
| tb/hbf_blk/tb_hbf_cmd.sv | shared, repository, write, die, chan: -7 +9; read, dec: older state, -17 +14; host: -1 +1; link, npu: older state, -19 +17 | both, b509b7a1  | host's bench for one data bus in both channels and MR_LAT on the shared version; its rst_i, a signal of an older state of the shared file, did not exist (host's last run was before that change): now rst_n, found by building it here |
| tb/hbf_blk/tb_hbf_wear.sv | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -8 +5 | 28522a09 from shared | all other versions are older states of the shared folder |
| tb/hbf_blk/test_hbf_blk.py | shared, write, chan: **taken**; repository: older state, -0 +107; read, npu: -45 +513; host: older state, -0 +58; link: older state, -46 +514; dec: older state, -9 +357; die: -0 +86 | 4081e557 from shared | shared folder is the newest; the other versions are older states of it |
| tb/hbf_blk/test_hbf_cmd.py | shared, repository, write, die, chan: -14 +24; read, dec: older state, -19 +27; host: **taken**; link, npu: older state, -23 +34 | 64729eb4 from host | three-way: host and M on b_host, no conflict |
| tb/hbf_blk/test_hbf_reset.py | shared: **taken**; write, host, die, chan: older state, -3 +14 | 99bbda82 from shared | shared folder is the newest |
| tb/hbf_blk/test_hbf_size.py | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -2 +5 | bf0baa9a from shared | all other versions are older states of the shared folder |
| tb/hbf_blk/test_hbf_wear.py | shared, repository, write, host, die, chan: **taken**; read, link, dec, npu: older state, -2 +3 | 0962928c from shared | all other versions are older states of the shared folder |

### tb/hbf_boot

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_boot/mutate.py | shared: -4 +4; repository: older state, -12 +24; read, link, npu: older state, -29 +77; write, die: older state, -8 +17; host, chan: older state, -9 +12; dec: older state, -14 +43 | both, ab2a0cd4  | boot's final files in the merged form (21:02, run.py and mutate.py 21:07; work_hbf_boot/mg): host's bench for the split circuit and boot's newest tests, with two marked tests of known faults (round two) |
| tb/hbf_boot/protocol_random.py | shared: **taken**; repository: older state, -46 +127; write: older state, -29 +82; host: older state, -5 +9; die: older state, -25 +70; chan: older state, -1 +3 | both, 7dfca599  | boot's final files in the merged form (21:02, run.py and mutate.py 21:07; work_hbf_boot/mg): host's bench for the split circuit and boot's newest tests, with two marked tests of known faults (round two) |
| tb/hbf_boot/run.py | shared: -4 +7; repository, die, chan: older state, -10 +22; read, link, npu: older state, -16 +39; write: older state, -13 +25; host: -6 +15; dec: -13 +26 | both, 5ec50793  | boot's final files in the merged form (21:02, run.py and mutate.py 21:07; work_hbf_boot/mg): host's bench for the split circuit and boot's newest tests, with two marked tests of known faults (round two) |
| tb/hbf_boot/synth.py | shared, repository, read, write, host, link, die, chan, npu: -2 +2; dec: -2 +2 | both, 34a280f1  | shared version with the places of the layout version (merge/adapt.py) |
| tb/hbf_boot/tb_hbf_boot.sv | shared, repository, write, die, chan: -24 +68; read: -28 +108; host: **taken**; link, npu: older state, -28 +126; dec: older state, -27 +90 | 3e5f106c from host | three-way: host and M on b_host, no conflict |
| tb/hbf_boot/test_hbf_boot.py | shared: -5 +7; repository: older state, -8 +491; read: -12 +980; write, die: older state, -5 +352; host: -71 +175; link, npu: older state, -16 +1016; dec: older state, -11 +802; chan: -80 +141 | both, 14cd1f2d  | boot's final files in the merged form (21:02, run.py and mutate.py 21:07; work_hbf_boot/mg): host's bench for the split circuit and boot's newest tests, with two marked tests of known faults (round two) |
| tb/hbf_boot/test_hbf_boot_time.py | shared: -4 +6; repository: older state, -15 +117; read, link, dec, npu: older state, -18 +122; write, die, chan: older state, -7 +30; host: -3 +24 | both, 0adeaf2b  | boot's final files in the merged form (21:02, run.py and mutate.py 21:07; work_hbf_boot/mg): host's bench for the split circuit and boot's newest tests, with two marked tests of known faults (round two) |
| tb/hbf_boot/test_hbf_therm.py | shared, chan: **taken**; repository, die: older state, -50 +108; read, link, dec, npu: older state, -49 +130; write, host: older state, -52 +92 | 492c0b38 from shared | shared folder is the newest |

### tb/hbf_client

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_client/cost.py | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -7 +10 | 43162cd9 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_client/hbf_side.sv | shared, repository, write, host, die, chan: -3 +3; read, link, dec, npu: older state, -7 +11 | both, c2f2d5ad  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/hbf_client/host.py | shared, repository, read, write, host, dec, die, chan: **taken**; link, npu: older state, -76 +123 | bd4a4ad8 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_client/mutate.py | shared, repository, write, host, dec, die, chan: **taken**; read: -1 +1; link, npu: older state, -15 +21 | b00e05a3 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_client/npu.py | shared, repository, read, write, host, dec, die, chan: **taken**; link, npu: older state, -1 +11 | c784debd from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_client/npu_hbf_join.sv | shared, repository, read, write, host, link, dec, die, chan, npu: -3 +5 | both, 456f3476  | the shared file with the joined assertion written as two (false alarm of the simulator at the first edge; main 20:33) |
| tb/hbf_client/port.py | shared, repository, write, host, dec, die, chan: **taken**; read: -3 +4; link, npu: older state, -4 +5 | da6b433a from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_client/run.py | shared, repository, write, host, die, chan: -6 +6; read: -14 +12; link, npu: older state, -14 +14; dec: -5 +5 | both, c3d73c03  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/hbf_client/tb_client.sv | shared, repository, read, write, host, dec, die, chan: -7 +19; link, npu: older state, -8 +20 | both, 0e657e1a  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/hbf_client/test_day.py | shared, repository, write, host, dec, die, chan: **taken**; read: -9 +11; link: older state, -115 +147; npu: -110 +140 | ab703ea5 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_client/test_experts.py | shared, repository, read, write, host, dec, die, chan: **taken**; link, npu: older state, -29 +35 | f1c42624 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |

### tb/hbf_csr

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_csr/as_read.py | shared: **taken**; write, host, chan: older state, -12 +9; die: older state, -16 +14 | b8733ab0 from shared | shared folder is the newest; the other versions are older states of it |
| tb/hbf_csr/bench.py | shared, repository, write, dec, die, chan: -5 +16; read: -8 +21; host: -2 +5; link, npu: older state, -11 +30 | both, 36dfb96c  | host's test of the log and the bench on the newest shared version; csr 19:07: thresholds of the new reset values (84 C), an edge of rst_n before the first clock edge against a false alarm of the simulator |
| tb/hbf_csr/mutate.py | shared, repository, write, host, die, chan: -33 +27; read: -57 +102; link, npu: older state, -54 +107; dec: older state, -58 +92 | both, b0cd49d2  | shared version with the places of the layout version (merge/adapt.py) |
| tb/hbf_csr/run.py | shared, repository, die, chan: -5 +18; read, dec: older state, -7 +50; write: -6 +22; host: **taken**; link, npu: older state, -8 +52 | edb90f55 from host | three-way: host and M on b_host, no conflict |
| tb/hbf_csr/spec_regs.py | shared, repository, read, write, dec, die, chan: -2 +2; host: **taken**; link, npu: older state, -4 +4 | both, 6457062f  | csr's file of 18:31 (work_hbf_csr/heat) on the shared version: reset values of the heat control, errata 18:20, decided by main; the shared folder gets it with the merged set |
| tb/hbf_csr/synth.py | shared, repository, host, die, chan: **taken**; read, link, dec, npu: older state, -1 +4; write: -2 +3 | cd869da4 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_csr/tb_hbf_csr.sv | shared, repository, write, die, chan: -28 +89; read: -29 +125; host: **taken**; link, npu: older state, -30 +127; dec: older state, -28 +100 | a4474624 from host | three-way: host and M on b_host, no conflict |
| tb/hbf_csr/test_all.py | shared, repository, write, dec, die, chan: -1 +1; read, link, npu: older state, -2 +4; host: **taken** | both, d72901a3  | csr's file of 18:31 (work_hbf_csr/heat) on the shared version: reset values of the heat control, errata 18:20, decided by main; the shared folder gets it with the merged set |
| tb/hbf_csr/test_cmd.py | shared, repository, write, die, chan: -16 +26; read: -10 +249; host: **taken**; link, npu: older state, -16 +276; dec: older state, -24 +83 | 59b2e5aa from host | three-way: host and M on b_host, no conflict |
| tb/hbf_csr/test_log.py | shared, repository, read, write, link, dec, die, chan, npu: -12 +55; host: -2 +2 | both, 363df5e0  | host's test of the log and the bench on the newest shared version; csr 19:07: thresholds of the new reset values (84 C), an edge of rst_n before the first clock edge against a false alarm of the simulator |
| tb/hbf_csr/test_regs.py | shared, repository, die, chan: -2 +5; read, dec: older state, -7 +12; write: -3 +6; host: **taken**; link, npu: older state, -11 +16 | 52f2fca8 from host | three-way: host and M on b_host, no conflict |
| tb/hbf_csr/test_route.py | shared, repository, write, die, chan: -7 +9; read: -14 +94; host: **taken**; link, npu: older state, -49 +213; dec: older state, -11 +86 | c3fbf8dc from host | three-way: host and M on b_host, no conflict |

### tb/hbf_die

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_die/as_read.py | shared, write, host, die, chan: -6 +7 | both, 2b1bd144  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/cdc.py | shared, write, host, die, chan: -35 +88; repository: older state, -37 +94; read: -46 +101; link, npu: older state, -50 +117; dec: older state, -45 +100 | both, 74a29e96  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/channel_light.sv | shared, write, host, chan: -13 +26; repository: older state, -18 +37; read, link, npu: older state, -29 +55; dec: older state, -28 +54; die: -19 +25 | both, 9728e327  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/dies_light.sv | shared, repository, write, host, chan: -0 +1; dec: older state, -1 +2; die: **taken** | both, 2c1d1370  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/dies_real.sv | shared, repository, write, host, chan: -14 +20; dec: -13 +48; die: older state, -8 +11 | both, 85aca7ee  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/host.py | shared, write, host, die, chan: **taken**; repository: older state, -10 +27; read, link, npu: older state, -18 +48; dec: -18 +42 | both, ba66d09b  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/lint.vlt | shared, repository, read, write, host, link, dec, chan, npu: -0 +4; die: -1 +1 | both, 9d746b30  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/mutate.py | shared, write, host, chan: -31 +62; repository: older state, -34 +65; read: -45 +119; link, npu: older state, -55 +137; dec: older state, -45 +117; die: -32 +60 | both, 5adea6e2  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/npu_end.sv | shared, write, host, die, chan: **taken**; repository: older state, -14 +24; read, link, npu: older state, -11 +45; dec: older state, -15 +25 | both, 4877f76c  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/phy_model.sv | shared, host, die, chan: **taken**; repository: older state, -3 +19; read, link, dec, npu: older state, -20 +53; write: older state, -1 +1 | both, f0c8fc65  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/review_rst.sv | shared, repository, write, host, die, chan: -5 +4 | both, 5ae48af9  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/run.py | shared, write, host: -20 +73; repository: older state, -22 +95; read: -38 +166; link, npu: older state, -39 +170; dec: -30 +125; die: -22 +49; chan: -20 +73 | both, f09300af  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/synth.py | shared, repository, read, write, host, link, dec, die, chan, npu: -4 +8 | both, 01724041  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/tb_die.sv | shared, write, host, chan: -9 +18; repository: older state, -12 +26; read, link, npu: older state, -40 +56; dec: older state, -16 +33; die: -5 +10 | both, 7492f575  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/tb_parts.sv | shared, write, host, die, chan: -3 +6; repository: older state, -3 +6 | both, b2b9cf95  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/tb_rst.sv | shared, repository, write, host, die, chan: -1 +2; read: -48 +115; dec: older state, -48 +109 | both, b0dfc25d  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/test_die.py | shared, write, host, die, chan: -4 +6; repository: older state, -22 +183; read: -66 +340; link, npu: older state, -54 +373; dec: older state, -65 +338 | both, 7c9fdaf3  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/test_die_link.py | shared, write, host, die, chan: -4 +104; repository: older state, -8 +109; read, link, npu: older state, -109 +202; dec: -8 +109 | both, fd6ab683  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/test_die_real.py | shared, write, host, chan: -3 +5; repository: older state, -2 +99; dec: older state, -8 +196; die: **taken** | both, 485cf761  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/test_die_stack.py | shared, write, host, die, chan: -7 +13; repository: older state, -13 +23; read, link, npu: older state, -45 +52; dec: -13 +24 | both, 3719e54e  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/test_die_whole.py | shared, write, host, die, chan: -2 +2; repository: older state, -20 +78 | both, 5cb273ad  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |
| tb/hbf_die/test_rst.py | shared, write, host, die, chan: -3 +6; repository: older state, -8 +44; read, dec: older state, -10 +138 | both, 6d657205  | whole folder of the die bench engineer (work_hbf_die/mrg, 22:03): the one place for this bench, both die engineers say so; made on merge/repo, holds the layout engineer's repairs of 21:28 |

### tb/hbf_ecc

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_ecc/mutate.py | shared, repository, write, host, die, chan: -15 +42; read, link, npu: older state, -16 +43; dec: **taken** | 9997b382 from dec | dec's bench of the layout version (18:39): the C++ bench looks at the block of the layout, hbf_ecc_dec; everything of the shared version (16:16) is in it |
| tb/hbf_ecc/run.py | shared, repository, write, host, die, chan: -4 +9; read, link, npu: older state, -9 +11; dec: **taken** | c39196f0 from dec | dec's bench of the layout version (18:39): the C++ bench looks at the block of the layout, hbf_ecc_dec; everything of the shared version (16:16) is in it |
| tb/hbf_ecc/tb_ecc_ind.sv | shared, repository, write, host, die, chan: -5 +14; read, link, npu: older state, -14 +14; dec: **taken** | 2878102a from dec | dec's bench of the layout version (18:39): the C++ bench looks at the block of the layout, hbf_ecc_dec; everything of the shared version (16:16) is in it |

### tb/hbf_top

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_top/host.py | shared, repository, write, host, die: -10 +32; read: -17 +50; link, npu: older state, -18 +51; dec: older state, -18 +41; chan: -8 +27; top: -5 +9 | both, fe1a0058  | top's files of 20:58, final but for run.py, synth.py, rams.py; 33 of 33 and the new kind start passed on the frozen channel (809346c3) |
| tb/hbf_top/mutate.py | shared, write, host, chan, top: -60 +132; repository, die: older state, -56 +127; read, link, npu: older state, -62 +172; dec: -63 +170 | both, 755f5142  | top's final files of 22:10: rates with blocks of 1,024 pages, 4 of 4 on the frozen channel; its own list of 62 planted bugs (takes the place of my adapted one) |
| tb/hbf_top/rams.py | shared, repository, read, write, host, link, die, chan, npu, top: -8 +12; dec: -8 +12 | both, 063b691d  | top's files of 20:58, final but for run.py, synth.py, rams.py; 33 of 33 and the new kind start passed on the frozen channel (809346c3) |
| tb/hbf_top/ref_top.py | shared, repository, read, write, host, dec, die, chan: -2 +24; link, npu: older state, -13 +48; top: **taken** | both, aac06f9c  | top's files of 20:58, final but for run.py, synth.py, rams.py; 33 of 33 and the new kind start passed on the frozen channel (809346c3) |
| tb/hbf_top/run.py | shared, repository, write, host, die: -18 +58; read, link, npu: older state, -23 +61; dec: -18 +58; chan: -18 +58; top: -17 +38 | both, 0f2730af  | top's files of 20:58, final but for run.py, synth.py, rams.py; 33 of 33 and the new kind start passed on the frozen channel (809346c3) |
| tb/hbf_top/synth.py | shared, repository, write, host, dec, die, chan, top: -27 +22 | both, db2a9f38  | top's files of 20:58, final but for run.py, synth.py, rams.py; 33 of 33 and the new kind start passed on the frozen channel (809346c3) |
| tb/hbf_top/tb_hbf_top.sv | shared, repository, write, host, die: -4 +14; read, link, npu: older state, -19 +62; dec: older state, -14 +55; chan: -3 +9; top: -3 +6 | both, 4f60fae8  | chan's patch (tb_patch.py: pins_clk, pins_rst_n) and top's newest version (17:42) on the shared version; one place by hand, both kept |
| tb/hbf_top/test_hbf_rate.py | shared, repository, write, host, dec, die, chan, top: -8 +11; read, link, npu: older state, -40 +45 | both, ecf8cce9  | top's final files of 22:10: rates with blocks of 1,024 pages, 4 of 4 on the frozen channel; its own list of 62 planted bugs (takes the place of my adapted one) |
| tb/hbf_top/test_hbf_top.py | shared, repository, write, host, die, chan: -21 +249; read: -66 +996; link, npu: older state, -65 +997; dec: -58 +696; top: -6 +28 | both, f082c51f  | top's files of 20:58, final but for run.py, synth.py, rams.py; 33 of 33 and the new kind start passed on the frozen channel (809346c3) |

### tb/hbf_wr

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbf_wr/bench_wr.py | shared, repository, host, die, chan: **taken**; read, link, npu: older state, -5 +5; write: -1 +1; dec: older state, -3 +3 | 12703842 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_wr/mutate.py | shared, repository, write, host, die, chan: -2 +2; read, npu: -7 +17; dec: older state, -4 +10 | both, eead6321  | shared version with the places of the layout version (merge/adapt.py) |
| tb/hbf_wr/rd_model.sv | shared, repository, host, die, chan: -19 +30; read, link, npu: older state, -16 +98; write: **taken**; dec: older state, -14 +52 | a2fa1a4c from write | three-way: write and M on b_write, no conflict |
| tb/hbf_wr/ref_wr.py | shared, repository, host, die, chan: **taken**; read, link, npu: older state, -12 +61; write: -4 +4; dec: older state, -12 +53 | 41c94d4a from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_wr/run.py | shared, chan: -6 +26; repository, host, die: older state, -7 +28; read, link, npu: older state, -10 +31; write: -1 +2; dec: older state, -9 +30 | both, 64769a60  | write's bench for the parts of the layout (DAT=1, netlists) and wr's new kind 'places' of 19:31, no conflict |
| tb/hbf_wr/synth.py | shared, repository, write, host, dec, die, chan: **taken**; read: -7 +8 | 7e0aff56 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbf_wr/tb_hbf_wr.sv | shared, repository, host, die, chan: -12 +53; read, link, npu: older state, -20 +67; write: **taken**; dec: older state, -13 +55 | 0b6e5eec from write | three-way: write and M on b_write, no conflict |
| tb/hbf_wr/test_hbf_wr.py | shared, host, die: -3 +3; repository, chan: older state, -3 +23; read, npu: -3 +228; write: -1 +21; link: older state, -4 +229; dec: older state, -2 +184 | both, 04e796e5  | three-way: write and M on b_write, no conflict |
| tb/hbf_wr/test_wr_rate.py | shared, repository, write, host, dec, die, chan: **taken**; read, npu: -1 +2 | e77f0413 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |

### tb/hbm

| file | versions | in the set | decision |
|---|---|---|---|
| tb/hbm/hbm4_pc.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -11 +24 | 90dfb1e3 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/hbm4_phy.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -1 +2 | b45458c2 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/hbm4_pkg.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -0 +15 | 5f1b5ad0 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/hbm4_slice.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -12 +13 | 8ba25c95 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/hbm_model_is_slice.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -2 +27 | 8159efc9 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/mutate.py | shared, repository, write, host, die, chan: **taken**; read: -1 +3; link, npu: older state, -89 +132; dec: -0 +1 | ebb7fe1c from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/run.py | shared, repository, write, host, dec, die, chan: -2 +2; read, link, npu: older state, -15 +26 | both, 4008a038  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/hbm/tb_hbm.sv | shared, repository, host, die, chan: **taken**; read, link, npu: older state, -7 +9; write, dec: -3 +7 | c4735a98 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/tb_hbm_pc.sv | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -2 +3 | 7cfbc755 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/test_ctrl.py | shared, repository, host, die, chan: **taken**; read, link, npu: older state, -0 +55; write: -1 +2; dec: older state, -0 +35 | ea194745 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/x_start.py | shared, host, die: **taken**; repository, chan: older state, -4 +5; write: -5 +6 | 058f737b from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |
| tb/hbm/x_start.sv | shared, repository, host, die, chan: **taken**; write: -1 +1 | 58566ba2 from shared | shared folder is the newest; the other versions are older states of it (no copy has a line of its own there) |

### tb/link

| file | versions | in the set | decision |
|---|---|---|---|
| tb/link/d2d_model.sv | shared, repository, read, write, host, dec, chan, npu, adapter: -13 +25; link: **taken**; die: older state, -11 +22 | both, 9baa60ac  | link 21:35: adapters of the model start one after the other and the early one fills idle cycles with empty flits (cfg_late, cfg_fill), which shows the dead start; link_lib.py: shared file with the corrected header, only DEFAULT changed |
| tb/link/link_lib.py | shared, repository, write, host, dec, chan: -2 +4; read, npu: older state, -5 +9; link: -3 +5; die: older state, -1 +1; adapter: -11 +14 | both, 5488169a  | link 21:35: adapters of the model start one after the other and the early one fills idle cycles with empty flits (cfg_late, cfg_fill), which shows the dead start; link_lib.py: shared file with the corrected header, only DEFAULT changed |
| tb/link/mutate.py | shared, repository, read, write, host, dec, chan, npu: -10 +71; link: **taken**; die: older state, -0 +1; adapter: -58 +134 | both, 3a37bdc7  | link 21:35: adapters of the model start one after the other and the early one fills idle cycles with empty flits (cfg_late, cfg_fill), which shows the dead start; link_lib.py: shared file with the corrected header, only DEFAULT changed |
| tb/link/run.py | shared, repository, read, write, host, dec, die, chan, npu: -6 +16; link: -2 +2; adapter: -8 +19 | both, 455630d3  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/link/synth_report.py | shared, repository, write, host, dec, die, chan: **taken**; read, link, npu: older state, -1 +1; adapter: -8 +28 | d75d5ffc from shared | three-way: link and M on b_link, no conflict |
| tb/link/tb_link.sv | shared, repository, read, write, host, dec, chan, npu, adapter: -9 +45; link: **taken**; die: older state, -2 +5 | both, 4ce984a2  | link 21:35: adapters of the model start one after the other and the early one fills idle cycles with empty flits (cfg_late, cfg_fill), which shows the dead start; link_lib.py: shared file with the corrected header, only DEFAULT changed |
| tb/link/tb_link_lanes.sv | shared, repository, read, write, host, dec, chan, npu, adapter: -1 +1; link: **taken**; die: older state, -1 +1 | both, 2d25d07a  | link 21:35: adapters of the model start one after the other and the early one fills idle cycles with empty flits (cfg_late, cfg_fill), which shows the dead start; link_lib.py: shared file with the corrected header, only DEFAULT changed |
| tb/link/test_link.py | shared, repository, read, write, host, dec, chan, npu: -18 +125; link: **taken**; die: older state, -5 +42; adapter: -20 +137 | both, 95235ee4  | link 21:42: the merged file with two more tests (starts, second_session); link has not reported them as passed yet |
| tb/link/test_link_bw.py | shared, repository, read, write, host, dec, die, chan, npu, adapter: -0 +1; link: **taken** | 8c456695 from link | three-way: link and M on b_link, no conflict |

### tb/link_stack

| file | versions | in the set | decision |
|---|---|---|---|
| tb/link_stack/run.sh | repository: older state, -1 +1 | both, 61ec815a  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |

### tb/npu

| file | versions | in the set | decision |
|---|---|---|---|
| tb/npu/run.py | npu: -1 +1 | both, 759bd332  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |

### tb/stage

| file | versions | in the set | decision |
|---|---|---|---|
| tb/stage/lane.sh | shared, repository, write, host, die, chan: -2 +4 | both, f45db4ef  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/stage/run.sh | shared, repository, write, host, die, chan: -2 +2 | both, e0c5d5e6  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/stage/tb_lane.sv | shared, write, host, die, chan: **taken**; repository: older state, -43 +232 | 471ec94f from shared | shared folder is the newest (review 12:42); the repository has an older state |
| tb/stage/tb_stage.sv | shared, repository, write, host, die, chan: -1 +7 | both, d685bf91  | shared file; tile B of the bench now takes words only for a segment that it has, as the real tile does: npu's split circuit shows words as soon as they lie there (its assertion a_pop stopped the runs with the real memory controller) |

### tb/ucie

| file | versions | in the set | decision |
|---|---|---|---|
| tb/ucie/adapter/adapter_lib.py | repository: older state, -2 +3; chan: older state, -2 +20; adapter: **taken** | ab8b239b from adapter | bench of the final adapter (17:21) |
| tb/ucie/adapter/adapter_ref.py | repository: older state, -1 +1; chan: older state, -7 +15; adapter: **taken** | a7506aaa from adapter | bench of the final adapter (17:21) |
| tb/ucie/adapter/d2d_adapter.sv | repository, die, adapter: older state, -1 +3; chan: older state, -0 +4 | both, 238ee8b1  | shared file with the two new ports of link's d2d_model (cfg_late, cfg_fill), without effect here: the kind link of the adapter bench puts this module in the model's place |
| tb/ucie/adapter/link_rules.sv | repository, chan: older state, -5 +6; adapter: **taken** | b44b1306 from adapter | bench of the final adapter (17:21) |
| tb/ucie/adapter/mutate.py | repository: older state, -1 +20; chan: older state, -25 +87; adapter: **taken** | ae47e355 from adapter | adapter's own copy, his bench |
| tb/ucie/adapter/rdi_model.sv | repository, adapter: **taken**; chan: older state, -22 +93 | 60ed0429 from adapter | bench of the final adapter (17:21) |
| tb/ucie/adapter/run.py | repository, adapter: older state, -1 +1; chan: older state, -17 +57 | both, 986337f9  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |
| tb/ucie/adapter/tb_ucie_adapter.sv | repository: older state, -14 +37; chan: older state, -32 +90; adapter: **taken** | 6f8d4486 from adapter | bench of the final adapter (17:21) |
| tb/ucie/adapter/test_ucie_adapter.py | repository: older state, -6 +205; chan: older state, -4 +504; adapter: **taken** | 41a054ea from adapter | adapter's own copy, his bench |

### tb/vec

| file | versions | in the set | decision |
|---|---|---|---|
| tb/vec/mutate.py | shared, repository, write, host, dec, die, chan: -3 +3; read, link, npu: older state, -23 +39 | both, 1c6f366c  | the planted bugs of the owners, file names and texts of the split circuits (merge/adapt_npu.py) |
| tb/vec/run.py | shared, repository, write, host, dec, die, chan: -1 +1; read, link, npu: older state, -1 +4 | both, 4d89a4e7  | the owner's newest file with the names of the parts into which the layout has cut the reader, the staging and the FP4 tile (merge/adapt_lists.py) |

## Circuit files and the layouts made of them

"same": the synthesis reads the same as in the set (comments and assertions do not count). Newest runs first; all runs stand in `results/layouts.md`.

| file | md5 in the set | layouts of the same circuit | layouts of another state (md5) |
|---|---|---|---|
| rtl/attn/attn_exp.sv | 026c176a | attn_group_asap7_1000_cg | - |
| rtl/attn/attn_fifo.sv | f7d53326 | attn_head_asap7_1000_cg | - |
| rtl/attn/attn_group.sv | f42d1214 | - | attn_group_asap7_1000_cg (60faefbd) |
| rtl/attn/attn_head.sv | 87c7566b | - | attn_head_asap7_1000_cg (39c8baf8) |
| rtl/attn/attn_kvbuf.sv | e8f33d1f | attn_head_asap7_1000_cg | - |
| rtl/attn/attn_load.sv | c8751bfa | attn_head_asap7_1000_cg | - |
| rtl/attn/attn_norm.sv | 124f5391 | attn_head_asap7_1000_cg | - |
| rtl/attn/attn_pkg.sv | cb405603 | attn_trunk_asap7_1000_cg, attn_turn_asap7_1000_cg, fp8_row_core_asap7_900_cg_hard, attn_head_asap7_1000_cg, attn_group_asap7_1000_cg | - |
| rtl/attn/attn_seq.sv | 448eb588 | attn_head_asap7_1000_cg | - |
| rtl/attn/attn_yport.sv | 552da403 | attn_head_asap7_1000_cg | - |
| rtl/attn/fp8_dot16.sv | 9cba9110 | fp8_row_core_asap7_900_cg_hard | - |
| rtl/attn/fp8_row_core.sv | 93060c60 | fp8_row_core_asap7_900_cg_hard | - |
| rtl/engine/eng_announce.sv | 3050e4cf | npu_disp_asap7_1000_cg | - |
| rtl/engine/eng_dispatch.sv | c996c010 | npu_disp_asap7_1000_cg | - |
| rtl/engine/eng_fadd.sv | a2837eab | eng_reduce_asap7_900_cg_hard | - |
| rtl/engine/eng_fifo.sv | 81ac1c72 | npu_hbm_end_asap7_1000_cg, npu_disp_asap7_1000_cg, npu_mid_core_asap7_1000_cg, npu_edge_b_asap7_1000_cg, npu_edge_a_asap7_1000_cg, npu_rd_lane_asap7_1000_cg | - |
| rtl/engine/eng_gather.sv | d23a0487 | npu_mid_core_asap7_1000_cg | - |
| rtl/engine/eng_join.sv | 6fb13579 | npu_mid_core_asap7_1000_cg | - |
| rtl/engine/eng_lists.sv | 5e10246c | npu_disp_asap7_1000_cg | - |
| rtl/engine/eng_lots.sv | 572bdb8b | npu_disp_asap7_1000_cg | - |
| rtl/engine/eng_maker.sv | 524aef55 | npu_disp_asap7_1000_cg | - |
| rtl/engine/eng_out.sv | d25deaa2 | npu_mid_core_asap7_1000_cg | - |
| rtl/engine/eng_pkg.sv | fa34c0d4 | eng_reduce_asap7_900_cg_hard, npu_strip_asap7_1000_cg, npu_hbm_end_asap7_1000_cg, npu_disp_asap7_1000_cg, npu_mid_core_asap7_1000_cg, npu_edge_b_asap7_1000_cg, npu_edge_a_asap7_1000_cg | - |
| rtl/engine/eng_ramq.sv | 96c82e75 | eng_reduce_asap7_900_cg_hard, npu_edge_b_asap7_1000_cg, npu_edge_a_asap7_1000_cg | - |
| rtl/engine/eng_reduce.sv | ce6e769c | eng_reduce_asap7_900_cg_hard | - |
| rtl/engine/eng_retire.sv | 46dba08c | npu_disp_asap7_1000_cg | - |
| rtl/engine/eng_root.sv | 2a64bb35 | npu_disp_asap7_1000_cg | - |
| rtl/engine/eng_xnet.sv | 4cbc37be | npu_mid_core_asap7_1000_cg | - |
| rtl/hbf/hbf_adm_rt.sv | bd057039 | hbf_route_asap7_900_cg_hard | - |
| rtl/hbf/hbf_aon.sv | ae2c70f9 | hbf_die_aon_asap7_5000_cg_hard | - |
| rtl/hbf/hbf_base_die_ch.sv | 561fb0ad | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_base_die_ch_asap7_1000_STAGES0_t4 | hbf_base_die_ch_asap7_1000_STAGES0_t3 (a87f03d8), hbf_base_die_ch_asap7_1000_STAGES0_t2 (dfd64774), hbf_base_die_ch_asap7_1000_STAGES0_t1 (0bbe5e78) |
| rtl/hbf/hbf_base_die_fdi.sv | 5d62f96e | hbf_base_die_fdi_asap7_900_cg, hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, npu_link_host_asap7_1000_cg | hbf_base_die_ch_asap7_1000_STAGES0_t1 (a3c65a41) |
| rtl/hbf/hbf_blk.sv | 2b31eb90 | hbf_blk_asap7_1000_cg_v3, hbf_blk_asap7_1000_cg_v4, hbf_blk_asap7_1000_cg_v2 | hbf_blk_asap7_1000_cg (8ddea44c) |
| rtl/hbf/hbf_blk_core.sv | a8eceb2d | hbf_blk_asap7_1000_cg_v3, hbf_blk_asap7_1000_cg_v4, hbf_blk_core_asap7_1000_PL_LG7_blk2, hbf_blk_asap7_1000_cg_v2, hbf_blk_asap7_1000_cg, hbf_blk_core_asap7_1000_PL_LG7_blk | - |
| rtl/hbf/hbf_blk_eng.sv | 01037ce5 | hbf_blk_asap7_1000_cg_v3, hbf_blk_asap7_1000_cg_v2, hbf_blk_asap7_1000_cg, hbf_blk_core_asap7_1000_PL_LG7_blk, hbf_blk_asap7_1000_cg_v4, hbf_blk_core_asap7_1000_PL_LG7_blk2 | hbf_blk_eng_asap7_900_cg_syn (1305df54) |
| rtl/hbf/hbf_blk_look.sv | 5a4d4271 | hbf_blk_asap7_1000_cg_v3, hbf_blk_asap7_1000_cg_v4, hbf_blk_core_asap7_1000_PL_LG7_blk2, hbf_blk_asap7_1000_cg_v2, hbf_blk_asap7_1000_cg, hbf_blk_core_asap7_1000_PL_LG7_blk | hbf_blk_look_asap7_900_cg_syn (fa30ffba) |
| rtl/hbf/hbf_blk_ram.sv | 1d384afe | hbf_blk_asap7_1000_cg_v3, hbf_blk_asap7_1000_cg_v4, hbf_blk_asap7_1000_cg_v2, hbf_blk_asap7_1000_cg | - |
| rtl/hbf/hbf_blk_rdc.sv | 949db1b8 | hbf_blk_asap7_1000_cg_v3, hbf_blk_asap7_1000_cg_v4, hbf_blk_core_asap7_1000_PL_LG7_blk2, hbf_blk_asap7_1000_cg_v2, hbf_blk_asap7_1000_cg, hbf_blk_core_asap7_1000_PL_LG7_blk | hbf_blk_rdc_asap7_900_cg_syn (b8fb8e17) |
| rtl/hbf/hbf_boot.sv | 2a0d4e7d | hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa | - |
| rtl/hbf/hbf_boot_dat.sv | 182f0c8d | hbf_dat_asap7_1000_cg_v4 | - |
| rtl/hbf/hbf_boot_io.sv | 8adab787 | hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa | - |
| rtl/hbf/hbf_boot_pkg.sv | 7204bb61 | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa, hbf_dat_asap7_1000_cg_v4, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_base_die_ch_asap7_1000_STAGES0_t1 | - |
| rtl/hbf/hbf_boot_tab.sv | 006d1014 | hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa | - |
| rtl/hbf/hbf_channel.sv | 4172ebd8 | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_base_die_ch_asap7_1000_STAGES0_t4 | hbf_base_die_ch_asap7_1000_STAGES0_t3 (b7b4adaa), hbf_base_die_ch_asap7_1000_STAGES0_t2 (84d731c6), hbf_base_die_ch_asap7_1000_STAGES0_t1 (99cec605) |
| rtl/hbf/hbf_cmd.sv | 2f098b04 | hbf_dat_asap7_1000_cg_v4, hbf_cmd_asap7_900_cg | hbf_cmd_asap7_1000_PL_LG7_blk (b0a56fda) |
| rtl/hbf/hbf_csr.sv | b4add034 | hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_csr_job.sv | 3f66b286 | hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_csr_pkg.sv | abd6a108 | hbf_sbreg_host_asap7_900_cg, hbf_sbreg_asap7_900_cg, npu_flash_end_asap7_1000_cg, hbf_die_aon_asap7_5000_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_base_die_ch_asap7_1000_STAGES0_t1, hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_csr_regs.sv | de93bde5 | hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_csr_tmr.sv | bdfc7bc7 | hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_dat.sv | 5fa7a3c4 | hbf_dat_asap7_1000_cg_v4 | - |
| rtl/hbf/hbf_die_aon.sv | cb4bf23b | hbf_die_aon_asap7_5000_cg_hard | - |
| rtl/hbf/hbf_die_band.sv | 691184ae | hbf_die_band_asap7_1000_ODD0_hard_v2, hbf_die_band_asap7_1000_ODD1_hard | - |
| rtl/hbf/hbf_die_kit.sv | f1e78689 | hbf_die_pins_asap7_1000_cg_hard | - |
| rtl/hbf/hbf_die_pins.sv | 18eb80df | hbf_die_pins_asap7_1000_cg_hard | - |
| rtl/hbf/hbf_die_pkg.sv | 55fc0fac | hbf_die_band_asap7_1000_ODD0_hard_v2, hbf_die_aon_asap7_5000_cg_hard, hbf_die_band_asap7_1000_ODD1_hard | - |
| rtl/hbf/hbf_ecc_dec.sv | 4e6f1f5f | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_h237, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard | - |
| rtl/hbf/hbf_fifo.sv | 5c348da5 | hbf_die_pins_asap7_1000_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_wr_ctl_asap7_1000_cg_v2_e1, hbf_blk_asap7_1000_cg_v3, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_blk_asap7_1000_cg_v4, hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa, hbf_dat_asap7_1000_cg_v4, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_dir_asap7_900_cg_hard_v4, hbf_wr_ctl_asap7_1000_cg_v2, hbf_cmd_asap7_900_cg, hbf_mgt_asap7_900_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_blk_core_asap7_1000_PL_LG7_blk2, hbf_route_asap7_900_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3, hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_blk_asap7_1000_cg_v2, hbf_wr_ctl_asap7_1000_cg, hbf_rd_port_asap7_900_PL_LG7_cg_hard, hbf_rd_dir_asap7_900_PL_LG7_cg_hard, hbf_wr_dir_asap7_900_cg_hard, hbf_blk_asap7_1000_cg, hbf_base_die_ch_asap7_1000_STAGES0_t1, hbf_cmd_asap7_1000_PL_LG7_blk, hbf_blk_core_asap7_1000_PL_LG7_blk, hbf_blk_rdc_asap7_900_cg_syn, hbf_blk_eng_asap7_900_cg_syn, hbf_blk_look_asap7_900_cg_syn, hbf_wr_ld_asap7_900_cg_syn, hbf_wr_dir_asap7_900_cg_syn, hbf_wr_ans_asap7_900_cg_syn, hbf_wr_in_asap7_900_cg_syn | - |
| rtl/hbf/hbf_log.sv | c6cc8981 | hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_mgt.sv | aff81ff3 | hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_mgt_pkg.sv | 58ea2015 | hbf_sbreg_host_asap7_900_cg, hbf_sbreg_asap7_900_cg, hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_wr_ctl_asap7_1000_cg_v2_e1, npu_flash_end_asap7_1000_cg, hbf_blk_asap7_1000_cg_v3, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_blk_asap7_1000_cg_v4, hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa, hbf_dat_asap7_1000_cg_v4, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_dir_asap7_900_cg_hard_v4, hbf_wr_ctl_asap7_1000_cg_v2, hbf_cmd_asap7_900_cg, hbf_mgt_asap7_900_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_blk_core_asap7_1000_PL_LG7_blk2, hbf_route_asap7_900_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_blk_asap7_1000_cg_v2, hbf_wr_ctl_asap7_1000_cg, hbf_wr_dir_asap7_900_cg_hard, hbf_blk_asap7_1000_cg, hbf_base_die_ch_asap7_1000_STAGES0_t1, hbf_cmd_asap7_1000_PL_LG7_blk, hbf_blk_core_asap7_1000_PL_LG7_blk, hbf_blk_rdc_asap7_900_cg_syn, hbf_blk_eng_asap7_900_cg_syn, hbf_blk_look_asap7_900_cg_syn, hbf_wr_pln_asap7_900_cg_syn, hbf_wr_ld_asap7_900_cg_syn, hbf_wr_dir_asap7_900_cg_syn, hbf_wr_fw_asap7_900_cg_syn, hbf_wr_ans_asap7_900_cg_syn, hbf_wr_in_asap7_900_cg_syn | - |
| rtl/hbf/hbf_pins.sv | fd29a8bc | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_base_die_ch_asap7_1000_STAGES0_t1 | - |
| rtl/hbf/hbf_pkg.sv | d70f0e53 | hbf_rd_core_asap7_1000_cg_c3, hbf_sbreg_host_asap7_900_cg, hbf_sbreg_asap7_900_cg, hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_wr_ctl_asap7_1000_cg_v2_e1, npu_flash_end_asap7_1000_cg, hbf_blk_asap7_1000_cg_v3, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_blk_asap7_1000_cg_v4, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2, hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa, hbf_dat_asap7_1000_cg_v4, hbf_rd_core_asap7_1000_cg_c2, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_dir_asap7_900_cg_hard_v4, hbf_wr_ctl_asap7_1000_cg_v2, hbf_die_aon_asap7_5000_cg_hard, hbf_cmd_asap7_900_cg, hbf_mgt_asap7_900_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_blk_core_asap7_1000_PL_LG7_blk2, hbf_route_asap7_900_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1, hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3, hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_blk_asap7_1000_cg_v2, hbf_wr_ctl_asap7_1000_cg, hbf_rd_port_asap7_900_PL_LG7_cg_hard, hbf_rd_dir_asap7_900_PL_LG7_cg_hard, hbf_wr_dir_asap7_900_cg_hard, hbf_blk_asap7_1000_cg, hbf_base_die_ch_asap7_1000_STAGES0_t1, hbf_cmd_asap7_1000_PL_LG7_blk, hbf_blk_core_asap7_1000_PL_LG7_blk, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_h237, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard, hbf_blk_rdc_asap7_900_cg_syn, hbf_blk_eng_asap7_900_cg_syn, hbf_blk_look_asap7_900_cg_syn, hbf_wr_pln_asap7_900_cg_syn, hbf_wr_ld_asap7_900_cg_syn, hbf_wr_dir_asap7_900_cg_syn, hbf_wr_fw_asap7_900_cg_syn, hbf_wr_ans_asap7_900_cg_syn, hbf_wr_in_asap7_900_cg_syn | - |
| rtl/hbf/hbf_rd_core.sv | 48d1bf89 | hbf_rd_core_asap7_1000_cg_c3, hbf_rd_core_asap7_1000_cg_c2 | - |
| rtl/hbf/hbf_rd_dir.sv | 787c9aa8 | hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 | hbf_rd_dir_asap7_900_PL_LG7_cg_hard (4aeab7a8) |
| rtl/hbf/hbf_rd_fill.sv | 78f34fdc | hbf_rd_core_asap7_1000_cg_c3, hbf_rd_core_asap7_1000_cg_c2 | - |
| rtl/hbf/hbf_rd_plane.sv | ef405085 | hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 | hbf_rd_dir_asap7_900_PL_LG7_cg_hard (61cbf50f) |
| rtl/hbf/hbf_rd_port.sv | 13289d48 | hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3 | hbf_rd_port_asap7_900_PL_LG7_cg_hard (34970647) |
| rtl/hbf/hbf_rd_sense.sv | d5d09950 | hbf_rd_core_asap7_1000_cg_c3, hbf_rd_core_asap7_1000_cg_c2 | - |
| rtl/hbf/hbf_rd_xbar.sv | 13feb548 | hbf_rd_core_asap7_1000_cg_c3, hbf_rd_core_asap7_1000_cg_c2 | - |
| rtl/hbf/hbf_route.sv | 234ecfae | hbf_route_asap7_900_cg_hard | - |
| rtl/hbf/hbf_route_join.sv | 9312f1b0 | hbf_route_asap7_900_cg_hard | - |
| rtl/hbf/hbf_route_ord.sv | ad0a38de | hbf_route_asap7_900_cg_hard | - |
| rtl/hbf/hbf_rr.sv | 8a10a616 | hbf_rd_core_asap7_1000_cg_c3, hbf_wr_ctl_asap7_1000_cg_v2_e1, hbf_blk_asap7_1000_cg_v3, hbf_blk_asap7_1000_cg_v4, hbf_dat_asap7_1000_cg_v4, hbf_rd_core_asap7_1000_cg_c2, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_dir_asap7_900_cg_hard_v4, hbf_wr_ctl_asap7_1000_cg_v2, hbf_mgt_asap7_900_cg_hard, hbf_blk_core_asap7_1000_PL_LG7_blk2, hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3, hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3, hbf_blk_asap7_1000_cg_v2, hbf_wr_ctl_asap7_1000_cg, hbf_rd_port_asap7_900_PL_LG7_cg_hard, hbf_rd_dir_asap7_900_PL_LG7_cg_hard, hbf_wr_dir_asap7_900_cg_hard, hbf_blk_asap7_1000_cg, hbf_blk_core_asap7_1000_PL_LG7_blk, hbf_blk_eng_asap7_900_cg_syn, hbf_blk_look_asap7_900_cg_syn, hbf_wr_pln_asap7_900_cg_syn, hbf_wr_dir_asap7_900_cg_syn, hbf_wr_ans_asap7_900_cg_syn, hbf_wr_in_asap7_900_cg_syn | - |
| rtl/hbf/hbf_rst.sv | 174cc16e | hbf_die_aon_asap7_5000_cg_hard | - |
| rtl/hbf/hbf_sbreg.sv | f4a445ae | hbf_sbreg_asap7_900_cg, hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5 | hbf_base_die_ch_asap7_1000_STAGES0_t4 (14c2266d), hbf_base_die_ch_asap7_1000_STAGES0_t3 (14c2266d), hbf_base_die_ch_asap7_1000_STAGES0_t2 (14c2266d), hbf_base_die_ch_asap7_1000_STAGES0_t1 (53b0df17) |
| rtl/hbf/hbf_sbreg_host.sv | 25b019a3 | hbf_sbreg_host_asap7_900_cg, npu_flash_end_asap7_1000_cg | - |
| rtl/hbf/hbf_sbreg_mux.sv | 098476e4 | hbf_sbreg_host_asap7_900_cg, hbf_sbreg_asap7_900_cg, hbf_base_die_ch_asap7_1000_STAGES0_t6, npu_flash_end_asap7_1000_cg, hbf_base_die_ch_asap7_1000_STAGES0_t5 | hbf_base_die_ch_asap7_1000_STAGES0_t4 (a4ddbf11), hbf_base_die_ch_asap7_1000_STAGES0_t3 (330845e1), hbf_base_die_ch_asap7_1000_STAGES0_t2 (330845e1), hbf_base_die_ch_asap7_1000_STAGES0_t1 (9b0597fc) |
| rtl/hbf/hbf_sbreg_pkg.sv | b3339e8c | hbf_sbreg_host_asap7_900_cg, hbf_sbreg_asap7_900_cg, hbf_base_die_ch_asap7_1000_STAGES0_t6, npu_flash_end_asap7_1000_cg, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_die_aon_asap7_5000_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2 | hbf_base_die_ch_asap7_1000_STAGES0_t1 (428cfe31) |
| rtl/hbf/hbf_scr.sv | 4513f2f6 | hbf_rd_core_asap7_1000_cg_c3, hbf_dat_asap7_1000_cg_v4, hbf_rd_core_asap7_1000_cg_c2, hbf_wr_ld_asap7_900_cg_syn | - |
| rtl/hbf/hbf_sync.sv | 06b9618d | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_sync_all_asap7_900, hbf_die_aon_asap7_5000_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2 | hbf_base_die_ch_asap7_1000_STAGES0_t1 (aee8a74f) |
| rtl/hbf/hbf_sync_bus.sv | 5958db17 | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_sync_all_asap7_900, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_base_die_ch_asap7_1000_STAGES0_t1 | - |
| rtl/hbf/hbf_sync_iso.sv | 910e0a4c | hbf_sbreg_host_asap7_900_cg, hbf_sbreg_asap7_900_cg, hbf_base_die_fdi_asap7_900_cg, hbf_base_die_ch_asap7_1000_STAGES0_t6, npu_flash_end_asap7_1000_cg, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_sync_all_asap7_900, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, npu_link_host_asap7_1000_cg, hbf_base_die_ch_asap7_1000_STAGES0_t1 | - |
| rtl/hbf/hbf_sync_req.sv | 705439bc | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_sync_all_asap7_900, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_base_die_ch_asap7_1000_STAGES0_t1 | - |
| rtl/hbf/hbf_sync_rst.sv | 0a6615a0 | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_sync_all_asap7_900, hbf_die_aon_asap7_5000_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2 | hbf_base_die_ch_asap7_1000_STAGES0_t1 (4f2fa696) |
| rtl/hbf/hbf_tap.sv | 74545377 | hbf_route_asap7_900_cg_hard | - |
| rtl/hbf/hbf_therm.sv | 3e425b14 | hbf_mgt_asap7_900_cg_hard | - |
| rtl/hbf/hbf_way.sv | f948a0b1 | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_dat_asap7_1000_cg_v4, hbf_mgt_asap7_900_cg_hard | hbf_base_die_ch_asap7_1000_STAGES0_t1 (66616a2d) |
| rtl/hbf/hbf_wr_ans.sv | 3816eea1 | hbf_wr_ctl_asap7_1000_cg_v2_e1, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_ctl_asap7_1000_cg_v2 | hbf_wr_ctl_asap7_1000_cg (a63dd1e8), hbf_wr_ans_asap7_900_cg_syn (a63dd1e8) |
| rtl/hbf/hbf_wr_ctl.sv | 4f76f5e1 | hbf_wr_ctl_asap7_1000_cg_v2_e1, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_ctl_asap7_1000_cg_v2 | hbf_wr_ctl_asap7_1000_cg (42bf520a) |
| rtl/hbf/hbf_wr_dat.sv | e88cd3bc | hbf_dat_asap7_1000_cg_v4 | - |
| rtl/hbf/hbf_wr_dir.sv | 99b59a0b | hbf_wr_dir_asap7_900_cg_hard_v4 | hbf_wr_dir_asap7_900_cg_hard (3f0972e9), hbf_wr_dir_asap7_900_cg_syn (3f0972e9) |
| rtl/hbf/hbf_wr_fw.sv | 3370a5cb | hbf_dat_asap7_1000_cg_v4 | hbf_wr_fw_asap7_900_cg_syn (661d5fa4) |
| rtl/hbf/hbf_wr_in.sv | f837beb3 | hbf_wr_ctl_asap7_1000_cg_v2_e1, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_ctl_asap7_1000_cg_v2 | hbf_wr_ctl_asap7_1000_cg (5075fb0d), hbf_wr_in_asap7_900_cg_syn (5075fb0d) |
| rtl/hbf/hbf_wr_ld.sv | 90eddafc | hbf_dat_asap7_1000_cg_v4 | hbf_wr_ld_asap7_900_cg_syn (3a38ed89) |
| rtl/hbf/hbf_wr_pkg.sv | 487d0dbd | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_wr_ctl_asap7_1000_cg_v2_e1, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_dat_asap7_1000_cg_v4, hbf_wr_ctl_asap7_1000_cg_v3, hbf_wr_dir_asap7_900_cg_hard_v4, hbf_wr_ctl_asap7_1000_cg_v2, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_wr_ctl_asap7_1000_cg, hbf_wr_dir_asap7_900_cg_hard, hbf_base_die_ch_asap7_1000_STAGES0_t1, hbf_wr_pln_asap7_900_cg_syn, hbf_wr_ld_asap7_900_cg_syn, hbf_wr_dir_asap7_900_cg_syn, hbf_wr_fw_asap7_900_cg_syn, hbf_wr_ans_asap7_900_cg_syn, hbf_wr_in_asap7_900_cg_syn | - |
| rtl/hbf/hbf_wr_pln.sv | 7cd02147 | hbf_dat_asap7_1000_cg_v4 | hbf_wr_pln_asap7_900_cg_syn (78a9773c) |
| rtl/hbf/hbf_wr_way.sv | 5dcded93 | hbf_base_die_ch_asap7_1000_STAGES0_t6, hbf_base_die_ch_asap7_1000_STAGES0_t5, hbf_base_die_ch_asap7_1000_STAGES0_t4, hbf_base_die_ch_asap7_1000_STAGES0_t3, hbf_base_die_ch_asap7_1000_STAGES0_t2, hbf_base_die_ch_asap7_1000_STAGES0_t1 | - |
| rtl/hbf_ecc/bch_code_pkg.sv | 280aef4a | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2, hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa, hbf_dat_asap7_1000_cg_v4, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_h237, hbf_ecc_dec_asap7_900_TAG_W7_cg_hard, hbf_wr_ld_asap7_900_cg_syn | - |
| rtl/hbf_ecc/bch_dec.sv | 2d9fc2ab | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2 | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1 (29bf8ae2), hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_h237 (3748bc48), hbf_ecc_dec_asap7_900_TAG_W7_cg_hard (3748bc48) |
| rtl/hbf_ecc/bch_dec_seq.sv | 83bf85da | hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa | - |
| rtl/hbf_ecc/bch_enc.sv | 6d23ecbb | hbf_boot_asap7_900_cg_hard, hbf_boot_asap7_900_cg_hard_nofa, hbf_dat_asap7_1000_cg_v4, hbf_wr_ld_asap7_900_cg_syn | - |
| rtl/hbf_ecc/bch_root.sv | 5410d1d3 | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2 | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1 (90bb8f79) |
| rtl/hbf_rd_lane_ctl.sv | 53adcee2 | npu_rd_lane_asap7_1000_cg | hbf_rd_lane_ctl_asap7_900_cg_syn (5530d568) |
| rtl/hbf_rd_lane_dp.sv | 14d813c5 | npu_rd_lane_asap7_1000_cg | - |
| rtl/link/hbf_link_cfg.sv | 7bfe3c07 | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18, npu_link_host_asap7_1000_cg | hbf_link_dev_asap7_1000_RX_W168_cg_d17 (9c0aa722), hbf_link_ctl_asap7_900_cg_syn (7bc022cb) |
| rtl/link/hbf_link_ctl.sv | b94543f9 | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18 | hbf_link_dev_asap7_1000_RX_W168_cg_d17 (84107956), hbf_link_ctl_asap7_900_cg_syn (bf59ecd1) |
| rtl/link/hbf_link_dev.sv | 48ef54e9 | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18, hbf_link_dev_asap7_1000_RX_W168_cg_d17 | - |
| rtl/link/hbf_link_fifo.sv | 8c0a30aa | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18, hbf_link_dev_asap7_1000_RX_W168_cg_d17, hbf_link_rx_asap7_900_cg_syn | - |
| rtl/link/hbf_link_give.sv | b6396e38 | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18, hbf_link_dev_asap7_1000_RX_W168_cg_d17 | - |
| rtl/link/hbf_link_rx.sv | 37ed890f | hbf_link_dev_asap7_1000_RX_W168_cg_d19 | hbf_link_dev_asap7_1000_RX_W168_cg_d18 (fb45e7cc), hbf_link_dev_asap7_1000_RX_W168_cg_d17 (f9f21a24), hbf_link_rx_asap7_900_cg_syn (7535eb5b) |
| rtl/link/hbf_link_rxq.sv | e92fcd54 | hbf_link_dev_asap7_1000_RX_W168_cg_d19 | hbf_link_dev_asap7_1000_RX_W168_cg_d18 (e2cae0c0), hbf_link_dev_asap7_1000_RX_W168_cg_d17 (e2cae0c0), hbf_link_rx_asap7_900_cg_syn (6089907f) |
| rtl/link/hbf_link_rxw.sv | 5a64017a | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18, hbf_link_dev_asap7_1000_RX_W168_cg_d17, hbf_link_rx_asap7_900_cg_syn | - |
| rtl/link/hbf_link_slice.sv | 626643c7 | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18, hbf_link_dev_asap7_1000_RX_W168_cg_d17, npu_link_host_asap7_1000_cg, hbf_link_ctl_asap7_900_cg_syn, hbf_link_tx_asap7_900_cg_syn | - |
| rtl/link/hbf_link_tx.sv | ba21521e | hbf_link_dev_asap7_1000_RX_W168_cg_d19, hbf_link_dev_asap7_1000_RX_W168_cg_d18, hbf_link_dev_asap7_1000_RX_W168_cg_d17 | hbf_link_tx_asap7_900_cg_syn (206fa906) |
| rtl/link/npu_host.sv | b051a32d | npu_link_host_asap7_1000_cg | - |
| rtl/link/npu_host_ctl.sv | b136eeee | npu_link_host_asap7_1000_cg | - |
| rtl/link/npu_host_give.sv | 19198fca | npu_link_host_asap7_1000_cg | - |
| rtl/link/npu_host_rx.sv | d3bf79f7 | npu_link_host_asap7_1000_cg | - |
| rtl/link/npu_host_tx.sv | bb007d16 | npu_link_host_asap7_1000_cg | - |
| rtl/link/npu_host_wr.sv | a4c2fa4d | npu_link_host_asap7_1000_cg | - |
| rtl/link/npu_link_csr.sv | bf2d7246 | npu_flash_end_asap7_1000_cg | - |
| rtl/link/npu_link_events.sv | f8bb4fba | npu_link_host_asap7_1000_cg | - |
| rtl/link/npu_link_host.sv | 1b9cc274 | npu_link_host_asap7_1000_cg | - |
| rtl/npu/npu_act_seg.sv | fc7d26d2 | npu_act_seg_asap7_1000_cg | - |
| rtl/npu/npu_disp.sv | c9d77485 | npu_disp_asap7_1000_cg | - |
| rtl/npu/npu_edge_a.sv | aa10ef20 | npu_edge_a_asap7_1000_cg | - |
| rtl/npu/npu_edge_b.sv | 1df79c25 | npu_edge_b_asap7_1000_cg | - |
| rtl/npu/npu_flash_end.sv | 7dd06870 | npu_flash_end_asap7_1000_cg | - |
| rtl/npu/npu_hbm_end.sv | ced31fca | npu_hbm_end_asap7_1000_cg | - |
| rtl/npu/npu_kit.sv | 28e17d3a | npu_spine_asap7_1000_cg, attn_spine_asap7_1000_cg, attn_trunk_asap7_1000_cg | - |
| rtl/npu/npu_link_tx.sv | 70ecf74d | npu_hbm_end_asap7_1000_cg, npu_mid_core_asap7_1000_cg, npu_edge_b_asap7_1000_cg, npu_rd_lane_asap7_1000_cg | - |
| rtl/npu/npu_mid_core.sv | 28bf403b | npu_mid_core_asap7_1000_cg | - |
| rtl/npu/npu_rd_core.sv | 2ccde340 | npu_flash_end_asap7_1000_cg | - |
| rtl/npu/npu_rd_lane.sv | d7ea8bef | npu_rd_lane_asap7_1000_cg | - |
| rtl/npu/npu_results.sv | ac270763 | npu_edge_b_asap7_1000_cg, npu_edge_a_asap7_1000_cg | - |
| rtl/npu/npu_spine.sv | 77145567 | npu_spine_asap7_1000_cg | - |
| rtl/npu/npu_strip.sv | a9d40b1c | npu_strip_asap7_1000_cg | - |
| rtl/npu_ramfifo.sv | 6c542c6e | npu_hbm_end_asap7_1000_cg, npu_edge_b_asap7_1000_cg, npu_edge_a_asap7_1000_cg | - |
| rtl/pe_group_fp4.sv | 5e40126f | pe_group_fp4_asap7_1000_v2 | - |
| rtl/pe_row_fp4.sv | 83c4d8b7 | pe_row_fp4_asap7_800_cg_hard_v2 | - |
| rtl/ucie/ucie_adapter.sv | aec6b7e2 | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | - |
| rtl/ucie/ucie_adapter_lsm.sv | 3172a28a | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | - |
| rtl/ucie/ucie_adapter_pkg.sv | d1f06573 | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | - |
| rtl/ucie/ucie_adapter_rx.sv | b434a51c | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | - |
| rtl/ucie/ucie_adapter_sb.sv | 1b3e5de1 | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | - |
| rtl/ucie/ucie_adapter_tx.sv | d1773439 | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | - |
| rtl/ucie/ucie_adapter_wrap.sv | cdb9b7bd | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | - |
| rtl/vec/block_topk.sv | cfbf2c01 | block_topk_asap7_900_cg_hard | - |
| rtl/vec/fp4_quant.sv | dab483db | norm_rope_unit_asap7_1000_cg, npu_mid_core_asap7_1000_cg | - |
| rtl/vec/norm_rope_q8.sv | 16bbd9bc | norm_rope_unit_asap7_1000_cg | - |
| rtl/vec/norm_rope_unit.sv | 053e7af8 | norm_rope_unit_asap7_1000_cg | - |
| rtl/vec/rope_angles.sv | 33af3aa6 | norm_rope_unit_asap7_1000_cg | - |
| rtl/vec/router_top4.sv | 365b7764 | router_top4_asap7_900_cg_hard | - |
| rtl/vec/swiglu_lane.sv | 98713839 | swiglu_lane_asap7_900_cg_hard | - |
| rtl/vec/swiglu_q4.sv | 581efbf3 | npu_mid_core_asap7_1000_cg | - |
| rtl/vec/vec_e4m3.sv | f196da0c | norm_rope_unit_asap7_1000_cg | - |
| rtl/vec/vec_fix2f.sv | 1c3071b3 | router_top4_asap7_900_cg_hard, swiglu_lane_asap7_900_cg_hard, norm_rope_unit_asap7_1000_cg, npu_mid_core_asap7_1000_cg | - |
| rtl/vec/vec_queue.sv | fdb6620a | block_topk_asap7_900_cg_hard, router_top4_asap7_900_cg_hard, eng_reduce_asap7_900_cg_hard, norm_rope_unit_asap7_1000_cg, npu_disp_asap7_1000_cg, npu_mid_core_asap7_1000_cg | - |
| rtl/vec/vec_rsqrt.sv | 9afa9cfe | norm_rope_unit_asap7_1000_cg | - |
| rtl/vec/vec_score16.sv | 85464f75 | block_topk_asap7_900_cg_hard | - |
| rtl/vec/vec_sigmoid.sv | f125f225 | router_top4_asap7_900_cg_hard, swiglu_lane_asap7_900_cg_hard | - |
| rtl/vec/vec_silu.sv | c462de47 | swiglu_lane_asap7_900_cg_hard | - |
| rtl/vec/vec_tables.sv | 8b46d612 | router_top4_asap7_900_cg_hard, swiglu_lane_asap7_900_cg_hard, norm_rope_unit_asap7_1000_cg | - |
| rtl/weight_stage_ctl.sv | c33b90df | weight_stage_ctl_asap7_900_cg_hard | weight_stage_ctl_asap7_900_PART_LG7TAG_W4XA_W12HM_W24_cg_syn (190efcc8) |

Circuit files that no layout has read: rtl/attn/attn_tile.sv d1d2f713, rtl/engine/eng_channel.sv 27c3e0e2, rtl/engine/expert_engine.sv 4f602ab0, rtl/hbf/hbf_base_die.sv 68597c01, rtl/hbf/hbf_die_chain.sv 096f7516, rtl/hbf/hbf_ram_bw.sv 95ecd071, rtl/hbf/hbf_wr_core.sv bcb98899, rtl/hbf_rd_lane.sv 2adb0086, rtl/hbm/hbm_cols.sv 8e336f63, rtl/hbm/hbm_ctrl.sv 6950ccd6, rtl/hbm/hbm_ctrl_ram.sv 7bba8a74, rtl/hbm/hbm_front.sv 19f75c73, rtl/hbm/hbm_pkg.sv f5e65527, rtl/hbm/hbm_ret.sv aa0f99d5, rtl/hbm/hbm_rows.sv 186e575f, rtl/link/hbf_link_core.sv 35f1ffa1, rtl/link/hbf_link_host.sv d6a0ea36, rtl/link/synth/aou_tpsram_edge.sv 3101020b, rtl/m4_slice.sv 747f5482, rtl/mac_tile.sv d8350035, rtl/mac_tile_fp4.sv 5b94173b, rtl/npu/npu_channel.sv 67c3cf0e, rtl/npu_hbf_slice.sv 7f3465f0, rtl/pe_row.sv 5df344ce, rtl/ram_1r1w.sv 010e5463, rtl/ucie/ucie_logphy.sv f8197a87, rtl/ucie/ucie_logphy_align.sv 26893038, rtl/ucie/ucie_logphy_ltsm.sv 29b111fa, rtl/ucie/ucie_logphy_rx.sv af130718, rtl/ucie/ucie_logphy_syn.sv be04d3fc, rtl/ucie/ucie_logphy_tx.sv aae01dfe, rtl/ucie/ucie_phy_pkg.sv 53525247, rtl/ucie/ucie_sideband_rx.sv 37906725, rtl/ucie/ucie_sideband_tx.sv de974c62, rtl/vec/expert_lists.sv 1d5460c2, rtl/vec/router_unit.sv 772a81b9, rtl/weight_stage.sv 7a07e472.

## Stored results whose circuits have changed

From `rules/rerun.py --list` on the set (114 rows of 60 files). "older": the files behind the row have changed; "unknown": nobody wrote down on which files it ran. Every row can be repeated with `python rules/rerun.py --run <file name>`; the full list with the commands stands in `results/old_rows.txt`. 15 stored results ran on the files of today, 114 on which something hangs did not; 10 of these cannot be repeated as they stand known times add up to about 11.9 h on one core, without the builds; 22 have no time.

| what hangs on it | file | rows | state | time on one core | values |
|---|---|---|---|---|---|
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_MEM_LG21_3us_v41f_seq1.json | 1 | unknown | about 2 min | wrong_ds, ds_gap_n3_read |
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_now_v41f.json | 1 | older | about 7 min | ds_gap_now, wrong_ds_now |
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_now_m4.json | 1 | older | about 8 min | gap_now, wrong_now |
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_MEM_LG21_3us_seq1.json | 1 | unknown | about 8 min | wrong, gap_n3_read |
| stands between a requirement and `confirmed` | link_slice.json | 1 | unknown | the bench that wrote it is not in the repository | npu_ucie, npu_ucie_rel, npu_ucie_rel3, npu_ucie_256 |
| decides a requirement that is conditional | whole_step.json | 1 | unknown | unknown | life, life_pub, life_ds, life_pub_ds, life_hot and 3 more |
| decides a requirement that is conditional | attention_gap.json | 1 | older | unknown | gap_all_off, gap_all_on, ds_gap_all_off, ds_gap_all_on, pin_third_all and 3 more |
| decides a requirement that is conditional | link_stack.json | 1 | older | unknown | mod16, mod16_n3, mod12, mod8, mod16_sg2 and 1 more |
| decides a requirement that is conditional | bandwidth_BANK_LG5_base_3us.json | 1 | older | unknown | ch_n3, ch_n4, stack_n3 |
| decides a requirement that is conditional | m4_ROWS2_BANK_LG2_HA_W17_blk.json | 1 | older | about 8 min | ch_nblk_m4, stack_nblk_m4 |
| decides a requirement that is conditional | m4_ROWS2_HA_W18_PART_LG7_slots7.json | 1 | unknown | about 10 min | gap_on45_full, ds_gap_on45_full |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_first.json | 1 | older | about 14 min | rule_on, gap_first |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_gap_b.json | 1 | older | about 28 min | gap_on45, gap_on50 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_gap_a.json | 1 | older | about 32 min | gap_off, gap_on |
| decides a requirement that is conditional | bandwidth_BANK_LG5_skh_2us.json | 1 | older | unknown | ch_n2, stack_n2 |
| decides a requirement that is conditional | hbf_top_rates.json | 2 | unknown | unknown | full_n2, full_64, full_regs |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_skew_c.json | 1 | older | about 6 min | skew_nil |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_skew_a.json | 1 | older | about 6 min | skew_2 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_skew_b.json | 1 | older | about 6 min | skew_4 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_first_big.json | 1 | older | about 6 min | gap_first_big |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_3us_seq0.json | 1 | unknown | about 9 min | gap_n3_expert |
| decides a requirement that is conditional | hbf_m4_channel.json | 1 | older | 9 min | gap_real_read |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_base3.json | 1 | older | about 9 min | gap_on_n3 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_res_v41f_half.json | 1 | older | about 11 min | pin_half |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_m4.json | 1 | older | about 12 min | open_minimax |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_glm5.json | 1 | older | about 13 min | open_glm5 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_v41f.json | 1 | older | about 13 min | open_v41flash |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_k2.json | 1 | older | about 13 min | open_k2 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_v4pro.json | 1 | older | about 13 min | open_v4pro |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_v4flash.json | 1 | older | about 13 min | open_v4flash |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_k3.json | 1 | older | about 14 min | open_k3 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_gptoss.json | 1 | older | about 14 min | open_gptoss |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_qwen35.json | 1 | older | about 14 min | open_qwen35 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_res_v41f.json | 1 | older | about 19 min | pin_third |
| decides a requirement that is conditional | bandwidth_BANK_LG4_skh_3us.json | 1 | older | unknown | ch_n3x64 |
| decides a requirement that is conditional | bandwidth_BANK_LG2_blk.json | 1 | older | unknown | ch_nblk |
| decides a requirement that is conditional | bandwidth_BANK_LG2_blk_serial.json | 1 | older | unknown | ch_nblk_serial |
| decides a requirement that is conditional | bandwidth_BANK_LG5_skh_20us.json | 1 | older | unknown | ch_nslc |
| decides a requirement that is conditional | hbf_read_bandwidth.json | 2 | older | unknown | die_n2, die_n3 |
| decides a requirement that is conditional | layout.json | 1 | unknown | the command is only a form: this layout has no line of its own | fp4_7_ss, fp4_7_tt_run |
| belongs to a requirement that is missed or open | explore.json | 1 | unknown | unknown | step294, ds_util294, ds_step294, pin_m4_user, pin_ds_user and 2 more |
| belongs to a requirement that is missed or open | m4_ROWS2_HA_W17_v41f.json | 1 | older | about 32 min | ds_gap_off, ds_gap_on, ds_gap_on45 |
| belongs to a requirement that is missed or open | heat.json | 1 | unknown | unknown | heat_limit_own, heat_limit_105, heat_limit_8 |
| belongs to a requirement that is missed or open | layout.json | 8 | older, unknown | the command is only a form: this layout has no line of its own + the command is only a form: this layout has no line of its own + the command is only a form: this layout has no line of its own + ... | fp4_7_tt, fp4_7_ss_wip, fp4_7_slow, fp8_7_tt, fp8_7_slow and 6 more |
| belongs to a requirement that is missed or open | m4_ROWS2_HA_W17_MEM_LG21_3us_v41f_seq0.json | 1 | unknown | about 3 min | ds_gap_n3_expert |
| belongs to a requirement that is missed or open | attn_performance.json | 1 | older | unknown | fp8_fit |
| belongs to a requirement that is missed or open | ppa.json | 1 | unknown | flow/ppa.py is not in the repository | base_tt, base_ss, base_watt |
| only tests of rules, statements and findings | hbf_wr_tests.json | 1 | older | about 8 min | one_page, singles, all_planes, at_once, fields and 3 more |
| only tests of rules, statements and findings | ucie_adapter_tests.json | 3 | older | unknown | reference, bring_up, late_answer, old_answer, gapless and 11 more |
| only tests of rules, statements and findings | hbf_read_tests.json | 2 | older | about 16 min + about 34 s | pages, single_reads_outstanding, mixed, mixed_fast, shared and 4 more |
| only tests of rules, statements and findings | hbf_csr_tests.json | 6 | older | about 2 min + about 6 min + about 2 min + ... | unknown, erase, erase_and_reset, remap, exchange_waits_for_reads and 29 more |
| only tests of rules, statements and findings | hbf_boot_tests.json | 4 | older | about 38 min + about 28 min + about 9 min + ... | life_1, damage, levels, last_pair, half_a_stop and 9 more |
| only tests of rules, statements and findings | hbf_blk_tests.json | 4 | older | about 78 s + about 4 min + about 5 s + ... | one_by_one, traffic, resets, walk_and_bitmap, questions and 4 more |
| only tests of rules, statements and findings | lasting.json | 1 | unknown | unknown | chain_twelve_m4, chain_twelve_ds |
| only tests of rules, statements and findings | m4_ROWS32_v41f_roof.json | 1 | older | about 43 s | roof32_ds |
| only tests of rules, statements and findings | hbf_top_tests.json | 31 | older | about 71 s + about 84 s + about 2 min + ... | unfinished, batch_wait, all_fail, erase_under_reads, first_start and 26 more |
| only tests of rules, statements and findings | m4_ROWS32_roof.json | 1 | older | about 2 min | roof32 |
| only tests of rules, statements and findings | m4_ROWS2_HA_W17_res_v41f_none.json | 1 | older | about 3 min | pin_none |
| only tests of rules, statements and findings | m4_ROWS2_HA_W18_PART_LG6_slots6.json | 1 | unknown | about 11 min | gap_on45_64 |
| only tests of rules, statements and findings | m4_ROWS2_HA_W17_first_oldrule.json | 1 | older | about 22 min | rule_off |
| only tests of rules, statements and findings | bandwidth_BANK_LG4.json | 1 | older | unknown | stack_old |

