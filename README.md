# Layout databases: go on from here

State of 26 December 2026, 14:18 UTC. This branch has no common history with `main`; it holds only the OpenROAD databases of the layout runs, one archive per block, two for `hbf_mgt`, `npu_disp`, `hbf_die_pins` and `attn_turn` (60 archives, 910 MB).
Circuits, scripts, results, finished GDS and pictures are in the branch [`main`](../../tree/main); start with its [HANDOVER.md](../../blob/main/HANDOVER.md).

7 nm (ASAP7, a predictive kit that nobody can manufacture). OpenROAD of the image named in HANDOVER.md, section 3. Another version may refuse the databases.

## Use

In a clone of `main`:

```bash
git fetch origin layout-databases
git worktree add ../layout-databases origin/layout-databases
mkdir -p lay/runs
for f in ../layout-databases/hbf_boot_asap7_900_cg_hard.tar.xz; do tar -xJf $f -C lay/runs; done      # or *_asap7_*.tar.xz for all: 6 GB
find lay -path lay/runs -prune -o -type f \( -path '*rams*' -o -path '*/outl/*' \) -exec touch -d 2026-12-24 {} +      # without it make begins again at the synthesis, see below
setsid nohup python3 -u flow/lay.py daemon >> lay/daemon.log 2>&1 &                                   # goes on with every run that waits
```

- **The daemon starts every waiting job**, also those whose archive is not unpacked: these begin with their synthesis. One run alone, without the daemon:

```bash
python3 -B -c 'import sys, json; sys.path.insert(0, "flow"); import lay; lay.start(json.loads((lay.JOBS / "<run>.json").read_text()))'
cat lay/runs/<run>/state                                                                             # the step it is in, "done" at the end
```

- **The line with `touch` is needed in a fresh clone**: there the files of memories and outlines are newer than the databases, so `make` begins again at the synthesis instead of going on from the stored stage (seen with `make -n` on `npu_edge_b`; blocks without memories, like `attn_trunk`, go on without it).
- **Which run to take first, with the exact commands: [docs/handover/waiting.md](../../blob/main/docs/handover/waiting.md).** Its helper `unpack` does both lines above.
- **`attn_trunk`: do not go on from its archive and do not use its layout.** All 53 of its result outputs are inverted, from the clock tree on (a fault of our script `flow/npu_plan.tcl`, repaired in `main` on 26 December). Begin it again from the synthesis with today's `main`.
- **Do not route these as they are, their wires find no room** (asked with the global router on 26 December): `npu_act_seg`, `npu_hbm_end`, `npu_edge_b`, `hbf_dat`, and probably `npu_edge_a`. `bash flow/room.sh <run>` in `main` asks a stored clock tree before its routing.
- Tried on 26 December 2026 in an empty folder with `attn_trunk`: it was in its routing after 20 seconds and finished without a routing violation seven minutes later.
- Where the stage is "global routing", `5_1_grt.odb` is there as well and the detailed routing comes next.
- A run that waits holds `quick.done` and `results/asap7/<block>/base/4_cts.odb` (cells placed, clock tree built). The queue finds it by its job file `lay/jobs/<run>.json` in `main` and starts at the routing. Runs without an unpacked archive start from the synthesis.
- Databases of steps that are over (synthesis, floor plan, placement) are empty files with their old times: `make` sees nothing to repeat. Who wants to change the floor plan starts afresh: `python3 flow/lay.py again <run> --src .`
- Finished runs hold `6_final.odb`, the netlists, reports, views and proofs. Their extracted wires (`6_final.spef`) are left out; the step `signoff` makes them again (`python3 flow/lay.py redo <run> --steps signoff`).
- A block that has others as macros needs their finished runs unpacked too (`MACROS` in its job file). Most archives of finished runs hold no GDS (it is in `gds/` of `main`), and those of `hbf_sbreg_host`, `eng_reduce`, `router_top4`, `hbf_boot`, `block_topk`, `attn_head`, `norm_rope_unit`, `attn_spine`, `hbf_route` and `pe_row_fp4` no file `state`: the queue would route them once more. The helper `macro` of the page above takes care of both.
- **Eight stored runs, if you route them from here, need one more step behind their routing** (a run that starts with a new floor plan does not), because some straps of their supply grid end 11 nm too early: `hbf_rd_core`, `mac_tile_fp4_core`, `ucie_adapter_wrap`, `npu_mid_core`, `npu_flash_end`, `npu_edge_a`, `npu_edge_b`, `attn_group`. When such a run is done: `python3 flow/lay.py ends <run>`. It makes these straps longer in the finished layout, moves no cell and no signal, and takes minutes ([HANDOVER.md](../../blob/main/HANDOVER.md), section 4, step 3).
- To look at a layout: `openroad -gui`, then `read_db lay/runs/<run>/results/asap7/<block>/base/4_cts.odb`. Pictures of all: [docs/layout_state.md](../../blob/main/docs/layout_state.md).

