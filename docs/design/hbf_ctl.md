# Processor and DMA in the HBF base die: check, decision, processor

Two questions: does the base die need a processor, and does it need a DMA of its own that copies blocks inside the die? **Answer: a small processor yes, for jobs that are slow and
that no circuit does today; a copy engine no.** "l." = line of the specification's text (OCP HBF 0.7.0), M = measured in simulation, C = calculated, A = assumed.

## 1. For the decision
1. **No copy engine in the base die.** It would save 0.18 % of the link, 0.35 % of the HBM ports and about 0.5 W of 227 W per stack (C, M4 at full speed), and no time: the 75 us of a program and the 3 ms of an
   erase are the same whoever brings the data. The specification forbids it by its letter (l. 4958 to 4961) and gives the rewriting to the host (l. 1764 to 1769, 4990 to 4998).
2. **The DMA of the compute die does the rewriting** (`dma_ch`): it is needed anyway to load models and to store keys and values, it knows the pauses of the NPU, and only the host has a second copy if a page is lost.
3. **A processor in the base die: yes, one per stack, small.** Seven jobs of the specification have no circuit (table, "nobody"); all of them are slow. The specification takes a "Controller and Firmware engine" for
   granted (l. 3839 to 3845). It is the core of the compute die without its packet interface, in the reference clock.
4. **Nothing that the die does today depends on it.** Held in reset for ever, the die is the die of today: proven for every input and all times (section 6), not only simulated. Running, it can read every channel, but write only what the
   host allows; it can raise the heat alarm, never lower it.
5. What it does not solve: the image is lost with the supply (no way to the flash cells without changing finished blocks), and the port that the specification wants for all this, IEEE 1500, is still missing (round 2, point 10).

## 2. Every job of a processor or a DMA in the base die
| Job | Who does it today | Demanded (line) | How fast | What it should be |
|---|---|---|---|---|
| Read data: find the page, correct, repeat a read | `hbf_rd_core`, `hbf_ecc`, `hbf_route` | yes (690 to 702) | 192 GB/s per channel | **circuit**, never a program |
| Take in writes, collect 4 KiB, encode, program | `hbf_wr_core`, `hbf_blk` | yes | 3.5 GB/s per channel | circuit |
| Choose spare blocks, level the wear, retire blocks | `hbf_blk`, `hbf_blk_mem` | yes (1764 to 1769, 4952 to 4963) | per block, while the stream runs | circuit: every write and read asks it |
| Count reads, say which block has to be written again | `hbf_blk`, map by ADMIN 0x0A | yes (702, 5009 to 5012) | with every read | circuit |
| **Decide** when to write again, and do it | host (nobody until the DMA of the compute die is there) | host (4990 to 4998, 5053 to 5083) | 0.5 to 5.7 GB/s per stack | host: firmware and DMA of the compute die |
| Copy a block inside the base die | nobody | **forbidden by the letter** (4958 to 4961) | - | neither (section 3) |
| Start, load the saved tables, orderly stop, renew the own table blocks | `hbf_boot` | yes (3551 to 3558) | 0.2 s | circuit, exists |
| Resets, READY, order of the supplies | `hbf_rst`, `hbf_aon` | yes (7.2 to 7.4) | cycles | circuit, exists |
| Registers, ADMIN, log, interrupt to the host | `hbf_csr`, `hbf_log`, `hbf_sbreg` | yes (5.2, 5.9) | us | circuit, exists |
| Throttling, shutdown | `hbf_therm` per channel | yes (4.1, 9.2) | ms, must never fail | circuit, exists |
| **Read the sensors of the core dies** and raise CATTRIP from them | nobody: `tj` is one number from outside | firmware (816 to 818); code 0x15 (4340) | 1 ms | circuit for the maximum (`hbf_mcu_heat`), **processor** for the rest |
| Notice a sensor that is silent | nobody (round 2, 22) | no | 100 ms | circuit |
| **Take a new program** | nobody | yes (4436 to 4528) | seconds | circuit for the checks (`hbf_mcu_fw`), **processor** runs it |
| **Self test by software** | nobody; ADMIN 0x07 is refused | yes (4540 to 4585) | seconds | **processor**; today registers, wires, memories of its own; flash cells need a way through finished blocks |
| **One view over 16 channels, log across channels** | the host asks 16 sidebands | no | 1 ms | **processor** |
| Test port IEEE 1500, JTAG, DA | nobody | yes (3836 to 4027) | 100 MHz | circuit in front of the processor: round 2, 10 |
| Repair of vertical connections | nobody | yes (701, 4349 to 4352) | at the start | processor, once there is a test port and a map of the maker |
| Retention time of a block, refresh by temperature above 85 C | nobody (round 2, 16) | host (4984 to 5012) | hours | host; the processor can tell it (time since the last write is in no register) |
| Secure erase | `hbf_csr_job` | yes (1582) | s | circuit, exists |
| Signature of a program | nobody | "might" (4483) | - | left out: CRC-32 only |

