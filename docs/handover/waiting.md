# The layouts that wait: in which order, and which of them will probably fail

Of 53 layouts, 39 are accepted (38 block implementations and one test piece) and 14 remain. The estimates and order below were first recorded at commit 9781855 on 26 December 2026. See [the current decisions](../../flow/plan/judged.md) for sign-off. All numbers: [`flow/plan/waiting.json`](../../flow/plan/waiting.json), one object per layout. A second engineer went over this page with runs of their own (10:27 to 12:07 UTC); what did not hold is corrected here. `norm_rope_unit` counts as accepted by the word of the agent that finished it, our own repetition of its checks has not been made yet; that of `attn_head` has (14:20 UTC): 225 of 227 values came out the same, the two others are the voltage drop on VSS, 9.8 mV at most instead of 9.0, together with VDD 20.8 of the 35 allowed.

The [29–30 December progress sheet](../../results/layout_trials/layout_18_1229.csv) covers the original 18 open layouts, including the newly accepted spine, read lane, weight stage and HBM end. See also the [earlier trials](layout_progress.md).

**Ask first which block is already in work:** nothing in the repository says what the agent that routes is doing at the moment, and the same block could be laid out twice.

**The FP4 row and its 32-row group are accepted.** Both ran six expert workloads and a million random clocks with no differences. The attention turn also passed all 18 tests at 128 rows and a million random clocks. Its updated power grid preserves the tested RTLIL.

**The UCIe adapter is accepted** after the M6 routing change and a repair to the RTL proof (item 6). The link is accepted after the clock repair described in item 3. The selected 128-row tile uses two ports. Reuse the accepted head and trunk v2 ([result widths](../bus_widths.md)). `hbf_route`, `attn_spine` and `attn_turn` are accepted. The NPU link host is also accepted, subject to a pin budget check in the enclosing block (item 4).

**Changes planned on the development branch** (26 December, 11:05 UTC). The band and HBM layouts below refer to the RTL on main. Repeat them when the port or controller changes land. Since 16:05 UTC also `hbm_ctrl_ram`: its controller learns to read single pieces of 512 bytes instead of whole blocks of 4 KiB ([soc.md](../design/soc.md), step 16), which gives V4.1-Flash 9 % of its speed. The DMA of the compute die adds ports to `npu_edge_a`, `npu_edge_b`, `npu_mid_core`, `npu_hbm_end` and `npu_flash_end`, and with them to `npu_strip` and `npu_channel`; the small processor of the base die leads new wires through both bands (`hbf_die_band`, odd and even). When these changes come to `main`, the layouts of these blocks start again from the synthesis. Of the accepted layouts only `hbf_die_aon` will change (corrected at 12:00 UTC: the middle part of the processor goes into it), and none of the first seven in the table. The unfinished files can be read on the branch [`work/cpu-mesh-dma`](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/tree/work/cpu-mesh-dma) (`WIP.md` says what stands).

**Do not route the stored layouts of `mac_tile_fp4_core`, `npu_edge_a`, `npu_edge_b`, `npu_mid_core` and `npu_spine`: they do not meet in the strip. Their flow files are repaired in `main` since 26 December, 14:55 UTC; lay these five out again from their synthesis, `npu_spine` last** (found by comparing floor plan and databases, checked by a second engineer on the stored databases). As stored, 13,077 of the 66,108 wires between the cores of the strip end beside their partner, by up to 0.43 µm. (a) `place_macro` moved the four groups of the FP4 tile to multiples of 0.192 µm, so their steps were 744.384, 744.192 and 744.384 µm and `npu_act_seg` beside them had no common step. (b) The supply straps of the FP4 tile were moved on 25 December and its upper pins with them; `flow/npu_tile_x.txt`, from which the edges take the places, was not written again. (c) The pin rule in `flow/pins_window.tcl` left out only the straps that it saw within 3 µm of the edge; above memories they end earlier, so 889 wires of `npu_edge_a` and 412 of `npu_mid_core` stood one to eight tracks beside their partner. With the repaired files 65,976 wires meet straight, 132 change the layer as planned and none stands beside its partner. That was tried with the power grids and pins of the real databases, without cells and without routing. Pins that move: `npu_edge_a` 3,857, `npu_edge_b` 2,968, `npu_mid_core` 412, FP4 tile 5,124, `npu_spine` 36 of 42; `npu_act_seg`, `npu_hbm_end` and `npu_flash_end` keep every pin, and so do the accepted layouts. The flow folder is copied when a job is added: add these jobs after fetching this state. One remark: the FP4 tile loses one of the four pairs of supply straps in its narrow left column, look at the voltage drop there (one more line in `flow/mac_tile_fp4_core_pdn.tcl` would bring it back, not tried: `add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {0.072} -pitch {2.16} -offset {7.440} -number_of_straps 1`). `pe_row_fp4` and `pe_group_fp4` are not touched, route them. Plan and layouts side by side with pictures: [floorplan_status](../floorplan_status.md); `python3 tools/floorplan_check.py` compares them in a few seconds, run it before every push.

**The original global routing attempts failed on five blocks** (a quarter of all tracks held back): `npu_act_seg`, `npu_hbm_end`, `npu_edge_a`, `npu_edge_b`, `hbf_dat`. This page said until 12:30 UTC that the first two, `npu_edge_b` and `hbf_dat` have no room at all. That went too far. The same tool has a second router (`global_route -use_cugr`; in the flow `GLOBAL_ROUTE_USE_CUGR=1`, which halves the reserve), and it leaves much less over:

| Block | Router of the flow, 25 % held back | Second router: held back | tracks of wire too many | tracks of vias too many | of all tracks used | What to do |
|---|---|---|---|---|---|---|
| `npu_act_seg` | 683,513 wires after 5 rounds | 12.5 % | 2.5 | 276 | 49 % | one try with the second router; its pins stay with the repaired strip. No wider block has been shown to be needed, and none to be unnecessary: it would be the fullest so far |
| `npu_hbm_end` | 2,617 places after 10 rounds | 10 % | 41 | 259 | 39 % | wait for the ports of the DMA, then ask again |
| `npu_edge_a` | 8,223 places after 6 | 10 % | 675 | 494 | 24 % | the same |
| `npu_edge_b` | more than 10,000 after 6 | 10 % | 477 | 591 | 27 % | the same |
| `hbf_dat` | 398 places after 30 | 12.5 % | 132 | 184 | 28 % | a new synthesis first (its circuit has changed), then ask again |
| *for comparison:* `attn_head`, routed without a violation | - | 10 % | 0 | 181 | 20 % | |
| *for comparison:* `hbf_ecc_dec`, the fullest finished block | - | 12.5 % | 0 | 0 | 27 % | |

The detailed router has never been asked with places left over, so what it makes of them is open both ways. The strip of the NPU waits for four of the five.

**These would be refused after the routing, room or not, unless something changes first:** `npu_rd_lane` (92 ps short inside, 176 at the pins; clock tree), `npu_mid_core` (35 ps short, waits for `weight_stage_ctl`), `weight_stage_ctl` (9 ps short at the pins, and it leaves `npu_mid_core` too little) and both bands as they are stored. `norm_rope_unit` had 8 ps in hand before its routing and was called "more likely no than yes" here; it came out with 2.6 (accepted at 10:46 UTC), so the forecast was too dark there.

**Open is the room for** `npu_mid_core`, `npu_rd_lane`, `hbf_rd_core`, `attn_group`: only one round of the router was asked, and one round does not decide. They need other changes first anyway; ask again after these with [`flow/room.sh`](../../flow/room.sh), which takes minutes to an hour, instead of hours of routing.

## 1. In this order

Classes: **A** likely to pass as it is; **B** can be routed as it is, the result is open; **C** needs a repair first; **D** cannot be routed as it is; **W** waits for its parts; **X** accepted since this work began. "Chance" is the estimated chance to be accepted at the first try, once the block is as the line says ("after it": after the repair). It is an estimate from 28 routed runs; section 4 says how wide it spreads.

