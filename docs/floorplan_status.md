# Floor plans and layouts: do they agree, and what is still missing?

Made by `python3 tools/floorplan_check.py --write` from the plans, the state of the layouts and what their databases contain. Do not edit this page by hand.

## The answer

1. **Base die: plan and layouts agree.** All sizes and all 45,341 pins of a channel's blocks are where the plan wants them; 58 % of the die is free.
2. **Compute die: the drawn plan is out of date.** Channel strip 207 µm shorter and 8 µm wider than drawn (neighbours would overlap by 1.7 µm), attention tile 249 µm narrower and 17 µm higher, link end 156 µm lower. With the corrected places in the pictures nothing overlaps.
3. **No accepted layout has outgrown its place.** Of the 44 layouts that have a place 25 fit, 4 are not as drawn any more, 15 are open, because they will still change. The dispatcher `npu_disp` had no place at all; it stands beside the outer strip now, opposite the pins that it drives. 728 of its 791 pins there meet those of the strip; the 63 of the commands (`cm_*`) stand up to 22 µm beside theirs, because flow/npu_disp_pins.tcl spreads them over a window that they share with 190 others in `npu_mid_core`: they need a gap of about 5 µm with bends, or other pins.
4. **53 layouts:** 27 accepted, 2 routed, 2 wires drawn, 1 global routing, 20 clock tree, 1 trial only. 10 miss the clock at the stage they have reached: `hbf_rd_core`, `hbf_dat`, `hbf_base_die_ch`, `hbf_die_band0`, `hbf_die_band1`, `npu_rd_lane`, `npu_flash_end`, `weight_stage_ctl`, `npu_mid_core`, `attn_trunk`.
5. **Three joined levels are older than their blocks:** the strip (newer: `mac_tile_fp4_core`, `npu_edge_a`, `npu_mid_core`, `npu_spine`), its flash end (newer: `ucie_adapter_wrap`), the channel of the base die (newer: `hbf_boot`, `hbf_rd_core`). They have to be joined again. In the strip 13,077 of 66,108 wires between its blocks no longer meet. Three small errors in the flow files caused that; they are repaired, so the blocks meet as soon as tile, edges, middle and spine have been laid out again, tried with power grids and pins alone (list of the known differences, below).
6. **5 blocks are short of room for their wires** (`npu_act_seg`, `npu_hbm_end`, `hbf_dat`, `npu_edge_b`, `npu_edge_a`). The router of the flow holds a quarter of the tracks back and finds no way for all of them; the second router of the tool lacks 2.5 to 674.9 tracks (flow/plan/waiting.json). The detailed router has not been asked. If one of them gets other pins or more height, the plan changes with it.
7. **Every planned block has a place:** controller, DMA, memory ports, vector tiles, stores, bridge and host link; processor, test port and self test on the base die, which gets no DMA of its own. All with a known size have room to spare. Sizes come from the synthesis where there is one, else from the plan; test port, self test have none yet.
8. **Largest open point, the links of the mesh:** 5,512 wires on every side of an attention tile, and only 8 µm between two rows of tiles. The plan leads them over the tiles on metal 8 (35 % of its tracks) and metal 9 (23 % of its tracks), with 4 + 2 new seams for repeaters. **But the kit's own rule check rejects that:** on these two layers it wants 1 µm between wires longer than 1 µm; the rule file of the router allows 0.04 µm. Somebody has to decide which holds. The other way, channels of 230 µm between the rows, would fill 93 % of the tracks between strips and array (60 % without them) and, upright, 75 % of those in the gap of 299 µm between two columns, where the router of the tile stands, too; 80 % between strips and array if the memory plane had half its width, which costs speed (calculated: 0.8 to 5.2 % for M4, 10.7 to 11.3 % for V4.1-Flash, depending on the context; [bus_widths](bus_widths.md)).
9. **Free:** 281 of 858 mm² of the compute die (33 %), most of it for the wires between strips, HBM and attention tiles; 101 of 176 mm² of the base die (58 %), most of it the lower half.
10. **The check** takes seconds and should run before every push. It ends well today only because 44 known differences are listed with cause and repair (`flow/plan/floor_known.json`); anything new, larger or farther away is an error, `--strict` counts the known ones, too. It cannot see whether the pins of the channel strip and of the attention tile stand on the right edge: no plan of the compute die says where they belong.

## Plan and layout side by side

Place: where the first of its kind stands, on a die from its left and its upper edge, else from the lower left corner of the part it stands in. Size of the drawn plan; for a block inside a joined block the size it was joined with. "Open": it fits today, but its size, its pins or its circuit will still change.

### Base die

