# The controller: RISC-V core, packet interface, registers of the DMA, firmware

One controller stands in the middle of the west edge of every compute die, node (0, 6), and the same core without the packet interface stands in every base die. It plays the step tables, drives the DMA, looks after the flash, loads models and reports faults. The data path never waits for it.
What it is told to do stands in [soc.md](soc.md), sections 8, 12, 13; this page says how it is built and what a program sees.

| File | What it is |
|---|---|
| `rtl/soc/ctl_core.sv` | core, debug module, memories' ports, timer, system registers, watchdog, register bus; `PKT` = 1 with packet interface, 0 without |
| `rtl/soc/ctl_uart.sv`, `rtl/soc/ctl_sync.sv` | serial line; two registers for levels from another clock |
| `rtl/soc/pkt_if.sv` | packets: send with places and masks, events, counters, window into HBM, registers of the nodes |
| `rtl/soc/reg_cdc.sv` | register bus into another clock |
| `rtl/soc/dma_regs.sv` | copy commands for up to 32 channels, answers, errors, window, share; clock of the strips |
| `rtl/soc/csr_chain.sv` | register bus -> register chain of the 16 flash links of a stack (`npu_link_host`) |
| `rtl/soc/ctl_tile.sv` | all of it together with the memories: the tile of the compute die |
| `rtl/soc/ctl.f` | the files in the order in which they have to be read, with those of the open cores |
| `third_party/ibex`, `third_party/riscv-dbg` | open cores, taken as they are; changes stand in their README |
| `sw/ctl/` | boot ROM and firmware, C without libraries |

## 1. Core

Ibex, RV32IMC with the bit instructions Zba, Zbb, Zbs and the short ones Zcb, Zcmp; machine mode only; no cache, no PMP, no second core in step. **The core itself stays as its makers have verified it; it is fitted to the clock by its own parameters only**, in `ctl_core.sv`, the same for both dies: `RV32M = RV32MFast` (a product takes 3 cycles, its upper half 4), `BranchTargetALU = 0` and `WritebackStage = 0` (two cycles of pipeline; every load, every store and every branch that is taken costs one cycle more than with the longer pipeline). Without these settings the clock was 392 MHz, with them it is 600 MHz between registers (typical corner, after the clock tree; the slow corner stays at 400 MHz, chapter 13); they cost 14 to 17 cycles more per record of a step table (chapter 13). One hardware breakpoint. Vectors stand at `mtvec`, always vectored, on a border of 256 bytes.
The first instruction stands at 0x0200_0080. **The program has to set bit 3 of CSR 0x744 (`mnstatus.NMIE`) once, before that the core takes no interrupt at all** (this version of Ibex has the resumable NMI of RISC-V). The number of the die is `mhartid`.
**Never `BranchTargetALU = 0` together with `WritebackStage = 1`:** `ibex_id_stage.sv`, line 790 to 793, stores the decision for a branch although the branch still waits behind an open load or store, so the jump goes out too early and to a wrong address. `run_isa.py BT=0 WB=1` sees it with every seed whose memory does not always answer at once (8 of 12). `ctl_core.sv` refuses this pair itself when it is built (`BRANCH_ADDER`, `WRITE_BACK`, an error at elaboration), so nobody can turn one of the two back on alone. The pairs 0, 0 (used here) and 1, 1 have passed the same test; 1, 0 has only been read by the linter.

Every access ends. A place that does not exist answers at once with a bus error (exception 5 or 7, 1 for a fetch). Registers take whole words only: a byte or half-word write to one is a bus error and changes nothing; exceptions are the RAM, UART DATA (byte 0), the window into HBM, the registers of the nodes and the register bus, which pass the strobes on. Reads may have any width.
A load or store that crosses a border of 4 bytes becomes two accesses; the second one is made even if the first ends with a bus error, so half of such a store can arrive although the program gets the exception.
One data access is open at a time. RAM: one access per cycle. Registers: the answer comes in the cycle after the request. A fetch and an access of the data side to the same bank of the RAM: data first, the fetch one cycle later.

Restart of the core alone (SYS RESTART, or `ndmreset` of the debugger): only the core starts again. Pins of the base dies, places, counters, watchdog limit, an open access on the register bus: all stay. An answer that comes for the core before the restart is thrown away.

## 2. Address map

These addresses belong to a core with `RV32MFast`, `BranchTargetALU = 0`, `WritebackStage = 0` (chapter 1); 0 and 1 for the last two together are forbidden. A program needs to know it only for its times: a load, a store and a taken branch cost one cycle more than in Ibex's own tables.

| From | Size | What |
|---|---|---|
| 0x0000_0100 | to 0x0FFF | debug memory (0x0000 to 0x00FF is empty on purpose: a null pointer is a fault) |
| 0x0200_0000 | 4 KiB | boot ROM |
| 0x0204_0000 | 64 KiB | timer |
| 0x0300_0000 | 4 KiB | system registers, pins of the base dies |
| 0x0300_1000 | 4 KiB | serial line |
| 0x1000_0000 | 128 KiB | RAM, 4 banks of 32 KiB |
| 0x2000_0000 | 4 KiB | packet interface (`PKT` = 1 only, like the next three) |
| 0x2300_0000 | 256 B | 64 counters |
| 0x3000_0000 | 16 MiB | register bus: [23:20] slot 0 = `dma_regs`, 1 and 2 = flash links of stack 0 and 1, 15 = image store of the base die |
| 0x4000_0000 | 1 GiB | registers of the nodes: [29] die, [28:25] x, [24:20] y, [19:0] offset. Reads: own die only |
| 0x8000_0000 | 2 GiB | window into HBM, which part says WINDOW |

"W1C": writing a 1 clears the bit. Reset value 0 where nothing else is said. All other offsets: bus error.