| | Run | Stage | Cells | Memories, blocks inside | Clock, MHz | Slack before the routing, ps: inside / pins | Class | Chance | What it lacks | Who waits for it |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `hbf_route_asap7_900_cg_hard` | accepted | 75,395 | - | 1,027 with pins | +132 / +168 | X | - | nothing: accepted at 15:30 UTC | hbf_base_die_ch |
| 2 | `pe_row_fp4_asap7_800_cg_hard_v2` | accepted | 38,452 | - | 1,247 | +198 / +43 | X | - | nothing: accepted at 15:30 UTC | pe_group_fp4, then mac_tile_fp4_core, npu_strip, npu_channel |
| 3 | `hbf_link_dev_asap7_1000_RX_W168_cg_d19_e1` | **accepted** | 127,542 | 57 | 1,002 with pins | +64 / +205 | X | - | All six checks and the reading test passed | hbf_base_die_ch |
| 4 | `npu_link_host_asap7_1000_cg` | **accepted** | 72,995 | - | 990 with pins | +103 / +51 | X | - | Check the tighter pin budget with the read lanes | npu_flash_end |
| 5 | `attn_spine_asap7_1000_cg` | accepted | 8,249 | - | - | - / +3140 | X | - | nothing: accepted at 14:02 UTC, every check repeated | attn_tile |
| 6 | `ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard` | **accepted** | 63,324 | 16 | 1,012 with pins | +77 / +343 | X | - | Both proofs and all physical checks passed. Production timer tests remain open in RTL | npu_flash_end, hbf_base_die_ch |
| 7 | `attn_turn_asap7_1000_cg_e1` | accepted | 7,765 | - | - | - / +12 | X | - | nothing: accepted at 14:02 UTC, after a repair of its supply grid | attn_tile |
| 8 | `hbf_die_band_asap7_1000_ODD1_hard_e1` | **accepted** | 63,188 | - | feedthrough | - / - | X | - | At 30 fF the worst output edge is 53 ps. Setup margin at TT is +121.2 ps | hbf_base_die |
| 9 | `router_unit_asap7_1000_cg_e1` | **accepted** | 48,514 | 5 | 1,060 with pins | - / - | X | - | Fast-corner hold repaired, both proofs and all physical checks passed | nobody |
| 10 | `hbm_ctrl_ram_asap7_1000_cg` | clock tree | 131,958 | 96 | 1,064 | - / - | B | 50 % | wait: its circuit is changing (step 16 of soc.md, see above) | nobody |
| 11 | `norm_rope_unit_asap7_1000_cg` | accepted | 92,878 | 5 | 1,008 | +8 / +166 | X | - | nothing: accepted at 10:46 UTC (29a75d0) with 1,003 MHz typical, 658 slow; the forecast had been 30 % | nobody |
| 12 | `weight_stage_ctl_asap7_900_cg_hard_slew1` | **accepted** | 83,703 | - | 972 | +16.0 TT project / −23.2 own pins | X | - | check actual pin delays in the parent | npu_mid_core |
| 13 | `npu_act_seg_asap7_1000_cg` | clock tree | 66,317 | 32 | 1,640 | +390 / +137 | B | - | routing with the second router (GLOBAL_ROUTE_USE_CUGR=1), never tried on a block of ours; checks. First the strip patch: it moves pins | npu_strip |
| 14 | `npu_edge_a_asap7_1000_cg` | clock tree | 43,526 | 31 | 1,479 | +324 / +195 | C | - | probably room between its memories, then routing, checks | npu_strip |
| 15 | `npu_hbm_end_asap7_1000_cg_pair` | accepted | 27,004 | 24 | 1,186 | +315.9 / +166.3 | X | - | recheck for changed RTL and SRAMs. SS internal setup −33.2 ps | npu_strip |
| 16 | `npu_edge_b_asap7_1000_cg` | clock tree | 51,320 | 35 + eng_reduce | 1,064 | +84 / +40 | D | - | room at the lower edge, finished eng_reduce inside, then routing, checks, reading test (never run) | npu_strip |
| 17 | `npu_mid_core_asap7_1000_cg` | clock tree | 74,023 | 4 swiglu_lane, weight_stage_ctl | 967 | -35 / -12 | C | - | set-up at r_side, perhaps room, finished parts inside, then routing, checks, reading test (never run) | npu_strip |
| 18 | `npu_rd_lane_asap7_1000_cg_m7r2` | **accepted** | 50,376 | 4 | 1,002 | +2.2 TT / +7.3 FF hold | X | - | use the R2 timing views, retain the SS caveat | npu_flash_end |
| 19 | `hbf_rd_core_asap7_1000_cg_c3` | clock tree | 157,703 | 44 + 4 hbf_ecc_dec, 4 hbf_rd_dir, 4 hbf_rd_port | 1,034 | +32 / +57 | C | - | probably room, then routing, longer supply straps, checks, reading test (ran out of memory) | hbf_base_die_ch |
| 20 | `hbf_dat_asap7_1000_cg_v4` | clock tree | 98,004 | 11 | 1,100 | +91 / -2 | D | - | room: 398 places want one or two wires more than there are tracks, 283 of them in the 5.2 um channel between the data memories | hbf_base_die_ch |
| 21 | `attn_group_asap7_1000_cg` | clock tree | 73,915 | 64 + 8 fp8_row_core | 1,028 | +13 / +330 | C | - | finished fp8_row_core inside, stronger outputs, probably room, routing, checks, reading test (never run) | attn_tile |
| 22 | `hbf_die_band_asap7_1000_ODD0_hard_v2` | **accepted** | 62,347 | - | feedthrough | - / - | X | - | At 30 fF the worst output edge is 245 ps. Setup margin at TT is +125.7 ps | hbf_base_die |
| 23 | `attn_trunk_asap7_1000_cg_v2` | **accepted** | 2,319 | - | forwarded clock | +592 / -37 | X | - | Check reset removal at tile level | attn_tile |
| 24 | `pe_group_fp4_asap7_1000_v2` | **accepted** | 22,125 | 32 pe_row_fp4 | 1,335 with pins | - / - | X | - | All six checks and the reading test passed | mac_tile_fp4_core, then npu_strip, npu_channel |
| 25 | `mac_tile_fp4_core_asap7_1000_ROWS32XA_W12` | clock tree | 55,315 | 4 pe_group_fp4 | 1,109 | +98 / +48 | W | - | Reading test passed. Rebuild the clock tree and route with the four v2 groups | npu_strip, npu_channel |
| 26 | `npu_spine_asap7_1000_cg_rst3` | **accepted** | 49,408 | - | 1 GHz target | +910.5 / +53.3 | X | - | recheck clock depths and loads with routed children | npu_strip |
| 27 | `npu_flash_end_asap7_1000_cg` | clock tree | 39,718 | 4 npu_rd_lane, npu_link_host, ucie_adapter_wrap | 1,252 | -695 / -426 | W | - | finish the read lane, replace its estimated clock depth, route and check | npu_channel |
| 28 | `hbf_base_die_ch_asap7_1000_STAGES0_t5` | clock tree | 75,346 | hbf_blk, hbf_boot, hbf_dat, hbf_link_dev, hbf_mgt, hbf_rd_core, hbf_route, hbf_wr_ctl, ucie_adapter_wrap | 880 | - / - | W | - | three finished cores, two register stages, trial t6 | hbf_base_die |
| 29 | `npu_strip_asap7_1000_cg` | clock tree | - | 7 cores | - | - / +3756 | W | - | seven finished cores | npu_channel |
| 30 | `npu_channel_asap7_1000_cg` | drawn | - | npu_strip, npu_flash_end | - | - / - | W | - | its two parts, a clock across the joint (create_generated_clock at the clock outputs, never tried) | the compute die |
| 31 | `attn_tile_asap7_1000_cg` | drawn | - | 34 parts | - | - / - | W | - | replace 16 group outlines, close reset timing and recheck the two-port assembly | the compute die |
| 32 | `hbf_die_pins_asap7_1000_cg_hard_e1` | accepted | 43,000 | - | 989 | -22 / -313 | X | - | nothing: accepted at 09:28 UTC | hbf_base_die |
| 33 | `block_topk_asap7_900_cg_hard` | accepted | 75,599 | - | 1,173 | +163 / +104 | X | - | nothing: accepted at 08:07 UTC (53ec802), while this list was made | nobody |
| 34 | `attn_head_asap7_1000_cg` | accepted | 79,004 | 67 | 1,056 | +53 / +205 | X | - | nothing: accepted at 10:13 UTC (b243d4a), its checks repeated here from the archive. Selected for the two-port tile | attn_tile |

**Slack before the routing**: the questions of the sign-off (`flow/signoff.tcl`, 1,000 ps, 200 ps for the neighbour at every pin, clock tree as built) put to the stored database, wires estimated. "Inside" is register to register, "pins" is the worst path at a pin. These two numbers decide the verdict of `flow/judge.py`; a block's own, stricter budgets are only a remark there. `npu_edge_b`, `attn_group`, `npu_mid_core` and `hbf_rd_core` were asked with their finished macros inside, not with outlines. `hbf_die_pins` stands here with the rule of that time, which was wrong at its pins; with the corrected one it meets 1 GHz and is accepted. **Clock**: estimate of the stage, register to register. Hold, slow edges and clock trees of every block are in `waiting.json`.

## 2. What the rest costs

See the [four-core runtime estimates for the 23 open layouts](layout_runtime.md) as of 27 December at 05:42 UTC.

Estimates, except where the reason says "measured". Memory: from fits to 28 runs (global routing 222 MB + 12.2 per 1,000 cells + 7.3 per 1,000 um2 of cell rows, typical error 5 %; detailed routing 7 %, once 38 %; report 6 %, once 25 %). Processor minutes of the detailed routing: 0.53 per 1,000 cells + 0.0019 per mm of wire on this machine, 0.33 per 1,000 cells more on the other one; typical error 18 %, once 100 %. "All" is global routing, detailed routing, report, sign-off, pictures and checks. "Limit" is what the queue gives: 1.5 times the memory in the job file, or 1.5 times its own guess for the checks. **Where the report or the check needs more than its limit, the container is killed.** The commands in section 3 take care of it: without the voltage drop, `hbf_die_pins` made its final report with 987 MB and 37 s instead of 9,587 MB and 13 minutes (measured), and the check step `drop` measures the drop anyway. "Room for the wires": the global router alone on the stored database, with the reserves of the flow and without its repairs (measured here; `flow/room.sh` below does the same). Since 9073af5 `drop.tcl` leaves out the filler cells; the check needs less than this table says, for `hbf_die_pins` still close to 8 GB. Nobody has measured it on another block.

