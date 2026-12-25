> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Network, processors and general units of the NPU compute die: design brief, 2026-12-25
S = $S, W = $S/work_soc_arch, R = rtl, E = $S/engine_repo/rtl (expert engine with its own `weight_stage`, `m4_slice`, `vec`; in the repository under `wip/expert_engine/rtl`). Studies behind it: `notes_soc_models.md`, `notes_soc_noc.md`, `notes_soc_cpu.md` in this folder. Rules for every block: `common.md`.
Labels: (M) measured, (P) published, (C) calculated by the named script of $W or by the formula given, (A) assumed, (O) words of the owner, (S) specification. Widths, depths, addresses and codes without a label are decisions.
"8K | 114K | 294K" = tokens of context. Speeds of models: package model with this design in it (C, `design.py`, `table3.json`), at most 128 requests, best number per model, HBM pieces of 512 bytes (step 16 of section 17). Cross-check at 294K: the main model of the repository, which counts no network, gives 4,014 (M4) and 17,125 (V4.1-Flash) tokens/s (C, `english2.md`); this one gives 4,109 and 16,199.
Bit positions: never type them. `$W/records.py` checks widths and overlaps and writes `$W/out/soc_rec_pkg.sv` (SystemVerilog) and `$W/out/soc_rec.h` (C). Use these files.
## 1. Answer
- The owner asked: is this made for exactly one model? Should it not be more flexible, for other models and for exploring future architectures? (O) Today it is made for one. Of 35 open models only MiniMax M4 runs as it is; 19 could run their routed experts only, 3 need wider fields, 12 do not run (C from `$S/work_soc_models/fit.json`).
- With this brief all 35 and three invented future models run on the same circuits with the same firmware. A model is a file. A new idea is first a new file for the package model, then the same file for the RTL.
- The flash is busy 90 % of the time or more for 6 | 4 | 5 models and 50 % or more for 28 | 19 | 15, of 34 | 34 | 22 models with experts (C). M4 stays at 0.96. The rest is held back by HBM and FP8 arithmetic, not by the network (section 19).
- The expert weights keep their own way. Nothing of the network lies between flash and FP4 tiles: 192 GB/s per channel as today.
- **One rule carries the design: load from memory, compute, store to memory, then count.** Attention tiles, vector tiles and expert engines never talk to each other directly. They meet in the memory behind 32 ports per die (HBM, or a small scratch RAM at the port).
  So every tile has the same socket: two networks, a queue of records, 64 counters. A new kind of tile needs that socket and the same outline, nothing else.
- New per die: a mesh with two planes over 96 attention tiles and 8 vector tiles, one small RISC-V controller, more general attention tiles, a wider expert engine, a bridge to the other die, and a tool that turns a model file into tables. Cost: 74 mm2 per die = 8.6 %; with six more attention tiles (90 to 96) 82 mm2 = 9.5 % (C, `geo4.py`).
### Left out, because no number asks for it (C, change of tokens/s at 8K | 32K | 114K | 294K, mean over the models)
- More than one controller per die, a control network, a DMA engine, a shared RAM: one record goes to all 96 tiles at once, 40 to 300 records per layer (by hand), so one controller is 18 to 45 % busy. The second plane carries control.
- Direct links from tile to tile: going through memory costs 1.6, 1.3, 0.9, 0.6 % with 16 MiB of scratch RAM per die, 3.2, 2.6, 1.6, 1.0 % without (`scratch.py`).
- A second memory plane: the busiest line of the one we have is at 0.59 (`loads4.py`). But half the width costs 12.5, 17.8, 17.8, 12.8 %, so it keeps its 2,048 bits.
- The fixed weights once per die instead of once per package: -1 to -6 %, they take HBM space from the requests. Own units for the index: only +0.3 to +0.6 %. Twice as many FP8 tiles: +5.6, +8.7, +10.8, +9.6 % for 123 mm2 more per die.
## 2. Requirements
| # | Requirement | Number that a test can check | Source |
|---|---|---|---|
| R1 | expert weights arrive as today | `expert_engine` bench with network, 4 channels, 32 rows: at least the useful GB/s per channel of the same bench without it: M4 191.5, V4.1-Flash 191.4 / 192.2 / 190.9 (16 / 8 / 48 experts) | O, S; M `$S/work_engine/engine_speed.json` |
| R2 | ring in HBM | 193.3 GB/s up and 192 GB/s down on every ring link at once; a read asked for after a write returns that write | C; contract of `weight_stage` |
| R3 | one circuit, one firmware | the same RTL parameters and the same firmware binary run every model file inside R4 to R6 | O |
| R4 | experts | 2,048 tokens per layer, 32 choices, 2,048 experts per layer (512 per stack), 8,192 inputs, two expert forms in one model, 4- and 8-bit activations | C, 35 + 3 models |
| R5 | attention | keys of 64 to 1,088 and values of 64 to 1,024 numbers, 1 to 16 key/value heads; all, newest, or chosen entries in units of 1 to 128; two sources in one softmax | C, `forms.py` |
| R6 | index | 4 to 64 heads, 128 or 256 numbers, a key per 1, 2, 4 or 16 tokens, 16 to 2,048 units chosen, sum or maximum over the heads | C, `forms.py` |
| R7 | requests of different length in one step | length per request in a table of 64 entries per half die, no table change | C |
| R8 | use of the flash | M4 at least 0.95 at all lengths, V4.1-Flash at least 0.87 at 114K, in the package model fed with rates from the RTL benches | C |
| R9 | memory plane | 64 bytes per cycle into all 48 tiles of a half at once (3.07 TB/s), tiles at least 95 % busy | C, `notes_soc_noc.md` |
| R10 | time for a block | 99 % of the 4 KiB blocks back within 600 cycles (attention) and 400 (matrices) | M `attn_performance.json`: longer times cost tile time |
| R11 | scratch RAM | 256 bytes read and 256 written per cycle and port, both at once | C |
| R12, R13 | way to the other die; second plane | at least 230 GB/s of 256-byte words and 180 GB/s of 64-byte packets each way; one packet of 64 bytes per cycle and line, 128 activations per cycle into each engine | C (236 and 188; busiest line 0.53) |
| R14, R15 | expert engine and attention tile never wait for control | layer record 8.5 us ahead, tile record 600 cycles ahead: no idle cycle between layers or jobs; a late record only waits | C, `notes_soc_cpu.md`; M, as R10 |
| R16 | controller | at most 150 cycles of 2 ns per record sent, at most 50 % busy | C |
| R17 | link between tiles | no error while the phase moves by 1,445 ps (needed) up to 1,760 ps (allowed); the bench must fail above | C, `clock.py` |
| R18 | speed | every hardened block at least 1.15 GHz after synthesis (typical corner, no wires); controller 500 MHz | `common.md` |
| R19 | lost flash page | logged with stack, channel, lane and page; the step is repeated; final results as without the fault | S, UBER 1e-16 (P) |
| R20 | size | at most 85 mm2 new per die = 10 %, at most 50 % of the tracks of M6 and M7 over a tile, die not higher than 33 mm | C (74 to 82, 37 and 39 %, 32.5) |
| R21, R22 | flash care in the background; host | 0.8 to 3.4 GB/s per stack of copies while R1 holds within 1 %; host commands of 64 bytes, logits never leave the chip | A, `notes_soc_cpu.md`; C: logits would be 3 to 8 GB/s |
| R23 | order, repeatability | a read asked for after the `ADD` of a write sees this write; same bits for other delays, clock phases and stalls | needed by the rule of section 1, and for tests |
## 3. Which flow goes where
| Flow | Size (C, `loads4.py`; 1.0 = 256 or 64 bytes per cycle) | Way |
|---|---|---|
| expert weights, flash to FP4 tiles | 192 GB/s per channel | fixed, inside the channel, exists |
| ring, flash to HBM and back; near HBM stack to the array | 193 GB/s up, 192 down per channel; 256 GB/s down, 28 up per port | fixed: 32 ring links per die, channel c of a stack to port c of the same half; 16 near links of 20 mm |
| fixed weights, keys and values, index keys, operands, queries to the attention tiles | at most 3.07 TB/s per half; a port at most 0.63 busy on average | memory plane, copies in the routers |
| results of all tiles to memory; memory to vector tiles | at most 19 GB/s per port, busiest line 0.59; at most 0.22 per tile | memory plane |
| activations to the engines; sums of the engines to memory; requests, choices, acknowledgements, counters, records, registers, host | at most 0.41; at most 0.53; small | second plane; one packet of activations serves both engines of a die |
| anything to the other die | 236 GB/s of memory words, 188 GB/s of small packets | bridge, two UCIe modules |
## 4. Shape and coordinates
Every node has x (0 to 9, west to east) and y (0 to 16, north to south). Both dies are the same; die 1 lies turned by 180 degrees and uses its own coordinates.
```
 y       x = 0                      x = 1 .. 8                               x = 9
 0                                  far ports P8 .. P15 of half 0
 1..6    (0,4) engine adapter 0     attention tiles of half 0
 7                                  near ports P0 .. P7 of half 0
 8       (0,8) controller, host     vector tiles                             (9,8) bridge; on the memory plane it ends rows 7, 8 and 9
 9                                  near ports P0 .. P7 of half 1
 10..15  (0,12) engine adapter 1    attention tiles of half 1
 16                                 far ports P8 .. P15 of half 1
```
- Half h (0 north, 1 south) has one flash stack and two HBM stacks: near (above the FP4 block) and far (above the array). Port p of a half: column p[2:0] + 1, p[3] = far. All tiles of a half read any of its 16 ports.
- A node learns x and y from its neighbour through static wires (x + 1 from west to east, y + 1 from north to south), the die number from a strap. So all tiles of a kind are the same macro.
- Bandwidth of a half: 16 ports x 200 GB/s = 3.2 TB/s from HBM (C from M), 4.1 TB/s from scratch RAM. **Nobody reads the memory of the other die** (only HRD, 64 bytes): who makes data writes them where they are needed, if need be into both dies.
## 5. The two planes
### 5.1 Links
- Memory plane: 2,048 bits of data + 68 of header. Second plane: 576 + 58. One way also has a valid, a credit (for the other way) and a clock wire: 2,119 and 637 wires. A tile side has 5,512 pins.
- **Between touching tiles (`ss_link`)**: the sender registers every wire and sends its own clock inverted. The receiver writes the word with this clock straight into its input queue of 10 words. Only the valid bit (and the credit)
  goes through a ring of 5 entries into the receiver's clock. Reading starts once, two registers after the first write was seen. After that nothing is synchronised again. The start value can be read and forced over the service chain.
