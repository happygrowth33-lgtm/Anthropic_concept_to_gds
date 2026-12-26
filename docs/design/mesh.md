# Mesh: links between tiles, routers, node
The network of the compute die (`soc.md`, sections 5, 15 and 17, step 3) as RTL in `rtl/soc/`. Every number below says where it comes from: **M** measured in a run (command and log beside it), **C** calculated, **A** assumed.

## 1. What there is
| File | Module | What it does |
|---|---|---|
| `soc_rec_pkg.sv` | - | places of all header fields; written by `studies/soc_arch/records.py`, do not edit |
| `mesh_pkg.sv` | - | order of the ports, widths of the headers, rows in which writes turn |
| `soc_sync.sv` | `soc_sync_ff`, `soc_sync3`, `soc_rst` | two and three registers for bits from another clock; release of a reset. `+define+SOC_CDC_RANDOM`: a bit that changes less than 100 ps before the edge is seen now or a cycle later, by chance |
| `link_hello.sv` | `hello_tx`, `hello_rx` | the two ends of a link find each other over the credit wire |
| `link_word.sv` | `link_in`, `link_out`, `link_send`, `link_clk` | input and output queue in slices of 128 bits, control of the output queue, the clock that leaves with the words |
| `ss_port.sv` | `ss_port` | one side of a link between two tiles that touch: same frequency, any phase, the phase may move by 1,760 ps |
| `gray_port.sv` | `gray_port`, `link_rep` | one side of a long link or of a link between two clocks; one station of a long link |
| `beat_pack.sv` | `beat_pack`, `beat_unpack` | 7 words of 2,048 bits in 8 beats of 1,792 (ring link, near link) and back |
| `own_port.sv` | `own_port` | socket of the unit at the router |
| `mesh_router.sv` | `mesh_router`, `mesh_switch` | five ports, copies by mask, both planes |
| `mesh_node.sv` | `mesh_node`, `mesh_plane` | two routers, eight links, socket, x and y from the neighbours |
| | `mesh_end` | node at the edge (x = 0 or the bridge): socket and one link, no router; for the units beside the mesh |

All widths are parameters (`MD`, `SD`: bits of a word without its header; 512, 1,024, 2,048 and 4,096 run through the same code), as are the queues (`DEPTH`, `OQ`), the ring (`RING`) and the three special rows (`Y_MID`, `TURN_N`, `TURN_S`: 6, 5, 7 on the die, 3, 3, 3 in the demonstrator).

## 2. Ports
Order of the ports: 0 own, 1 north, 2 south, 3 west, 4 east; links: 0 north, 1 south, 2 west, 3 east. A word is `{header, extra, data}`, header on top: 68 bits in the memory plane, 58 in the second plane.
```
mesh_node   clk, rst_ni (from anywhere), rst_no (released in step with clk, for the unit)
            x_i, y_i, die_i from the west and the north;  x_o = x + 1 to the east, y_o = y + 1 to the south;  x, y, die for the unit
            mi_valid, mi_ready, mi_d  a word into the memory plane;  mo_valid, mo_d  a word out of it, cannot be stopped;  si_*, so_*  second plane
            m_lo_{clk,v,cr,d}[4], m_li_*[4], s_lo_*, s_li_*   links;  a side without a neighbour: li_clk = 0, li_* = 0
            start[8], stat[8]   start value and state of the links (0 to 3 memory plane);  cnt_sent, cnt_blocked [plane][port], 32 bits each
mesh_end    clk, rst_ni, rst_no;  i_valid, i_ready, i_d;  o_valid, o_ready, o_d  (o_ready = 1 for a unit that has a place for every word; the bridge may wait);  lo_*, li_*, start, stat  one link of one plane
ss_port     t_valid, t_ready, t_d  to the neighbour;  a_valid, a_h  a word arrives, with its header;  r_valid, r_pop, r_d  head of the queue, one cycle later at the earliest
gray_port   the same without `start`
beat_pack   i_valid, i_ready, i_d, i_s;  o_valid, o_ready, o_first, o_d, o_s        beat_unpack   i_valid, i_first, i_d, i_s;  o_valid, o_d, o_s
```

