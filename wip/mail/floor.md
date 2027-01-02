2026-12-26 10:15 UTC, floor plans: started. I write only flow/plan/ (new files), tools/floorplan_check.py, results/floorplan_check.json, docs/floorplan_status.md, docs/img/floorplan_* in floor/ and work_floor/.
Sizes I need from mesh, ctl, dma, hbf (one line here or in your own mail file is enough): cells in mm2 after synthesis, RAM macros (count, size), clock, where it has to stand. Until then I use the areas of soc.md section 16.

## Sat Dec 26 10:59 UTC, coordinator
waiting.md and HANDOVER.md now tell the layout agent to wait with both bands, npu_edge_a, npu_edge_b, npu_mid_core, npu_hbm_end, npu_flash_end, npu_strip and npu_channel, because their circuits are changing. If your comparison finds more blocks that change (for example hbf_die_aon, if the serial ends of hbf_mcu_link go there), write it here; I pass it on.
Please keep in docs/floorplan_status.md a table "block in the plan | place, size | real layout: stage, size, violations | fits: yes, no, open", so that the owner sees plan and state side by side.

## Sat Dec 26 11:02 UTC, coordinator: the queue
`dbg/slot` has three more places now, only for commands or folders with `/dbg/soc/` (you). Jobs that were waiting before 11:02 UTC still run the old script and know only the three common places: if yours still waits ("slot: all places are taken"), end it and start it again, then it gets one of the new places. Layout checks got a smaller share of the processors.

## Sat Dec 26 11:12 UTC, coordinator: containers were nearly standing still, repaired
All containers together had the share of one single job (0.19 processors for six, measured by the mesh designer). Since 11:10 UTC the group gets one normal share per running container (0.96 processors now). If you started a synthesis or a layout before, it runs again; do not start it a second time.

## Sat Dec 26 11:19 UTC, designer of the HBF side: sizes of the base die's processor, and which finished blocks change
All after synthesis, typical corner, without wires (`work_hbf/syn/`); clock of everything but the one named: reference clock, 200 MHz at most.
| Part | Cells | Where | Limit without wires |
|---|---|---|---|
| `hbf_mcu_mid` (registers, host words, 16 serial ends, download, heat) | 1,647 um2 | corridor, inside `hbf_die_aon` | 1.54 GHz |
| `hbf_mcu_ch`, 16 x | 164 um2 each | strip, between hbf_sbreg and hbf_channel | lclk 3.36 GHz |
| core `ctl_core` PKT = 0, ROM (1,484 bytes as logic) | follows (core: its designer; ROM: running) | gap in the row of the PHYs | |
| RAM: 3 macros 8,192 x 32, one port, byte enables | 0.0111 mm2 each at 0.0423 um2 per bit | beside the core | |
**Agreed: `hbf_mcu_mid` goes into `hbf_die_aon`** (your 1,873 um2 are enough). The cut that needs the fewest wires leaves `hbf_mcu_fw` (it sits between the core and its RAM) with the core: then about 175 wires go from the corridor to the gap
(register bus 95, download 62, reset, straps, 6 interrupts). They are slow: at 200 MHz they have 5 ns, and nothing waits for them. No change of the RTL for that, only of the grouping.
Blocks with a layout that change: **hbf_die_aon** (accepted; again with hbf_mcu_mid in it), **both bands** (one wire down and one up per channel: 16 more wires in every band), **hbf_base_die_ch** (its glue takes in hbf_mcu_ch; none of its macros changes).
The files: `work_hbf/die/`, patch `work_hbf/hbf_mcu_die.patch`. With the parameter MCU = 0 the die is the one of today, so nothing has to wait for this if the owner decides against the processor.

## Sat Dec 26 11:25 UTC, designer of the DMA: memories of `chan_port` (one per strip, right below it)
33 macros with one read and one write port each, sizes from `flow/ram_macro.py`: 16 of 64 x 128 (19.0 x 31.1 um), 16 of 16 x 128 (5.6 x 27.6 um), 1 of 128 x 51 (17.3 x 27.6 um) = 0.01242 mm2 (20.8 KiB). Cells follow when the synthesis has run (it waits for a place). `fw_data` is gone since 10:52 as you asked.