### Timer, 0x0204_0000
| Offset | Name | |
|---|---|---|
| 0x0000 | MSIP | [0] interrupt 3 (soft) |
| 0x4000, 0x4004 | MTIMECMP | low, high word; reset all ones; interrupt 7 while MTIME >= MTIMECMP |
| 0xBFF8, 0xBFFC | MTIME | low, high word; counts cycles of the controller; can be written |

### System, 0x0300_0000
| Offset | Name | |
|---|---|---|
| 0x000 | ID | 0x43544C01, read only |
| 0x004 | CONF | read only: [31:16] straps ([19:16] way to start, [20] die), [12:8] log2 of the RAM's bytes, [7:4] base dies, [0] packet interface |
| 0x008 | SCRATCH | 32 free bits, only reset by the reset of the chip |
| 0x00C | RESTART | writing 1 starts the core again; reads [8] the program did it, [9] the debugger did it, both W1C |
| 0x010 | WD_LIMIT | cycles of the watchdog, reset `WD_START` (2**26 = 0.13 s); 0 switches it off; a write starts the count again |
| 0x014 | WD_FEED | writing 0x600D starts the count again; reads the count |
| 0x018 | WD_STATE | W1C: [0] the limit has passed once: NMI while this stands; [1] it has passed again with [0] still set: output `hang` |
| 0x01C | IRQ | read only: [14:0] fast lines, [16] serial line, [17] timer, [18] soft |
| 0x040 + 0x10 s | PIN_OUT | outputs to base die s: [0] resetsb_n, [1] resetbd_n, [2] reference clock on, [7:4] straps, [10:8] chip number |
| 0x044 + 0x10 s | PIN_IN | [0] READY, [1] CATTRIP, [3:2] temperature (0 normal, 1 light, 2 severe, 3 shutdown); W1C and kept: [16] CATTRIP was seen, [17] READY has fallen, [19:18] highest temperature seen (writing a 1 to [18] sets it to the present one) |
| 0x048 + 0x10 s | PIN_IRQ | [1:0] interrupt F5 while the temperature is at least this (0: never), [2] F5 while "CATTRIP was seen", [3] F4 while "READY has fallen" |

`hang` also goes up when the core meets a fault inside its fault handler (double fault); it falls with the restart of the core.

### Serial line, 0x0300_1000
| Offset | Name | |
|---|---|---|
| 0x0 | DATA | write: byte to send, 16 places; read: [7:0] oldest byte received, [31] it is valid, reading takes it out, 8 places |
| 0x4 | STATE | [0] a byte has come, [1] room for one more to send, [2] everything is sent; W1C: [8] byte lost on the way in, [9] on the way out, [10] wrong stop bit |
| 0x8 | DIV | [15:0] cycles per bit, reset `UART_DIV` (4,340: 115,200 baud at 500 MHz), at least 4 |
| 0xC | IRQ | [0] interrupt 11 while a byte has come, [1] while there is room |

A byte written without room is lost and its bit is set; the core never waits here.

### Packet interface, 0x2000_0000
| Offset | Name | |
|---|---|---|
| 0x000 to 0x03C | TX | 16 data words of the packet to send |
| 0x040, 0x044 | TX_EXTRA | its extra 64 bits (REG: x, y, far and strobes; HWQ: only [1:0] quarter, the circuit fills in the rest) |
| 0x048 | TX_XM | [9:0] columns, [31] far = the nodes of the other die |
| 0x04C | TX_YM | [16:0] rows |
| 0x050 | SEND | write only, {kind [31:28], addr [24:0]}: sends TX. Waits until every target has a place |
| 0x054 | TX_STATE | read only: [2:0] a record to queue 0, 1, 2 of the nodes in the masks would go at once; [4] 64 bytes to HBM would go at once; [8] the last packet has not left yet |
| 0x080 to 0x0BC | RX | 16 data words of the oldest event, 0 if there is none |
| 0x0C0, 0x0C4 | RX_EXTRA | its extra bits |
| 0x0C8 | RX_HEAD | [31:28] kind, [24:0] addr |
| 0x0CC | RX_COUNT | events that wait, 0 to 64; writing anything takes the oldest out and gives its place back to the sender (an ACK to the node in its word 0) |
| 0x0D0 | WINDOW | {die [7], half [6], address bits [30:25] of the 64-byte units}: which 2 GiB of HBM the window shows |
| 0x0D4 | AHEAD | [2:0] lines of 256 bytes that are read ahead of the one in use |
| 0x0D8 | SYNC | writing [0]: wait until every store to the window has arrived in HBM; [1]: forget all lines that were read (after somebody else has written); [2]: give up writes that nobody has acknowledged (a port is dead; only for clearing up). With [0] the lines are forgotten once, when all stores have arrived |
| 0x0DC | TAKE | writing an address of the window copies its 64 bytes into TX 0 to 15 at once |
| 0x0E0 | WATCH | [5:0] counter, [21:6] value, [31] on: interrupt F8 while the counter has reached the value ((counter - value) mod 2**16 < 2**15) |
| 0x0E4 | ERROR | W1C, interrupt F9 while not 0: [0] packet of a kind that does not belong here, [1] event without a place (the sender did not count), [2] place given back that nobody had taken, [3] SEND not allowed, [4] SEND, [5] register of a node, [6] window: waited too long |
| 0x0E8 | ROOMQ | [1:0] queue whose "would go at once" is interrupt F0, 3 = none (reset value) |
| 0x800 + 4 {y [10:6], x [5:2]} | PLACES | free places of node (x, y): queue 0 [4:0], 1 [12:8], 2 [20:16]. Writable by bytes, for start and faults only |

Places after a reset: attention tiles 4, vector tiles 16, engine adapters 4, 4 and 1, controller of the other die 8 (shown at the own node). A place is taken in the cycle in which the packet enters the output register and is free in the cycle after its ACK came in.
**SEND**: allowed are records (REC, addr = queue), ADD, REG with operation write, and 64 bytes to HBM (HWQ, one port). Anything else, a mask without a node, a node that does not exist or that takes no records: bus error, nothing is sent, ERROR [3]. REQ and reads of registers are made by the circuit itself. While SEND waits the core takes no interrupt (a store is under way):
a program asks TX_STATE first and sleeps with F0. After `SEND_LIMIT` cycles (2**20) the wait ends with a bus error, ERROR [4].

