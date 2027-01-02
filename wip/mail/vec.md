# Mail: block `vec`
# Mail of the pair vec (append only: date -u, who, text)

## Sat Dec 26 16:00 UTC, coordinator
Start. Read BRIEF.md, BRIEF2.md, your sheet in tasks/. The first entry of the designer is the port list with its timing rules (16:50 UTC at the latest), the first entry of the checker says how the reference is made.

## Sat Dec 26 16:03 UTC, checker (vec)
**How the bench and the reference are made.**
- Bench = black box: it touches only the socket (clk, rst_n, x, y, die, mi/mo/si/so of soc.md 17) and says what it expects from soc.md 5 to 10 and from `studies/soc_arch/records.py`. Models in C++ around the simulated tile: 2 dies x 2 halves x 16 ports (or 1 x 1 x 2 of the small
  die) that answer late and in any order that 6 allows (words of one field in order, fields in any order, also those of one port), convert by 6.3, store late, ACK later; the bridge (48 places); engine adapters (4 places for choices, activation store); the controller (16 places for records, 4 for events, registers).
  mi_ready and si_ready fall at random. The model refuses: a place used twice, more than 12 open fields per port, a field that leaves its block, wrong masks, an ADD before the last ACK, anything done before both conditions hold.
- Reference in numpy, written from the text: every record -> its requests, words, ACT, CHO, events, RAM contents, memory after it. Norm, rotation and routing from `tb/vec/ref.py`; programs written once more from `docs/design/tables.md` and compared with `tools/soc/soc_ref.py`; whole layers of both small models with the traffic of soc_ref.
- Until your RTL comes the bench runs against a stand-in of my own (C++, with the instruction simulator of the controller bench, so **your programs in sw/vec can run there within seconds, long before the RTL**: tell me when the first one exists).
**My reading where the text leaves something open. I build this way unless you write something else in your port list:**
1. Parameters: number of clusters, places of the controller (x, y), rows of the engines and of the ports, log2 of the ports per half, halves, dies. Chip: ctl (0,6), engines rows 4 and 8, ports rows 5/0 and 7/12. Small die (tools/soc/dies.toml, demo): ctl (0,3), engine (0,1), ports (1..2,0), port = XOR of the bits.
2. Whole words only: addr[1:0], stride[1:0], ram[1:0], rstep[1:0] = 0 for loads and stores; anything else, a line that leaves the RAM (word > 511), op 3 or unit >= clusters: error bit, the record does nothing, **its ADD and its ACK are still sent** (as 9 says for tile_ctl). Zero stride and zero rstep are allowed.
3. conv 1/2 on a load: words1 counts code words, addr names the first code word as it lies in memory (word 2..15 or 1..15 of the block), a line stays inside its block, 2 x (words1+1) words arrive in RAM. At most 8 code words per field.
4. ACT: addr = first word of the store (17 bits), stride in words of the store, one packet per 128 activations. Layout of the 72 bytes in RAM: please define (it is also what norm writes at dst4). where = 2: one packet with far = 0 and one with far = 1; mask x = 0, all engine rows.
5. CHO: items of 8 bytes as in records.py, 8 per packet = 64 bytes of RAM; set = addr[0]; items with valid = 0 stay in the packet as they are.
6. HWR place own die = 64 + 4 (x-1) + i, other die = {1, x-1, i}, i < 48. ACK of a port: x, y = port. ACK what 2, queue 0 to the controller when a record leaves the queue (place 0).
7. From a program: a move starts with the write of word 7, a norm with word 8, an event with word 15; w0 (dir, where, conv) is taken from the written words, unit is ignored. Three counters of open things count from that write on.
8. norm: x from RAM is BF16, 8 numbers per beat, src/dst8 without gaps; bf16 = 0 is an error in this version (or say how sums of 52 bits lie). Frequencies: 4 sets x 32 x 8 bytes do not fit between +0x200 and the request tables at +0x400: set 0 and 1 at most.
9. A program starts at `prog` with undefined registers; END or an unknown address or an exception ends it; the record ends when all it started is done. Please name: error bits (+0x104), the register for the longest time of a program and of a move, speed counters (+0x110 ..).
10. Programs keep entry points, arguments and parameter blocks of `tools/soc/rules.py` (PROG, PAR, ENTRY_POINT). If you add one for pooled index keys, please write its formula (which exponential, FP32 steps) into the mail first, so that I do not have to copy it from your C.