Rule behind the last column: what every read or write waits for, and what keeps the die from burning, is a circuit. What happens once per ms or less and changes with the product is a program.

## 3. Copies inside the base die
**How much.** A block is due after 500,000 reads (RDLIM after a reset), 1,024 pages of 4 KiB: pages to write = 0.205 % of the pages read. Reads per second and step times from `results/whole_step.json`
(step model, 4 stacks of 16 flash dies; "heat limit": what the flash may do at its temperature, with experts pinned in the HBM). C, `tb/soc/hbf/calc.py`, written by the checker; the designer's own calculation gave the same, with 0.49 instead of 0.47 W.

| Per stack | M4, full speed | M4, heat limit | V4.1-Flash, full speed | V4.1-Flash, heat limit | 0.8 / 3.4 GB/s of the plan |
|---|---|---|---|---|---|
| Reads, TB/s | 2.76 | 0.60 | 2.24 | 0.51 | 0.39 / 1.66 |
| Write again, GB/s | **5.65** | 1.22 | 4.59 | 1.04 | 0.8 / 3.4 |
| Link, % of each direction | 0.184 | 0.040 | 0.150 | 0.034 | 0.026 / 0.111 |
| HBM ports, % (in and out) | 0.35 | 0.08 | 0.29 | 0.07 | 0.05 / 0.21 |
| Energy of the way over the NPU, W (of 227 at full speed) | 0.47 | 0.10 | 0.38 | 0.09 | 0.07 / 0.28 |
| Planes that program or erase, % - **the same whoever copies** | 5.3 | 1.1 | 4.3 | 1.0 | 0.7 / 3.2 |
| Time for the programs per step, 64 at a time, ms - the same | 14.0 | 13.0 | 2.7 | 0.7 | |
| Pause at the end of a step, ms | 7.0 | 7.8 | 2.1 | 2.1 | |

The plan's 0.8 to 3.4 GB/s (`soc.md`, R21) are an assumption and too small for reads at full speed: they belong to 0.39 and 1.66 TB/s. With one million reads per block and 256 pages (published values) it is 0.71 GB/s for M4.

**What it would save**: the numbers of rows 3 to 5, nothing else. A page takes 21 ns on the link and 75,000 ns in its plane: one channel's link could feed 3,500 planes, it has 128.
**What it cannot solve.** A program blocks its plane for 75 us wherever the data come from, and a reader that goes over all planes stands behind it after some 5 us (errata T3). So copies belong into pauses, and only the NPU knows
those: the window has to be sent over the link in any case. Inside the window the engine would have to read, too: 2 us in front of every 75 us, 2.7 % more; the DMA of the compute die reads the old pages before.
**What it would cost** (C, 0.0423 um2 per bit of RAM): 8 pages on their way per channel = 32 KiB = 0.18 mm2 per stack; 64, to fill a window by itself, 1.4 mm2; a second writer beside the host in front of `hbf_channel`, whose layout is under way.
**What gets worse.** (1) The host writes page 0 of a block that is being copied: the later pages of the copy would be in order for `hbf_blk`, and new and old pages stand mixed and "good". Nothing in the base die can know better.
(2) A page that cannot be corrected in the middle of a block: only the host has a second copy. (3) Host reads would meet status 0xA for blocks that nobody on the NPU is writing. (4) The known fault NEW-RD-1 (a page that moves
while its read is repeated is answered as lost) would no longer be under the control of the one who reads.

