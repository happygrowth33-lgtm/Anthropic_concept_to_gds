# Expert engine at the network: adapter, ring link, store of the down results
One node of the second plane stands beside every flash stack. Behind it are the expert engine of the stack ([engine.md](engine.md)), the copies between flash and HBM ([dma.md](dma.md)) and the way of 16 channels to
their HBM ports. This page describes what joins them (`soc.md`, sections 5.5, 6.2, 7, 8 and 11).

Marks: **C** calculated, the formula stands beside it; **M** measured in simulation or synthesis, the command stands beside it; **A** assumed.

## 1. What there is
| File | Module | What it does |
|---|---|---|
| `rtl/soc/eng_adapter.sv` | `eng_adapter` | socket, counters, registers, ACT packets, events, the one order of everything that goes out |
| | `eng_act_half` | between the adapter and `expert_engine`, whose activation port takes four words of 72 bits a cycle: an ACT packet costs two cycles there |
| `rtl/soc/eng_adapter_rec.sv` | `eng_adapter_rec` | records of the controller: 4 layers, 4 copies, 1 set of constants; what may start, what is over |
| `rtl/soc/eng_adapter_cho.sv` | `eng_adapter_cho` | choices: from packets of eight to one a cycle |
| `rtl/soc/eng_adapter_sum.sv` | `eng_sum_tap`, `eng_adapter_sum` | sums: FP32 to BF16, chain through the channels, places at the memory ports, packets |
| `rtl/soc/eng_adapter_pkg.sv` | - | what the adapter keeps of a record |
| `rtl/soc/ring_link.sv` | `ring_link_e`, `ring_link_m`, `ring_link` | the two ends of a channel's way to HBM; both with the registers between them, for benches |
| `rtl/soc/chan_store.sv` | `chan_store` | results of the down matrices in HBM |
| `rtl/soc/chan_fence.sv` | `chan_fence` | a copy is over when HBM has its words |
| `rtl/soc/chan_end.sv` | `chan_end` | what stands between a strip and its ring link: `chan_port`, `chan_store`, `chan_mem`, `chan_fence` |
| `rtl/soc/eng_stack.sv` | `eng_stack` | the whole stack: adapter, dispatcher, activation store, strips, `chan_end` |

```
network <==> eng_adapter ==> activation store ==> npu_disp ==> strip 0 ==> strip 1 ==> ...
                  ^  sums, events                               |  ^ flash
                  +<==========================================  v  |
                                               chan_end (copies, down results) <==> ring_link <==> port R of hbm_ctrl
```

## 2. Ports
Names of the engine's ports as in `expert_engine`. All of the adapter runs with the clock of the strips; only the ring link meets a second one.
```
socket      so_valid, so_ready, so_d[633:0] out of the network;  si_valid, si_ready, si_d[633:0] into it;  d = {header 58, extra 64, data 512}
            so_ready falls only while eng_act_half is full; everything else has a place before it is sent. si_d stays as it is until it is taken
place       my_x, my_y, my_die, my_half, links_up[NCH]  (from anywhere, three registers each)
engine      cfg_*;  ly_*;  x_valid, x_ready, x_word[16:0], x_data[575:0];  c_*;  o_*;  layer_done;  eng_idle
            ev_valid[NCH][4], ev_d[NCH][4][26:0] = {lost, status 4, page 22}
copies      cp_valid[NCH], cp_ready[NCH], cp_d[75:0], dn_*, er_*   as at chan_port;  the tags 0xE0 to 0xEF belong to the adapter
ring_link   e_hw_*, e_hr_*, e_hd_* at the strip, m_* at HBM;  e_hw_done: a pulse for every write that HBM has taken
chan_store  pw_*, pr_*, pd_* of the strip;  cw_*, cr_*, cd_* a client of chan_mem;  base: first of 2^16 words;  ev_fill
```
Sizes: `NCH` 16, `PORT_LG` 4 (16 ports in a half), `COL_LG` 3 (8 ports in a row), `ROW_Y` the four rows of the ports, `LOW`, `HALF`, `VT`, `DIE` the fields of a token number. The demonstrator has `NCH` 2, `PORT_LG` 1,
`ROW_Y` {31, 31, 31, 0} (31 = there is no such row), `HALF` 0, `VT` 1, `DIE` 0.

