# Mesh: links between tiles, routers, node
The network of the compute die (`soc.md`, sections 5, 15 and 17, step 3) as RTL in `rtl/soc/`. Every number below says where it comes from: **M** measured in a run (the command stands beside it), **C** calculated, **A** assumed.

## 1. What there is
| File | Module | What it does |
|---|---|---|
| `soc_rec_pkg.sv` | - | places of all header fields; written by `studies/soc_arch/records.py`, do not edit |
| `mesh_pkg.sv` | - | order of the ports, widths of the headers, rows in which writes turn |
| `soc_sync.sv` | `soc_sync_ff`, `soc_sync3`, `soc_rst` | two and three registers for bits from another clock; release of a reset. `+define+SOC_CDC_RANDOM`: a bit that changes less than 100 ps before the edge is seen now or a cycle later, by chance (without effect until 26 December, 14:26 UTC: section 7) |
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

Beside it: `flow/soc_links.tcl` (how a link is constrained, for `ss_port`, `gray_port`, `mesh_plane`, `mesh_node`), `flow/soc_trial.*`, `flow/soc_wires.tcl`, `flow/soc_link_*` (layout trial of a link and its timing), `flow/soc_wire_study.py`, `flow/soc_upper_wires.py` (section 5); benches `tb/soc/mesh/` (links, router, meshes, rates, planted faults, proofs), `tb/soc/mesh_ctl/` (joined with the controller) and `tb/soc/mesh_ring/` (packer over a long way).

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
- **Forced start.** `stat[2:0]` shows how the reading pointer stands against the own cycles. The same number at `start` before the reset ends puts it there again, whatever the first synchroniser saw: a test that repeats cycle by cycle. The moment from which the port listens has to be the same, too: it hung on the synchroniser until the repaired switch (section 7) showed two of 200 forced runs that differed, and is now counted from the pointer.
- **Watch.** `stat[5:3]` is the distance of the two pointers as seen through synchronisers, 2 after the start; `stat[7]` stays up when it has been 0 or more than 3. The phase has then moved by more than a cycle, about 760 ps before a word can be lost (M).
- **Credits**: one per place of the queue. The loop takes 8 cycles and what the two crossings add: at the worst phase 10 cycles with wires up to 500 ps each way, 11 up to 900 ps, 12 up to 1,500 ps (M, from the words per cycle of shorter queues, section 7). A start bit that is seen a cycle late makes it one cycle longer at a few phases. So the queue has **12 words, not the 10 of the plan**: with late bits they keep one word per cycle up to 1,400 ps of wire each way, not at 1,500 ps (0.923; M). Planned are 500 ps over the tile and 860 ps beside it.
- **`gray_port`**: words and credits are counted by Gray pointers through three registers, so the two clocks may differ. 2^LGD words; full rate needs about 12 and 2 for every cycle of way (one way). `link_rep` costs half a cycle: it takes the data in the middle and sends the clock on inverted. **A station has to hold its clock back during its own reset, as `link_rep` does**: this port says "I hear you" as soon as the clock of the other side runs in it (`ss_port` waits for the first pulse). With a station that lets the clock through and leaves its reset later, credits are lost (M, `python tb/soc/mesh/mutate.py gray`, fault "station sends the clock on during its reset").

## 4. The router
Rule of the ways: `soc.md`, section 5.4, reference `studies/soc_arch/route.py`. Cycle 1: a word arrives and its way is found. Cycle 2: every output that has to get a copy picks one input, round robin, and the word goes through the switch into the register that drives the wires. The copies leave one after another, each when its output is free; a full output never holds up the copies for the others. Paths that the rule never uses do not exist (`PAIR`). Every output counts words sent and cycles blocked.
- **A write (HWR) must not go to row `Y_MID`.** No memory port stands there; if one did, 247 of the 837 links could wait for each other in a circle (found by the checker with his own model of the rule; assertion `a_row`).
- Without wires a hop takes 4.5 to 5.5 cycles, 5 on average (plan: 6): half a cycle of link, 3 to 4 in the ring, during the last of which the way is found, one through the switch. The wires come on top (section 6).

