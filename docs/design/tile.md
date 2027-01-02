# Attention tile in the network: control and output
How an `attn_tile` (`attn.md`) becomes a node of the compute die: it gets records from the controller, fetches operands, weights and entries of the KV cache from HBM, and stores its results (`soc.md`, sections 5 to 9 and step 3 of section 17). RTL in `rtl/soc/`. Every number says where it comes from: **M** measured in a run (the command stands beside it), **S** synthesis, **C** calculated.

## 1. What there is
| File | Module | What it does |
|---|---|---|
| `tile_pkg.sv` | - | types and functions that the two blocks share: port of a block, rounding, what tile_out must know of a record |
| `tile_ctl.sv` | `tile_ctl` | queue of 4 records, 64 counters, request table, share of the tile (section 7 of `soc.md`), requests, operands, block map, reader of the lists, ADD and ACK, registers |
| `tile_out.sv` | `tile_out` | rounding, words of 256 bytes in two pages per result port, places at the memory ports, end of a record |
| `tile_att.sv` | `tile_att` | the two, the real `attn_tile` and the RAMs: this is what stands behind the socket of a `mesh_node` |

First version: matrices, and attention over chosen blocks with one chain, 4 beats per key and one value of 192 (what both models use today). Every other form sets an error bit, asks for nothing and still sends its ADD, so that a table with a fault in it stops nowhere without a trace.

## 2. Ports and parameters
```
tile_att    clk, rst_n (rst_no of the node);  x, y, die  static
            mi_valid, mi_ready, mi_d   results (HWR);                 mo_valid, mo_d   blocks, lists, operands: one per cycle, taken in every cycle
            si_valid, si_ready, si_d   REQ, ADD, ACK, REG answers;    so_valid, so_d   ADD, ACK, REC, REG: one per cycle, taken in every cycle
            err  level: an error bit is set;  beat, x_busy  of attn_tile, only for counting
```
| Parameter | Compute die | Small die | |
|---|---|---|---|
| `DIE_LG`, `VT_LG`, `HALF_LG` | 1, 3, 1 | 0, 1, 0 | bits of a token number below its set: {die, vector tile, half, two low bits}; the tile has 2^(sum + 2) rows |
| `COL_LG`, `ROW_LG` | 3, 2 | 1, 1 | tiles in a row, rows of tiles in a half |
| `TILE_Y0`, `TILE_Y1` | 1, 8 | 1, - | first row of tiles in half 0 and 1 |
| `PORT_LG`, `NEAR0`, `FAR0`, `NEAR1`, `FAR1` | 4, 5, 0, 7, 12 | 1, 0, -, -, - | memory ports of a half and their rows |
| `CTL_Y`, `REQ_LG` | 6, 6 | 3, 3 | row of the controller; requests of a half |
| `NR`, `SLOT_LG`, `FIFO_LG` | 64 (16), 5, 7 | 8, 5, 7 | rows per result port, blocks in the buffer, operand words on their way |

`mi` and `si` come out of registers, valid never waits for ready, a word that is offered stands still until it is taken.

## 3. A record on its way
1. **Queue and counter.** Four records. The next one waits until its counter has reached its value (difference of 16 bits, signed); counter 0 is always 0.
2. **Share.** One multiplier of 21 x 16 bits and one divider by subtraction work out which set of tokens or which token this tile has, and where its operands, weights, list and results stand: 14 cycles for a matrix, 20 to 50 for an attention. An idle tile sends its ADD at once.
3. **Loading.** It starts when the operand bank is free (or holds the right numbers already, `keep`), while the job on the other bank runs. The rows are asked for in a mixed order, the same in all tiles: neighbours in time go to different ports.
4. **Job.** Given to `attn_tile` when the last operand word has gone in. From then on `attn_tile` asks for blocks, up to 32 ahead.
5. **Results.** Rounded, gathered to words of 256 bytes, stored. The record ends when every word has its ACK; then the ADD leaves, and the ACK to the controller follows when all records before it have ended, too.

## 4. Requests
- A packet holds up to 8 fields, one per port of a row of ports, all with the same record, kind and askers. Six packets are built at a time (operands: four rows of ports; blocks and lists: the two rows of the own half). A packet leaves when it is full, when a field comes that does not fit in, at the end of its record, or when it has waited `WAIT_X` = 16 cycles (entries of a list: `WAIT_E` = 512; there are 32 blocks in the buffer, so nobody waits for them).
- **Place before request.** Operand words have a place in the FIFO of 128, blocks one in the buffer of `attn_tile`, lists a buffer of their own (two of eight words). At a port at most 6 fields are open, 5 for records behind the oldest one. The answer names its port and carries a mark at the first word of its field (`place` of the header, bit 9), so the tile knows at once which place is free again.
- **Group reads.** The number of a group and the address of its answers depend only on the record and the row, never on the tile. An answer to a group names the block by {two bits of the record's tag, block number mod 32}; the block map translates this into the place in the buffer. Words that this tile did not ask for (it is idle in that record) find no entry and are dropped.
- **No circle of waiting**: all tiles ask in the same order, the oldest record has one place more than the others at every port, records are given back in order, and nothing is asked for before its place is certain.

## 5. Results
- Sums (52 bits, units of 2^-18) and attention results (BF16) are multiplied by 2^rexp and rounded to the nearest even number, BF16 or E4M3; what is too large becomes the largest number, zero is always +0.
- Sums come output by output, and inside an output row by row. So the words of all rows of a port fill side by side: a page is one word of every row. While one page leaves, the other one fills.
- **Any word of a page may go first.** A walk looks at eight waiting words at a time, works out address and port in four cycles, and sends the word if the place at this port is free; else the word goes back and waits for the next round. One place per tile at every port of the own die, four for words to the other die.

## 6. Registers (byte offsets, words of 32 bits)
| Offset | |
|---|---|
| 0x000 to 0x0FC | counters 0 to 63 (16 bits; counter 0 cannot be written) |
| 0x100 | 0x5449_0001: kind and version, read only |
| 0x104 | error bits, a one clears: 0 form of a record, 1 record without a place, 2 packet of a wrong kind on the second plane, 3 on the memory plane, 4 access to a register that is no read and no write of a whole word, 5 ACK for a place that was free, 6 a second read before the first was answered |
| 0x108 | bit 0: start no new record |
| 0x10C | on an error ADD 1 to {counter 0+6, x 8+4, y 12+5}; counter 0: off |
| 0x110 to 0x12C | speed counters: beats; cycles with a record in the queue but no beat; cycles in which a record waits for its counter; request packets; fields; words of results; cycles in which a word found no place; records ended |
| 0x400 (half 0), 0x800 (half 1) + 16 rho | request table, 88 bits per request; only that of the own half is kept; write only |

