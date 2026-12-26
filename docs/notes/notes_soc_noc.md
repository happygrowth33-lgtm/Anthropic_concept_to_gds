> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# On-die network and clocking (study, 2026-12-25)

S = $S, W = $S/work_soc_noc. Labels: (M) measured, (P) published, link in section 10, (C) calculated by `$W/noc.py` (output `noc.txt`, `noc.json`) or by the
formula given, (A) assumed, (mem) from memory. "a / b" = MiniMax M4 / DeepSeek-V4.1-Flash, 128 requests, 294K tokens. "Dense" = model with grouped queries that reads its whole cache in
every step (shape of GLM-4.5, 131K tokens, 8 requests). A compute die has two equal halves. Each half has one flash stack, two HBM stacks (near = above the FP4 block, far = above the attention array) and 45 attention tiles.

## 1. Answer
- A mesh is right for one job: HBM to attention tiles. There it does make place and route easier: one hard tile with its router, repeated 90 times, joined by abutment, no wires on top.
- A mesh is wrong for the expert weights. That flow is the largest and never changes its way. It keeps dedicated pipelined links. On the mesh it would need a second plane as wide as the first (2.9 TB/s per half die at the worst moment, C).
- Mesh: one plane, 2,048 bits, 9 x 5 tiles per half die, along the column first. **Both HBM stacks feed the columns, the far one from above, the near one from below.** Where the memory enters matters more than
  the number of wires: the same 4,176 wires per tile and axis keep the tiles 43 % or 97 % busy (C).
- This net is not made for M4. Its design point is every tile taking 64 bytes per cycle from any controller, 2.88 TB/s per half die (C). M4 needs at most 1.65. DeepSeek needs 0.95
  on average while its attention runs and at most all of it in short moments. A dense model needs all of it all the time (C).
- Clock: one source, an own small tree in every hard tile, and the clock sent along with the data. Neighbours need the same frequency, not the same phase. Long links and foreign clocks end in a FIFO with Gray pointers.
- One tree for the die is not realistic with open tools: it would be 23 cycles deep, and 5 % difference between two branches is more than one cycle (C from M).
- **The plan has no room for the wires between the FP4 block and the HBM.** This is the finding that needs action first (section 3).
- Cost: routers 19.7 mm2 per die = 2.3 % (C), 44 / 46 % of the usable tracks on M6 / M7 over a tile (C), at most 11 W per die for the mesh, 29 W with the highest published wire value (C).

## 2. Flows
Bytes per second are for the package unless marked. "Half" = worst moment of half a die. Ways are means along x plus y from `$S/fp/draw.py` (C). Rates of rows 1 to 5 come from `dev7/model/package_model.py` (C).

