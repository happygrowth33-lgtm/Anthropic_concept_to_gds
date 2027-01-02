# Interface contract of the KV260 test, version 2

Everything two packages must agree on. Three files: this page (meaning), [if_ports.sv](if_ports.sv) (ports of every new module and how they are joined, as code) and
[if_check.py](if_check.py), which computes every tagged number, runs the code of section 2 and the steps of section 6, compares the port tables with if_ports.sv, lets Verilator
join it with the real circuits, and writes the registers as a C header (`--emit-c`) or a SystemVerilog package (`--emit-sv`). `--selftest` plants mistakes and must find them all.
Do not type a register address or a size anywhere else. `name:line` means a file in `rtl/` of this repository, without `.sv`.
**New** = exists nowhere yet. Nothing in this page has run on a board; the new modules and the steps of section 6 have not been simulated as circuits.

| Package | Owns (below `fpga/kv260_glm/`, new files only) |
|---|---|
| K | `patches/`, `tools/prep.py`, `lists/`, `vivado/trial/`; patch parameters `TILES` (m4_slice), `DEC_GAP` and `FPGA` (hbf_rd_core), macro `HARD_MACROS` in place of `SYNTHESIS` |
| S | `rtl/shell/xs_*` (AXI4 read and write master, chunk table, AXI-Lite to register bus, CRC), its trial image with registers of its own, `tb/shell/`, `vivado/shell/`, `board/` overlay and trial script |
| S2 (new, after S; best the same engineer) | `rtl/shell/kv_mem.sv` (5.1: S's masters for several users), `rtl/shell/kv_common.sv` (4.1), `tb/shell2/`, `board/kv_image.sh` (section 6), block designs of both images |
| N1 | `rtl/xu_pages.sv`, `rtl/xu_seq.sv`, `rtl/xu_regs.sv` (4.3), `rtl/top_n.sv` (after `if_top_n`) and a Verilog shell around it for the block design, `tb/n1/` |
| N2 | `rtl/xu_tail.sv`, patch "limit" of swiglu_lane (file in `patches/`, listed by K), `tb/n2/` |
| F | `rtl/nand_ssd.sv`, `rtl/page_sink.sv`, `rtl/f_regs.sv` (4.2 and the order of the jobs), `rtl/top_f.sv` (after `if_top_f`) and its Verilog shell, `tb/f/` |
| C | `rtl/xu_cpu.sv` (ctl_core, ctl_mem, arbiter of the register bus, program window), `tb/c/`; `sw/kv260/` (program, start file and linker script of its own) |
| B | `board/kvrun.c` (Linux program), `board/mkcase.py`, `board/mkcrc.py`, `board/verdict.py` (on a PC, section 7) |

## 1. Sizes as built

| Circuit | Parameters | Why |
|---|---|---|
| `m4_slice` | `TILES` 1, `ROWS` 1, `BANK_LG` 2, `SLOT_LG` 2, `XA_W` 9, `PART_LG` 5, `HA_W` 13, `FIFO_LG` 5, `TAG_W` 8; the rest default | the size the study simulated, except `TAG_W`: 8 bits hold {part, k, channel}, so results name themselves |
| its settings | `cfg_stage` 0, `cfg_s32` 0, `cfg_ring` all of 2^`HA_W`, `cfg_grps` {8<!--grps_d-->, 8<!--grps_gu-->}, `cfg_units` {16<!--units_d-->, 32<!--units_gu-->}, `cfg_pad` 0<!--pad-->, `cfg_pages` {18<!--lane_d-->, 36<!--lane_gu-->} (down, gate+up) | constants in `top_n`; no HBM: `hw_ready`, `hr_ready` 1, `hd_valid`, `rj_valid` 0 |
| `hbf_rd_core` | `PL_LG` 4, `BLK_LG` 10, `DEC_GAP` 96, `FPGA` 1; the rest default | 16 planes; 1,024<!--blk_pages--> pages per block, as the scrambler and the image have it; `DEC_GAP` and `FPGA` are K's |
| its settings | `cfg_max_lvl` 0, `cfg_retry_host` 1, `cfg_cecc_thr` 7, `cfg_batch_wait` 0, `cfg_thr_gap` 0, `thr_severe` 0 | an SSD page reads the same at every level, so a lost word is final (status 4) and never "retry" |
| image | `--block-bits` 9, all 42 layers in one window per channel | nothing grows: the core always has 23 page bits (`PAGE_W`, hbf/hbf_pkg:6), row = 19<!--row_w--> bits whatever the image; the bridge only subtracts. 8 bits would do, 9 is all the core can address |
| `ctl_core` | `PKT` 0, `NSTK` 1, `RAM_LG` 15, `BANK_LG` 2, `UART_DIV` 434<!--uart-->; `strap` 3 | 32 KB; way 3 = the ROM fetches the program over the register bus (`sw/ctl/rom.c`). Its watchdog starts at 2^26 cycles = 1.3 s: the program feeds it |

## 2. The image

| What | gate+up | down | both |
|---|---|---|---|
| pages per lane | 36<!--lane_gu--> | 18<!--lane_d--> | 54<!--lane_both--> |
| pages per expert and channel | 144<!--pages_gu--> | 72<!--pages_d--> | 216<!--piece_pages--> |
| bytes of a **piece** (one expert, one channel): plain / raw | | | 884,736<!--piece_plain--> / 995,328<!--piece_raw--> |
| pages of an expert / of a layer on one channel | | | 3,456<!--expert_pages--> / 62,208<!--layer_pages--> |
| bytes of one token's 8 experts: plain / raw | | | 113,246,208<!--token_plain--> / 127,401,984<!--token_raw--> |

A raw page has 4,608<!--raw--> bytes: 64 words of 72 bytes, bit i of a word in byte i/8, bit i%8: 512 scrambled data bits, 60 check bits, parity, three zeros.
Scrambler and check bits: `image/README.md`. There is no gap between gate+up and down and no filling.

```
mkimage.py make CK layer3.img --layers 3 --layers-per-window 1 --channels 16 --stacks 1 --plane-bits 4 --page-bits 10 --block-bits 9 --scale round
mkimage.py make CK glm.img --layers 3-44 --layers-per-window 42 --channels 16 --stacks 1 --plane-bits 4 --page-bits 10 --block-bits 9 --scale round
```
The first is for milestones 1 and 2: 4,587,061,248<!--img1_bytes--> bytes, stride 62,216<!--img1_stride-->; the second 192,632,389,632<!--img42_bytes--> bytes, stride
2,612,744<!--img42_stride-->. `--channels` is 1 by default, so never leave it out. **The two images are two sets.** The tool chooses the powers of two
`k` from the layers that it is given, so layer 3 has the same page numbers in both, but other scale cells as soon as `k` differs. `IMAGE.crc`, `IMAGE.plain`, `points` and expected sums are
made for one image each and never used with another; its name (`image` in the manifest, 16 hex digits) stands in the label pages and in `experts.txt`, and kvrun compares them.

```python
import struct, zlib
RAW, DATA, PIECE, LANE, NCH, EXPERTS = 4608, 4096, 216, 54, 16, 288

def place_in_image(layer, expert, channel, q, first=3, per_window=42):      # q: page of the piece, 0..143 gate+up, 144..215 down
    i = layer - first
    return i // per_window * NCH + channel, (i % per_window * EXPERTS + expert) * PIECE + q          # window, page

def stride(per_window):           return -(-(per_window * EXPERTS * PIECE + 1) // 8) * 8              # pages from window to window
def file_offset(window, page, per_window):  return (window * stride(per_window) + page) * RAW        # first page of a piece: a multiple of 4,096 bytes
def label_page(layers_in_window): return layers_in_window * EXPERTS * PIECE                          # behind the last expert
def plane_row(page):              return page & 15, page >> 4                                         # nc_plane, nc_row = {block, page of the block}
def label_head(window, layer, image_id): return b"KV260 GLM window" + window.to_bytes(4, "little") + layer.to_bytes(4, "little") + bytes.fromhex(image_id)[:8]

def plain_page(place, channel, q):          return (place * NCH + channel) * PIECE + q                # page of the plain buffer, place: see 3
def lane_page(place, channel, part):        return (place * NCH + channel) * LANE + (36 if part else 0)   # pt_page of this part
def hidden_word(channel, group):            return group * NCH + channel                              # gate+up group -> hidden values 16 w .. 16 w + 15
def output(channel, group, lane, n):        return 32 * (group * NCH + channel) + 8 * lane + n        # y_data[lane][n] of a down group
def crc(page_bytes):                        return zlib.crc32(page_bytes)                             # of the 4,096 plain bytes

def place(token, k): return token % 3 * 8 + k                                                         # of chosen expert k: three tokens are in PLAIN at a time
def x_word(codes, scale):    return sum(c << 4 * n for n, c in enumerate(codes)).to_bytes(8, "little") + bytes([scale]) + bytes(7)       # 16 codes, one scale
def token_record(token, x_words, gate, expert):                                                       # gate: 8 BF16 codes, factor 2.5 in them; slots in the order of `pick`
    b = b"".join(x_words) + struct.pack("<8H8H8HI", *gate, *(place(token, k) for k in range(8)), *expert, token)
    b = b.ljust(4348, b"\0")
    return b + struct.pack("<I", zlib.crc32(b))

def part(kind, k, channel): return 2 << 28 | kind << 8 | k << 4 | channel
def orders(first, tokens):                                                                            # the list the controller program must produce
    out = []
    for t in range(first, first + tokens):
        out += [1 << 28 | t]
        for k in range(8): out += [part(kind, k, c) for kind in (0, 1) for c in range(NCH)]
        out += [3 << 28 | t]
    return out
```

- **Label page**: an ordinary page (scrambled, encoded) after the last expert of each window. Byte 0 on is `label_head`, text from byte 64. A reader compares the head before
  it trusts a window; `image_id` and the window list are in the manifest `IMAGE.json`.
- **CRC per page**: CRC-32 of zlib (polynomial 0x04C11DB7 reflected, start and end inverted), byte 0 first. 4,096<!--data--> zero bytes give 0xC71C0011<!--crc_zero-->. The image tool
  stores none, so this contract adds the file `IMAGE.crc`: u32, little endian, entry = window x stride + page; label pages have theirs, only the filling behind a label has 0. `mkcrc.py` makes it on a PC
  from the decoded image after every piece has matched its `data_sha256` in the manifest; the same run writes `IMAGE.plain` (4,096<!--data--> bytes per page, same numbering)
  for milestone 1.

## 3. Memory

**Chunk table.** S's `xs_chunks` as it is. The logic knows byte offsets of 32 bits; offset[31:21] picks one of 256<!--chunks--> entries: [31] valid, [18:0] physical address >> 21. An offset
behind the last entry or at one that is not valid raises `CHUNK`, and no transfer starts. Loading an image empties the table, CTRL.RESET does not. The offsets below are the same in both images.

| Offset | Size | What | Written by -> read by |
|---|---|---|---|
| 0x0000000<!--off_prog--> | 65,536<!--sz_prog--> | PROG: program of the Ibex (`ctl.bin`) | Linux -> N |
| 0x0010000<!--off_tok--> | 278,528<!--sz_tok--> | TOK: 64<!--max_tok--> token records of 4,352<!--tok_rec--> bytes, record t at 4,352<!--tok_rec--> t | Linux -> N |
| 0x0080000<!--off_crcx--> | 524,288<!--sz_crcx--> | CRCX: expected CRC, u32 per page of PLAIN, copied from `IMAGE.crc` | Linux -> N |
| 0x0100000<!--off_crcf--> | 524,288<!--sz_crcx--> | CRCF: CRC computed by F, same order; label w at 0x0151000<!--off_labcrc--> + 4 w | F -> Linux |
| 0x0200000<!--off_out--> | 1,048,576<!--sz_out--> | OUT: 16,384<!--out_rec--> bytes per token: 4,096<!--hidden--> FP32 codes, u32 little endian. In image F: label page w at 4,096<!--data--> w | N (F) -> Linux |
| 0x0400000<!--off_plain--> | 339,738,624<!--sz_plain--> | PLAIN: 24<!--places--> **places** of 14,155,776<!--expert_plain--> bytes, one expert each, page order `plain_page` | Linux or F -> N |
| 0x14800000<!--off_raw--> | 134,217,728<!--sz_raw--> | RAW: 128<!--raw_slots--> slots of 1 MiB, one piece each, so no piece crosses a chunk | Linux -> F |

Together 228<!--plan_chunks--> chunks = 456<!--plan_mib--> MiB. At most 28<!--max_places--> places would fit table and CRCX. PLAIN is packed because then `ar_addr` of the slice *is* the offset in PLAIN.

**Groups of three.** PLAIN holds the experts of 3<!--tok_per_load--> tokens. Tokens are numbered through the whole case, 0 to 63<!--last_tok-->; group g is tokens 3g, 3g + 1, 3g + 2. Expert k of token t always lies
in place `place(t, k)`, also when another token of the group uses the same expert. A group is loaded only after the one before it has ended. TOK and OUT have a record for every token, nothing in them is
used twice.

**Token record:** `token_record` in section 2; `x_word` = scale and 16 codes of `x_code`, `x_scale`, 256<!--x_words--> of them. **mkcase.py makes it, with place and CRC; kvrun copies it unchanged.**

**Ownership, no shared pointers.** A raw slot, place, record or result belongs to exactly one side.

| Case | Rule |
|---|---|
| hand over to the logic | Linux fills it, cleans the caches, then writes `JOB_PUSH` (F) or `ORDER` / `MB_CMD` (N) |
| back to Linux | `JOB_DONE` or `ORDER_DONE` has counted past it. It counts only after the last write answer, so the data are in DDR |
| full | `JOB_STATE` / `ORDER_STATE` shows 0 free places: wait. A push without a place is dropped and raises `LOST_CMD` |
| empty | the logic waits; no time-out while nothing is queued |
| stop | no new burst; bursts already started end with all their data; then `QUIET`. Queues are lost; only CTRL.RESET goes on from here |
| error | the first one is kept in `ERR_INFO`; the image stops by itself as above, except after `PG_LOST` and `REG` |
| caches | the port is not coherent. Linux runs `dc civac` over what it wrote, then `dsb sy`, before the hand-over, and over what it will read, after the hand-over back and before the first read. It never touches memory the logic owns. (General ARM knowledge; the copy test of S must prove it on the board) |

**Rules against hanging.** if_check.py has a small model of each case: with these rules every stop ends, without any single one of them the model hangs or loses something.

| Rule | |
|---|---|
| R1 | CTRL.RESET empties the queues and resets the circuits of the data path. **It changes no register**: bases, POINTS, LIMIT, JOB_*, mailbox, ERR, counters and chunk table fall back with `rst_n` only |
| R2 | A write burst starts only when all its data are in the buffer of the master (`xs_wr` does it). So STOP never waits for data that a stopped read should have brought |
| R3 | A user asks for a read only when it can take every beat at once: its `rd_ready` is 1 from the command to the last beat. The data of all users come over the same wires in the order of the commands |
| R4 | `xu_pages` reads the CRC word of a page before the page |
| R5 | RESET = 1 acts like STOP, waits for QUIET, then pulls `dp_rst_n` down for at least 16 cycles and for as long as RESET is 1. Without QUIET it never resets |
| R6 | `xu_cpu` copies an access of the Ibex into registers of its own and ends it there, whatever CPU_RUN does meanwhile; an answer that nobody waits for is thrown away. CPU_RUN = 1 releases the Ibex only after that |
| R7 | A PROG read never enters the arbiter of the register bus, and every register answers within 16 cycles. So AXI-Lite always gets through, also when the memory does not answer and TIMEOUT has not come yet |
| R8 | When `halt` is 1, `xu_cpu` answers a PROG read that `kv_mem` has not taken, or whose data are missing once QUIET is 1, with 0xDEADBEEF |

**AXI4 port:** one per image, 128 data bits, 40 address bits, INCR, at most 16 beats, one ID, inside 256 aligned bytes (so never over 4 KiB or a chunk), to a non-coherent HP port.

## 4. Registers

Register bus as on `ctl_core`: `reg_valid` soc/ctl_core:72, `reg_ready` soc/ctl_core:73, `reg_write` soc/ctl_core:74, `reg_addr` soc/ctl_core:75, `reg_wdata` soc/ctl_core:76, `reg_strb` soc/ctl_core:77, `reg_rdata` soc/ctl_core:78. The master holds everything until
`reg_ready`; read data count in the ready cycle; `reg_strb` is 0 on reads. There is no error line: an unknown address answers 0xDEADBEEF and raises `REG`, as does a write with
`reg_strb` other than 1111 or to a register of kind r (it changes nothing). `kv_common` decodes: 0x100 to 0x1FF go to the block of the image, which answers also for its own holes; all others are its own.
Every register answers within 16 cycles (core and `xs_axil` give up after `REG_LIMIT` = 4,096<!--reg_limit-->).
AXI-Lite: 64 KiB window at 0xA0000000, same offsets. Ibex: 0x30000000 + offset; 0x30F00000 on reads PROG (only the Ibex, read only, one DDR read of 16 bytes per word; a write raises nothing and is lost).
Two masters in image N: `xu_cpu` serves them in turn, one access at a time, and tells `xu_regs` who it is (`reg_src`, 1 = Ibex).
rw = software writes and reads; r = read only; w = write has an effect, reads 0; c = counter, cleared by `CNT_CLR`. All are 32 bits wide, unnamed bits 0. Value after `rst_n` 0 unless given; CTRL.RESET changes none (R1).

### 4.1 Common (both images, kv_common)
| Offset | Name | | Meaning |
|---|---|---|---|
| 0x000 | ID | r | 0x4B564631 "KVF1" or 0x4B564E31 "KVN1" |
| 0x004 | VERSION | r | [31:16] contract = 2, [15:0] build number |
| 0x008 | SOURCE | r | first 8 digits of the commit |
| 0x00C | CTRL | rw | [0] RESET of the data path (R5), 1 after configuration. [1] STOP. [2] CPU_RUN (N): 0 holds the Ibex in reset (R6) |
| 0x010 | STATUS | r | [0] QUIET: nothing under way on AXI, [1] READY: reset over, circuits initialised, [2] BUSY: a job or order is queued or under way, [3] ERROR, [4] CPU_HANG, [5] CPU_SLEEP |
| 0x014 | ERR | rw | sticky bits of 4.4; writing 1 clears a bit. Errors of the memory port come back at once until a CTRL.RESET has cleared the masters |
| 0x018 | ERR_INFO | r | of the first error: [31:27] bit number, [22:0] page (F: of the channel, its job: JOB_RESULT; N: of PLAIN) or order number |
| 0x01C | TIMEOUT | rw | cycles without progress (no burst, page or order ends) while BUSY; 5,000,000<!--timeout--> after reset = 0.1 s at 50 MHz |
| 0x020 | CYCLES | c | cycles while BUSY |
| 0x024 | RD_BURSTS | c | read bursts finished |
| 0x028 | WR_BURSTS | c | write bursts finished |
| 0x02C | CNT_CLR | w | 1 clears all counters (and the number of the next job); only while not BUSY |
| 0x030 | SCRATCH | rw | for the first test |
| 0x400-0x7FC | CHUNK | rw | chunk table, 256<!--chunks--> entries; only while RESET = 1 and QUIET = 1, otherwise a write raises `REG` and a read gives 0 |

### 4.2 Image F (f_regs)
| Offset | Name | | Meaning |
|---|---|---|---|
| 0x100 | JOB_PAGE | rw | [22:0] first page of the channel |
| 0x104 | JOB_COUNT | rw | [15:0] pages, 1 or more: 216<!--piece_pages--> for a piece, 1 for a label |
| 0x108 | JOB_RAW | rw | [30:0] offset of its first raw page, 4 KiB aligned |
| 0x10C | JOB_OUT | rw | [30:0] offset of the first plain page, 4 KiB aligned |
| 0x110 | JOB_CRC | rw | [30:0] offset of the first CRC word |
| 0x114 | JOB_PUSH | w | queues the five values above. Jobs are numbered 0, 1, 2 .. since CNT_CLR; the value written does not matter |
| 0x118 | JOB_STATE | r | [7:0] free places of the queue (16 when empty), [15:8] jobs queued or under way |
| 0x11C | JOB_DONE | c | jobs finished |
| 0x124 | PG_ASKED | c | pages asked of hbf_rd_core |
| 0x128 | PG_GOOD | c | pages written, CRC word included |
| 0x12C | PG_LOST | c | pages with a beat whose status is not 0 or 5; the page is not written, its CRC word becomes 0xFFFFFFFF |
| 0x134-0x148 | PG_CORR | c | six counters: pages that the core could read (`pe_uecc` and `pe_erased` 0) and whose worst word had 1, 2, .. 6 corrected cells (`pe_ncorr`) |
| 0x14C | SENSES | c | SENSE commands taken by nand_ssd |
| 0x180-0x1BC | JOB_RESULT | r | 16<!--queue--> words: job j leaves its result in word j mod 16<!--queue-->: [31:16] the low 16 bits of j, [15:0] its lost pages. Linux reads it after JOB_DONE > j and before it pushes job j + 16<!--queue--> |

### 4.3 Image N (xu_regs)
| Offset | Name | | Meaning |
|---|---|---|---|
| 0x100 | TOK_BASE | rw | offset of TOK |
| 0x104 | OUT_BASE | rw | offset of OUT |
| 0x108 | PLAIN_BASE | rw | offset of PLAIN |
| 0x10C | CRC_BASE | rw | offset of CRCX |
| 0x110 | PROG_BASE | rw | offset of PROG |
| 0x114 | POINTS | rw | [31] 1 = set: an order while it is 0 raises `BAD_CMD`. Signed: [5:0] exp_i, [13:8] exp_o, [21:16] exp_d. Change only while not BUSY |
| 0x118 | LIMIT | rw | [0] 1: gate at most 10, up within -10 .. 10. 0 is the circuit without the limit: wrong for GLM |
| 0x120 | ORDER | w | one order: [31:28] code: 1 LOADX, 2 PART, 3 SUM. LOADX and SUM: [5:0] token. PART: [8] kind (0 gate+up, 1 down), [6:4] k, [3:0] channel |
| 0x124 | ORDER_STATE | r | [7:0] free places (16 when empty), [15:8] orders queued or under way |
| 0x128 | ORDER_DONE | c | orders finished, in order |
| 0x12C | ORD_AXI | c | orders accepted from AXI-Lite |
| 0x130 | ORD_CPU | c | orders accepted from the Ibex |
| 0x134 | PG_READ | c | pages given to the slice with a right CRC |
| 0x138 | PG_CRC | c | pages with a wrong CRC |
| 0x13C | PG_FATAL | c | `ev_fatal` pulses of the four lanes |
| 0x140 | TOK_DONE | c | SUM orders finished |
| 0x144 | HIT_GATE | c | gate sums above 10 |
| 0x148 | HIT_UP | c | up sums beyond 10 on either side |
| 0x180 | MB_CMD | rw | Linux writes 1 = run; the program first sets MB_STATE to 0x22, then writes 0 here |
| 0x184 | MB_TOKENS | rw | Linux: tokens of this run, 1 to 3<!--tok_per_load-->: one group at most, because nothing tells the program when Linux has loaded the next |
| 0x188 | MB_STATE | rw | program: 0x11 ready, 0x22 running, 0x33 done, 0xEE failed |
| 0x18C | MB_ERR | rw | program: 1 an order did not end in 2 x TIMEOUT, 2 ERR is not 0, 3 bad MB_FIRST or MB_TOKENS, 4 trap or bus error |
| 0x190 | MB_INFO | rw | program: number of the order, or mcause |
| 0x194 | MB_BEAT | rw | program: counts up at every order |
| 0x198 | MB_FIRST | rw | Linux: first token of this run; MB_FIRST + MB_TOKENS at most 64<!--max_tok--> |

### 4.4 Bits of ERR
| Bit | Name | Image | Raised when |
|---|---|---|---|
| 0 | AXI_RD | both | a read answer is an error |
| 1 | AXI_WR | both | a write answer is an error |
| 2 | CHUNK | both | an entry of the chunk table is not valid |
| 3 | TIMEOUT | both | see TIMEOUT; also the masters, when a handshake is missing for so long |
| 4 | REG | both | unknown address, a write that is refused, or a register that answered late; does not stop the image |
| 5 | LOST_CMD | both | a push without a free place |
| 6 | BAD_CMD | both | job: count 0, not aligned, pages beyond 2^23. Order: unknown code, a down part without all 16 gate+up parts of its k before it, SUM without all 256 parts, any order before LOADX or without POINTS |
| 7 | PROTO | both | RLAST at the wrong beat, or an answer nobody asked for |
| 8 | CRC | N | a page of PLAIN does not match CRCX |
| 9 | LANE | N | `ev_fatal` |
| 10 | TOKEN | N | CRC of a token record is wrong |
| 11 | HANG | N | `hang` of ctl_core |
| 16 | PG_LOST | F | a page could not be read; does not stop the image. JOB_RESULT says which job |
| 17 | RANGE | F | the core asked for a page outside the job |
| 18 | NAND | F | a command other than SENSE, a request for an empty latch, or a SENSE for a plane that is not idle |

## 5. Modules

Names, directions and widths are those of [if_ports.sv](if_ports.sv); it also has the joined tops. One clock `clk`. `rst_n` of `kv_*`, `xs_*`, `xu_cpu`, `xu_regs` and `f_regs` is the reset after configuration; all
others get `dp_rst_n` (nand_ssd: `core_rst_n`). valid/ready: a transfer happens when both are 1; what is offered stays until then. `*_off` are byte offsets without their last bits.

### 5.1 kv_mem (S2): S's masters for several users
| Port | Meets | Rule |
|---|---|---|
| `rc_valid[NR-1:0]`, `rc_off[NR-1:0][31:4]`, `rc_beats[NR-1:0][28:0]` in, `rc_ready[NR-1:0]` out | `cmd_*` of `xs_rd` | one read command {first beat, beats of 16 bytes, 1 or more}; one at a time over all users, in turn. At most 288<!--page_beats--> beats each, so nobody waits longer than two pages |
| `rd_valid[NR-1:0]`, `rd_data[127:0]`, `rd_last` out, `rd_ready[NR-1:0]` in | `q_*` of `xs_rd` | data of the command under way; rule R3 |
| `wc_valid`, `wc_off[31:4]`, `wc_beats[28:0]` in, `wc_ready`, `wc_fin` out | `cmd_*`, `fin` of `xs_wr` | one writer per image, so no arbiter. `wc_fin`: every byte of the command is confirmed by the memory |
| `wd_valid`, `wd_data[127:0]`, `wd_strb[15:0]` in, `wd_ready` out | `d_*` of `xs_wr` | its data; may come as slowly as they like (R2) |
| `stop`, `clear`, `limit[31:0]` in, `quiet`, `err[7:0]`, `ev_rburst`, `ev_wburst` out | `xs_rd`, `xs_wr` | after an error or a stop a command simply never ends; the user waits for its reset |
| `tab_we`, `tab_a[7:0]`, `tab_d[31:0]` in, `tab_q[31:0]` out | `xs_chunks` | `tab_q` one cycle after `tab_a`, as long as no master looks up |
| `m_arvalid`, `m_araddr[39:0]`, `m_arlen[7:0]`, `m_rready`, `m_awvalid`, `m_awaddr[39:0]`, `m_awlen[7:0]`, `m_wvalid`, `m_wdata[127:0]`, `m_wstrb[15:0]`, `m_wlast`, `m_bready` out, `m_arready`, `m_rvalid`, `m_rdata[127:0]`, `m_rresp[1:0]`, `m_rlast`, `m_awready`, `m_wready`, `m_bvalid`, `m_bresp[1:0]` in | HP port | as in `xs_copy_top.v` |

Users in image N: 0 `xu_pages`, 1 `xu_tail`, 2 `xu_cpu`; its writer is `xu_tail`. Image F: `nand_ssd` reads, `page_sink` writes.

### 5.2 kv_common (S2): registers 4.1, decoder, resets
| Port | Meets | Rule |
|---|---|---|
| `reg_valid`, `reg_write`, `reg_addr[23:0]`, `reg_wdata[31:0]`, `reg_strb[3:0]`, `reg_late` in, `reg_ready`, `reg_rdata[31:0]` out | xs_axil (F), xu_cpu (N) | section 4; `reg_late` raises `REG` |
| `blk_valid` out, `blk_ready`, `blk_rdata[31:0]` in | f_regs, xu_regs | the accesses to 0x100 .. 0x1FF |
| `tab_we`, `tab_a[7:0]`, `tab_d[31:0]` out, `tab_q[31:0]` in | kv_mem | CHUNK |
| `halt`, `mem_clear`, `mem_limit[31:0]` out, `mem_quiet`, `mem_err[7:0]`, `ev_rburst`, `ev_wburst` in | kv_mem, xu_cpu | `halt` = STOP or RESET or any bit of ERR except `PG_LOST`, `REG`; `mem_clear` while `dp_rst_n` is 0; `mem_limit` = TIMEOUT. `mem_err` bit by bit to AXI_RD, AXI_WR, TIMEOUT, TIMEOUT, CHUNK, CHUNK, PROTO, PROTO |
| `dp_rst_n`, `cnt_clr` out, `dp_ready`, `dp_busy`, `dp_progress`, `dp_err[31:0]`, `dp_num[22:0]` in | f_regs, xu_regs, tops | R5. `dp_err`: a pulse per bit of 4.4, set in ERR in the next cycle; the lowest bit of the first cycle with an error goes to ERR_INFO with `dp_num`. TIMEOUT counts while `dp_busy` and neither a burst starts nor `dp_progress` pulses |
| `cpu_run` out, `cpu_hang`, `cpu_sleep` in | xu_cpu | 0 in image F |

### 5.3 xu_regs (N1): registers 4.3 and the queue of orders
| Port | Meets | Rule |
|---|---|---|
| `dp_rst_n`, `cnt_clr`, `blk_valid`, `reg_write`, `reg_addr[23:0]`, `reg_wdata[31:0]`, `reg_strb[3:0]` in, `blk_ready`, `blk_rdata[31:0]` out | kv_common | `dp_rst_n` empties the queue only |
| `reg_src` in | xu_cpu | 1: the Ibex; for ORD_CPU and ORD_AXI |
| `base_tok[31:4]`, `base_out[31:4]`, `base_plain[31:4]`, `base_crc[31:4]`, `base_prog[31:4]`, `exp_i[5:0]`, `exp_o[5:0]`, `exp_d[5:0]`, `limit` out | xu_pages, xu_tail, xu_cpu | steady while BUSY |
| `od_valid`, `od_word[31:0]` out, `od_ready`, `od_done`, `od_bad` in | xu_seq | queue of 16<!--queue-->; a place is free again at `od_done` |
| `ev_page`, `ev_crc`, `ev_num[22:0]`, `ev_fatal[3:0]`, `ev_sum`, `ev_tokcrc`, `ev_gate[2:0]`, `ev_up[2:0]`, `cpu_hang` in | xu_pages, m4_slice, xu_tail, xu_cpu | `ev_num` belongs to `ev_crc` |
| `dp_busy`, `dp_progress`, `dp_err[31:0]`, `dp_num[22:0]` out | kv_common | `dp_num`: `ev_num` for CRC, otherwise the number of the order (ORDER_DONE) |

### 5.4 xu_cpu (C): the Ibex, the arbiter of the register bus, the window to PROG
| Port | Meets | Rule |
|---|---|---|
| `s_valid`, `s_write`, `s_addr[23:0]`, `s_wdata[31:0]`, `s_strb[3:0]` in, `s_ready`, `s_rdata[31:0]` out | `reg_*` of xs_axil | served in turn with the Ibex, R7 |
| `reg_valid`, `reg_write`, `reg_addr[23:0]`, `reg_wdata[31:0]`, `reg_strb[3:0]`, `reg_src` out, `reg_ready`, `reg_rdata[31:0]` in | kv_common | `reg_src` = 1 while it is an access of the Ibex |
| `cpu_run`, `halt`, `base_prog[31:4]` in, `cpu_hang`, `cpu_sleep` out | kv_common, xu_regs; `hang` soc/ctl_core:99, `sleeping` soc/ctl_core:100 | R6, R8. Not touched by CTRL.RESET |
| `rc_valid`, `rc_off[31:4]`, `rc_beats[28:0]`, `rd_ready` out, `rc_ready`, `rd_valid`, `rd_data[127:0]`, `rd_last` in | kv_mem | offset PROG + address[19:0]; 1 beat, the word address[3:2] of it |
| `uart_rx` in, `uart_tx` out | pins | may stay open |

### 5.5 xu_pages (N1): plain pages for the four read ports of the slice
| Port | Meets | Rule |
|---|---|---|
| `ar_valid[3:0]`, `ar_id[3:0][13:0]`, `ar_addr[3:0][35:0]`, `ar_len[3:0][7:0]`, `ar_user[3:0][8:0]` in, `ar_ready[3:0]` out | `ar_valid` m4_slice:62, `ar_ready` m4_slice:63, `ar_id` m4_slice:64, `ar_addr` m4_slice:65, `ar_len` m4_slice:66, `ar_user` m4_slice:67 | 64 beats each (`cfg_burst` is tied to 1); `ar_addr` = `plain_page` x 4,096<!--data-->; `ar_user` is ignored |
| `r_valid[3:0]`, `r_id[3:0][13:0]`, `r_data[3:0][511:0]`, `r_user[3:0][8:0]` out, `r_ready[3:0]` in | `r_valid` m4_slice:68, `r_ready` m4_slice:69, `r_id` m4_slice:70, `r_data` m4_slice:71, `r_user` m4_slice:72 | id of the request, beats of a page in order. `r_ready` is always 1 (`r_ready` hbf_rd_lane:53, its value: line 80 there), which is what R3 needs |
| `rc_valid`, `rc_off[31:4]`, `rc_beats[28:0]`, `rd_ready` out, `rc_ready`, `rd_valid`, `rd_data[127:0]`, `rd_last` in | kv_mem | per page first 1 beat with its CRC word (`CRC_BASE` + 4 x page), then 256<!--plain_beats--> beats (R4) |
| `base_plain[31:4]`, `base_crc[31:4]` in; `ev_page`, `ev_crc`, `ev_num[22:0]` out | xu_regs | one pulse per page: `ev_page` right, `ev_crc` wrong |

Status sits in `r_user[5:2]` (`st` hbf_rd_lane_ctl:253). All beats get 0; the **last** beat of a page gets 4 when its CRC is wrong. The lane judges a page by its worst
beat (hbf_rd_lane header), so no page has to be stored before it is passed on. `ev_crc` and `ev_fatal` raise `halt`; then no memory write starts any more and no SUM of that token ends.

### 5.6 xu_seq (N1): orders to parts
| Port | Meets | Rule |
|---|---|---|
| `od_valid`, `od_word[31:0]` in, `od_ready`, `od_done`, `od_bad` out | xu_regs | taken in order, `od_done` pulses in order; `od_bad` instead of it for `BAD_CMD` |
| `pt_valid`, `pt_kind`, `pt_layer[1:0]`, `pt_page[21:0]` out, `pt_ready`, `pt_slot[4:0]` in | `pt_valid` m4_slice:31, `pt_ready` m4_slice:32, `pt_kind` m4_slice:33, `pt_layer` m4_slice:34, `pt_page` m4_slice:35, `pt_slot` m4_slice:36 | for every PART as soon as its LOADX is done (the record gives the place), before its tokens; `pt_page` = `lane_page(place, channel, part)`, `pt_layer` 0; keep `pt_slot` of the transfer |
| `tk_valid`, `tk_slot[4:0]`, `tk_tag[7:0]`, `tk_tok[6:0]`, `tk_x[8:0]`, `tk_last` out, `tk_ready` in | `tk_valid` m4_slice:37, `tk_ready` m4_slice:38, `tk_slot` m4_slice:39, `tk_tag` m4_slice:40, `tk_tok` m4_slice:41, `tk_x` m4_slice:42, `tk_last` m4_slice:43 | one lot: `tk_tok` 1, `tk_last` 1, `tk_tag` = {kind, k[2:0], channel[3:0]}, `tk_x` = 0 for gate+up, 256<!--x_words--> + 128<!--h_words--> x (k mod 2) for down |
| `lx_valid`, `lx_tok[5:0]` out, `lx_ready`, `lx_done`, `place[7:0][7:0]` in | xu_tail | LOADX |
| `gp_valid`, `gp_tag[7:0]` in | xu_tail | one pulse per group of results stored: 8<!--grps_gu--> per part, then the part is done |
| `sm_valid`, `sm_tok[5:0]` out, `sm_ready`, `sm_done` in | xu_tail | SUM |

When tokens (`tk_*`) may go: gate+up of k: all down parts of k-2 are done (their inputs are overwritten). Down of k: all 128<!--h_words--> words of k are written. LOADX and SUM: everything before them is done.
Nothing goes in the first 8 cycles after the reset (mac_tile_fp4 header).

### 5.7 xu_tail (N2): inputs, hidden values, results
| Port | Meets | Rule |
|---|---|---|
| `y_room[1:0]` out, `yg_valid` in | `y_room` m4_slice:86, index 0 of `yg_valid` m4_slice:87 | results have no ready. [1] = 1; [0] = (places for groups) - (groups stored) - (groups started by `yg_valid` whose results are not there yet) is at least 1. Groups under way count: the next one may start before the last has come out of the tile |
| `y_valid`, `y_tag[8:0]`, `y_grp[5:0]`, `y_data[3:0][7:0][57:0]` in | index 0 of `y_valid` m4_slice:89, `y_tag` m4_slice:90, `y_grp` m4_slice:91, `y_data` m4_slice:93 | `y_tag` = {0, `tk_tag`}; 20 fraction bits. A gate+up group comes every 288<!--beats_grp_gu--> cycles at most often, a down group every 144<!--beats_grp_d--> |
| `x_we[3:0]`, `x_row[3:0][0:0]`, `x_addr[3:0][6:0]`, `x_data[3:0][71:0]` out | `x_we` m4_slice:56, `x_row` m4_slice:57, `x_addr` m4_slice:58, `x_data` m4_slice:59 | word a goes to bank a mod 4, address a/4, row 0; {scale, 16 codes} |
| `lx_valid`, `lx_tok[5:0]`, `sm_valid`, `sm_tok[5:0]` in, `lx_ready`, `lx_done`, `place[7:0][7:0]`, `gp_valid`, `gp_tag[7:0]`, `sm_ready`, `sm_done` out | xu_seq | `place` from the record, steady until the next LOADX |
| `rc_valid`, `rc_off[31:4]`, `rc_beats[28:0]`, `rd_ready` out, `rc_ready`, `rd_valid`, `rd_data[127:0]`, `rd_last` in | kv_mem | record at `TOK_BASE` + 4,352<!--tok_rec--> t; a wrong CRC raises `TOKEN`, and `lx_done` does not come |
| `wc_valid`, `wc_off[31:4]`, `wc_beats[28:0]`, `wd_valid`, `wd_data[127:0]`, `wd_strb[15:0]` out, `wc_ready`, `wc_fin`, `wd_ready` in | kv_mem | result at `OUT_BASE` + 16,384<!--out_rec--> t + 4 x number |
| `exp_i[5:0]`, `exp_o[5:0]`, `exp_d[5:0]`, `limit`, `base_tok[31:4]`, `base_out[31:4]` in; `ev_gate[2:0]`, `ev_up[2:0]`, `ev_tokcrc` out | xu_regs | counts of this cycle, 0 to 4 |

| Inside | Meets | Rule |
|---|---|---|
| four gates and four ups at a time | `y` vec/swiglu_lane:13, `ei_i` vec/swiglu_lane:9, `eo_i` vec/swiglu_lane:10, `ps` vec/swiglu_lane:14, `pe` vec/swiglu_lane:15, `pm` vec/swiglu_lane:16 | lane p = y_data[p]; `eo_i` = exp_o - 254 (`eo` vec/swiglu_q4:47); 16 products then go to `fp4_quant` |
| down sums to BF16 | `a` vec/vec_fix2f:17, `exp_i` vec/vec_fix2f:16 | with exp_d |
| `eng_reduce` unchanged, `cfg_gd` 8<!--grps_d--> | `rd` engine/eng_reduce:21, `pr_addr` engine/eng_reduce:25, `pd_valid` engine/eng_reduce:26, `b_data` engine/eng_reduce:31, `o_token` engine/eng_reduce:35, `o_index` engine/eng_reduce:36, `o_data` engine/eng_reduce:38 | for c = 0..15, k = 0..7: `token` = c, `gate` = gate[k], `row` = {k, c}, `last` = (k = 7). `pr_addr` = {row, group[3:0]}. Out: channel = `o_token`, group = `o_index`[5:2], lane = `o_index`[1:0], number by `output()` |

### 5.8 Where one channel plays all 16: what waits where
| Step (token t, expert slot k) | Held in | Size |
|---|---|---|
| LOADX | activation RAM of the slice, words 0 on | 256<!--x_words--> x 72 bits |
| gate+up of channels 0..15, one after the other | each group gives 16 hidden values = word `hidden_word` | |
| all 2,048<!--width--> hidden values of k collected | activation RAM, two halves for k even and odd; 512<!--xa_words--> words in all | 2 x 128<!--h_words--> x 72 bits |
| down of channels 0..15 | down store in xu_tail, address {k, channel, group}, written in BF16 | 1,024<!--store_words--> x 512 bits = 65,536<!--store_bytes--> bytes |
| after k = 7: SUM, 16 times 8 terms | FP32 straight to OUT | 16,384<!--out_rec--> bytes |

One token = 258<!--orders_tok--> orders, 256<!--parts_tok--> of them parts, 27,648<!--token_pages--> pages. The pages of a down part may be fetched while its gate+up still computes.
**Bench of N1:** a planted wrong weight bit must meet an activation that is not 0, otherwise the sum is rightly the same.

### 5.9 f_regs (F): registers 4.2 and the order of the jobs
| Port | Meets | Rule |
|---|---|---|
| `dp_rst_n`, `cnt_clr`, `blk_valid`, `reg_write`, `reg_addr[23:0]`, `reg_wdata[31:0]`, `reg_strb[3:0]` in, `blk_ready`, `blk_rdata[31:0]` out | kv_common | `dp_rst_n` empties the queue only |
| `core_rst_n` out, `core_idle` in | hbf_rd_core, nand_ssd; `idle` hbf/hbf_rd_core:73 | see "Between two jobs" |
| `jb_start`, `jb_page[22:0]`, `jb_count[15:0]`, `jb_raw[31:4]`, `jb_out[31:4]`, `jb_crc[31:2]` out, `jb_done`, `jb_lost[15:0]` in | nand_ssd, page_sink | one job at a time; values steady from `jb_start` until the next one. `jb_done` after the last write answer |
| `ev_ask`, `ev_good`, `ev_lost`, `ev_num[22:0]`, `ev_sense`, `ev_range`, `ev_misuse` in | page_sink, nand_ssd | counters; PG_LOST, RANGE, NAND. `ev_num`: page of the channel, belongs to `ev_lost` |
| `pe_valid[1:0]`, `pe_ncorr[1:0][2:0]`, `pe_uecc[1:0]`, `pe_erased[1:0]` in | `pe_valid` hbf/hbf_rd_core:101, `pe_ncorr` hbf/hbf_rd_core:104, `pe_uecc` hbf/hbf_rd_core:105, `pe_erased` hbf/hbf_rd_core:106 | PG_CORR; both channels may pulse in one cycle |
| `dp_ready`, `dp_busy`, `dp_progress`, `dp_err[31:0]`, `dp_num[22:0]` out | kv_common | `dp_ready`: the core was `idle` once after the reset |

**Between two jobs** `core_rst_n` is low for 16 cycles, then f_regs waits for `core_idle` (the ID table takes 512 cycles) before `jb_start`. Reason: the core keeps two pages per plane, and the
same expert has the same page numbers in all 16 channels; without this an old page of another channel would come back without any error. Low only when `core_idle` = 1 and `jb_done` has come, or with `dp_rst_n`.
A piece takes at least 331,776<!--piece_cycles--> cycles behind four serial decoders, so the reset costs nothing that matters.

### 5.10 nand_ssd (F): the flash cells of hbf_rd_core
| Port | Meets | Rule |
|---|---|---|
| `nc_valid[1:0]`, `nc_op[1:0][2:0]`, `nc_plane[1:0][3:0]`, `nc_row[1:0][18:0]` in, `nc_ready[1:0]` out | `nc_valid` hbf/hbf_rd_core:126, `nc_ready` hbf/hbf_rd_core:127, `nc_op` hbf/hbf_rd_core:128, `nc_plane` hbf/hbf_rd_core:129, `nc_row` hbf/hbf_rd_core:130 | only SENSE (0); page = {row, plane}; `nc_lvl` ignored |
| `np_data[15:0]`, `np_idle[15:0]` out | `np_data` hbf/hbf_rd_core:132, `np_idle` hbf/hbf_rd_core:133 | `np_idle` = array idle and sense latch empty, low at least one cycle after a SENSE; `np_data` = the whole page is in the I/O latch, low at least one cycle between two pages |
| `nd_valid[1:0]`, `nd_plane[1:0][3:0]`, `nd_beat[1:0][4:0]`, `nd_free[1:0]` in | `nd_valid` hbf/hbf_rd_core:134, `nd_plane` hbf/hbf_rd_core:135, `nd_beat` hbf/hbf_rd_core:136, `nd_free` hbf/hbf_rd_core:137 | beat b asks for words 2b and 2b+1 |
| `nq_valid[1:0]`, `nq_data[1:0][1151:0]` out | `nq_valid` hbf/hbf_rd_core:138, `nq_data` hbf/hbf_rd_core:139 | 8 cycles after `nd_valid`, always; [575:0] = word 2b |
| `rc_valid`, `rc_off[31:4]`, `rc_beats[28:0]`, `rd_ready` out, `rc_ready`, `rd_valid`, `rd_data[127:0]`, `rd_last` in | kv_mem | raw page at `JOB_RAW` + (page - `JOB_PAGE`) x 4,608<!--raw-->, 288<!--page_beats--> beats; asked only with a free latch for all of it (R3) |
| `jb_page[22:0]`, `jb_count[15:0]`, `jb_raw[31:4]` in, `ev_sense`, `ev_range`, `ev_misuse` out | f_regs | |

A page outside the job is answered with cells that are all 1: the core calls it erased (status 7), the sink calls it lost. It never invents data.
Model for the bench and the meaning of every pin: header of `tb/hbf/nand_model.sv`. What is tied off on the core: `if_top_f`.

### 5.11 page_sink (F): asks for the pages, writes them, counts
| Port | Meets | Rule |
|---|---|---|
| `ar_valid[3:0]`, `ar_id[3:0][13:0]`, `ar_addr[3:0][35:0]`, `ar_len[3:0][7:0]`, `ar_user[3:0][8:0]` out, `ar_ready[3:0]` in | `ar_valid` hbf/hbf_rd_core:76, `ar_ready` hbf/hbf_rd_core:77, `ar_id` hbf/hbf_rd_core:78, `ar_addr` hbf/hbf_rd_core:79, `ar_len` hbf/hbf_rd_core:80, `ar_user` hbf/hbf_rd_core:81 | page p on port p mod 4, `ar_addr` = {0, p, 12 zeros}, `ar_len` 63, `ar_user` = 4 (batch hint); no more pages open than page_sink has room for, each open page of a port with its own id |
| `r_valid[3:0]`, `r_id[3:0][13:0]`, `r_data[3:0][511:0]`, `r_last[3:0]`, `r_user[3:0][8:0]` in, `r_ready[3:0]` out | `r_valid` hbf/hbf_rd_core:82, `r_ready` hbf/hbf_rd_core:83, `r_id` hbf/hbf_rd_core:84, `r_data` hbf/hbf_rd_core:85, `r_last` hbf/hbf_rd_core:87, `r_user` hbf/hbf_rd_core:88 | data are already descrambled. Beats of a page in order; pages in any order and mixed. `r_ready` may be low |
| `wc_valid`, `wc_off[31:4]`, `wc_beats[28:0]`, `wd_valid`, `wd_data[127:0]`, `wd_strb[15:0]` out, `wc_ready`, `wc_fin`, `wd_ready` in | kv_mem | plain page i to `JOB_OUT` + 4,096<!--data--> i, then its CRC to `JOB_CRC` + 4 i. **Every page of a job writes its CRC word**, a lost one 0xFFFFFFFF, so no old value stays. A command belongs to one page; commands of 256<!--plain_beats--> beats are fastest, because the next one waits for the answer of the last |
| `jb_start`, `jb_page[22:0]`, `jb_count[15:0]`, `jb_out[31:4]`, `jb_crc[31:2]` in, `jb_done`, `jb_lost[15:0]`, `ev_ask`, `ev_good`, `ev_lost`, `ev_num[22:0]` out | f_regs | |

## 6. Sequences

**Who starts whom.** A person starts `kvrun` (as root). It pins the chunks and lives until the last result is saved, through every change of image, because the chunks live only as long as it does. It
calls `kv_image.sh load n|f` and `kv_image.sh unload` (S2, from the functions of S's `run_shell.sh`): load puts image and clock in place, unload takes it out, neither looks at registers, exit code 0 = done. At the end
kvrun has the starter image put back (`kv_image.sh starter`).

The steps below are run by if_check.py on a model of registers and memory; it also leaves out every single line once, and each time the model must object. `name = value` writes, `wait` polls, `data` fills an area
with the input of the group, `read` looks and logs. `groups` repeats its steps for every group of section 3.

```steps
LOAD I:
  kv_image load I                       # every register has its value after rst_n, the chunk table is empty
  read ID                               # wrong ID or VERSION: FAIL
  read VERSION
  CHUNK = table
  TIMEOUT = 5000000
  N: PROG_BASE = 0x0
  N: TOK_BASE = 0x10000
  N: CRC_BASE = 0x80000
  N: OUT_BASE = 0x200000
  N: PLAIN_BASE = 0x400000
  N: POINTS = points                    # from experts.txt, bit 31 set
  N: LIMIT = 1
  CTRL = 0                              # RESET ends
  wait STATUS.READY
  CNT_CLR = 1
  ERR = 0xFFFFFFFF

UNLOAD:                                 # also on every other way out of kvrun, signals too
  CTRL = STOP                           # CPU_RUN falls as well
  wait STATUS.QUIET                     # at most 1 s, otherwise see below
  kv_image unload

M1A:                                    # milestone 1, orders over AXI-Lite
  fill OUT                              # 0xFF
  do LOAD N
  groups:
    data PLAIN                          # from IMAGE.plain
    data CRCX                           # from IMAGE.crc
    data TOK                            # from tokens.bin
    ORDER = orders(first, tokens)       # as places are free
    wait ORDER_DONE
  read results                          # ERR and all counters, POINTS, LIMIT: into the log
  save OUT                              # sums.bin
  do UNLOAD

M1I:                                    # milestone 1, orders from the Ibex
  fill OUT
  data PROG
  do LOAD N
  CTRL = CPU_RUN
  wait MB_STATE 0x11
  groups:
    data PLAIN
    data CRCX
    data TOK
    MB_FIRST = first
    MB_TOKENS = tokens
    MB_CMD = 1
    wait MB_CMD 0                       # taken: from here on MB_STATE belongs to this run
    wait MB_STATE 0x33                  # 0xEE: FAIL
  read results
  save OUT
  do UNLOAD

M2:                                     # milestone 2: no weight byte comes from Linux
  fill OUT
  data PROG
  groups:
    fill PLAIN                          # 0xA5
    do LOAD F
    jobs:                               # the 16 label pages, then every piece (chosen expert, channel)
      data RAW                          # a free slot, from the SSD with O_DIRECT
      JOB_PAGE = page
      JOB_COUNT = count
      JOB_RAW = slot
      JOB_OUT = out
      JOB_CRC = crc
      JOB_PUSH = 1
    wait JOB_DONE
    read JOB_RESULT                     # lost pages: push the piece once more
    read CRCF                           # every page against IMAGE.crc; labels against label_head
    read results
    do UNLOAD
    data CRCX                           # from IMAGE.crc, never from CRCF
    data TOK
    do LOAD N
    CTRL = CPU_RUN
    wait MB_STATE 0x11
    MB_FIRST = first
    MB_TOKENS = tokens
    MB_CMD = 1
    wait MB_CMD 0
    wait MB_STATE 0x33
    read results
    do UNLOAD
  save OUT
```

| Run | Passes when |
|---|---|
| all | every sum equals the reference (`verdict.py`); POINTS and LIMIT = 1 read back as written; ERR = 0 (F: PG_LOST may stand if every lost page was brought by a second job) |
| N | PG_READ = 27,648<!--token_pages--> x tokens; TOK_DONE = tokens; 258<!--orders_tok--> x tokens orders: M1A all in ORD_AXI and none in ORD_CPU, M1I and M2 the other way round |
| F | PG_ASKED = pages of all jobs = PG_GOOD + PG_LOST; PG_LOST = sum of JOB_RESULT[15:0]; **the last job of every piece and label has lost 0**; CRCF equal. The log gives the number of second jobs |
| M2 | the sums equal those of M1I |

| What goes wrong | What happens |
|---|---|
| no QUIET within 1 s | do not unload, say FAIL, leave the image in place, keep the chunks pinned (kvrun stays alive); only a restart helps. A port that is cut off in the middle of a burst can hang the board |
| SSD: short read, error, device gone | kvrun reads again twice, re-opens by its stable name; then FAIL. The logic never sees such a slot |
| lost page in F | JOB_RESULT names the job, so the piece; its pages are those with 0xFFFFFFFF in CRCF. kvrun reads the piece from the SSD again and pushes the same job again. Lost twice = FAIL. Going on anyway ends in N with CRC (planted test of milestone 2) |
| wrong CRC, AXI error, bad chunk, lane error | the image stops itself, ERR and ERR_INFO say why; kvrun does UNLOAD, FAIL |
| an order or job never ends | TIMEOUT in the logic; the program writes MB_ERR 1; kvrun has its own limit of 10 s without a counter moving |
| the Ibex hangs | CPU_HANG, HANG; UNLOAD, FAIL |
| program does not start | MB_STATE stays 0 for 1 s: FAIL |

## 7. Files between programs

| File | Format | From -> to |
|---|---|---|
| `rec.npz` | recorded layer, `ref/record_layer.py` | PC -> mkcase.py |
| `case.npz` | the arrays of `glm_moe_ref.py --expect`: x_code, x_scale, pick, gate, points, shifts, sum_limit, .. | mkcase.py -> verdict.py |
| `tokens.bin` | `token_record` of every token, one after the other, token 0 first; kvrun checks the CRC and copies them unchanged | mkcase.py -> kvrun |
| `experts.txt` | line 1: `image layer exp_i exp_o exp_d tokens`, `image` = name of the image (section 2): another image on the SSD = FAIL; then per token its 8 experts in slot order | mkcase.py -> kvrun |
| `IMAGE.json`, `IMAGE.crc`, `IMAGE.plain` | section 2 | image tool, mkcrc.py -> kvrun |
| `sums.bin` | 16,384<!--out_rec--> bytes per token as in OUT | kvrun -> verdict.py |
| `hw.npz` | `sum` [tokens, 4,096<!--hidden-->] u32, `which` = `limit` or `today`, `points`, both as read back from LIMIT and POINTS: what `--hw` of the reference takes | verdict.py |
| `run.log` | `RESULT name value` per register and check; last line `PASS <run>` or `FAIL <run> <reason>` | kvrun, verdict.py |

Exit codes as in the reference: 0 passed, 1 failed, 3 incomplete.
**The reference must use the weights of the image.** `glm_moe_ref.py` alone keeps the published scales of the down matrices and puts 2^k/G into the gate words; `--scale round` rounds 2^k/G into these scales as well. So its
own `sum_limit` belongs to another image. `mkcase.py` therefore gives `compare()` an object of its own in place of `Loaded`: `fp4(e)` = the three matrices taken from the image with `Layout.unlay`, `factor(e)` = 1,
`shifts` = `numbers.k` of the manifest, `values(e)` = the same matrices as numbers (`fp4_values(code, scale, 2^-k)`), `sha` = a dict that `fp4` fills as in `Loaded`. That is all `compare()` asks of it.
Call `verdict()` with `original` = False. Gate words are then weight x 2.5 and nothing else.

## 8. Clock and reset

| What | Rule |
|---|---|
| clock | one per image, from the processor side, 50 MHz first; every output to another module of 5 comes from a register or is a valid/ready answer |
| `rst_n` | active low, released in step with the clock, low for at least 16 cycles after configuration. Benches begin with 1 and then give a real falling edge (assertion `a_held` of pe_row_fp4) |
| `dp_rst_n` | made by `kv_common` from `rst_n` and CTRL.RESET (R5): every circuit of section 5 except `kv_*`, `xs_*`, `xu_cpu` and the registers; those keep what software wrote (R1) |
| Ibex | its own reset inside `xu_cpu` = `rst_n` and CPU_RUN (R6) |
| READY | 8 cycles after release in N; the core `idle` in F |
| unloading | UNLOAD of section 6, always |

## 9. Still the owner's to decide

1. Is the 4-bit build of GLM-5.3-Flash accepted, and who downloads layers 0 to 3 and makes the image, its CRC file and the plain file (a PC)?
2. May the X31 be erased, which size has it, and is it on the board of the other agent?
3. May a run keep about 456<!--plan_mib--> MiB pinned as huge pages, last an hour, and leave the starter image out meanwhile?
4. Is milestone 2 with 3<!--tok_per_load--> tokens per pair of image loads enough, or are all 16 recorded tokens wanted?