## 3. Adapter
### Records
- A record goes in when its counter has come and it is not held. Up to four layers are in work: their pages are asked for while the layers before them still run, so the flash stream has no gap when the record is there early enough.
- A layer is over when three things have happened: all its choices are in the engine, the engine has said `layer_done`, all its sums are stored. Then its ADD goes out. Layers end in order.
- Constants have two sets. A layer that wants the other set waits until no layer is in work and no page of an earlier one is on its way (`eng_idle`), then `CFG_WAIT` cycles, because the constants pass a register in every strip.
- **A layer or a copy that comes before all links of the stack are up waits.** Its pages would be asked for on wires that nobody listens to, and the engine would stand still for ever. After `LINK_WAIT` x 1,024 cycles one event
  goes to the controller, once per record; when the links come up the record goes on.
- Four copies are under way at most, one command at a time goes out. A copy is over with the answer of the DMA, also when pages were lost: then an error bit is set, and the program repeats the step.

### Choices
- 64 packets wait in a RAM, four of every sender. The place goes back when all of a packet is in the engine. The sender is known from the token of choice 0, valid or not.
- The engine wants to know its last choice, but the mark of a sender may come in a packet without any. So one choice is held back until the next one or the last mark is there.
- A layer without a choice for anybody gets one token whose experts lie outside this stack. Then the engine ends it like every other.
- The tokens that have a choice on this stack are counted; so many sums will come. A token whose choices do not come as slot 0 to `ktop` in a row sets the error bit CUT.

### Sums
| Step | Rule | Rate |
|---|---|---|
| tap in every strip | FP32 to BF16, to the nearest, ties to even; exponent field 0 becomes zero, what lies beyond the largest number becomes the largest number. 32 numbers make a packet, four packets wait | 32 bytes a cycle at `o_*` |
| chain of 256 bits | one pulse per group of all channels runs away from the adapter, every station sends its two beats when it passes: so the beats of station c come 2 c cycles after those of station 0, without a hole and without a wait line | 32 GB/s (C: 2 beats of 32 bytes per channel and group) |
| places | 16 words of 256 bytes at every port of both dies, taken in turn; a word starts only when its place has been acknowledged | 31 GB/s with an ACK after 162 or 334 cycles (C, soc.md 5.5) |
| packets | four quarters of a word one after the other; a word that the token does not fill goes quarter by quarter with `single` | 64 bytes in 2 cycles |

Address in units of 64 bytes: `sbase + line(T) x sstep + stack x kstep + NCH x group + channel`. A sum waits until the choices of its layer are complete, because only then it is known how many belong to it.

### What goes out
One register, in this order: ACK, ADD, answers of registers, events, sums. The first four are rare; a sum of 64 bytes comes every second cycle at most, so they find a free cycle.

### Registers
| Offset | What |
|---|---|
| 0x000 | 64 counters of 16 bits |
| 0x100, 0x104 | kind and size; errors, written with 1 to clear: 0 KIND, 1 REC, 2 CHO, 3 EVENT, 4 CONST, 5 REFUSED, 6 COPY, 7 ACK, 8 REG, 9 BAD, 10 ORDER, 11 CUT |
| 0x108, 0x10C | hold the queues; where an ADD of 1 goes when an error is new |
| 0x110 to 0x12C | cycles with a layer in work, packets of sums, cycles without a place, cycles without the network, ACT packets, choices, those of this stack, layers |
| 0x200, 0x204 | links that count as up although their wire says no (a stack with fewer channels); time until an event, 0 never |
| 0x208, 0x20C | first word of the store of the down results; state |