## 5. Wires between the tiles
Places of 2.18 x 1.275 mm (floor plan), 5,512 wires on every side of a tile: two planes, both ways (2 x 2,119 + 2 x 637). The attention tile closes M1 to M7, and between two rows of tiles 8 um are free. Two ways are left; **the circuits are the same in both**, only the wires take longer.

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

**Way 2, without M8 and M9:** channels beside the tiles on M4 + M6 and M5 + M7. The floor plan counts 14,750 + 11,065 tracks per mm beside the supply: 5,512 wires need channels of 230 um, the array gets 1.77 mm higher, and the space below the strips, which the wires to the HBM need too, is then 93 % full (60 % today; 1,024 bits instead of 2,048: 80 %).

| | Way 1: over the tile on M8 and M9 | Way 2: channels beside the tile on M4 to M7 |
|---|---|---|
| Tracks used | 35 % of M8, 20 to 23 % of M9 | 93 % between strips and array; 80 % with 1,024 bits |
| Size | tile 1 % larger (seams), array as planned | array 1.77 mm higher |
| Delay of a link, typical | 0.50 ns east-west, 0.28 ns north-south | 0.86 ns, 0.59 ns: inside the 1.4 ns that the queue covers |
| Speed | as planned | as planned if the wires find room; with 1,024 bits 10 % less as a mean of 38 models (C, `docs/bus_widths.md`) |
| What it needs | the reading of the LEF (a waiver of M8.S.8 and M9.S.8 for wires of 40 nm), our vias, the attention tile joined again with its seams | nothing from the kit; the tile stays as it is |

**Recommendation: way 1, with the reading of the LEF and a written waiver for the two rules.** The reading of the deck cannot be meant: it forbids any two wires longer than 1 um side by side, so nobody could use the two layers at all; in the LEF the same 1 um stands for metal that is 1 um wide. Way 2 costs 1.77 mm and is at the limit of what can be routed, or costs a tenth of the speed. **The owner has to decide**, before the attention tile is joined again. The RTL does not depend on it.

| Layer | Repeater | ps per mm, typical | slow corner | 2.18 mm | 1.275 mm |
|---|---|---|---|---|---|
| M8 | BUFx12f every 400 um | 230 | 264 | 0.50 ns | |
| M9 | BUFx12f every 400 um | 220 | 252 | | 0.28 ns |
| M6 | BUFx12f every 150 um | 396 | 484 | 0.86 ns | |
| M5 | BUFx12f every 150 um | 461 | 546 | | 0.59 ns |

(M, estimated wires of the kit: `python flow/soc_wire_study.py <folder>`; the plan had 767 ps per mm with repeaters that the tools placed.)
- **A wire costs latency, not clock:** a hop takes 5 cycles on average and the delay of its wires; the credit comes back later by twice the delay. The queue of 12 words keeps one word per cycle up to 1,400 ps of wire each way (M, section 7).
- **The repeaters stand at the same places for all wires of a link, the clock as well** (`flow/soc_wires.tcl`). Only then a word and its clock arrive together. Where the tools chose the places, strips of 1 mm spread by 503 ps (`docs/notes/notes_soc_noc.md`, section 6).

## 6. Timing of a link
Constraints: `flow/soc_links.tcl`, the same for a port, a plane and a node.
- Every wire of a link is checked for set-up and hold **against the clock that travels with it**. There are 500 ps from the data edge to the clock edge and 500 to the next data edge. At the border of the sending tile a wire may be 225 ps earlier or later than its clock; the receiving tile has the other 275 for its own wires, the register and jitter. The valid bit has shares of its own (90 ps behind its clock at most when it leaves, taken as 400 ps late when it comes), because it opens the clock gates of the queue: the reason is below.
- Out of the queue and the ring into the own clock: 1,200 ps from edge to edge, without the depth of the two trees (`-ignore_clock_latency`). The bit that starts the ring: 200 ps. In the other direction only the reset crosses.
- No clock groups: a group would take the checks of the crossings away without a word. A missing clock reads as "met", so the number of checked pins is counted.