Counters, 0x2300_0000 + 4 k: 16 bits, k = 0 is always 0. ADD packets add to them; a write sets one. An ADD that arrives in the very cycle of the write is lost, so a program writes a counter only while nobody can still add to it.
Registers of the nodes: a write is given away (it waits only while the one before it has not left), a read waits for its answer, at most `READ_LIMIT` cycles (2**16), then bus error and ERROR [5]; an answer that comes later is thrown away.
Window into HBM: 16 lines of 256 bytes are kept for reads, line = address bits [11:8]. Stores are gathered in one line of 64 bytes, which leaves when it is full, when a store goes to another line, when a load wants the same 256 bytes, or on SYNC; bytes that are missing are read first. Loads always see the stores before them.
A line that another node has written since it was read is old: SYNC [1]. A load that gets no answer ends after `READ_LIMIT` cycles with a bus error, ERROR [6]; its line is free again, an answer that comes later is known by its tag and thrown away (a request that has not even left the controller keeps its line until its answer comes). A store whose line has to be completed first and gets no answer gives the bytes up in the same way. SYNC and TAKE end after the same limit with the bus error alone, without a bit in ERROR.

### Registers of the DMA, 0x3000_0000 (`dma_regs`, clock of the strips)
| Offset | Name | |
|---|---|---|
| 0x00 | ID | 0x444D4101, read only; 0x04 reads {commands per channel [15:8], channels [7:0]} |
| 0x08 | IRQ_EN | [0] an answer waits, [1] an error waits, [2] an answer or error was lost, [3] window 0 has shut, [4] window 1 has shut |
| 0x0C | STATE | [0] an answer waits, [1] an error waits, [2] LOST is not 0, [4:3] window has shut since it was opened (W1C) |
| 0x10 | SHARE | [7:0] part of the read places that copies may take beside the weights while the window is shut; to all channels |
| 0x14 | CMD_PAGE | [21:0] page, [23:22] lane, [24] write (HBM -> flash), [25] list, [26] only in the window |
| 0x18 | CMD_WORD | [24:0] first word of 2,048 bits in HBM, or place of the list |
| 0x1C | CMD_TAG | [15:0] number of pages, [23:16] tag |
| 0x20 | GO | write: channels that get this command, bit c = channel c; a channel without room (4 commands whose answer nobody has read from DONE) is left out, see REFUSED, and so are all of them while the command before still waits for a channel. The fields stay, GO can be repeated. Read: channels that can take a command now |
| 0x24 | REFUSED | W1C: channels that were named in GO and had no room |
| 0x28 | BUSY | read only: channels with commands that are not answered |
| 0x2C | DONE | read: oldest answer and takes it out: [31] valid, [20:16] channel, [15:8] tag, [3:0] err |
| 0x30 | ERR_PAGE | read only: oldest error: [31] valid, [21:0] page, [23:22] lane |
| 0x34 | ERR_CODE | read: its [20:16] channel and [3:0] code, and takes it out |
| 0x38 | LOST | W1C: channels whose errors did not all find a place |
| 0x50, 0x54, 0x58 | T_PROG, T_ERASE, T_READ | [15:0] units of 64 cycles: a program, an erase before page 0, an order to read in the window may start only if the window stays open for longer; reset 1,266 (75 us, 4,000 cycles for the way there and one read of the flash), 46,875 (3 ms), 0 |
| 0x5C | OPEN | [7:0] pages sent to the flash and not answered per channel, reset 64 |
| 0x60, 0x64 | LO, HI | [24:0] copies and lists may touch the words LO <= word < HI of every port; reset 0, 0 = nothing is allowed |
| 0x68 | ERASES | [7:0] pages 0 that may be under way at a time in one channel; reset 16 = what the base die lets erase at a time (WRCFG [23:16]). One more would wait in there for a whole erase and end behind the window |
| 0x40, 0x44 | WIN_OPEN | window of stack 0 (channels 0 to 15), stack 1: writing n opens it for n cycles, 0 shuts it at once; reads the cycles that are left |

### Flash links, 0x3010_0000 and 0x3020_0000 (`csr_chain`)
[19:16] channel, [15:0] address in the link of that channel (`npu_link_host`): 0x8000 and more = `npu_link_csr`, 0x4000 and more = `npu_link_events`. Whole words. An access takes one trip through the chain of the stack.

### Interrupts
| Number | Line | Cause |
|---|---|---|
| 3, 7, 11 | soft, timer, serial line | |
| 16 + 0 | F0 | a record would find places now (ROOMQ) |
| 16 + 2, 3 | F2, F3 | flash links of stack 0, 1: page lost, link down, interrupt of the base die |
| 16 + 4, 5 | F4, F5 | READY of a base die has fallen; heat |
| 16 + 6 | F6 | `dma_regs`: a copy command is answered, an error, a window has shut |
| 16 + 7, 8, 9 | F7, F8, F9 | event waits; counter has reached its value; error of the packet interface |
| 16 + 1, 10 to 14 | | free inputs of `ctl_core` (in soc.md: 1 engine waits for a record, 10 HBM) |
| 31 | NMI | watchdog |

All of them are levels: they fall when their cause is gone.

## 3. Start

The boot ROM (4 KiB) has no variables, says one line over the serial line, brings the program into the RAM, checks it and starts it. The straps CONF [19:16] say where the program comes from:

| Way | |
|---|---|
| 0 | somebody else puts it into the RAM (debugger, or a loader over the serial line) and writes 0x600DB007 into SCRATCH; the ROM waits for ever and feeds the watchdog |
| 1 | it stands in the RAM already |
| 2 | HBM: own die, half 0, address 0 (compute die only) |
| 3 | register bus, slot 15 (0x30F0_0000): a store of the base die |