### Rules for the program
- One register read at a time for each adapter: there is one place for the answer. A second read that comes before the first answer has left is lost and sets the error bit REG. Writes may come one after the other.
- `sbase`, `sstep` and `kstep` are multiples of four, so that four groups of a token fill a word of HBM. Other values are right too, but then every 64 bytes cost a packet and a place of their own.
- Records of different queues do not wait for each other. A layer that needs new constants waits for the counter that the record of the constants raises, and a copy that must come before a layer does the same.
- At most 4 layers, 4 copies and 1 set of constants may be on the way to an adapter or wait in it. A record without a place is lost and sets the error bit REC.
- `abase` and the two clip limits of a layer have to be 0; the engine has no wires for them (error bit CONST). An ACT packet carries its place in the activation store itself.
- The tags 0xE0 to 0xEF of the copies belong to the adapter. The program uses others for its own commands to the DMA.

## 4. Ring link
A word of 256 bytes goes in beats of 1,792 bits, 7 words in 8 beats: 224 GB/s at 1 GHz (C), 193 GB/s are needed. 1,852 wires each way: beat, address of the write, address of a read, number of the last write, two flags.
- **Order.** Port R of `hbm_ctrl` promises that a read returns every write taken before it. The link keeps this promise over the way: a read carries the number of the last write in front of it, and `ring_link_m` offers it
  to the controller only when that write has been taken there. Nothing waits for writes that came later, and they may pass the read.
- **Numbers** count modulo 128: at most 63 writes are open between the ends, and writes wait when 48 of them have passed the oldest read.
- **Data of a read cannot be stopped.** 64 words find a place at the HBM end. A read is given to the controller only while this buffer cannot overflow: the link takes seven words in eight cycles, so n words in a row fill n / 4
  places at most. This holds while the clock of the strips is not more than one seventh slower than that of HBM (both come from one source), and while a beat goes in every cycle: the way may take 26 cycles with
  64 words in each queue (C: (64 - 12) / 2); 21 stations take 10.5 cycles and the time of flight of their wires.
- `e_hw_done` tells the strip's end how many writes HBM has taken; `chan_fence` needs it.

## 5. Store of the down results
The reducer needs the result of every expert for a token at the same time, but the experts finish one after the other. So the groups of 64 bytes go to HBM and come back. HBM takes words of 256 bytes only.
- **Four groups of a row are one word.** They are collected in 64 lines of 256 bytes (two ways, index = row modulo 32, because the rows of a lot come one after the other). A complete word costs one place of HBM each way.
- **A word that has to leave early is filled up from HBM first.** Two rows with the same index, or a read of an incomplete word, close it; `ev_fill` counts these. Waiting for the missing groups would be simpler and can stand still for
  ever: they may stand behind the one that waits.
- **One queue for writes and reads.** A read may follow right behind the last write of its row while this write still waits for a line. With two queues the read would pass it and bring old numbers.
- **One read of HBM serves four of the strip.** The reducer asks group g of all terms of a token before group g + 1; a word stays in one of 64 read lines until its last group has been given out.
- It is a client of a second `chan_mem` behind `chan_port` and waits 16 cycles at most, not 256 as copies do. **This differs from soc.md 11.2**, which puts the store into `chan_mem` itself: the same order at the port, and `chan_mem` of the
  copies stays as it is.

Memories: 2 x 16 KiB per channel, as planned.

## 6. A copy is over when HBM has its words
The DMA answers when the port beside it has taken its last word, but behind this port lies a ring link of up to 21 registers. `chan_fence` holds the answer until every write that was taken before it has been stored. Commands of the program
and of the adapter come together in `chan_end`; the answer finds its way back by the tag.

## 7. Numbers
NUMBERS

## 8. Tests
TESTS

## 9. Open
OPEN