- **Long links and nodes at x = 0 and 9 (`gray_link`)**: a register every 0.8 mm, clock sent along, FIFO of 16 words with Gray pointers through 3 registers at the end.
- Credits: a sender starts with none. The receiver sends its 10 (16) credits after its own reset. So tiles may leave reset in any order. Rate: one word per cycle and link, 5 cycles per hop (C). Every word is a packet of its own. Longer packets are not allowed: copies of them can block each other for ever (C, `noc.py check`).
### 5.2 Header (bits: lowest + width)
| Field | Bits | Meaning |
|---|---|---|
| xm, ym | 0+10, 10+17 | mask of the columns and rows that get a copy. Targets = all pairs. One target = one bit in each |
| far; bad | 27+1; 28+1 | 1: first to the bridge; xm, ym then name nodes of the other die. The bridge clears it; bad: reserved, 0 |
| addr | 29+25 | meaning by kind |
| kind | 54+4 | memory plane: 0 BLK, 1 OPR, 2 HWR, 3 VEC. Second plane: 0 REQ, 1 ADD, 2 ACK, 3 REC, 4 REG, 5 HWQ, 6 HRD, 7 ACT, 8 CHO |
| place | 58+10 | memory plane only, for HWR: write place (5.5) |
### 5.3 Kinds
| Kind | Carries | addr | Data; second plane: 512 bits + 64 "extra" |
|---|---|---|---|
| BLK | part of a 4 KiB block for the block buffers of a tile | word 0+4, seq 4+5, chm 9+4 (chain buffers that store it), lst 13+1 (for the list reader), g 14+1. g = 0: seq = place in the buffer; g = 1: seq = number of the block in a group (6.4) | 256 bytes |
| OPR | operands for rows of a tile | word 0+7 (64 bytes), row code 7+7, bank 14+1, lay 15+2: 0 = four rows x 64 bytes, 1 = two x 128, 2 = one x 256 | 256 bytes, lowest row first |
| HWR | write of a whole word to a port | word of the port 0+25 | 256 bytes |
| VEC | word for the RAM of a vector cluster | word 0+9, unit 9+2 | 256 bytes |
| REQ | request to up to eight ports of one row | - | field i of 64 bits for column i + 1: word 0+25, words less one 25+4 (all inside one block), place 29+17 (addr of the first answer), gidx 46+14, valid 63. Extra: rxm 0+10, rym 10+17 (who gets the answer), rkind 27+2 (0 BLK, 1 OPR, 2 VEC, 3 HRD), conv 29+2, members 31+7 (0 = no group), rfar 38+1 (asker on the other die, HRD only) |
| ADD | adds to a counter in every target | value 0+8, counter 8+6 | - |
| ACK | gives a place back | place 0+8, what 8+2 (0 stored here, 1 stored in the other die, 2 record or choice taken), y 10+5, x 15+4 of the sender, queue 19+3 | - |
| REC | a record of section 8, or an event for the controller | queue 0+3 | 64 bytes |
| REG | register access | offset 0+18 (32-bit word), op 18+2 (0 read, 1 write, 2 answer), tag 20+5 | data 0+32. Extra: x 0+4, y 4+5, far 9+1 of the asker, byte strobes 10+4 |
| HWQ | write of 64 bytes to a port | word of the port 0+25 | 64 bytes. Extra: quarter 0+2, collector 2+3, single 5+1, x 6+4, y 10+5, far 15+1 of the sender |
| HRD | read answer, four packets per word | quarter 0+2, word 2+4, tag 6+8 | 64 bytes |
| ACT | 128 activations | word 0+17 of the activation store | all 576 bits: 8 words of 72 (16 codes of 4 bits, then an 8-bit scale) |
| CHO | up to 8 choices | set 0+1 | per choice 64 bits: gate BF16 0+16, expert on the stack 16+11, slot 27+5, token 32+11, noweight 43, last 44, valid 45 |

The answers to one field count up: BLK, VEC word + 1; OPR lay 0 row code + 4, lay 1 row code + 2, lay 2 word + 4; HRD quarter, then word.
### 5.4 Router (`mesh_router`)
Five ports: north, south, west, east, own. An edge node (x = 0) hangs on the west port of column 1, which counts as an own port there. Rule for a word at (X, Y), R(y) = 7 if y < 8, else 9:
```
far = 1 :        second plane: along the column to row 8, then east.  Memory plane: to row R(Y) (in row 8: stay), then east.  Masks stay as they are.
HWR, one target (tx, ty) :  X = tx: along the column to ty.   X /= tx: along the column to row R(ty), then along this row to tx, then to ty.
all others, from own, north or south port :
    copy north if ym has rows above (not back to where it came from), copy south if below; in the copy ym = only these rows
    if Y is in ym: own copy if X is in xm; copies west and east if xm has columns there; in the copy xm = only these columns, ym = only Y
all others, from west or east port :
    own copy if X is in xm and Y in ym;  on in the same direction if xm has columns there, in the copy xm = only these
    in row 8 with other rows in ym (the word came from the bridge): columns beyond X go on with the whole ym;  for column X (column 1 takes x = 0 with it): copy north and south for the rows of ym there,
        own copy (and west to x = 0) if 8 is in ym;  in these copies xm = only this column
```
- Checked in two dies with 124,060 packets of all kinds: every target gets exactly one copy, nobody else gets one, and no links wait for each other in a circle, also across the bridge (C, `route.py`; use it as reference for the RTL).
- Copies of a word leave one after another, each when its output is free. Round robin per output. Input queue 10 words, output queue 4. Every output counts words sent and cycles blocked (32 bits each): they correct the package model later.
- Memory plane: rows 0 and 16 have no links to west and east; rows 7, 8 and 9 end in the bridge. Second plane: all rows have them. Two words of one plane from the same sender to the same target keep their order. Nothing else is promised.
### 5.5 Places: nothing is sent before its place at the target is certain
Own ports of routers (to the node) have no ready signal. A node that cannot take a word is an error: assertion.
| Packet | Place | Who counts, how the place comes back |
|---|---|---|
| BLK, OPR, VEC, HRD | block buffer 32 x 4 KiB, operand FIFO 128 words, vector FIFO 64 words, buffer of the asker | they are only sent when asked for; the asker reserves first |
| REQ | request queue of a port, 512 fields: 4 for every attention tile of the die, 12 for every vector tile, 32 for all others | asker: a field is open until the first word of its answer; ask only with a free place |
| HWR in the own die | 160 places of 256 bytes at every port: 0 to 95 one per attention tile (48 h + 8 (row in the half) + x - 1), 96 to 127 four per vector tile (96 + 4 (x - 1) + i), 128 to 159 the bridge | sender keeps a busy bit per port and place; ACK what = 0 when the word is stored |
| HWR with far = 1 | 768 places in the sending bridge. place = {0, tile number 7, i 2} or {1, x - 1 (3), i 6}: 4 per attention tile, 48 per vector tile | ACK what = 1, place = i, comes from the other die when the word is stored there |
| HWQ | collectors at every port: 7 x 2 words of 256 bytes. 0 to 3 engine adapter {die, half}, 4 and 5 controller {die}, 6 host | ACK what = 0 per word: after its four quarters, or after one if single = 1 |
| REC | queues: attention tile 4, vector tile 16, engine adapter 4 layers (queue 0), 4 copies (1), 1 constants (2); controller 64 events (4 per engine adapter and vector tile of the own die, 8 for the other die) | controller: table with the free places of every node, waits until all targets of the mask have one; ACK what = 2 |
| CHO; ACT | FIFO of 64 packets in the engine adapter, 4 per vector tile of the package; activation store | CHO: ACK what = 2, queue = 3. ACT: a counter says when the layer before is done; the checker of the table tool proves it |
| ADD, ACK, REG writes; all second-plane packets with far = 1 | none; FIFO of 64 packets on each side of the bridge | always taken, at most one register read open per node; the bridge may hold packets up, the circle check covers this |
## 6. Memory
### 6.1 Addresses
- Records name memory in units of 64 bytes inside a half of a die: a, 31 bits. Block number b = a[30:6] (4 KiB), 256-byte word a[5:2], quarter a[1:0].
- Port of a block: with n0 .. n6 the groups of 4 bits of b, lowest first: port = n0 + x n1 + x^2 n2 + .. + x^6 n6 in GF(16), x^4 = x + 1, "+" = XOR. In code: `p = 0; for i = 6 .. 0: p = {p[2:0], 0} ^ (p[3] ? 3 : 0) ^ n_i`. Place in the port: b >> 4, 21 bits.
  This is one to one, and steps of a power of two spread over all ports (C, `addr.py`, `hash.py`). A few other steps do not (288 blocks: 18 of 64 lines on one port); the table tool counts and avoids them.
