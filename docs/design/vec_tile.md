# The vector tile, first version

A vector tile does everything between the matrices: residual and norm, positions, the choice of experts, new keys, the choice of the next token. It sits on the mesh like every other tile, takes records of the controller and moves its own data.
What it is told to do stands in [soc.md](soc.md), sections 5, 8 and 10; this page says how it is built, what a program sees and what has been measured.

| File | What it is |
|---|---|
| `rtl/soc/vec_tile.sv` | the tile with its memories: `NCL` clusters (3 in the chip, 1 in the small die) and the parts below |
| `rtl/soc/vec_ctl.sv` | records, 64 counters, registers, errors; everything the tile says about itself |
| `rtl/soc/vec_gate.sv` | places at the targets, order of the packets on both planes, ACKs |
| `rtl/soc/vec_cluster.sv` | one cluster: state of the running record, the map of the core, the two ports of the RAM |
| `rtl/soc/vec_core.sv` | the RISC-V core (Ibex, unmodified), its clock, start and program store |
| `rtl/soc/vec_mover.sv` | loads, stores, activations, choices |
| `rtl/soc/vec_normer.sv` | `norm_rope_q8` between two places of the RAM |
| `rtl/soc/vec_chooser.sv` | `router_top4` for one token at a time |
| `rtl/soc/vec_adder.sv` | residual + addends, 16 adders of the expert engine |
| `rtl/soc/vec_mem.sv` | all memories, outside of the modules that are synthesised |
| `rtl/soc/vec_pkg.sv`, `rtl/soc/vec.f` | sizes, codes, form of a word on its way; the files in the order in which they have to be read |
| `sw/vec/` | the six programs, C without libraries |

## 1. How it is built

```
  mesh, second plane --> vec_ctl --start--> cluster 0 .. 2:  core -- map --+-- mover
                                                                          +-- norm_rope_q8      RAM 128 KiB, 32 banks of 64 bits
  mesh, memory plane ---------- words of the answers ------>              +-- router_top4       one read and one write port of 256 bytes
                                                                          +-- sum unit
  mesh <------------- vec_gate <---- requests, stores, activations, choices, events
```

- **A record runs alone in its cluster.** `vec_move` and `vec_norm` go straight to the mover and to the norm unit, `vec_run` starts the core. A record has ended when its program has ended and everything that it has started is done and acknowledged; then its ADD goes out.
- **Records** wait in one queue of 16. The first one leaves it when both its conditions hold and its cluster is free; then the controller gets the ACK "taken". So a record that waits holds up those behind it, also those for other clusters.
- **Words of the mesh cannot wait**; they always come first at the write port of the RAM. At the read port the gains come first (`norm_rope_q8` cannot wait for them), then the core, its program, the numbers of the norm, router, sum unit, registers, mover.
- **The clock of the core** is every third edge of the clock (`CORE_DIV` = 3): Ibex reaches 392 MHz after synthesis ([ctl.md](ctl.md)), three cycles at 1.15 GHz are 383 MHz. Everything else runs with the clock of the tile.
- **The mover** cuts a move into pieces of up to 16 words inside one block of 4 KiB. A piece that is loaded is one request; a piece that goes out gets one of eight lanes. A block lies in one port and a port has four places for this tile, so the lanes send in turn, each to its own port.
- **The norm unit** cannot wait for a gain. So the last beat of a vector goes in only after the first two lines of its gains have been read; from then on the reader is always ahead.

## 2. Ports and rules on the mesh

The socket is that of every tile: `mi_*`, `si_*` with valid and ready, `mo_*`, `so_*` with valid only; what comes from the mesh is taken in the cycle in which it comes. `x`, `y`, `die` are constants. Reset: that of the node.

| Packet | Fields that are not fixed by soc.md |
|---|---|
| REQ | one field per packet, in the column of its port; `place` = {number of the request 11+6, cluster 9+2, word of the RAM 0+9}; the port answers with addr = place + i |
| HWR | place 64 + 4 (x - 1) + i (own die, i below 4 per port), {1, x - 1, i} with i below 48 (other die) |
| ACT | word and data as in soc.md; own die and other die are two packets |
| CHO | up to 8 choices, whole tokens; choice 0 names the sender by its token; at most four packets may lack an ACK in an engine row |
| REC | events; at most four without an ACK |
| ADD, ACK, REG | from `vec_ctl`, before all others |

Open requests: 12 per port until the first word of the answer, 64 per cluster. An ACK that nobody waits for is error 9.

## 3. Records

`vec_run`, `vec_norm`, `vec_move` as in soc.md section 8. What had to be fixed beyond the text:

| Field | Rule |
|---|---|
| `vec_move` load, store | addr, stride, ram, rstep are multiples of 4 units: whole words of 256 bytes. Lines may overlap in the RAM; the order of the words is free |
| `vec_move` activations | 128 bytes of the RAM per packet: 64 bytes of codes, 8 scales, the rest is not looked at; ram and rstep are even. addr and stride count words of the store of activations |
| `vec_move` choices | 64 bytes per packet, in order; addr bit 0 = set |
| `vec_move` conv | a line stays inside the code words of one block; two words arrive per code word |
| `vec_norm` | numbers in BF16 only (`bf16` = 1); with rotation at least 8 beats; FP4 only with an even number of beats, `dst4` even; at most 984 beats; `fset` 0 or 1; the gains do not leave their half of the RAM |
| `vec_norm` exp, bits 212 to 217 (new) | the numbers count times 2^exp, two's complement |