## Archives

### Base die, one channel (16 of them)

| Block | Stage | Cells | Clock, MHz | Violations at this stage | Archive | MB |
|---|---|---|---|---|---|---|
| `ucie_adapter_wrap` | clock tree | 60,426 | ≈ 1,066 | 44 slow edges | `ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard.tar.xz` | 4.9 |
| `hbf_link_dev` | global routing | 127,542 | ≈ 1,070 | none | `hbf_link_dev_asap7_1000_RX_W168_cg_d19.tar.xz` | 52.4 |
| `hbf_route` | routed | 75,395 | 1,027 / 709 | 0 routing violations; 7 slow edges (4 % at most). One proof against the RTL is still running | `hbf_route_asap7_900_cg_hard.tar.xz` | 74.5 |
| `hbf_rd_core_c3` | clock tree | 157,703 | ≈ 1,017 | 7 slow edges | `hbf_rd_core_asap7_1000_cg_c3.tar.xz` | 13.7 |
| `hbf_wr_ctl` | accepted | 22,927 | 1,164 / 793 | 0 routing violations; 1 slow edge | `hbf_wr_ctl_asap7_1000_cg_v2_e1.tar.xz` | 9.2 |
| `hbf_dat` | clock tree | 98,004 | ≈ 1,082 | global routing: 398 places without room for all wires; 415 slow edges; 2 loads too large | `hbf_dat_asap7_1000_cg_v4.tar.xz` | 8.7 |
| `hbf_blk` | accepted | 30,293 | 1,094 / 738 | 0 routing violations | `hbf_blk_asap7_1000_cg_v3.tar.xz` | 9.5 |
| `hbf_mgt` | accepted | 31,568 | 1,204 / 795 | 0 routing violations. 54 supply straps made longer since; the run before that: `hbf_mgt_asap7_900_cg_hard.tar.xz` | `hbf_mgt_asap7_900_cg_hard_e1.tar.xz` | 13.8 |
| `hbf_boot` | accepted | 40,715 | 1,014 / 669 | 0 routing violations | `hbf_boot_asap7_900_cg_hard.tar.xz` | 33.3 |
| `hbf_cmd` | accepted | 15,546 | 1,826 / 1,188 | 0 routing violations | `hbf_cmd_asap7_900_cg.tar.xz` | 8.2 |
| `hbf_sbreg` | accepted | 6,861 | 1,626 / 1,099 | 0 routing violations | `hbf_sbreg_asap7_900_cg.tar.xz` | 4.6 |
| `hbf_base_die_ch` | clock tree | 75,346 | ≈ 865 | set-up -137 ps in 6 paths | `hbf_base_die_ch_asap7_1000_STAGES0_t5.tar.xz` | 8.4 |

### Base die, inside the read core and the data path

| Block | Stage | Cells | Clock, MHz | Violations at this stage | Archive | MB |
|---|---|---|---|---|---|---|
| `hbf_rd_port` | accepted | 42,707 | 1,103 / 734 | 0 routing violations | `hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3.tar.xz` | 17.5 |
| `hbf_rd_dir` | accepted | 28,098 | 1,203 / 793 | 0 routing violations | `hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3.tar.xz` | 12.7 |
| `hbf_ecc_dec` | accepted | 83,780 | 1,039 / 690 | 0 routing violations | `hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2.tar.xz` | 29.8 |
| `hbf_wr_dir` | accepted | 41,558 | 1,261 / 841 | 0 routing violations | `hbf_wr_dir_asap7_900_cg_hard_v4.tar.xz` | 20.2 |
| `hbf_sync_all` | accepted | 1,374 | 3,270 / 2,226 | 0 routing violations | `hbf_sync_all_asap7_900.tar.xz` | 1.8 |

### Base die, level of the die