| Block | Plan: place, size in µm | Layout: stage, size, violations | Fits |
|---|---|---|---|
| `ucie_adapter_wrap` ×16 | channel, 0.9 / 2,395.0 µm; 435.5 × 86.4 | clock tree; same size; 44 slow edges; 9 of 4,476 outputs slow | yes |
| `hbf_link_dev` ×16 | channel, 0.9 / 2,092.6 µm; 627.3 × 293.8 | global routing; same size; no violation | yes |
| `hbf_route` ×16 | channel, 0.9 / 2,039.0 µm; 627.3 × 45.4 | **accepted**; same size; 7 slow edges | yes |
| `hbf_rd_core` ×16 | channel, 0.9 / 129.6 µm; 430.3 × 1,900.8 | clock tree; same size; hold -3 ps; 7 slow edges | yes |
| `hbf_wr_ctl` ×16 | channel, 432.9 / 1,788.5 µm; 190.1 × 241.9 | **accepted**; same size; 1 slow edge | yes |
| `hbf_dat` ×16 | channel, 432.9 / 129.6 µm; 210.0 × 803.5 | clock tree; same size; set-up -2 ps at its pins; 415 slow edges; 2 loads too large; short of room for its wires (131.8 tracks) | **open**: short of room for its wires |
| `hbf_blk` ×16 | channel, 432.9 / 1,114.6 µm; 146.9 × 518.4 | **accepted**; same size; no violation | yes |
| `hbf_mgt` ×16 | channel, 432.9 / 1,641.6 µm; 146.9 × 95.0 | **accepted**; same size; no violation | yes |
| `hbf_boot` ×16 | channel, 432.9 / 941.8 µm; 146.9 × 164.2 | **accepted**; same size; no violation | yes |
| `hbf_base_die_ch` ×16 | die, 0.29 / 2.11 mm; 643.7 × 2,488.3 | clock tree; same size; set-up -137 ps at its pins; 8 of 4,577 outputs slow; joined with older outlines of hbf_boot, hbf_rd_core | **open**: the wires of the processor join it |
| `hbf_rd_port` ×64 | `hbf_rd_core`, 0.9 / 1,701.2 µm; 105.8 × 86.4 | **accepted**; same size; no violation | yes |
| `hbf_rd_dir` ×64 | `hbf_rd_core`, 10.4 / 1,597.5 µm; 86.4 × 86.4 | **accepted**; same size; no violation | yes |
| `hbf_ecc_dec` ×64 | `hbf_rd_core`, 0.9 / 10.8 µm; 105.8 × 237.6 | **accepted**; same size; no violation | yes |
| `hbf_wr_dir` ×16 | `hbf_wr_ctl`, 3.5 / 10.8 µm; 130.9 × 70.2 | **accepted**; same size; no violation | yes |
| `hbf_die_band0` ×4 | die, 4.18 / 1.90 mm; 1,296.0 × 198.7 | routed; same size; set-up -308 ps at its pins; 3,191 of 9,093 outputs slow | **open**: the wires of the processor join it |
| `hbf_die_band1` ×4 | die, 2.88 / 1.90 mm; 1,296.0 × 198.7 | clock tree; same size; set-up -590 ps at its pins; 4,742 of 9,093 outputs slow | **open**: the wires of the processor join it |
| `hbf_die_pins` ×128 | die, 0.61 / 4.60 mm; 321.8 × 604.8 | **accepted**; same size; no violation | yes |
| `hbf_die_aon` ×1 | die, 5.47 / 1.90 mm; 30.2 × 198.7 | **accepted**; same size; 1 of 250 outputs slow | **open**: the wires of the processor join it |
| Processor with its memory ×1 | die, 7.65 / 1.47 mm; 0.160 mm² | no layout; needs 0.109 mm² | yes, by its area |
| Test port (IEEE 1500, direct access) ×1 | die, 6.99 / 14.60 mm; 0.880 mm² | no layout; no size yet | **open**: no size yet |
| Self test ×1 | die, 5.79 / 14.60 mm; 0.440 mm² | no layout; no size yet | **open**: no size yet |

### Compute die