A record that breaks a rule sets its error bit and does nothing; its ACK and its ADD still go out, so nobody waits for ever.

## 4. What a program sees

| From | What |
|---|---|
| 0x0000_0000 | RAM of the cluster, 128 KiB. The image of the programs begins at byte 0x400 |
| 0x0010_0000 | command of a move, words of `vec_move`; the write of word 7 starts it |
| 0x0010_0040 | command of a norm, words of `vec_norm`; the write of word 8 starts it |
| 0x0010_0080 | event, 16 words; the write of word 15 sends it |
| 0x0010_00C0, C4, C8 | moves, norms, events that are not finished |
| 0x0010_00CC | END: the program is over |
| 0x0010_00D0 | SHAPE: x 0+4, y 4+5, die 9, cluster 10+2, LOW 12+2, HALF_LG 14, VT_LG 15+2, DIE_LG 17, REQ_LG 18+3, SET_LG 21+3, sum unit is there 24 |
| 0x0010_00D4 | cycles of the tile |
| 0x0010_00D8 | FAIL: the program is over and has failed, error 12 |
| 0x0010_0100 | the running record, 16 words |
| 0x0010_0140, 144 | router: {place of the biases 16+11, of the scores 0+11}; {place of the result 16+11, experts less one 0+11}, the second write starts it. Result: four words {slot 27+5, expert 16+11, gate 0+16} |
| 0x0010_0148 | router commands that are not finished |
| 0x0010_0150, 154, 158 | sum unit: {lines less one 16+9, place of r 0+11}; {step 16+11, place of addend 0 0+11}; mask of the addends that count, this write starts it |
| 0x0010_015C | sums that are not finished |
| 0x0010_0400, 0800 | request tables of both halves, 64 entries of 16 bytes |

- Registers take whole words of 32 bits only. Any other place, or a write to one that is only for reading, ends the program with error 4.
- Up to 4 moves, 4 norms, 2 router commands, 1 sum, 4 events may be open. A write that would start one more waits. Moves and norms are counted down in the order in which they were started.
- A program begins at `prog` with registers that nobody has set and an empty program store, and ends with the write to END, with an error, or after `TIME_RUN` cycles.
- An exception of the core ends the program with error 5. There are no interrupts.

## 5. Registers of the node

| Offset | Name | |
|---|---|---|
| 0x000 + 4 i | counters | 64 of 16 bits, counter 0 is always 0 |
| 0x100 | ID | 2, version 8+8, x 16+4, y 20+5, die 25, clusters 28+2 |
| 0x104 | ERRORS | write 1 clears. 0 op, 1 move, 2 norm, 3 router, 4 address of a program, 5 exception, 6 program over its time, 7 move over its time, 8 queue full, 9 packet that nobody waits for, 10 register, 11 `bad` in a header, 12 FAIL, 13 sum, 16 + cluster |
| 0x108 | HOLD | bit 0: no new record starts |
| 0x10C | ERR_ADD | counter 0+6, x 8+4, y 12+5: one ADD of 1 for every error bit that rises; counter 0: none |
| 0x110 to 0x120 | speed | cycles with a record, records, words that came, words stored, cycles in which a store waited |
| 0x124 + 4 u, 0x130 + 4 u | speed | cycles of the programs of cluster u, the longest one |
| 0x170, 0x174 | TIME_RUN, TIME_MOVE | cycles that a program or a move may take, 0: no limit. Reset 2^24, 2^20 |
| 0x200 + 8 i | frequencies | i = 0 to 63: two sets of 32, 36 bits each, write only |
| 0x400, 0x800 | request tables | |
| 0x4_0000 + 0x2_0000 u | RAM of cluster u | write with strobes, read |

A move over its time is given up: what still comes for it is thrown away, but its places stay taken until the answer or the ACK has come. So nothing is ever counted free that a port may still send.

## 6. Programs

`python3 sw/vec/build.py --out <folder>` builds `vec.bin`; it begins at byte 0x400 of the RAM. Entry points and parameter blocks: `tools/soc/rules.py` (`PROG`, `PAR`). A program works on groups of four tokens.

| Program | What it does |
|---|---|
| `embed` | line of the table for the number of a token |
| `forward` | r' = r + addends (FP32 in their order, BF16 at the end), norm to E4M3, on demand FP4 to the engines |
| `rope` | norm and rotation of the queries; the new key into the list of its request |
| `relay` | results of a matrix or of the attention become operands of the next one, with or without a norm |
| `choose` | the k best experts and their gates, into memory and to the engines. k = 4: the router unit alone; k above 4: a second run without the first four, gates in software with the same table |
| `sample` | largest logit, test of the drafted tokens, events with 13 tokens each |

Tokens without a request: zeros go out, nothing is read for them. Sizes that a program cannot do end with FAIL.
