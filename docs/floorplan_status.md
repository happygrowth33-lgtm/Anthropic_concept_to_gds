# Floor plans and layouts: do they agree, and what is still missing?

Made by `python3 tools/floorplan_check.py --write` from the plans, the state of the layouts and what their databases contain. Do not edit this page by hand.

## The answer

1. **Base die: plan and layouts agree.** All sizes and all 45,341 pins of a channel's blocks are where the plan wants them; 58 % of the die is free.
2. **Compute die: the drawn plan is out of date.** Channel strip 207 µm shorter and 8 µm wider than drawn (neighbours would overlap by 1.7 µm), attention tile 249 µm narrower and 17 µm higher, link end 156 µm lower. With the corrected places in the pictures nothing overlaps.
3. **No accepted layout has outgrown its place.** Only the dispatcher `npu_disp` had none at all; it stands beside the outer strip now, where its pins meet those of the strip.
4. **53 layouts:** 23 accepted, 3 routed, 2 wires drawn, 1 global routing, 23 clock tree, 1 trial only. 12 miss the clock at the stage they have reached: `hbf_rd_core`, `hbf_dat`, `hbf_base_die_ch`, `hbf_die_band0`, `hbf_die_band1`, `npu_rd_lane`, `npu_flash_end`, `weight_stage_ctl`, `npu_mid_core`, `mac_tile_fp4_core`, `attn_turn`, `attn_trunk`.
5. **Two joined levels are older than their blocks:** the strip (13,105 of 66,004 wires between its blocks no longer meet; newer: `mac_tile_fp4_core`, `npu_edge_a`, `npu_mid_core`, `npu_spine`) and the channel of the base die (newer: `hbf_boot`, `hbf_rd_core`). Both have to be joined again.
6. **4 blocks have no room for their wires** (`hbf_dat`, `npu_hbm_end`, `npu_edge_b`, `npu_act_seg`), 1 more probably not (`npu_edge_a`). Their outlines or pins will change, and the plan with them.
7. **Every planned block has a place:** controller, DMA, memory ports, vector tiles, stores, bridge and host link; processor, test port and self test on the base die. Two fit only just: the DMA (0.029 of 0.031 mm²) and the new circuits of an attention tile (0.645 of 0.654 mm²).
8. **Largest open point, the links of the mesh:** the 5,512 wires of a side need 356 µm between two rows of attention tiles, 8 are there. So they go over the tiles on metal 8 (35 % of its tracks) and metal 9 (23 % of its tracks). For that the tiles have to open 4 + 2 seams for repeaters, and nobody has drawn a wire on these layers yet.
9. **Free:** 283 of 858 mm² of the compute die (33 %), most of it for the wires between strips, HBM and attention tiles; 101 of 176 mm² of the base die (58 %), most of it the lower half.
10. **The check** takes seconds and should run before every push. It ends well today only because 30 known differences are listed with cause and repair (`flow/plan/floor_known.json`); anything new or larger is an error, `--strict` counts the known ones, too.

## Pictures

True sizes and places, every one of the 53 layouts is in one of them. Colour = stage of the layout, mark = clock missed or other violations, hatched = planned, no layout yet.

![Compute die](img/floorplan_npu_die.png)

![Channel strip of the compute die](img/floorplan_npu_strip.png)

![Attention tile](img/floorplan_attention_tile.png)

![Base die](img/floorplan_base_die.png)

![One flash channel of the base die](img/floorplan_base_channel.png)

## Block by block

Plan: outline in the plan of the die or the channel; in brackets what the layout has more or less, width and height. Full: cells, memories and inner blocks. Set-up and hold: between the registers of a block at 1,000 ps, typical 0.70 V / slow 0.63 V / fast 0.77 V; from the finished wires if the block is routed or accepted, else from estimated wires.
The aim is 1 GHz at 0.70 V; at 0.63 V nearly every block misses it, that is expected. A miss "at its pins" counts 200 ps for the neighbour.

### Base die

