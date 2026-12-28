# Layout progress on 28 December 2026

The project has [35 accepted layouts](../layout_state.md), including the clock-domain-crossing test structure. The new one is [the NPU link host](../../results/layout_runs/npu_link_host_asap7_1000_cg). The [remaining 18](../../results/layout_trials/remaining_18.json) are at different stages. A checkpoint records work done in a particular run. Only the [project checks](../../flow/plan/judged.md) determine acceptance.

The host reroute removed 153 opens and 13 typical-corner slew violations. Both equivalence checks passed. The host has 51.5 ps left under the common pin rule and misses its own tighter budget by 7.9 ps. The extra derated TT hold check gives −8.8 ps. Recheck the interface in the assembled flash end.

## Eleven blocks with implementation work

| Block | Work in this batch | Still to check |
|---|---|---|
| npu_hbm_end | Reached detailed routing. Compared three memory placements. The reading test matched over 1,945,216 directed clocks and one million random clocks. | Resolve detailed routing violations and recheck power. |
| hbm_ctrl_ram | Reached global routing with 96 SRAMs. All 20 reading tests matched over 1,959,773 directed clocks and one million random clocks. | Congestion, extraction and post-route checks. |
| attn_group | Ran global routing with eight accepted FP8 rows. The first route had congestion. | Check the repaired route and complete the reading tests. |
| weight_stage_ctl | Rebuilt the clock tree with 260 ps of I/O latency and [revised pin budgets](../../results/layout_trials/weight_stage_ctl_asap7_900_cg_hard/weight_stage_ctl.sdc). The global router handled 81,587 nets. Detailed routing is underway. | Check pt_ready and pt_valid in the middle core. |
| npu_rd_lane | Tested the clock and data delay changes below and entered global routing with the new delays. | Extracted setup, hold, transition times and integration budgets. |
| npu_edge_a | Rebuilt the clock tree and moved the two memories near the worst congestion. The setup miss fell from 109.5 to 50.3 ps. | Check access to i_data and f_d, the remaining congestion, and detailed routing. |
| npu_edge_b | Rebuilt with the accepted eng_reduce and ran the same congestion test. | Verify via access in detailed routing. |
| mac_tile_fp4_core | Placed four accepted v2 groups and finished clock-tree synthesis. The tight output constraints leave −360.9 ps setup slack. Eight reading workloads matched. | Check clock balance and route the groups together. |
| npu_act_seg | Matched the saved reading test to the RTLIL, built the power grid and reached global placement. | Complete the new placement and route between the 32 SRAMs. |
| hbf_dat | Started synthesis with the revised SRAM shape and bank locations. | Check routing around the memory banks. |
| hbf_rd_core_c3 | Produced canonical RTLIL with the current read port, directory and decoder. | Check memory placement, skew and handshakes. |

### Read lane at 1 GHz

The [new clock plan](../../results/layout_trials/npu_rd_lane_asap7_1000_cg) uses two vertical branches around the four 4,096 × 128 memories. At the clock-tree checkpoint, the estimated internal TT setup margin was −43.2 ps and fast hold was −17.0 ps. Two delayed clock inputs on the retry paths and six delayed data inputs on dr_slot improved the worst margins. The table uses placement parasitics. The 255 output buffers inserted by host_ports preserved the internal margins. No change was made to the clock period or I/O constraints.

| Estimated margin in ps | Typical | Fast | Slow |
|---|---:|---:|---:|
| Internal setup | +3.04 | +159.48 | −467.47 |
| Internal hold | +53.36 | +6.10 | +7.67 |
| Input setup under the block budget | −34.42 | +41.85 | −140.37 |
| Output setup under the block budget | −39.11 | +84.93 | −280.35 |

Four unconstrained output bits come from the static lane ID. The parent ties the ID to the lane number. See [the existing constraint](../../flow/npu_rd_lane.sdc) and [parent RTL](../../rtl/npu/npu_rd_core.sv).