- A port has 4.5 GB = 1,179,648 places (M, `hbm_ctrl`). The ring, resident experts and down results of a channel use the low places of their port directly, without the formula. The formula is used above a border that is the same on all ports.
- **Scratch RAM**: the last 128 places of every port (place[20:7] all ones) are not HBM but a RAM of 512 KiB in the port: units 0x7FFE_0000 and up of a half, 16 MiB per die. For the programs it is just fast memory.
### 6.2 Port = node + end
`mem_node` sits at the array (row 0, 7, 9 or 16): both routers, scratch RAM, write places, request queue, read buffer, converter, collectors. `mem_end` sits at the HBM PHY: `hbm_ctrl`, end of the ring link. Far: node and end in one tile. Near: 20 mm apart.
| Interface between node and end (near link, `gray_link`) | Bits | Rate and rule |
|---|---|---|
| to the end, writes | 256 + 8, a 256-byte word in 9 beats, first beat = address 25 | 28 GB/s; needed at most 19 (C); 4 words may be under way; answer "stored" as soon as `hw` took the word |
| to the end, block requests | block 21, tag 5, valid | one per cycle, 32 open, own credits; may overtake writes that are not acknowledged yet |
| to the node, words | 2,048 + tag 5 + last 1 + valid | `kd` as it is; cannot be stopped, so the node reserves a block of its read buffer (32 x 4 KiB) before it asks |

- In the end, port R of `hbm_ctrl` serves the ring link first, then the writes of the node. Port K serves the node, `k_share` = 0: the ring has priority at the HBM (without it 9.2, 13.4, 13.7, 10.9 % fewer tokens/s, C). The ring is finite, so attention always comes through.
- `mem_node` per cycle: take one HWR or finished HWQ word; take one REQ field; send one word (from the read buffer or the scratch RAM, round robin); read and write the scratch RAM once each. Request to first word: at most 20 cycles for scratch RAM.
- Step 4 reads whole 4 KiB blocks from HBM and sends only the words asked for (costs 0.7, 3.2, 2.1, 1.3 % at 8K | 32K | 114K | 294K, C). Step 16 changes `hbm_ctrl` to pieces of 512 bytes.
- `ring_link`: 256-byte words in beats of 1,792 bits (7 words in 8 beats, 224 GB/s at 1 GHz) + 60 bits: read address 25 with the number of writes before it, valid, credits, clock. The end gives a read to `hbm_ctrl` only after these writes were taken. A register every 0.8 mm; 8.3 mm (near) and 16 mm (far).
### 6.3 Conversion on the way (REQ.conv)
A block of 4-bit weights or keys: conv 1 = two words of E4M3 scales (one per 16 numbers), then 14 words of codes: 7,168 numbers. conv 2 = one word of 8-bit exponents (one per 32), then 15 words of codes: 7,680 numbers.
The request names code words, at most 8 at once. The port reads the scales itself and sends two words of E4M3 per code word: code x scale rounded to nearest even, largest 448, never NaN. Unused numbers at the end of a block are zero.
### 6.4 Group reads: read once, send to many
members > 0: every tile of the group sends the same field with the same gidx. The port only counts. When the count reaches `members`, the counter goes to zero, the block is read once and sent to the mask (rxm, rym). A tile that is in the mask but did not ask drops the word.
gidx (14 bits): weights {00, 0, share mi 6, seq 5}; shared lists {01, lst, rectangle gn 6, seq 5}; operands {1, bank, set 4, piece 2, line 6}. seq = {tag[1:0] of the record, number of the block in the record modulo 8}. Tags of tile records count up by one.
A tile has at most four records with open requests and asks for at most 8 blocks per chain in advance, so a number is never used twice at a time. Nobody waits in a circle: the slowest tile always finds that all others have asked already.
## 7. Tokens and how work is cut
- A step has up to 2,048 tokens in the package. Token number T (11 bits) = {set 4, die 1, vector tile 3, half 1, low 2}: T[10:7], T[6], T[5:3], T[2], T[1:0]. These bits say where a token lives.
- A request lives in one half. Its q tokens (1 + drafted, at most 16) take slots u = rho q + tau, rho = number of the request in the half (0 to 63), tau = 0 .. q - 1. u (9 bits, at most 511) gives T = {u[8:5], d, u[4:2], h, u[1:0]}; d = die, h = half.
- **Line**: every region with one line per token has line v = {T[10:3], T[1:0]} (10 bits) in half T[2] of die T[6]. A line is 1 or 2 units (four or two tokens share a word) or a multiple of 4 units long, and starts at a multiple of that.
- The fixed weights exist once per package. Each half holds a quarter of the outputs of every matrix. All four halves work on all tokens, so operands of a matrix are stored in both dies. `own` = 1: weights once per die, each die works on its own tokens (for one die alone; for two models at 8K tokens it is also 3 % faster, C, `own1.py`).
- A half has 48 attention tiles: c = x - 1, p = (y - 1) mod 9. They are cut into rectangles of gx x gy tiles, gx in 1, 2, 4, 8, gy in 1, 2, 3, 6: N = gx gy tiles, 48 / N rectangles.
  mi = (c mod gx) + gx (p mod gy) is the place in the rectangle, gn = (c div gx) + (8 / gx)(p div gy) the number of the rectangle.
- One record goes to all 96 tiles. Every tile finds its share with the formulas below. They were run over all tiles for shapes of M4, V3.2, V4.1-Flash and models with 2 to 8 key/value heads: every output of every token and every head, part and token of every request is made exactly once, results never overlap, a 256-byte word is always written by one tile (C, `cover.py`).

**Matrix** (outputs O, inputs up to 8,192, F = 4 N shares; with own = 1: 2 N shares):
```
set s = sfirst + gn; idle if s < 0 or s > slast          own = 0: row r holds token T = {s, r[6:0]}, share fs = (2 d + h) N + mi
                                                          own = 1: T = {s[2:0], r[6], d, r[5:0]},    share fs = h N + mi
weights : own half, blocks base/64 + mi bstep + 0, 1, 2 ..; output after output, beats1 + 1 beats of 64 bytes each; group read, members = rectangles at work
operands: own die, half T[2], xbase + v xstep + fs xshare. xshare = 0: group read, members = 2 N; else every share has its own inputs (grouped matrices)
results : die T[6] (both = 1: both dies), half T[2], dest + v tstep + fs lstep + 4 w; word w = outputs 128 w .. 128 w + 127 in BF16, 256 w .. in E4M3
```
Row code in OPR = {half, line 6}: r = {line[5:2], half, line[1:0]}; for attention and scan it is the row itself. Outputs per share: 32 or 64 BF16 (64 or 128 E4M3), or a multiple of 128 (256); gaps are filled with zero weights. Inputs above 8,192 go in slices: one record per slice with its own rectangles, results added by the vector tile in the order of the slices.
Example, W_Q of M4 (7,168 to 32,768, weights E4M3, results BF16): gx 8, gy 2, N 16, 64 shares of 512 outputs; beats 112, bstep 896, xstep 112, tstep 1,024, lstep 16; 3 records for 8 sets, 57,344 cycles each.
**Attention** (H heads, G = 2^glg key/value heads, Hg = H / G, C = 1, 2 or 4 chains of 128 / C rows, lists cut into P parts, 1 to 16):
```
Tc = (128 / C) div Hg tokens per chain,  Tg = ceil(q / Tc) chains per list,  K = N C,  S = K div Tg slots per rectangle
k = mi C + chain;  n = nfirst + gn S + k div Tg;  part = n mod P;  L = n div P;  rho = L >> glg;  g = L mod G;  idle if n < 0, k div Tg >= S or rho is not live
row r of the chain: head j = g Hg + r mod Hg, tau = (k mod Tg) Tc + r div Hg, idle if tau >= q or r div Hg >= Tc
query : own half, qbase + v qstep + j kb      result: own half and die, dest + v tstep + j vb + part lstep
kb = beats of the query, 1, 2 or rounded up to a multiple of 4;  vb = 2 outs bytes (+ 8 if P > 1), rounded in the same way, in units
```
With P > 1 each part gives its own quotient; after the values follow {den FP32, m int16, 0}. The vector tile joins the parts in their order: o = sum(o_p w_p) / sum(w_p), w_p = den_p 2^(m_p - m_max), FP32. Why parts: whole lists alone cost 2.7, 3.9, 12.2, 6.9 %, with up to 16 parts 1.5, 1.4, 1.5, 1.9 % (C, `parts.py`).
**Lists.** Every node knows the requests by a table of 64 entries per half (an attention tile keeps its own half, a vector tile both), written over REG: base 25 (block), len 21, live 1, fbase 25 (block), cap 11 (room in 1,024 tokens). Lists that several tiles need are group reads (shared = 1); the tool picks rectangles with S = 1 or N = 1 for them.
```
list of key/value head g: block base + (koff + g kstep) cap; koff, kstep in units of 4 bytes per token.  Entry e (one per 2^kevery tokens) holds kesize x 64 numbers: key first, value from number 64 voff
conv 0: entry e starts at unit e kesize, entries may cross blocks.  conv 1, 2: (112 or 120) div kesize entries per block, none crosses
source A: entries 0 .. E - 1, E = (len + q) >> kevery;  chosen = 1: units named in the list at list + v listep, `top` items of 8 bytes, unit u = entries u 2^unit .. + 2^unit - 1
source B: the last `win` entries of a ring of 2^wring >= win + q entries at block fbase + foff + g max(1, 2^wring wesize / 64); entry e at place e mod 2^wring; token tau sees len + tau - win < e <= len + tau
causal : token tau does not see entry e if ((e + 1) << kevery) - 1 > len + tau
part i : A is cut into spans of 64 ceil(E / (64 P)) entries, or ceil(top / P) units; B belongs to part 0
```
**Scan** (index; gx = gy = 1): n = nfirst + gn, part = n mod P, m = n div P, tg = m mod Tg, rho = m div Tg. The slot works for tokens tau = tg Tq .. tg Tq + Tq - 1, Tq = ceil(q / Tg), with Tq x heads x beats <= 512.
Score of a key = sum over heads of sign x relu(q.k), or the maximum of q.k (`max` = 1). Score of a unit = largest of its 2^unit keys. Result: the k1 + 1 best units, and in any case the newest `win`, ascending, 8 bytes each (unit 0+21, score BF16 32+16) at dest + v tstep + part lstep.
`merge` = 1: reads the P lists of a token at qbase + v qstep + part sstep and writes the best k1 + 1.
## 8. Counters, records, tables
- Every node has 64 counters of 16 bits. Counter 0 is always 0. `ADD` adds its value, a register write sets one. They wrap and are never reset during a run.
- A record starts when signed16(counter[wait_cnt] - wait_val) >= 0. Records of a queue start in order. The condition holds back everything of a tile record, also its loads.
- A record ends when all its results are stored (all ACKs are back). Then the node sends ADD(add_cnt, add_val) to all nodes of (add_xm, add_ym); add_far 0 own die, 1 other die, 2 both; add_val = 0: none. An idle tile waits and adds in the same way.
- **No record may depend on time.** It names what it needs by counters. A late record only waits. A step writes nothing that the same step would not write again, so "repeat the step" is the answer to every rare fault.