**Layout trial** (`flow/soc_trial.mk`): one `ss_port` with words of 132 bits (64 of data) at the end of 1.075 mm of wire, 270 wires 0.23 um apart, as many per um as at the side of a real tile, 9 repeaters in each. Two of these tiles, one turned by 180 degrees, are the longest link between two routers. `flow/soc_link_dump.tcl` writes netlist and wires of the tile, `flow/soc_link_pair.py` joins two of them, `flow/soc_link_sta.tcl` checks all wires with a clock of its own for each tile at the typical (0.70 V, 25 C), the slow (0.63 V, 100 C) and the fast corner (0.77 V, 0 C).

**Stage reached: placed, clock trees, routes of the global router. The detailed router has not run on the second trial yet (26 December, 15:00 UTC), so no number here stands on finished wires** (section 8). Resistance and capacitance of every wire come from the layers of its global route (`WIRES=grt flow/soc_link_sta.sh <folder>`). The run: `GATE=1 PARAMS="W 132" FILES=".." flow/run_orfs.sh soc_trial asap7 1000 0 /work/results/asap7/soc_trial/base/5_1_grt.odb`. All in ps, M; all 134 wires each way checked, 1,696 registers and gates behind them, no wire without a check:

| Trial | Corner | Set-up left: data | valid bit | credit | Hold left | Queue to own clock, of 1,200 | Start of the ring, of 200 |
|---|---|---|---|---|---|---|---|
| 1: same shares for all wires | typical | 262 to 484 | 129 | 206 | 379 to 587 | 764 | 110 |
| | slow | 300 to 543 | **-39** | 203 | 311 to 558 | 544 | 59 |
| | fast | 261 to 464 | 201 | 227 | 413 to 591 | 882 | 136 |
| **2: valid bit with shares of its own** | typical | 261 to 486 | 285 or more | 200 | 368 to 583 | 768 | 110 |
| | **slow** | 302 to 542 | **329 or more** | 195 | 296 to 557 | 551 | 59 |
| | fast | 259 to 468 | 279 or more | 224 | 405 to 586 | 883 | 136 |

- **All wires of the second trial arrive in time at all three corners; the valid bit is no longer the worst one.** The least that is left is 195 ps, at the credit at the slow corner. In the tile, hold is met by 12 to 37 ps, set-up by 277 ps and more.
- **The first trial missed the slow corner by 39 ps at the valid bit**, although the tile met every limit: these are checked at the typical corner only. The valid bit opens the clock gates of the queue. Behind the last repeater it needed 242 ps with the set-up time of the gate at the typical corner and 448 ps at the slow one (three weak gates; the set-up time of a clock gate alone grows from 71 to 141 ps); a data bit needs 60. So the valid bit has shares of its own now (above).
- **If the full width needs more**, there is a way without any wide line behind the valid bit: the place that comes next is written in every cycle, and the valid bit only moves the pointer on. It costs a 13th place in the queue, because the place that comes next must be free, and the clock power of one word per link while nothing comes. Not built.
- **The router spreads the wires of a link over M4 and M6** (1.5 to 3.3 kOhm for the same 107 um), so the data bits arrive 222 ps apart (typical); with estimated wires, all alike, it was 46 ps. Harmless for one bit per wire and cycle. A falling edge takes 5 ps longer than a rising one in every repeater, 97 ps on the whole way; the clock is sent as a rising edge.
- **Two bits per wire and cycle** (both edges of the clock, half the wires; not built): of the 1,000 ps of a bit 359 to 371 (typical) and 389 to 402 ps (slow) are lost over all data wires together, so of 500 ps only 141 to 98 would be left for jitter and noise. A single wire loses 132 to 188 ps: it needs all wires of a clock on one layer, or a clock for every group of wires on the same layer.

## 7. Numbers
ASAP7, typical corner (0.70 V, 25 C) unless said otherwise. The needs come from `soc.md`, sections 5.1 and 15 (clock 1 GHz, aim 1.15 GHz = 870 ps).