To reproduce the trial in a separate run, use the lane files in the trial folder as the flow inputs. Set IO_LATENCY to 720 ps, SLEW_MARGIN to 40 and PRE_GLOBAL_ROUTE_TCL to `/proj/flow/npu_rd_lane_pre_grt.tcl`. The hook expects the same eight synthesized pins. The trial settings remain separate from the released flow until the routing and proofs pass.

### Weight controller and middle core

A [separate timing check](../../results/layout_trials/weight_stage_ctl_asap7_900_cg_hard/handshake.json) followed the path from u_stage/pt_ready through the middle core to u_stage/pt_valid. With the parent clock tree and placement parasitics at 1 GHz, the outline gave −49.616 ps of setup slack. Replacing just its Liberty model with one generated from the global route of weight_stage_ctl gave +63.994 ps. The worst measured combinational delay between those two pins in that experiment was 386.995 ps. This result applies only to this loop. The parent still needs a fully routed timing check. With its own 900 ps clock and the tight pt_ready constraint, the controller has a −44.958 ps output miss, +9.103 ps internal setup and +41.485 ps hold.

### Congestion measurements

The first comparison ran CUGR for three iterations with a 10% routing adjustment on M2 through M7 after clock-tree synthesis. Run `CUGR=1 ADJ=M2-M7=0.1 bash flow/room.sh <run> 3` on the corresponding checkpoint. The overflow columns measure demand above capacity. Detailed routing counts violations separately.

| Trial | Wire overflow | Via overflow | Worst edge |
|---|---:|---:|---:|
| [HBM, swapped](../../results/layout_trials/npu_hbm_end_asap7_1000_cg_stagger/room.json) | 2,660.90 | 409.01 | 6.52 |
| HBM, staggered | 1,024.94 | 352.44 | 9.43 |
| HBM, inset | 1,226.77 | 391.30 | 8.65 |
| [Edge A](../../results/layout_trials/npu_edge_a_asap7_1000_cg/congestion.json) | 517.40 | 484.02 | 4.20 |
| [Edge A, shifted](../../results/layout_trials/npu_edge_a_asap7_1000_cg_corner/congestion.json) | 66.49 | 426.23 | 1.32 |
| [Edge B](../../results/layout_trials/npu_edge_b_asap7_1000_cg/congestion.json) | 19.60 | 508.93 | 1.70 |

The staggered HBM trial lowered total wire overflow by 61.5% and increased the peak. The slew margin also changed from 35% to 45%. The inset trial allowed more hold buffers. Keep the original route for comparison.

For edge A, the trial shifts the first two FIFO memories of lane zero right by 5.184 µm and down by 5.184 µm, keeping the same RTL and block outline. Comparing the two [OpenDB checkpoints](../../results/layout_trials/npu_edge_a_asap7_1000_cg/corner_geometry.json) confirmed identical locations for all 13,119 signal pins, zero overlapping memories and connected VDD and VSS in both. The first memory now has 8.100 µm to its left and 5.832 µm above, up from 2.916 and 0.648 µm. The gap to the next column fell from 11.232 to 6.048 µm. At the clock tree, hold slack rose from 28.961 to 30.293 ps. The revised placement used 44,032 standard cells, up from 42,672.

The shifted [placement](../../results/layout_trials/npu_edge_a_asap7_1000_cg/corner_place.txt) reduced the wire overflow by 87.1%, via overflow by 11.9% and worst edge overflow by 68.6%. The number of wire markers fell from 451 to 104. The busiest remaining 20 µm square is near x = 200 µm, y = 120 µm. The routing queue now uses this placement after npu_hbm_end. The baseline and trial have identical canonical RTLIL, synthesized Verilog and synthesis databases. To reproduce it, use the same synthesized design, change only npu_edge_a_place.txt in the new run, then rebuild the floorplan, placement and clock tree before running CUGR.