A program begins with its 32 vectors; its head stands 128 bytes behind the start: magic 0x4C54434F, length in bytes, sum, address of the first instruction, version. The sum: s = rol(s xor w, 5) x 0x9E3779B1 over all words, the sum itself as 0; one wrong word always changes it. A program that is not whole is not started: the ROM says why, stops feeding the watchdog, so that `hang` goes up after two limits (0.27 s), and waits for a loader as in way 0. A fault inside the ROM ends the same way.

`sw/ctl/build.py` makes `rom.hex`, `ctl.bin` and `ctl.hex` with the installed clang and lld (`--target=riscv32`), without a library and with all warnings as errors. **It is one program for every model; what differs between models is the step table.** `-D BLOCK_PAGES=64 --out <folder>` makes a program for a bench with small blocks.

## 4. How the host talks to the program: the box

The last KiB of the RAM, 0x1001_FC00, `sw/ctl/box.h`. The host reaches it with the debugger today (a path for the PCIe side comes with step 11 of soc.md). A command: write ARG 0 to 3, then CMD, then ring (write 1 to MSIP; without it the program looks once in a millisecond). The program sets CMD to 0 when it takes the command; when it is over it writes RESULT, STATE and, last, one more in DONE. If AUTORUN holds 0x4F545541 when the program starts, it takes the command that stands in CMD.

| CMD | Arguments | |
|---|---|---|
| 1 PLAY | table (address in the window), WINDOW, steps (0: until STOP), [0] flash care | plays a step table |
| 2 LOAD | list of copies (address), WINDOW, how many | long copies between HBM and flash, both ways: a model, pinned experts |
| 3 FLASH_UP | mask of stacks | starts the base dies and their links; before PLAY, LOAD and RAW, and again after a link was lost (chapter 5) |
| 4 WANT | channel, block | write this block again, as if the flash had asked for it |
| 5 RAW | address, WINDOW, how many | sends packets as they stand there |
| 6 RESET | | restart of the core |

| Offset | Word | Offset | Word |
|---|---|---|---|
| 0x00 | 0x31584F42 when the program runs | 0x40 | WAITS: times a record had to wait for places |
| 0x04 | version | 0x44, 0x48, 0x4C | cycles of the last step, of the longest one, from the end of a step to the first record of the next |
| 0x08 | AUTORUN | 0x50 | tokens confirmed |
| 0x0C | CMD, 0x10 to 0x1C ARG | 0x54 | LOST: pages that could not be read |
| 0x20 | STATE: 1 idle, 2 plays, 3 loads, 4 failed | 0x58, 0x5C | wishes for a rewrite, superblocks done |
| 0x24 | DONE: commands finished | 0x60, 0x64 | pages written, planes done again |
| 0x28 | RESULT: 0 good, else the number of the fault | 0x68, 0x6C | windows opened, superblocks that wait |
| 0x2C | STOP: the host writes 1, the play ends after this step | 0x70, 0x74 | heat, READY has fallen |
| 0x30 | STEP: number of the step for the patches | 0x78 | calls of the watchdog |
| 0x34, 0x38 | steps finished, played again | 0x7C | number of faults |
| 0x3C | records sent | 0x80 | the last 16 faults, number n at n mod 16: {what, where, value, step} |
| | | 0x180 | the last 16 lost pages: {channel [31:27], lane [23:22], page [21:0]}; 0x1C0 pages in doubt (chapter 7) |

Faults: 1 table, 2 no place came back for 0.5 s (a node is dead), 3 the step did not end within 0.5 s, 4 a step was bad (value: reason; the last of three repetitions ends the play), 5 DMA, 6 flash, 7 exception, 8 watchdog, 9 packet interface, 10 a node reported an error, 11 unknown command, 12 tokens did not come.

Serial line, for the first days of a chip (numbers hexadecimal, a line ends with return): `s` state, `f` faults, `x` stop after this step, `r address`, `w address value`, `k channel block`.

## 5. PLAY

A table is one piece of memory at a border of 128 bytes: a head of 128 bytes, then the entries of soc.md section 8 (128 bytes each: record, queue, last, masks, four patches), then lists of packets as they are (w0 to w15 data, w16 {kind [31:28], addr [24:0]}, w17 {far [31], rows [26:10], columns [9:0]}, w18 and w19 extra bits).

| Word | Head |
|---|---|
| 0, 1 | magic 0x314C4254, number of entries |
| 2 | END: {[31:16] what the counter [5:0] of this node grows by in a step}: when it has, the step is over |
| 3 | QUIET: the same for "the flash has nothing left to read"; 0: never |
| 4, 5 | WINDOW: cycles of the strips for which the window opens at QUIET: the time from there to END and then word 20, or LEAD if the table names no pause. The program does not know at QUIET whether a pause will follow, and page 0 of a block starts only if 3.08 ms are left; LEAD: cycles from the first record of a step to its first read of the flash: a window that is still open then is cut to this. If LEAD is shorter than an erase and a program together (3.08 ms), pages under way at the cut end after the window; no data are lost, but their planes answer the first reads of the step later (V4.1-Flash: LEAD 0.32 ms, so up to 2.8 ms later). In the join with the real DMA a LEAD of 3,000 cycles instead of 10,368 let pages end late, and no word was wrong (`join/run.py short`). **The tool that makes the tables (`tools/soc`) has to compare LEAD with T_ERASE + T_PROG and to report a shorter one** |
| 6, 7 | list `setup`: index in units of 128 bytes, number: packets before the first step |
| 8, 9 | list `skip`: packets that bring the counters of all nodes forward by one step |
| 10, 11 | SHARE for the DMA beside the stream; first word of the buffers of the flash care in every port, 32,832 words |
| 12 | counter to which the nodes add when they meet an error; 0: none |
| 13 | {tokens per request [20:16], words in the events of type 2 per step [11:0]}; 0: the program does not follow lengths |
| 14, 15 | addresses in the window: token numbers of the next step (32 bits each, place T); request tables at the start (16 bytes per request, first all of half 0) |
| 16 | how a place T is made of the number u of a place in its half, from below: [2:0] so many low bits of u, [3] one bit for the half, [6:4] so many bits of u for the vector tile, [7] one bit for the die, then the rest of u; [14:8] requests of a half, at most 64; [15] there are two halves. **0: the chip** (2, 1, 3, 1, 64, 1: T = {u[8:5], die, u[4:2], half, u[1:0]}), then 17 to 19 do not count either |
| 17, 18 | nodes that keep the request table of half 0 and 1: {rows [26:10], columns [9:0]} |
| 19 | words of token numbers that are written after a step, at most 2,048 (chip: 2,048 = 8 KiB) |
| 20, 21 | PAUSE: for so many cycles of the strips (1 ns) after a step the window may stay open while the flash is written; the next step begins at the latest when only LEAD of them is left, so a PAUSE not above LEAD does nothing; 0: never; how many superblocks may wait without a pause (chapter 7) |