| What | Need, plan | Value | Command |
|---|---|---|---|
| Area of one plane of a node with four links, 2,116 bits | 0.177 mm2 | **0.115 mm2** at 60 % (68,753 um2 of cells) | `GATE=1 PARAMS="W 2116" FILES=.. flow/run_orfs.sh mesh_plane asap7 1000 60 synth` |
| Slowest path in it, register to register, no wires | 870 ps | **574 ps** | `flow/synth_sta.sh mesh_plane asap7 1000_W2116_cg` |
| Area of the second plane, 634 bits, same parts | 0.044 mm2 | **0.036 mm2** at 60 % (21,499 um2 of cells) | the same with `PARAMS="PLANE 1 W 634"` |
| Slowest path in it | 870 ps | **544 ps** | same |
| Valid bit against its own shares (section 6) after synthesis, before any gate is made larger | 0 or more | **-42 ps** on the way in, **-50 ps** on the way out in the second plane; -52 and -48 in the memory plane (C, its run is older than the shares); -13 and -9 in `gray_port`: work for the layout tool, section 8 | same |
| Way from queue and ring into the own clock | 1,200 ps | met | same |
| `gray_port`, one end of the near link: 1,800 wires, queue of 32 words: area, slowest path in it | no number of its own in the plan; 870 ps | **0.047 mm2** at 60 % (28,321 um2 of cells); **376 ps** from register to register, 450 ps from the reading pointer to the border of the port | the same with `gray_port` and `PARAMS="W 1800 HW 8 LGD 5"` |
| `beat_pack`, `beat_unpack` at 2,048 bits: area, slowest path in it | no number of their own; 870 ps | `beat_pack` **0.0044 mm2** at 60 % (2,633 um2 of cells). **Its timing and `beat_unpack` still have to run** (26 December, 15:00 UTC) | the same with `beat_pack`, `beat_unpack` |
| Bit that starts the ring | 200 ps | 88 ps with set-up | same |
| **One link**, words per cycle, worst of 20 phases, wires up to 1,400 ps each way, late bits (below) | 1.0 | **1.0000**; at 1,500 ps 0.923: there a start bit that is seen late costs a cycle more than 12 words cover | `python tb/soc/mesh/run.py link mode=rate delay=<ps>` |
| The same with a queue of 10, 11 and 13 words, wires of 500 / 900 / 1,500 ps, without late bits | 1.0 | 1.0 / 0.909 / 0.832; 1.0 / 1.0 / 0.916; 1.0 everywhere | `.. link mode=rate DEPTH=<n> delay=<ps>` |
| Cycles for one link, clock to clock: memory plane, second plane; without wires | 6 | **5.00, 5.01** | `python tb/soc/mesh/rates.py <file> hop` |
| the same with wires of 500 ps east-west and 300 ps north-south | 6 | **5.32, 5.35**; from socket to socket 3.3 more | same |
| How far the phase may move while words flow, worst of 50 start phases, with late bits (without: 1,769 and 1,765 ps) | 1,760 ps | **1,783 ps** one way, **1,765 ps** the other | `.. link mode=limit phases=50 step=8` |
| Words lost, doubled or changed: 5 x 200,000 cycles, phase moving, jitter 20 ps, duty cycle 30 ps, wires 300 ps apart | 0 | 0 | `.. link mode=flow cycles=200000 seeds=1-5` |
| Start: resets and clocks in any order, 900 starts | all | all | `.. link mode=reset runs=300 seeds=1-3` |
| **Mesh of 3 x 3 tiles**, every node on its own clock, phases moving by 1,760 ps, random words of all kinds in both planes, bridge that says no: 5 x 100,000 cycles | 0 faults | 1,463,103 words, 2,419,767 copies, **0 faults** | `.. mesh Y_MID=1 TURN_N=1 TURN_S=1 nx=3 ny=3 wests=2 cycles=100000 seeds=1-5` |
| **3 x 4 tiles with wires** of 500 and 300 ps: 5 x 100,000 cycles | 0 faults | 1,891,402 words, 3,710,016 copies, **0 faults** | `.. mesh Y_MID=3 TURN_N=3 TURN_S=3 nx=3 ny=4 wests=10 dx=500 dy=300 cycles=100000 seeds=1-5` |
| **3 x 5 tiles, special rows as on the die** (bridge in row 2, writes turn in rows 1 and 3), wires as before: 5 x 50,000 cycles | 0 faults | 1,154,710 words, 2,149,777 copies, **0 faults** | `.. mesh Y_MID=2 TURN_N=1 TURN_S=3 nx=3 ny=5 wests=14 dx=500 dy=300 cycles=50000 seeds=1-5` |
| **8 x 13 tiles, a whole die**, all kinds in both planes, wires as before: 5 x 3,000 cycles | 0 faults | 87,296 words, 502,038 copies, **0 faults** | `.. mesh nx=8 ny=13 wests=336 dx=500 dy=300 cycles=3000 seeds=1-5` |
| 3 x 5 tiles with the forbidden writes to the row of the bridge | has to stop | 2 of 3 runs stand still, the assertion `a_row` speaks in all 3 | `.. row6=1 asserts=0 seeds=1-3` |
| **Joined with the controller**: `pkt_if` at the socket of the `mesh_end` at (0,6), 2 x 5 `mesh_node` beside it, words of 576 bits, wires 500 and 300 ps. Registers of the nodes written and read back, counters by masks from everybody to everybody, records that wait for places, events: 3 x 1,000 operations of the processor | 0 faults | **0 faults**; 250,002 words by mask from the tiles on the way at the same time; 3 of 3 planted faults found (ready ignored, rows of a mask one too far, wrong counter). Program of 13:03; the bench was corrected afterwards (range of its clocks) and `run.sh` written: **neither they nor all 104 tiles have run yet** | `tb/soc/mesh_ctl/run.sh "1 2 3" ops=1000 nx=2 ny=5 dx=500 dy=300` |
| Planted faults: 12 in a link, 5 in a long link, 10 in the router, 3 in the whole mesh, 2 in the packer, 5 crossings without a rule | all found | **37 of 37** | `python tb/soc/mesh/mutate.py link`, `gray`, `router`, `mesh`, `pack`, `crossings` |
| **`gray_port`** with 0, 1 and 3 stations: 20 x 100,000 cycles | 0 faults, 1.0 words per cycle | 1,849,529 words, **0 faults**, 0.999 or more | `python tb/soc/mesh/run.py link KIND=1 REPS=<0, 1, 3> LGD=<4, 5> cycles=100000 seeds=1-5` |
| Packer and unpacker, 256 bits, groups of any length: 5 x 200,000 cycles; words per beat while words wait | 0 faults; 7/8 | 0 faults; 0.873 | `python tb/soc/mesh/run.py pack cycles=200000 seeds=1-5` |
| **Ring link**: packer, 1,792 wires with 16 registers of way, unpacker; a word in every cycle | 193 GB/s | **224.0 GB/s** | `tb/soc/mesh_ring/tb_ring.sv` (made for the study of the bus widths) |
| the same, 219.4 GB/s offered (whole rate of a flash link) evenly, at random, in pages of 4 KiB and groups of four | 219.4 GB/s | all arrives, 0 wrong words, 20 words at most wait before the link | same |
| Words that wait for each other in a circle: all 38,706 allowed words with one target, 837 links | 0 | 0 circles (247 links in one if writes may go to row 6) | `python tb/soc/mesh/check_ref.py` |
| Credits of a link: proof by induction, every state, queue of 12, one clock on both sides (so nothing about the crossing) | holds | 14 of 14 assertions | `python tb/soc/mesh/prove.py link CYCLES=0` |
| Router: proof by induction, any allowed word, any place of the die, any order of events, both planes, queues of 3 words: every output that the rule names gets one copy with the right masks, no other gets one, the queue moves on with the last copy | holds | 62 of 67 assertions; the other 5 (at most four others go before a word) only for 3 cycles after the reset and in 12 random runs. It does not say that a word leaves in the end | `python tb/soc/mesh/prove.py mem DEPTH=3`, `second DEPTH=3` |
| Bits that cross between two clocks without a synchroniser or a rule | 0 | 0; 5 of 5 planted ones found | `python tb/soc/mesh/crossings.py`, `.. mutate.py crossings` |
| **One memory port to a block of 4 x 4 tiles**, 2,048 bits, wires 500 and 300 ps | 200 GB/s | **256 GB/s** | `python tb/soc/mesh/rates.py <file> width2048` |
| **All 16 ports of a half at once**, 200 GB/s offered by each, to any of its 32 tiles | 200 GB/s | **200.0 GB/s**, the slowest port too | same |
| the same, everything that goes | | 203.9 GB/s a port as a mean, 149.2 the slowest | same |
| the same at 1,024 bits, at 512 bits | 200 GB/s | 102.0 and 74.6; 51.0 and 37.3 | `.. width1024`, `.. width512` |
| Mesh of 8 x 13 nodes at full load, with wires, against the same mesh on one clock: 32 memory ports, any tile of their half | 97 % | 99.2 % (25.8 words per cycle) | `.. rates.py <file> load` |
| the same, 64 tiles to any other tile | 97 % | 98.7 % | same |
| the same, all nodes, any set of columns and rows, mean of four seeds | 97 % | 98.6 % (single runs 95.9 to 101.6 %: few words with many copies) | `.. rates.py <file> groups` |