| Block | Plan: place, size in µm | Layout: stage, size, violations | Fits |
|---|---|---|---|
| `ucie_adapter_wrap` ×32 | strip, 108.4 / 7,856.8 µm; 435.5 × 86.4 | clock tree; same size; 44 slow edges; 9 of 4,476 outputs slow | yes |
| `npu_link_host` ×32 | strip, 5.2 / 7,707.8 µm; 627.3 × 293.8 | clock tree; 642.0 × 138.2; 282 slow edges | **no**: +14.7 and -155.5 µm against the drawing |
| `npu_rd_lane` ×128 | strip, 8.6 / 6,685.2 µm; 159.0 × 1,021.2 | clock tree; same size; set-up -176 ps at its pins; hold -43 ps; 186 slow edges; 1 load too large | yes |
| `npu_flash_end` ×32 | strip, 0.0 / 6,598.8 µm; 649.7 × 1,346.5 | clock tree; same size; set-up -695 ps; hold -896 ps; joined with older outlines of ucie_adapter_wrap | **open**: the DMA changes its circuit |
| `npu_hbm_end` ×32 | strip, 5.2 / 0.0 µm; 243.6 × 64.8 | clock tree; same size; short of room for its wires (40.7 tracks) | **open**: short of room for its wires |
| `weight_stage_ctl` ×32 | `npu_mid_core`, 3.5 / 33.7 µm; 194.4 × 99.4 | clock tree; same size; set-up -9 ps at its pins; 25 slow edges | yes |
| `npu_mid_core` ×32 | strip, 5.2 / 3,306.0 µm; 642.0 × 134.8 | clock tree; same size; set-up -35 ps; 288 slow edges; 1 load too large | **open**: the DMA changes its circuit |
| `npu_disp` ×2 | die, 4.72 / 5.92 mm; 276.5 × 165.9 | **accepted**; same size; no violation | yes |
| `npu_edge_a` ×32 | strip, 5.2 / 3,442.1 µm; 642.0 × 140.0 | clock tree; same size; short of room for its wires (674.9 tracks) | **open**: short of room for its wires |
| `npu_edge_b` ×32 | strip, 5.2 / 3,075.8 µm; 642.0 × 229.0 | clock tree; same size; 35 slow edges; 2 loads too large; short of room for its wires (477.3 tracks) | **open**: short of room for its wires |
| `npu_act_seg` ×256 | strip, 5.2 / 66.1 µm; 243.6 × 743.0 | clock tree; same size; 17 slow edges; short of room for its wires (2.5 tracks) | **open**: short of room for its wires |
| `npu_spine` ×32 | strip, 0.0 / 0.0 µm; 5.2 × 6,595.0 | clock tree; same size; no violation | **open**: its pins move with the repaired joints |
| `npu_strip` ×32 | strip, 0.0 / 0.0 µm; 649.7 × 6,596.3 | clock tree; same size; joined with older outlines of mac_tile_fp4_core, npu_edge_a, npu_mid_core, npu_spine; 13,077 of 66,108 wires between its blocks no longer meet | **open**: the DMA changes its circuit |
| `npu_channel` ×32 | die, 5.00 / 1.44 mm; 642.0 × 8,152.7 | wires drawn; 649.7 × 7,945.4; times not evaluated | **no**: +7.7 and -207.3 µm against the drawing |
| `pe_row_fp4` ×8,192 | `pe_group_fp4`, 5.2 / 0.4 µm; 92.0 × 91.8 | **accepted**; same size; no violation | yes |
| `pe_group_fp4` ×256 | `mac_tile_fp4_core`, 8.6 / 2,236.0 µm; 389.2 × 743.0 | trial only; same size; times not evaluated | **open**: trial only |
| `mac_tile_fp4_core` ×64 | strip, 250.1 / 63.0 µm; 398.7 × 3,009.3 | clock tree; 398.7 × 3,011.5; no violation | **no**: +0.0 and +2.2 µm against the drawing |
| `swiglu_lane` ×128 | `npu_mid_core`, 254.9 / 67.4 µm; 93.3 × 60.5 | **accepted**; same size; no violation | yes |
| `eng_reduce` ×32 | `npu_edge_b`, 5.2 / 108.0 µm; 94.6 × 94.6 | **accepted**; same size; no violation | yes |
| `hbm_ctrl_ram` ×32 | die, 2.50 / 3.50 mm; 345.6 × 561.6 | clock tree; same size; 4 slow edges | yes |
| `fp8_row_core` ×8,192 | `attn_group`, 51.0 / 489.9 µm; 90.7 × 63.5 | **accepted**; same size; no violation | yes |
| `attn_group` ×1,024 | attention tile, 6.0 / 72.6 µm; 192.7 × 554.7 | clock tree; same size; 13 slow edges | yes |
| `attn_head` ×64 | attention tile, 1,595.8 / 1,008.7 µm; 285.1 × 175.0 | **accepted**; same size; no violation | yes |
| `attn_turn` ×512 | attention tile, 6.0 / 0.0 µm; 391.4 × 70.8 | **accepted**; same size; no violation | yes |
| `attn_trunk` ×64 | attention tile, 0.0 / 1,258.0 µm; 1,880.9 × 8.6 | routed; same size; set-up -174 ps at its pins; refused, to be laid out again (flow/plan/judged.md); 3 slow edges | **open**: refused, to be laid out again (flow/plan/judged.md) |
| `attn_spine` ×512 | attention tile, 0.0 / 72.6 µm; 5.2 × 1,111.1 | **accepted**; same size; no violation | yes |
| `attn_tile` ×64 | die, 5.30 / 14.53 mm; 2,130.0 × 1,250.0 | wires drawn; 1,880.9 × 1,266.6; times not evaluated | **no**: -249.1 and +16.6 µm against the drawing |
| DMA with the write path, and the store of the down results ×32 | die, 5.00 / 9.39 mm; 0.071 mm² | no layout; needs 0.060 mm² | yes, by its area |
| Mesh router, engine port, general mode, scan and lists of an attention tile ×64 | die, 7.19 / 14.53 mm; 0.654 mm² | no layout; needs 0.478 mm² | yes, by its area |
| Memory port, far HBM stack ×16 | die, 2.50 / 14.53 mm; 3.570 mm² | no layout; needs 0.589 mm² | yes, by its area |
| Near end at the near HBM stack ×16 | die, 2.50 / 3.50 mm; 1.344 mm² | no layout; needs 0.312 mm² | yes, by its area |
| Memory port in the mesh, near HBM stack ×16 | die, 14.02 / 14.53 mm; 1.760 mm² | no layout; needs 0.477 mm² | yes, by its area |
| Vector tile ×8 | die, 15.40 / 14.53 mm; 2.805 mm² | no layout; needs 2.400 mm² | yes, by its area |
| Activation store with engine adapter ×2 | die, 11.30 / 12.78 mm; 3.200 mm² | no layout; needs 2.617 mm² | yes, by its area |
| RISC-V controller ×1 | die, 16.25 / 14.08 mm; 0.200 mm² | no layout; needs 0.143 mm² | yes, by its area |
| Bridge to the other compute die ×1 | die, 14.94 / 24.73 mm; 0.395 mm² | no layout; needs 0.154 mm² | yes, by its area |
| Host link, its end on the die ×1 | die, 16.00 / 1.45 mm; 0.400 mm² | no layout; needs 0.154 mm² | yes, by its area |

## Pictures

True sizes and places, every one of the 53 layouts is in one of them. Colour = stage of the layout, mark = clock missed or other violations, hatched = planned, no layout yet.

![Compute die](img/floorplan_npu_die.png)

![Channel strip of the compute die](img/floorplan_npu_strip.png)

![Attention tile](img/floorplan_attention_tile.png)

![Base die](img/floorplan_base_die.png)

![One flash channel of the base die](img/floorplan_base_channel.png)

## The same with area, times and filling

Plan: outline in the plan of the die or the channel; in brackets what the layout has more or less, width and height. Full: cells, memories and inner blocks. Set-up and hold: between the registers of a block at 1,000 ps, typical 0.70 V / slow 0.63 V / fast 0.77 V; from the finished wires if the block is routed or accepted, else from estimated wires.
The aim is 1 GHz at 0.70 V; at 0.63 V nearly every block misses it, that is expected. A miss "at its pins" counts 200 ps for the neighbour.

### Base die