So the same program follows the lengths on the small compute die of soc.md section 18 as well; there words 16 to 19 are 0x0812 (8 requests), {rows 1 to 3, columns 1 and 2}, 0, the number of its places. The circuits get their shape by parameters (`XN` to `PORT_LG` of `ctl_tile`: 4, 4, 0x006, 0x6, 0x006, 0x8, 0x2, 3, 0, 0, 0, 0, 1). Only the flash care needs the 16 ports of a half of the chip.

For every entry the program copies the 64 bytes into TX (TAKE), adds step x factor to up to four fields of 16 bits, waits for places if there are none, and sends. The steps of a play are numbered from 0. PLAY sets the counters END, QUIET and errors of this node to 0; the counters of all other nodes are the business of `setup` (REG packets to 0x000 to 0x0FC).

**The links come first.** No packet that lets an engine order pages, no copy command and no raw packet leaves before the links of all channels work. In its reset the link end says "ready" and forgets every order it takes (`npu_host.sv`, line 93), and nobody would ever ask again: the engine would wait for ever without an error and without an interrupt.
1. **When the program asks.** Bits 16 to 18 (ready, lost while in use, error) of 0x8004 of every channel have to be 1, 0, 0: before PLAY sends its first packet, that is before the list `setup` (`play.c`), before every single copy of LOAD and before a copy that is given again (`load.c`), before RAW (`main.c`), and before a bad step is played again (`play.c`). The question stands in the command and not in the start, so it holds for all four ways of starting, after a restart of the program and after a reset of a channel.
2. **What the host sees.** The command ends with result 6 (flash); the fault in the box holds {6, channel, state word of its link, step}. Nothing has been sent but reads of the HBM; copies that are under way on other channels are waited for. The program is idle and takes the next command. The host gives FLASH_UP for this stack and then the same command again.
3. **A retrain** (bit 16 goes down and comes back, bits 17 and 18 stay 0) is waited for, 1 ms per channel at most. If it takes longer, the command ends as in 2. A link that was lost while in use (bit 17) stays down until both of its ends are reset, so nobody waits for it: the command ends at once.

**A link that is lost while a step runs is not named at once.** The program leaves the lines F2 and F3 switched off and does not look at the links inside a step: the words that do not come hold the step, the play ends after 0.5 s with result 3, and the next command names the channel by rule 1. If the engine reports pages as lost instead, the step is bad, and the question before its repetition names the channel.

The program asks the links; it does not ask whether FLASH_UP has switched every channel on (BUCC.EN). A FLASH_UP that could not do that ends with a fault of its own.

`setup` also brings what the expert engines have to know of a model: records `eng_const` to queue 2 (soc.md, section 8), one per engine and set, with the masks of the activation spaces, their first lines and the lead for the lots of tokens. The program sends the records as they stand there, waits for the one place of that queue, and knows nothing of their meaning: another split of the tokens needs another table and no other program. Tested with the values of both models (M4: live spaces 2 and 3, tile B 2 and 2, lead 2; V4.1-Flash: 2 and 3, 2 and 3, 2) and with the old ones (`fw_virt.py engine_split`).

**A step that was bad is played again**: a page of the flash was lost, a node reported an error, READY fell, or the packet interface met an error. Nothing a step writes is lost by doing it again (soc.md, section 7). Since the counters of all nodes have moved on, the repetition gets the next number. **A table that patches `flip`, so that a state is read from one side and written to the other, must read the same side again: it needs the list `skip`.** Then the repetition has the number n + 2. `skip` holds ADDs for all other nodes and none for the controller itself; the program moves its own END and QUIET.
With `tokens` in the head the program keeps the table of requests: it takes the events of type 2 (an event counts only if its w2 [25:10] is the number of the running step, so numbers of a bad step are not mistaken), confirms drafts as far as they were right, writes length, live bit and accepted tokens to the attention tiles and vector tiles, and the numbers of the next step into HBM. A request that is full stops. Drafts for q > 1 have to be written by a program of the vector tiles; sampling beyond "the number that comes" is not here.

**Copies and weights on one channel.** The flash gives the words of a channel in the order in which they were asked for, so a copy from flash to HBM cannot overtake weights that were ordered before it, and weights that find no room in the ring wait for the tokens that use them. The program never waits for a copy inside a step, so nothing can stand still for ever here. A table that lets a step wait for a copy (keys and values that come from the flash) has to order this copy before weights that may find no room, for example the keys and values of layer n + 1 before the weights of layer n ([dma.md](dma.md), section 3).

## 6. LOAD