| Block | Stage | Cells | Clock, MHz | Violations at this stage | Archive | MB |
|---|---|---|---|---|---|---|
| `hbf_die_band0` | routed | 54,222 | ≈ 1,127 | 0 routing violations; set-up -308 ps at the pins | `hbf_die_band_asap7_1000_ODD0_hard_v2.tar.xz` | 34.3 |
| `hbf_die_band1` | clock tree | 53,963 | ≈ 1,028 | none | `hbf_die_band_asap7_1000_ODD1_hard.tar.xz` | 5.1 |
| `hbf_die_pins` | accepted | 43,000 | 1,003 / 869, pin to pin | 0 routing violations. 118 pieces of supply strap added since; the run before that: `hbf_die_pins_asap7_1000_cg_hard.tar.xz` | `hbf_die_pins_asap7_1000_cg_hard_e1.tar.xz` | 19.0 |
| `hbf_die_aon` | accepted | 17,244 | 1,147 / 773 | 0 routing violations | `hbf_die_aon_asap7_5000_cg_hard_e1.tar.xz` | 5.4 |
| `hbf_base_die_fdi` | accepted | 170 | 4,123 / 2,713 | 0 routing violations | `hbf_base_die_fdi_asap7_900_cg.tar.xz` | 0.7 |

### NPU, one flash channel (64 of them)

| Block | Stage | Cells | Clock, MHz | Violations at this stage | Archive | MB |
|---|---|---|---|---|---|---|
| `npu_link_host` | clock tree | 71,237 | ≈ 1,056 | set-up -5 ps in 2 paths; 282 slow edges | `npu_link_host_asap7_1000_cg.tar.xz` | 6.3 |
| `hbf_sbreg_host` | accepted | 5,434 | 1,313 / 870 | 0 routing violations | `hbf_sbreg_host_asap7_900_cg.tar.xz` | 4.0 |
| `npu_rd_lane` | clock tree | 49,150 | ≈ 916 | set-up -92 ps in 570 paths; 186 slow edges; 1 load too large | `npu_rd_lane_asap7_1000_cg.tar.xz` | 4.8 |
| `npu_flash_end` | clock tree | 39,718 | ≈ 1,231 | set-up -421 ps in 4,236 paths | `npu_flash_end_asap7_1000_cg.tar.xz` | 3.7 |
| `npu_hbm_end` | clock tree | 26,389 | ≈ 1,426 | no room for its wires: 2,617 places after 10 rounds of the global router | `npu_hbm_end_asap7_1000_cg.tar.xz` | 2.1 |
| `weight_stage_ctl` | clock tree | 83,132 | ≈ 1,094 | 25 slow edges | `weight_stage_ctl_asap7_900_cg_hard.tar.xz` | 7.0 |
| `npu_mid_core` | clock tree | 74,023 | ≈ 951 | set-up -144 ps in 342 paths; 288 slow edges; 1 load too large | `npu_mid_core_asap7_1000_cg.tar.xz` | 6.3 |
| `npu_disp` | accepted | 27,891 | 1,139 / 779 | 0 routing violations. 2 supply straps made longer since; the run before that: `npu_disp_asap7_1000_cg.tar.xz` | `npu_disp_asap7_1000_cg_e1.tar.xz` | 10.2 |
| `npu_edge_a` | clock tree | 43,526 | ≈ 1,479 | probably no room for its wires: 8,223 places after 6 rounds, falling slowly; set-up -118 ps in 14 paths (r_side vs 500 ps SDC) | `npu_edge_a_asap7_1000_cg.tar.xz` | 3.6 |
| `npu_edge_b` | clock tree | 51,320 | ≈ 1,047 | no room for its wires: more than 10,000 places after 6 rounds; set-up -517 ps in 20 paths; 35 slow edges; 2 loads too large | `npu_edge_b_asap7_1000_cg.tar.xz` | 4.0 |
| `npu_act_seg` | clock tree | 66,317 | ≈ 1,614 | no room for its wires: upright layers 104 % full; 17 slow edges | `npu_act_seg_asap7_1000_cg.tar.xz` | 4.6 |
| `npu_spine` | clock tree | 48,758 |  | none | `npu_spine_asap7_1000_cg.tar.xz` | 2.3 |
| `npu_strip` | clock tree | 0 |  | no result after its clock tree stored | `npu_strip_asap7_1000_cg.tar.xz` | 3.2 |
| `npu_channel` | wires drawn | 0 |  | 0 faults, 0 wrong pins (15 M6 DAG tracks, 1 VDD/VSS piece) | `npu_channel_asap7_1000_cg.tar.xz` | 2.7 |