| | Block | Database, MB; goes on at | Straps too short | Global routing, GB | Detailed routing, GB | Report with voltage drop, GB | Limit of the job, GB | Limit of the check, GB | Processor min, routing / all, this machine | all, other machine | Room for the wires |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | hbf_route | 5.7; global routing | - | 1.3 | 1.7 | 2.5 | 2.2 | 3.7 | 40 / 80 | 104 | yes, 29 % of the tracks |
| 2 | pe_row_fp4 | 3.3; global routing | - | 0.7 | 1.1 | 1.1 | 1.8 | 3.1 | 21 / 43 | 55 | yes, 29 % of the tracks |
| 3 | hbf_link_dev | 52.4; global routing | - | 3.4 | 3.1 | 9.5 | 3.9 | 6.1 | 74 / 144 | 185 | yes, routed (28 % of the tracks) |
| 4 | npu_link_host | 6.3; global routing | - | 1.7 | 2.1 | 5.2 | 3.3 | 4.0 | 41 / 80 | 104 | yes, 18 % of the tracks |
| 5 | attn_spine | 0.8; global routing | - | 0.4 | 0.7 | 0.6 | 1.5 | 1.5 | 4 / 11 | 13 | not tested |
| 6 | ucie_adapter_wrap | 4.9; global routing | 162 | 1.2 | 1.4 | 2.3 | 2.2 | 2.6 | 34 / 68 | 88 | very probably: 17 places after 14 rounds, still falling, 34 % |
| 7 | attn_turn | 1.1; global routing | - | 0.5 | 0.8 | 1.6 | 2.2 | 1.5 | 5 / 11 | 14 | yes, 17 % of the tracks |
| 8 | hbf_die_band ODD1 | 5.1; global routing | - | 2.8 | 2.7 | 12.6 | 4.2 | 6.0 | 37 / 67 | 85 | not tested |
| 9 | router_unit | none | - | 1.1 | 1.6 | 2.6 | 3.3 | 2.3 | 27 / 54 | 70 | not tested |
| 10 | hbm_ctrl_ram | none | - | 2.9 | 3.9 | 8.6 | 3.6 | 5.7 | 73 / 144 | 188 | not tested |
| 11 | norm_rope_unit | 7.7; global routing | - | 1.5 | 2.1 | 2.5 | 3.6 | 7.8 | 50 / 101 | 131 | yes, 11 % of the tracks |
| 12 | weight_stage_ctl | 7.0; global routing | - | 1.4 | 1.8 | 2.2 | 3.3 | 5.0 | 45 / 91 | 118 | yes, 42 % of the tracks |
| 13 | npu_act_seg | 4.6; global routing | - | 1.3 | - | 2.5 | 3.3 | 4.7 | 44 / 81 | 103 | open: the flow's router leaves 683,513 wires after 5 rounds, the second one practically none (2.5 tracks of wire, 276 of vias) |
| 14 | npu_edge_a | 3.6; global routing | 8 | 1.3 | 1.3 | 4.1 | 3.3 | 2.8 | 26 / 52 | 66 | short of room: 8,223 places after 6 rounds, falling slowly; second router 675 tracks of wire too many |
| 15 | npu_hbm_end | 2.1; global routing | - | 0.6 | 0.8 | 1.1 | 2.4 | 1.5 | 15 / 31 | 40 | short of room: 2,617 places after 10 rounds, 145 with 10 % held back instead of 25; second router 41 tracks of wire too many |
| 16 | npu_edge_b | 4.0; global routing | 60 | 1.3 | 0.8 | 3.7 | 3.5 | 3.9 | 32 / 61 | 78 | short of room: more than 10,000 places after 6 rounds; second router 477 tracks of wire too many |
| 17 | npu_mid_core | 6.3; global routing | 132 | 1.5 | 1.1 | 3.2 | 3.5 | 4.1 | 44 / 85 | 109 | open: 137,248 wires left after one round, 48 % |
| 18 | npu_rd_lane | 4.8; global routing | - | 1.0 | 1.0 | 2.2 | 3.5 | 4.2 | 28 / 57 | 73 | open: 3,647 wires left after one round, 21 % |
| 19 | hbf_rd_core | 13.7; global routing | 384 | 2.7 | - | 5.7 | 4.5 | 17.2 | 101 / 187 | 238 | open: 3,179,919 wires left after one round, 41 % |
| 20 | hbf_dat | 8.7; nothing: starts anew | - | 1.7 | 1.2 | 3.1 | 3.3 | 4.8 | 57 / 111 | 143 | short of room: 398 places after 30 rounds (its .mk lets the flow go on all the same); second router 132 tracks of wire too many |
| 21 | attn_group | 5.3; global routing | 4 | 1.3 | 0.9 | 2.2 | 3.5 | 3.8 | 43 / 84 | 108 | open: 528,600 wires left after one round, 57 % |
| 22 | hbf_die_band ODD0 | 34.3; nothing: starts anew | - | 2.8 | 3.0 | 12.7 | 5.0 | 6.0 | 36 / 66 | 84 | yes, routed (25 % of the tracks) |
| 23 | attn_trunk | 3.9; sign-off | - | 0.4 | 0.7 | 1.0 | 1.9 | 1.5 | 1 / 5 | 5 | yes, routed (5 % of the tracks) |
| 24 | pe_group_fp4 | none | - | - | - | - | - | - | - / - | - | not tested |
| 25 | mac_tile_fp4_core | 5.5; nothing: starts anew | 360 | 1.2 | 1.7 | 3.0 | 4.5 | 23.0 | 30 / 62 | 80 | not tested |
| 26 | npu_spine | 2.3; global routing | - | 1.1 | 1.7 | 2.4 | 1.8 | 1.9 | 26 / 54 | 70 | yes, 0 % of the tracks |
| 27 | npu_flash_end | 3.7; nothing: starts anew | 101 | 1.4 | 2.1 | 5.3 | 3.9 | 16.9 | 23 / 46 | 59 | yes, 8 % of the tracks |
| 28 | hbf_base_die_ch | 8.4; nothing: starts anew | - | - | - | - | - | - | - / - | - | not tested |
| 29 | npu_strip | 3.2; nothing: starts anew | - | - | - | - | - | - | - / - | - | not tested |
| 30 | npu_channel | 2.7; nothing: starts anew | - | - | - | - | - | - | - / - | - | not tested |
| 31 | attn_tile | 2.6; nothing: starts anew | - | - | - | - | - | - | - / - | - | not tested |

## 3. Why, and the next commands

Written for a fresh clone of `main` with the branch `layout-databases` beside it (`git worktree add ../layout-databases origin/layout-databases`). Paste these helpers into the shell first; `go` starts one job of the queue without the daemon and returns at once, so a `wait` stands before every check (added at 12:30 UTC: without it, `check` ends with "has no layout"). All commands of this section exist in `flow/lay.py`; the starts were tried with a dummy in place of Docker, so no layout has been made with them here.

```bash
# in the root folder of a clone of main, archives in ../layout-databases (README of that branch)
# unpack <run>...: also gives memories and outlines an old date. In a fresh clone they are newer than the databases, and make then begins again at the synthesis
unpack() { local r; mkdir -p lay/runs; for r in "$@"; do [ -d "lay/runs/$r" ] || tar -xJf "../layout-databases/$r.tar.xz" -C lay/runs; done; find lay -path lay/runs -prune -o -type f \( -path '*rams*' -o -path '*/outl/*' \) -exec touch -d 2026-12-24 {} +; }
job() { python3 -c 'import json, sys; p = f"lay/jobs/{sys.argv[1]}.json"; j = json.load(open(p)); d = dict(a.split("=", 1) for a in sys.argv[2:]); j["mem"] = int(d.pop("mem", j["mem"])); j["kv"].update(d); json.dump(j, open(p, "w"), indent=1)' "$@"; }
go() { python3 -B -c 'import sys, json; sys.path.insert(0, "flow"); import lay; lay.start(json.loads((lay.JOBS / f"{sys.argv[1]}.json").read_text()))' "$1"; }
# done_ <finished run>: most archives of finished runs have no GDS (it is in gds/), six of them no state either: the queue would route them once more
done_() { local b="${1%%_asap7_*}" g; unpack "$1"; g="lay/runs/$1/results/asap7/$b/base/6_final.gds"; [ -s "$g" ] || gunzip -c "gds/${b}_7nm_asap7.gds.gz" > "$g"; [ -s "lay/runs/$1/state" ] || echo "done $(date -u +%m-%d_%H:%M:%S)" > "lay/runs/$1/state"; }
# macro <run> <finished run>: the finished layout in place of the outline of that block; its LEF and Liberty get an old date, else make begins again at the synthesis
macro() { local b="${2%%_asap7_*}"; done_ "$2"; touch -d 2026-12-24 "lay/runs/$2/results/asap7/$b/base/$b.lef" "lay/runs/$2/results/asap7/$b/base/${b}_typ.lib"
  python3 -c 'import json, re, sys; p = f"lay/jobs/{sys.argv[1]}.json"; j = json.load(open(p)); f = lambda x: re.sub(r"_asap7_.*", "", x.split("/")[-1]); m = j["kv"]["MACROS"].split(); n = [sys.argv[2] if f(x) == f(sys.argv[2]) else x for x in m]; assert sys.argv[2] in n, "no such macro"; j["kv"]["MACROS"] = " ".join(n); json.dump(j, open(p, "w"), indent=1)' "$1" "$2"; }
```