The link of the channel has to work before a copy is given (chapter 5, "The links come first"). A list of 16 bytes per copy: w0 {[4:0] channel, [24] HBM -> flash, [25] w2 is a list of the DMA}, w1 {lane [23:22], page [21:0]}, w2 first word in the port of the channel, w3 pages. One copy at a time per channel, in the order of the list; a copy that fails is done again, twice at most. A copy that comes good at the second or third try leaves no fault in the box; the base die counts the page that failed. A write that is done again starts at its first page, so a list should begin its writes at page 0 of the blocks. What the words are is checked by nobody but the error correction of the flash: **there is no sum over a whole model here.**

## 7. Flash care

A block that was read 500,000 times has to be written again; the base die asks for it with the status "refresh wanted", and `npu_link_events` keeps the last such page for every lane. Between QUIET and END of each step, when nothing reads the flash, the program looks at the 128 places and notes a wish per channel and block; a wish goes away only when the block is done. Not every "refresh wanted" is a new wish: the last reads of the old block still ask when it is done already, so a block that was done in this step or the one before does not count; and a plane that could not be written again asks in every step, so a superblock from which a plane stayed behind is left alone for 4 hours (500,000 reads take longer, so the other planes still come in time). WANT of the host counts always.

**The window opens at QUIET and never earlier.** A plane of the flash ends every read that waits for it before it writes; if the stream still ran, pages would end up to 17 us after the window, whatever reserve T_PROG has (measured by the designer of the DMA with real flash times: 21 of 256 pages; none after QUIET, [dma.md](dma.md)). A table that names no QUIET (word 3 = 0) gets no window inside a step.

The unit is a superblock: the same block of all 128 planes of a channel (512 MiB), because the weights lie across all planes. It moves in chunks of 8 pages per plane (4 MiB) through two buffers per channel in its own HBM port: read beside the stream at SHARE, written in the window. With BLKCFG.KEEP the base die answers every page from the old block until the new one is full, so the stream never sees a difference.

- A page that cannot be read while a chunk is fetched: the chunk is read once more; what is missing then is lost: its plane leaves the job, the box names the page, the host has to bring the block from its copy (LOAD, all pages of this block of the plane); the old block stays until then.
- **A chunk is good only when a read of it has ended without an error.** The DMA cannot always name every page that is missing ([dma.md](dma.md), section 3), so after planes have left the job the rest is read again. If four reads in a row fail and nobody is named, the superblock is given up (fault 5).
- A page that cannot be written: its plane leaves the job and starts again at page 0 at the end, in another block, at most twice. No spare block left (status 8): fault 6, the old block stays.
- More failed writes at once than could be told (LOST): all planes of the chunk count as failed.
- The DMA refuses a chunk: fault 5, the channel rests until the next PLAY, the wish stays.
- Heat 2 or more, or CATTRIP: share 0 and no window until a step begins with the stack cool again.
- **A page of the stream that is lost while its block is being written again** (or was in this step or the one before) may be healthy: the base die loses a page that moves while its read is repeated at another level (known fault NEW-RD-1). It counts as "in doubt", the step is played again, and only a page that is missing again is lost. For such a block only the event of the engine adapter counts: the counters of the links also count the pages that the care itself did not get, and no step has to be repeated for those. After a superblock the program clears the counted losses of its zone in the base die (JOBZ, CTRL.CLEAR), otherwise the base die gives up a healthy block.
- When a play ends, the windows open until no copy is under way (at most 25 ms: 128 erases, 16 at a time), then DONE is written. The next play trusts no buffer and reads the chunk again.

Time: a superblock is 131,072 programs of 75 us; at 64 at a time 154 ms, and 128 erases of 3 ms, 16 at a time, 25 ms more (calculated). Whether the windows of a model are long enough stands in the box: "superblocks that wait" must not grow.

**Pause.** Page 0 of a block needs an erase and a program in one piece, 3.08 ms: a table whose window is shorter (V4.1-Flash: 2.1 ms by the calculation of the base-die side, 2.88 ms by the simulation of the package) never gets a block written, and by the calculation of the base-die side M4 at full speed needs 14.0 ms of writing per step and has 7.0. So a table can name a pause (head words 20, 21): when more superblocks wait than word 21 allows, the start of the next step waits, with the window open, until fewer wait, at most for word 20 cycles less LEAD. That holds the backlog at this number and costs time only while it is reached. Values from the simulation of the package (128 requests, 64 programs at a time in a channel, calculated with the rules of this program): M4 word 20 = LEAD + 8 ms, word 21 = 32 (one superblock per channel), speed down by 4.1 to 4.7 %; V4.1-Flash word 20 = LEAD + 0.5 ms, down by 1.2 to 1.3 %, while 20 ms would cost 6.6 to 6.9 % (such a short pause only works if WINDOW, word 4, holds it as well: 3.38 ms instead of 2.88; otherwise page 0 never starts and the steps wait for nothing); both without any pause fall behind for ever. Wishes of a stack that is too hot do not count, because nothing is written there anyway. If word 21 is above 0 the pause may end while an erase of one more superblock still runs: the next step finds those planes busy once, for 3 ms at most. A table without these words behaves as before: it falls behind, and nobody but the box says so.

Retired blocks, reads and losses of every block stand in the registers of the channel (MMIO 0x10000 + 8 b), which the program reaches over the link. **Administration commands** (AxUSER = 10b: Secure Erase 0x03, log pages 0x04, reduced capacity 0x0A) cannot be sent by any circuit of the compute die. The program needs none of them to run; for Secure Erase and the full log one more bit in the command (`cp_d`) that sets the user bits of the address that `chan_dma_wr` sends would do for the write half, about ten lines (estimated); the read half needs a single read with user bits in the reader of the strip, not in `chan_port`.

## 8. Faults of the controller itself

Exception, interrupt without a handler, watchdog: the program writes the reason, the place and the value into the box and says a line, starts its main loop again with a fresh stack and keeps the box; the command that was running ends with that fault. If the register bus does not answer, the way back does not touch it again. The watchdog (0.13 s without FEED) calls the program first; passes it a second time, `hang` goes up, for the other controller and the host. A step that was cut off leaves records in the nodes: the next PLAY needs a `setup` that brings the nodes into order, or a restart of the die.