| | DMA of the compute die | Engine in the base die |
|---|---|---|
| Needed for something else | yes: loading 0.5 TB, keys and values, pinned experts | no |
| Knows the pauses | yes, same die | only if told over the link |
| Second copy of a lost page | yes, asks the host | no |
| Specification | "Host is responsible for rewriting the data" | "does not support ... the transfer of active data" |
| Time for the flash | 75 us per page and plane | the same, + 2 us in the window |
| Link, HBM, energy | 0.18 %, 0.35 %, 0.5 W | 0 |
| Page order, races with the host's writes | one writer | two writers |

**Where it would tip.** Programs of 10 us or less (cells with one bit): then copies can reach 7 % of the link; data that have to be refreshed while the NPU is off (512 GiB in 24 h = 6.4 MB/s; today flash without supply is allowed to
forget, l. 4608 to 4610); an NPU without a DMA. More reads per second or fewer reads per block do **not** tip it: with the link full of reads and every other plane programming all the time, copies are 1.0 % of the link.
What does help: 128 instead of 64 programs at a time (`hbf_wr_core`, 256 KiB more memory per channel) halves the 14 ms. That is a change of a finished block and helps the DMA of the compute die.

## 4. The processor
```
 pins, tj, ts      host (sideband of any channel, always-on offsets 0x280 to 0x2FF)
      |                     |
 +----v---------------------v-----------------------------------------------------------+
 | hbf_mcu_heat   hbf_die_aon <-> hbf_mcu_win -> bands -> strips      (as today, + a word)|
 |      |                         |        \                                              |
 | hbf_mcu_mid: registers, start and stop   hbf_mcu_fw: download, checks, which image     |
 |      |  register bus             |                 |                                   |
 | ctl_core (Ibex, no pkt_if)  hbf_mcu_link      image 0 | image 1 | data (32 KiB each)   |
 |  ROM hbf_mcu_rom                 | one wire down, one up per channel                    |
 +----------------------------------|----------------------------------------------------+
                                    v   16 x
 strip: hbf_sbreg --> hbf_mcu_ch --> registers of hbf_channel (hbf_csr)
```
One per stack, in the reference clock (100 to 200 MHz), which runs as long as the always-on supply is there. New files, all in `rtl/hbf/`: `hbf_mcu` (top), `hbf_mcu_mid`, `hbf_mcu_link`, `hbf_mcu_ch`, `hbf_mcu_win`,
`hbf_mcu_fw`, `hbf_mcu_heat`, `hbf_mcu_rom` (made by `sw/hbf/build.py`), `hbf_mcu_pkg`. The core is `rtl/soc/ctl_core.sv` with PKT = 0. **No finished file is changed**: the connections stand in `hbf_mcu_die.patch`
(`hbf_base_die`, `hbf_base_die_ch`, `hbf_die_band`: 66 lines more, 9 less); `hbf_die_aon` and all macros of the strip stay as they are. Parameter `MCU = 0` of the die leaves out everything in the middle; the ends of the wires (`hbf_mcu_ch`,
179 um2) stay in every channel, so that there is one macro of a channel, and `hbf_mcu_pkg` and `hbf_mcu_ch` have to be in the list of files in any case.

**Why serial wires.** The registers of a channel stand in its strip, up to 5 mm from the middle, in a clock of their own. A bus of 80 wires per channel through the bands would cost 1,280 wires for 1.7 us less per access;
nothing here needs that. Frames: `hbf_mcu_pkg`. What a channel samples with the reference clock leaves with the falling edge, what comes from a channel is treated as a level from another clock, as `hbf_die_aon` does it.

### What the host sees (always-on registers of any channel)
Until the program has said something about itself (its first word goes to H_STS), only H_CTL, H_STS and H_FWR can be read, everything else is 0 as today: **H_ANS = 0 means that nobody is there.**

