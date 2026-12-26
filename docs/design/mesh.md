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

All widths are parameters (`MD`, `SD`: bits of a word without its header; 512, 1,024, 2,048 and 4,096 run through the same code), as are the queues (`DEPTH`, `OQ`), the ring (`RING`) and the three special rows (`Y_MID`, `TURN_N`, `TURN_S`: 6, 5, 7 on the die, 3, 3, 3 in the demonstrator).

## 2. Ports
Order of the ports: 0 own, 1 north, 2 south, 3 west, 4 east; links: 0 north, 1 south, 2 west, 3 east. A word is `{header, extra, data}`, header on top: 68 bits in the memory plane, 58 in the second plane.
```
mesh_node   clk, rst_ni (from anywhere), rst_no (released in step with clk, for the unit)
            x_i, y_i, die_i from the west and the north;  x_o = x + 1 to the east, y_o = y + 1 to the south;  x, y, die for the unit
            mi_valid, mi_ready, mi_d  a word into the memory plane;  mo_valid, mo_d  a word out of it, cannot be stopped;  si_*, so_*  second plane
            m_lo_{clk,v,cr,d}[4], m_li_*[4], s_lo_*, s_li_*   links;  a side without a neighbour: li_clk = 0, li_* = 0
            start[8], stat[8]   start value and state of the links (0 to 3 memory plane);  cnt_sent, cnt_blocked [plane][port], 32 bits each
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
- **Credits**: one per place of the queue. The loop takes 8 cycles and what the two crossings add: 8 to 10 without wires, 9 to 11 with 0.5 ns of wire each way, up to 12 with 1.0 to 1.2 ns (C). So the queue has **12 words, not the 10 of the plan**.
- **`gray_port`**: words and credits are counted by Gray pointers through three registers, so the two clocks may differ. 2^LGD words; full rate needs about 12 and 2 for every cycle of way (one way). `link_rep` costs half a cycle: it takes the data in the middle and sends the clock on inverted.

## 4. The router
Rule of the ways: `soc.md`, section 5.4, reference `studies/soc_arch/route.py`. Cycle 1: a word arrives and its way is found. Cycle 2: every output that has to get a copy picks one input, round robin, and the word goes through the switch into the register that drives the wires. The copies leave one after another, each when its output is free; a full output never holds up the copies for the others. Paths that the rule never uses do not exist (`PAIR`). Every output counts words sent and cycles blocked.
- **A write (HWR) must not go to row `Y_MID`.** No memory port stands there; if one did, 247 of the 837 links could wait for each other in a circle (found by the checker with his own model of the rule; assertion `a_row`).
- Without wires a hop takes 4.5 to 5.5 cycles, 5 on average (plan: 6): half a cycle of link, 3 to 4 in the ring, during the last of which the way is found, one through the switch. The wires come on top (section 6).