## 9. Where it differs from the plan (soc.md)

- **Interrupt lines.** F0 is "a record would find places now" and only for the queue named in ROOMQ, not "a queue runs empty". Lost page, link down and the interrupt of the base die come over one line per stack (F2, F3); READY has a line of its own (F4). A refresh that is asked for raises no line: the program looks between the steps. Errors of tiles come as a count (head word 12), not as a line. F9 is the packet interface itself.
- **More registers in `pkt_if`**: TX_STATE, AHEAD, SYNC, TAKE, WATCH, ERROR, ROOMQ. TAKE brings 64 bytes of the window into TX at once: `play` needs one store where 16 loads and 16 stores would be; the plan's way out ("`pkt_if` reads the entry from RAM itself") is not needed.
- **A bad step is repeated with `skip`** (chapter 5). With the patch of `flip` alone the repetition would read the side that the bad step has just written.
- **Flash care works by superblocks**, because `npu_link_events` keeps only the last page per lane that wants a refresh: single pages would be lost.
- The resumable NMI of this Ibex (Smrnmi) keeps its cause and place in CSRs 0x742 and 0x741 and blocks every interrupt until the program sets NMIE.

## 10. Not here

- **Admission of requests, cancel, compact, sampling beyond "the number that comes", drafts for q > 1** (soc.md section 13, firmware 3 and 4): the host gives a full table of requests with PLAY; a request that is full stops. The table for one number per step is complete.
- No sum over a whole model, no list of retired blocks for the experts, no way for administration commands (chapter 7).
- RAM without error correction, one core, no second one in step: a wrong bit ends in the best case as exception or watchdog call. For ECC the RAM needs 39 instead of 32 bits and a cycle more.
- The long wires from `dma_regs` (middle of the west edge) to the 32 strips, up to 11 mm, need registers on the way. They are not in these files: commands may be delayed by a chain of valid/ready stages, answers, errors and window by plain registers, because nothing waits for them in the same cycle; `win_close_in` counts units of 64 cycles, so a chain of 64 registers makes it one unit too long at most: T_PROG and T_ERASE take that up.
- One controller in every die: the start with both dies and the way to the host (step 11 of soc.md) have not been played together.

## 11. Clocks, resets, crossings

| Clock | What runs with it |
|---|---|
| `clk`, 500 MHz (goal after synthesis, without wires: 1,700 ps) | core, debug module, `pkt_if` with its mesh socket, memories, one side of `reg_cdc`. The way into the 1 GHz of the mesh is the port that the mesh has for such neighbours |
| `s_clk`, 1 GHz, clock of the strips | `dma_regs`, `csr_chain`, the other side of `reg_cdc` |
| `tck` | probe side of the debug module |

`rst_n` and `s_rst_n` begin at any time and have to end in step with their clock; the synchronisers for that stand with the clock and reset circuits of the die. The core has a reset of its own (`core_run`, a register), so it can start again alone.

| Crossing | Method |
|---|---|
| pins of the base dies, interrupt lines (also those of `dma_regs` and of the links), serial line | two flip-flops (`ctl_sync`), at most an inverter before them |
| the two bits of the temperature | the same, and taken only when two samples behind each other are equal |
| register bus | `reg_cdc`: one access at a time, a toggle each way through two flip-flops, address and data stand still meanwhile |
| probe | the crossings of the open debug module (four phases, with a clear sequence for a reset of one side) |
| straps | none: they are tied on the package and never change |

`python flow/ctl_cdc.py` reads the whole tile, follows the input of every register back to registers and pins and names every way from one clock to another that has none of these methods. Today: 14,224 flip-flops (8,144 with `clk`, 5,790 with `s_clk`, 290 with `tck`), 273 ways from clock to clock, none without a method. `holes` plants five ways without a method, one after the other, and has to find them.

## 12. Tests

All of it stands in `tb/soc/ctl/` and has been written apart from the circuits and the program, against this page and soc.md. The models (instruction set, address map, packets, tables, nodes) share no code with what they judge.

| Command | What runs | What it looks at |
|---|---|---|
| `run_isa.py` | Ibex alone | random programs with interrupts; every instruction, register and store as in the model `iss.py` |
| `run.py frame` | `ctl_core` (`PKT` = 1) with random programs or driven through the probe | every region, size and hole of the map, interrupts, timer, serial line, watchdog, pins, probe, register bus, restart, reset at any time |
| `run.py boot` | the real boot ROM | the four ways to start on both dies, damaged programs |
| `run.py packet` | `pkt_if` behind the core, nodes, ports and a mesh with random pauses as models | every allowed and forbidden packet bit by bit, places, counters, events, registers of the nodes, window against a flat memory, silent ports, silent mesh |
| `run.py dma` | `reg_cdc` and `dma_regs`, two clocks | random commands to random groups of channels, answers, errors, windows, resets on both sides |
| `run.py firmware`, `run.py care` | the whole tile with the real program | step tables of M4 and V4.1-Flash packet by packet, start from HBM, events; flash care, lost pages, copies, start of the base dies |
| `fw_virt.py` | the real program on a processor in C, everything around it as a model with the times of the hardware | 32 cases that take too long in the circuit: bad steps, tokens, heat, refused and failing programs, lost messages, pause, silent bus |
| `mutate.py` | the same benches | planted faults: 42 in the circuits, 29 in the program; each has to be noticed |

Random pauses, random start values of all registers (`+verilator+rand+reset+2`) and assertions in the circuits are always on. `SEED=2-5` repeats a group with other numbers.

### What has run on the circuit, and what only on the model

"Circuit" is the SystemVerilog of this page in the simulator Verilator, cycle by cycle, with the installed program (`ctl.bin` 3d62e231). "Model" is `fw_virt.py`: the same bytes of the program on a processor written in C (`hart.c`), every neighbour described in Python with the times of the hardware.