**Late bits at the synchronisers.** `+define+SOC_CDC_RANDOM` lets a bit that changes less than 100 ps before an edge be seen a cycle later, by chance. Until 26 December, 14:26 UTC it had no effect (one line of `soc_sync.sv`, simulation only, found by the checker and repaired): every phase was run, but always with "seen at once". That concerns **every run above with a link between two clocks**: `ss_port`, `gray_port`, the meshes from 3 x 3 to 8 x 13 and their rates, the join with the controller, and 20 of the 37 planted faults (link, long link, mesh). It does not concern the router, the packer and the ring link alone (one clock, no synchroniser), reference, circles, crossings, proofs, syntheses and timing. The largest movement is about the same with and without late bits (table above). On the far side an entry of the ring is written again after 6,000 ps and read after 4,200 ps at the latest (3 cycles, one more for a bit that just misses its edge, and the 200 ps that its way may take): 1,800 ps less a hold time for the 1,760 (C).

| Repeated with the repaired switch | Result |
|---|---|
| `ss_port`, 3 x 300 starts in any order; 100 more with the last file (forced start repaired) | 0 faults, all links come up |
| `ss_port`, 5 x 200,000 cycles, phase moving by 1,760 ps, 892,184 words; 200,000 more cycles with the last file, 179,464 words | 0 faults |
| Forced start, 3 x 100 phases, five sets of chances each (`.. link mode=forced runs=100 seeds=1-3`) | 0 of 300 differ, and all are the same as the free start; without `start` 23 of 300 differ by chance |
| **Does the switch work?** Planted: a binary pointer instead of the Gray pointer in `gray_port`, without the two assertions that watch the pointer (`.. link KIND=1 REPS=1 mode=flow cycles=20000 seeds=1-3`) | old line of `soc_sync.sv`: not found, 3 of 3 runs pass. Repaired line: **found**, 2 of 3 runs fail (1,995 and 1,996 of 2,000 words: the port sees a pointer that never was and pauses) |
| `gray_port` with one station, 5 x 100,000 cycles, 458,418 words; 2 x 200 starts | 0 faults, 0.999 words per cycle or more; 0 faults, all links come up |
| **The whole die, 8 x 13 tiles**, all kinds in both planes, wires 500 and 300 ps, 2 x 3,000 cycles, 41,907 words, 91,489 copies | 0 faults |
| Words per cycle and largest movement of the phase | in the table above: **the reach of the queue shrank from 1,500 to 1,400 ps of wire** |
| Credits, proof by induction with the last file | 14 of 14 assertions |
| Planted faults of the links, 12 in `ss_port`, 5 in `gray_port` (`python tb/soc/mesh/mutate.py link gray`) | 17 of 17 found |
| 3 x 4 tiles with wires of 500 and 300 ps, 2 x 50,000 cycles, 354,792 words, 734,106 copies | 0 faults |
| 3 x 5 tiles with the special rows of the die, wires as before, 2 x 50,000 cycles, 486,061 words, 917,069 copies | 0 faults |