| Offset | | |
|---|---|---|
| 0x280 H_CTL | RW | [0] run, [1] ROM only, [2] write 1: start again, [3] the program may write registers of the channels (the lock). After a reset 0; [0] = 1 if STRAP[0] is 1. The lock is looked at when a write begins: when the host closes it, one write may still be on its way for about 1 us |
| 0x284 H_STS | R | [0] runs, [1] the watchdog has bitten since the start, [3:2] last start by 0 reset or H_CTL, 1 host, 2 watchdog, 3 program, [4] a sensor is silent, [5] the program raises CATTRIP, [6] image confirmed, [11:8] starts without confirmation, [15:12] starts by the watchdog, [23:16] state of the program (`SAY_*` in `sw/hbf/hbf.h`), [27:24] STRAP |
| 0x288 H_CMD, 0x28C H_ARG | RW | command and argument; writing H_CMD rings. 1 ping, 2 read, 3 write a register of the processor's bus, 4 self test, 5 log, 6 heat limits |
| 0x290 H_ANS, 0x294 H_DATA | R | [31] still under way, [15:0] 1 good, 0x8001 unknown, 0x8002 failed; data |
| 0x298 H_FWS, 0x29C H_FWD, 0x2A0 H_FWC, 0x2A4 H_FWR | W W W R | download: bytes; word after word; check; result (codes in `hbf_mcu_fw`). An error stands until the next H_FWS, whatever is sent behind it |
| 0x2C0 to 0x2FC | R | 16 words of the program: version, rounds, channels that run or are fatal, heat, interrupts, blocks to rewrite, failed accesses, log, share, self test, errors, lost, last fault |

These offsets are free vendor space of the specification (0x204 to 0x3FF, l. 2677). The register map of the program stands in the header of `hbf_mcu_mid`.

### Start, images, download
STRAP[0] is !HALT, STRAP[1] BOOT, STRAP[2] FW_DBG, as in the specification's example (l. 801 to 802). BOOT can only be read: after a power-up there is no image to choose, and H_CTL[1] keeps the ROM from starting one. **STRAP = 0: the processor stays in reset, the die is the die of today**; the host can start it later with H_CTL[0].
The ROM (it needs no image) tests the RAM for data, checks the image in use, and jumps to it. Without a good image it stays and answers the commands 1 to 4 itself.
Its first word (0x01 in H_STS[23:16]) comes before it has added itself up: a host that rings at once waits about 1 ms for the first answer (100 MHz).
**A program that hangs.** It is ended by the first warning of the watchdog, whose routine writes down where it stood and asks for a new start: [3:2] of H_STS says 3 then, and [15:12] stays 0. Only a program whose own routine hangs as well is
ended by the bite. So the host looks at [11:8], [3:2] and the last fault (0x2F0, 0x2F4), not at the bites alone. An image that has confirmed itself once and hangs later is started again, for ever, and never dropped: it has worked, and the
other one may be older. The host sees it by the count of the log (0x2DC) and the last fault, and decides (H_CTL[1], or a new image).
**A bit that turns over in the RAM.** The RAM has no error correction. The image adds itself up without end, 32 words in every round (some 32 us of a millisecond): once through in 26 ms, in 0.26 s if it fills its 32 KiB.
If the sum is wrong it asks for a new start, and the ROM, which finds the same, takes the other image or serves alone.
A new image goes into the memory that is not in use, 32 KiB each. `hbf_mcu_fw`, a circuit, checks length, head and CRC-32 from the memory; only then the image is the one of the next start (l. 4484 to 4492, 4506 to 4508). It works with the
processor in reset. An image that has started three times without saying CONFIRM is dropped by the ROM; then the other one is used, if it is good, else the ROM.
A program can write neither its own image nor the other one (STRAP[2] = 1 lets the debugger write the one in use).
**The steps of a host:** number of bytes to H_FWS; word after word to H_FWD; any write to H_FWC; read H_FWR until [3:0] is neither 2 nor 3 (1 = good, everything from 8 on says what was wrong); 5 to H_CTL (run, start again); H_STS[6] = 1 once
the image has confirmed itself. The old image runs until the start, and stays in its memory as the way back.
If the supply of the memories fails (`vdd_ok`) while a program runs, the core stops in the same cycle, both images count as lost, the lock H_CTL[3] closes, a download is over; when the supply is back it starts from the ROM. No dip is too short:
the first edge is kept by flip-flops that need no clock for it.

