# Memory port: node, near link, end at the HBM
The 16 memory ports of the compute die (`soc.md`, sections 5.3, 5.5 and 6, step 4) as RTL in `rtl/soc/`. Numbers say where they come from: **M** measured in a run (its log stands beside it), **C** calculated, **A** assumed.

## 1. What there is
| File | Module | What it does |
|---|---|---|
| `mem_pkg.sv` | - | widths, a request as the queue keeps it, who owns which write place, how answers count; `mem_fifo_ptr`, `mem_fifo`: queues with their words in a RAM or in registers |
| `mem_node.sv` | `mem_node` | the half at the network: requests, groups, read buffer, answers, write places, collectors, ACKs, registers |
| `mem_conv.sv` | `mem_conv` | 256 numbers of 4 bits times their scales, as E4M3 |
| `mem_link.sv` | `mem_link_n`, `mem_link_e` | both sides of the near link, with `beat_pack` and `beat_unpack` |
| | `mem_link_start`, `mem_link_count` | how the two sides find each other; how a number crosses from one clock to the other |
| `mem_end.sv` | `mem_end` | the half at the HBM: stands between `hbm_ctrl`, the node and the ring link of a flash channel |
| `mem_port.sv` | `mem_port` | all of it with `hbm_ctrl` and the RAMs; `NEAR` = 0: node and end in one tile with one clock, 1: near link and two clocks |
| | `mem_ram_2c` | behaviour of a RAM with a clock for each of its two ports |

RAMs lie outside `mem_node`, `mem_end` and `mem_link_e` (one write and one read port, data one cycle after `re`, they stay until the next `re`).

## 2. Ports
```
network      mi_*, mo_*, si_*, so_*   as the socket of mesh_node; mo and so are taken in every cycle; clk, rst_n = clock and rst_no of the mesh_node
node -> end  up_valid, up_ready, up_d[518:0]   a word in four beats, lowest quarter first: {7 bits of the address word, 512 bits}; address word 28 bits = {what 3, word 25}, lowest bits first; what 0 = write, 1 = settings
             kq_valid, kq_ready, kq_block[20:0], kq_tag[4:0], kq_mask[15:0]   words of a block that are wanted; the node has kept 4 KiB for the tag
end -> node  dn_valid, dn_tag, dn_word[3:0], dn_last, dn_d[2047:0]            only wanted words, rising; no ready
             up_ok                                                            pulse, one per word, in their order: hbm_ctrl has it
ring link    hw_*, hr_*, hd_*   port R of hbm_ctrl, in the clock of the end (`ring_link` keeps 64 words of room for hd and offers a read when the writes before it have been taken)
HBM          ph_*, stat         as hbm_ctrl
```
Parameters: `MD` 2,048 (256 for small benches: a quarter is then 64 bits, no conversion), `GI_W` 15 (group counters), `Y_MID`, `X_BR` (row of the vector tiles, column of the bridge), `REPS` (stations of the near link), `AGE` (32), `WHOLE`: 1 = `hbm_ctrl` reads whole blocks, `HBM_PIECES` = it takes the mask.

## 3. A request
1. **Queue** (512 fields). A REQ packet carries up to eight fields; the node takes the one of its column, one per cycle.
2. **Groups.** A field with `members` > 0 only counts: 32,768 counters of 7 bits in a RAM, read and written back in the next cycle; the count of a member that follows at once is passed on beside the RAM. The last member goes on and puts the counter back to 0. After a reset the node clears the counters, one per cycle (33 us); a group field whose counter is not cleared yet waits, everything else runs.
3. **Read place.** A field gets one of 32 places of 4 KiB and goes to the end with the mask of the words that it needs (for a conversion with its scales). **One field, one read:** fields for the same block are not joined. So an answer never comes from a read that is older than the field.
4. **Answer.** When the last wanted word has come, the block goes into the line of complete ones; its words leave one per cycle, fields in the order in which their blocks were complete. The addr counts as in `soc.md` 5.3; each number stays in its field, only VEC counts in all 17 bits (a vector tile keeps a number of its own above the word). Bits 58+10 of the header say {first word of the field, y 5, x 4 of the port} for BLK, OPR and VEC.
5. **Conversion.** A code word needs two reads of the buffer (its 32 or 16 bytes of scales, then the codes) and gives two answers: one word per cycle again. For each scale the seven possible products are made once, and 16 or 32 numbers choose among them.
6. **HRD** goes out in four packets of the second plane. A read answer holds up the blocks behind it for this time; it is rare.