## 3. How a link works
- **Way of a word.** The sender drives all wires from registers and sends a clock that rises in the middle of the data (`link_clk`: it comes out of two registers, so it has passed the same tree, register and wire as its words; an inverter at the clock port would be early by the depth of the tree). The receiver writes the word with this clock straight into its input queue. Only the valid bit and the credit of the other way go through a ring of six entries, one entry per cycle, used or not.
- **Reading of the ring starts once**, three registers after its first write was seen, and then runs along. Nothing is synchronised again. A word is read 3 to 4 cycles after it was written, less what the phase has moved since: at least 1,240 ps at 1,760 ps. That is what the way from the queue to the first register behind the read multiplexer may take (1,200 ps and a register, `flow/soc_links.tcl`); the simulation checks the age of everything that is read (`ss_age`).
- **What the 1,760 ps have to hold**: movement of the phase between two tiles after the start, jitter of both clocks, and any change of the duty cycle, because the words are taken at the falling edge of the sender.
- **At the other end** an entry must be read before it is written again: 2,000 ps, less the way of the bit that starts the reading (limit 200 ps in `flow/soc_links.tcl`) and a hold time.
- **Start.** A credit sent to a tile that is still in reset would be lost, and the link would stand still for ever. So the ports say hello first, over the credit wire alone: long pulses (3 of 6 cycles) = "I am awake", short ones (1 of 6) = "I hear you", a row of ones = the credits. Tiles may leave the reset in any order and at any distance in time.
- **Forced start.** `stat[2:0]` shows how the reading pointer stands against the own cycles. The same number at `start` before the reset ends puts it there again, whatever the first synchroniser saw: a test that repeats cycle by cycle.
- **Watch.** `stat[5:3]` is the distance of the two pointers as seen through synchronisers, 2 after the start; `stat[7]` stays up when it has been 0 or more than 3. The phase has then moved by more than a cycle, at least 760 ps before a word can be lost.
- **Credits**: one per place of the queue. The loop takes 8 cycles and what the two crossings add: 8 to 10 without wires, 9 to 11 with 0.5 ns of wire each way, up to 12 with 1.0 to 1.2 ns (C). So the queue has **12 words, not the 10 of the plan**; with them the link carries 1.0000 word per cycle at every phase up to 1,500 ps of wire each way (M).
- **`gray_port`**: words and credits are counted by Gray pointers through three registers, so the two clocks may differ. 2^LGD words; full rate needs about 12 and 2 for every cycle of way (one way). `link_rep` costs half a cycle: it takes the data in the middle and sends the clock on inverted.

## 4. The router
Rule of the ways: `soc.md`, section 5.4, reference `studies/soc_arch/route.py`. Cycle 1: a word arrives and its way is found. Cycle 2: every output that has to get a copy picks one input, round robin, and the word goes through the switch into the register that drives the wires. The copies leave one after another, each when its output is free; a full output never holds up the copies for the others. Paths that the rule never uses do not exist (`PAIR`). Every output counts words sent and cycles blocked.
- **A write (HWR) must not go to row `Y_MID`.** No memory port stands there; if one did, 247 of the 837 links could wait for each other in a circle (found by the checker with his own model of the rule; assertion `a_row`).
- Without wires a hop takes 4.5 to 5.5 cycles, 5 on average (plan: 6): half a cycle of link, 3 to 4 in the ring, during the last of which the way is found, one through the switch. The wires come on top (section 6).

## 5. Wires between the tiles
Places of 2.18 x 1.275 mm (floor plan), 5,512 wires on every side of a tile: two planes, both ways (2 x 2,119 + 2 x 637). The attention tile closes M1 to M7, and between two rows of tiles 3.4 um are free. Two ways are left; **the circuits are the same in both**, only the wires take longer.