**1. hbf_route** (done as written here; accepted at 15:30 UTC. Its two proofs had stopped at faults of our scripts, not of the block: 64 registers that nothing reads, and registers that are always equal and that the reader of the RTL joins). 132 ps in hand inside, 168 at the pins, no slow edge. There is room for the wires (29 % of the tracks, none left over after one round).

```bash
unpack hbf_route_asap7_900_cg_hard
job hbf_route_asap7_900_cg_hard mem=2000 PWR_NETS_VOLTAGES= GND_NETS_VOLTAGES=
go hbf_route_asap7_900_cg_hard
python3 flow/lay.py wait hbf_route_asap7_900_cg_hard --max 90000
python3 flow/lay.py check hbf_route_asap7_900_cg_hard; go hbf_route_asap7_900_cg_hard.check
```

**2. pe_row_fp4** (done as written here, accepted at 15:30 UTC: routed at 12:09 UTC, 0 violations, 1,247 / 828 / 1,712 MHz between its registers at TT / SS / FF). The head of the longest chain: group, tile, strip and channel wait for it one after the other. Laid out for 800 ps: 200 ps in hand at 1,000 before the routing, 198 after it; hold 18.7 / 35.4 / 10.1 ps; no slow edge left of 116; voltage drop 3.9 mV. At the pins 43 ps are left where a wire only passes through (347 forecast). There is room for the wires (29 % of the tracks, none left over after one round).

```bash
unpack pe_row_fp4_asap7_800_cg_hard_v2
go pe_row_fp4_asap7_800_cg_hard_v2
python3 flow/lay.py wait pe_row_fp4_asap7_800_cg_hard_v2 --max 90000
python3 flow/lay.py check pe_row_fp4_asap7_800_cg_hard_v2; go pe_row_fp4_asap7_800_cg_hard_v2.check
python3 flow/lay.py read pe_row_fp4_asap7_800_cg_hard_v2; go pe_row_fp4_asap7_800_cg_hard_v2.read
```

**3. hbf_link_dev** (X). [Accepted after the clock repair](link.md). Worst memory clock transition at TT fell from 121 to 98 ps. At 1 GHz, setup margin is +2.4 ps at TT. Hold margins are +26.8, +63.0 and +17.4 ps at TT, SS and FF. Combined voltage drop is 7.77 mV. The independent check found no remaining M4.S.1 markers. Five slow signals at TT remain within the project's warning allowance.

The reading test passed all 36 cases with the real host, including session restart and 300 starts. RTL and synthesis input also agreed for a million random clocks. The two comparisons cover 85,033 and 60,255 functions. They caught all four planted faults. The d19 archive on the layout-databases branch contains the global route. The [GDS](../../gds/hbf_link_dev_7nm_asap7.gds.gz) and [views](../../gds/views/hbf_link_dev) in main contain the clock repair.

**4. npu_link_host** (X). The reroute used a slew margin of 45 and [checked the supply straps](../../flow/host_grid_check.tcl) before global routing. No straps needed extension. The previous 153 opens and 13 TT slew violations are gone. The [new GDS](../../gds/npu_link_host_7nm_asap7.gds.gz) has zero detailed routing violations and all 7,569 signal pins on their intended sides. The separate rule deck reported 66,464 markers, including 10,274 wire markers in spacing classes allowed by this project. This is an ASAP7 project result. Manufacturing sign-off remains separate.

Both equivalence checks passed. The existing reading result matches the synthesis input and covers three tests, 50,554 directed clocks and one million random clocks. The two supplies drop 4.31 and 4.32 mV. At 1 GHz the typical internal setup margin is +103.3 ps. The common 200 ps pin rule leaves +51.5 ps. The block's tighter interface budget misses by 7.9 ps, so check it again in `npu_flash_end`. Fast hold is +3.6 ps. The additional derated test has −8.8 ps TT hold. Slow-corner internal setup is −344.6 ps. See the [reports](../../results/layout_runs/npu_link_host_asap7_1000_cg) and [checks](../../results/layout_runs/npu_link_host_asap7_1000_cg.check).

**5. attn_spine** (done as written here, accepted at 14:02 UTC: every check was repeated by us and gave the same values). Repeaters for clock and reset, four processor minutes of routing.

```bash
unpack attn_spine_asap7_1000_cg
go attn_spine_asap7_1000_cg
python3 flow/lay.py wait attn_spine_asap7_1000_cg --max 90000
python3 flow/lay.py check attn_spine_asap7_1000_cg; go attn_spine_asap7_1000_cg.check
python3 flow/lay.py read attn_spine_asap7_1000_cg; go attn_spine_asap7_1000_cg.read
```

**6. ucie_adapter_wrap** (X). [Accepted](../../flow/plan/judged.md) at 1,012 MHz typical and 681 MHz slow. The first attempt ended with two horizontal overflows on M6 near x = 345 µm above the retry memory. Reserving 10% of M6 for later repairs cleared global congestion. The other layers keep their original reserves. The restored clock tree also needed 162 M5 supply extensions. The global routing hook applies them before the route and checks for remaining short ends.

The [paired test](../../results/layout_runs/ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard.read/read.json) found no difference between RTL and synthesis in 556,695 directed clocks and 1,000,000 random clocks. The bench now records complete sideband packets in `data_as_message`. It passed with production timers, including the error injection. Overall, 32 of 45 tests passed at those timer values. The [standalone RTL controls](../../results/layout_runs/ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard.read/timer_controls.json) reproduced all 13 failures, and all 45 passed with the bench's shorter timers. These results check agreement between the implementations. Full functional coverage with production timers remains open.

The [RTL proof](../../results/layout_runs/ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard.check/rtl.json) initially reported 20 differences. Six receive registers update only when a flit passes its integrity checks. The checker treated them as constants after sampling no such update. Mapping single-bit parity expressions before splitting off the flip-flops lets Yosys recognise shared registers. ABC proved the remaining 161 functions after grouping the input parities. The proof now covers all 42,846 functions and detects both injected faults. No design or timing constraint changed for this proof.

The [routed netlist](../../results/layout_runs/ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard.check/lec.json) matches synthesis. At TT the setup margin is +9.7 ps and the slowest output edge takes 81 ps with a 30 fF load. The minimum register hold margin is +12.0 ps at FF. The [combined supply drop](../../results/layout_runs/ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard.check/drop.json) is 6.84 mV. The router reports no violations. The independent check found 11,099 wire markers, all in the spacing rules listed in `flow/judge.py`, and none in the power grid.

**7. attn_turn** (accepted at 14:02 UTC as `attn_turn_asap7_1000_cg_e1`; routed at 11:33 UTC with 0 violations, 11.7 ps in hand at TT). **As routed it broke a rule in its supply grid, 23,569 times** (V3.M4.AUX.2: the pieces of M4 between the vias stood across their direction, 46 nm high), because `flow/attn_turn.mk` has a grid file of its own and `flow/pdn_post.tcl` was not named there. The six checks had passed all the same: the report files these markers under "wires". The finished layout was repaired in place with `python3 flow/lay.py ends attn_turn_asap7_1000_cg`; no cell and no signal moved, and every check was run again. Both files are corrected, so a new layout comes out right. 1,493 paths missed by 288 ps on paper only: the wires need 208 of the 320 ps they may take, but the tool also subtracts 200 ps at either pin from "set_max_delay 320". With 720 in that line all are met: 112 ps in hand at TT, 64 at SS, 145 at FF (tried on the stored database). The finished layout has only 11.7 at TT and misses SS by 39.7: built again with the looser limit, the block takes 308 of the 320 ps and no longer 208. Whoever plans `attn_tile` counts with 308. There is room for the wires (17 % of the tracks, none left over after one round). Needs first: one number in flow/attn_turn.sdc.

```bash
sed -i "s/set_max_delay 320/set_max_delay 720/" flow/attn_turn.sdc
python3 flow/lay.py again attn_turn_asap7_1000_cg --src .; go attn_turn_asap7_1000_cg      # from the synthesis, 8,000 cells
python3 flow/lay.py wait attn_turn_asap7_1000_cg --max 90000
python3 flow/lay.py check attn_turn_asap7_1000_cg --mem 1200; go attn_turn_asap7_1000_cg.check
python3 flow/lay.py read attn_turn_asap7_1000_cg; go attn_turn_asap7_1000_cg.read
```

**8. hbf_die_band ODD1** (X). The [accepted odd band](../../flow/plan/judged.md) drives a 30 fF load at each output. Near-pin buffers brought the number of edges over 100 ps from 8,980 to 0. The slowest now takes 53 ps. The worst pin-to-pin path has +121.2 ps setup margin at TT and -98.2 ps at SS. The band has no registers.

Both tests of the synthesized netlist passed. The [RTL](../../results/layout_runs/hbf_die_band_asap7_1000_ODD1_hard_e1.check/rtl.json) and [routed netlist](../../results/layout_runs/hbf_die_band_asap7_1000_ODD1_hard_e1.check/lec.json) comparisons each proved 9,093 outputs and detected the injected faults. Routing ended with zero violations. The [combined supply drop](../../results/layout_runs/hbf_die_band_asap7_1000_ODD1_hard_e1.check/drop.json) is 28.80 mV against a 35 mV budget.

The [first route](../../results/layout_runs/hbf_die_band_asap7_1000_ODD1_hard.check/drop.json) lost 35.40 mV across the two supply rails. Adding 44 short M6 supply straps between M5 and M7 brought the worst combined drop to 28.80 mV. The components, pins and signal nets in the exported DEF match the original. Use the same routed input for these coordinates.