**Not repeated yet** (26 December, 15:00 UTC): the mesh of 3 x 3 tiles, the 3 planted faults of the mesh, the rates of the mesh, the join with the controller, `gray_port` with 0 and 3 stations and with other clocks. What to expect for the rates: a start bit that is seen late makes a link one cycle longer at a few phases; the mean time of a word in the two runs of the whole die grew by 0.6 and 0.5 %.

**Widths of these runs.** The GB/s of the memory ports and the join run at the full 2,048 and 576 bits, the ring link at 2,048. All other runs carry short words, 64 bits of data (the packer 256): words per cycle and the control do not depend on the width, which only adds equal slices of 128 bits. Every run compares every word that arrives, bit by bit. The rates (cycles for one link, GB/s, share of one clock) are one seed each, only the sets of columns and rows have four. The queues, the ring and the control are those of the die.

One of the planted faults, credits before the other side is awake, does no harm between two ports that touch (they always wake up together) and shows only on a long link. One more change does no harm on a long link (400 starts): a single short pulse is enough as "I hear you", because ports and stations hold their clock back during their reset, so no pulse arrives cut. For `ss_port` that is an argument, not a run.

Area by width of the data, C from that run (equal slices of 128 bits: 4,130 um2 each, and 3,572 um2 that do not depend on the width), one plane and node at 60 %: 512 bits 0.033 mm2, 1,024 bits 0.061, 2,048 bits 0.116, 4,096 bits 0.226. The four ports are 88 % of it, mostly the queues of 12 words. **No synthesis of their own:** `mesh_node` (it is the two planes: 0.151 mm2 together, plan 0.221), `mesh_end` (one port of a plane and a reset: C 0.025 mm2 at 2,116 bits, about 0.008 at 634) and the station `link_rep`. The syntheses of the planes and the layout trial are from before the last line of `ss_port` (forced start: one more choice for a counter of 4 bits): its few gates are in no area here.