| Block | Number | Plan, µm | Layout, µm | mm² | Full | Stage | Set-up, ps: TT / SS / FF | Hold, ps: TT / SS / FF | Violations |
|---|---|---|---|---|---|---|---|---|---|
| `ucie_adapter_wrap` | 16 | as the layout | 435.5 × 86.4 | 0.0376 | 47.3 % | clock tree | +77 / -377 / +326 | +30 / +47 / +13 | 44 slow edges; 9 of 4,476 outputs slow |
| `hbf_link_dev` | 16 | as the layout | 627.3 × 293.8 | 0.1843 | 18.0 % | global routing | +30 / -310 / +250 | +26 / +59 / +16 | none |
| `hbf_route` | 16 | as the layout | 627.3 × 45.4 | 0.0285 | 37.9 % | clock tree | +132 / -301 / +349 | +30 / +43 / +12 | none |
| `hbf_rd_core` | 16 | as the layout | 430.3 × 1,900.8 | 0.8179 | 93.3 % | clock tree | +32 / -411 / +200 | +21 / -3 / +15 | hold -3 ps; 7 slow edges |
| `hbf_wr_ctl` | 16 | as the layout | 190.1 × 241.9 | 0.0460 | 59.9 % | **accepted** | +141 / -261 / +348 | +24 / +47 / +7 | 1 slow edge |
| `hbf_dat` | 16 | as the layout | 210.0 × 803.5 | 0.1687 | 88.2 % | clock tree | +91 / -375 / +191 | +44 / +64 / +4 | set-up -2 ps at its pins; 415 slow edges; 2 loads too large; no room for its wires |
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
| `npu_hbm_end` | 32 | as used in `npu_strip` | 243.6 × 64.8 | 0.0158 | 41.1 % | clock tree | +299 / -71 / +499 | +38 / +78 / +26 | no room for its wires |
| `weight_stage_ctl` | 32 | as used in `npu_mid_core` | 194.4 × 99.4 | 0.0193 | 58.5 % | clock tree | +101 / -351 / +351 | +28 / +44 / +15 | set-up -9 ps at its pins; 25 slow edges |
| `npu_mid_core` | 32 | as the layout | 642.0 × 134.8 | 0.0865 | 59.8 % | clock tree | -35 / - / - | +30 / - / - | set-up -35 ps; 288 slow edges; 1 load too large |
| `npu_disp` | 2 | as in its flow file | 276.5 × 165.9 | 0.0459 | 79.0 % | **accepted** | +122 / -284 / +352 | +21 / +35 / +10 | none |
| `npu_edge_a` | 32 | as the layout | 642.0 × 140.0 | 0.0899 | 24.5 % | clock tree | +324 / +8 / +507 | +32 / +84 / +17 | probably no room for its wires |
| `npu_edge_b` | 32 | as the layout | 642.0 × 229.0 | 0.1470 | 61.8 % | clock tree | +84 / -312 / +312 | +29 / +42 / +6 | 35 slow edges; 2 loads too large; no room for its wires |
| `npu_act_seg` | 256 | as the layout | 243.6 × 743.0 | 0.1810 | 86.6 % | clock tree | +390 / +126 / +533 | +33 / +96 / +11 | 17 slow edges; no room for its wires |
| `npu_spine` | 32 | as used in `npu_strip` | 5.2 × 6,595.0 | 0.0342 | 0.2 % | clock tree | +910 / +856 / +936 | +54 / +79 / +36 | none |
| `npu_strip` | 32 | as used in `npu_channel` | 649.7 × 6,596.3 | 4.2858 | 98.5 % | clock tree | - | - | joined with older outlines of mac_tile_fp4_core, npu_edge_a, npu_mid_core, npu_spine; 13,105 of 66,004 wires between its blocks no longer meet |
| `npu_channel` | 32 | 642.0 × 8,152.7 (+7.7, -207.3) | 649.7 × 7,945.4 | 5.1623 | 100.0 % | wires drawn | - | - | - |
| `pe_row_fp4` | 8192 | none | 92.0 × 91.8 | 0.0084 | 50.4 % | clock tree | +200 / -212 / +415 | +28 / +43 / +17 | 116 slow edges; 1 load too large |
| `pe_group_fp4` | 256 | as used in `mac_tile_fp4_core` | 389.2 × 743.0 | 0.2892 | - | trial only | - | - | - |
| `mac_tile_fp4_core` | 64 | 398.7 × 3,009.3 (+0.0, +2.2) | 398.7 × 3,011.5 | 1.2008 | 96.7 % | clock tree | - | - | set-up -360 ps at its pins |
| `swiglu_lane` | 128 | as used in `npu_mid_core` | 93.3 × 60.5 | 0.0056 | 50.5 % | **accepted** | +110 / -337 / +351 | +23 / +40 / +11 | none |
| `eng_reduce` | 32 | as used in `npu_edge_b` | 94.6 × 94.6 | 0.0090 | 52.3 % | **accepted** | +200 / -204 / +422 | +20 / +34 / +8 | none |
| `hbm_ctrl_ram` | 32 | as in its flow file | 345.6 × 561.6 | 0.1941 | 32.2 % | clock tree | - | - | 4 slow edges |
| `fp8_row_core` | 8192 | as used in `attn_group` | 90.7 × 63.5 | 0.0058 | 58.9 % | **accepted** | +82 / -388 / +337 | +35 / +54 / +22 | none |
| `attn_group` | 1024 | as used in `attn_tile` | 192.7 × 554.7 | 0.1069 | 84.6 % | clock tree | +13 / -472 / +231 | +30 / +44 / +0 | 13 slow edges |
| `attn_head` | 64 | as used in `attn_tile` | 285.1 × 175.0 | 0.0499 | 57.0 % | **accepted** | +39 / -430 / +273 | +24 / +38 / +9 | none |
| `attn_turn` | 512 | as used in `attn_tile` | 391.4 × 70.8 | 0.0277 | 5.0 % | clock tree | - | - | set-up -288 ps at its pins |
| `attn_trunk` | 64 | as used in `attn_tile` | 1,880.9 × 8.6 | 0.0163 | 1.2 % | routed | +543 / +414 / +614 | +55 / +83 / +37 | set-up -174 ps at its pins; 3 slow edges |
| `attn_spine` | 512 | as used in `attn_tile` | 5.2 × 1,111.1 | 0.0058 | 0.1 % | routed | - | - | none |
| `attn_tile` | 64 | 2,130.0 × 1,250.0 (-249.1, +16.6) | 1,880.9 × 1,266.6 | 2.3824 | 85.8 % | wires drawn | - | - | - |