```bash
python3 flow/lay.py straps hbf_die_band_asap7_1000_ODD1_hard --window 680.0 132.0 803.0 141.4 --window 900.0 56.5 995.0 65.8 --window 572.0 175.0 635.0 184.5
```

**9. router_unit** (X). [Accepted layout](../../flow/plan/judged.md). The first route missed fast-corner register hold by 4.1 ps. Inserting eight HB1 delay cells and rerouting 13 nets brought it to +8.7 ps and preserved +56.3 ps setup at 1 GHz. The final layout has 48,514 cells and five memories. Voltage drop on the two supplies totals 7.28 mV. The stricter stress test gives 977 MHz at TT and -18.3 ps hold at FF.

With the 30 fF test load all 46 output edges exceed 100 ps. The worst is 281 ps, below the 320 ps library limit. Verify the actual loads at integration.

The [reading test](../../results/layout_runs/router_unit_asap7_1000_cg.read/read.json) passed all seven cases over 220,280 directed clocks and one million random clocks. The [RTL comparison](../../results/layout_runs/router_unit_asap7_1000_cg_e1.check/rtl.json) covered 27,152 functions and the [routed netlist comparison](../../results/layout_runs/router_unit_asap7_1000_cg_e1.check/lec.json) covered 14,383. Both detected the two injected faults. The repair is reproducible with `python3 flow/lay.py eco router_unit_asap7_1000_cg --hold 9 --mem 3700` from the original finished database.

**10. hbm_ctrl_ram** (B). 60 ps in hand in the report of the flow; with 132,000 cells and 96 memories the largest of the helpers; its pins and the room for its wires could not be asked without the database. Blocks with that many memories are the ones that ran out of room. The new full-width run has its own tests with eight pseudo-channels.

```bash
python3 flow/lay.py again hbm_ctrl_ram_asap7_1000_cg --src .; go hbm_ctrl_ram_asap7_1000_cg      # without the database: from the synthesis
bash flow/room.sh hbm_ctrl_ram_asap7_1000_cg      # is there room now? Ask when its clock tree stands, before the hours of a routing
python3 flow/lay.py wait hbm_ctrl_ram_asap7_1000_cg --max 90000
python3 flow/lay.py check hbm_ctrl_ram_asap7_1000_cg --mem 6000; go hbm_ctrl_ram_asap7_1000_cg.check
python3 flow/lay.py read hbm_ctrl_ram_asap7_1000_cg; go hbm_ctrl_ram_asap7_1000_cg.read
```

**11. norm_rope_unit** (X). Accepted at 10:46 UTC (29a75d0), 2.6 ps in hand after the routing, 8 before. Its line in `flow/plan/judged.md` and that of `attn_head` were missing until 11:33 UTC (no file `state` in their archives), 8c156e3 brought them.

**12. weight_stage_ctl** (accepted, 29 December). The [ten-buffer revision](../../results/layout_trials/weight_stage_ctl_repair/README.md) has zero TT slew failures and a 7.08 mV combined rail drop. The M4 speed test and the random test compared 2,945,216 clocks without differences. Use the updated timing views in the parent and check the 23.2 ps deficit under the stricter output budget.

Original diagnosis from the clock tree stage. 101 ps in hand inside, -9 at the pins (tk_slot[2]). It leaves its neighbour too little: pt_ready comes 391 ps after the clock pin, pt_valid must stand 275 ps before the tick, so 334 ps are left between them and npu_mid_core needs 380. The flow does not see it, because the job says IO_LATENCY=130 and the tree is 259 ps deep. The two lines below are a proposal, not tried. There is room for the wires (42 % of the tracks, 10 left over after one round). Needs first: more time for the neighbour at pt_ready and pt_valid.

```bash
printf 'set_output_delay [expr {0.92 * $clk_period}] -clock io [get_ports pt_ready]\nset_input_delay [expr {0.49 * $clk_period}] -clock io [get_ports pt_valid]\n' >> flow/weight_stage_ctl.sdc
job weight_stage_ctl_asap7_900_cg_hard IO_LATENCY=260
python3 flow/lay.py again weight_stage_ctl_asap7_900_cg_hard --src .; go weight_stage_ctl_asap7_900_cg_hard
python3 flow/lay.py wait weight_stage_ctl_asap7_900_cg_hard --max 90000
python3 flow/lay.py check weight_stage_ctl_asap7_900_cg_hard; go weight_stage_ctl_asap7_900_cg_hard.check
python3 flow/lay.py read weight_stage_ctl_asap7_900_cg_hard --mem 4000; go weight_stage_ctl_asap7_900_cg_hard.read
```

**13. npu_act_seg** (B). The clock is no problem (390 ps in hand inside, 137 at the pins). Whether its wires find room is open; this page said no until 12:30 UTC on 26 December, and that was wrong. The router of the flow, which holds a quarter of all tracks back, leaves 683,513 after five rounds, nearly everywhere, upright (4,917 wires only pass through, 32 memories cover 83 % of the block). But it counts M5 above memories at about half of its tracks. In the database M5 and M7 have 8,229 tracks free over the full height, and at most 5,409 wires cross any height: 66 %. The second router of the same tool (global_route -use_cugr) with 12.5 % held back leaves 2.5 tracks of wire and 276 of vias too many, of a demand of 7.9 million; attn_head, routed without a violation, gives 0 and 181. It would be the fullest block so far (49 % of the tracks, the fullest finished one by the same count 27 %), and nobody has asked the detailed router: about 45 processor minutes settle it. Needs first: the strip patch (it moves some of its pins); one try with GLOBAL_ROUTE_USE_CUGR=1.

```bash
export GLOBAL_ROUTE_USE_CUGR = 1      # one line more in flow/npu_act_seg.mk; the flow then holds back 12.5 % by itself. Its later repair steps have not been tried with this router
python3 flow/lay.py again npu_act_seg_asap7_1000_cg --src .; go npu_act_seg_asap7_1000_cg
CUGR=1 bash flow/room.sh npu_act_seg_asap7_1000_cg      # asks the second router once the clock tree stands, under a minute of processor time
make it wider, or lead part of the 4,917 through-wires past it, only if the detailed router fails
```

**14. npu_edge_a** (C). The clock is no problem (324 ps in hand inside, 195 at the pins; the stored -118 ps are its own budget for 14 bits of r_side, a remark for the strip). The router of the flow probably finds no way for all wires: places without a track by round of the global router more than 10,000 up to round 4, 8,223 after 6 (47,020, 31,483, 20,078 wires too many in the places listed), all in the upper half (y 70 to 140), sideways: the buses i_data, w_data, y_data and f_d between the memories; none in the half below, which was planned for the 2,048 sideways wires. That still falls, but hbf_link_dev, which found room, had 125 after 5 rounds, and ucie_adapter_wrap 349 after 6. Not tried further. The second router of the tool (global_route -use_cugr, 10 % held back) leaves 675 tracks of wire too many, the most of the five. Its circuit gets ports for the DMA, so wait with it. Needs first: the answer of all 30 rounds; if places are left, the sideways buses led through its lower half.

```bash
unpack npu_edge_a_asap7_1000_cg
bash flow/room.sh npu_edge_a_asap7_1000_cg 30      # decides; about 40 processor minutes. If 0 is left, go on as with the first ones and with "ends" (8 straps); if not:
repeaters of the 2,048 sideways wires into the half below y 70 before the routing (flow/npu_edge_a_pre_cts.tcl is the place; flow/npu_edge_a_place.txt planned it so)
python3 flow/lay.py again npu_edge_a_asap7_1000_cg --src .; go npu_edge_a_asap7_1000_cg
```

**15. npu_hbm_end** passed the [project review](../../results/layout_trials/npu_hbm_end_access/measured/pair/validation/decision.txt) on 30 December with two banks moved. The accepted GDS includes four abstract SRAM types. Use the [placement used by this run](../../results/layout_trials/npu_hbm_end_access/measured/pair/validation/npu_hbm_end_place.txt) and the 95% buffer cap for reproducing this version. Rebuild on changes to ports or controller RTL.

Historical notes for the original placement follow. The clock is no problem (299 ps in hand inside, 318 at the pins, no slow edge). The router of the flow finds no way for all wires: places without a track by round of the global router 3,486 after 2, 2,455 after 4, 2,441 after 6, 2,460 after 8, 2,639 after 10, at x 80 to 135 below y 45, sideways, between the four memories u_pd and the row above: pd_data, hw_data and pw_data on their way to the right edge. The flow stops with an error when one is left (hbf_link_dev, which found room, had 125 after 5 and 1 after 10). With 10 % of the tracks held back instead of 25, the same router comes down to 145 places after ten rounds, and the second router (global_route -use_cugr) leaves 41 tracks of wire too many: short of room, but much less than it looked. Its circuit gets ports for the DMA, so wait with it. Needs first: the four memories u_pd nearer to their pins, or more height.

```bash
flow/npu_hbm_end_place.txt: u_pd stands at x 39 to 116, its pins pd_* and pw_* lie on the right edge at x 244; change places with u_so and u_rq, or raise CORE_H in flow/npu_hbm_end.mk
python3 flow/lay.py again npu_hbm_end_asap7_1000_cg --src .; go npu_hbm_end_asap7_1000_cg
bash flow/room.sh npu_hbm_end_asap7_1000_cg      # is there room now? Ask when its clock tree stands, before the hours of a routing
```