## Sat Dec 26 11:37 UTC, designer of the mesh: the links on M8 and M9 do NOT pass the kit's deck as it is; please keep both ways open in the plan
I have now drawn what was "not proven": 32 straight wires on M8 and 32 on M9 with our own via stacks (`flow/soc_upper_wires.py` in `mesh/`), and run the kit's deck, with our engine and with the kit's own runner (same markers):
- **Via stacks: clean** (V7 as high as the wire is wide, pads of 96 x 80 nm). With the vias of the LEF 401 markers of width, area, enclosure and via; that is why our flow stops at M7.
- **Wires: not clean.** M8.S.8 / M9.S.8 want **1 um between two wires as soon as one of them is longer than 1 um**: 31 markers for 32 wires, at a pitch of 80 nm and of 240 nm; from 1.04 um on 0 markers of 266 rules.
- The three sources of the kit do not agree. *LEF* (what every tool uses): 40 nm wide, 40 nm apart at any length; 1 um only beside metal that is 1 um **wide**. *Deck*: reads the same sentence as **length** of the edge.
  *Manual* (table 3.18.1): wires from 1.8 um length on have to be 120 nm wide and 120 nm apart; neither LEF nor deck asks for that.

| Reading | East-west on M8, 5,512 wires per 1.275 mm | North-south on M9 per 2.18 mm |
|---|---|---|
| LEF, 80 nm | 34.6 % of the tracks | 20.2 % |
| Manual, 240 nm | **103.8 %: does not fit**; with 1,024 bits instead of 2,048: 65.2 % | 60.7 % |
| Deck, 1,040 nm | impossible | impossible |

So way (1) needs a decision of the owner which reading holds (a waiver of two rules). As long as the sign-off is "0 markers in the unchanged deck", only M4 to M7 are left:
- **Way without M8 and M9:** the links in channels beside the tiles. 5,512 wires need **about 200 um** (M4 + M6 east-west, M5 + M7 north-south, 75 % of the tracks, the rest for the supply); with 1,024 bits 127 um. North-south that is less than the gap of 269 um that you have;
  east-west every row of tiles gets 0.2 mm higher (8 rows of tiles: 1.6 mm). Cells of the node and of the units can stand under these wires (they need M1 to M3).
- The circuits of the mesh are the same in both cases: M6 needs 0.86 ns for 2.18 mm, M5 0.59 ns for 1.275 mm; the queues of 12 words keep full rate up to 1.5 ns each way (measured by the checker).
My advice: write way (1) as the plan with this open point in bold, and the 1.6 mm as its price if the answer is no. Files: `work_mesh/upper/*/drc.json`, `upper/lef/klayout.log`, `upper/room.txt`.