| Block | Number | Plan, µm | Layout, µm | mm² | Full | Stage | Set-up, ps: TT / SS / FF | Hold, ps: TT / SS / FF | Violations |
|---|---|---|---|---|---|---|---|---|---|
| `ucie_adapter_wrap` | 16 | as the layout | 435.5 × 86.4 | 0.0376 | 47.3 % | clock tree | +77 / -377 / +326 | +30 / +47 / +13 | 44 slow edges; 9 of 4,476 outputs slow |
| `hbf_link_dev` | 16 | as the layout | 627.3 × 293.8 | 0.1843 | 18.0 % | global routing | +30 / -310 / +250 | +26 / +59 / +16 | none |
| `hbf_route` | 16 | as the layout | 627.3 × 45.4 | 0.0285 | 37.9 % | **accepted** | +27 / -410 / +211 | +34 / +55 / +14 | 7 slow edges |
| `hbf_rd_core` | 16 | as the layout | 430.3 × 1,900.8 | 0.8179 | 93.3 % | clock tree | +32 / -411 / +200 | +21 / -3 / +15 | hold -3 ps; 7 slow edges |
| `hbf_wr_ctl` | 16 | as the layout | 190.1 × 241.9 | 0.0460 | 59.9 % | **accepted** | +141 / -261 / +348 | +24 / +47 / +7 | 1 slow edge |
| `hbf_dat` | 16 | as the layout | 210.0 × 803.5 | 0.1687 | 88.2 % | clock tree | +91 / -375 / +191 | +44 / +64 / +4 | set-up -2 ps at its pins; 415 slow edges; 2 loads too large; short of room for its wires (131.8 tracks) |
| `hbf_blk` | 16 | as the layout | 146.9 × 518.4 | 0.0761 | 77.3 % | **accepted** | +86 / -354 / +333 | +13 / +26 / +3 | none |
| `hbf_mgt` | 16 | as the layout | 146.9 × 95.0 | 0.0140 | 45.4 % | **accepted** | +170 / -257 / +403 | +29 / +49 / +13 | none |
| `hbf_boot` | 16 | as the layout | 146.9 × 164.2 | 0.0241 | 23.7 % | **accepted** | +14 / -494 / +284 | +30 / +56 / +8 | none |
| `hbf_base_die_ch` | 16 | as the layout | 643.7 × 2,488.3 | 1.6017 | 87.7 % | clock tree | - | - | set-up -137 ps at its pins; 8 of 4,577 outputs slow; joined with older outlines of hbf_boot, hbf_rd_core |
| `hbf_rd_port` | 64 | as used in `hbf_rd_core` | 105.8 × 86.4 | 0.0091 | 63.8 % | **accepted** | +94 / -363 / +329 | +25 / +40 / +14 | none |
| `hbf_rd_dir` | 64 | as used in `hbf_rd_core` | 86.4 × 86.4 | 0.0075 | 47.1 % | **accepted** | +168 / -260 / +413 | +52 / +77 / +35 | none |
| `hbf_ecc_dec` | 64 | as used in `hbf_rd_core` | 105.8 × 237.6 | 0.0251 | 48.8 % | **accepted** | +37 / -449 / +296 | +24 / +47 / +7 | none |
| `hbf_wr_dir` | 16 | as used in `hbf_wr_ctl` | 130.9 × 70.2 | 0.0092 | 59.3 % | **accepted** | +207 / -190 / +415 | +25 / +42 / +13 | none |
| `hbf_die_band0` | 4 | as the layout | 1,296.0 × 198.7 | 0.2575 | 3.4 % | routed | - | - | set-up -308 ps at its pins; 3,191 of 9,093 outputs slow |
| `hbf_die_band1` | 4 | as the layout | 1,296.0 × 198.7 | 0.2575 | 3.8 % | clock tree | - | - | set-up -590 ps at its pins; 4,742 of 9,093 outputs slow |
| `hbf_die_pins` | 128 | as the layout | 321.8 × 604.8 | 0.1946 | 2.7 % | **accepted** | +2 / -150 / +11 | +24 / +49 / +6 | none |
| `hbf_die_aon` | 1 | as the layout | 30.2 × 198.7 | 0.0060 | 33.8 % | **accepted** | +2154 / +1975 / +2249 | +24 / +47 / +7 | 1 of 250 outputs slow |

### Compute die