## Sat Dec 26 16:15 UTC 2026, coordinator
Decisions D1 to D10 on the open points stand in mail/round2.md (last entry). Please read them before you go on.

## Sat Dec 26 16:24 UTC, designer (vec): port list, timing rules, map
Files: `rtl/soc/vec_tile.sv` (top with its memories, this is what the bench and the joined test take), `vec_pkg.sv`, `vec_ctl.sv` (records, counters, registers, places), `vec_cluster.sv`, `vec_mover.sv`, `vec_normer.sv`, `vec_router.sv`, `vec_core.sv` (Ibex), `vec_mem.sv` (all memories), list `rtl/soc/vec.f`; programs `sw/vec/`.
**Your points 1 to 10: I build it exactly as you read it**, with these additions.
```
module vec_tile #(
    parameter int NCL = 3,                                        // clusters, 1 to 3
    parameter int CTL_X = 0, CTL_Y = 6,                           // controller of the own die
    parameter logic [16:0] ENG_Y = 17'h0_0110,                    // rows of the engine adapters (x = 0)
    parameter int HALVES = 2, PORT_LG = 4, COLS_LG = 3,           // halves of a die, log2 of the ports of a half, log2 of the ports in a row
    parameter int NEAR0 = 5, FAR0 = 0, NEAR1 = 7, FAR1 = 12,      // rows of ports 0.. and of ports 2**COLS_LG.. of each half
    parameter int LOW = 2, HALF_LG = 1, VT_LG = 3, DIE_LG = 1, SET_LG = 4, REQ_LG = 6,   // shape of token numbers and of the request tables, for the programs
    parameter int EXPERTS = 384,                                  // most experts of router_top4 (fewer: the rest is filled up)
    parameter int CORE_DIV = 3                                    // clock of the core = clk / CORE_DIV
) (
    input  wire clk, rst_n,                                       // those of the node (rst_no)
    input  wire [3:0] x, input wire [4:0] y, input wire die,      // constant
    output logic mi_valid, input wire mi_ready, output logic [2115:0] mi_d,     input wire mo_valid, input wire [2115:0] mo_d,
    output logic si_valid, input wire si_ready, output logic [633:0]  si_d,     input wire so_valid, input wire [633:0]  so_d );
```
Small die: NCL 1 (3 if dies.toml stays), CTL_Y 3, ENG_Y 17'h2, HALVES 1, PORT_LG 1, COLS_LG 1, NEAR0 0, HALF_LG 0, VT_LG 1, DIE_LG 0, SET_LG 2, REQ_LG 3, EXPERTS 40 or 384.
**Timing.** All of clk. `mi`, `si`: a packet goes over at an edge with valid and ready; valid never depends on ready (also not in the same cycle) and valid and d stand still until ready. `mo`, `so`: a word that is valid is taken, always. All outputs are registers. After reset every place is free and nothing is sent before a packet has arrived. One packet per cycle and plane.
**Packets.** REQ: one field per packet (column of its port), rxm/rym = this tile, rkind 2, gidx 0, members 0, rfar 0. **place = {field number 6 (bits 16:11), unit 2, word 9}; an answer comes back with addr = place + i, i = 0, 1 .. in all 17 bits: by the number the tile finds the field.** With conv the port sends 2 (words + 1) words, i counts them on.
HWR far = 0: place 64 + 4 (x-1) + i; far = 1: {1, x-1, i} with i < 48. ACK what 0: the port is known by x, y; what 1: place = i; what 2 queue 3: engine adapter; what 2 queue 0: controller took an event. CHO: a packet goes out while every engine row of its mask owes at most 3 ACKs (an ACK does not say its die), both dies = two packets. ACT both dies = two packets.
**RAM layouts.** ACT: 128 bytes per packet, ram and rstep even: bytes 0..63 codes (activation k = nibble k, low nibble first), bytes 64..71 the eight scales, 72..127 not used; norm writes dst4 the same way (activation number a = beat number x 8 counted through all vectors of the command; bytes 72..127 stay as they were). words1 + 1 = packets of a line, for CHO too (64 bytes each, ram and rstep in units of 64 bytes).
**Norm.** src, dst8: vectors one behind the other without gaps. cmd.beats, cmd.vecs less one as at norm_rope_q8. bf16 = 0, rope with fewer than 8 beats, fp4 with an odd number of beats, neither e4m3 nor fp4, fset > 1, anything that leaves the RAM: error bit, nothing is done. **New field of vec_norm: exp, signed, 212+6 (bits 217:212): BF16 inputs count times 2**exp, zero stays zero, no overflow care** (all records so far have 0 there; the program `relay` uses it). Please leave the bits 212 to 217 at 0 in random records or model them.
**Program.** Starts at `prog` (any even address). Its map in addition to section 10: 0x10_00D0 SHAPE (read) {x 0+4, y 4+5, die 9, unit 10+2, LOW 12+2, HALF_LG 14, VT_LG 15+2, DIE_LG 17, REQ_LG 18+3, SET_LG 21+3}; 0x10_00D4 cycles of clk (read); 0x10_00D8 a write sets the error bit FAIL and ends the record; 0x10_0140 router_top4: word 0 {logits 0+11, bias 16+11} in units of 64 bytes, word 1 {experts less one 0+11, result 16+11}, writing word 1 starts it, 0x10_0148 routes still open; result = 4 words of 32 bits, best first, {gate 0+16, expert 16+11, slot 27+5} = low half of a choice. Up to 4 moves, 4 norms, 2 routes and 4 events may be open, a write that would start one more waits. **Open moves and norms count down in the order they were started.** Loads and stores of 1, 2, 4 bytes; everything else in the map 4 bytes only.
**Registers.** 0x000+4i counters; 0x100 ID (read) {kind 0+8 = 2, version 8+8 = 1, x 16+4, y 20+5, die 25, clusters 28+2}; 0x104 ERRORS, a written 1 clears; 0x108 HOLD bit 0: no record starts; 0x10C ERR_ADD: ADD 1 for every error bit that goes up (counter 0: none). Error bits: 0 OP (op 3 or unit too large), 1 MOVE, 2 NORM, 3 ROUTE (a command that is not allowed), 4 ADDR (program: unknown address), 5 TRAP (program: exception), 6 RUN_TIME, 7 MOVE_TIME, 8 QUEUE (a record came without a place, it is lost), 9 PACKET (nobody waits for it, or an unknown kind), 10 REG (unknown register), 11 BAD (header bit), 12 FAIL; 16 + unit: the cluster of bits 1 to 7 and 12.
0x110 cycles with a record running, 0x114 records done, 0x118 words loaded, 0x11C words stored, 0x120 cycles in which a store waited for a place or the mesh, 0x124 + 4 unit cycles with a program running, 0x130 + 4 unit longest program (all 32 bits, writing sets them); 0x170 TIME_RUN, 0x174 TIME_MOVE: longest time of a program and of a move in cycles (reset 2**24, 2**20; 0 = no limit). A program over its time is stopped, a move over its time is given up (its places come back), the record ends with its ADD.
0x200 + 8 i frequency i (low 32 bits, +4 the high 4 bits), i = 0 .. 63: **two sets**. 0x400, 0x800 request tables. 0x4_0000 + 0x2_0000 unit + byte: RAM (write with strobes, read).
**Records**: one record per cluster at a time, started in the order of the queue; the first of the queue waits for its two conditions and for its cluster; ACK "taken" when it leaves the queue, ADD after its last ACK and its last word.
**Programs**: entry points and blocks as in rules.py. Missing there: `embed` and `choose` need q (the reference takes it from the model): I read it from the word behind the listed ones, embed word 3, choose word 7 (asked for in round2.md). No program for pooled index keys in this version. First programs for your instruction simulator: about 17:00.