### The checker's seven questions
1. **A channel that is in reset, without clock, or silent.** Off, unknown or still owing an answer: refused at once. No answer: error after LIMIT = 2,048 cycles of the reference clock (10 to 20 us); the late answer is thrown away when it comes. The register bus has no error wire: data are 0, flags in 0x044, address in 0x048. A host's request that meets one of the processor waits for its end, about 20 cycles of lclk; if the registers do not answer at all it waits as long as today (CSR_LIMIT, `hbf_sbreg`).
2. **Reset of the processor in the middle of an access.** The access goes on to its end without it (always-on reset); the answer is thrown away; the first access after the start waits for that.
3. **A wild program** cannot write any register of any channel unless the host has set H_CTL[3] (0 after every reset): the write is refused in the middle of the die, proven for a program that does anything at any time (section 6). The always-on registers ("voltages are ready", resets of the stack) and the ADMIN commands: no way at all, with or without the lock; the reset request and the jobs of a channel are registers and stand behind the lock. It can waste the port of the registers (the host waits 20 cycles per access) and can raise the heat alarm, which needs a key in the upper half of the word.
4. **Heat.** Circuits take the largest of `tj`, the 16 core-die sensors and the program's `lift`; CATTRIP = that of today OR the program's bit (only with READY, 7.4). Nothing lowers. The program's bit is only the pin; what makes the channels stop, with CES and halted traffic (l. 3133 to 3137), is `lift`. A sensor that has spoken once and does not turn its bit within LIFE to 2 x LIFE (50 to 200 ms) is silent: cause for the program and H_STS[4] for the host.
5. **Download damaged anywhere**, cut short, started twice, checked without data, reset in the middle: the image in use stays; the code says what was wrong. After a loss of the supply no image is good and the ROM runs.
6. **ROM without an image, straps:** H_STS shows both; with the processor held in reset H_CTL[0] = 0.
7. **Interrupts.** The rise of every channel's interrupt is kept until the program clears it; the level can be read beside it. Changes of run and fatal the same. The host's command stands until it is answered.

### Programs (`sw/hbf/`, C and a little assembler, no library)
- **ROM** (`rom.S`, `rom.c`, `common.c`): March test of the RAM for data with nothing but registers (cells that stay 0 or 1 or do not go back to 0, dead address bits, writes that disturb another word, though not every pair of words); if a cell is bad it says so (H_STS[23:16] = 0xE1, address in 0x2F0) and stands still, the die goes on. Then the image, or the commands 1 to 4.
- **Image** (`crt0.S`, `main.c`, `common.c`): one round per ms. It reads heat, interrupts, run and fatal of all channels, and six registers of one channel after the other (blocks to rewrite, share of the light throttling, errors, link, lost, spares);
  writes 16 words for the host; keeps a log of 64 entries in the RAM for data, which survives a restart of the program; confirms itself after 8 rounds; feeds the watchdog.