| Block | Number | Plan, µm | Layout, µm | mm² | Full | Stage | Set-up, ps: TT / SS / FF | Hold, ps: TT / SS / FF | Violations |
|---|---|---|---|---|---|---|---|---|---|
| `ucie_adapter_wrap` | 32 | as the layout | 435.5 × 86.4 | 0.0376 | 47.3 % | clock tree | +77 / -377 / +326 | +30 / +47 / +13 | 44 slow edges; 9 of 4,476 outputs slow |
| `npu_link_host` | 32 | 627.3 × 293.8 (+14.7, -155.5) | 642.0 × 138.2 | 0.0887 | 11.9 % | clock tree | +68 / -408 / +325 | +30 / +40 / +15 | 282 slow edges |
| `npu_rd_lane` | 128 | as the layout | 159.0 × 1,021.2 | 0.1624 | 85.6 % | clock tree | -92 / -517 / +97 | +26 / +20 / -43 | set-up -176 ps at its pins; hold -43 ps; 186 slow edges; 1 load too large |
| `npu_flash_end` | 32 | as used in `npu_channel` | 649.7 × 1,346.5 | 0.8749 | 88.9 % | clock tree | -695 / - / - | -896 / - / - | set-up -695 ps; hold -896 ps; joined with older outlines of ucie_adapter_wrap |
| `npu_hbm_end` | 32 | as used in `npu_strip` | 243.6 × 64.8 | 0.0158 | 41.1 % | clock tree | +299 / -71 / +499 | +38 / +78 / +26 | short of room for its wires (40.7 tracks) |
| `weight_stage_ctl` | 32 | as used in `npu_mid_core` | 194.4 × 99.4 | 0.0193 | 58.5 % | clock tree | +101 / -351 / +351 | +28 / +44 / +15 | set-up -9 ps at its pins; 25 slow edges |
| `npu_mid_core` | 32 | as the layout | 642.0 × 134.8 | 0.0865 | 59.8 % | clock tree | -35 / - / - | +30 / - / - | set-up -35 ps; 288 slow edges; 1 load too large |
| `npu_disp` | 2 | as in its flow file | 276.5 × 165.9 | 0.0459 | 79.0 % | **accepted** | +122 / -284 / +352 | +21 / +35 / +10 | none |
| `npu_edge_a` | 32 | as the layout | 642.0 × 140.0 | 0.0899 | 24.5 % | clock tree | +324 / +8 / +507 | +32 / +84 / +17 | short of room for its wires (674.9 tracks) |
| `npu_edge_b` | 32 | as the layout | 642.0 × 229.0 | 0.1470 | 61.8 % | clock tree | +84 / -312 / +312 | +29 / +42 / +6 | 35 slow edges; 2 loads too large; short of room for its wires (477.3 tracks) |
| `npu_act_seg` | 256 | as the layout | 243.6 × 743.0 | 0.1810 | 86.6 % | clock tree | +390 / +126 / +533 | +33 / +96 / +11 | 17 slow edges; short of room for its wires (2.5 tracks) |
| `npu_spine` | 32 | as used in `npu_strip` | 5.2 × 6,595.0 | 0.0342 | 0.2 % | clock tree | +910 / +856 / +936 | +54 / +79 / +36 | none |
| `npu_strip` | 32 | as used in `npu_channel` | 649.7 × 6,596.3 | 4.2858 | 98.5 % | clock tree | - | - | joined with older outlines of mac_tile_fp4_core, npu_edge_a, npu_mid_core, npu_spine; 13,077 of 66,108 wires between its blocks no longer meet |
| `npu_channel` | 32 | 642.0 × 8,152.7 (+7.7, -207.3) | 649.7 × 7,945.4 | 5.1623 | 100.0 % | wires drawn | - | - | - |
| `pe_row_fp4` | 8192 | none | 92.0 × 91.8 | 0.0084 | 50.4 % | **accepted** | +198 / -208 / +416 | +19 / +35 / +10 | none |
| `pe_group_fp4` | 256 | as used in `mac_tile_fp4_core` | 389.2 × 743.0 | 0.2892 | - | trial only | - | - | - |
| `mac_tile_fp4_core` | 64 | 398.7 × 3,009.3 (+0.0, +2.2) | 398.7 × 3,011.5 | 1.2008 | 96.7 % | clock tree | - | - | none |
| `swiglu_lane` | 128 | as used in `npu_mid_core` | 93.3 × 60.5 | 0.0056 | 50.5 % | **accepted** | +110 / -337 / +351 | +23 / +40 / +11 | none |
| `eng_reduce` | 32 | as used in `npu_edge_b` | 94.6 × 94.6 | 0.0090 | 52.3 % | **accepted** | +200 / -204 / +422 | +20 / +34 / +8 | none |
| `hbm_ctrl_ram` | 32 | as in its flow file | 345.6 × 561.6 | 0.1941 | 32.2 % | clock tree | - | - | 4 slow edges |
| `fp8_row_core` | 8192 | as used in `attn_group` | 90.7 × 63.5 | 0.0058 | 58.9 % | **accepted** | +82 / -388 / +337 | +35 / +54 / +22 | none |
| `attn_group` | 1024 | as used in `attn_tile` | 192.7 × 554.7 | 0.1069 | 84.6 % | clock tree | +13 / -472 / +231 | +30 / +44 / +0 | 13 slow edges |
| `attn_head` | 64 | as used in `attn_tile` | 285.1 × 175.0 | 0.0499 | 57.0 % | **accepted** | +39 / -430 / +273 | +24 / +38 / +9 | none |
| `attn_turn` | 512 | as used in `attn_tile` | 391.4 × 70.8 | 0.0277 | 5.0 % | **accepted** | - | - | none |
| `attn_trunk` | 64 | as used in `attn_tile` | 1,880.9 × 8.6 | 0.0163 | 1.2 % | routed | +543 / +414 / +614 | +55 / +83 / +37 | set-up -174 ps at its pins; refused, to be laid out again (flow/plan/judged.md); 3 slow edges |
| `attn_spine` | 512 | as used in `attn_tile` | 5.2 × 1,111.1 | 0.0058 | 0.1 % | **accepted** | - | - | none |
| `attn_tile` | 64 | 2,130.0 × 1,250.0 (-249.1, +16.6) | 1,880.9 × 1,266.6 | 2.3824 | 85.8 % | wires drawn | - | - | - |

## What will change in the plan next

| Blocks | Why | What follows |
|---|---|---|
| `npu_act_seg` | Whether its wires find room is open: it would be the fullest block so far. | The second router of the tool finds a way for practically all of them, the one of the flow does not; one run of the detailed router settles it (docs/handover/waiting.md). Should it need relief: in the upper four segments of a strip 2,048 of the 4,917 wires that only pass through carry nothing, npu_edge_a ties them to 0 (rtl/npu/npu_edge_a.sv, lines 69 and 70); the lower four need both directions. A strip can become at most 768 µm wide instead of 650, more is not there between the HBM ports and the middle of the die. |
| `npu_hbm_end`, `npu_edge_b`, `npu_edge_a`, `hbf_dat` | Short of room for their wires between their memories. | New places of the memories, or more height, unless the detailed router copes. A strip can grow downwards a little: the wires to HBM fill 60 % of the tracks in the 5.0 mm between it and the attention tiles, 67 % if it grows by 0.5 mm. In a channel of the base die the write data can grow downwards by 130 µm. |
| `mac_tile_fp4_core` | Its pins no longer meet those of its neighbours in the strip: 11,776 wires. | Its four groups need one common step (744.384 µm), the straps of its supply on metal 5 need an offset of 1.536 instead of 0.960 µm, so that they stand over those of the edges. Outline and place stay. With that and the corrected pin rule of the edges and the middle, none of the 66,108 wires inside the strip ends beside its partner any more, once npu_spine is laid out again, too (tried with power grids and pins alone, no cells). |
| `npu_spine` | 36 of its 42 pins to the cores move by up to 0.34 µm when the joints of the strip are repaired. | flow/npu_strip_place.txt and flow/npu_spine_places.txt are written again by lay/npu/joints.py. The depths of the clock in the second file must be measured before the spine is laid out: the file has 250 ps (npu_hbm_end 200), the program writes 425 for all, the stored layouts tick 425 (npu_act_seg), 337 (npu_edge_a), 451 (npu_edge_b), 519 (npu_mid_core) and 227 ps (npu_hbm_end) after their pin (middle of the registers, typical corner, wires estimated). Two neighbours may differ by about 80 ps (flow/npu_joint.sdc). The strip gets 0.1 µm lower, the plan does not change. |
| `npu_edge_a`, `npu_edge_b`, `npu_mid_core`, `npu_hbm_end`, `npu_strip`, `npu_flash_end`, `npu_channel` | The DMA changes these seven circuits. | They start again from the synthesis, with about 140 more narrow wires along the strip. The DMA does not touch the pins of the segments of activations and of the FP4 tiles. |
| `hbf_die_aon`, `hbf_die_band0`, `hbf_die_band1`, `hbf_base_die_ch` | The processor of the base die joins these circuits (agreed with its designer). Built without the processor, the function stays, but not the netlist: 2 more pins at the channel, 36 at the band, so the three layouts still under way have to be made again in any case. | Its registers for the host, 1,647 µm² after synthesis, go into the always-on part, which is 34 % full (then 61 %): that accepted layout has to be made again. About 175 slow wires lead from there to the core and its memories in the gap between the PHYs, 2.1 mm away. Every band gets 16 more wires, the joined channel 164 µm² of cells; its blocks stay as they are. |
| `attn_tile` | The links of the mesh need a way past the tile. Two are open, and somebody has to decide. | Over the tile on metal 8 and 9 (the plan): it has to open four upright seams of 3 µm and two of 2 µm across between its blocks for repeaters and becomes 1,893 × 1,271 µm; the places in the pictures (2.18 × 1.275 mm) hold that. But the kit's own rule check wants 1 µm between wires that are longer than 1 µm on these two layers. Or beside it on metal 4 to 7: the tile stays as it is, the array gets about 1.8 mm higher, at the cost of the space for the wires to HBM. |