| Flow | M4 / DeepSeek, mean | Worst moment | Dense model | Way, mm | Mapping | Delay allowed | Goes over |
|---|---|---|---|---|---|---|---|
| 1 expert weights, flash to FP4 | 8.92 / 8.47 TB/s | 192 GB/s per channel | same circuit | 2 to 8 | fixed | 5.5 us of page buffer (C) | inside the channel, exists |
| 2 ring, flash to HBM and back | 2.78 / 2.56 TB/s each way | 182 / 171 GB/s per channel | less, no gap | 8.3 near, 16.0 far | fixed, channel = controller | microseconds | 16 dedicated links per stack |
| 3 fixed weights, HBM to FP8 | 0.31 / 0.62 TB/s | half: 1.44 / 1.92 out of HBM, 2.88 into tiles | 0.73 TB/s mean | 6.9 far, 21.7 near | by tile group | 400 cycles (M) | mesh, copied in the routers |
| 4 KV blocks, HBM to FP8 | 0.26 / 0.69 TB/s | half: 1.65 / at most 2.88 | 11.5 TB/s all the time, half 2.88 | same | by request | 600 cycles (M) | mesh |
| 5 index, HBM to FP4 rows | 0.42 / in row 4 | 29 GB/s per channel | none | as row 2 | by request | microseconds | way back of the ring links, idle then |
| 6 inputs of the tiles (x, attention results) | 5.64 MB per tile and layer (M4) | 88 us on 512 bits = 19 % of the attention time | small | 5.2 | same data for 22.5 tiles | one job, two banks | 512-bit plane, copied |
| 7 sums of the tiles | - | W_Q: 0.47 TB/s raw (52 bits), 0.07 rounded | - | 5.2 | by job | one job | round inside the tile, then 512-bit plane |
| 8 activations to the experts | 2.8 / 1.8 MB per stack and layer | 78 / 50 us at today's 36 bytes per cycle | 0.2 MB | 10.4 | by token | **none today: 3.8 / 7.7 % of a layer** | 512-bit plane, engine port 36 to 64 bytes: 44 / 28 us |
| 9 results of the experts | 0.020 / 0.039 TB/s | spread over the layer | - | 10 | by token | one expert | 512-bit plane |
| 10 between the halves of a die | - | 0.72 / 0.96 TB/s each way, one copy of the fixed weights per die | 0 if a copy per half | 20.7 | by placement | 400 cycles | 4 links of 2,048 bits each way = 1.02 TB/s |
| 11 to the other compute die | activations 1.9 / 1.1 MB per layer | 0.72 / 0.96 TB/s with one copy per package | - | 18.9 | by token | 1 us | 8 UCIe modules, 1.5 TB/s, 3.1 of 11 mm edge |
| 12 new KV to HBM | 0.13 / 0.03 GB/s | - | 0.70 GB/s | same as 4 | by request | a step | 512-bit plane |
| 13 load a model, save KV, refresh flash; prompts and tokens | -; at most 0.04 GB/s (C from A) | 0.8 to 3.4 GB/s per stack (A), 2 to 8 minutes for 1.57 TB; writing worn blocks again takes 5.7 (M4) and 4.6 (V4.1-Flash) at full speed, 1.2 and 1.0 at the heat limit (C, corrected on 26 December) | same | 21 to 32 | by host | seconds | 512-bit plane |
| 14 requests for blocks, 8 bytes each | 1.9 / 2.6 GB/s | 11 GB/s per die | 24 GB/s | same as 4 | by request | in rows 3, 4 | 512-bit plane |
| 15 control, status, debug | 128 bytes per layer over the chip (`notes_soc_cpu.md`) | traces | same | whole die | fixed | 8.5 us and more | own 64-bit network |

- Should the queries go to the cache instead? M4: sums of 1.58 MB against 0.52 MB of cache per token and layer: no. GLM-4.5: 6.3 against 268 MB: yes, 2.4 % (C). But one request alone in one controller then
  keeps only 3 of 45 tiles busy. So the net must carry the full rate, and placing data near the tiles stays a free choice of the software.
- `hbm_ctrl` cannot stop its read data (RTL). Each controller needs a buffer in front of the mesh. The model used up to 45 KiB. 128 KiB hold everything that can be asked for: 1.4 mm2 per die (C, RAM density A).
- During M4's attention the ring writes into the same HBM. Then the HBM, not the mesh, sets the limit: 4.16 TB/s for the package (package model).