## What will change in the plan next

| Blocks | Why | What follows |
|---|---|---|
| `npu_act_seg` | No room for its wires: 104 % of the upright tracks. | In the upper four segments of a strip 2,048 of the wires that only pass through carry nothing: npu_edge_a ties them to 0 (rtl/npu/npu_edge_a.sv, lines 69 and 70). Without them these four would be about 64 % full. The lower four need both directions. Making them wider is not enough: a strip can have at most 768 µm instead of 650 between the HBM ports and the middle of the die, that is 70 %; the fullest finished block has 47 %. So wires have to leave the segments, over metal 8 and 9 for example. |
| `npu_hbm_end`, `npu_edge_b`, `npu_edge_a`, `hbf_dat` | No room for their wires, or probably none, between their memories. | New places of the memories, or more height. A strip can grow downwards: 5 mm are free below it, of which the wires to HBM need three fifths. In a channel of the base die the write data can grow downwards by 130 µm. |
| `npu_edge_a`, `npu_edge_b`, `npu_mid_core`, `npu_hbm_end`, `npu_strip`, `npu_flash_end`, `npu_channel` | The DMA changes these seven circuits. | They start again from the synthesis, with about 140 more narrow wires along the strip. The segments of activations and the FP4 tiles keep their pins. |
| `hbf_die_aon`, `hbf_die_band0`, `hbf_die_band1`, `hbf_base_die_ch` | The processor of the base die hangs between the always-on part and the bands, which touch each other. | Its wires to the host's registers (704) belong into the always-on part, which is 34 % full; that accepted layout and both bands have to be made again. The memories of the processor go into the gap between the PHYs, 2.1 mm away. |
| `attn_tile` | The links of the mesh go over the tile on metal 8 and 9 (decision of the mesh's designer): they need columns of repeaters. | The tile has to open four upright seams of 3 µm and two of 2 µm across between its blocks and becomes 1,893 × 1,271 µm; its blocks stay as they are. The places in the pictures (2.18 × 1.275 mm) hold that. |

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
| DMA with channel memory | compute | 32 | 0.01875 | 0.0288 | 0.031 | one below every strip, at its HBM ports | soc.md, section 16: channel heads 0.6 mm² per die with two memories of 16 KiB; the circuit has 20.8 KiB in nine small ones, its synthesis is still to come |
| Mesh router, engine port, general mode, scan and lists of an attention tile | compute | 64 | 0.419 | 0.6446 | 0.654 | inside the place of every attention tile: right of the layout and below its head | soc.md, section 16: 0.051 + 0.038 + 0.033 + 0.076 + 0.221 mm² |
| Memory port, far HBM stack | compute | 16 | 0.383 | 0.5892 | 3.570 | mesh node, controller and end of the ring link | soc.md, section 16: node 0.180, end 0.203 mm² with the controller |
| Near end at the near HBM stack | compute | 16 | 0.203 | 0.3123 | 1.344 | controller, ends of ring link and near link | soc.md, section 16 |
| Memory port in the mesh, near HBM stack | compute | 16 | 0.31 | 0.4769 | 1.760 | mesh node with the near link | soc.md, section 16 |
| Vector tile | compute | 8 | 1.56 | 2.4 | 2.805 | all eight in the middle row of the mesh | soc.md, section 16 |
| Activation store with engine adapter | compute | 2 | 1.701 | 2.6169 | 3.200 | above the array | soc.md, section 16: 3.25 mm² of memory per die, adapter as in an attention tile |
| RISC-V controller | compute | 1 | 0.093 | 0.1431 | 0.200 | at the head of the middle row, where its mesh node (0,6) is | soc.md, section 13: with 128 KiB RAM and 4 KiB ROM |
| Bridge to the other compute die | compute | 1 | 0.1 | 0.1538 | 0.395 | between the last vector tile and the eight modules | soc.md, section 16 |
| Host link, its end on the die | compute | 1 | 0.1 | 0.1538 | 0.400 | below its module, between the two FP4 blocks | assumed as large as the bridge; no size is given anywhere |
| Processor with its memory | base | 1 | 0.093 | 0.1431 | 0.160 | in the right gap of the PHY row, above the bands | as large as the controller of the compute die (soc.md, section 13); it has 96 KiB of memory instead of 128, so this is the upper limit |
| Test port (IEEE 1500, direct access) | base | 1 | open | open | 0.880 | at the lower edge, under its bumps | round two, no size yet |
| Self test | base | 1 | open | open | 0.440 | beside the test port; the testers of the memories go into the strips | round two, no size yet |

## What is free

| | Area, mm² | Free, mm² | Free | Largest empty rectangles, mm |
|---|---|---|---|---|
| Compute die, layouts and foreign parts | 858.00 | 437.401 | 51.0 % | 27.31 × 5.14; 5.56 × 10.33; 2.45 × 11.47; 2.45 × 11.47 |
| Compute die with the planned blocks | 858.00 | 282.577 | 32.9 % | 25.20 × 3.34; 11.30 × 1.72; 11.30 × 1.72; 14.94 × 1.27 |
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
| attn_tile: 2,130.000 x 1,250.000 µm in npu_die.json, 1,880.928 x 1,266.624 µm in its layout (-249.1, +16.6). | the drawing shows the whole place of a tile with router and general mode; the layout holds only what exists, and is 17 µm higher than drawn | run flow/plan/npu_die.py again with the outlines of layouts.json, then model/whole_step.py, which reads areas from npu_die.json |
| u_rd.lane[1].u_lane stands at 168.576, 6685.248 in the joined database, the plan says 168.480, 6685.248<br>u_rd.lane[3].u_lane stands at 488.256, 6685.248 in the joined database, the plan says 488.160, 6685.248 | place_macro moves blocks to steps of 0.064 um; harmless here, the router draws the wires of the flash end | put the rounded places into flow/npu_flash_end_place.txt, or place exactly as flow/npu_strip_macros.tcl does |
| u_link stands at 5.184, 7707.840 in the joined database, the plan says 5.184, 7707.792 | the same rounding; harmless | as above |
| u_dir stands at 3.480, 10.800 in the joined database, the plan says 3.456, 10.800 | the same kind of rounding in an accepted layout; harmless | 3.480 instead of 3.456 in flow/hbf_wr_ctl_place.txt |
| npu_die.json: strip over strip, 30 times, up to 1.728 µm | drawn with a pitch of 648.000 µm, the strip is 649.728 µm wide; the program has the right pitch, its result was not stored again | run flow/plan/npu_die.py again with the outlines of layouts.json, then model/whole_step.py, which reads areas from npu_die.json |
| hbf_base_die_ch was joined with an older outline of hbf_boot: 208 of 397 pins have moved since, up to 0.096 µm<br>hbf_base_die_ch was joined with an older outline of hbf_rd_core: 4,246 of 6,827 pins have moved since, up to 0.384 µm | trial t5 was joined before the last layout of this block | trial t6 with today's outlines |
| npu_flash_end was joined with an older outline of ucie_adapter_wrap: 5,154 of 8,631 pins have moved since, up to 0.144 µm | joined before the last layout of the adapter | join again when read lanes, link end and adapter are finished |
| npu_strip was joined with an older outline of mac_tile_fp4_core: 5,965 of 6,701 pins have moved since, up to 0.624 µm, 416 are on another layer | the FP4 tile was laid out again after the strip was joined, and flow/mac_tile_fp4_core_macros.tcl places its groups with place_macro, which moves them to steps of 0.064 µm | places of the FP4 tile's groups as exact as those of the strip, new outlines (lay/npu/outl), lay/npu/joints.py places, then join the strip again |
| npu_strip was joined with an older outline of npu_edge_a: 889 of 13,119 pins have moved since, up to 0.096 µm<br>npu_strip was joined with an older outline of npu_mid_core: 412 of 10,897 pins have moved since, up to 0.384 µm<br>npu_strip was joined with an older outline of npu_spine: 42 of 46 pins have moved since, up to 0.120 µm | laid out again after the strip was joined | places of the FP4 tile's groups as exact as those of the strip, new outlines (lay/npu/outl), lay/npu/joints.py places, then join the strip again |
| 680 of 680 wires between tile[0].seg[0].u_act and tile[0].u_mac cannot be straight, pins up to 0.048 µm beside each other<br>889 of 4,785 wires between tile[0].seg[0].u_act and u_a cannot be straight, pins up to 0.096 µm beside each other<br>104 of 680 wires between tile[0].seg[1].u_act and tile[0].u_mac cannot be straight, pins up to 0.048 µm beside each other<br>and 9 more of this kind | the same: pins of neighbours stood across from each other before the last layouts of the FP4 tile, edge A and the middle | places of the FP4 tile's groups as exact as those of the strip, new outlines (lay/npu/outl), lay/npu/joints.py places, then join the strip again |
| attn_tile has 0 of the 4 seams of 3 µm upright that the repeaters of the mesh's links need between its blocks<br>attn_tile has 0 of the 2 seams of 2 µm across that the repeaters of the mesh's links need between its blocks | soc.md, section 16, counts with links on metal 6 and 7 over the tiles, but the layouts of the attention tile close metal 1 to 7. Decided since: metal 8 and 9 with columns of repeaters, for which the tile was not made | join the attention tile again with four seams of 3 µm and two of 2 µm between its blocks (lay/npu/attn_joints.py places, flow/attn_tile_place.txt); draw the wires on metal 8 and 9 once and check them, the flow stops at metal 7 today |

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

What to do after a layout has gone on: nothing but `python3 tools/floorplan_check.py --write`. A run keeps its outline, pins and places from the floorplan to the end; the times of finished layouts come from `results/layout_runs/`, their outline and pins are compared with `gds/views/`. A block with a **new run** has to be read first: `flow/plan/read_odb.tcl` and `flow/plan/read_layouts.py`, their heads say how.