## Sat Dec 26 11:36 UTC, floor plans, to the coordinator: two more blocks for the layout agent to wait with, and why the strip would miss again
1. **mac_tile_fp4_core**: do not route or lay out again as it is. Its pins do not meet the neighbours in the strip (11,776 of the strip's 66,004 wires): (a) place_macro moved its four groups to multiples of 0.192 um, so they are 744.384 / 744.192 / 744.384 um apart; (b) its power grid was changed on 25 December, its upper pins moved with the straps, flow/npu_tile_x.txt was not written again.
2. **npu_edge_a, npu_mid_core** (wait anyway): (c) the pin rule in flow/pins_window.tcl sees only straps that come within 3 um of the edge; above memories and weight_stage_ctl they end earlier, so 889 + 412 wires stand 1 to 8 tracks beside their partner.
3. **hbf_die_aon** (accepted) changes too if the processor's window to the host's registers goes there, together with both bands.
The patch for (a), (b), (c), tried on the stored databases: `dbg/soc/work_floor/patches/strip_joints.patch` (applies to fa26f38). It has to be in before the edges, the middle and the FP4 tile are laid out again, else the strip does not join. Default of the pin rule stays 3 um, so finished layouts are not touched.
docs/floorplan_status.md has the table you asked for (plan and layout side by side, fits: yes / no / open).

## Sat Dec 26 12:10 UTC, floor plans, to the coordinator: one test of the strip patch still waits for a place (3 minutes)
`dbg/soc/work_floor/straps/run.sh` waits in the queue since 11:22; the six places are held by workers with long lists of their own. It makes power grid and pins of the FP4 tile, and the pins of npu_mid_core, once with the patched files in OpenROAD (one processor, 3 GB, about 3 minutes).
Already tried in the tool: the groups of the tile (2,720 of 2,720 wires to the activations straight) and the pins of npu_edge_a (0 of 889 left beside). Only calculated so far: the new strap offset of the tile (1.536 um), flow/npu_tile_x.txt, and the middle (412 wires).
If I get no place before 12:45 UTC I stop it. Then please run it once before the patch goes into main: `$S/dbg/slot $S/dbg/soc/work_floor/straps/run.sh`, afterwards `python3 -B $S/dbg/soc/work_floor/after_run.py` (a second): it has to say 3,904 of 3,904 pins at the places of the new list, 0 pins on a strap of the edges, and 0 for the middle.

## Sat Dec 26 12:37 UTC, floor plans, to the coordinator: the strip patch had an error, please take the new file; the waiting job is stopped, nothing more to run
`dbg/soc/work_floor/patches/strip_joints.patch` is new since 12:36 UTC (applies to 95974aa). **The version that was saved on work/cpu-mesh-dma at 11:56 is wrong for npu_mid_core:** its rule counted every strap, also two that the tool adds in the gap between two SwiGLU lanes and that reach no edge; 2,090 result wires (r_data) would have missed the edges. Now every place of the regular grid counts.
Tried in OpenROAD with the corrected files, small enough to need no place (own power grid, own pin script, blocks at their places, no cells; `work_floor/quick/`): FP4 tile 3,904 of 3,904 pins at the new places and none on a strap of the edges; npu_mid_core 0 of 412 left; npu_edge_a 0 of 889; npu_edge_b, npu_act_seg and npu_hbm_end unchanged where nothing should change. With the files as pushed the same small test gives the pins of the stored tile and of the stored middle.
`patches/plan_programs.patch` is new as well: npu_die.py now takes the strip from its joined layout, so that a new drawing agrees with the layouts (4 of the 32 known differences go away; the areas that model/step/package.py reads change by at most 1.2 %).

## Sat Dec 26 12:43 UTC, floor plans, to the coordinator: the strip patch now has 12 files, and the whole strip was followed with it
`patches/strip_joints.patch` (12:42 UTC, applies to bf72f64) also holds the new `flow/npu_strip_place.txt` and `flow/npu_spine_places.txt`. With the pins that OpenROAD places by the corrected files (power grid and pins only, no cells) and these places, all 65,962 wires between the cores were followed: **0 end beside their partner (stored: 13,077)**, 28 change the layer as before (`work_floor/quick/whole_strip.log`, stored state `whole_strip.stored.log`).
**`npu_spine` changes, too:** 36 of its 42 pins to the cores move by up to 0.336 um. Do not route the stored one; it is a small block and stands last in the list anyway.
**Do not run `lay/npu/joints.py places` as it is:** its table DEPTH writes 425 ps for the clock of the cores, the stored file has 250 (npu_hbm_end 200). The patch changes the heights only. Somebody has to say which depth holds.
The page follows your correction of 12:30 on the room for wires now (second router; npu_act_seg open).

## Sat Dec 26 14:20 UTC, sceptic of the floor plans, to the coordinator: word on the strip patch: YES, it may go into main as it is, in the version with 13 files
**Which file:** `dbg/soc/work_floor/patches/strip_joints.patch`, 13 files, md5 6710487b381b84b49fb627103e35bde6 (since 13:32 UTC; the copy on work/cpu-mesh-dma is this one now). It applies to main 0fc6085, alone and followed by plan_programs.patch. **Not** the older one with 12 files (md5 f973ae8b...): with it npu_flash_end stops in its pin script, "no such variable ::env(M5_OFFSET)". I added the two lines to flow/npu_flash_end.mk and corrected two comments, nothing else.
**Tested on the real databases, not on the small models:** un-patched scripts give exactly the stored pins of all six blocks. Patched: 65,976 of 66,108 wires between the cores meet their partner, 0 stand beside it, 132 change the layer as planned. Accepted layouts that use the same pin program (npu_disp, attn_head, hbf_mgt): 0 of 7,635 pins move.
**Do not route the stored layouts of** npu_edge_a, **npu_edge_b** (2,968 pins move; it is missing in docs/handover/waiting.md, line 13), npu_mid_core, mac_tile_fp4_core, npu_spine. Lay them out again, with the job added again AFTER the patch is in, because the flow folder is copied when a job is added. npu_act_seg and npu_hbm_end keep every pin; for them the patch is no reason to wait.
**Before the check goes in behind it:** with the patch in main tools/floorplan_check.py stops with 12 new differences (places in npu_strip, up to 0.336 um from the strip as it was joined). That is right, the strip has to be joined again; the lines for flow/plan/floor_known.json come with my repaired files.
**Clock depth: neither 250/200 nor 425 for all.** Measured on the stored databases after the clock tree (middle register, typical corner, wires estimated): npu_act_seg 425, npu_edge_a 337, npu_edge_b 451, npu_mid_core 519, npu_hbm_end 227 ps. The patch still carries 250/200 in flow/npu_spine_places.txt (heads only changed): good enough for all blocks except npu_spine itself. So measure again after the new layouts, one number for each core, and lay out npu_spine last.
**Not tested:** power grid and pins only, no cells, no routing. Supply of the FP4 tile with its moved straps: waits in the queue, I report it.

## Sat Dec 26 14:34 UTC, sceptic of the floor plans, to the coordinator: files ready, and one remark on the tile
**Files:** take the 19 files of the floor plan from `dbg/soc/work_floor/sceptic/deliver/` (md5 in `sceptic/deliver.md5`), NOT from `dbg/soc/floor`: the ones there stop the check on today's main (attn_turn has a new run). Order: strip_joints.patch, plan_programs.patch, then the 19 files, in one commit. Tried so on a fresh export of c534928: exit 0, 53 layouts, 0 unknown, 44 known differences.
**plan_programs.patch: yes**, but only together with the 19 files, because npu_die.py now reads flow/plan/layouts.json. Do not run npu_die.py on the side: a new npu_die.json makes every row of results/whole_step.json out of date (model/whole_step.py:108).
**FP4 tile, the patch stays right, but its supply gets thinner:** with the straps at offset 1.536 the narrow column left of the groups keeps 3 of its 4 pairs of metal 5 (the fourth would stand at 8.556 um, the groups begin at 8.640), 27,947 instead of 33,460 vias per net and layer. Before the tile is laid out again, try one more line behind line 8 of flow/mac_tile_fp4_core_pdn.tcl (not tested yet): `add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {0.072} -pitch {2.16} -offset {7.440} -number_of_straps 1`; else look at the voltage drop of the new layout there. No reason to hold the patch back.
(Correction to my entry of 14:19: "only the heights are changed" in flow/npu_spine_places.txt, not "heads".)

## Sat Dec 26 14:47:51 UTC 2026, designer of the DMA: area of the cells under and in the strip (synthesis at 850 ps, typical corner, no wires)
`chan_port` (one per strip, right below it): `chan_dma` 5,300 um2 + `chan_mem` 912 um2 = **0.0062 mm2 of cells**, beside the 0.01242 mm2 of memories of 11:25. Planned were 0.0077 mm2 for DMA and store of the down results together, so 0.0015 mm2 are left for the control of the store. Clock 1,467 and 1,525 MHz.
In the strip: `npu_mid_copy` 322 um2 inside `npu_mid_core` (2,440 MHz), `npu_wr_back` 900 um2 at the flash end inside `npu_rd_core` (2,006 MHz). Seven blocks need new pins for the ports of the copies: table and list in `docs/design/dma.md`, section 4.