Records have 64 bytes = 16 words of 32 bits. "name lowest bit + width". Common to all: w0 op 0+2, tag 24+8; w1 wait_cnt 0+6, wait_val 6+16; w2 add_cnt 0+6, add_val 6+8, add_far 14+2; w15 add_xm 0+10, add_ym 10+17. A name that ends in 1 (beats1, q1, tg1, p1, hg1, k1, words1, lines1) holds the value less one.
```
tile_mat: w0 bank 2+1, keep 3+1, gx 4+2, gy 6+2, e4 8+1, both 9+1, own 10+1; w1 sfirst 22+8; w2 slast 16+4; w3 base 0+31; w4 beats1 0+7, bstep 8+16, wconv 24+2; w5 outs 0+16; w6 rexp 0+6, xshare 8+16; w7 xbase 0+31; w8 xstep 0+16; w13 tstep 0+16, lstep 16+16; w14 dest 0+31
tile_att: w0 bank 2+1, keep 3+1, gx 4+2, gy 6+2, e4 8+1, both 9+1, chains 10+2, srca 12+1, chosen 13+1, srcb 14+1, causal 15+1, sink 16+1, bias 17+1, shared 18+1; w1 q1 22+4, glg 26+3; w2 tg1 16+4, p1 20+4, hg1 24+7; w3 koff 0+20, kevery 20+4, kconv 24+2; w4 beats1 0+7, kesize 8+8, voff 16+8; w5
           outs 0+11, nfirst 16+16; w6 c 0+16, k 16+6, rexp 22+6; w7 qbase 0+31; w8 qstep 0+16, listep 16+16; w9 list 0+31; w10 top 0+13, unit 16+3, kstep 20+10; w11 foff 0+25; w12 win 0+13, wring 13+4, wesize 17+8; w13 tstep 0+16, lstep 16+16; w14 dest 0+31
tile_scan: w0 bank 2+1, keep 3+1, gx 4+2, gy 6+2, e4 8+1, both 9+1, max 10+1, merge 11+1; w1 q1 22+4, glg 26+3; w2 tg1 16+4, p1 20+4, hg1 24+7; w3 koff 0+20, kevery 20+4, kconv 24+2; w4 beats1 0+7; w5 k1 0+12, nfirst 16+16; w6 win 0+16, limlg 16+5; w7 qbase 0+31; w8 qstep 0+16, sstep 16+16; w9 signs
           0+31; w10 unit 16+3; w13 tstep 0+16, lstep 16+16; w14 dest 0+31
vec_run: w0 unit 2+2; w3 wait2_cnt 0+6, wait2_val 6+16; w4 prog 0+32; w5 args 0+256
vec_norm: w0 unit 2+2; w3 wait2_cnt 0+6, wait2_val 6+16; w4 cmd 0+80; w6 long 16+1, fset 17+2, ghalf 19+1; w7 src 0+11, dst8 16+11; w8 dst4 0+11
vec_move: w0 unit 2+2, dir 4+2, where 6+2, conv 8+2; w3 wait2_cnt 0+6, wait2_val 6+16; w4 addr 0+31, half 31+1; w5 words1 0+10, lines1 16+12; w6 stride 0+24; w7 ram 0+11, rstep 16+11
eng_layer: w0 set 2+1; w3 page 0+22; w4 res 0+24; w5 layer 0+10, step 10+16; w6 sbase 0+31; w7 sstep 0+16, kstep 16+16; w8 abase 0+17, lasts 24+5
eng_copy: w0 set 2+1, write 3+1, list 4+1; w3 page 0+22, lane 22+2, channel 24+4; w4 word 0+25; w5 count 0+16; w6 items 0+31
eng_const: w0 set 2+1; w3 nf 0+10, nr 10+10, first 20+11, ktop 31+5; w4 s32 4+1, grps 5+12, units 17+14, pad 31+12; w5 pages 11+32; w6 exp 11+18, ring 29+21; w7 rwords 18+24; w8 rdown 10+24; w9 qmask 2+16, smask 18+8, lead 26+2, qa 28+80; w12 sa 12+40; w13 digits 20+1, joined 21+1, nogate 22+1,
           rnorm 23+1, table 24+1
table entry: w16 queue 0+3, last 8+1; w17 xm 0+10, ym 10+17; w18 p0_word 0+4, p0_bit 4+5, p0_mul 16+16; w19 p1_word 0+4, p1_bit 4+5, p1_mul 16+16; w20 p2_word 0+4, p2_bit 4+5, p2_mul 16+16; w21 p3_word 0+4, p3_bit 4+5, p3_mul 16+16
request table: w0 base 0+25; w1 len 0+21, live 31+1; w2 fbase 0+25; w3 cap 0+11
```
- op: attention tile 0 matrix, 1 attention, 2 scan, 3 state (reserved); vector tile 0 run, 1 norm, 2 move; engine adapter 0 layer, 1 copy, 2 constants. `unit` of a vector record: cluster 0 to 2.
- gx codes 0 to 3 = 1, 2, 4, 8 and gy codes 0 to 3 = 1, 2, 3, 6 tiles. bank: operand bank; keep: operands are still there, load nothing. e4: results in E4M3, else BF16. both: store in both dies. rexp: results x 2^rexp (signed), then rounded to nearest even; E4M3 stops at 448.
- Addresses (base, xbase, qbase, list, dest, sbase, signs, addr, items) are units of 64 bytes in a half, steps too, except bstep and foff: blocks. base must be the start of a block. Signed: sfirst, nfirst, rexp.
- tile_att: chains 0, 1, 2 = 1, 2, 4; srca list or chosen units, srcb window; c, k: score scale of this record (today constants cfg_c16, cfg_k6); unit = log2 of the entries per unit. tile_scan: unit = log2 of the keys per unit; limlg: only the newest 2^limlg keys, 0 = all.
- vec_run: program at `prog` in the RAM of the cluster, eight arguments of 32 bits; `wait2` is a second condition. The record ends when the program and all that it started are done (section 10). vec_norm: cmd = the 80-bit command of `norm_rope_q8` (tag, beats, vecs, bf16, plain, rope, pos, e4m3, fp4, gain, gain_same, deps, tag highest); long = 1: 128 numbers are rotated instead of 64 (6 of 38 models, step 17); fset: one of four sets of frequencies; ghalf: half of the RAM in which the gains lie; src, dst8, dst4 in units of 64 bytes of the RAM.
- vec_move: dir 0 load, 1 store, 2 send activations, 3 send choices; where 0 own die, 1 other, 2 both; conv as in 6.3. words1: packets per line (256 bytes, 128 activations or 8 choices), lines `stride` apart in memory (units of 64 bytes; for activations words of the store, first word in addr) and `rstep` apart in RAM.
  Loads and stores move whole 256-byte words.
- eng_layer: page, res = `ly_page`, `ly_res`; set: constants 0 or 1; layer, step: labels for events; lasts: number of senders of choices, each marks its last choice of the layer. Activation word of token T: abase + T A + i, A = (inputs / 128) x digits, high digit first.
  Sums: group g of channel c of token T goes to half T[2] of die T[6], sbase + v sstep + stack kstep + 16 g + c, 32 numbers BF16.