- **Self test** (command 4): 1 sum of the ROM, 2 sum of the image, 4 the same constant registers in all channels that run, 8 sensors, 16 every wire to and from the registers of every channel (needs H_CTL[3]; the host's word in SCRATCH comes back). The answer names the tests that failed.
- **Heat:** alarm at 84 C (where the light throttling begins), CATTRIP pin at 105 C; the host may set both (command 6). The pin alone stops nothing: the channels throttle and stop by their own circuits, which see the hottest core die as well. If the program
  shall stop them earlier it uses `lift`; then CES and the rest follow by the circuits. The program that is here does not use it.

### Where the text of the specification is not followed
- **Download over the sideband, not over IEEE 1500** (l. 4436 to 4528): there is no test port in this die yet (round 2, point 10). The steps are the same: start, data, commit, result, active after the next reset of the processor. A test port only has to write the same five registers.
- **The images are in RAM and are lost with the supply** (the text wants a memory that keeps them, l. 4488 to 4492). The way to blocks of its own in the flash goes through `hbf_boot` and `hbf_blk`, which are finished. The host has to load the image after every power-up, or the ROM serves alone.
- **CRC-32, no signature** (l. 4485 says "might"). Whoever may write the sideband may load a program; with H_CTL[3] closed it can do no more than read registers and raise the alarm.
- **Self test of the flash cells and of the vertical connections: not there.** The processor has no way to the data; that needs a request port at `hbf_rd_core` and `hbf_wr_core`. ADMIN 0x07 is still refused.

### What else one has to know
- **What the program sees of the always-on part:** run, fatal, stopped, tables good, light throttling, shutdown, heat alarm and interrupt of every channel as levels; READY, CATTRIP, STRAP, the two bits of temperature, the hottest core die and each sensor. It has no way to the registers 0x200 to 0x27F.
- **The pin CATTRIP** goes through one OR gate behind two flip-flops of the same clock (today's bit, the program's bit). So today's bit keeps its cycle. Only if one of them falls in the very cycle in which the other rises can the pin dip for some ps; whoever reads it takes it as a slow level.
- **A request of the processor stands at the registers as a copy** in `hbf_mcu_ch`: a reset of the middle, or the next frame, cannot move it while the registers look at it.
- **The host's window** 0x280 to 0x2FF answers in the cycle in which `hbf_die_aon` answers with 0 today; the word is chosen in the middle, before the bands.

## 5. Layout
Nothing of this has been laid out. For the place see `docs/floorplan_status.md`: the always-on part, and 0.160 mm2 in the right gap of the row of the PHYs, 2.1 mm away.

| Layout | State today | What changes |
|---|---|---|
| `hbf_die_aon`, 1 x | accepted, 33.8 % full | takes `hbf_mcu_mid` in (between it and the bands there is no room): at most 1,657 um2 more in 5,519 um2, then at most 64 % full. **To be made again** |
| `hbf_die_band0`, `hbf_die_band1`, 4 x each | under way | 16 more wires each. **To be made again** |
| `hbf_base_die_ch`, 16 x | under way | `hbf_mcu_ch`, 179 um2, between two of its macros, and two pins. **To be made again**; its macros stay |
| core, ROM, RAM, `hbf_mcu_fw` | new | in the gap, about 175 slow wires to the always-on part |

For these cuts two things are still to be written: `hbf_mcu_fw`, today inside `hbf_mcu_mid`, moves up to the memories between which it stands (otherwise 368 wires go to the gap, not 175), and `hbf_die_aon` with the rest of `hbf_mcu_mid` gets a common top.
Neither changes a function; `formal/hbf_mcu_held.py` has to be run again after it. Files for the flow: `flow/hbf_mcu_ch.mk`, `flow/hbf_mcu_ch.sdc`, `flow/hbf_mcu_mid.sdc`.

## 6. Numbers
Logs lie in the work folder of this task and are not part of the repository; the commands are. Reference clock 100 MHz, lclk 1 GHz if nothing else is said. ISS = instruction-set model of the core, its cycles are an estimate.

| What | Measured | Needed | Command, log |
|---|---|---|---|
| **Held in reset the die is the die of today** | proven for every input, any relation of the clocks, all times: `hbf_mcu_ch` (3 goals), `hbf_mcu_mid` with and without sensors (5 and 6 goals, 16 channels, 16 sensors, 32 KiB); the two dies: 372,172 of 372,172 pairs of signals equal (16 channels) | nothing lost | `formal/hbf_mcu_held.py ch mid mid0`, `--nch 16 die`; `held_proofs.log`, `held_die16.log` |
| **Built without the processor (`MCU` = 0) the die is the die of today** | 46,820 of 46,820 pairs of signals equal (2 channels) | the same | `formal/hbf_mcu_held.py --mcu 0 die`; `held_die_no_mcu.log` |
| **A program that does anything, lock closed** | proven: no write reaches a channel, none an image; `tj` and CATTRIP can only be raised, CATTRIP not before READY; the host's answers outside the window are not touched | the same | `formal/hbf_mcu_held.py wild`; `held_wild.log` |
| Planted faults of the proofs | 17 of 17 found (8 in the blocks, 5 in the connections, 4 for the wild program) | all | the same with `--faults`; `held_proofs.log`, `held_die.log`, `held_wild.log` |
| Clocks that meet in the die with the processor | 7,273 flip-flops, 497 kinds of crossings, 208 of the processor, 0 without a method, 2 allowed with a reason; 11 of 11 planted holes found | 0 | rules of `tb/hbf_die/cdc.py`; `cdc_mcu.log`, `cdc_mcu_10holes.log` |
| Start on the real core (RTL, memories of 4 KiB, watchdog of the bench 4 ms): the ROM speaks / answers its first command | 0.41 / 1.14 ms | - | checker, `tb/soc/hbf/small.py core`; `check/log/3_core_w1.log` |
| **Start with the sizes of the product** (32 KiB, rounds of 1 ms, watchdog 42 ms; ISS): the ROM speaks / answers the host | 4.75 / 6.03 ms after the start | seconds (A) | `sw/hbf/test_fw.py --bank 15 product`; `fw_product_15.log` |
| an image has confirmed itself | 10.5 ms after its start (eight rounds of 1 ms are part of that) | seconds | the same |
| the old image is back after a new one that hangs at its first instruction | 139 ms (three starts, each ended by the first warning of the watchdog) | seconds | the same |
| The same on the real core with short rounds (50 us) | 2.50 ms after its start | - | checker, `3_core_w1.log` |
| Old image is back after a new one that hangs / whose first instruction does not exist / that never confirms itself (watchdog of the bench 1 ms, of the die 42 ms) | 2.84 / 2.60 / 3.57 ms | seconds | the same, `core_part2.log` |
| Hot core die: at the channels / CATTRIP by the program | 3.0 us / 7.3 us | 1 ms (A) | the same, `2_core_w3.log` (image of today) |
| Silent sensor told (LIFE 0.3 ms; product 100 ms) | 0.38 ms | 2 x LIFE | the same |
| **The whole die with the processor**: 16 channels (light inside), real core, ROM, all wires of both sides; the host has the program read, write and watch the registers of every channel | passed: 7,754 accesses of the host to the always-on registers, 116 commands to the program (a directed test, with two random contents at power-up) | - | checker, `tb/soc/hbf/small.py die --seeds 1-2`; `check/log/1_die.log` |
| Host at the registers of a channel while programs run | 2,466,783 reads in six runs, longest 27 cycles of lclk | CSR_LIMIT | the same, `core_part1`, `2`, `3_first`, `06b_core_new_image`, `2_core_w3`, `3_core_w1` |
| Processor reads / writes a register of a channel | 1.82 / 0.84 us (182 / 84 cycles) | 1 ms per round | `smoke/tb_mid.sv`; `mid_seed1.log` |
| The same, 4 channels at once with hosts that disturb, registers dead for up to 6,000 cycles | mean 1.5 us, longest 7.5 us (LIMIT 700), 15,702 accesses of the host | - | checker's `tb_mcu_link`; `logs/link_bench_1145.log` |
| Firmware on the ISS: 11 tests (ROM alone, 12 bad memories, images that hang, are damaged or fill their memory, turned bits, heat, silent sensors, timer after 43 s) | 11 of 11 passed; confirmed after 360,086 cycles with rounds of 2,000; a turned bit found within twice the time of a round over the image | 11 | `sw/hbf/test_fw.py --iss <folder of iss.py>`; `fw_test.log` |
| Planted faults of ROM and image | 13 of 13 found | all | `sw/hbf/mutate_fw.py --iss <the same>`; `fw_faults.log` |
| The same with memories of 32 KiB: ROM serves / an image that fills them has confirmed itself (ISS, estimates, higher than the circuit) | 0.48 / 3.4 million cycles (4.8 / 34 ms); the watchdog allows 4.2 million since the last sign of life, which a sum gives every 1,024 words | - | `--bank 15 rom_alone full`; `fw_test_bank15.log` |
| Synthesis (7 nm, typical, no wires): `hbf_mcu_ch`, 16 x | 179 um2; lclk 3,784 MHz; reference clock 275 MHz with the falling edge | 1.15 GHz; 200 MHz | `flow/run_orfs.sh`, `flow/synth_sta.sh`; `syn/hbf_mcu_ch_asap7_850_cg.sta` |
| `hbf_mcu_mid` | 1,657 um2; 1,580 MHz (pins 1,003 MHz) | 200 MHz | `syn/hbf_mcu_mid_asap7_1500_cg.sta` |
| `hbf_mcu_rom` | 230 um2; 0.29 ns from the address to its register | 5 ns | `syn/hbf_mcu_rom_asap7_1500_cg.sta` |
| `ctl_core` with PKT = 0 | not made with PKT = 0. Upper bound, the core of the compute die with its packet port (PKT = 1): 9,179 um2, 391 MHz between its flip-flops (its multiplier); the net of its reset, which gets a tree in the layout only, is left out | 200 MHz (on the compute die 650 MHz: not reached) | `syn_core.sh`, not run; upper bound: netlist of the controller's synthesis, `core_sta/core_sta.log` |
| RAM, 3 x 32 KiB | 0.033 mm2 (C, 0.0423 um2 per bit) | - | - |
| **Cells and memories in the gap of the PHY row** | at most 0.043 mm2 (RAM 0.0333, core 0.0092, ROM 0.0002); strips and always-on part besides: 16 x 179 + 1,657 um2 = 0.0045 mm2 | plan 0.071, with room 0.109; free 0.160 | `docs/floorplan_status.md` |

## 7. Done, and not done
| | |
|---|---|
| 1 Circuits, lint | **Done.** 9 files; no message of `verilator -Wall` beside the switches of `tb/run.py`; the whole patched die with the core and 2 channels: 0 messages about files of the die level. **Not** linted with 16 channels (7.8 GB) |
| 2 Bench with a reference of its own | **In part.** Reference: today's always-on part beside the new one, compared at both edges of its clock and at every answer, and own models of link, memories and sensors, written by the checker. Passed: ends of the wires 3 seeds, middle part 3 seeds of 60 operations (seeds 4 to 10 showed two mistakes of the bench only, repaired; that program has not run), whole die, real core with ROM and image: windows 1 (three runs), 2 and 3. Not done: five seeds each |
| 3 Planted faults | Ends of the wires 18 of 19, the last one (12) found by the proof only; middle part 27 of 31 (24 and 28: the bench did not look; 31 and 35: too rare; the repaired bench brings all four, not run); proofs 17 of 17; crossings of clocks 11 of 11; ROM and image 13 of 13 |
| 4 Synthesis | **Done** for `hbf_mcu_ch`, `hbf_mcu_mid` and `hbf_mcu_rom` (table above); the core with PKT = 0 **not** |
| 5 Rate | **Done** for what is slow by nature: accesses, heat, start (table above). Reads of the NPU: not touched, proven for the silent processor; a running one only takes the port of the registers |
| 6 Joined with its neighbours | **In part.** `hbf_die_aon`, core, ROM, memories and 16 wire ends: done. The whole patched die with 16 channels, whose inside is light (`ch_light.svh`): done. **Not** done: one real flash channel (`small.py chan`), the bench `tb/hbf_die/run.py` with a processor that runs |
| 7 This page | **Done** |

**Open.** (1) The owner's decision: processor yes, copy engine no. (2) Images are lost with the supply; no test port, no signature, no self test of the flash cells (section 4). (3) `ts`, 10 wires per core die for its temperature, is an assumption: the specification leaves the way from the core dies to the vendor.
(4) No layout, and two moves in the hierarchy before it (section 5). (5) What changes in the repository when the processor is taken: `hbf_mcu_die.patch` (the die), `hbf_mcu_tb.patch` (`tb/hbf_die/run.py` and `tb/hbf_top/rams.py` leave out the new files), `hbf_mcu_docs.patch` (`ontology/hbf_requirements.toml`: firmware download, self test,
sensors of the core dies), points 10, 16 and 22 of `docs/design/round2.md`.