A bad request (conversion with a scale word named or with more than 8 code words, a field that leaves its block, more than 64 members, conv 3) sets an error bit and is answered all the same with as many words as it names, so that the asker gets his places back; the numbers in it mean nothing.

## 4. A write
- Whole words (HWR) go into the place that they name, quarters (HWQ) into their collector word: 70 words with a mask of what is there. A complete word gets into a line; lines of whole and of collected words take turns. **At most 32 words are on the way** to HBM without having been reported: each has a place at the end, so nothing ever stands in the link.
- The end offers them to `hbm_ctrl` beside the ring link. When `hbm_ctrl` has taken a word, `up_ok` goes back and the node sends the ACK: to the owner of the place (table of 5.5), or to the x, y and die that the quarter named. `queue` in the ACK of a HWQ = {0, collector 6 (host), the port stands in the other die}.
- **A single quarter** (`single` = 1) changes 64 bytes, HBM writes 256. The node locks the address, waits until all words that it has sent before are stored, reads the word, puts the three old quarters beside the new one and sends the word. Other writes to this address wait, all others go on. One at a time: a round trip each.

## 5. Ring and network at `hw`
The ring goes first; words of the network take the free cycles. A word that has waited `age` cycles (register +0x21C, default parameter `AGE` = 32) gets one cycle for sure, in which the ring may give neither a write nor a read. Beside a ring that never pauses the network then gets one word in `age` + 2 cycles (C): 32: 7.5 GB/s, 4: 43, 2: 64.

## 6. Order: a read after the ADD of a write returns the write (R23)
1. The ACK of a word leaves after `up_ok` for this very word (proof `a_ack`), and `up_ok` comes after `hbm_ctrl` has taken it (proof `a_take`).
2. The sender gives its ADD after its ACKs, the asker sends its field after the ADD, and the node asks HBM after the field has come, a group after its last member. So `hbm_ctrl` takes the read later than the write, and port K returns every write taken before it (promise and tests of `hbm_ctrl`).
3. No answer comes from anything older: every field has its own read, a read place belongs to one field at a time (proof `a_tag`) and scales are not kept from one field to the next.
4. A single quarter does not lose a write: from its read until it goes back no other word of this node to this address is on the way (proof `a_lock`). Writes of the ring link are not looked at: nobody may send single quarters into the ring of a flash channel or into a page that a copy is writing.

## 7. Registers (byte offsets, REG packets)
| Offset | |
|---|---|
| +0x100 | kind and version: 0x4D454D01 |
| +0x104 | errors, stay until a 1 is written: 0 kind on the memory plane that is no HWR (or a place above 127), 1 kind on the second plane that is no REQ, HWQ, REG read or write, 2 HWR into a place that is in use, 3 HWQ: no such word, a word that waits for its ACK, or a quarter twice, 4 bad request, 5 more than 512 fields, 6 a word from the end for a place that is not open |
| +0x108 | hold: bit 0 requests, 1 writes |
| +0x10C | counter 0+6, x 8+4, y 12+5: an error bit that gets set sends an ADD of 1 there; 0 = off |
| +0x110 + 4 i | counters, 32 bits: 0 cycles, 1 fields, 2 blocks asked for, 3 words that the fields name, 4 words read from HBM, 5 words sent (memory plane), 6 HRD packets, 7 words written, 8 of these single quarters, 9 cycles a request waits for a read place, 10 cycles a word waits for the network, 11 cycles a write waits for a place at the end |
| +0x180, +0x1C0 + 4 i | counters of the routers: words sent, cycles blocked; i = port + 5 x plane |
| +0x200 to +0x214 | `hbm_cfg_t` of `hbm_ctrl`, lowest bit first, and `age` in the highest six bits. The write of +0x200 hands all six words to the end: write it last, and wait 40 cycles (or read it back) before the next change |
| +0x218, +0x21C | `k_share` alone (0+8), `age` alone (0+6, 0 = `AGE`): change only this field and hand the settings over |

## 8. Near link
22 to 24 mm, up to 30 stations of `link_rep` (`gray_port.sv`), a clock of its own on each side. To the end one word carries a beat of a write and a request side by side (563 bits); to the node 7 words of a block in 8 beats and "one more word is stored" (1,805 bits).