- eng_copy: count pages of 4 KiB from flash (write = 0) or to flash (1); word = first word of the port of this channel. list = 1: page, lane, channel and word come from a list of 8-byte items in memory (page 0+22, lane 22+2, channel 24+4, word 32+25): for tables in flash.
- eng_const: the constants of `expert_engine` in the order and with the new widths of section 11, then the switches of 11.3.
**Step table.** The firmware sends entries of 128 bytes one after another: 16 words of a record, w16 queue 0+3, last 8+1 (end of the step), w17 xm 0+10, ym 10+17, w18 to w21 four patches {word 0+4, bit 4+5, mul 16+16}: the 16-bit field at this bit of this word grows by (step number x mul) mod 2^16.
This is how wait values and step labels change from step to step. Everything else is written out: no loops, no conditions. 40 to 300 entries per layer (by hand), 0.5 to 4 MB per table in HBM (C: 100 layers), read in advance into the controller's RAM.
Event (queue 0 of the controller, 64 bytes): w0 type 0+4 (1 lost page, 2 tokens chosen, 3 link, 4 heat, 5 refresh, 6 error, 7 free for programs), x 4+4, y 8+5, die 13+1, tag 24+8; w1 page 0+22, lane 22+2, channel 24+4, code 28+4; w2 layer 0+10, step 10+16; w3 to w15 by type (2: one word per token: number 0+20, T 20+11, draft accepted 31+1; empty word = all ones).
## 9. Attention tile
Hard tile 1.40 x 1.27 mm = `attn_tile` (128 rows, exists) + `tile_ctl` + `tile_out` + two routers, later the general modes. 96 per die.
- **`tile_ctl`** (new): record queue 4, counters, request table 64 x 83 bits, formulas of section 7 (one small divider), request maker, operand FIFO 128 words of 256 bytes, block map (seq to buffer place), list reader. It drives the ports of `attn_tile`: `job_*`, `blk_*`, `x_*`, `kr/kd`.
  Load bank b while the job on bank 1 - b runs; the next job starts in the cycle after the last beat (R15). Loads go into the tile at 64 bytes per cycle (`x_*`); they wait while running sums are written (48 of 112 cycles, M).
  `HA_W` = 25: `kr_addr` is the block number of 6.1. `kd_*` cannot be stopped and needs the words of a block in order: ports send them so.
  First version = the forms of today: matrices, and attention with C = 1, kesize 4, beats 4, voff 1, outs 192, units of 16 entries. Everything else sets an error bit and is skipped (its ADD is still sent).
- **`tile_out`** (new): takes `y_*` (two ports, 64 rows, 52 bits, unit 2^-18) and `o_*` (BF16). Rounds, and gathers words of 256 bytes in a double buffer of 64 KiB (2 x 128 outputs x 64 rows x 2 ports x 2 bytes). Writes only whole words, from any place in the buffer whose port has a free place.
  128 outputs x 128 rows leave in 128 words; a job makes them in 128 x beats cycles, so one place per port is enough from 5 beats on (C: 150 cycles for a place to come back, 16 ports). `psum` stays unused.
- **General attention** (change of `rtl/attn`, step 14; +0.051 mm2 per tile, C): four chains of 32 rows, each with its own block buffer (8 x 4 KiB), beat sequence and list; joined to two or one for C = 2, 1 (then 32 places for one chain).
  Key 1 to 17 beats; values from any 64-byte place of the entry. Running sums of 56 bits, eight and the denominator (38 bits) in a word of the operand RAM: 512 values take 64 of its 128 words. Longer values take two records with other voff (only dots3-note, costs nothing there, C, `wide.py`). Score 47 bits, eight dividers: 1M entries without overflow (C).
  Masks per row and entry (causal, window). c and k come with the job. sink = 1: one more beat after the query, bits 0+32 = score of the sink in units of 2^-12, value zero. bias = 1: after it 2^wring numbers of 16 bits in units of 2^-8, number min(len + tau - e, 2^wring - 1) is added to the score of entry e. These beats count in kb.
  Rows in use for models with 2 to 16 key/value heads: 56 to 100 % with four lists, 19 to 75 % with one (C). One list costs 5 to 10 % of all tokens/s, two lists 1 to 3 %.
- **Scan mode and `list_unit`** (step 15; +0.071 mm2 per tile, C): the rows hold keys (128 per bank, 112 or 120 with conv 1, 2), the queries stream from the block buffer. A bank takes max(tokens x heads x beats, 128 x dim / 64) cycles. Per row: sum of sign x relu(score) in FP32 with BF16 result, or maximum. Weights of the heads are multiplied into the queries before.
  `list_unit`: heap of at most 16,384 entries of 37 bits, one key per 2 cycles; equal scores: the later unit wins; then a pass that sorts by unit number. `block_topk` stays as reference for M4's index.
