# The shell: from Linux to our registers, from our logic to the board's memory

State of 2 January 2027: simulated (`tb/shell/run.py`), counted with Yosys, **never seen by Vivado or a board**.
This is the part of both FPGA images that is not our chip. It is tried on the board alone first, with a top that copies and checks memory.

| File | What it is |
|---|---|
| `xs_rd.sv` | AXI4 read master: a command {buffer offset, beats} becomes a stream of 16-byte beats |
| `xs_wr.sv` | AXI4 write master: a command and a stream of beats with byte strobes |
| `xs_chunks.sv` | chunk table: 256 entries of 2 MiB, two lookup ports (one per master) |
| `xs_axil.sv` | AXI4-Lite slave to the register bus of `rtl/soc/ctl_core.sv` |
| `xs_crc32.sv` | CRC-32 of zlib over up to 16 bytes per cycle |
| `xs_align.sv`, `xs_pattern.sv` | byte alignment; test pattern |
| `xs_copy.sv` | registers and control of the trial: copy, fill, check, read |
| `xs_copy_top.v` | its top for the block design |

## The masters, for whoever builds on them

- Command: `cmd_valid`/`cmd_ready`, `cmd_off` (byte offset / 16), `cmd_beats` (not 0). One command at a time; the next one is taken when the last is quiet.
- Bursts are INCR, 16 bytes per beat, at most 16 beats, and end at every border of 256 bytes; so they never cross 4 KiB or a chunk. One ID (no ID signals).
  At most 64 beats of reading and 8 bursts of writing are under way.
- The read master asks only for what its buffer can hold, so `m_rready` and `m_bready` are always 1. The write master starts a burst only when it has all its data.
  The logic may stall for ever on either side without holding up the memory port.
- `stop` (level): no new burst; started ones run to their end. `quiet`: nothing stands on the bus and no answer is owed. Take an image out only after `quiet`.
- The end of a command is `fin`, or `run` falls without `fin`. Then `stop` was given or one of four sticky bits is set: `e_resp` (error answer), `e_time` (no handshake for
  `limit` cycles), `e_map` (no entry in the table), `e_proto` (RLAST at the wrong place, answer nobody asked for). After a time-out `quiet` stays 0 until the missing answer
  comes: AXI cannot take a request back. If it never comes, only a restart of the board helps.
- `clear` takes the bits back, only while `quiet`. A command is refused while `stop` or a bit stands.
- A table entry may be written only while the masters are quiet; `xs_copy` enforces this.
- More than one reader or writer in an image: give each its own port (the processor has four HP ports) or put a switch before one port; neither is here.

## The register bridge, for whoever builds on it

- A register that does not answer within `LIMIT` (4,096) cycles ends the access: a read gives 0xDEADBEEF, a write OKAY, `late` is 1 for one cycle. The register bus stays held until the answer
  comes, and until then every further access ends at once in the same way **without reaching a register**. The processor never hangs, but a write to STOP is then lost, too:
  read STOP back. If it does not read 1, the masters cannot be stopped by software; do not unload the image, restart the board.
- A block that answers every access (as `xs_copy` does, two cycles) never comes into this state.
- **The clock.** From loading the image until the driver of the clock has run, the logic runs at the rate of the image before, perhaps 100 MHz. The trial image does nothing in that time. An image
  whose logic starts by itself or keeps state that a too fast clock can spoil must stay in reset until software has confirmed the clock: a reset bit in a register, 1 after loading.

## Registers of the trial image

32 bits, byte offsets; the block design puts them at 0xA0000000. Same names in `board/xs_regs.h`.

| Offset | Name | |
|---|---|---|
| 000 | ID | 0x58533031 |
| 004 | SHAPE | address bits (40), chunk as power of two (21), entries as power of two (8), version 1; one byte each, highest first |
| 008 | CMD | write 1: start; 2: clear ERROR; 4: clear the chunk table |
| 00C | STOP | 1 = stop; stays until 0 is written |
| 010 | STATUS | bit 0 busy, 1 quiet, 2 done, 3 stopped, 4 the check found wrong bytes |
| 014 | ERROR | bits 0, 1 error answer to a read, a write; 2, 3 time-out; 4, 5 no entry; 6, 7 protocol; 8 command refused; 9 length 0; 10 a register answered late; 11 table write refused |
| 018 | MODE | 0 copy, 1 fill, 2 check, 3 read only |
| 01C, 020, 024 | SRC, DST, LEN | bytes, any alignment; source and destination must not overlap |
| 028 | SEED | pattern: word i is x = seed ^ i; x ^= x << 13; x ^= x >> 17; x ^= x << 5 |
| 02C | LIMIT | time-out in cycles, at the start 2^20 = 21 ms at 50 MHz; 0 = never |
| 030, 034 | CRC_RD, CRC_WR | CRC-32 of the bytes that came from the memory port, and of those that went to it |
| 038, 03C | BAD, BAD_AT | wrong bytes of a check; place of the first |
| 040 .. 050 | | read bursts, read beats, write bursts, write beats, cycles of the last run |
| 054 | CLOCK | counts always; software measures the clock with it |
| 400 .. 7FC | TABLE | bit 31 valid, below it physical address >> 21; reads as 0 during a run |

A run ends as `done`, as `stopped`, or with a bit of ERROR. **`stopped` and a bit of ERROR can stand together**: after a stop the bursts under way still get their answers, and
one may be an error. Read ERROR also after `stopped`, once STATUS says quiet. Unless a run is `done`, part of the destination may be written, nothing outside of it.

**The CRC.** The image tool has no CRC per page (its manifest has SHA-256 per expert), so there was none to match. This one is `zlib.crc32`; with
`PARTIAL = 0` the block takes one 16-byte beat per cycle and fits the page check: 256 beats for a page of 4,096 bytes.

## What the code keeps to, for Vivado 2022.2

`logic`, `always_ff`, `always_comb`, `localparam`, `generate`, automatic functions with a `for` over a constant number, unpacked arrays only inside a module, port connections by name. No package, interface,
struct, enum, class, assertion, `unique`, `inside`, hierarchical name, latch, or macro; `SYNTHESIS` is not used. Everything is declared before it is used (the slang front end
of Yosys demands that, too). The top is Verilog, as a module reference in a block design of 2022.2 needs. One clock, synchronous reset, active low.

## Size

Yosys for UltraScale+, flat, not placed: 6,874 LUT as logic (6,623 before the register bridge learned to answer behind a dead register; that block alone: 110 before, 116 now; the rest is scatter of the tool), 512 as memory, 2,120 flip-flops, no block RAM, no DSP; longest path 14 LUT levels (the CRC of a partial beat).
Of this the reusable part is small (a run before that change with the hierarchy kept, estimated cells): read master 239, write master 192, table 370, AXI4-Lite 104, plus the 512 as memory. The two CRCs with partial beats take 1,794 each.