## 3. The wires do not fit into the plan
Usable tracks per mm: 11,065 on M6 (horizontal), 10,533 on M7 (vertical) (C from the router's own report). Every link has 40 wires besides its data (A).
The platform routes up to M7. With M8 and M9 allowed the first layouts had four more kinds of rule violations (M, co-design document of the repository, line 136).

| Passage, per half die | Ring links 2 x 1,536 bits | 2 x 2,048 bits |
|---|---|---|
| above the FP4 block, x 2.0 to 11.9: 16 ring links up, 8 links of the near stack down | 69,344 wires = 67 % of all tracks | 85,728 = 82 % |
| the same with the array 2 mm further right | 55 % | 69 % |
| between HBM PHY and attention array: 8 ring links to the far stack at 80 % use | 2.8 mm needed, 0.8 mm there | 3.8 mm |
| below the array: 8 links of the near stack and the 512-bit plane | 2.1 mm | 2.1 mm |

- 6.1 of the 9.9 mm above the FP4 block lie over FP4 macros. The hard row macro stops at M5 (M, `$S/pnr13/pe_row_fp4_asap7_800_cg_hard`), so M6 and M7 are free there, except for what the group of eight
  macros uses. That is not known yet: its layout has not passed global routing (runs in `$S/pnr12`, `$S/pnr14`).
- Proposal: array 2 mm to the right and 2 mm down, a channel of 2.8 mm above and 2.1 mm below it. With 8 x 6 tiles of 1.22 mm it covers x 13.9 to 23.7; height 2.5 + 2.8 + 7.3 + 2.1 = 14.7 of 16.5 mm (C).
  It fits into the free 520 mm2.
- Ring links of 1,536 bits: 192 GB/s at 1 GHz for the 182 needed. At the slow corner of the row macro (824 MHz, M) 158 GB/s: at most 3.5 % less from the flash (C). They save 25 % of the wires.

## 4. Networks compared (half a die, 45 tiles, 16 controllers at 200 GB/s each (M), tile with 8 block places as in RTL)
| Net | Tracks M6 / M7 over a tile | Routers, mm2 per die | Busiest place, M4 / dense | Tiles busy, M4 / dense | Cycles for a block, dense: mean, 99 % |
|---|---|---|---|---|---|
| 1 plane 512, memory at both ends of the columns | 9 / 9 % | 3.4 | 1.61 / 2.81 | impossible | - |
| 1 plane 1,024, same | 17 / 18 % | 10.7 | 0.80 / 1.41 | 73 / 48 % | 763, 1,574 |
| **1 plane 2,048, same** | 33 / 35 % | 15.7 | 0.40 / 0.70 | **97 / 97 %** | 213, 431 |
| 1 plane 2,048, near stack from the side, row first | 33 / 35 % | 15.7 | 0.89 / 1.56 | 72 / 43 % | 593, 1,818 |
| 2 planes 1,024 | 34 / 36 % | 21.5 | 0.80 / 1.41 | 88 / 57 % | 660, 1,155 |
| 2 planes, 2,048 only in the direction of entry | 38 / 44 % | 24.6 | 0.50 / 0.88 | 95 / 64 % | 455, 1,133 |
| 2 planes 2,048 | 67 / 70 % | 31.4 | 0.40 / 0.70 | - / 98 % | 229, 335 |
| switch 16 x 45 at the HBM, private links of 512 bits | 23 % of M7, top row | 31 per half for its channel | 0.57 / 1.0 | not simulated, no reserve | - |
| ring 2,048, both ways | 33 % | - | 0.80 / 1.41 | carries 2.05 of 2.88 TB/s, two needed | 15 stops on average |

All (C). Busiest place = load of a link or entry in a steady flow, above 1 = impossible. Tiles busy and cycles = cycle model.
- Place and route. Mesh: one kind of tile, neighbours touch, all wires inside the tile, none longer than 1.3 mm, no channels. Switch: a block of its own in a channel of 3.0 mm (33,408 wires), and its links pass over up to
  four other tiles: five kinds of tile, or one with room for all. Ring: one kind of tile in a snake. Separate tree for shared weights: other branches in every tile and 17 % of a layer per direction (C).
  Dedicated links: a repeater tile of 1 mm over the FP4 macros, and a channel (section 3).
- Weights for two tiles at once: 98 % busy, HBM reads only 1.41 instead of 2.82 TB/s (C). Copies in the routers cost 333 um2 per router for header and
  control (M, 128 bits) and almost nothing per further bit; published: 5.8 % (P, 2603.26438). A separate tree would fix which tiles share. That differs by model: 2, 3, 4 groups.
- The tile itself: the FP8 row uses 3 to 12 % of M6 and 2 to 8 % of M7 (M, two layouts in `$S/pnr10`). With 44 / 46 % for all three networks about 56 / 54 % are used (C).
- Time of a block from request to last word: mean 213 cycles, 99 % below 431, of these 125 for request and HBM (A). The tile hides 400 to 600 (M).
- 8 x 6 tiles fit the eight controllers of a stack better than 9 x 5: one far and one near controller per column, 98 % busy, 3.00 TB/s, 96 tiles per die (C). FlooNoC also chose its number of rows after the HBM channels (P).
- Energy 0.22 to 0.29 pJ per bit from the entry to the tile, other nets 0.26 to 0.31 (C: wire 0.0252 pJ/bit/mm M, router 0.019 pJ/bit P). Worst 5.5 W per half die. The ring links take more: 7.5 W mean, 15.7 W worst per die
  (C, 0.0277 with registers). With the highest published value for logic wires, 0.1 pJ/bit/mm: mesh 0.65 pJ per bit, 14.5 W per half die; ring links 28 and 58 W per die (C).
- Router area (C): five-port router synthesised for 1,000 ps in 7 nm with 128 and 256 bits, 2,239 and 4,050 um2 (M), so 14.15 um2 per bit; 0.86 um2 per bit and word of queue (M); 60 % density (A).
  Checked with the published router up to 512 bits: 16.1 um2 per bit (M), of these 1.75 for resets of data registers that are not needed, so 14.4 (C). With these resets the mesh needs 0.6 mm2 more per die (C).

**The model against cases solved by hand** (hand / model): one packet over 11 links 37 / 37 cycles; four sources in a line share a sink 1/2, 1/4, 1/8, 1/8 / same; sink 1.0 / 1.001 packets per cycle; 8 x 8 mesh with uniform traffic, busiest
link 2.0 / 2.0; queue behind four inputs, load 0.5: 0.375 / 0.392 cycles, load 0.8: 1.5 / 1.573; copies to the same two outputs from two inputs, packets of one word: 2 / 2 cycles, of two words: stuck / stuck.
Chosen net, busiest row link: 20 pairs x 8 GB/s = 160 of 256 GB/s = 0.625 / 0.625. Run: `nice -n 10 python noc.py`, 56 s on the loaded machine, 23 s of processor time.

## 5. Clocking compared
| | one tree | one source, tree per tile, clock sent with the data | own clock per tile, Gray FIFOs | pausible FIFOs |
|---|---|---|---|---|
| limit | die: 29.5 mm x 767 ps/mm (M) = 23 cycles deep, 5 % difference = 1,132 ps. Array alone: 6.6 cycles, 329 ps | depth does not matter; phase of neighbours may move 1,760 ps after the start | none | none |
| cycles per hop | 3 | 5 | 7 | about 1.3 per crossing instead of 4 (P) |
| words of queue for full speed | 8 | 10 | 16 | - |
| tiles busy, dense | 98 % | 97 to 99 % | 98 %; 88 % with 10 words | - |
| routers, mm2 per die | 13.6 | 15.7 | 22.2 | custom cell |
| sign-off | whole die at once, again after every change | each kind of tile once per corner, each kind of link once | same, plus failure rate of the synchronisers | same, plus a mutex by hand |
| test and debug | simplest | repeatable: the start value of a link can be read and forced | not repeatable cycle by cycle | not repeatable |
| frequency per domain | no | gate a tile; own frequency per island | per tile | per tile, follows the supply |
| risk | will not close with these tools (C, not tried) | clock wire must match its data | area, delay | cell not in the kit |

- Measured trees: 125 to 158 ps in the row macro, about 725 ps for two levels = 73 % of a cycle (M). A third level under one tree passes a cycle.
- Why 1,760 ps: a word is written every cycle, reading starts two registers after the first write was seen. Margins 1,762 ps early, 981 ps late with 4 words, 1,981 with 5 (C, read path 258 ps M). So 5 words, not 4.
- How much phase moves (C, each branch 10 % slower or faster after the start, A): 479 ps for neighbours in a column, 1,234 ps between columns if the trunk enters through the middle row. From the edge row it would be about 2,360 ps: too much. **Middle row.**
- The data are stored only once: the router's input queue is written with the clock that came with them. Only a valid bit runs through the 5 words.
- Crossing cells, 128 bits, 7 nm synthesis (M): sender 47 um2, 129 flip-flops; receiver with 4 words 383 um2, 652; FIFO with Gray pointers, 8 words, 3 registers 822 um2, 1,191.
- FIFO with Gray pointers, one cycle of wire each way (C): 8 words 89 % of full speed, 16 words 100 %, 6.4 cycles.
- The project already has one such crossing: `ucie_logphy_rx.sv` writes four words with the clock from the other die.
- Voltage per tile cannot be signed off: the ASAP7 platform has no level shifter, isolation or synchroniser cell (M). Its metastability constant is unknown, hence three registers.

## 6. How such a link is timed here (OpenROAD / OpenSTA, tried on two abstracts, `$W/sta`)
1. Tile alone. Sender: `clk_o = ~clk`, so the clock rises in the middle of the data. `write_timing_model` turns the clock output into an arc from `clk`, like a register (M).
2. Top, for every link: `create_generated_clock -name fwd_7 -source [get_pins a/clk] -divide_by 1 -invert [get_pins a/tx_e_clk]`, then `set_propagated_clock [get_clocks fwd_7]`. Setup and hold of all wires are now checked against
   the clock that travels with them. The trunk common to both drops out: 2 against 10 buffers of trunk made no difference (M). Toy link: worst slack 694 ps setup, 230 ps hold (M).
3. **Without step 2 the tool says MET with infinite slack (M).** So the script must count the checked pins and compare with the number of wires.
4. Skew of a bus: `set_max_skew` and `set_bus_skew` do not exist in this tool (M). Step 2 replaces them: setup and hold bound the difference between each wire and its clock, about -450 to +450 ps (C). Finished 1 mm strips without
   any skew rule spread over 503 ps typical, 587 ps slow (M). So it can be met if the clock wire is placed like its data. Give each tile half of the budget with `set_output_delay` and `set_input_delay` against the forwarded clock.
5. Gray pointers inside a tile: `set_max_delay 700 -ignore_clock_latency` and `set_min_delay 0 -ignore_clock_latency` from the pointer to the first register (M: 603 ps slack). Never add `set_clock_groups -asynchronous`: it removes
   these checks without a word (M: 132 paths, then 0). With nothing at all the tool takes both clocks as related: 132 paths, hold violations up to 645 ps (M).
6. Drift is a sum by hand: insertion delays of the trunk per corner against the 1,760 ps.

## 7. Recommendation
| Structure | Per die | Width | Ends |
|---|---|---|---|
| flash to FP4 | 32 | 2,048 bits, as in RTL | UCIe receiver |
| ring links | 32 | 1,536 bits each way, a register every 0.9 mm | Gray FIFO, 16 words |
| memory mesh | 2 x (9 x 5), better 8 x 6 | 2,048 bits, column first, copies in the routers, queues of 10 words | neighbours: same source; entries: Gray FIFO |
| second plane | on the same tiles | 512 bits | same |
| control network | all tiles, 9 controllers | 64 bits | Gray FIFO to 600 MHz |
| trunk between the halves | 4 each way | 2,048 bits, joins the lower ends of the columns | Gray FIFO |
| to the other die, to the host | 8 + 1 UCIe modules | 256 bytes per cycle | UCIe receiver |

No deadlock: a word fits as a whole into the next queue, the order of ways (column, then row) has no circle, a tile asks only for blocks that it has a place for, answers and requests use different planes.
**Every word is a packet of its own.** Copies of packets with several words block each other: two outputs each keep one packet and wait for the other one for ever (`noc.py check`).
Copies of a word may leave one after the other, else one full output can starve the rest.

**Take the router of FlooNoC, do not write one** (commit 3623659, Solderpad licence 0.51, permissive). Same script, 7 nm, after synthesis without wires, between registers (M):

| Router, five ports, two words per queue | um2 | shortest period |
|---|---|---|
| own study router, 128 / 256 bits, no copies | 2,239 / 4,050 | 810 / 863 ps |
| FlooNoC, 128 bits, no copies | 2,380 | 706 ps |
| FlooNoC with copies, 128 / 512 bits | 2,713 / 8,904 | 866 / 829 ps |

It goes column first, copies to groups of tiles and lets copies leave one after the other. To change:
- its input queue has one clock. Ours is written with the neighbour's clock and so is the crossing itself. A separate crossing of 5 words in front of it would cost 4.8 mm2 per die (C);
- credits around the link, because its ports shake hands within a cycle;
- groups given by two corners, because its masks name only groups of 2, 4 or 8, and a half has 5 or 6 rows. The number of bits stays the same;
- no resets for the data registers. The sender of the link is ours too (section 5); `bsg_link_sdr` is a published pattern.

**Clocks per die**: one 1 GHz source for about 460 hard tiles, each with its own phase; or one source for each of 8 islands (2 FP4 blocks, 2 arrays, 4 HBM edges), because long links have Gray FIFOs anyway. Besides: 41 receive clocks of UCIe (32 flash,
8 other die, 1 host), 4 of the HBM PHYs, 1 control (600 MHz), 1 test and reference.

**Hard tiles, third level** (sizes C): FP4 segment of 4 x 8 row macros, 0.76 x 0.52 mm, 256; channel head (page buffers, staging, SwiGLU, engine station) 32; flash link (UCIe) 32; HBM port (controller, 128 KiB buffer, 1 mm pitch) 32;
attention tile with three routers and rounding, 1.22 mm square instead of 1.13, 90 to 96; vector tile with the same outline and ports, 4 clusters each, 4; die-to-die and host 9; controller 9; clock and test 1; repeater tile of 1 mm, many.
**Fourth level**: the die. Only abutted tiles, repeater tiles and an unbalanced clock trunk. No timing between tiles except the links.

## 8. What makes it open to other models
- Any tile reads any block of the 16 controllers of its half, alone or together with any rectangle of tiles. Which requests, copies and groups go where is a table, not a circuit.
- What this costs against a net of half the width: +5.0 mm2 per die (0.6 %) and 2,048 more wires per tile and axis (C). It lifts a dense model from 48 to 97 %, and M4 itself from 73 to 97 %.
- A new kind of tile needs the same outline and the same three ports, nothing else. That is the place to try new architectures.
- `noc.py` takes a model as one line of a table (layers, tokens, rates). The cycle model needs only cycles per block and how many tiles share a stream.
- Fixed on purpose: channel = controller for the ring, tiles of a half use its own HBM first. A model without experts in flash does not use these links; its FP4 rows then stand still.

## 9. Smallest demonstrator
1. RTL: 3 x 3 tiles, links of 128 bits, the published router with the changes of section 7, 10 words of queue, 5 words for valid, traffic source and checker in each tile, one Gray port at the edge.
2. Simulation: every tile clock has its own random phase; during the run it moves by 0 to 2,500 ps. Passed if no word is lost, doubled or changed, and the rate is at least 98 % of the same mesh with one clock.
   It must fail above 1,760 ps, else the test does not test. Planted bugs: clock not inverted, start one cycle early, pointers not Gray, one credit too many.
3. Layout: one tile of 0.4 mm as hard macro, nine times by abutment, trunk through the middle row, no balancing. Passed if all links are checked (count) and meet at typical and slow corner, and if changing one tile leaves the other sign-offs valid.
4. Then the same tile with 2,048 bits and 1.2 mm, first without multipliers. This shows whether 44 % of the tracks really route.

## 10. Published chips and blocks
- SpiNNaker2, 22 nm, 102 mm2, 152 cores, silicon (arXiv 2607.24396): 10 hard macros of one size, "All macro interfaces are asynchronous to remove inter-macro timing relations, thus only interface components need to be timing analyzed"; 5 cycles per hop.
- FlooNoC, 12 nm layout (arXiv 2409.17606): "one synchronous clock domain"; the gap for the clock tree "prevents a direct abutment of the tiles"; 0.15 pJ per byte and hop, 1.26 GHz, 3.5 % of a tile. Earlier version with abutted tiles: 2305.08562.
- Tenstorrent Wormhole (github.com/tenstorrent/tt-isa-documentation, e76f205): "a single clock domain containing every NoC router and every Tensix tile", two networks in opposite directions, 256 bits. So a large single domain is possible with commercial tools.
- Occamy (arXiv 2501.07330): three domains, die-to-die link sends its clock. FlatAttention (2505.18824): mesh with copies along rows and columns, HBM traffic 16 times lower.
- BaseJump STL 9b14160 `bsg_link_sdr` (github.com/bespoke-silicon-group/basejump_stl): the same link, "the clock trees can be fully independent in different hierarchical blocks", with constraints for 14 nm.
- Survey 2603.03470 on the pausible FIFO of NVIDIA (2015): 1.34 cycles instead of about 4, only the mutex needs custom design. NVIDIA's 16 nm chip with 19 clock domains (research.nvidia.com, 2019-05) and Intel's 80-tile chip
  were seen only as search results. Their pages could not be opened from here.

## 11. Where we are, and corrections
- Today: two physical levels (row macro done, group of eight not yet through routing). One clock for everything, except the UCIe receiver. No network, no other crossing, no processor. Levels three and four are this proposal.
- The brief says published wire energy is 6 to 10 times ours. FlooNoC's 0.15 is per **byte**: 0.019 pJ per bit and hop of about 1 mm, close to our 0.0252. The 0.2 of 2602.18568 is for a DRAM core die; its table for a 2 nm logic tile says 0.1 pJ/mm for bus wires.
  Range for logic: 0.02 to 0.1.

## 12. Not known, not checked
- M7 used by the FP4 groups; the changed floor plan is not drawn. No layout and no RTL simulation of a link or router was made; 2,048-bit routers are extrapolated from 128 to 512 bits. The switch takes
  829 ps at 512 bits without wires (M). With 2,048 bits and wires it may need one more cycle: 97 % busy with the same queues, 98 % with 12 words (C).
- The model has half a die, HBM as servers of fixed rate without refresh pauses, 100 cycles of delay (A), no ring traffic in the same controllers, no 512-bit plane.
- Assumed: 10 % drift, 60 % density, 40 extra wires per link (no parity: 32 more for 64-bit groups), RAM 0.043 um2 per bit. Not in the kit: on-chip variation, PLL, metastability data.
- Write rate of the flash is published nowhere we looked. Wire energy is a lower bound (short strips, no crosstalk from neighbours of other nets).
