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

Ibex, RV32IMC with the bit instructions Zba, Zbb, Zbs and the short ones Zcb, Zcmp; multiplier with one cycle, two cycles of pipeline and a write-back stage, own adder for branches; machine mode only; no cache, no PMP, no second core in step. One hardware breakpoint. Vectors stand at `mtvec`, always vectored, on a border of 256 bytes.
The first instruction stands at 0x0200_0080. **The program has to set bit 3 of CSR 0x744 (`mnstatus.NMIE`) once, before that the core takes no interrupt at all** (this version of Ibex has the resumable NMI of RISC-V). The number of the die is `mhartid`.

Every access ends. A place that does not exist answers at once with a bus error (exception 5 or 7, 1 for a fetch). Registers take whole words only: a byte or half-word write to one is a bus error and changes nothing; exceptions are the RAM, UART DATA (byte 0), the window into HBM, the registers of the nodes and the register bus, which pass the strobes on. Reads may have any width.
One data access is open at a time. RAM: one access per cycle. Registers: the answer comes in the cycle after the request. A fetch and an access of the data side to the same bank of the RAM: data first, the fetch one cycle later.

Restart of the core alone (SYS RESTART, or `ndmreset` of the debugger): only the core starts again. Pins of the base dies, places, counters, watchdog limit, an open access on the register bus: all stay. An answer that comes for the core before the restart is thrown away.

## 2. Address map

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
| 0x0D8 | SYNC | writing [0]: wait until every store to the window has arrived in HBM; [1]: forget all lines that were read (after somebody else has written); [2]: give up writes that nobody has acknowledged (a port is dead; only for clearing up) |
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
A line that another node has written since it was read is old: SYNC [1]. A load that gets no answer ends after `READ_LIMIT` cycles with a bus error, ERROR [6]; its line is free again, an answer that comes later is known by its tag and thrown away. A store whose line has to be completed first and gets no answer gives the bytes up in the same way.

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
| 0x20 | GO | write: channels that get this command, bit c = channel c; a channel without room is left out, see REFUSED. Read: channels that can take a command now |
| 0x24 | REFUSED | W1C: channels that were named in GO and had no room |
| 0x28 | BUSY | read only: channels with commands that are not answered |
| 0x2C | DONE | read: oldest answer and takes it out: [31] valid, [20:16] channel, [15:8] tag, [3:0] err |
| 0x30 | ERR_PAGE | read only: oldest error: [31] valid, [21:0] page, [23:22] lane |
| 0x34 | ERR_CODE | read: its [20:16] channel and [3:0] code, and takes it out |
| 0x38 | LOST | W1C: channels whose errors did not all find a place |
| 0x50, 0x54, 0x58 | T_PROG, T_ERASE, T_READ | [15:0] units of 64 cycles: a program, an erase before page 0, an order to read in the window may start only if the window stays open for longer; reset 1,220 (75 us and the way there), 46,875 (3 ms), 0 |
| 0x5C | OPEN | [7:0] pages sent to the flash and not answered per channel, reset 64 |
| 0x60, 0x64 | LO, HI | [24:0] copies and lists may touch the words LO <= word < HI of every port; reset 0, 0 = nothing is allowed |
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