**16. npu_edge_b** (D). 84 ps in hand inside with the finished eng_reduce, 40 at the pins. The router of the flow finds no way for all wires: places without a track by round of the global router more than 10,000 up to round 6 (20,604, 21,858, 18,689 wires too many in the places listed), at the lower edge from x 160 to 360 and beside eng_reduce, sideways: b_d, the four quarter stores, hd_d and hw_d. The flow stops with an error when one is left (hbf_link_dev, which found room, had 125 after 5 and 1 after 10). The strip is not served by it either: pr_addr leaves about 760 ps after the tick, npu_mid_core expects it after 320 (calculated); that needs a register at eng_reduce.sv, line 54, or another budget. One new layout for all three. The second router of the tool (global_route -use_cugr, 10 % held back) leaves 477 tracks of wire too many. Its circuit gets ports for the DMA, so wait with it. Needs first: room for the sideways buses; the finished eng_reduce in place of its outline; a register or another budget for pr_addr.

```bash
places or height first (flow/npu_edge_b_place.txt, flow/npu_edge_b.mk), and pr_addr
python3 flow/lay.py again npu_edge_b_asap7_1000_cg --src .; macro npu_edge_b_asap7_1000_cg eng_reduce_asap7_900_cg_hard; go npu_edge_b_asap7_1000_cg
bash flow/room.sh npu_edge_b_asap7_1000_cg      # is there room now? Ask when its clock tree stands, before the hours of a routing
python3 flow/lay.py read npu_edge_b_asap7_1000_cg; go npu_edge_b_asap7_1000_cg.read
```

**17. npu_mid_core** (C). -35 ps inside and -12 at the pins with the finished swiglu_lane (949 MHz in the stored estimate), until weight_stage_ctl gives it more time. Whether the wires find room is open: 137,248 are left over after one round of the global router, in the upper right half, sideways: r_data, y_data of the gathering and by_i; hbf_link_dev began with 31,217 and ended at none, more rounds were not tried here. Needs first: weight_stage_ctl with more time at pt_*; the finished swiglu_lane in place of its outline.

```bash
after weight_stage_ctl:
python3 flow/lay.py again npu_mid_core_asap7_1000_cg --src .; macro npu_mid_core_asap7_1000_cg weight_stage_ctl_asap7_900_cg_hard; macro npu_mid_core_asap7_1000_cg swiglu_lane_asap7_900_cg_hard; go npu_mid_core_asap7_1000_cg
bash flow/room.sh npu_mid_core_asap7_1000_cg      # is there room now? Ask when its clock tree stands, before the hours of a routing
python3 flow/lay.py read npu_mid_core_asap7_1000_cg; go npu_mid_core_asap7_1000_cg.read
```

**18. npu_rd_lane** (accepted, 29 December). [R2](../../results/layout_trials/npu_rd_lane_timing/measured/spacing/decision.txt) has a 14.12 mV combined rail drop. The SRAMs are abstract and account for 0 mW. Use the R2 timing views in npu_flash_end. Allow for the −507.6 ps SS setup result at 1 GHz.

Original diagnosis from the clock tree stage. -92 ps inside, -176 at the pins, FF hold -43. It is the clock tree, not the logic: the ticks lie 848 to 1,287 ps behind the pin at the lower edge of a block 1,021 um high; the worst path needs 839 ps and loses 253 to the ticks. With even ticks it would have 161 in hand (calculated). Whether the wires find room is open: 3,647 are left over after one round of the global router, in the upper right corner (y 700 to 890), upright: the bus brd; hbf_link_dev began with 31,217 and ended at none, more rounds were not tried here. Needs first: a planned clock tree.

```bash
a clock plan for flow/npu_rd_lane.mk after the pattern of flow/npu_flash_end_clock.tcl (flow/clock_plan.tcl)
python3 flow/lay.py again npu_rd_lane_asap7_1000_cg --src .; go npu_rd_lane_asap7_1000_cg
bash flow/room.sh npu_rd_lane_asap7_1000_cg      # is there room now? Ask when its clock tree stands, before the hours of a routing
its new depth into flow/npu_flash_end_depths.txt
```

**19. hbf_rd_core** (C). 32 ps in hand inside, 57 at the pins; SS hold -3 before the last repair. Whether the wires find room is open: 3,179,919 are left over after one round of the global router, over its whole height and worst at y 190: the pages (grp, cd), fw_data and the crossbar; hbf_link_dev began with 31,217 and ended at none, more rounds were not tried here. Its own script (flow/hbf_rd_core_pre_grt.tcl) holds back 95 and 85 %, which leaves still less. Its job names a decoder that is not stored (d1): use the accepted d2. Needs first: an answer whether its wires find room, and probably other places.

```bash
unpack hbf_rd_core_asap7_1000_cg_c3
ADJ="M2=0.60 M3=0.50" bash flow/room.sh hbf_rd_core_asap7_1000_cg_c3 6      # one round took 6 processor minutes; if the places do not fall:
other places (flow/hbf_rd_core.mk) and lower shares in flow/hbf_rd_core_pre_grt.tcl
python3 flow/lay.py again hbf_rd_core_asap7_1000_cg_c3 --src .; macro hbf_rd_core_asap7_1000_cg_c3 <each finished part>; go hbf_rd_core_asap7_1000_cg_c3
```

**20. hbf_dat** (D). The clock is no problem (91 ps in hand inside; -2 at the pins, ck_th_i to ck_th_o). Its circuit has changed since, too (hbf_way.sv), so it starts from the synthesis anyway. Short of room: 398 places after 30 rounds. flow/hbf_dat.mk lets the flow go on all the same (-allow_congestion), but the run was cut before the detailed router, so nobody knows whether that one copes; the second router (global_route -use_cugr, 12.5 % held back) leaves 132 tracks of wire too many. Needs first: other pins of its memories or a wider block.

```bash
move the pins of the data memories (lay/write/rams, flow/ram_macro.py) or widen the block
python3 flow/lay.py again hbf_dat_asap7_1000_cg_v4 --src .; go hbf_dat_asap7_1000_cg_v4
bash flow/room.sh hbf_dat_asap7_1000_cg_v4      # is there room now? Ask when its clock tree stands, before the hours of a routing
```

**21. attn_group** (C). 13 ps in hand inside with the finished rows (u_row/m_we to a memory), FF hold at 0.3 ps. Whether the wires find room is open: 528,600 are left over after one round of the global router, in the left 40 %, upright, between the memories and the rows: the wires into the rows and the bus ld_data; hbf_link_dev began with 31,217 and ended at none, more rounds were not tried here. 292 of 1,440 outputs are too slow for 30 fF, and in the tile the blocks touch: do all of it in one new layout. Needs first: the finished fp8_row_core in place of its outline (the outline in the repository has no Liberty file); stronger outputs; probably more width.

```bash
unpack attn_group_asap7_1000_cg
bash flow/room.sh attn_group_asap7_1000_cg 6      # if the places do not fall: more width at the left of the rows (flow/attn_group.mk, flow/attn_group_place.txt; the tile with it)
flow/host_ports.tcl for the outputs
python3 flow/lay.py again attn_group_asap7_1000_cg --src .; macro attn_group_asap7_1000_cg fp8_row_core_asap7_900_cg_hard; go attn_group_asap7_1000_cg
python3 flow/lay.py read attn_group_asap7_1000_cg; go attn_group_asap7_1000_cg.read
```

**22. hbf_die_band ODD0** (X). The [accepted even band](../../flow/plan/judged.md) drives a 30 fF load at each output. Near-pin buffers brought the number of edges over 100 ps from 9,056 to 11. The slowest now takes 245 ps. The worst pin-to-pin path has +125.7 ps setup margin at TT and -40.4 ps at SS. The band has no registers.

Both tests of the synthesized netlist passed. The [RTL](../../results/layout_runs/hbf_die_band_asap7_1000_ODD0_hard_v2.check/rtl.json) and [routed netlist](../../results/layout_runs/hbf_die_band_asap7_1000_ODD0_hard_v2.check/lec.json) comparisons each proved 9,093 outputs and detected the injected faults. Routing ended with zero violations. The [combined supply drop](../../results/layout_runs/hbf_die_band_asap7_1000_ODD0_hard_v2.check/drop.json) is 31.20 mV against a 35 mV budget.

The 100 ps threshold is a flag for integration. The 320 ps library limit was met on all outputs, compared with 3,191 over the limit before buffering. The [edge report](../../results/layout_runs/hbf_die_band_asap7_1000_ODD0_hard_v2/output_edges_TT.txt) lists all 11 flagged pins. They belong to the 100 MHz reference interface, on `m_rsp[0..7]` and `s_cmd[9..11]`.

**23. attn_trunk v2** is accepted for the current two-port tile (`NR=64`). The old GDS inverted all 53 remote result bits. Rebuilding with the corrected output buffers preserved polarity. Referencing the outputs to the forwarded `ck_h` clock showed a 115.6 ps setup shortfall. Moving both register banks closer to the head kept all 397 pins in place and raised the margin to +228.2 ps with the same 390 ps budget. Register hold margins are +55.9, +84.1 and +38.2 ps at TT, SS and FF. Check reset release at the tile interface because the TT input removal slack is −75.9 ps.