- **No credits, no queue.** Every word has its place at the other side before it leaves: 32 words and 32 requests at the end, 32 blocks at the node. So the clock that comes with the words writes the read buffer and the word store directly (RAMs with two clocks). Only how many are complete goes to the other clock, as a Gray pointer through three registers; the reader looks at a place two cycles after it was written, or later. The two clocks may have any ratio.
- **Start.** The clock of the other side arrives only when that side and all stations are out of reset. Then the own receiver works and says so on the wire `cr`. The node sends when it hears this and its own receiver works; the end only ever answers. Both sides of a link have to be reset together.
- **Room before the packer.** `hbm_ctrl` can give a word in every cycle and cannot be stopped, the link takes 7 in 8. 64 words of room stand before the packer, and a request goes on to `hbm_ctrl` only while 8 x (words that wait) + (words that are asked for and have not come) stays below 8 x 62: an eighth of what still comes can pile up on top of what waits (proof `a_df`). The first version had the room but not the rule: a stream of blocks that comes faster than the link for longer than the room lasts lost words (M: 3 of 3 runs of `run.py near EASY=1 mode=read` with the link of 26 December, 16:28, wrong; with the real controller when the clock of the end runs 25 % faster than that of the node).

## 9. What was tested, 2 January 2027
`tb/soc/mem/README.md` has the commands. All without a fault (M):

- near form with `hbm_ctrl` and the HBM4 model: 68 runs with one pseudo-channel (eight kinds of traffic, clock of the end 700 to 1,700 ps beside 1,000 ps, either side up to 300 cycles earlier out of reset), 14 runs at the full 2,048 bits. Far form: 31 runs with one pseudo-channel
- `hbm_ctrl` gives at most 0.77 words per cycle in these runs, so it never fills the room before the packer (1 of 64 places). Only the simple memory of `easy_hbm.sv` and `tb_link.sv`, which give a word in every cycle, reach 62
- proofs: order, read places and groups (node), order at `hw` (end), room before the packer (link), and the crossing between the two clocks, in which nothing is lost, doubled or looked at too early (`count`). Not proven, only simulated: what `beat_pack` and `beat_unpack` do with the bits, and the list of complete tags behind them
- not tested: reset of one side alone while the other runs (not allowed, section 8), a clock that stops, the controller that reads single words

## 10. Nothing protects a word
Between a tile, HBM and a tile no bit checks a word: no parity and no error correction in the mesh, the near link, the RAMs (`u_wp`, `u_cw`, `u_ws`, `u_df`, `u_rb`), the ring link or `hbm_ctrl`, and the HBM4 model has no wires for it. A flipped bit arrives as a good number. `BAD` in the header of the memory plane is not driven by the port. Only the flash side (error correction) and UCIe (CRC) check what they carry. If a check is wanted, this is where it has to sit:

1. **Made** where the word comes into the port: in `mem_node` as an HWR or a HWQ quarter is written into `u_wp` or `u_cw`, and at the sender of the ring link for its words. Per 512 bits, because quarters come alone and a beat of the link is 512 bits. Better still in the tile; then the headers of the mesh get wider.
2. **Carried** with the data, not made again on the way: beats of `up_d` (519 bits), `u_ws`, `hw_data`, HBM, `kd_data`, `u_df`, `beat_pack`, `u_rb`. Whoever makes it again behind a RAM hides the fault of that RAM. In HBM it needs a place: wires beside the data or words of their own; that is a question to `hbm_ctrl` and its PHY.
3. **Looked at** when a word leaves the read buffer (`rb_rdata`, before the register `c_d`), because `mem_conv` changes the bits behind it; the scales (`b_t`) as well. At the ring: where `hd_data` leaves the link.
4. **A single quarter** reads the old word, puts a quarter in and writes it back: the three old quarters have to be checked before they get a fresh check, or a bad word becomes a good one (`old`, `c_load` in `mem_node`).
5. The address word (28 bits in 4 x 7) and the tag and word number of an answer need the same: a flipped address writes a good word to a wrong place. The address can go into the check of the word.
6. An error found sets a new bit in +0x104 and marks the answer (`BAD` in the header), so that the asker gets its places back and the controller hears of it.