### Layouts that stand on no die as a block of their own

| Block | Layout, µm | Stage | Why |
|---|---|---|---|
| `hbf_cmd` | 88.8 × 88.8 | accepted | its cells stand inside hbf_dat |
| `hbf_sbreg` | 45.2 × 45.2 | accepted | its cells stand in the upper band of the channel |
| `hbf_sync_all` | 21.7 × 21.7 | accepted | test piece, stands nowhere |
| `hbf_base_die_fdi` | 9.4 × 9.4 | accepted | its cells stand in the upper band of the channel, and in npu_link_host |
| `hbf_sbreg_host` | 42.6 × 42.6 | accepted | its cells stand in the band below the adapter |
| `router_top4` | 98.9 × 98.3 | accepted | in the vector tiles, inside router_unit in the present form |
| `block_topk` | 132.6 × 132.3 | accepted | no place: the lists of the attention tile take its job (soc.md, section 9) |
| `norm_rope_unit` | 285.1 × 238.5 | accepted | three in every vector tile, none of which has a layout: 24 |
| `router_unit` | 248.8 × 228.1 | clock tree | in the vector tiles, none of which has a layout: 8 |

## Blocks that have no layout yet: is there room?

Needs: cells and memories, 65 % full. Sizes from `docs/design/soc.md`, section 16, unless the last column says something else; where synthesis has a result it will replace them.

| Block | Die | Number | Cells and memories, mm² | Needs, mm² | Place, mm² | Where | Source of the size |
|---|---|---|---|---|---|---|---|
| DMA with the write path, and the store of the down results | compute | 32 | 0.039 | 0.06 | 0.071 | one below every strip, at its HBM ports | memories in the sizes of flow/ram_macro.py: 33 of the DMA with 20.8 KiB 0.0124 mm², 32 of the store with 32 KiB 0.0189 mm² (soc.md, section 11.2; not built yet); cells of both 0.0077 mm² as planned in soc.md, section 16, their synthesis is still to come |
| Mesh router, engine port, general mode, scan and lists of an attention tile | compute | 64 | 0.3108 | 0.4782 | 0.654 | inside the place of every attention tile: right of the layout and below its head | data plane of the mesh after synthesis: 0.0688 mm² (planned: 0.177); the rest as in soc.md, section 16: second plane 0.044, engine port 0.076, general mode 0.051, scan 0.038, lists 0.033 |
| Memory port, far HBM stack | compute | 16 | 0.383 | 0.5892 | 3.570 | mesh node, controller and end of the ring link | soc.md, section 16: node 0.180, end 0.203 mm² with the controller |
| Near end at the near HBM stack | compute | 16 | 0.203 | 0.3123 | 1.344 | controller, ends of ring link and near link | soc.md, section 16 |
| Memory port in the mesh, near HBM stack | compute | 16 | 0.31 | 0.4769 | 1.760 | mesh node with the near link | soc.md, section 16 |
| Vector tile | compute | 8 | 1.56 | 2.4 | 2.805 | all eight in the middle row of the mesh | soc.md, section 16 |
| Activation store with engine adapter | compute | 2 | 1.701 | 2.6169 | 3.200 | above the array | soc.md, section 16: 3.25 mm² of memory per die, adapter as in an attention tile |
| RISC-V controller | compute | 1 | 0.093 | 0.1431 | 0.200 | at the head of the middle row, where its mesh node (0,6) is | soc.md, section 13: with 128 KiB RAM and 4 KiB ROM |
| Bridge to the other compute die | compute | 1 | 0.1 | 0.1538 | 0.395 | between the last vector tile and the eight modules | soc.md, section 16 |
| Host link, its end on the die | compute | 1 | 0.1 | 0.1538 | 0.400 | below its module, between the two FP4 blocks | assumed as large as the bridge; no size is given anywhere |
| Processor with its memory | base | 1 | 0.0711 | 0.1094 | 0.160 | in the right gap of the PHY row, above the bands | three memories of 8,192 x 32 0.0333 mm² and start program 0.0002 mm² (synthesis); core and what belongs to it at most 0.0376 mm², as in the study of the controller, their synthesis is still to come |
| Test port (IEEE 1500, direct access) | base | 1 | open | open | 0.880 | at the lower edge, under its bumps | round two, no size yet |
| Self test | base | 1 | open | open | 0.440 | beside the test port; the testers of the memories go into the strips | round two, no size yet |