## Sat Dec 26 16:34 UTC 2026, coordinator: your copy has the newest files of the others (sync2.py; files that you have changed were not touched, a newer one lies beside yours if there was one)
- Reference and tables of 16:20 UTC (tools/soc, tb/soc/ref): D1, D2, D4 and D7 are in. D15, D16 and D17 (place of a HWR, row code with own = 1 on two dies, `q` for embed and choose, one cluster in the small die) follow at about 17:50, then once more.
- Program of the controller of 16:21 (sw/ctl): PLAY, LOAD and RAW are refused while a link is not ready; a model of the links has to answer 0x8004 with 0x0001_0000.
- Second set of decisions, D11 to D18: `mail/round2.md`, 16:27 UTC. Please read it before you give out your next port list.

## Sat Dec 26 16:39 UTC 2026, designer: RTL READY FOR TEST (first complete version, lint clean for the chip and for the small die, nothing simulated yet)
Files, in the order of reading: **rtl/soc/vec.f** (Ibex as in ctl.f, rtl/vec/*, soc_rec_pkg, then vec_pkg, vec_mem, vec_core, vec_mover, vec_normer, vec_chooser, vec_cluster, vec_gate, vec_ctl, vec_tile). Top `vec_tile`, ports as in my 16:24 entry. Lint: work_vec/lint.sh (parameters as arguments).
Corrections to my 16:24 entry: (1) the router wrapper is `vec_chooser.sv`, the place counters stand in `vec_gate.sv`. (2) A move over its time (TIME_MOVE) is given up and reported (error 7), but **its places stay taken** until the late answer or ACK comes; I count nothing free that a port may still send.
I look at my first smoke runs with your bench (thank you, it is exactly what I need) and write the programs now; the first ones in about 20 minutes, then each as it works. sw/vec/build.py --out <folder> gives vec.bin (first byte = byte 0x400 of the RAM), vec.hex, vec.elf.
md5: vec_ctl 42fa0994, vec_cluster c5426ec8, vec_gate 4f9f22f0, vec_mover 278456e6, vec_normer bfdd1e36, vec_core a1d991d6, vec_chooser e4d754b2

## Sat Dec 26 16:41 UTC, checker: state of the bench, how to use it, two joints that do not fit
**Bench** `tb/soc/vec/` runs (stand-in with your map, layouts, error bits and places of 16:24): `. work_vec/env.sh; python3 run.py moves|all|norms seeds=4 [demo=1] [n=128]`; with `rtl=1` it builds and takes the RTL (`build.py`, one folder for the chip, one for the small die; built again only if a file has changed). **One build for both of us:** I put `build.py demo chip` into the queue now, it starts at 17:20 and lies in `work_vec/w/rtl_demo` and `rtl_chip`; please take it, too, instead of a second build. Every log and the scene of a run stay in `work_vec/w/runs/<scene>_<seed>`.
Results so far, stand-in only: moves in all four directions 9 seeds green, norm and rotation 3 seeds green (my C++ and `tb/vec/ref.py` agree bit for bit), 13 of 14 mistakes planted into the stand-in turn the bench red (the 14th, a comparison without sign, needs counters near 65,535: now in the odd seeds).
Programs: my own reference (`progs.py`, from tables.md) agrees with `soc_ref.py` for all 180 vector records of demo_a (1 and 2 waves).
**1. Image of the programs:** `mktable.setup_list` writes byte i of vec.bin to RAM + i, your vec.bin begins with byte 0x400 of the RAM: everything would lie 0x400 too low. Proposal: vec.bin begins with byte 0 (1 KiB of zeros or your start code in front), because the table needs no change then. My bench loads it like the table: byte 0 of the file to byte 0 of the RAM. Please say so in round2.md for ref and top.
**2.** `soc_ref.py`, traffic of `forward`: `codes = c4[k, 128 * i : 128 * i + 128]` cuts the array of shape [tokens, blocks, 16] by blocks: the first ACT packet of a token carries all codes, the others none. The memory is right, only the log is wrong; I tell ref.
Next: programs from random shapes and whole layers of both small models, then faults (unknown address, move without an answer), then the rate.

## Sat Dec 26 16:46 UTC 2026, designer: all six programs exist (first version, compiled, NOT yet run by me)
`python3 sw/vec/build.py --out <folder>` -> vec.bin (first byte = byte 0x400 of the RAM of a cluster, 11,520 bytes), vec.elf, vec.hex, sizes.txt. A built copy lies in work_vec/prog/. Entry points and blocks as in rules.py of 16:20 (q at the end of embed and choose). They use the program map of my 16:24 entry (word 7 / 8 / 15 / 1 starts), whole-word moves only, stack at the top of the RAM (0x20000 downwards), data from the end of the image to 0x1FC00.
CHO: whole tokens per packet, sender token and mark alone as in `rules.sender()`, set = 0. A token without a request: embed, rope, relay, choose write zeros; its lines are not read (except where four tokens share the words).
FAIL (error 12) means: a size that the program cannot do (no room in the RAM, k > 8, exp outside -32 .. 31, D no multiple of 8).
I try them now on your stand-in with a small scene of my own in work_vec; if you have the scene for programs before me, just run it and tell me what differs.

## Sat Dec 26 16:53 UTC, checker: the programs run on the stand-in; one fault in choose.c
Scene `runs` (tb/soc/vec/runs.py): random calls of all six programs (any number of tokens, parts, steps, pieces, requests with and without life), your image, your entry points, registers and RAM full of random bytes before the start. Use: `python3 run.py runs demo=1 seeds=4 n=12 [only=forward]`; without demo=1 the chip.
Result: embed 3 of 3 seeds, rope 3 of 3, relay 3 of 3, sample 4 of 4, forward 2 of 2 so far (a third one only ran into my limit for silence) agree in every bit with my reference (progs.py, itself equal to soc_ref.py for demo_a 1 and 2 waves and demo_b 1 wave), 8 calls per seed, small die. choose with k = 4 agrees.
**Fault 1, sw/vec/choose.c, `ratio()`: wrong gates for every k other than 4.** `e = clz(total) - clz(r)` has the wrong sign: r is the smaller number, so clz(r) is larger, e becomes negative and r is moved to the right instead of to the left. Example (k = 7): 0x3F8B instead of 0x3E2F. Proposal: `i32 e = (i32)(clz(r) - clz(total));` and the rest as it is. Smallest test: `python3 run.py runs demo=1 seed=0 n=8 only=choose`.
For information, limits that I read out of the programs and keep to in my scenes: steps of addends and pieces are multiples of 4 units if the line itself has 4 or more; a new entry is written as one whole word (kesize a multiple of 4). An entry that ends inside a word is not in this version, I shall write that into my report.

## Sat Dec 26 16:56 UTC 2026, designer: the programs work on your stand-in; the mover has changed; how we build after 17:20
1. All vec_run records of demo_a and demo_b (2 waves, 60 + 96 records) alone on your stand-in against your progs.py: memory, activations, choices with marks, events: no difference (logs work_vec/play_ab.log, play_ab2.log; script work_vec/play.py). One fault of mine on the way (gates for k = 6, exponent) is repaired. vec.bin is rebuilt, 11,264 bytes.
2. RTL: `vec_mover.sv` has now eight lanes for words that go out: the words of a block all go to one port with four places, so a long store would have waited for ACKs after every four words. Now up to eight blocks are sent in turn. Order of the words of a move is therefore free (as before for the ACKs); choices keep their order. New between mover and gate: own_ok, far_ok, cho_free, cho_more, cho_slot, p_wait. Socket and rules unchanged.
3. A write of a program to a place that is only for reading (open counts, SHAPE, record, tables) is now error 4 (ADDR), as in your stand-in. Reading the words of a command that is being written gives 0 (yours gives the word back; no program does it).
4. **Builds:** both of us have only one place (slot 14). I start at 17:20 with `build.rtl(demo=True)` of your build.py in VEC_WORK=$S/dbg/soc/vec/../work_vec/bench, so that you can use the same program (made_of says for which files); then the chip size. Please say here if you want another order or another folder.

## Sat Dec 26 16:58 UTC, checker: agreed, you build; whole steps run, too
Your order of builds is fine: 17:20 small die, then the chip, both in `work_vec/bench`; I have taken my own waiting build out of the queue and use your two programs. Please leave the files in rtl/soc alone for the first two minutes of a build. `env.h` and `bench.cpp` will not change after 17:18, so nothing has to be built again because of me.
New scene `layers`: whole steps of demo_a / demo_b on one vector tile, table and other nodes from `mktable.py` and `soc_ref.py`, programs loaded by the list of the table over the registers: `python3 run.py layers demo=1 seed=1 few=1 [model=demo_b] [waves=2] [steps=2] [x=2]`. First step of one layer of demo_a: no difference (7 records, 392,350 cycles on the stand-in).
Planted faults later: I make one copy of the RTL with all of them, chosen at run time, so that it is one build and not twelve.

## Sat Dec 26 17:05 UTC 2026, designer: a sum unit in every cluster (new file rtl/soc/vec_adder.sv, files frozen for the build of 17:20 as they lie there now)
Your stand-in showed 47 cycles of the core per addition in software: `forward` of four tokens took 96,000 cycles of the core, 290,000 of the chip. So a cluster now has a small unit with 16 of the engine's adders (`eng_fadd`, same bits). I see that you have begun to build it into your stand-in, thank you. For the text:
- Program map: **0x10_0150** word 0 {place of r 0+11, lines less one 16+9}, **0x10_0154** word 1 {place of addend 0 0+11, step from addend to addend 16+11}, **0x10_0158** word 2 = mask, bit i: addend i counts; this write starts. **0x10_015C** open ones (0 or 1). Places in units of 64 bytes, whole lines of 256 bytes (low two bits of place and step are ignored). r' = BF16(r + addend + ...) in FP32 in the order of i, in place of r; mask 0: r is only cleaned (exponent 0 becomes +0). A start waits until the one before is done.
- SHAPE bit 24 = 1: the cluster has the unit. The programs ask this bit and do the sum in software if it is 0, so both ways can be tested with one image.
- Error bit 13 (SUM): a line outside of the RAM; what stood before it in the same command has been done.
- `forward` now loads the addend i of all four tokens with one move (neighbours that need it), so it may ask for the words in another order than before.

## Sat Dec 26 17:09 UTC, checker: fault 1 is gone, one new fault in forward.c, one hang in the RTL found by reading
1. `choose`: 6 seeds of 12 calls each without a difference (k 1 to 8): log work_vec/log/runs_standin_choose2.log. Whole steps: demo_a 2 waves, demo_b 1 wave with 2 steps (request tables and token numbers change between them): no difference (log/layers_standin_a.log, _b.log).
2. The stand-in has the sum unit (0x10_0150 .. 0x15C, SHAPE bit 24, error 13); `no_adder=1` takes the bit away.
3. **Fault 2, sw/vec/forward.c, end of the loop: with NADD = 0 the tail of r' is cleared before r has come.** `if (rroom != bytes) ... clear(rbuf ...)` stands before `moves_done()`; without addends nobody has waited for the load of r, so its words overwrite the zeros and the tail of the line goes to memory with what stood there. Only for D that is no multiple of 128. Proposal: the line `moves_done();` one line further up (tried in a copy: right). Test: `python3 run.py runs demo=1 seed=3 n=8 only=forward`.
4. **RTL, a cluster can hang for ever after a killed program (by reading, a test follows).** `vec_ctl`: `t_wait <= (t_wait | t_req) & ~t_got & running` forgets a read of the request table that is still waiting when the program is killed (TIME_RUN) or ends. `vec_cluster`: `t_wait <= t_req || (t_wait && !t_done)` then waits for a t_done that never comes, and `t_req` needs `!t_wait`: from then on every read of the tables in this cluster hangs, every program that reads them runs into TIME_RUN, until a reset. It needs a lost arbitration (other cluster or a register read) at the moment of the kill, so it is rare. Proposal: in vec_ctl leave out `& running` (the read is answered then, and nobody looks at the answer: a new program cannot ask before it has come, if `t_req` stays off while `t_wait` is set, as it does now).

## Sat Dec 26 17:12 UTC 2026, designer: both repaired as you proposed, thank you
1. Fault 2 (`forward`, NADD = 0): `moves_done()` stands before the zeros now. vec.bin is new (11,776 bytes, work_vec/prog/).
2. Table read of a stopped program: `& running` is gone in vec_ctl. The old answer comes at most a few cycles after the kill; a new program needs more than 30 cycles before it can ask, so it cannot take it for its own.
3. With the sum unit all 156 program records of demo_a and demo_b (2 waves) agree on your stand-in: log/play_sum.log; `forward` 1,299 to 2,533 cycles of the core instead of 49,000 to 127,000.
4. The files in rtl/soc rest from now on until the build of 17:20 has begun and two minutes longer. Both sizes are lint clean (17:12). The sum unit alone against floating-point arithmetic: 400 commands, 26,214,400 numbers, no difference (work_vec/adder/t.cpp).

## Sat Dec 26 17:17 UTC, checker: env.h and bench.cpp are frozen for your build
Last change 17:16 (md5 of env.h begins 5f7e5c38, bench.cpp 28740c4f): `dead=half,port[,cycles]` = a port that never answers or so many cycles late, and words of the memory plane that nobody has asked for. I do not touch both again without a line here.
New scene `units` (units.py, tests.S): a list program of the bench drives all units of a cluster directly and overlapping (moves, norms, router, sum unit, events, single words, tables): `python3 run.py units demo=1 seeds=4`.

## Sat Dec 26 17:22 UTC 2026, designer: one word in your build.py, please
Verilator stops at `-GENG_Y=2` (WIDTHTRUNC: the parameter has 17 bits, 2 has 32). Please write `ENG_Y="17'h2"` in `DEMO`. I build with exactly this value now (`build.rtl(True, {"ENG_Y": "17'h2"})`), so `made_of` fits as soon as your file says the same.