The [three direct tests](../../tb/attn/test_trunk.py) covered both clock phases, reset during traffic, walking ones and zeros, and continuous results. They passed against the [synthesis input](../../results/layout_runs/attn_trunk_asap7_1000_cg_v2.read/read.json) for 8,456 clocks and on the [finished netlist](../../results/layout_runs/attn_trunk_asap7_1000_cg_v2.sim/sim.json). The bench detected all three injections into the clock, reset and data paths. Formal comparisons covered 774 and 566 functions. One swap between equivalent clock branches was neutral. The other three proof mutations were detected.

**24. pe_group_fp4** v2 is accepted. All 32 row macros match their checked GDS. Fast-corner hold improved from −13 ps to +11.3 ps. The optional stricter timing check still misses hold by 31.1 ps at TT. Combined voltage drop is 33.78 mV. The separate rule deck reports eight M4.S.5 wire markers and none in the supply grid.

```bash
python3 flow/lay.py again pe_group_fp4_asap7_1000_v2 --src .; go pe_group_fp4_asap7_1000_v2
python3 flow/lay.py wait pe_group_fp4_asap7_1000_v2 --max 90000
python3 flow/lay.py check pe_group_fp4_asap7_1000_v2; go pe_group_fp4_asap7_1000_v2.check
python3 flow/lay.py read pe_group_fp4_asap7_1000_v2; go pe_group_fp4_asap7_1000_v2.read
```

**25. mac_tile_fp4_core** (W). The [32-row reading test](../../results/layout_runs/mac_tile_fp4_core_asap7_1000_ROWS32XA_W12.read/read.json) passed all eight cases at XA_W=12 with the four v2 groups. All 23,936 results matched the integer reference. The simulator and the synthesis input (`506818ac0fdd`) agreed for 53,457 directed clocks and 127,232 random clocks. Both values appeared on 7,077 of 7,082 compared bits. Each token takes two clocks on the result bus. The bench now spaces short groups to avoid collisions when the token count changes.

The archived clock tree predates the strip pin changes and used outlines for the groups. Its +98 ps inside and +48 ps at the pins are estimates. Rebuild from synthesis before routing and check the activation read enable at strip level.

```bash
python3 flow/lay.py again mac_tile_fp4_core_asap7_1000_ROWS32XA_W12 --src .; go mac_tile_fp4_core_asap7_1000_ROWS32XA_W12      # a new floorplan needs no "ends"
python3 flow/lay.py wait mac_tile_fp4_core_asap7_1000_ROWS32XA_W12 --max 90000
python3 flow/lay.py check mac_tile_fp4_core_asap7_1000_ROWS32XA_W12; go mac_tile_fp4_core_asap7_1000_ROWS32XA_W12.check
python3 flow/lay.py read mac_tile_fp4_core_asap7_1000_ROWS32XA_W12; go mac_tile_fp4_core_asap7_1000_ROWS32XA_W12.read
```

**26. npu_spine** (X). The [new standalone layout](../../results/layout_trials/npu_spine_depth/README.md) passed on 29 December. Use the rst3 output instead of the archived layout with the mismatched pin map. The new version balances 15 clock outputs using estimated child depths, and adds three delay cells to the shared reset. Both proofs and all three hold corners pass. The slow corner has one 101 ps edge. The two supply drops sum to 13.98 mV. Confirm loads and repeat the clock measurements with routed children before accepting the strip.

**27. npu_flash_end** (W). A clock-tree trial used the accepted adapter and host, with a provisional 817 ps read-lane depth. Rebuild after the lane passes. The following figures describe the earlier trial. With the original outlines -695 ps inside and hold -896: its clock plan counts with depths of 350, 250 and 300 ps, the outlines say up to 1,287, 470 and 426. The stored -421 ps are older than these outlines. There is room for the wires (8 % of the tracks, none left over after one round). Needs first: npu_rd_lane, npu_link_host and ucie_adapter_wrap accepted; a new clock plan (flow/npu_flash_end_depths.txt).

```bash
flow/npu_flash_end_depths.txt: depths from the views/ of the three finished runs
python3 flow/lay.py again npu_flash_end_asap7_1000_cg --src .; macro npu_flash_end_asap7_1000_cg <each of the three finished runs>; go npu_flash_end_asap7_1000_cg
```

**28. hbf_base_die_ch** (W). -137 ps in the handshakes between cores; t5 is a trial and is not routed any further. Six of its nine cores are accepted. It still needs ucie_adapter_wrap, hbf_rd_core, hbf_dat and two register stages in the frozen hbf_channel.sv.

```bash
docs/handover/chan.md, section 4: trial t6 with the two register stages
```

**29. npu_strip** (W). Placed with outlines; 120 slow edges at its own few cells. At least three of its seven cores have no room for their wires today; their new sizes change it. Needs first: npu_spine, npu_act_seg, npu_edge_a, npu_edge_b, npu_mid_core, npu_hbm_end, mac_tile_fp4_core accepted.

```bash
python3 flow/lay.py again npu_strip_asap7_1000_cg --src .; macro npu_strip_asap7_1000_cg <each finished core>; go npu_strip_asap7_1000_cg
```

**30. npu_channel** (W). Its wires are drawn by a script, no fault with outlines. Needs first: npu_strip and npu_flash_end accepted.

```bash
python3 flow/lay.py again npu_channel_asap7_1000_cg --src .; go npu_channel_asap7_1000_cg
```

**31. attn_tile** (W). The target is 128 rows and two result ports (`NR=64`). Reuse the accepted head, repaired turn, spine and trunk v2. The [two-port trial](../../results/layout_trials/attn_tile_asap7_1000_BANK_LG6_cg_probe) connected both supplies, constrained all forwarded clocks and passed connectivity. It still uses sixteen group outlines. Close reset and hold timing and repeat with the accepted group.

```bash
python3 flow/lay.py again attn_tile_asap7_1000_cg --src .; go attn_tile_asap7_1000_cg
```

**32. hbf_die_pins**: Routed without a violation; others then corrected its budgets at the pins and one line of the sign-off, and added 118 pieces of supply strap at its upper edge (72 mV of voltage drop before, 28 after, 35 allowed). 1,003 MHz typical with its pins.

**33. block_topk**: The first forecast that could be tested: asked before the routing 163 ps inside, 104 at the pins, 1,195 MHz, chance 77 %; signed off 157, 82 and 1,186.

**34. attn_head**: The second forecast that could be tested: 53 ps in hand before the routing, a loss of 10 to 13 in the middle, chance 70 %; signed off 39 ps, 1,041 MHz. Voltage drop 10 mV calculated for the rows above its last strap; measured there 3.3 mV on VDD and 3.9 on VSS. Its worst places, 11.0 and 9.8 mV, stand in the channels between the memories, at clock buffers in short rows that get their current from one end only. The accepted two-port head is the selected version. Its archive lacks the file state, and the judge leaves such runs out; with that file added it writes the line that stands in flow/plan/judged.md since 8c156e3. With 30 fF at every output 296 of 1,459 edges take longer than the 320 ps of the library (275 of them forecast), with the loads that they have in the tile none at the edge that touches attn_turn, 223 at the tile's own pins on its right side.

## 4. Where the forecast comes from

All layouts that went the whole way until 08:10 UTC; `attn_head` came later and is used as a test below. With a star: as it was routed, before a quick repair of the finished layout (the accepted run is its copy `_e1`), so the hold of two of them is still negative here. The clock is the one between registers. For `hbf_die_pins` and `attn_trunk` the flow gives the clock of a path at a pin, which cannot be compared, and the sign-off of the band has no clock between registers.