- **State mode** (step 19, reserved): linear attention keeps a matrix per head and request (8 of 35 models). Plan: matrix in the rows, updates of rank up to 16, decay, 16 numbers written back per cycle. The new state goes to a second place (step number modulo 2), else a step could not be repeated: 0.04 to 0.42 GB more per request, at most 11 % fewer requests, for four models (C, `state_mem.py`, not in section 19). The number format must be proven on real states before RTL. Until then the vector tiles do it: 17 to 82 % slower for these models (C, BF16). The tiles may be 8 times slower than ideal here with at most 2 % loss; the 16 numbers per cycle cost up to 12 % (one model, counted in section 19) (C, `states.py`).
## 10. Vector tile
Same outline, routers and socket as the attention tile. 8 per die in row 8. Everything that is not a large matrix product, a softmax attention or an expert: router scores and choices, gates, residual schemes, norms, rotation, adding sums, slices and parts, new keys and values, sampling.
- 3 clusters. Each: 2 small cores with a vector unit of 4 FPUs (Spatz, FP32, BF16, FP8), 128 KiB RAM, one `norm_rope_q8` (gains from this RAM, frequencies over registers), one mover (REQ, HWR, ACT, CHO; one 256-byte word per cycle). 1.56 of 1.78 mm2 (C). 24 clusters per die: with 16 the mean falls by 3.8, 3.2, 2.1, 1.3 %, with 32 it rises by 2.0, 1.6, 0.9, 0.7 % (C).
- The tile in column x is the home of tokens with T[5:3] = x - 1. It loads their lines, works, stores. Its RAM keeps nothing between records. New keys and values of a request are written by one vector tile, since an entry may end inside a word.
- Programs run chunk loops over up to 128 tokens. Sums are always added in the same order: stacks 0 to 3, then slices, then parts, FP32, nearest even. A stack sends sums only for tokens that chose one of its experts; the program knows its choices and skips the others. The FPU reads exponent 15 of FP8 as infinity (M): E4M3 is converted by our own circuits in the mover, never by the FPU.
- **What depends on a request is done by programs**: positions, places of new entries, embeddings (one table per die in BF16, at most 4.3 GB, C), token numbers. A program sees (byte addresses): 0x00_0000 RAM; 0x10_0000 `move` and 0x10_0040 `norm`: the words of such a record, writing the last word starts it; 0x10_0080 event, word 15 sends it to the own controller; 0x10_00C0, C4, C8: moves, norms, events still open; 0x10_00CC a write ends the record; 0x10_0100 the running record; 0x10_0400 and 0x10_0800 the two request tables. Reading all logits once costs 0.1 to 2.5 % of a step and is not in the model (C, `head.py`).
- First version (steps 9 to 12): `norm_rope_q8`, mover, RAM, `router_top4`, and a small RISC-V core instead of Spatz. Same records, same programs in C.
## 11. Expert engine
### 11.1 `eng_adapter` (new, one per flash stack)
Network side: second plane over a `gray_link`. Engine side: `ly_*`, `xw_*` or its wider successor, `c_*`, `cfg_*`, `layer_done`, `o_*` of 16 channels, `ev_*`, register port of 16 flash links.
- ACT: one packet per cycle into the activation store. (Today's `xw_*` takes half a packet per cycle and wants token = word[15:6], line = {word[5:0], half}: until step 13 the tool uses A = 64, abase = 0.) CHO: one choice per cycle to `c_*`; the choices of a layer are complete when `lasts` marks have come.
- Sums: every channel rounds FP32 to BF16 (nearest even) and gathers 32 numbers = one HWQ. A 256-bit chain collects them in the order token, group g, channel c, so the four quarters of a word follow each other. 32 GB/s per stack, needed at most 20 (C). `o_ready` holds a channel back. After the last ACK of a layer: ADD to the vector tiles of both dies.
- Events: page and error code of `ev_fatal`, `ev_refresh` (left open today in `$E/m4_slice.sv` l. 119) go into a queue per channel {lane 2, page 22, code 4} and from there as REC to the controller.
### 11.2 `chan_mem` (new, one per channel)
Puts four clients on the ring link in one order: ring and resident parts (`hw`, `hr`, `hd` of `weight_stage`, first), store of down results (`pw`, `pr`, `pd`, 64 bytes: gathered to 256 in a RAM of 16 KiB), copies between flash and HBM (`eng_copy`, last). A read is not taken while a write of the same client waits. `hd` comes back in order; a FIFO remembers whose word it is.
### 11.3 Wider limits (change of `$E/engine`, step 13)
| Today | New | Needed by |
|---|---|---|
| TOK_W 10, K_W 3, G_W 9, E_W 7 | 11, 5, 11, 9 | R4 |
| activation store of a stack for 1,024 tokens x 8,192 x 4.5 bits | 75.5 Mbit for 2,048 tokens, 8 words of 72 bits per cycle, address from outside | a smaller one costs up to 30 % for one model (C) |
| chain of 4 lanes | 8 lanes | 4 lanes with 8-bit activations: -6.0, -4.1, -2.3, -1.1 % (C) |
| 4-bit activations | `digits`: a token with 8 bits takes two rows, high and low digit; an adder joins them before `swiglu_q4` and `eng_out` (x 16). The digits come from a new output mode of `norm_rope_q8` | 28 of 35 models |
| both tiles of a channel work on their own parts | `joined`: both tiles take rows of the same part, 64 tokens per lot | without it -15.6, -12.4, -3.6, -3.0 % (C) |
| SiLU(g) x u | `table`: F(g) x G(u), each a table of 98 pieces as in `swiglu_q4`, loaded over registers; `nogate`: F(u) only; `rnorm`: one factor per expert result | 13, 2 and 2 of 35 models |
| one set of constants | two sets, chosen per layer; choices without weights (`noweight`: the input counts as result, added by the vector tile) | two expert forms, 256 empty choices |
## 12. Way to the other die and to the host
- **`bridge`** (east edge): two UCIe modules with `ucie_adapter` (flit 256 bytes, 250 useful). The other die is turned, so the upper module of one die faces the lower one of the other. Upper module: sends memory words (2,117 bits in 133 units of 16 bits, without gaps) and receives small packets (three per flit); lower module: the reverse. 236 GB/s of memory words and 188 GB/s of small packets each way (C, 250 GB/s per module). It clears `far`, gives HWR one of its places 128 to 159 and puts it into row 7 (half 0) or 9 (half 1), all else into row 8. The way between the dies costs dots3-note 14 % and V4-Flash 8 % at 8K, others at most 2 % (C, `link1.py`).
- **`host_link`** (west edge, at (0,8)): one UCIe module per die to a host chiplet; AXI4, 512 bits, 48-bit addresses. Host accesses become HWQ with single = 1, REQ with rkind HRD, or REG. One connected die is enough.
- Host commands lie in a ring of 256 in HBM, answers in a second one; a register write rings the bell. Opcodes: 1 load model, 2 admit, 3 cancel, 4 save, 5 restore, 6 policy, 7 counters, 8 firmware, 9 debug.
```
host_cmd: w0 opcode 0+8, flags 8+8, tag 16+16; w1 request; w2, w3 host address; w4 length; w5 token_limit; w6 model 0+16, priority 16+8, sampling 24+8; w7 temperature 0+16, top_p 16+16 (BF16)
host_ans: w0 opcode 0+8, status 8+8 (0 good), tag 16+16; w1 request; w2 count; w3 step; w4 to w15 token numbers of 32 bits
```
## 13. Controller (one per die, at (0,8))
Ibex (RV32IMC + bit instructions), 128 KiB RAM, boot ROM, timer, UART, debug module, `pkt_if`, clock 500 MHz (1 GHz divided by 2 in the tile). No cache, no DMA, no operating system. Both dies run the same tables, each controller for its own nodes. The one with the host owns the host queue.
| Address | What |
|---|---|
| 0x0000_0000, 0x0200_0000, 0x0204_0000, 0x0300_0000, 0x1000_0000 | debug, ROM 4 KiB, timer, system control + UART + service chain, RAM |
| 0x2000_0000 `pkt_if` | +0x000 data w0 to w15 of the next packet, +0x040 extra, +0x048 xm (bit 31: far), +0x04C ym, +0x050 SEND {kind 28+4, addr 0+25}: the write waits until every target has a place; +0x080 data of the oldest packet received, +0x0C0 its extra, +0x0C8 its {kind, addr}, +0x0CC how many wait (a write drops the oldest); +0x0D0 HBM window {die 7, half 6, a[30:25] 0+6}; +0x800 + 4 {y, x}: free places of that node, 8 bits per queue |
| 0x2300_0000 | own 64 counters; one can raise an interrupt at a value |
| 0x4000_0000 + {die 29, x 25+4, y 20+5, offset 0+20} | registers of every node: +0x000 counters, +0x100 kind and version, +0x104 errors (stay until written), +0x108 hold the queues, +0x10C on an error ADD to {counter 0+6, x 8+4, y 12+5}, +0x110 to 0x17F speed counters, +0x180 router counters, +0x200 settings of the node (port: `hbm_cfg_t` of its `hbm_ctrl`, lowest bit first), +0x400 and +0x800 request tables of half 0 and 1; engine adapter: +0x200 channel for the window +0x2_0000 = `csr` of its flash link, +0x3_0000 function tables; vector tile: +0x4_0000 three RAMs of 128 KiB |
| 0x8000_0000; interrupts (fast lines of Ibex) | 2 GiB window into HBM; 0 a queue runs empty, 1 engine waits for a record, 2 lost page, 3 refresh asked, 4 link, 5 heat, 6 copy done, 7 packet received, 8 counter value, 9 tile error, 10 HBM |

**Firmware** (C, no libraries): (1) boot, load tables; (2) `play`: read entries from HBM, patch, send: 64 bytes, masks and doorbell in at most 150 cycles (hand count 60 to 150; if missed, `pkt_if` reads the entry from RAM itself); (3) after sampling: take events of the vector tiles, accept drafts,
write the new lengths into the request tables and the token numbers of the next step into memory (40 to 80 us per step = at most 0.4 %, C), answer the host; (4) admit, cancel, compact; (5) flash care: refresh, hot experts, retired blocks; (6) faults.
**Faults.** Lost page: the engine takes zeros and goes on; REC event with stack, channel, lane, page, code; the controller marks the step bad and plays the same step again with the same lengths; the block is rewritten later from the host. Error bits of a tile: ADD to an error counter, interrupt, step repeated once, then stop. A dead tile cannot be replaced.
## 14. Model file and tables
A model is one text file (TOML): `$S/work_soc_models/format.toml` explains every entry, `models/*.toml` holds 35 models, `models/future/` three invented ones. `modelfile.py` turns it into operations and costs and feeds the package model. **New ideas start here: write a file, run the package model (minutes), then run the same tables on RTL.**
`mktable` (new, Python) turns the file + chip parameters into: (a) memory plan: ring, residents, fixed weights, lists, regions between steps; what fits goes into scratch RAM, else HBM; (b) shares and shapes of section 7 with the least time; (c) the step table of section 8; (d) constants, function tables, vector programs with arguments.
Large regions pass in up to four waves of tokens so that they fit into the scratch RAM. A wave holds whole sets of 128 tokens and whole requests ((sets x 32) mod q = 0, or all).
Its **checker** plays the table without hardware and fails if: a word is read before its ADD or written twice; two regions overlap while both live; a counter gets another sum than somebody waits for; the activation store or the FIFO of choices overflows; a group read has the wrong number of members; an address leaves its region; a shape is outside the circuits.
What a model file can choose without touching RTL: every size inside R4 to R6, any order of layers, loops, two forms of experts, index with own or borrowed lists, windows, sinks, position biases, router scores, residual schemes, norms, gates, drafts.
## 15. Clocks and resets
- One source of 1 GHz per die (outside this brief). Every hard tile has its own clock tree; the tiles hang on a trunk that is not balanced: a spine between columns 4 and 5, branches in row 8 and beside rows 6 and 10. Worst neighbours differ by 1,445 ps in the life of a chip, `ss_link` allows 1,760 ps (C, `clock.py`, with 10 % drift (A)). A trunk from the edge would need 1,880 ps.
- Other clocks: 32 receive clocks of the flash links, 2 of the bridge, 1 of the host link, 4 of the HBM PHYs, 500 MHz of the controller (from the same 1 GHz), test clock. Every crossing is a `gray_link` or lies inside a UCIe receiver.
- Reset: asynchronous, active low, released in every tile by its own two registers. Then: service chain (4 wires, all nodes) sets position straps, start values and spares; links give credits; the controller starts from its ROM.
- Sign-off of a link (recipe tried, M, `notes_soc_noc.md` section 6): the tile gives `clk_o = ~clk`; on the chip `create_generated_clock -divide_by 1 -invert` at that pin; every wire is held to its clock within 450 ps by set-up and hold. Count the checked pins: a missing clock reads as "met". Gray pointers: `set_max_delay 700 -ignore_clock_latency`, never asynchronous groups.
## 16. Hard tiles
Third level: tiles, each signed off alone. Fourth level: the die = tiles that touch, repeater tiles, unbalanced trunk. No timing between tiles except the links. Clock tree, learned at the FP4 tile (M, `docs/design/layout_news.md` 07:08): clock pin in the middle of the long side, one root buffer for every compact group of registers, macros balanced against the registers beside them. Sizes (C, `geo4.py`) in mm; all at 1 GHz except the controller.
| Hard tile | Per die | Outline | Contents | Pins and metal |
|---|---|---|---|---|
| FP4 tile | 64 | 0.399 x 3.009 (M) | 4 groups of 0.389 x 0.743 with 32 row macros each: row and group laid out, 0 violations (M, `$S/en_repo/results/layout.json`); tile in work | weights and results on the top edge on M5, activations west on M4 and M6; power M7 |
| channel head | 32 | in the FP4 block | page buffers, `weight_stage`, `swiglu_q4`, `eng_out`, `chan_mem` | 3,704 wires to the ring link |
| flash link | 32 | PHY 0.389 x 1.043 | UCIe adapter, `hbf_link_host` | exists |
| attention tile | 96 | 1.40 x 1.27, 95 % full | section 9: attention 1.278 mm2, general 0.051, scan 0.038, list 0.033, adapter 0.076, routers 0.221 | 5,512 per side; north and south on M7 (37 % of the tracks), west and east on M6 (39 %) |
| vector tile | 8 | same, 88 % full | section 10 | same pins at the same places |
| near node; far port | 16; 16 | 1.40 x 2.13; 1.40 x 3.35 | `mem_node` 0.484 mm2; node 0.353 and end 0.184 mm2; the rest is wires of the ring | mesh sides as the tile; near link 2,353; HBM PHY side 4,096 + commands |
| near end | 16 | 1.0 x 1.4 at the PHY | `hbm_ctrl`, ring end, near link end: 0.184 mm2 | near link, ring link, PHY |
| engine adapter + activation store | 2 | 3.25 mm2 of RAM (half of it is there today) | 11.1 | second plane, chain of 256 bits to 16 channels |
| bridge | 1 | 1.1 x 5.5, beside rows 7 to 9 | section 12 | three links of the memory plane, one of the second plane, UCIe PHY |
| host link; controller; clock and test; repeaters | 1 each; many | controller 0.093 mm2; repeater 1.0 long | sections 12, 13, 15; repeater: one register, clock passes through | second plane; repeater 3,704 or 2,353 |

- Abutment: a north pin and the south pin of the next tile have the same x, an east pin the same y as the next west pin. Logic and RAM use M1 to M5, links M6 (west-east) and M7 (north-south), power M8 and M9 (A). x, y, reset, service chain and trunk pass through at fixed places.
- Place on the die of 26 x 33 mm: array x 13.7 to 24.9, FP4 blocks x 2 to 11.9, HBM PHYs on the north and south edge, flash links and host west, bridge east. Height with all channels 32.5 mm. Over the FP4 block run 78,088 wires = 62 % of M7 over 11.9 mm (C). The FP4 groups use 1.3 % of M6 and nothing of M7 for signals (M, routing log in `$S/pnr14/pe_group_fp4_asap7_1000`); so the FP4 tile must keep its own signals off M7 as soon as the ring runs above it.
- New per die, mm2 (C): routers 21.2, port nodes 13.4, vector tiles 12.5, adapters 7.3, general mode 4.9, ends 4.4, scan 3.7, activation stores 3.3, lists 3.1, bridge 0.1, controller 0.1: 73.9.
## 17. What to build, in this order
Every block follows `common.md`: 1.15 GHz after synthesis, RAM outside, own reference in numpy, at least ten planted bugs, results in JSON. Steps 4 to 10 can run side by side, the interfaces are fixed above. Folders `rtl/soc/`, `tb/soc/`.
First take the repairs of what the review of 2026-12-25 found (`$S/review/npu/reviews/`): in `weight_stage` a read could pass a write that still waits at the port (finding 1, wrong weights: repaired in `$E` and in `$S/stagefix/repo`; the test `writes_held_back` passes (M), the one with the real controller is still running), a slot number is reused too early (2: `$E` has a tag against it), `cfg_ring` does not limit the addresses (4, open: put residents behind 2^HA_W); in `hbf_rd_lane` a dead flash costs 134 ms per page (3: repaired in `$S/stagefix/repo`, tests running).
| # | Block, kind | Ports, size | Target | Reuse | Proof |
|---|---|---|---|---|---|
| 1 | `soc_rec`, `mktable`, layer reference `soc_ref.py`: tool | files of sections 8, 14 | all 38 model files give tables that the checker accepts; the reference equals `tb/m4.py` | `$W/records.py`, `cover.py`; `modelfile.py` | planted mistakes in tables (missing wait, wrong members, overlap) are found |
| 2 | `ss_link`, `gray_link`: new RTL | clk, rst_n, v_i, d_i, clk_o, v_o, d_o, credits; W = 2,116 or 634 | one word per cycle, 2 to 3 cycles, phase moves by 1,760 ps | drafts `$S/work_soc_noc/syn/rtl/noc_ss_*.sv`, `noc_gray_fifo.sv`; idea of `bsg_link_sdr` 9b14160 | two clocks with moving phase and random first register; must fail above 1,760 ps |
| 3 | `mesh_router`: new RTL | 5 ports, 0.177 and 0.044 mm2 with links | 5 cycles per hop; at least 98 % of the rate of the same mesh on one clock | rule and test `$W/route.py`; FlooNoC 3623659 (Solderpad 0.51) as second reference; not taken over: queues, credits, masks and ways would all change | 3 x 3 mesh, own phases, copies, 1e6 cycles without loss, double or stop; layout trial: a tile of 0.4 mm nine times by abutment |
| 4 | `mem_node`, `mem_end`: new RTL | 6.2; 0.35 to 0.48 and 0.18 mm2 | R10, R11, R23; 64 bytes per cycle to a group of 16 | `hbm_ctrl` as it is | with `tb/hbm/hbm4_pc.sv`; every conversion of all 256 scales and 16 codes exact |
| 5 | `tile_ctl`, `tile_out`: new RTL | section 9; 0.076 mm2 | R9, R15 | `attn_tile` as it is, HA_W 25 | matrices and attention of M4 at 128 rows bit-exact, port delays random up to 600 cycles, at least 95 % busy |
| 6 | `ring_link`, `chan_mem`: new RTL | 6.2, 11.2 | R2 | repaired `weight_stage` | review finding 1 as a test with the real controller; 1e6 random accesses to few addresses |
| 7 | `eng_adapter`: new RTL | 11.1 | R13, R14 | `expert_engine` as it is | sums and events against the reference; back-pressure on every port |
| 8 | controller tile: open source + `pkt_if` (new RTL) | section 13; 0.093 mm2 | R16, 500 MHz | Ibex 35c95d7 (Apache-2.0; split `ibex_top.sv` l. 732 for yosys-slang), Croc 76a7693 (Solderpad) as frame with its riscv-dbg, common_cells 1.x | boots, loads a program over the debug module, reaches every register, cycles per record measured |
| 9 | `vec_tile` with mover: new RTL | section 10, first version | 256 bytes per cycle in and out per cluster | `norm_rope_q8`, `router_top4`, Ibex | moves with all strides and conversions, scores against numpy |
| 10 | `bridge`, `host_link`: new RTL | section 12 | R12 | `ucie_adapter` (FDI side, flits of 2,048 bits) | two dies back to back with flit errors; no stop with both directions full |
| 11 | firmware: boot, `play`, sampling, faults | below 32 KiB (A) | R16, R19 | - | same binary for every table |
| 12 | demonstrator | section 18 | R1, R3, R14, R17, R19, R23 | all above | section 18 |
| 13 | wider expert engine: change of RTL | 11.3 | R4 at R1 | engine benches | V4.1-Flash and Kimi-K3 shapes, 8-bit activations, against numpy |
| 14 | general attention: change of `rtl/attn` | section 9; +0.051 mm2 | R5, 100 % of the beats used | benches of `rtl/attn` | the forms of all 38 files (`forms.py`), exact integers |
| 15 | scan mode, `list_unit`: change and new RTL | section 9; +0.071 mm2 | R6 | `block_topk` as reference | index of M4, V3.2, V4.1-Flash and GLM-5.3-Flash |
| 16 | pieces of 512 bytes: change of `hbm_ctrl` | port K asks for 512-byte places | a random piece every 9 ns per port (C) | `rtl/hbm` | checker in `hbm4_pc` finds no broken rule |
| 17 | vector cluster: open source; `norm_rope_q8`: change | 0.37 mm2 each | 24 clusters, 1 GHz; 128 rotated numbers, 4 sets of frequencies | Spatz 2972061 (Solderpad): 37,408 latches (M), no masks | programs of all residual schemes and routers bit-exact to the reference |
| 18 | flash care: firmware + `eng_copy` | 11.2, section 13 | R21 | commands of the base die | refresh, retired block, table in flash while R1 holds |
| 19 | state mode: change of RTL | section 9 | set after the format study | step 14 | states of 100,000 tokens against BF16 |
| 20 | layout of the tiles, floor plan, service chain | section 16 | R18, R20 | recipe of section 15 | every link pin checked at typical and slow corner |

Ports of the new blocks (clk, rst_n everywhere; valid never depends on ready; reused blocks keep their names):
```
socket of every node : mi_valid, mi_ready, mi_d[2115:0] into the memory plane;  mo_valid, mo_d out of it, never stopped;  si_valid, si_ready, si_d[633:0], so_valid, so_d the same for the second plane;  x[3:0], y[4:0], die.   d = {header, extra, data}
ss_port, gray_port #(W) : one side of a link, both ways:  t_valid, t_ready, t_d;  r_valid, r_pop, r_d;  wires lo_clk, lo_v, lo_cr, lo_d and li_clk, li_v, li_cr, li_d;  start[2:0], stat
mesh_router #(W, PLANE) : i_valid, i_pop, i_d and o_valid, o_ready, o_d for 5 ports in the order own, north, south, west, east;  x, y;  cnt_sent, cnt_blocked.      mesh_node = two routers + eight ss_port + socket
tile_ctl : socket;  x_*, job_*, blk_*, kr_*, kd_*, cfg_* of attn_tile;  rec_valid, rec_ready, rec_d[511:0] and done to and from tile_out      tile_out : y_*, o_*;  w_valid, w_ready, w_die, w_half, w_port[3:0], w_word[24:0], w_d[2047:0], w_ack
mem_node : socket;  up_valid, up_ready, up_d[263:0];  kq_valid, kq_ready, kq_block[20:0], kq_tag[4:0];  dn_valid, dn_tag, dn_last, dn_d[2047:0];  up_ok;  RAM ports      mem_end : the same from the other side;  hw_*, hr_*, hd_* of the ring link;  ph_*, cfg, stat of hbm_ctrl
ring_link : hw_*, hr_*, hd_* on both ends, clk_e and clk_m      chan_mem : hw_*, hr_*, hd_* and pw_*, pr_*, pd_* and cw_*, cr_*, cd_* (copies) in;  hw_*, hr_*, hd_* out
eng_adapter : si_*, so_*;  the ports of expert_engine named in 11.1;  csr_* of 16 flash links      vec_tile : socket;  inside: mover, three clusters (RAM port of 256 bytes per cycle each)
pkt_if : OBI target of 32 bits;  si_*, so_*;  irq[14:0]      bridge : mi_*, mo_* for rows 7, 8, 9;  si_*, so_*;  FDI of two ucie_adapter      host_link : AXI4 target, 512 bits;  si_*, so_*
```
## 18. Demonstrator: closes the loop
Firmware on a RISC-V core reads a model table and runs layers of two different models through the existing circuits, over the network, with every tile on its own clock phase; results bit-exact; HBF bandwidth not lower than today.
- **Function bench**: half a die with small parameters, all blocks real RTL, HBM and flash as the existing models. Mesh x 0 to 2, y 0 to 3: y = 0 ports P0, P1 (`mem_node` + `mem_end` + `hbm_ctrl`, scratch RAM 64 KiB); y = 1, 2 four attention tiles (ROWS 8); y = 3 two vector tiles; (0,1) engine adapter with `expert_engine` NCH 2, ROWS 4 and its flash channels;
  (0,3) controller. Sizes are parameters: writes turn in row 3 here. Below the set, T has 0, 1, 0, 2 bits for die, vector tile, half and low (chip 1, 3, 1, 2): 8 rows, d = h = 0, F = N, operands have N members, 2 columns instead of 8, row code = row. With 2^k ports (k = 1 here): port = XOR of all groups of k bits of b, place = b >> k. In the sums 16 g + c becomes NCH g + c. The formulas hold for these sizes too (C, `demo.py`). Every node has its own clock: same period, own random phase that moves slowly by up to 1,760 ps during the run, other seeds each time.
- Two model files: A like M4 (4 choices with `router_top4`, scale per 16, 4-bit activations), B like V4.1-Flash (6 choices found by the program of the vector tile, scale per 32, other widths and number of heads). Until step 14 B uses the form of attention that the tile has today; say so in the report.
- One layer = operands, W_Q and W_KV, attention over listed blocks, W_O, router, activations and choices, experts from flash, sums back, residual. Three layers, two steps. The reference `soc_ref.py` is written from sections 7 and 8, not from RTL.
- **Rate bench**: `expert_engine` NCH 4, ROWS 32 and real shapes as in `engine_speed.json`; activations and choices arrive over the mesh, sums leave over it, the ring runs over `chan_mem` and `ring_link`; layer records come from the controller.

Passed if (1) the firmware file is the same for both models (hash), only the table differs; (2) every sum, token and byte written to memory equals the reference, for 20 seeds of phases, delays and stalls; (3) useful GB/s per channel at least as in the same bench without network, and at least 191.5 (M4) and 191.4 (V4.1-Flash, 16 experts) (M);
(4) with records in time the engine has no idle cycle between layers, with one record 20 us late it only waits and the results stay the same; (5) one flash page made unreadable is logged with stack, channel, lane and page, the step is repeated, the final tokens are as without the fault; (6) with phases beyond 1,760 ps the bench fails.
## 19. Models after the change
Use of the flash at 8K, 114K, 294K; accepted tokens/s at 8K, 114K in thousands for the package (C, `design.py`). Today: M4 runs; e = only its routed experts, with 4-bit activations (four of them clamp at 10, which is missing); w = more than 8 choices or 512 experts; n = does not run (other expert function, dense or 2 bits). "-": the model has no such context. Eight models with linear attention (GLM-5.3-Flash, Kimi-K3 and K3.1-Pro, Ling, Nemotron, Qwen3.5, both Qwen3.8) and Future C need the state mode (step 19) for these numbers.
| Model | use of the flash | 1,000 tokens/s | Model | use | 1,000 tokens/s | Model | use | 1,000 tokens/s |
|---|---|---|---|---|---|---|---|---|
| Beam-1.0 e | 0.83, 0.43, 0.45 | 18.1, 9.3 | Inkling-2-Mini n | 0.24, 0.09, 0.09 | 40.9, 14.5 | MiniMax M4 | 0.96, 0.96, 0.96 | 4.1, 4.1 |
| V3.2 e | 0.72, 0.80, - | 7.7, 3.5 | Inkling-2-Small n | 0.91, 0.55, 0.54 | 16.8, 10.1 | Mistral-Large-4 e | 0.79, 0.92, 0.97 | 6.3, 2.5 |
| V4-Flash e | 0.59, 0.53, 0.43 | 22.8, 20.5 | Kimi-K2.7 e | 0.97, 0.36, - | 8.4, 1.6 | Muse-Spark n | 0.75, 0.54, 0.54 | 10.6, 4.0 |
| V4-Pro e | 0.94, 0.91, 0.81 | 6.4, 6.3 | Kimi-K3.1-Pro n | 0.86, 0.93, 0.97 | 3.4, 2.9 | Nemotron-3-Ultra n | 0.55, 0.41, 0.31 | 12.3, 9.3 |
| V4.1-Flash e | 0.91, 0.88, 0.85 | 17.4, 16.8 | Kimi-K3 n | 0.90, 0.36, 0.36 | 3.3, 1.3 | Qwen3-235B e | 0.30, 0.27, - | 13.7, 2.3 |
| dots3-note e | 0.59, 0.49, 0.48 | 18.0, 14.8 | Ling-3.0-flash e | 0.71, 0.28, - | 47.8, 19.1 | Qwen3.5-397B w | 0.73, 0.36, - | 22.3, 11.0 |
| Ergo n | 0.87, 0.67, 0.68 | 8.8, 3.6 | Llama-3.3-70B n | dense, dense, - | 8.7, 1.4 | Qwen3.8-2.4T w | 0.97, 0.86, - | 3.5, 1.0 |
| GLM-4.7 e | 0.44, 0.42, - | 11.1, 1.0 | Llama-4-Maverick e | 0.73, 0.40, 0.41 | 20.1, 7.4 | Qwen3.8-Flash-Next w | 0.64, 0.61, - | 28.5, 27.1 |
| GLM-5.3-Flash e | 0.52, 0.52, 0.52 | 16.3, 16.3 | LongCat-Flash n | 0.48, 0.14, - | 9.5, 1.4 | Step-5 e | 0.81, 0.83, 0.87 | 11.4, 5.4 |
| GLM-5.3 e | 0.62, 0.83, 0.93 | 8.3, 4.1 | MiMo-V2.6-Pro e | 0.79, 0.58, 0.61 | 9.1, 4.6 | Future C (loops, linear attention) w | 0.97, 0.97, 0.97 | 3.0, 3.0 |
| GLM-5.4 e | 0.63, 0.85, 0.95 | 6.4, 3.2 | MiniMax-M2 e | 0.44, 0.30, - | 19.8, 2.0 | Future B (2-bit experts, run in 4 bits) n | 0.99, 0.99, 1.00 | 2.3, 1.4 |
| gpt-oss-120b n | 0.63, 0.18, - | 47.5, 13.5 | MiniMax-M3.1-Flash n | 0.66, 0.77, 0.86 | 18.0, 9.8 | Future A (2,048 small experts) w | 0.98, 1.00, 1.00 | 3.1, 0.9 |
| Hy3 e | 0.47, 0.39, - | 11.6, 1.1 | MiniMax-M3 n | 0.62, 0.79, 0.84 | 14.1, 4.8 | | | |
- First limits at 114K: HBM 19 models, FP8 tiles 13, vector units 2 (C). What would help most: keys and values in 4 bits, +3.1, +7.3, +22.3, +29.9 % (C). The circuits can do it (kconv); whether the models stay good is open. Future B runs as a build with 4-bit weights. Real 2-bit weights would give 54 % more tokens/s (C, `fb.py`), but need another FP4 tile.
- Needs a file only, if inside R4 to R6: other sizes, layer orders, loops, index forms, routers, residual schemes, drafts. Needs new RTL: other weight formats, more than 2,048 experts or 32 choices, attention that is neither softmax over listed entries nor a matrix state, exact BF16 products.
## 20. Outside, risks, assumptions
**Outside, and why:** PHYs, PLL, HBM stacks (bought parts, models here); host chiplet and PCIe (the AXI port is the border); tokenising (host); 2-bit weights; exact BF16 (4 passes); quality of models in FP8 and with 4-bit activations (a study, not a circuit); repair of dead tiles, voltage per tile, speed of prompt processing (second round).
**Risks, largest first**
1. The table tool carries all rules of order and memory. A wrong table gives wrong tokens without a sign. Hence the checker (section 14) before any table reaches a bench or a chip.
2. Space: die height 32.5 of 33 mm, attention tile 95 % full, M7 over the FP4 blocks 62 % full. Only the FP4 rows and groups are drawn. Way out: ring links of 1,536 bits (31.5 mm, 192 GB/s at 1 GHz; 158 at the slow corner, at most -3.5 %, C).
3. Clock: 10 % drift is assumed; from 12.2 % on the links fail (C). The kit has no data on variation. The slow corner gives 739 (FP8 row) and 824 MHz (FP4 row) (M).
4. A router of 2,048 bits is extrapolated from 512 bits (M). Areas of general attention, scan, lists and adapters are counted by hand, not synthesised.
5. The near link adds about 80 cycles to a block (C); matrices hide only 400 (M). Step 14 cures it: 32 block places instead of 8.
6. HBM is a model; its limit of 200 GB/s per port hangs on one timing value (tCCDL). Pieces of 512 bytes are not proven.
7. The weight ring had a fault that gave wrong weights without a sign (review, finding 1). The repair is new (2026-12-25). A longer way to HBM makes such cases more frequent: step 6 tests it over `ring_link` too.
8. Quality: FP8 attention and 4-bit activations are a choice for 28 models. The number format for the states of linear attention (8 models) is not chosen; without the state mode they run 17 to 82 % slower (C). M4's index keys (4 bits) go through E4M3 scales: 31.5 dB, 11 dB better than the 4-bit keys themselves, but not bit by bit M4's definition (C).
9. HBM and FP8 tiles keep 19 of 34 models at 0.55 or below at 114K, whatever the network does (C). The expert engine is still being changed by others: steps 7 and 13 must start from its last state. Spatz brings 37,408 latches (M) and no masks.

**Assumed:** RAM 0.043 um2 per bit, 60 % density of logic, 1 GHz at the typical corner, 60 to 150 cycles per record, drafts accepted as in the model files, chosen entries spread at random, 128 requests at most.