## 8. What the narrow trial does not show
- **Detailed routing: not done.** The first trial reached the end of the first pass with 1,775 rule violations left (`5_2_route`) and was stopped there for the second trial, whose first pass is waiting. The wires above are those of the global router; which of them a finished route moves is open. After the first pass: `flow/soc_link_sta.sh <folder>` (without `WIRES`) gives the same table on the routed wires.
- **The valid bit at full width** has to reach 204 clock gates (12 places, 16 slices of 128 bits and the header), in the trial 24. After synthesis, before any gate is made larger, it misses its shares: in the second plane (36 gates) by 42 ps on the way in and 50 ps on the way out (M), in the memory plane by 52 and 48 ps (C, its run is older than the shares). In the trial the layout tool closed the same gap by itself (29 ends too late, 8 cells made larger, one doubled, then 20 ps to spare). The clock of the gates gets a deeper tree at full width, which gives time back. Which of the two wins only a layout at full width shows; until then the 13th place (section 6) is the reserve.
- The select lines of the queues run over 16 slices of 128 bits in a plane, over one of 64 bits in the trial. The synthesis at full width has them, without wires.
- The clock that arrives drives about 110 registers and gates in the trial, about 25,000 registers behind their gates at 2,116 bits. Its tree is deeper; it stands behind the queue and moves with the words, but its spread between two slices eats from the 275 ps of the receiver.
- The router, the second plane and the unit are not in it. The wires lie on M4 and M6, not on M8 and M9, where they would be faster (section 5).
- One set of wire values, no derates, no noise between neighbouring wires, no drop of the supply.

## 9. Open
- **M8 and M9**: which reading of the kit's rules holds (section 5). The plan needs the reading of the LEF (a waiver of M8.S.8 and M9.S.8 for thin wires); the way without these layers is 93 % full.
- **The attention tile** has no seams for the repeaters yet.
- **Reset of one tile alone** is not supported: a neighbour that goes on would keep words and credits of the time before. All nodes of a die go into reset together and may leave it in any order.
- **A layout of the whole node** at full width; the tile's macro is the place for it.
- Phase that moves by more than 1,760 ps: `stat[7]` warns about 760 ps before a word is lost, but nothing in the circuit starts the link again.