Not in this list: the clock source of the compute die, a bought part without a size (docs/design/soc.md, section 15). Between the two FP4 blocks 2.2 × 7.6 mm are free for it.

The base die gets no DMA of its own: a copy engine would save 0.18 % of the link and about 1 % of a step at best (calculated by two engineers); the DMA of the compute die rewrites blocks. If that changes, there is room beside the processor: the gap between the PHYs has 1.01 × 1.04 mm, the processor takes 0.4 × 0.4 mm of it.

## What is free

| | Area, mm² | Free, mm² | Free | Largest empty rectangles, mm |
|---|---|---|---|---|
| Compute die, layouts and foreign parts | 858.00 | 437.401 | 51.0 % | 27.31 × 5.14; 5.56 × 10.33; 2.45 × 11.47; 2.45 × 11.47 |
| Compute die with the planned blocks | 858.00 | 281.288 | 32.8 % | 25.20 × 3.28; 11.30 × 1.72; 11.30 × 1.72; 14.94 × 1.27 |
| One channel strip of it | 5.16 | 0.163 | 3.2 % | 0.65 × 0.09; 0.40 × 0.06; 0.11 × 0.10; 0.11 × 0.10 |
| One attention tile, inside its outline | 2.38 | 0.338 | 14.2 % | 0.29 × 1.01; 0.20 × 0.07; 0.09 × 0.07 |
| Base die | 175.60 | 102.517 | 58.4 % | 10.97 × 7.74; 10.97 × 0.86; 0.29 × 7.40; 0.29 × 7.40 |
| Base die with the planned blocks | 175.60 | 101.037 | 57.5 % | 10.97 × 6.34; 10.97 × 1.00; 10.97 × 0.86; 5.79 × 0.40 |
| One channel of it | 1.60 | 0.205 | 12.8 % | 0.64 × 0.13; 0.06 × 0.86; 0.21 × 0.10; 0.02 × 0.60 |

## Known differences, why they are there and what repairs them