| What | Circuit | Model |
|---|---|---|
| Boot: from RAM, from HBM, over the register bus, by the probe, on both kinds of die; 23 damaged programs refused | yes (`boot`) | |
| Step tables of M4 and V4.1-Flash, random tables, copies, events, time per record | yes (`firmware`); network, tiles, HBM and DMA are models of the bench | yes, more cases |
| Core with ROM and images in the base die of 16 channels (`PKT` = 0, program of the base die) | yes (`tb/soc/hbf/small.py core`) | |
| Copies from a list with the real DMA (`chan_dma`, `chan_dma_wr`, `chan_mem`, `chan_port` in the real strip; the flash and the HBM port behind it are the models of `tb/soc/dma`): 1 MiB to the flash and back, also with a page that fails its first program | yes, one channel; the other 31 are a simple model | yes |
| Rewriting of worn blocks beside the stream, with the same real DMA; blocks of 16 pages instead of 1,024 | yes, one channel | yes |
| Pauses, lost words, blocks that fail for good, hot stack, silent bus; start of the base dies | **not yet** (`run.py care` is written) | yes, 17 cases |
| Lost pages and bad steps, dead nodes, damaged tables, table of requests with more than one number per step, second PLAY | **not yet** | yes, 12 cases |
| Packet interface with the real network | yes, random traffic without a program | |
| A step of a model with real tiles, real network, real HBM ports behind this controller | **not yet, nowhere** | |

The step tables are made by the bench after soc.md: two layers of M4 (54 records per step) and one layer of V4.1-Flash (121 records), not whole models. They are not taken from a compiled model, and no real weights flow.

## 13. Measured

Cycles are those of the controller (2 ns), out of simulations of the circuits.

| What | Needed | Measured | Test |
|---|---|---|---|
| Cycles per record in `play` | at most 150 | 81.5 on average, longest gap 95 (HBM answers after 30 to 60 cycles); 82.7 and 174 (100 to 200); 87.6 and 405 (300 to 400) | `firmware`, `rate` |
| One copy command: its 4 registers through the clock crossing | | 28, that is 56 ns | `dma`, `one_command` |
| From the pin of an interrupt to the first instruction of its handler | | 7 to 9 | `frame`, `interrupts` |
| From an event to its place that goes back, out of sleep | | 92 to 102; 40 events at once: 2,369 | `firmware`, `events` |
| Load of a register of a node | | 46 to 140 with 30 to 120 of them on the way | `packet`, `nodes` |
| From the reset to a program of 1.4 KB that runs | | 6,689 from RAM, 9,275 from HBM, 10,216 from the register bus, 6,072 by the probe | `boot` |
| From the reset to the firmware that waits for commands | | 61,260 (0.12 ms) | `firmware` |
| Program | 131,072 bytes with data and stack | 12,916 bytes | `sw/ctl/build.py` |
| Boot ROM | 4,096 bytes | 1,194 bytes | `sw/ctl/build.py` |
| Clock after synthesis, ASAP7 typical, without wires | 650 MHz (500 MHz in the chip) | **2,554 ps, 392 MHz: not reached.** Slowest is the path from the instruction register through the register file and the multiplier of the processor in one cycle; about 480 ps of it are 13 small buffers in a row. The address of the RAM is ready after 1,794 ps. The number leaves out the reset of the processor, one gate for 1,778 flip-flops, which gets its buffers in the layout (with it the report says 6,826 ps) | `flow/run_orfs.sh ctl_core asap7 1500 60 synth`, `flow/synth_sta.sh` |
| Area | 0.093 mm2 with the memories | cells of `ctl_core` 0.0092 mm2 (75,000 cells, 8,234 of them flip-flops). Memories 0.0725 mm2, calculated with `flow/ram_macro.py`: 16 of 8,192 x 8 and one of 128 x 605, all with two ports; the RAM needs one port only, that would be 0.0444 instead of 0.0671 mm2. `dma_regs`, `csr_chain` and the crossings are not synthesised yet: 5,990 flip-flops, about 0.007 mm2 by the ratio of the core (estimated) | the same |

Joined with real neighbours:

| Neighbour | What ran | Result |
|---|---|---|
| Network: `mesh_end` and 2 x 5 `mesh_node`, every node with its own clock | `pkt_if` with random traffic, 3 runs of 1,000 operations | nothing wrong |
| Base die with 16 channels: `ctl_core` with `PKT` = 0, ROM and two images (`tb/soc/hbf/small.py core`) | start, confirmation of a new image, damaged images | good |
| DMA: `dma_regs` with `chan_dma`, `chan_dma_wr`, `chan_mem`, `chan_port` in the real strip, flash and HBM port as in `tb/soc/dma` | program of this page: 256 pages to the flash and back; the same with a page that fails its first program | 4,096 words of 256 bytes compared, 0 wrong; the copy was given again once |
| the same | program with blocks of 16 pages: 24 steps with flash care | 4,800 records as expected; one superblock written again: 2,048 programs, 128 of 128 planes; 2,048 pages compared, 0 wrong; no cycle of writing outside the window |

Not yet: `csr_chain` with the real link ends, the packet interface with real tiles and the real HBM controller, more than one real channel at a time. The runs with the flash care are older than the last change of `chan_dma`; the two others were repeated with it.

What the slower clock means: a record may take 300 ns (150 cycles of 2 ns); 81.5 cycles of 2.55 ns are 208 ns, so the rate would still hold (calculated, not simulated).

Played on the model of the core only: a pause (chapter 7) at the real times of V4.1-Flash, 2.56 ms from QUIET to END. With WINDOW 3.38 ms and word 20 = 0.82 ms a superblock of 131,072 pages was complete after 40 steps, each held up by 0.51 ms; with WINDOW 2.88 ms the steps were held up as long and no page was written.