| Layout | Cells | Memories | Cells fill, % | Clock at clock tree / global routing / signed off, MHz | Period signed off minus global routing, ps | Hold TT / SS / FF, ps | Processor min per 1,000 cells: global / detailed routing | Peak memory, GB: global / detailed / report |
|---|---|---|---|---|---|---|---|---|
| block_topk | 75,599 | - | 58 | 1,195 / 1,173 / 1,186 | -9 | +22 / +36 / +7 | 0.29 / 0.67 | 1.3 / 1.8 / 2.0 |
| hbf_blk | 30,293 | 15 | 79 | 1,116 / 1,104 / 1,094 | +8 | +13 / +26 / +3 | 0.16 / 0.52 | 0.8 / 0.8 / 1.7 |
| hbf_mgt * | 31,568 | 1 | 48 | 1,221 / 1,196 / 1,204 | -5 | +29 / +49 / +13 | 0.22 / 1.21 | 0.7 / 1.2 / 1.2 |
| hbf_boot | 40,715 | - | 25 | 1,019 / 1,007 / 1,014 | -7 | +30 / +56 / +8 | 0.37 / 1.02 | 0.9 / 1.3 / 1.9 |
| hbf_cmd | 15,546 | - | 27 | 1,681 / 1,781 / 1,826 | -14 | +34 / +55 / +16 | 0.23 / 0.49 | 0.5 / 0.9 / 0.7 |
| hbf_sbreg | 6,861 | - | 57 | 1,661 / 1,615 / 1,626 | -4 | +44 / +63 / +29 | 0.37 / 0.55 | 0.3 / 0.7 / 0.4 |
| hbf_rd_port | 42,707 | - | 67 | 1,159 / 1,133 / 1,103 | +24 | +25 / +40 / +14 | 0.22 / 0.50 | 0.7 / 1.1 / 1.2 |
| hbf_rd_dir | 28,098 | - | 50 | 1,213 / 1,196 / 1,203 | -5 | +52 / +77 / +35 | 0.23 / 0.37 | 0.6 / 1.0 / 0.9 |
| hbf_ecc_dec | 83,780 | - | 51 | 1,111 / 1,110 / 1,039 | +61 | +24 / +47 / +7 | 0.17 / 0.49 | 1.3 / 1.8 / 2.4 |
| hbf_wr_ctl * | 22,913 | 13 | 61 | 1,195 / 1,170 / 1,162 | +6 | +10 / +43 / -11 | 0.23 / 0.95 | 0.7 / 0.9 / 1.6 |
| hbf_wr_dir | 41,558 | - | 63 | 1,325 / 1,318 / 1,261 | +34 | +25 / +42 / +13 | 0.22 / 0.78 | 0.7 / 1.1 / 1.2 |
| hbf_sync_all | 1,374 | - | 58 | 3,348 / 3,287 / 3,270 | +2 | +47 / +68 / +32 | 0.16 / 0.27 | 0.2 / 0.6 / 0.3 |
| hbf_die_aon * | 17,229 | - | 38 | 1,161 / 1,161 / 1,147 | +10 | +3 / +15 / -8 | 0.15 / 0.33 | 0.5 / 0.8 / 0.6 |
| hbf_base_die_fdi | 170 | - | 58 | 4,122 / 4,080 / 4,123 | -3 | +66 / +97 / +46 | 0.28 / 0.41 | 0.2 / 0.6 / 0.2 |
| hbf_sbreg_host | 5,434 | - | 56 | 1,328 / 1,299 / 1,313 | -8 | +50 / +74 / +34 | 0.44 / 0.61 | 0.3 / 0.7 / 0.4 |
| npu_disp * | 27,891 | 7 | 80 | 1,195 / 1,155 / 1,139 | +12 | +21 / +35 / +10 | 0.46 / 1.08 | 0.7 / 1.1 / 1.2 |
| swiglu_lane | 23,706 | - | 54 | 1,143 / 1,112 / 1,124 | -9 | +23 / +40 / +11 | 0.17 / 0.35 | 0.5 / 0.9 / 0.7 |
| eng_reduce | 35,510 | - | 55 | 1,260 / 1,225 / 1,249 | -15 | +20 / +34 / +8 | 0.36 / 0.59 | 0.7 / 1.1 / 1.1 |
| router_top4 | 41,810 | - | 58 | 1,118 / 1,119 / 1,121 | -1 | +19 / +32 / +8 | 0.37 / 0.78 | 0.8 / 1.3 / 1.3 |
| fp8_row_core | 27,576 | - | 63 | 1,088 / 1,097 / 1,090 | +6 | +35 / +54 / +22 | 0.22 / 0.57 | 0.6 / 1.1 / 0.9 |
| hbf_die_band (earlier even layout, superseded) | 54,222 | - | 4 | 958 / 1,134 / - | - | - / - / - | 0.07 / 0.66 | 2.7 / 3.0 / 4.2 |
| hbf_die_pins * | 43,000 | - | 3 | 978 / 989 / - | - | +12 / -53 / -13 | 0.07 / 0.79 | 2.1 / 3.1 / 9.6 |
| attn_trunk (original, replaced by v2) | 2,268 | - | 2 | 3,999 / 2,452 / - | - | +55 / +83 / +37 | 0.04 / 0.69 | 0.4 / 0.7 / 1.0 |

- **Clock between registers, signed off against the estimate after the global routing** (20 accepted ones): the period changed by -15.5 / -6.6 / -1.9 / +10.5 / +61.3 ps (smallest, quartiles, largest); 13 of the 20 stay within 1.2 %. Against the estimate after the clock tree: -47 / +7 / +10 / +24 / +62 ps, that is 1.3 % slower in the middle.
- **What the loss depends on**: most of all on size and on long, dense logic. `hbf_ecc_dec` (84,000 cells) lost 60 and 61 ps in its two runs, `hbf_wr_dir`, `hbf_wr_ctl` and `hbf_blk` 34 to 43 ps in some of theirs; `block_topk` (76,000 cells) lost nothing. Memories inside and the filling of the block show no clear effect (-11 to +43 ps with memories, -16 to +61 without). Clock gates are in nearly all of them, so their share cannot be told.
- **Wires from pin to pin make the flow's own estimate worthless**: for `hbf_die_pins` and `attn_trunk` (2 to 3 % filled) it said -11 and -170 ps after the global routing, the sign-off -214 and -364 (own budgets). The reason is the clock at the pins, not the router. The questions of the sign-off, put before the routing, gave the right verdict for them, too.
- **These questions put before the routing gave the verdict of the sign-off in 9 of 9 blocks** (7 accepted, 2 refused then). They are good for the verdict, not for the amount, once a block is built again from the synthesis: `attn_turn` came out with 11.7 ps instead of 112. At the pins the slack then moved by -136 to +95 ps, in seven of the nine by less than 45. One of the nine does not count any more: for `hbf_die_pins` the rule at the pins was wrong and has been corrected (9073af5); with the new one it meets 1 GHz. What still refused it was its voltage drop, and these questions do not look at that; 118 more straps cured it.
- **The timing says nothing about room for the wires.** `npu_hbm_end` and `npu_act_seg` have 299 and 390 ps in hand, and the router of the flow finds no way for their wires. Nor does one round of the global router decide: `hbf_link_dev` had 31,217 wires left over after it and none at the end, `hbf_dat` only 17,848 and failed. What tells them apart is whether the number of places still falls: `hbf_link_dev` 125 after 5 rounds, 1 after 10; `hbf_dat` 693 after 10, 399 after 15, 398 after 30.
- **Voltage drop**: `hbf_die_pins` lost 72 mV where 8.0 um of dense rows lie above its last strap of M6. Asked of eight blocks that can be routed now or after a small change and have straps of M6 of their own (`tools/gap.tcl`), the worst was `attn_head` with 3.75 um at two thirds of that density: 10 mV by the square of the length (calculated). Those rows lose 3.3 mV on VDD and 3.9 on VSS in the finished layout, a third of that. The worst places of `attn_head`, 11.0 and 9.8 mV, stand elsewhere: in the channels between its memories, at clock buffers in short rows that get their current from one end only. No other cause of a voltage drop has been looked at.
- **Hold**: the reserve of the last repair (20 to 60 ps) shrinks by 4 ps in the middle and by 21 at most until the typical corner of the sign-off; the fast corner takes another 11 to 22 ps. So a block whose repair aims at 30 ps or more should pass; `attn_group` (0.3 ps at FF with its finished rows) and `npu_edge_b` (6.3) have little to give before the repair.
- **Slow edges** before the routing say little: seven of the accepted blocks had 16 to 160 of them after the clock tree, none after the repairs of the global routing, and the sign-off found a single one (`hbf_wr_ctl`).
- **Two forecasts could be tested**, made before the results were known. `block_topk`: 1,195 MHz, 163 ps inside, 104 at the pins, 77 %; signed off 1,186 MHz, 157 and 82 ps, accepted; memory 1.27 / 1.78 / 2.01 GB forecast, 1.26 / 1.77 / 2.04 measured. `attn_head`: 53 ps inside, 205 at the pins, room for the wires, 70 %; signed off 39 and 233 ps, 1,041 MHz, no routing violation, accepted; memory 1.40 / 1.72 / 2.59 GB forecast, 1.39 / 1.84 / 2.49 measured; detailed routing 69 processor minutes forecast, 59 measured.
- **First tries of 24 blocks**: 12 accepted at once, 4 after a quick repair of the finished layout (`ends`, `eco` or `straps`), 6 needed a new layout, 2 are routed and not accepted. No detailed routing of the 35 that ran has left a violation; what stops a block is the global routing (`hbf_dat`).
- **Spread**: 28 runs of 22 blocks, most of them small, almost none with thousands of wires passing through. A chance of 90 % here means "nothing in sight that speaks against it", not nine of ten.

## 5. Traps

- **A fresh clone starts from the synthesis again** (tried with `make -n`): the files of the memories and outlines in `lay/` get the date of the checkout, newer than the databases, and `make` then repeats everything. `hbf_link_dev` would lose its stored global routing (21 processor minutes). With an old date on all of them it goes on where it should; `unpack` does that. The README of `layout-databases` does not say it yet.
- **Finished blocks as macros need two more files**: most of their archives hold no GDS (it is in `gds/`), and those of `hbf_sbreg_host`, `eng_reduce`, `router_top4`, `hbf_boot`, `block_topk` and `attn_head` no file `state`, so the queue would route them once more, and `flow/judge.py` leaves them out. `macro` does both.
- **The daemon starts every waiting job**, also the parts named in `after` whose archive is not unpacked: these begin with their synthesis. Use `go` for one block at a time, or unpack all parts first.
- **`lay.py start` does not exist.** `ends` and `eco` need a run in state `done` and make a new run `<run>_e1`.
- **An empty `4_1_cts.odb`** stands in the archives of finished blocks: the stages in between were thrown away. The history of the branch still holds the older archives (`git log origin/layout-databases -- <run>.tar.xz`).
- **A changed `.sdc` does not reach a stored database**: `4_cts.sdc` keeps the old values. After a change at the pins start anew with `again <run> --src .`.
- **Scripts that do not run in a clone**: `lay/npu/joints.py`, `attn_joints.py` and `spine_model.py` need `lay/npu/strip.json` or `lay/npu/try/`; others hold `$S` or `@ROOT@` (HANDOVER.md, section 3, says how to replace it).