| Difference | Cause | Repair |
|---|---|---|
| npu_link_host: 627.264 x 293.760 µm in npu_die.json, 641.952 x 138.240 µm in its layout (+14.7, -155.5). | the drawing took the outline of the link end of the base die; the one of the compute die became half as high | run flow/plan/npu_die.py again with the outlines of layouts.json, then model/whole_step.py, which reads areas from npu_die.json |
| mac_tile_fp4_core: 398.736 x 3,009.312 µm in npu_die.json, 398.736 x 3,011.472 µm in its layout (+0.0, +2.2). | its four groups moved to the steps of the strip (744.336 µm) | run flow/plan/npu_die.py again with the outlines of layouts.json, then model/whole_step.py, which reads areas from npu_die.json |
| npu_channel: 642.000 x 8,152.700 µm in npu_die.json, 649.728 x 7,945.392 µm in its layout (+7.7, -207.3). | the drawing is older than the layouts and than its own program: link end twice as high as it became, strip 8 µm narrower | run flow/plan/npu_die.py again with the outlines of layouts.json, then model/whole_step.py, which reads areas from npu_die.json |
| attn_tile: 2,130.000 x 1,250.000 µm in npu_die.json, 1,880.928 x 1,266.624 µm in its layout (-249.1, +16.6). | the drawing shows the whole place of a tile with router and general mode; the layout holds only what exists, and is 17 µm higher than drawn | flow/plan/npu_die.py draws a box of 2.13 x 1.25 mm every 2.15 x 1.27 mm: take the places of flow/plan/floor_places.json there, a tile every 2.18 x 1.275 mm |
| tile[1].u_mac stands at 250.128, 63.120 in the joined database, the plan says 250.128, 63.024<br>tile[1].seg[0].u_act stands at 5.184, 2299.104 in the joined database, the plan says 5.184, 2299.248<br>tile[1].seg[1].u_act stands at 5.184, 1554.768 in the joined database, the plan says 5.184, 1554.864<br>and 9 more of this kind | the plan (flow/npu_strip_place.txt) already has the places of the repaired joints, the strip in the database was joined before them | join the strip again as soon as tile, edge A, edge B, middle and spine have been laid out again, then take this line out |
| u_rd.lane[1].u_lane stands at 168.576, 6685.248 in the joined database, the plan says 168.480, 6685.248<br>u_rd.lane[3].u_lane stands at 488.256, 6685.248 in the joined database, the plan says 488.160, 6685.248 | place_macro moves blocks to steps of 0.192 µm, where the tracks of metal 5 and 7 meet; harmless here, the router draws the wires of the flash end | put the rounded places into flow/npu_flash_end_place.txt, or place exactly as flow/npu_strip_macros.tcl does |
| u_link stands at 5.184, 7707.840 in the joined database, the plan says 5.184, 7707.792 | the same rounding; harmless | as above |
| u_dir stands at 3.480, 10.800 in the joined database, the plan says 3.456, 10.800 | the same kind of rounding in an accepted layout; harmless | 3.480 instead of 3.456 in flow/hbf_wr_ctl_place.txt |
| npu_die.json: strip over strip, 30 times, up to 1.728 µm | drawn with a pitch of 648.000 µm, the strip is 649.728 µm wide; the program has the right pitch, its result was not stored again | run flow/plan/npu_die.py again with the outlines of layouts.json, then model/whole_step.py, which reads areas from npu_die.json |
| hbf_base_die_ch was joined with an older outline of hbf_boot: 208 of 397 pins have moved since, up to 0.096 µm<br>hbf_base_die_ch was joined with an older outline of hbf_rd_core: 4,246 of 6,827 pins have moved since, up to 0.384 µm | trial t5 was joined before the last layout of this block | trial t6 with today's outlines |
| npu_flash_end was joined with an older outline of ucie_adapter_wrap: 5,154 of 8,631 pins have moved since, up to 0.144 µm | joined before the last layout of the adapter | join again when read lanes, link end and adapter are finished |
| npu_strip was joined with an older outline of mac_tile_fp4_core: 5,965 of 6,701 pins have moved since, up to 0.624 µm, 416 are on another layer | laid out again after the strip was joined: groups without a common step, another power grid (see the wires below) | in the flow files of the tile: groups at 3.072 + k x 744.384 um; offset of the straps on metal 5 1.536 instead of 0.960 µm, so that they stand over those of the edges; then flow/npu_tile_x.txt anew, tile and edges laid out again, strip joined again |
| npu_strip was joined with an older outline of npu_edge_a: 889 of 13,119 pins have moved since, up to 0.096 µm<br>npu_strip was joined with an older outline of npu_mid_core: 412 of 10,897 pins have moved since, up to 0.384 µm<br>889 of 4,785 wires between tile[0].seg[0].u_act and u_a cannot be straight, pins up to 0.096 µm beside each other<br>and 1 more of this kind | straps of metal 5 end above memories and blocks before they reach the edge; the pin rule sees only the last 3 µm, counts other free tracks than the neighbour, and every wire behind this place stands beside its partner | for the joints of the strip every place of the regular grid has to count, also where a strap ends before the edge (flow/pins_window.tcl, flow/npu_edge_pins.tcl); both blocks are laid out again for the DMA anyway, then the strip is joined again |
| npu_strip was joined with an older outline of npu_spine: 42 of 46 pins have moved since, up to 0.120 µm | its pins reach 0.24 µm further into the block since its last layout, their ends at the edge did not move: harmless | none needed for this. When the joints of the strip are repaired, 36 of its 42 pins to the cores move by up to 0.336 um; then it is laid out again with the new flow/npu_spine_places.txt |
| 680 of 680 wires between tile[0].seg[0].u_act and tile[0].u_mac cannot be straight, pins up to 0.048 µm beside each other<br>104 of 680 wires between tile[0].seg[1].u_act and tile[0].u_mac cannot be straight, pins up to 0.048 µm beside each other<br>680 of 680 wires between tile[0].seg[2].u_act and tile[0].u_mac cannot be straight, pins up to 0.144 µm beside each other<br>and 5 more of this kind | the four groups of the FP4 tile have lost their common step: place_macro moved them to multiples of 0.192 µm, now they are 744.384, 744.192 and 744.384 µm apart | in the flow files of the tile: groups at 3.072 + k x 744.384 um; offset of the straps on metal 5 1.536 instead of 0.960 µm, so that they stand over those of the edges; then flow/npu_tile_x.txt anew, tile and edges laid out again, strip joined again |
| 3,744 of 3,970 wires between tile[0].u_mac and u_a cannot be straight, pins up to 0.432 µm beside each other<br>3,744 of 3,970 wires between tile[1].u_mac and u_b cannot be straight, pins up to 0.432 µm beside each other | the power grid of the FP4 tile was changed, its upper pins moved with the straps, but flow/npu_tile_x.txt, from which the edges take their places, was not written again. Writing it alone is not enough: 98 of the 3,904 pins would stand on a strap of the edges | in the flow files of the tile: groups at 3.072 + k x 744.384 um; offset of the straps on metal 5 1.536 instead of 0.960 µm, so that they stand over those of the edges; then flow/npu_tile_x.txt anew, tile and edges laid out again, strip joined again |
| the links of the mesh are planned with 0.04 µm between their wires on M8, the kit's rule check wants 1 µm between long ones<br>the links of the mesh are planned with 0.04 µm between their wires on M9, the kit's rule check wants 1 µm between long ones | the links of the mesh are planned with 0.08 µm from wire to wire on metal 8 and 9. The rule file of the router allows that, the kit's own rule check asks 1 µm between wires that are 1 µm long or longer: 32 test wires gave 31 markers on every layer | decide which of the two holds. If the rule check: the links go beside the tiles on metal 4 to 7, or the memory plane gets half its width (docs/floorplan_status.md, line 8) |
| attn_tile has 0 of the 4 seams of 3 µm upright that the repeaters of the mesh's links need between its blocks<br>attn_tile has 0 of the 2 seams of 2 µm across that the repeaters of the mesh's links need between its blocks | soc.md, section 16, counts with links on metal 6 and 7 over the tiles, but the layouts of the attention tile close metal 1 to 7. Planned since: metal 8 and 9 with columns of repeaters, for which the tile was not made | join the attention tile again with four seams of 3 µm and two of 2 µm between its blocks (lay/npu/attn_joints.py places, flow/attn_tile_place.txt); only if the links go over the tile: see the rule on metal 8 and 9 |

## Limits of the check

| What | Allowed |
|---|---|
| outline in a plan against the layout (one placement step) | 0.432 µm |
| place of a block in a plan against the joined database: there the wires are straight pieces of metal | 0.0045 µm |
| overlap of two blocks with their real outlines, or a block beyond the edge | 0.001 µm |
| pin outside the window of the plan, or on another edge or layer | 0.1 µm |
| pins of a block that have moved by more than 0.0045 µm or changed the layer since the level above was joined | 0 pins |
| wires between two neighbours of the strip whose pins do not stand on one track | 0 wires |
| width x height as read against the area that the run reports | 0.01 % |
| a layout that was read is not the one that the state names, or its finished view (gds/views) has another outline or other pins | 0  |
| needed area (cells and memories / 0.65) against the place | 1 x |
| how often a block stands on a die against what the design needs | 0  |
| tracks that the links of the mesh use on a layer over an attention tile | 60 % |
| seams for repeaters of these links that the attention tile does not have | 0  |
| distance that the kit's own rule check wants between long wires, beyond the distance that the plan gives them | 0 µm |

What to do after a layout has gone on: nothing but `python3 tools/floorplan_check.py --write`. A run keeps its outline, pins and places from the floorplan to the end; the times of finished layouts come from `results/layout_runs/`, their outline and pins are compared with `gds/views/`. A block with a **new run** has to be read first: `flow/plan/read_odb.tcl` and `flow/plan/read_layouts.py`, their heads say how.