### NPU, FP4 tile and helpers

| Block | Stage | Cells | Clock, MHz | Violations at this stage | Archive | MB |
|---|---|---|---|---|---|---|
| `mac_tile_fp4_core` | clock tree | 55,315 | ≈ 1,109 | set-up -360 ps in 1,511 paths (x_re vs 800 ps SDC) | `mac_tile_fp4_core_asap7_1000_ROWS32XA_W12.tar.xz` | 5.5 |
| `pe_row_fp4` | routed | 38,452 | 1,247 / 828 | 0 routing violations. Waits for its reading test | `pe_row_fp4_asap7_800_cg_hard_v2.tar.xz` | 27.7 |
| `swiglu_lane` | accepted | 23,706 | 1,124 / 748 | 0 routing violations | `swiglu_lane_asap7_900_cg_hard.tar.xz` | 11.6 |
| `eng_reduce` | accepted | 35,510 | 1,249 / 830 | 0 routing violations | `eng_reduce_asap7_900_cg_hard.tar.xz` | 26.3 |
| `router_top4` | accepted | 41,810 | 1,121 / 746 | 0 routing violations | `router_top4_asap7_900_cg_hard.tar.xz` | 32.1 |
| `block_topk` | accepted | 75,599 | 1,186 / 783 | 0 routing violations | `block_topk_asap7_900_cg_hard.tar.xz` | 55.4 |
| `norm_rope_unit` | accepted | 92,878 | 1,003 / 658 | 0 routing violations; 1 slow edge (4 %). By the agent that routed it; a second one will repeat the checks | `norm_rope_unit_asap7_1000_cg.tar.xz` | 68.3 |

### NPU, attention tile

| Block | Stage | Cells | Clock, MHz | Violations at this stage | Archive | MB |
|---|---|---|---|---|---|---|
| `fp8_row_core` | accepted | 27,576 | 1,090 / 720 | 0 routing violations | `fp8_row_core_asap7_900_cg_hard.tar.xz` | 13.4 |
| `attn_group` | clock tree | 73,915 | ≈ 1,012 | set-up -100 ps in 116 paths; 13 slow edges | `attn_group_asap7_1000_cg.tar.xz` | 5.3 |
| `attn_head` | accepted | 79,004 | 1,041 / 700 | 0 routing violations. By the agent that routed it; a second one is repeating the checks | `attn_head_asap7_1000_cg.tar.xz` | 71.9 |
| `attn_turn` | accepted | 7,765 |  | 0 routing violations. 23,569 pieces of its supply grid turned since; the run before that: `attn_turn_asap7_1000_cg.tar.xz` | `attn_turn_asap7_1000_cg_e1.tar.xz` | 9.9 |
| `attn_trunk` | routed, **wrong** | 2,268 |  | all 53 result outputs are inverted: begin again from the synthesis | `attn_trunk_asap7_1000_cg.tar.xz` | 3.9 |
| `attn_spine` | accepted | 8,249 |  | 0 routing violations | `attn_spine_asap7_1000_cg.tar.xz` | 1.9 |
| `attn_tile` | wires drawn | 0 |  | 0 signal faults, 0 wrong pins (4 M8 power islands pending `npu_die` M9) | `attn_tile_asap7_1000_cg.tar.xz` | 2.6 |

### Trials

Older tries of blocks for the NPU, kept as intermediate results. They are not in the queue.

| Archive | MB | What |
|---|---|---|
| `trial_attn_spine.tar.xz` | 1.3 | `attn_spine` (wires and registers between the attention groups), routed to the end, 0 routing violations; pins of an older plan |
| `trial_attn_trunk.tar.xz` | 2.1 | `attn_trunk` (the trunk of the attention tile), routed to the end, 0 routing violations; pins of an older plan |
| `trial_mac_tile_fp4_core.tar.xz` | 4.2 | `mac_tile_fp4_core` (tile of the experts), clock tree built, groups as outlines |
| `trial_npu_spine.tar.xz` | 4.3 | `npu_spine` (wires along one flash channel), routed to the end, 0 routing violations; pins of an older plan |
| `trial_npu_strip.tar.xz` | 3.5 | `npu_strip`: one whole flash channel of the NPU, its blocks as outlines, the wires between them drawn |
| `trial_pe_group_fp4.tar.xz` | 1.9 | `pe_group_fp4` (group of 32 FP4 rows), clock tree built, rows as outlines |