**Way 1, over the tile on M8 (east-west) and M9 (north-south)**, one repeater every 400 to 450 um. The groups of the tile open for them: four seams of 3 um for east-west, two of 2 um for north-south, together 1 % of the tile (not in its layout yet). Router, ports and queues stand in the gap of 269 um beside the tile. The floor plan has this way.
**Open: the three sources of the kit read the rules of M8 and M9 differently, and with the unchanged deck no bundle of wires is clean.** 32 straight wires on M8 and 32 on M9 with via stacks at both ends, drawn by `flow/soc_upper_wires.py`, checked with `flow/drc_asap7.py` (M; the kit's own runner finds the same places):

| Drawn | Markers of 266 rules |
|---|---|
| 40 nm wide, pitch 80 nm, our via stacks | 32: only M8.S.8 and M9.S.8, "1 um of distance beside an edge of 1 um and more" |
| 120 nm wide, pitch 240 nm | 62, the same two rules |
| 40 nm wide, pitch 1,040 nm | **0**: the via stacks are clean |
| 40 nm wide, pitch 80 nm, vias of the LEF | 432: 400 of width, area, enclosure and via; this is why the layout flow stops at M7 |

| Who reads | Rule for long wires | East-west on M8 | North-south on M9 |
|---|---|---|---|
| LEF, the rule of every tool | 40 nm wide and apart at any length; 1 um only beside metal that is 1 um wide | 35 % of the tracks | 20 % (23 % without the gap) |
| Manual, table 3.18.1 | from 1.8 um of length on 120 nm wide, 120 nm apart | **104 %, does not fit** (1,024 bits instead of 2,048: 65 %) | 61 % |
| Deck | 1 um apart as soon as one wire is longer than 1 um | impossible | impossible |

The owner has to decide which reading holds. **Way 2, without M8 and M9:** channels beside the tiles on M4 + M6 and M5 + M7. The floor plan counts 14,750 + 11,065 tracks per mm beside the supply: 5,512 wires need channels of 232 um, the array gets 1.8 mm higher, and the space below the strips, which the wires to the HBM need too, is then 92 % full (1,024 bits instead of 2,048: 80 %). So this way is hardly there; way 1 stays the plan.

| Layer | Repeater | ps per mm, typical | slow corner | 2.18 mm | 1.275 mm |
|---|---|---|---|---|---|
| M8 | BUFx12f every 400 um | 230 | 264 | 0.50 ns | |
| M9 | BUFx12f every 400 um | 220 | 252 | | 0.28 ns |
| M6 | BUFx12f every 150 um | 396 | 484 | 0.86 ns | |
| M5 | BUFx12f every 150 um | 461 | 546 | | 0.59 ns |

(M, estimated wires of the kit: `python flow/soc_wire_study.py <folder>`; the plan had 767 ps per mm with repeaters that the tools placed.)
- **A wire costs latency, not clock:** a hop takes 5 cycles on average and the delay of its wires; the credit comes back later by twice the delay. The queue of 12 words keeps one word per cycle up to 1,500 ps of wire each way (M, section 7).
- **The repeaters stand at the same places for all wires of a link, the clock as well** (`flow/soc_wires.tcl`). Only then a word and its clock arrive together. Where the tools chose the places, strips of 1 mm spread by 503 ps (`docs/notes/notes_soc_noc.md`, section 6).

## 6. Timing of a link
Constraints: `flow/soc_links.tcl`, the same for a port, a plane and a node.
- Every wire of a link is checked for set-up and hold **against the clock that travels with it**. There are 500 ps from the data edge to the clock edge and 500 to the next data edge. At the border of the sending tile a wire may be 225 ps earlier or later than its clock; the receiving tile has the other 275 for its own wires, the register and jitter.
- Out of the queue and the ring into the own clock: 1,200 ps from edge to edge, without the depth of the two trees (`-ignore_clock_latency`). The bit that starts the ring: 200 ps. In the other direction only the reset crosses.
- No clock groups: a group would take the checks of the crossings away without a word. A missing clock reads as "met", so the number of checked pins is counted.

**Layout trial** (`flow/soc_trial.mk`): one `ss_port` with words of 132 bits (64 of data) at the end of 1.075 mm of wire, 270 wires 0.23 um apart, as many per um as at the side of a real tile, 9 repeaters in each. Two of these tiles, one turned by 180 degrees, are the longest link between two routers. `flow/soc_link_sta.sh` extracts the wires, joins the netlists and the wires of both tiles (`flow/soc_link_pair.py`) and checks all wires with a clock of its own for each tile at the typical, the slow and the fast corner.

Placed and with clock trees, before the detailed routing, wires estimated by the kit's values (M; ps; all 134 wires each way checked, 1,696 registers and gates behind them):

| Corner | Set-up left: data | valid bit | credit | Hold left | Queue to own clock, of 1,200 | Start of the ring, of 200 |
|---|---|---|---|---|---|---|
| typical, 0.70 V, 25 C | 477 to 523 | 192 | 378 | 302 to 415 | 769 | 110 |
| slow, 0.63 V, 100 C | 515 to 582 | 47 | 379 | 234 to 400 | 553 | 59 |
| fast, 0.77 V, 0 C | 465 to 501 | 257 | 390 | 339 to 424 | 883 | 136 |

- **The valid bit is the slowest wire**: it opens the clock gates of the queue, so behind the last repeater it still needs 242 ps with the set-up time of the gate (typical), a data bit 60. If the full width needs more, there is a way without any wide line behind the
  valid bit: the place that comes next is written in every cycle, and the valid bit only moves the pointer on. It costs a 13th place in the queue, because the place that comes next must be free, and the clock power of one word per link while nothing comes. Not built.
- A falling edge takes 5 ps longer than a rising one in every repeater, 97 ps on the whole way; the clock is sent as a rising edge. Most of the difference between the wires is this. Repeaters that invert would take it away.
- **Two bits per wire and cycle** (both edges of the clock, half the wires; not built): of the 1,000 ps of a bit 221 (typical) to 251 ps (slow) are lost over all data wires together, so of 500 ps about 250 would be left, 125 on each side, for jitter and noise.

## 7. Numbers
ASAP7, typical corner (0.70 V, 25 C) unless said otherwise. The needs come from `soc.md`, sections 5.1 and 15 (clock 1 GHz, aim 1.15 GHz = 870 ps).

| What | Need, plan | Value | Command |
|---|---|---|---|
| Area of one plane of a node with four links, 2,116 bits | 0.177 mm2 | **0.115 mm2** at 60 % (68,753 um2 of cells) | `GATE=1 PARAMS="W 2116" FILES=.. flow/run_orfs.sh mesh_plane asap7 1000 60 synth` |
| Slowest path in it, register to register, no wires | 870 ps | **574 ps** | `flow/synth_sta.sh mesh_plane asap7 1000_W2116_cg` |
| Way from queue and ring into the own clock | 1,200 ps | met | same |
| Bit that starts the ring | 200 ps | 88 ps with set-up | same |
| **One link**, words per cycle, worst of 20 phases, wires of 0 to 1,500 ps each way | 1.0 | **1.0000** at every length | `python tb/soc/mesh/run.py link mode=rate delay=<ps>` |
| How far the phase may move while words flow, worst of 50 start phases | 1,760 ps | **1,769 ps** one way, **1,765 ps** the other | `.. link mode=limit phases=50 step=4` |
| Words lost, doubled or changed: 5 x 200,000 cycles, phase moving, jitter 20 ps, duty cycle 30 ps, wires 300 ps apart | 0 | 0 | `.. link mode=flow cycles=200000 seeds=1-5` |
| Start: resets and clocks in any order, 900 starts | all | all | `.. link mode=reset runs=300 seeds=1-3` |
| **Mesh of 3 x 3 tiles**, every node on its own clock, phases moving by 1,760 ps, random words of all kinds in both planes, bridge that says no: 5 x 100,000 cycles | 0 faults | 1,463,103 words, 2,419,767 copies, **0 faults** | `.. mesh Y_MID=1 TURN_N=1 TURN_S=1 nx=3 ny=3 wests=2 cycles=100000 seeds=1-5` |
| Words that wait for each other in a circle: all 38,706 allowed words with one target, 837 links | 0 | 0 circles | `python tb/soc/mesh/check_ref.py` |
| Bits that cross between two clocks without a synchroniser or a rule | 0 | 0; 5 of 5 planted ones found | `python tb/soc/mesh/crossings.py`, `.. mutate.py crossings` |
| **One memory port to a block of 4 x 4 tiles**, 2,048 bits, wires 500 and 300 ps | 200 GB/s | **256 GB/s** | `python tb/soc/mesh/rates.py <file> width2048` |
| **All 16 ports of a half at once**, 200 GB/s offered by each, to any of its 32 tiles | 200 GB/s | **200.0 GB/s**, the slowest port too | same |
| the same, everything that goes | | 203.9 GB/s a port as a mean, 149.2 the slowest | same |
| the same at 1,024 bits, at 512 bits | 200 GB/s | 102.0 and 74.6; 51.0 and 37.3 | `.. width1024`, `.. width512` |
| Mesh of 8 x 13 nodes at full load against the same mesh on one clock: 32 memory ports, any tile of their half | 97 % | 99.2 % (25.8 words per cycle) | `.. rates.py <file> load` |
| the same, 64 tiles to any other tile | 97 % | 98.7 % | same |
| the same, all nodes, any set of columns and rows (one run, few words with many copies) | 97 % | **95.9 %**; without wires 100.5 % | same |

Area by width of the data, C from that run (equal slices of 128 bits: 4,130 um2 each, and 3,572 um2 that do not depend on the width), one plane and node at 60 %: 512 bits 0.033 mm2, 1,024 bits 0.061, 2,048 bits 0.116, 4,096 bits 0.226. The four ports are 88 % of it, mostly the queues of 12 words.

## 8. What the narrow trial does not show
- The select and enable lines of the queues run over 9 slices of 128 bits in a plane, 1 in the trial. The synthesis at full width has them, without wires.
- The clock that arrives drives about 110 registers and gates in the trial, about 25,000 registers behind their gates at 2,116 bits. Its tree is deeper; it stands behind the queue and moves with the words, but its spread between two slices eats from the 275 ps of the receiver.
- The router, the second plane and the unit are not in it. The wires lie on M4 and M6, not on M8 and M9.
- One extraction corner, no derates, no noise between neighbouring wires, no drop of the supply.

## 9. Open
- **M8 and M9**: which reading of the kit's rules holds (section 5). The plan needs the reading of the LEF (a waiver of M8.S.8 and M9.S.8 for thin wires); the way without these layers is 92 % full.
- **The attention tile** has no seams for the repeaters yet.
- **Reset of one tile alone** is not supported: a neighbour that goes on would keep words and credits of the time before. All nodes of a die go into reset together and may leave it in any order.
- **A layout of the whole node** at full width; the tile's macro is the place for it.
- Phase that moves by more than 1,760 ps: `stat[7]` warns at least 760 ps earlier, but nothing in the circuit starts the link again.