A second comparison increased the iteration limit from 3 to 30. Both runs stopped automatically when the last two iterations each removed less than one track of overflow. The [original](../../results/layout_trials/npu_edge_a_asap7_1000_cg/congestion_30.json) stopped at 26 iterations with 436.17 wire overflow and 453.79 via overflow. The [shifted placement](../../results/layout_trials/npu_edge_a_asap7_1000_cg_corner/congestion_30.json) stopped at 18 with 29.64 and 404.04. Wire overflow fell by 93.2% with this limit. Both runs still reported congestion. This comparison uses the same iteration cap, with a different stopping point for each run.

## Seven provisional assemblies

| Block | Trial and dependency |
|---|---|
| attn_tile | [Two-port, 128-row tile](../../results/layout_trials/attn_tile_asap7_1000_BANK_LG6_cg_probe) with the accepted head, trunk, spine and turn. All 39,660 nets passed the connectivity check. All 26 previously unclocked pins now have clocks. Both wiring proofs passed, with two injected faults found in each. Replace the 16 group outlines, close reset and hold timing and repeat all checks. |
| npu_flash_end | Reached clock-tree synthesis with the accepted adapter and a trial copy of the host timing model. Omitted VDD and VSS from the logic interface for wildcard port binding and retained the physical supply pins. Used provisional clock depths of 817 ps for the lane, 378 ps for the host and 355 ps for the adapter. Repeat with the final read lane. |
| npu_spine | Built a clock tree from estimated downstream delays. The trial passed a directed test and a million random clocks. Update the delays when the actual children are ready. |
| npu_mid_core | Completed clock-tree synthesis with the accepted swiglu_lane and an outline for the weight controller. See the timing experiment above. |
| npu_strip | Reached a CTS checkpoint with seven provisional child models. No local timing result is available. |
| npu_channel | Reached a CTS checkpoint with strip and flash end outlines. No local timing result is available. |
| hbf_base_die_ch | Synthesized with seven accepted blocks and two outlines. Replace hbf_rd_core and hbf_dat before final checks. |

## SRAM assumptions

[The project generator](../../flow/ram_macro.py) derives 1R1W memory outlines from the single-port ASAP7 fakeram reference. It assumes 1.5 times the reference area and 1.15 times the clock-to-output delay. A 218 ps reference gives about 251 ps at TT. The generator emits a LEF, three Liberty views and a Verilog black box. Large logical words are split into columns up to 132 bits wide.

The 80 reference LEF files checked into the memory folders represent 53 distinct macro names. Their geometries and the timing data in 240 Liberty files match the generator. For older internal power tables, [read_ram](../../flow/busy.tcl) adds the four read and write activity cases. The project models memory area, routing obstructions and timing. Physical SRAM bit cells, characterized foundry views and sign-off of the complete memories remain outside these results.

Nine of the remaining blocks instantiate [1R1W macros directly](../../results/layout_trials/sram_usage.json). Count a block once and stop at hard macro boundaries. Seven mapped designs contain 286 instances in total. The canonical RTLIL for hbf_dat and hbf_rd_core_c3 contains another 11 and 44 respectively. The latter counts can change during synthesis. This gives 341 direct instances across one copy of each of these nine designs. A full-chip count would require the final hierarchy.

For the hbf_dat trial, the eight 2,048 × 128 memories have a [different aspect ratio](../../results/layout_trials/hbf_dat_asap7_1000_cg_v4/ram2p_2048x128.json). Regenerating the LEF and the three Liberty files at 100.656 × 165.888 µm reproduced the four trial views byte for byte. Use those views with the [trial placement](../../results/layout_trials/hbf_dat_asap7_1000_cg_v4/hbf_dat_place.txt). The centre channel grows from 5.184 to 6.912 µm while the row gap shrinks from 8.640 to 6.912 µm. The source models in lay/write/rams keep their original 101.520 × 164.160 µm shape.
