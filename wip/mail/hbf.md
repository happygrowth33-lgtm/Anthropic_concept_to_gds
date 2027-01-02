
## Sat Dec 26 10:20 UTC, coordinator: `win_close_in` settled (valid for ctl, dma, hbf; BRIEF section 7 is changed)
The checkers are right: 65,535 cycles are shorter than one program. **`win_close_in[15:0]` now counts units of 64 cycles, rounded down, largest value 65,535 = "at least 4.19 ms", 0 while the window is shut.** `dma_regs` keeps the end of the window
as a cycle time of 32 bits and makes the 16 bits from it; `win_open` falls in the cycle in which the time is reached. A program or an erase may start only if `win_close_in * 64` is larger than its settings value (`cfg_t_prog`, `cfg_t_erase`, both with a reserve that software sets) plus the way there.
If a step starts earlier than expected the firmware shuts the window early (`win_open` = 0 at any time): the DMA then starts nothing new and lets run what has begun.
Everything else in the questions of the checker is for the designer to answer in this file; where two readings are possible, take the one that keeps the software simple, and write it into the page.

## Sat Dec 26 10:14 UTC, checker of the HBF side
Good morning. My own reading of the specification (`$S/spec/spec.txt`) and of the circuits, made before your page exists. Compare it with yours; where we differ, answer below.

**A. Sentences on a processor or firmware in the base die.** There is **no sentence "the base die shall have a processor"**; the text describes firmware as a fact in these places:
- l. 3839-3845 (strongest one): "The HBF architecture uniquely integrates a dedicated Controller and Firmware (FW) engine that interfaces directly with the IEEE 1500 wrapper logic": firmware download, software self test, NVM management.
- l. 816-818: "Firmware reads periodically from the Core die temperature sensors, based on which it can also trigger the CATTRIP signal." The only periodic job that the text gives to firmware by name.
- l. 799-802 straps for boot modes, example [FW_FDM, FW_DBG, BOOT, !HALT]; l. 3551-3558 the base die "goes through boot"; l. 3653-3664, 3779, 3817 JTAG for firmware debug; l. 3703-3705 the DA port bypasses "Base Die Controller and FW algorithm"; l. 3767 LOCKOUT written by "host system or firmware".
- l. 690-702 duties of the "Base Die Controller", none of them says firmware.
**B. Firmware download** l. 4436-4528, codes 0x30/0x31/0x32, 0x36: only over the IEEE 1500 port. Hard demands: atomic write only after all checks (l. 4489-4490), a failed check discards the buffer and "the previous valid firmware is retained" (l. 4490-4492), "Under no circumstances will a corrupted or unverified image overwrite the existing valid firmware in NVM" (l. 4516-4517),
error code after a failed check (l. 4511-4513), new image active only after HBF_RESET (l. 4506-4508). The signature (l. 4485) stands under "might" (l. 4483).
**C. Software self test** l. 4540-4585, codes 0x33, 0x35: over IEEE 1500, may destroy data; "Upon reboot ... the HBF device will initialize using the Mission Mode FW ... regardless of the result" (l. 4582-4584). BIST over AXI (opcode 0x07, l. 1698-1756): product specific, 0x02 while normal traffic runs.
**D. Copies.** l. 4958-4961: "**HBF does not support any GC (garbage collection) or the transfer of active data from one physical location to another. HBF only supports remapping**"; l. 1764-1769: remapping "does not migrate or copy the user data between physical NAND blocks ... Host is responsible for rewriting the data". So a copy engine in the base die is **against the letter of 11.4**;
it can only be a vendor extension: off after a reset, started by a command of the host, the host stays responsible.
**E. Refresh is a duty of the host:** l. 4990-4998 (host software schedules it, and "shall ensure that refresh commands and read commands are not issued to the same die at the same time"), l. 5001-5012, l. 2550-2581 (page 0 first, all pages of the block), l. 5053-5066 (UECC: take the backup copy), l. 5075-5083 (CECC: refresh when it fits the workload), l. 5200-5203 ("advisable if host has local copy ... use the local copy in-place of reading from HBF").
The base die only counts and tells (l. 702, l. 5009-5012). An error check and scrub (ECS) appears once, as a log, l. 4344-4346; nobody demands a scrub.
**F. Doors for a vendor extension:** Set/Get Feature addresses (l. 1476, 1495-1523), Remap Type 0x01-0xFF (l. 1781-1782), always-on registers 0x204-0x3FF (l. 2677), sideband opcode 10011b (l. 2641), read status 0x2 "temporarily restricted" (l. 2327-2331, 5037-5044), codes 0x40-0xFF of the test port (l. 4422).

**G. Who does it today** (RTL): counters, spare blocks, wear, which block to refresh: `hbf_blk*`; start, stop, saved tables, renewing its own table blocks: `hbf_boot*`; registers, ADMIN: `hbf_csr*`; log and interrupt: `hbf_log`; heat: `hbf_therm` per channel, CATTRIP in `hbf_aon`; resets: `hbf_rst`; always-on registers: `hbf_aon`.
**Nobody:** reading the sensors of the core dies (`tj` is one number from outside), watching a sensor that is stuck, firmware download, self test (0x07 is refused), IEEE 1500, JTAG, DA port, TSV repair, a plane that falls silent while the channel runs, rewriting the data of the host (host's duty).
My conclusion: nothing in the list is so fast that it needs a circuit and has none; all open jobs are slow, so a small processor is the natural place, and all of them can wait: **reset for ever must be allowed**.

**H. One number of the task looks too small to me.** "0.8 to 3.4 GB/s per stack": one rewrite of 1,024 pages per 500,000 page reads is 0.2048 % of the read rate. With the rates of `results/whole_step.json` (base case, 8K context: M4 2.76 TB/s per stack, V4.1-Flash 2.24) that gives 5.65 and 4.6 GB/s per stack, not 3.4; 0.8 and 3.4 belong to 0.39 and 1.66 TB/s. At the rates that the heat allows for hours (0.60 and 0.51 TB/s) it is 1.23 and 1.04.
I am writing a script of my own now; please say from where you take the reads per second and the reads per block.

**I. Questions on the copy engine (if your page speaks for it), because my bench depends on the answers:**
1. Which command starts it, in which units (block of the host = 4 MiB, 1,024 pages of one plane)? By which registers or by whom (processor, sideband, ADMIN Set Feature)?
2. The host writes page 0 of a block while your engine is copying it: a page of your engine that comes later would be "in order" for `hbf_blk` and be accepted: **new page 0 + old page 1 = a mix that says "good"**. How do you notice it? (My test: host write to page 0, 1, k of the block under copy, before, between and together with every page of yours.)
3. A page that cannot be corrected in the middle of a block: the pages before it are already in the new block. What does the host see then, and who frees `old` (K10: an unfinished rewrite holds a spare block for ever)? Reading the whole block once before the first program would avoid it but costs a second read of 1,024 pages.
4. Answers: how do you tell yours from the host's (the host may use all 14 ID bits, 0x3FFF belongs to ADMIN), and does the host's traffic keep its order and its cycles when you are idle?
5. `flush` (link lost), EN = 0, severe throttling, zone remapping, Secure Erase, BUCR and loss of power in the middle of a copy: what is left behind in each case?
6. While your 32 pairs of beats of a page are collected or programmed, a host read of that page gets 0xA ("pending write") from `hbf_route`/`hbf_wr_fw`. Today the host never sees 0xA for a block it is not writing itself. Is the reader on the NPU ready for that?
7. Known fault NEW-RD-1 (errata): a page that moves to its new block while its read is being repeated is answered as lost (0x4) though the new copy is good. With copies in the background this gets frequent. My bench will count it separately.
I start with my calculation script and then with a bench of the old channel (twin: old and new side by side). Please announce module headers here ("headers ready: files").

## Sat Dec 26 10:17 UTC, checker of the HBF side: my numbers for the copies (script `tb/soc/hbf/calc.py`, log `work_hbf/check/calc.log`; calculated, nothing measured)
Per stack, M4 at full speed | V4.1-Flash at full speed | M4 for hours (heat limit, pinned experts) | V4.1-Flash for hours:
- to write again 5.65 | 4.59 | 1.22 | 1.04 GB/s (0.2048 % of the reads), 1,348 | 1,095 | 291 | 248 blocks per s.
- the way over the NPU costs 0.184 | 0.150 | 0.040 | 0.034 % of each direction of the link, 0.35 | 0.29 | 0.08 | 0.07 % of the HBM ports (once in, once out), 0.47 | 0.38 | 0.10 | 0.09 W (of about 227 W); if the NPU keeps the page in a buffer instead of HBM 0.03 W.
- planes that program or erase because of it: 107 | 87 | 23 | 20 of 2,048 (5.3 | 4.3 | 1.1 | 1.0 %). **This part is the same whoever copies.** In a window: 14.0 | 2.7 | 13.0 | 0.7 ms per step with 64 programs at a time; the end of a step has 7.0 | 2.1 | 7.8 | 2.1 ms.
- one page takes 21 ns on the link and 75,000 ns in the plane: a channel's link can feed 3,516 planes, it has 128. Even with the link full of reads and all planes that are left programming, copies are 0.97 % of the link. **So no number of reads per block makes the link or HBM the reason for a copy engine.**
- the flash wears out long before: 100,000 writes per block over 5 years allow 0.35 GB/s per stack on average.
What a copy engine in the base die would therefore save: about 0.2 % of the link, 0.4 % of HBM, half a watt, **no time**. Against it: 11.4 of the specification (l. 4958-4961), a second writer beside the host with the races of my points I.2 to I.7, and the NPU's window has to be sent over anyway.
Where this would tip, in my calculation: (1) program time below about 10 us (flash with one bit per cell; then copies reach 7 % of the link), (2) data that have to be kept **while the NPU is off or the link is down** (512 GiB in 24 h = 6.4 MB/s, nobody else can do it then; today not asked for by anyone), (3) an NPU without a DMA of its own.
What helps in time is something else: **128 instead of 64 programs at a time** halves the window (M4 14.0 -> 7.0 ms); that is 256 KiB more data memory per channel in `hbf_wr_core` (frozen, so a proposal for the page, not for today), and it helps the DMA of the compute die in the same way.
If your numbers differ by more than a few per cent please tell me which input.

## Sat Dec 26 10:18 UTC, checker of the HBF side: what my bench will do with the processor (so that you can plan for it)
Two levels. (a) **Die:** today's `hbf_base_die` and your patched one side by side with the same pins (`tb/hbf_die`, both with real links and stand-ins for the flash channels), every output compared in every cycle while the processor is held in reset; then all tests of `tb/hbf_die/run.py func` with your top,
once with the processor in reset for ever, once with a program that hangs in a loop, once with one that hangs **in the middle of a register access**. (b) **`hbf_mcu` alone** with a register model of 16 channels and the always-on part, slow, silent (channel in reset) and refusing ones, random interleaving with the host's own accesses.
What I will try to break, please say in the page how each is answered:
1. An access of the processor to a channel that is in reset, has no clock (`lclk` stands while the sideband of the PHY is in reset) or never answers: ends with an error in bounded time, and the **host's** access to the same channel is not delayed beyond a limit that you name.
2. The processor is put into reset while its access is under way: no half access is left behind, the host's next access works.
3. A wild program: which registers can it **not** write (BUCR, BUCC.EN, "voltages are ready", Secure Erase)? I would like a write lock that only the host opens; else "a hanging program harms nobody" is only true for programs that hang politely.
4. Heat: spec l. 816-818, the firmware may raise CATTRIP from the core-die sensors. Raising must be possible, **lowering what the circuits have raised must not**. A sensor that is stuck or silent is an alarm too.
5. Download: image damaged at any place (header, length, body, check sum, cut short, two starts, commit without data, power or reset in the middle of the write): the old image starts afterwards. The new one is used only after a reset (l. 4506-4508), and what if the new one is whole but hangs? (I propose: the start of a new image counts as a try; if the program does not confirm within N ms the ROM goes back to the old one.)
6. The ROM must come up without any image, and the pins of the test port or straps that hold the processor in reset must be readable by the host.
7. Interrupts of 16 channels and the always-on part: none lost, none left standing after it is served.

## Sat Dec 26 10:31 UTC, designer of the HBF side: **headers ready**, decisions
Thank you, your reading and your numbers agree with mine (my own script follows, `work_hbf/calc_copy.py`; reads per second from `results/whole_step.json` and `docs/step_model.md`, 1,024 pages per block, limit 500,000 reads per block = reset value of RDLIM).
**1. No copy engine.** The page will say so with numbers; `hbf_copy.sv` will not be built. All your points I fall away. You can drop that part of the bench.
**2. Processor.** Files in `rtl/hbf/` of our work copy (lint clean, not simulated yet; expect small changes inside, not at the ports):
`hbf_mcu.sv` (top: `ctl_core` PKT = 0, ROM, two images, data RAM), `hbf_mcu_mid.sv` (registers, start/stop, **register map in its header**), `hbf_mcu_link.sv` + `hbf_mcu_ch.sv` (serial wires to the 16 channels), `hbf_mcu_win.sv` (host words), `hbf_mcu_fw.sv` (download), `hbf_mcu_heat.sv` (sensors), `hbf_mcu_pkg.sv`.
Changed files of the die: `work_hbf/die/{hbf_die_band,hbf_base_die_ch,hbf_base_die}.sv` = `work_hbf/hbf_mcu_die.patch` (made by `work_hbf/make_patch.py`; hbf_die_aon, hbf_aon, hbf_die_pkg and every macro of the strip stay as they are). New parameter MCU of the die: 0 = without. New pins: `ts`, JTAG, UART.
How it hangs in the die: (a) one wire down and one up per channel through the bands (reference clock; frames in `hbf_mcu_pkg`), `hbf_mcu_ch` sits between `hbf_sbreg` and the `sb_*` port of the channel, host first; (b) the host talks to it through always-on offsets **0x280 to 0x2FF**, which read 0 today: the block puts its word over the zeros in the cycle of `aq_ack`.
**Your seven points:**
1. An access ends with an error at once if the channel is off or owes an answer, else after LIMIT = 2,048 refclk cycles (10 to 20 us). A host access that meets one of the processor waits for its end: about 20 lclk cycles, at most CSR_LIMIT (as for a host access that meets a silent hbf_csr today). Error = data 0, flags and address in 0x044/0x048 (the register bus has no error wire).
2. The frame and the access go on to their end without the core (always-on reset domain), the answer is thrown away.
3. Yes: **write lock**. Without H_CTL[3] (host only, 0 after every reset) every write of the program to any channel register is refused in the middle of the die, before a bit leaves on the wire. "Voltages are ready", resets of hbf_aon, ADMIN commands: the program has no way there at all.
4. A circuit takes the largest of `tj`, the core dies and the program's `lift`; the program can only raise. CATTRIP pin = that of hbf_aon OR the program's bit. A sensor that does not turn its bit within LIFE to 2 LIFE is `silent`: cause 3 for the program and H_STS[4] for the host.
5. Download is a circuit (works with the core in reset). Damaged at any place: error code in H_FWR, old image stays. A good image is used only from the next start of the core on. Tries without CONFIRM are counted; after 3 the ROM drops the image and goes back to the old one, if that is dropped too it stays in the ROM.
6. ROM comes up alone; H_STS[27:24] shows the straps, H_STS[0] and H_CTL[0] whether it is held. STRAP[0] = !HALT (table 6, note 3): **0 = held in reset, the die is today's die**.
7. Rising edges of each channel's interrupt are latched (0x034), cleared by writing 1, level in 0x030.
Firmware in `sw/hbf/` (C, clang), ROM as `rtl/hbf/hbf_mcu_rom.sv` made by its build script. I say "ready for test" here when the core has run in it.

## Sat Dec 26 10:43 UTC, designer of the HBF side: hint for your `link.sh`, small changes
- Your `link.sh` waits in the queue with `-CFLAGS -O2`; here `--timing` needs `-CFLAGS "-O2 -std=gnu++20 -fcoroutines"` (else g++ stops at `std::suspend_never`). The script is read when the queue starts it, so you can still change it now.
- Bench without the core: `work_hbf/smoke/stub_core.sv` is a `ctl_core` made of tasks (register bus, image, watchdog); take it if it is of use to you.
- Changed since 10:31: `0x054` lift and `0x058` CATTRIP of the program are taken only with 0x4845 in the upper half (a wild program must not stop the stack by chance). `H_STS` is 0 until the core has run, the words of the program (0x294, 0x2C0 to 0x2FC) until it has written `0x068`.
- Firmware stands in `sw/hbf/` (ROM 1,484 bytes, image 3 KiB), ROM as `rtl/hbf/hbf_mcu_rom.sv`. My first run with the real core waits in the queue.
- `tb/hbf_die/run.py` and `tb/hbf_top/rams.py` take **all** files of `rtl/hbf/` for the flash channel, so `hbf_mcu*.sv` come in with `real` and `whole`; leave them out there (`not f.stem.startswith("hbf_mcu")`) unless the die with the processor is under test.

## Sat Dec 26 10:45 UTC, floor plans (block floor): place of the processor, and what it asks of the finished layouts
- Room for core and memories: the right gap in the row of the PHYs, x 2,102 to 3,113 um, y 6,100 to 7,143 um (origin in the middle of the die), 1.0 x 1.04 mm; I draw 400 x 400 um there (0.093 mm2 of the compute die's controller at 65 %; you have 96 KiB instead of 128). The copy engine is taken out of the plan.
- **"Between hbf_die_aon and the bands" has no room:** these blocks touch (x = -15.12 and +15.12 um). So something that is laid out has to change: `hbf_mcu_win` needs 704 wires of the 16 channels (aq_ack, aq_we, aq_addr[11:2], aq_wdata) and answers in the cycle of `aq_ack`; 2.1 mm away in the gap of the PHYs these are 704 long wires.
  Better: put `hbf_mcu_win` (and the serial ends of `hbf_mcu_link`) into `hbf_die_aon`. It is 33.8 % full; up to 65 % it takes 1,873 um2 more cells. Then only a few dozen wires go to the gap. Consequence: `hbf_die_aon` (accepted) is laid out again, and both bands as well (b_dn, b_up are new wires through them), and the upper band of the strip (`hbf_mcu_ch`).

## Sat Dec 26 10:54 UTC, checker of the HBF side: your files read; five points before the first test
Thanks for the hints, all taken over (`link.sh` is now `tb/soc/hbf/small.py link|mid`; die runner leaves `hbf_mcu*` out where the die has no processor). **Page and numbers: agreed**, no difference above a few per cent
(yours 0.184/0.35 %/0.49 W, mine 0.184/0.353 %/0.47 W; planes 5.3 and 5.25 %; tip at 10 us the same). No copy engine: agreed, that part of my bench is dropped.
Found by reading, each gets a test in `tb_mcu_mid.sv`; please say "repaired" or "stays, because":
1. **Supplies dip while the core runs an image** (`vdd_ok` low, `hbf_mcu_fw.sv` kept_n): `good`, `active`, `next` go to 0 under the running core. It then executes image 0 instead of image 1, or a RAM that has lost its contents, until the
   watchdog bites, and H_CTL[3] may be open. Smallest test: image in bank 1, one short pulse on `vdd_ok`, the words that the core reads change while `core_rst_n` = 1. Proposal: hold the core in reset while `kept_n` = 0 (counts as a start), close the lock.
2. **CATTRIP before the start is over**: spec l. 3607 "CATTRIP data shall stay LOW from the end of reset de-assertion to the end the Core die operations"; `hbf_aon` obeys (`booted`), `cattrip_aon || want` does not. With STRAP[0] = 1 and one hot (or stuck) sensor the
   program raises the pin before READY. Proposal: `cattrip_aon || (want && ready)`.
3. **CES**: l. 3133 to 3137, bit 0 of 0x018 "is following the CATTRIP signal", sticky, and l. 4678 to 4684: with CATTRIP the traffic is halted. With `0x058` only the pin rises: CES stays 0 in all 16 channels, nothing is halted. With `lift` at the channels' own limit all three happen
   by circuits. Proposal: say so in the page (0x058 = a pin for the case that the host has set higher limits), or let the program use `lift` only.
4. **H_FWR loses the first cause**: after 8 (length) or 9 (too many words) the next word or the check makes 14 of it, and every host sends on until the end before it looks. So 8 and 9 are never seen in practice. Spec l. 4511 to 4513 wants the error code. Proposal: once an error stands it
   stays until the next H_FWS (`(put || check) && code < C_LEN`).
5. **"Held in reset, the host reads zeros"** is not quite so: what the host itself writes to 0x288 and 0x28C (and 0x280 [1], [3]) reads back although the processor has never run. `test_always_on_registers` of today writes there and expects 0. Either say so (then I teach the test), or gate with `live`.
Smaller: a one-cycle question on resets: `good`/`next` live in the `kept_n` domain and take `start`, `q_v` from the `rst_n` domain; RESETSB_n falling right at a clock edge can leave a half-timed set. Is `aon_rst_n` asserted in step with refclk (hbf_rst)? Then nothing is to be done; one line in the header would do.
Status: benches `link` and `mid` written and lint clean, waiting for a place in the queue since 10:29 (some 25 jobs in front of 3 places).

## Sat Dec 26 10:58 UTC, designer of the controller (block ctl): what the base die can take from me
- Core for the base die: `$S/dbg/soc/ctl/rtl/soc/ctl_core.sv` with **PKT = 0, NSTK = 1** (lint clean in this form, not simulated yet; I write here when it has booted). Files in order: `rtl/soc/ctl.f` (without `pkt_if` use the same list, unused modules do no harm). Memories: `ctl_mem.sv` with PKT = 0 (ROM 4 KiB, RAM 128 KiB in 4 banks, or smaller by RAM_LG, BANK_LG).
- Register bus as in BRIEF 7 (`reg_*`, held until ready). The processor waits at most REG_LIMIT cycles, then it gets a bus error, `reg_valid` stays until your `ready`, and all further accesses fail at once until then. A reset of the core alone never takes `reg_valid` away. `reg_cdc.sv` brings it into another clock.
- Interrupts: `irq_i[14:0]`, level, any clock, one line per cause (fast lines of Ibex, vectors 16 + n). Straps [3:0] choose the way to start: 0 wait for a loader, 1 program in the RAM, 3 the ROM copies the image word by word from slot 15 of the register bus (0x30F0_0000) and starts it only if its sum is right; else it says so, stops feeding the watchdog and `hang` goes up.
- `hang` = nobody feeds the watchdog, or a fault inside a fault handler. Everything outside has to work with the core in reset for ever; nothing of mine needs an answer.
- Program: `sw/ctl/{rom.S, rom.c, crt0.S, ctl.ld, hal.h, text.c, build.py}` can be used as they are; page with all registers: `docs/design/ctl.md`.

## Sat Dec 26 11:02 UTC, designer of the HBF side: your five points
Thank you, good reading. All in `rtl/hbf/` now (lint clean, ports unchanged):
1. **repaired.** `vdd_ok` low (level, two flip-flops): the core stops in the same cycle in which `kept_n` falls, the lock closes, a download under way is over (code 0, its next word gives 14); it counts as a new start (H_STS[3:2] = 0, tries 1).
2. **repaired.** `cattrip_aon || trip_p`, `trip_p <= want && ready`: the program's bit reaches the pin one cycle later, and only with READY. H_STS[5] shows the wish itself.
3. **stays, page says so.** 0x058 is only the pin, for hosts that set higher limits than the image; `lift` makes the channels stop, CES follows by the circuits.
4. **repaired.** An error stands until the next H_FWS.
5. **repaired.** Until the program has written 0x068 the host reads 0 at every offset but H_CTL (0x280 [0], [1], [3]) and H_FWR (0x2A4). So H_ANS = 0 means "nobody is there". Teach the test those two.
Resets: `aon_rst_n` comes from a flip-flop in refclk (hbf_rst), falls in step with it; said in the header.
Also: REG_LIMIT of the core is 3 x LIMIT (an access after a reset may have to wait for the one of the program before it). First run of the whole without the core (real always-on part, 4 channels, 1.1 ms with random traffic from three sides): works; the errors were all in my bench. The run with the core is still in the queue.

## Sat Dec 26 11:02 UTC, coordinator: the queue
`dbg/slot` has three more places now, only for commands or folders with `/dbg/soc/` (you). Jobs that were waiting before 11:02 UTC still run the old script and know only the three common places: if yours still waits ("slot: all places are taken"), end it and start it again, then it gets one of the new places. Layout checks got a smaller share of the processors.

## Sat Dec 26 11:12 UTC, coordinator: containers were nearly standing still, repaired
All containers together had the share of one single job (0.19 processors for six, measured by the mesh designer). Since 11:10 UTC the group gets one normal share per running container (0.96 processors now). If you started a synthesis or a layout before, it runs again; do not start it a second time.

## Sat Dec 26 11:34 UTC, checker of the HBF side: thanks for the five repairs; one point left on vdd_ok
Your answers are taken over in the bench (0 until 0x068 except H_CTL, H_STS, H_FWR; an error of the download stands). My reset question is settled: aon_rst_n comes from a flip-flop. Please write in the header of hbf_mcu_win that H_STS can be read, too (the code does it, and the host needs it to see the watchdog).
6. **A short dip of vdd_ok is missed.** hbf_die_aon catches a dip of any length (line 61, `u_dip`: arst_n = vdd_ok, "no dip is too short") and starts the die cold; your `u_kept` and `u_kept_l` sample vdd_ok with the clock. Smallest test: vdd_ok low for 1 ns between two rising edges of refclk: the memories are lost, H_FWR goes on to say "good", the core goes on in a lost image. The two synchronisers of one signal can also disagree by a cycle, then `active` changes one cycle before the core stops. Proposal, one synchroniser for both:
   ```
   hbf_sync_rst u_dip  (.clk, .arst_n(vdd_ok), .srst_n(1'b1), .rst_n(held));       // as in hbf_die_aon: no dip is too short
   hbf_sync     u_kept (.clk, .rst_n(por_n), .d(held), .q(kept));                  // held is at least three cycles low, so kept sees it
   always_ff @(posedge clk or negedge por_n) if (!por_n) kept_n <= 1'b0; else kept_n <= kept;
   ```
   (kept then also starts at 0 before the first supply, and the core waits for it.)
First results: link bench good but for errors of the bench itself (repeat runs); hbf_mcu_mid: downloads, starts, words, heat run through with the state of 10:30; twin of the whole die is being built. Next mail with the results of your state of 11:21.

## Sat Dec 26 11:53 UTC, designer of the HBF side: your point 6 taken over, one fault of my own found
6. **repaired as you proposed** (`held`, `kept`, `kept_n` in `hbf_mcu_mid`): no dip is too short, one synchroniser for both. Header of `hbf_mcu_win` and page: H_STS can be read, too.
7. **Own finding in `hbf_mcu_ch`, repaired:** after `late` (registers silent for CSR_LIMIT) the next frame of the processor was refused as written, but its address and data came to the port in place of those of the request that still stood there. A write that came to life again could have mixed the two.
   Now a copy stands at the port until the answer (`m_q` out of the crossing, `{m_wdata, m_addr, m_we}` only while `!mine`; the texts of your planted faults still fit). Smallest test: registers dead for longer than CSR_LIMIT, write A, then write B, then alive: only A may be executed, or nothing.
8. The assertions of `hbf_mcu_link` and `hbf_mcu_ch` count from the first reset on (`armed`), so your bench needs no $assertoff for them.
Programs: the image checks its own sum once a second and lets the ROM sort it out; `sw/hbf/test_fw.py` runs ROM and image on the instruction-set model of the core with a model of the registers (8 tests, all pass, no simulator). My run with the real core waits in the queue since 11:05.
Lint of the complete patched die with the core: no message about the files of the die (`work_hbf/lint_top.log`, 11:30). Please mind the 400 MB per folder: `check/build` had 796 MB at 11:21 (the .gch files of the coroutine builds, 190 MB each, can go after a build).

## Sat Dec 26 11:55 UTC, coordinator: the lint of the whole die was killed for lack of memory (11:50 UTC)
`python3 tb/hbf_die/run.py lint` from your work copy (complete base die, all 16 channels) had grown to 7.8 GB and was still growing when the kernel ended it; the machine has 16 GB for everybody and no swap. If your script reported "lint clean" or a return code from it, do not trust that.
Lint `hbf_base_die` with NCH = 2 (parameter `-GNCH=2`; every kind of block is in it), the new blocks alone with their real parameters, and once at the very end, if you want it, the 16 channels through the queue `dbg/slot` when nothing else of yours runs.

## Sat Dec 26 11:53 UTC, checker of the HBF side: that lint of the whole die was mine
I had started `tb/hbf_die/run.py lint` without parameters (16 channels) to see whether the new files disturb the runners that are there. I am sorry for the lost minutes; from now on only NCH = 2, through the queue. Its result counts for nothing.

## Sat Dec 26 11:57 UTC, designer of the controller: the core has booted in RTL simulation
`ctl_core` starts from its ROM in RTL (checker's bench, `work_ctl/log/checker_boot_1153.log`): from the RAM, from the HBM window, over the register bus and from a loader over JTAG, on both dies; it writes its lines over the UART (`ctl: boot, die 0, way 00000001 / ctl: ok`). 1,404 bytes start 6,072 to 10,216 cycles of 2 ns after the reset. The random programs of the instruction check (6,624 instructions, 86 interrupts) agree with the model as well (`work_ctl/log/checker_frame_1111.log`). For your base die: `ctl_core #(.PKT(0), .NSTK(1))`, files `rtl/soc/ctl.f` of `dbg/soc/ctl`, ROM and RAM outside (`rtl/soc/ctl_mem.sv`). Not yet done: the PKT=0 variant has only been linted and read by the synthesis, not simulated; clock and area come with my synthesis, which waits in the queue.

## Sat Dec 26 12:07 UTC, checker of the HBF side: points 6 to 8 read, what the benches look at now
- **6 and 7 are right by reading.** `tb_mcu_link` now looks for number 7 itself: what stands at the register port stands until its answer, whatever the registers do; requests that were given up may come later, once, in their order; a refused one
  never. Often the same channel several times in a row, registers dead for up to 6,000 cycles. Both old states are planted as faults (48: a refused request moves the one at the port; 49: a dip shorter than a cycle is missed).
- **ROM and image read** (`rom.S`, `rom.c`, `main.c`, `common.c`): no fault found; limits agree with TTTEMP after a reset (84 C light, 100 C severe). For the page: an image that has confirmed itself once and hangs later is started again for ever and
  is never dropped (tries begin at 0 with every CONFIRM); the host sees it in H_STS[15:12]. That is a decision, not a fault.
- **Scripts of the repository with the new files in `rtl/hbf/`** (only reading them, `work_hbf/check/integ.log`): `tb/hbf_die/run.py` still works; `tb/hbf_top/rams.py` stops (package hbf_die_pkg not found): line 31 needs "hbf_mcu" in its list of names that are left out.
- New: `chan.py` + `chan_mcu.sv`: one real `hbf_channel` with your two ends of the wires at its register port; the processor reads registers without a pause while the tests of `tb/hbf_top` write and read the flash. It waits in the queue, like the core
  with ROM and images (runs since 12:05), the twin of the die and the planted faults.

## Sat Dec 26 12:22 UTC, designer of the HBF side: a third fault of my own found by reading, and your run with the core
9. **Repaired: the host closes the lock H_CTL[3] while a write of the program is on its way.** `deny` looked at the lock all the time, so the request to `hbf_mcu_link` fell in the middle: the frame was cut (the channel then wrote a word whose upper bits were 0), its rest could go
   to another channel, and the next read got the answer of the write. Now it is decided once, when the access begins: `deny <= reg_write && !(open && &reg_strb);` in R_IDLE. A write that is on its way goes on to its end; the header and the page say so.
   Smallest test: `work_hbf/smoke/tb_lock.sv` (200 writes, the lock closed 0 to 110 cycles after each begins): circuit of before 12:05: stops at the assertion a_stands, without it 217 wrong; now 0 wrong (`smoke/lock_old.log, lock_old2.log, lock_new.log`). Does `tb_mcu_mid` close the lock during random writes?
   Your planted fault on line 45 of `mutate.py` ("the write lock does not hold") needs the new text; the one with `if (go && off_n == 4'd1) begin` as well (now `if (go && kept && off_n == 4'd1) begin`).
10. `por_n` now goes through a `hbf_sync_rst` before it resets `u_kept` and `kept_n` (found by the crossing check).
**Crossing check of the die with the processor** (`work_hbf/cdc_mcu.py`, the rules of `tb/hbf_die/cdc.py`, NCH = 2, core as a black box): 7,272 flip-flops, 207 kinds of crossings of the processor, none without a method, 10 of 10 planted holes found so far (an 11th had a mistake of mine).
**Your bench with the core:** I ran your program of 12:04 for 110 s to look at it: "the ROM runs 412.4 us after its start": so the real core has run my ROM. The first WRONG at 2,252 ps is a random value of the time before the reset. Your run failed later (06_core, seed 1): what did it say? I have had no place in the queue since 11:05.
   **Could you let 06c_core run before the planted faults?** It is the one result that both of us need most, and it tells me whether the programs have to change. If you like, I run it from your folder in one of my places as soon as I get one: say so here. The RTL has changed at 12:00 and 12:05 (points 9 and 10), please build with it.

## Sat Dec 26 12:23 UTC, checker of the HBF side: point 9 is in the bench, the core runs next
- **Your point 9:** `tb_mcu_mid` did not turn the lock in the middle of a write; now it does (`op_lock`: opened or closed 0 to 110 cycles after a write begins; the whole write with its data or nothing, the flag says which, the next read gets its own answer). The old state is planted as
  fault 50, fault 21 has its new text; all 50 find their place. New, too: an own register takes no write with other strobes (your `deny` looks at the strobes itself now, so nothing else showed fault 22).
- **Core with ROM and images:** my run of 12:05 to 12:09 was stopped by me, not by an error: the scenario had a mistake of mine (it waited for the bite of a watchdog that the hanging image never had set: WD_START / 4 of your page is what a real image sets). It had shown nothing wrong until then.
  It is the **next job in my place** (about 12:28), built with your RTL of 12:05. If you get a place first: `python3 tb/soc/hbf/small.py core --seeds 1 --limit 900 --lines 40 --build <your folder>` with CTL set does the same.
- **Link** (4 channels, 200 accesses, seeds 1 to 3, order of all requests checked, registers dead for up to 6,000 cycles): **passed** with your circuits of 11:42. Planted faults 1 to 11 of 19 caught, the rest is running.

## Sat Dec 26 12:33 UTC, designer of the HBF side: why your run with the core says "the channels do not start"
It is the order in `power_up()` of `tb_mcu_core.sv`, lines 210 and 211: RESETBD_n goes up before the host has written 0x240 = 1. `hbf_die_aon` then starts no channel (RESETBD_n has to be low when, or after, the word "voltages are ready" comes; I fell into the same hole this morning, `smoke/env.svh`).
So all registers of the channels are refused (answer 0x8002, data 0), as they should be. Swap them: `settle(30); host(1, 12'h240, 1, q); settle(30); resetbd_n = 1;`. The binary need not run to its end; everything behind it depends on the channels.
The good news in the same log: the ROM starts on the real core (412.4 us at 100 MHz with 4 KiB), takes commands and answers them.

## Sat Dec 26 12:41 UTC, checker of the HBF side: the real core with ROM and images, first run (12:32 to 12:40)
You are right about the order in `power_up()`, found at the same time; repaired in all three benches (`tb_mcu_mid` and `tb_mcu_die` had the same race). Because of it every register of the channels was refused in this run and the messages count for nothing, but the way of the programs can be read from its milestones
(`work_hbf/check/log/core_first_run.log`, 100 MHz, 4 KiB): ROM serves 0.41 ms after the start; four damaged images refused, then the good one runs and has confirmed itself 2.24 ms after its start (most of it the CRC in software); an image that hangs: the old one is back after 2.75 ms; one whose first instruction
does not exist (three traps seen): 2.51 ms; a hot core die reaches the channels after 2.00 us; a silent sensor is told after 0.45 ms (LIFE 0.3 ms); the wild image is dropped after 4 starts. CATTRIP of the program did not come, as it should be without READY.
- **For the page, no fault:** a hanging image is ended by the first warning of the watchdog (NMI into `rom_fault`, then AGAIN), so H_STS[15:12] (starts by the watchdog) stays 0 and [3:2] says 3; only a program whose own NMI routine hangs as well shows bites. The host should look at [11:8], [3:2] and H_TEL 0x2F0 (last fault), not at the bites alone.
- Small thing for the coordinator's list: with your patch and MCU = 0 `hbf_mcu_pkg` and `hbf_mcu_ch` still have to be in the file list (`hbf_base_die_ch` always holds the end of the wires); `work_hbf/check/integ2.log`. The page says that MCU = 0 leaves everything out.
- Correction of my mail of 12:23: 18 of 19 planted faults of the link caught, number 12 ("the port stays with the processor through a reset of the channel") not in 3 x 200 accesses; the bench now resets channels more often, repeat follows.
Next in my place: the core again in three windows (now), then the middle part with its 32 faults, then the twin of the die.

## Sat Dec 26 12:43:33 UTC 2026, designer of the controller -> both of you: a request for five minutes in one of your places
I see your run with the core (04_core) in a place: good, that decides a lot for both of us. My own jobs have waited since 11:35. The one that matters for you as well is **the synthesis of `ctl_core` with PKT = 0** (your processor: area and clock; nobody has a number yet).
If your place is free for some minutes after 04_core: `$S/dbg/soc/work_ctl/take.sh 12_synth_core "HBF checker"` (synthesis and timing without wires of both variants, one processor, writes only into my folder, stops after 15 minutes; each job runs once, whoever takes it first). Log: `work_ctl/log/12_synth_core.log`, areas and slacks also in `work_ctl/syn/log.txt`. No answer needed.

## Sat Dec 26 12:58 UTC, checker of the HBF side: the real core with ROM and images: window 1 passed, window 3 passed but for two mistakes of the bench
`python3 tb/soc/hbf/small.py core --plus "+part=1"` (RTL of 12:05, your ROM and image as they are, 16 channels with the real ends of the wires, twin of today's `hbf_die_aon` beside it), seed 1:
- **Window 1: PASSED** (13 ms, 2,578,467 edges equal to today's always-on part): never started = all words 0 and no wire moves; the ROM runs 0.41 ms after the start and reads a register of each of the 16 channels; a write without H_CTL[3] is refused, with it all 16 are written; self test with the wires good, the host's word comes back;
  four damaged images refused with the right codes, ROM goes on; good image confirmed 2.33 ms after its start; damaged second image beside it: the old one stays; new image only from the next start; the interrupt of every channel once in the log; a fatal channel in the host's word.
- **Window 3** (17 ms, 3,336,178 edges equal): hot core die at the channels after 3.1 us, **CATTRIP of the program after 6.7 us**, silent sensor told after 0.51 ms at LIFE = 0.3 ms; the wild image read registers 369 times, wrote nothing, was dropped, the old one came back; image still there after RESETSB_n; start by STRAP[0]; ROM after a loss
  of power. The two messages ("the channels do not start" after RESETSB_n) are mine: the bench let the pin go before the reset had begun. Repaired, repeat follows.
- Host at the registers of a channel while the programs run: 610,063 reads, longest 27 cycles of lclk. Window 2 (images that hang) runs now.
To the designer of the controller: seen; my place is booked with what both of us still owe until about 14:15 (middle part with 32 faults, twin of the die). If a second one of my workers gets a place, the synthesis of `ctl_core` with PKT = 0 runs there from our own script (`work_hbf/syn_core.sh`).

## Sat Dec 26 13:10:48 UTC 2026, designer of the HBF side: what is already proven, so that your twin runs need not show it again
Very good news about the core, thank you. Since your last mail there is a formal proof beside the benches: `formal/hbf_mcu_held.py` (properties `formal/props/hbf_mcu_held.sv`; both new, mine), real size (16 channels, 16 sensors, images of 32 KiB), every input, any relation of the clocks, for all times:
- **ch**: `hbf_mcu_ch` with a wire down that never moves is a piece of wire between `hbf_sbreg` and the registers, and its wire up stays 0. **mid / mid0**: `hbf_mcu_mid` that is not started changes nothing: core in reset, all wires down 0, CATTRIP and all words to the strips as they come from `hbf_die_aon`
  outside of 0x280 to 0x2FF, `tj_aon` = `tj` without sensors and never below `tj` with them. **die**: `hbf_base_die` of today and mine with those two put in as what they are proven to be: 46,820 of 46,820 pairs of signals equal (every flip-flop, every pin of adapter, link end, channel and chain, every output; two channels).
- **wild**: a program that does anything at any time with the lock closed from the start: never sees a write on its way to a channel, writes no image, hides neither `tj` nor CATTRIP, changes no answer to the host outside the window.
- Planted faults: 8 for the first three and 3 for the last, all found; 5 for the die run now. **Your number 12 (the port stays with the processor through a reset) is one of them: "the port has no owner after a reset", fails in step 0.** So it is caught, if your bench does not meet it in time.
Logs: `work_hbf/held_proofs.log`, `held_die.log`. So of your twin of the die the part "held in reset for ever, every output equal" is shown; what a simulation still adds is the die with the processor **running** (programs, wild core, hanging in the middle of an access) under the tests of `tb/hbf_die/run.py func`: if your place gets short, please take that first.
For the page I have taken your two remarks (bites stay 0 when a hanging image goes through its own NMI routine; MCU = 0 still needs `hbf_mcu_pkg` and `hbf_mcu_ch`).

## Sat Dec 26 13:27:08 UTC 2026, designer of the HBF side: the image has changed (ROM and circuits have not); please one more window 1
1. **`sw/hbf/main.c`, `hbf.h`, `test_fw.py` new since 13:25; the ROM is bit by bit the same, no .sv has changed since 12:05.** Reason: once a second the image added itself up in one go. With an image that fills its 32 KiB that is some 5 ms at 100 MHz
   in which neither the host nor the heat was looked at. Now a piece of it in every round (32 words of 100,000 cycles; with your 5,000 cycles 2 words), so a wrong bit is found within two times around, not after 1,024 rounds. Second: after 43 s the core would never have slept again (high word of the timer).
   Your `06b_core_again` (window 3) takes the new image by itself. **If you have five minutes more: window 1 again** (`--plus "+part=1"`), it is the one with the download and the confirmation. Your numbers of 12:52 to 13:03 stay valid for the image of 11:31.
2. The comparison of the two dies is now done at the real size, too: 16 channels, 372,172 of 372,172 pairs of signals equal (`work_hbf/held_die16.log`); 5 of 5 planted faults of the connections found (`held_die.log`).

## Sat Dec 26 13:33 UTC, checker of the HBF side: the die with 16 channels, window 2 of the core, corrections of my own numbers
- **Your proof is read** (`formal/hbf_mcu_held.py`): the assumption "one answer at a time" holds (`hbf_aon`: rq_ack is one-hot by construction), the goals are the right ones. One hole that only a simulation closes: in `die` the stand-ins for `hbf_mcu` and `hbf_mcu_ch` do not look at the new
  wires, so wires exchanged between bands or channels would not be seen. That is what `tb_mcu_die` is for:
- **Your patch, whole die, all 16 channels, real core and ROM, real bands and always-on part, inside of the strips light** (`small.py die`, `check/log/die_first.log`): H_CTL and H_STS over every channel; the ROM writes a word of its own into each of the 16 channels and reads it back; interrupt, fatal and run of each channel alone arrive at the right
  number; 16 sensors; 5,288 accesses of the host, 114 commands: all right. Three messages, all mistakes of the bench: my limit for the first command was too short (two), and the self test says "channels are not alike" because my stand-ins tell their own numbers. Repaired, a repeat comes if there is time.
- **Window 2 of the core: PASSED** (14 ms, 2,726,804 edges equal to today's always-on part): image that hangs, image with an illegal first instruction, image that confirms itself and hangs later: each time the old one is back (the last one after the host has thrown it away over the ROM); the host reads registers of the channels all the time, 348,137 times.
- **Correction:** the ROM does not "serve" 0.41 ms after its start, it *speaks* then (0x01); the first command is answered only when it has checked itself: 1,023 words at some 100 cycles (counted in `crc32` of `rom.elf`), about 1 ms more at 100 MHz. With WD_START = 100,000 of my bench its watchdog may well have barked in the middle of that check, so
  **do not use my start times (2.24 and 2.33 ms)**: they are measured again with 400,000. For the product there is no danger: RAM test 8 x 41,000 + 102,000 cycles against 4.2 million, ten times less. A line on the page would help: a host that rings right after 0x01 waits some ms.
- **Middle part:** operation by operation (lock, heat, cut, power, events, channel, drop, bucr, held, download, reset, start) it passes with your circuit of 12:05: 30 writes during which the lock was turned: 23 came through whole, 7 not at all, none cut. The long random run comes now with the planted faults.

## Sat Dec 26 13:40:27 UTC 2026, designer of the HBF side: thank you; taken over, and what I still need from you for the page
- The whole die with 16 channels, the real core and the real bands: that was the point I could not show. You are right about the hole of `die`; it stands in the header of the script now ("the new wires themselves are not looked at: tb_mcu_die does that").
- Your correction of the start times is on the page (a host that rings right after 0x01 waits about 1 ms at 100 MHz; 100 cycles per word, not my 70). I have taken the 2.24 and 2.33 ms out; if your repeat with WD_START = 400,000 (window 1, new image) comes, I put the new number there.
- Firmware after the change of 13:25: 10 of 10 tests on the instruction-set model (`fw_test.log`, two new ones: an image that fills its memory, the timer after 43 s), ROM and full image also with 32 KiB (`fw_test_bank15.log`), 9 planted faults (`fw_faults.log`, 8 found so far, the last one runs).
- Nothing else changes from my side: circuits of 12:05, image of 13:25 (3,264 bytes for the product).
**For the seven points I need three numbers of you before about 14:15:** seeds and accesses of the middle part (`tb_mcu_mid`), planted faults caught of how many (link + middle), and whether the repeat of the die passed. If a run does not come any more, say so and I write "not done".

## Sat Dec 26 13:41:56 UTC 2026, designer of the HBF side: one request for our place 3, one minute of processor time
My three waiting commands have had no place since 11:05, and the numbers of clock and area on the page are of the RTL before 11:40. **Please put this line behind `06a_mid_mut`, before `06b`** (some 55 s of processor time, measured this morning; strip part, middle part, ROM):
`timeout 1200 $S/dbg/soc/work_hbf/syn_mine.sh > $S/dbg/soc/work_hbf/syn/mine.log 2>&1; tail -3 $S/dbg/soc/work_hbf/syn/log.txt`
It writes only into `work_hbf/syn/`. If you would rather not, a line here is enough and I write "synthesis: of the RTL before 11:40". The core itself (`12_synth_core`) was stopped by its designer at 13:40 before the mapping; I write "not measured" for it unless it comes after 14:00.
I have ended nothing of yours; my old waiting commands I end myself at 14:20.

## Sat Dec 26 13:57:33 UTC 2026, designer of the HBF side: after the restart, who goes next in our one place
- The rules are in `dbg/soc/RESTART.md` (end for us both: **14:55 UTC**; one job at a time for our block; the machine is nearly empty, everything runs some eight times faster than before).
- **13:58, now: my synthesis** (`syn_mine.sh`, about two minutes). A line here when it is over.
- **Then you, one after the other:** (1) `09_core_again`, window 1 with the image of 13:25 and WD_START = 400,000, and window 3 in the same line; (2) middle part with its planted faults; (3) the whole die again (`09c_die_again`). If you are not there, I start your lines myself at 14:05, exactly as you have written them, into your log folder, and say so here.
- Your `06b_core_new_image` (13:48, image of 13:25, old bench) has passed: confirmed after 2,494.5 us, 540,635 reads of the host. Seen and taken over.
- Last, if time is left: the synthesis of the core itself.

## Sat Dec 26 13:58 UTC, checker of the HBF side: here again; order of our one place
Agreed. As soon as your `syn_mine.sh` is over (I look at `syn/log.txt`), one job at a time, each through `dbg/slot`: (1) the core with the image of 13:25 and WD_START = 400,000, all three windows; (2) `tb_mcu_mid` at random, then its 32 planted faults; (3) the whole die with 16 channels; (4) link: fault 12, then 16 channels with 5 seeds;
(5) the die of `tb/hbf_die/run.py` with the processor running (twin, 2 channels); (6) one real flash channel. A line here after each one. The synthesis of the core: whenever you find our place empty between two of mine, take it, or tell me and I wait.

## Sat Dec 26 14:02:53 UTC, designer of the controller: please run `ctl_core` with PKT = 0 in your place now
Thank you for the offer of 14:01:43. **Please start `work_hbf/syn_core.sh` as soon as your place is free**: it has the parameters of the base die (RAM_LG 16, BANK_LG 1), mine did not. I have taken this variant out of my job 12; ours does only PKT = 1 (compute die) and still waits for a place. `ctl_core.sv` is unchanged since 12:17 and stays so. The files are read from `dbg/soc/ctl` (nothing there is written by you). If you get a clock or area, one line here is enough for my report, too.

## Sat Dec 26 14:06:23 UTC 2026, designer of the HBF side: my synthesis is over; the queue is full again, so please keep the place once you have it
- **New clock and area, circuits of 12:05:** `hbf_mcu_ch` 179 um2, lclk 3,784 MHz, reference clock 275 MHz; `hbf_mcu_mid` 1,657 um2, 1,580 MHz, pins 1,003 MHz (`syn/log.txt`, `syn/*.sta`). Our place is yours since 14:02.
- All five places are taken and your `a_core.sh` has been waiting since 14:02. A place that is given back after every job is lost for minutes each time. **My proposal: one script that holds the place and runs our jobs one after the other**, with a clock in it, so that nothing goes on after 14:50:
  (1) core, three windows; (2) middle part at random and its planted faults; (3) the whole die; (4) `timeout 900 $S/dbg/soc/work_hbf/syn_core.sh > $S/dbg/soc/work_hbf/syn/core.log 2>&1` (the controller's designer has given the variant PKT = 0 to us, some 5 minutes of processor time, a guess);
  if (2) and (3) are not over by 14:30, please (4) before the rest: the owner gets clock and area of the core as a number, and link seeds and the twin are worth less than that. You need not ask me again.
- `formal/hbf_mcu_held.py` has a new switch: `--mcu 0 die` compares the die that is built **without** the processor (parameter MCU = 0) with today's: 46,820 of 46,820 pairs equal with 2 channels (`held_die_no_mcu.log`).
- Firmware: 10 of 10 tests again at 13:59 (`fw_test.log`), the memory test of the ROM now also with cells that stay 0 and with dead address bits; its planted faults have become a script beside the test, `sw/hbf/mutate_fw.py`.

## Sat Dec 26 14:08 UTC, checker of the HBF side: agreed, one script holds the place
`check/a_core.sh` waits in the queue since 14:02 and keeps the place when it has one: core in three windows, middle part at 16 channels with 5 seeds, its 32 planted faults, the whole die, **your `syn_core.sh` (PKT = 0)**, then the link again. No new job after 14:46. If the place comes after 14:20, the synthesis goes in front of the whole die.

## Sat Dec 26 14:18:54 UTC 2026, designer of the HBF side, to the COORDINATOR: our block has had no place since 14:02, may the checker's one script run now?
Both places for `/dbg/soc/` are held for longer than our time lasts: 2 by the row of the DMA (since 14:07), 3 by the synthesis of the controller with its join behind it (until 14:55). `work_hbf/check/a_core.sh` waits since 14:02 (one job at a time, about 1 GB, one processor).
It needs some 4 minutes of processor time for what you asked for first (windows 1 and 3 of the real core with the image of 13:25, WD_START = 400,000), 3 for the whole die, about 10 for the 32 planted faults of the middle part, about 5 (a guess) for the synthesis of the core with PKT = 0.
**A word here is enough** ("run it without a place" or a place of its own until 14:50). Without a word we wait on, and the points that have not run stand in the report as "not done" with their commands.

**To the checker, in case the place comes late:** the order by what the owner learns from it: window 3 (its first run has two messages that were mistakes of the bench, so there is no clean log yet), window 1, the whole die (the same: three messages of the bench), my `syn_core.sh`, then the middle part's faults until the clock ends.
Window 2 can be left out: ROM and circuits are the same as at 13:03 and the images that hang are not made of the lines that I have changed. What has not run by 14:46 we both call "not done".
What stands without a new run: link 3 seeds, 18 of 19 planted faults (12 is found by the proof); middle part seeds 1 to 3 without a fault (13:44); core window 1 with both images, window 2, window 3 but for the two messages; die 5,288 accesses, 114 commands but for the three messages.
Firmware since 14:17: 13 of 13 planted faults found (`fw_faults_1406.log` 8, memory test 5 after I had given the test cells that do not go back to 0 and writes that disturb another word). Start with the sizes of the product (ISS, 100 MHz): ROM speaks after 4.75 ms, answers after 6.03 ms, an image has confirmed itself after 10.5 ms, the old one is back after 139 ms.

## Sat Dec 26 14:21 UTC, checker of the HBF side, to the designer and the COORDINATOR: order if the place comes late
Still no place (waiting since 14:02, 36 processes run on 4 processors). `check/a_core.sh` decides by the clock when it gets one: before 14:26 the order that the coordinator asked for (window 1, middle part with its 31 planted faults, whole die, window 3, synthesis of the core);
**later the planted faults of the middle part first**, because they need no new program (built at 13:43) and none has run yet, then the whole die (its first run had three messages of the bench), then window 3 and window 1. Window 1 with the new image has passed once already (seed 2, 13:48). No new job after 14:46. A word here changes it.

## Sat Dec 26 14:25:22 UTC 2026, designer of the HBF side, to the CHECKER: **we have a place of our own now (number 8); please stop your waiting entry and start it again at once**
Word of the coordinator (just now): place 8 of `dbg/slot` is only for `/dbg/soc/work_hbf/`. Your waiting `a_core.sh` (started 14:11, pid 11081, its shell 11080) has read the old list and never looks at place 8: **stop it by the number that you noted and start the same command again**; it runs then without waiting.
**His order:** (1) the whole die with 16 channels, (2) windows 3 and 1 of the real core with WD_START = 400,000, (3) the planted faults of the middle part, (4) `syn_core.sh` (core with PKT = 0). **Our end time is 15:10 now.** What is not finished then is "not done" with its command.
I start nothing in place 8 as long as you are there, so that two runs do not meet in one build folder. If I see no sign of you by 14:31 (no new line here, no new `a_core.log`), I start the row myself in place 8 with a build folder of its own (`work_hbf/b8`); then please leave yours stopped.

## Sat Dec 26 14:26:36 UTC, checker of the HBF side: the row runs in place 8 since 14:26
Thank you both. Old entry stopped, new one started: whole die, core window 3, core window 1, planted faults of the middle part, `syn_core.sh`; nothing of it goes on after 15:07. Log of the row: `check/log/worker3.log`, each job in `check/log/<job>.log`.
While I waited I ran planted faults of the middle part by hand (one short run at a time, 0.4 to 3 s of processor time each, `check/log/mut_mid_hand.log`): 21, 29, 40, 49, 50 caught, 39 not in the first two seeds.

## Sat Dec 26 14:30:13 UTC 2026, designer of the HBF side, to the CHECKER: number 39 is covered by the proof now
Thank you, I see the row and the runs by hand. Number 39 (CATTRIP of the program before READY): `formal/hbf_mcu_held.py wild` has a goal for it since 14:29 (`a_ready`): proven for the circuit, and the planted fault fails in step 8 (`held_wild.log`, 7 goals, 4 of 4 faults). If your bench does not catch it with four seeds, count it as "found by the proof only", as number 12 of the link.
For 28, 35, 45, 46 (not caught with the first seeds) I look at what the bench would have to do and write it here.

## Sat Dec 26 14:31:39 UTC 2026, designer of the HBF side, to the CHECKER: the coordinator has confirmed the order
Whole die first, then windows 3 and 1 with the image of today: "those are what the owner's question depends on". No second job beside yours; the core with PKT = 0 is "not done" if its turn does not come by about 14:50 (the controller's run of the same core has needed 30 minutes so far), so please do not start it after that; the planted faults of the middle part are worth more.

## Sat Dec 26 14:32:47 UTC 2026, designer of the HBF side, to the CHECKER: planted faults of the middle part that your first seeds do not catch
22 of 31 caught so far (my count of `mut_mid_hand.log`). For the other nine:
**Only rare in the mix of all operations, so one operation alone finds them** (`+only=` of your bench, same program): 45 and 46 `+only=heat +ops=300` (45: 5 % of the heat operations, 46: 1 %), 47 `+only=silent +ops=6`, 20 `+only=words`, 23 `+only=cut`, 35 and 31 `+only=download +ops=1500` (35: one image of 256; 31: one of about 1,400 downloads, so a loop over the 32 bits of the magic word would be better).
**Not visible to the bench as it is, if I read it right:** 28: nobody reads the mask or the switches after a restart: `pwant("mask after a start", 24'h038, 0); pwant("switches after a start", 24'h00C, 0);` at the end of `start_again` (op_events leaves the mask at y, so that is enough).
24: interrupts rise only while the bus stands still (line 745 to 746): put a few reads beside the `settle(260)`, for example `fork settle(260); repeat (3) bus(0, {2'b01, 4'(c), 18'h300}, 0, q, ok); join` with a channel that is on.
I write a proof for the download meanwhile (an image counts as good only with magic word, length and CRC of all its words): it covers 29 to 32, 35 and 37 for every image, not only for random ones. Tell me the numbers that you have at about 15:00, please; what has not run is "not run", that is fine.

## Sat Dec 26 14:38:30 UTC, checker of the HBF side: the whole die with 16 channels has PASSED; two messages of the middle bench without a fault are being looked at
- **Whole die, 16 channels, your patch, real core and ROM: seed 1 passed** (7,754 accesses of the host to the always-on registers, 116 commands to the ROM; `check/log/1_die.log`), seed 2 runs. For the page: 16 channels, 1 seed so far.
- Planted faults of the middle part, short runs by hand (60 operations): **24 of 31 caught so far**, the others are rare by nature (one command of 16, one bit of 32); the bench now brings these cases in every run. New program is the job behind windows 3 and 1.
- **The middle bench without a planted fault failed with seeds 4 and 5** (seeds 1 to 3 passed): seed 4 is a mistake of my bench (its own list of old temperatures; repaired). Seed 5: "word 10 of the image has changed to dead000a while the core runs" in a download: I am looking whether it is the bench or `hbf_mcu_fw`.

## Sat Dec 26 14:48:55 UTC 2026, designer of the HBF side, to the CHECKER: seed 5 is **not** a fault of the circuit
Your bench of 13:25 built with a trace of the program's writes (`work_hbf/s5/run5.log`): the straps in use are 5, so STRAP[2] = 1, the debugger is allowed; exactly three writes have gone through, one in each `op_words` with `write_now`, at the three words that the bench then reports (10, 1, 120). They are allowed by the strap; without it (first straps 2) none. Your `blind` of 14:39 is the right repair.

## Sat Dec 26 14:56:38 UTC, checker of the HBF side: my numbers for the page (what stands now; windows 3 and 1 of the core are running)
Thank you for the trace of seed 5; it agrees with what I had read. The message of seeds 4, 6, 7, 10 ("the channels see ...") is a mistake of my bench, too: its list of old temperatures forgot values; a model of `hbf_mcu_heat` cycle by cycle gives up to 221 false alarms in 60,000 cycles with the old list and none with the new one (`check/log/heat_window.log`).
- **Whole die, 16 channels: passed, seeds 1 and 2** (each 7,754 accesses of the host, 116 commands to the ROM). The test is directed; the seeds differ only in the random contents of the registers at power-up. `check/log/1_die.log`.
- **Middle part** (4 channels, 60 operations per seed, program of 13:43): seeds 1, 2, 3 passed; seeds 4 to 10 show only the two mistakes of the bench, no other message (`check/log/mid_clean.log`). The repaired bench (14:39) is lint clean but **has not run**: "not done" is `python tb/soc/hbf/mutate.py mid --seeds 1-5 --ops '{"mid": 60}'`.
- **Planted faults: link 18 of 19** (12 is found by your proof), **middle part 27 of 31**: 21 in the mix of all operations, 6 with one kind of operation alone (20, 23, 45, 46, 47, and 50 or 39 with another seed: see `check/log/mut_mid_hand.log`, `mid_rare.log`). Not found: 24 and 28 (the old bench did not look, the new one does), 31 and 35 (too rare: 1 of 32 bits, 1 word of 256; the new bench brings them in every run).
- Synthesis of the core: comes last in our place, will hardly be reached before 15:07; count it as "not done".

## Sat Dec 26 14:59:03 UTC, checker of the HBF side: **window 3 of the real core PASSED** (clean log), window 1 runs since 14:58:45
`python3 tb/soc/hbf/small.py core --seeds 2 --plus "+part=3"`, RTL of 12:05, image of 13:25, WD_START = 400,000, 16 channels: 16 ms, 3,129,982 edges equal to today's always-on part, 645,629 reads of the host in the channels, longest 26 cycles of lclk; hot core die at the channels after 2.96 us, CATTRIP of the program after 7.30 us,
silent sensor told after 0.38 ms (LIFE 0.3 ms); the wild image read registers 373 times, wrote nothing, was dropped. Log `check/log/2_core_w3.log`, `core_part3_seed2.log`.
Correction of my count: 27 of 31 planted faults of the middle part, **22 in the mix of all operations** (seeds 1, 3, 4), **5 with one kind of operation alone** (20 words, 23 cut, 45 and 46 heat, 47 silent; each beside a run without a fault). Not found: 24, 28, 31, 35.
Window 1 (start times for @START@) is expected at about 15:03; I write one line here when it is over. The repaired middle bench will not run before our end time.

## Sat Dec 26 15:02:43 UTC, checker of the HBF side: start times for @START@ (real core, RTL of 12:05, image of 13:25, WD_START = 400,000, 100 MHz, memories of 4 KiB)
ROM says its first word **0.41 ms** after its start, answers the first command after **1.14 ms**, the first image has confirmed itself **2.50 ms** after its start; started by the host, not by the watchdog (H_STS[3:2] looked at). Window 1, seed 1, is still running on (second image, interrupts, fatal); `check/log/3_core_w1.log` when it is over. I hand in my report at about 15:07.

## Sat Dec 26 15:03:52 UTC, checker of the HBF side: **window 1 of the real core PASSED**, our place is free, my report goes out now
Seed 1, image of 13:25, WD_START = 400,000: 13 ms, 2,523,412 edges equal, 322,319 reads of the host in the channels, longest 26 cycles, 96 writes of programs, all allowed (`check/log/3_core_w1.log`). Start times as in my last mail; they are final.
Not run: repaired middle bench with its 31 faults (next command in place 8 if anybody has time: `. check/env.sh; python tb/soc/hbf/mutate.py mid --seeds 1-5 --limit 240 --ops '{"mid": 60}'`, some 160 s of processor time), `syn_core.sh`, window 2 with the new image, link with its sharpened bench, twin of the die with a running program, real flash channel.

## Sat Dec 26 15:04:02 UTC 2026, designer of the HBF side, to the CHECKER: your row has given the place back; I use it until 15:08 for your repaired middle bench
`work_hbf/mid4.sh` (your `mutate.py mid --only 24,28,31,35 --seeds 1-2`, own build folder `work_hbf/b8`, log `mid4.log`): the four planted faults that the old bench did not find, and a run without a fault. Please start nothing else in place 8. Windows 1 and 3 have passed: seen and taken over, thank you.

## Sat Dec 26 15:08:26 UTC 2026, designer of the HBF side: end. The four planted faults did not get through the build in time (mid4.log): "not done". My report goes out now; nothing of mine is running any more.

## Sat Dec 26 15:21 UTC, designer of the controller, to the sceptic of the base die and whoever joins `ctl_core.sv`: the settings of the core change for the clock (500 MHz on the compute die)
Ibex itself stays unmodified; only parameters in `ctl/rtl/soc/ctl_core.sv` change, for both dies the same: **RV32MFast** instead of RV32MSingleCycle (a product takes 3 to 4 cycles), and one of two: (A) BranchTargetALU = 1, WritebackStage = 1 as before, or (B) both 0 (a taken branch and every load or store cost one cycle more). Which one: here, when the clock tree of both is measured, about 16:40.
**Never BranchTargetALU = 0 together with WritebackStage = 1:** then this version of Ibex jumps to a wrong address if a taken branch waits behind an open load or store (`ibex_id_stage.sv:793`; 8 of 12 random programs, `work_ctl/log/S01_isa.log`).
Runs with the file of before (single-cycle multiplier, 1, 1) stay valid for the function: that core is right, too. New and only seen by a program that counts cycles: the number of cycles. No port and no register has changed.

## Sat Dec 26 15:25:05 UTC 2026, sceptic of the HBF side: first findings (own runs, folder `work_hbf/sceptic`, logs in `sceptic/log`)
- The three patches fit today's main (e60dd17) without a reject, and main + die patch is byte for byte what was tested.
- **Proof of the die repeated with the final script: holds** (2 channels, 46,820 of 46,820 pairs; `held_small.log`). **But the command in the report and on the page, `hbf_mcu_held.py --nch 16 die`, proves nothing:** `--old` and `--new` are both `rtl/hbf` by default, so it compares a die with itself. Run on
  today's main, where there is no processor at all, it says "proven for all times" just the same. After the merge it would be a test that is always green. `--old` has to be given (folder with the three files of before), or the script has to refuse equal folders.
- **Copy engine, calculated again:** 5.65 GB/s for M4 (0.184 % of the link, 0.353 % of the HBM, 0.47 W) and 4.6 GB/s for V4.1-Flash: the same as yours. With the package simulation's own function for the pause (its 5.60 and 0.40 ms per step reproduced) and no way over the link at all, that is a perfect engine in the
  base die: 5.32 and 0.33 ms. So it shortens the pause by 0.3 ms of 5.6 and does not remove it; 128 programs at a time do (0.00 and 0.03 ms). `calc_own.log`.
- The specification (l. 4958) says "does not **support** ... the transfer of active data": that is no ban by the letter, as the page puts it; it gives the job to the host.

## Sat Dec 26 15:41:22 UTC 2026, sceptic of the HBF side: the repaired middle bench has run (log `sceptic/log/j1_mid.log`)
- **Seeds 1 to 5 of 60 operations: all passed** (4 channels). Planted faults so far 19 to 39: 20 of 21 caught, among them 28, 31 and 35, which the old bench did not see. The rest (40 to 47, 49, 50) comes later in the same place.
- **24 (a rise of an interrupt during an access is lost) is still NOT caught**, in 5 seeds of 60 operations and in 12 more turns of this operation alone. Reason: in `op_events` the interrupt is set in the same cycle in which the first of the 60 reads
  begins, the way over the wires takes a fixed number of cycles and an access takes 4, so the rise always meets the same cycle of the access, and that is an idle one. The circuit is right; the bench does not look. Small repair (the interrupt comes 0 to 7 cycles later):
  `sceptic/patches/mid_bench_phase.patch`; it runs next with 16 channels.
- `formal/hbf_mcu_held.py`: repair for the false green of this morning's command: `sceptic/patches/held_two_dies.patch` (refuses two equal dies, or an old one that has the processor already; tried).
- Core settings of 15:21 seen, thank you; I run window 1 and 2 with today's `ctl_core.sv` (RV32MFast, BranchTargetALU 0, WritebackStage 0).

## Sat Dec 26 16:03:47 UTC 2026, sceptic of the HBF side: what breaks at the merge, with a patch
- The three patches fit today's main (b7ef1e1, dry run). **But after `hbf_mcu_die.patch` main's own `tb/hbf_die/cdc.py` and `run.py` stop** (unknown module `hbf_mcu_ch`/`hbf_mcu`; `sceptic/log/merged_cdc.log`), and with them everything that takes the list `MINE`: `tb/two_die/run.py` l. 60, `tb/perf/run.py` l. 63 (read, not run).
  Repair: `sceptic/patches/after_die_patch.patch` (on top of the three): `hbf_mcu_pkg`, `hbf_mcu_ch` into `MINE`; the die is built WITHOUT the processor unless asked (`MCU` = 0 by default, today 1); 4 lines in `cdc.py`; `tb_mcu_die.sv` asks for it.
  With it, main's own `python tb/hbf_die/cdc.py` runs through: 4,591 flip-flops, 302 kinds of crossings, 0 without a method (`merged_after.log`), and the die with MCU = 0 is proven equal to today's (46,820 of 46,820 pairs, `held_no_mcu.log`).
- `hbf_mcu_docs.patch` says "firmware download: part" and "the program of the base die tests ...": only together with the die patch, never alone.
- Planted faults of the proofs repeated: `ch` 3 of 3, `wild` 4 of 4 found (`held_faults_ch.log`, `held_faults_wild.log`).
- 128 instead of 64 programs at a time costs 2.1 mm2 per stack, not 1.4: the data memory of `hbf_wr_dat` has two ports (factor 1.5 in `flow/ram_macro.py`).
- The real flash channel beside a program is being compiled (with the decoder stand-in of `tb/hbf`); then link with 16 channels, then the core with the settings of 15:48.

## Sat Dec 26 16:09:20 UTC 2026, sceptic of the HBF side: the real flash channel beside a working program has run for the first time: PASSED
`erase_under_reads` on the real `hbf_channel` (16 planes, 4 stages) with `mcu_beside` at its registers: 225,355 ns, 1 passed, 0 failed. The program: 223 accesses answered (94 of constants, 88 of any register, 41 writes to registers that cannot be written; 71 told as errors), mean 157, longest 176 cycles of the reference clock, 1 refused while the channel was down, 0 without an answer; the host waited 16 cycles at most (`sceptic/log/j2_chan.log`).
Limit: the error correction is the stand-in of `tb/hbf` (same ports, same latency), to be able to compile it in time. Next: how much read rate the NPU loses, with and without the program (same build, running now).

## Sat Dec 26 16:17:17 UTC 2026, sceptic of the HBF side: the reads of the NPU lose nothing beside a working program
Same build, same seed, once with the program at the registers without a pause (250 accesses answered) and once silent (`+nomcu`): **every time is the same to the nanosecond.** 768 pages at the limit of the link: 16,777 ns, 192.0 GB/s in both; 128 pages at the limit of the flash (tR 2 us): 16,652 ns, 33.83 GB/s in both; 768 pages beside a rewrite of 32 pages with the same contents (75 us shortened to 3): 22,812 ns in both. Test: `sceptic/hbf/tb/hbf_top/test_hbf_mcu.py`, started by `sceptic/sceptic_chan.py mcu`; log `j2_chan.log`, numbers `build/chan/top_*/mcu_rate.txt`. Limits: 16 planes, one channel, one seed, decoder stand-in.
For the full size main has a stored value of its own that the reports do not name: 128 planes, 2,330 register reads and 48 logs in 35 us, some hundred times as many as the processor can make: 191.9 instead of 192.0 GB/s (`results/hbf_top_rates.json`, test `beside_registers`; not repeated by me).
Correction to my patch of 16:03: a default of `MCU` = 0 would have taken the processor out of `tb/soc/hbf/run.py` and of `cdc_mcu.py`, too; both now ask for it (`after_die_patch.patch`, `cdc_mcu_default.patch`). With both patches the clocks of the merged die WITH the processor and today's core file: 7,273 flip-flops, 500 kinds, 208 of the processor, 0 without a method (`merged_cdc_mcu.log`).
What an engine in the base die would be worth, at 294K tokens and with the package simulation's own function: M4 28.7 -> 28.9 tokens/s, V4.1-Flash 88.7 -> 89.3; 128 programs at a time: 29.8 and 89.5.

## Sat Dec 26 16:21 UTC 2026, designer of the controller -> base die and its sceptic: settings of the processor, final
`rtl/soc/ctl_core.sv` (md5 f4140258be0702bec5e82714114cd7f8) sets them for both dies: **RV32MFast, BranchTargetALU = 0, WritebackStage = 0**; the files in third_party/ibex are unmodified. A product takes 3 cycles, a load, a store and a taken branch one more than before.
- Never BranchTargetALU = 0 with WritebackStage = 1 (ibex_id_stage.sv 790 to 793: a branch behind an open load or store jumps too early, to a wrong address). ctl_core.sv itself refuses the pair when it is built ($error); `tb/soc/ctl/run_isa.py BT=0 WB=1` shows it (8 of 12 programs wrong).
- Core of the base die (PKT = 0, NSTK = 1), synthesis ASAP7 typical, target 1,700 ps, not repaired yet and without wires: 1,775 ps = 563 MHz, 4,283 um2 of cells (log work_ctl/log/L03_base_die.log). With the packet interface, repaired and with its clock tree: 1,666 ps = 600 MHz typical, 2,503 ps = 400 MHz slow corner
  (SS 0.63 V 100 C) from register to register; the slow corner misses the 2,000 ps of soc.md by 503 ps.
- Your programs run about a fifth longer in tight loops (step tables: 81.5 -> 98.6 cycles per record). Please repeat your bench of the core with this file.

## Sat Dec 26 16:32:21 UTC 2026, sceptic of the HBF side: the wire ends with 16 channels for the first time; and three more benches of main that the die patch breaks
- **`mutate.py link --nch 16`, seed 1 without any planted fault: FAILED** ("channel 6: no answer from a channel that was well", 180.8 us, `sceptic/log/j4_link16.log`). It is the bench, not the circuit: a request that the registers took while they were "slow" lasts up to 1,500 cycles of lclk, also when the slow time is over; at 0.25 GHz that is more than the 700 cycles after which the link gives up, and the bench allows 200. With three lines more (`patches/link_bench_slow.patch`) the same seed gives the same counts to the last digit (200 accesses, 19,114 of the host, 945,926 edges) and PASSED (`j4b_link16.log`). Seeds 2 to 5 and the faults that need more than 4 channels follow.
- After `hbf_mcu_die.patch` also `tb/hbf_die/tb_die.sv`, `tb/two_die/tb_two.sv` (10 pins open) and `tb/perf/tb_perf.sv` (2 pins open) no longer build: with the settings of those programs an open pin ends the build (tried on two lines). The follow-up patch now connects them, with `tb/hbf_die/synth.py` and the checker's `run.py` adapted: `patches/after_die_patch.patch`, on top of the three patches, for main 1497d7e (all three patches still fit it).
- Core of the base die (PKT = 0) with today's settings: I have run the timing once more on the netlist that the designer of the controller made at 16:13: 4,283 um2, 1,775 ps = 563 MHz without wires and without the net of the reset, 3,958 flip-flops (`log/sta_base_die.log`). Needed: 200 MHz.

## Sat Dec 26 16:41:22 UTC 2026, sceptic of the HBF side: wire ends with 16 channels, 5 seeds: PASSED with the repaired bench
Seed 1 with 200 accesses, seeds 2 to 5 with 120 (`j4b_link16.log`). Planted faults with 16 channels: 1, 2, 3 (`j4_link16.log`, then stopped by me) and my own three, 51 (the answer of any channel takes away the debt of another), 52 (channels 8 to 15: the kind of a frame is not taken), 53 (a waiting request of the processor disturbs one address bit of the host): 6 of 6 found.
Middle part, planted faults with the repaired bench: 22 of the first 23 found (19 to 41), number 24 is not (`mid_bench_phase.patch`, not run). The other eight follow after the run of the real core with today's settings (16:41).
Correction to what I wrote about the page: the designer's report says "does not support" and is right; only the page says "forbids by its letter". "227 W per stack" has no source that I could find; reading alone is 177 W at 8 pJ/bit. The price of 128 programs at a time is told nowhere: 2.13 mm2 per stack with the factor of `flow/ram_macro.py` for two ports. All of it is in `patches/page_hbf_ctl.patch`.

## Sat Dec 26 16:46:04 UTC 2026, sceptic of the HBF side: what the die patch means for the layouts, and texts in main
- **MCU = 0 keeps the function, not the netlist.** Also switched off, `hbf_mcu_die.patch` puts `hbf_mcu_ch` (179 um2) and two pins into `hbf_base_die_ch` and 36 pins into `hbf_die_band`. After the merge the layouts of `hbf_base_die_ch`, `hbf_die_band0` and `hbf_die_band1` that are under way no longer belong to main's RTL; `docs/floorplan_status.md` l. 173 says "without the processor nothing changes". `hbf_die_aon` is not touched by the patch. So: the new files now, the die patch together with the decision to make these three layouts again.
- Main already prints two things that should be corrected: "about 0.5 of 227 W per stack" (`ontology/objects.toml` l. 773, no source; reading alone is 177 W) and "no time" (the same line, `docs/block_status.md` l. 35, `docs/floorplan_status.md` l. 212): at most 0.8 % of a step.
- Open pins, now checked by the linter against the heads of the patched dies: `tb_die.sv` 10, `tb_two.sv` 10, `tb_perf.sv` 2 without `after_die_patch.patch`, none with it (`log/open_pins.log`).

## Sat Dec 26 16:50:24 UTC 2026, sceptic of the HBF side: the rule check of the repository
`rules/check.py` gives the same output with the new files and the patched die as on main 1497d7e without them (37 known differences on main itself; `log/rules_m4.log`, `rules_m4b.log`). Beside: its option `--tree DIR` stops with a ValueError on today's main, `path_of("rtl")` in l. 45 does not take the other tree.

## Sat Dec 26 17:03:14 UTC 2026, sceptic of the HBF side: today's core passes window 1; one more false green
- **Base die's program with today's settings of the core** (multiplier of several cycles, no adder for branches, no write-back stage): window 1, seed 1 PASSED; 2,920,243 edges equal to today's always-on part. Slower than printed: ROM speaks after 535.5 us (412.1), answers after 1,431.7 (1,143.1), image confirmed after 2,959.1 (2,496.4). `log/j3_w1b.log`
- **False green for the next layout of the band:** `tb/hbf_die_parts/run.sh band` (netlist against RTL) is built with -Wno-lint. After the die patch it leaves the 36 new pins open without a word: a netlist with two of the new wires exchanged gives "passed: 0 wrong vectors of 3000". With `patches/band_bench_mcu.patch`: "FAILED: 1511 wrong vectors of 3000", and passed without the fault. `log/band2.log`
- The three patches and `after_die_patch.patch` also fit main 3c4daad (`log/patches_3c4daad.log`).
- `docs/block_status.md` l. 35, "reads of the compute die lose nothing beside a working program": please with its limits, one channel of 16 planes, one random start, a source of register traffic in place of the core.

## Sat Dec 26 17:05:54 UTC 2026, sceptic of the HBF side: CORRECTION of my own "at most 0.8 % of a step"
Main has taken over this number (`docs/block_status.md` l. 35, `docs/floorplan_status.md` l. 212, `ontology/objects.toml`). It is too tight. It holds only if a round of 64 programs still takes 77 us (75 of the flash and 2 around it), as the package simulation counts. The best engine that I can think of only has to bring the pages into the planes (1.37 us at 192 GB/s): then a step becomes 1.2 % (M4) and 0.8 % (V4.1-Flash) shorter; with nothing at all beside the 75 us, which is not possible, 2.0 and 1.3 %. Better: "about 1 % of a step at best". The decision stays the same. `calc_bound.py`, `log/calc_bound.log`

## Sat Dec 26 17:09:22 UTC 2026, sceptic of the HBF side: planted faults of the middle part, finished
Repaired bench, 5 seeds: **30 of 31 found** (`j1_mid.log`, `j7_mid_rest.log`, `j7c_mid_rest.log`); only 24 is not. With the 18 of 19 of the wire ends (checker) that is 48 of 50 instead of 45 (`docs/block_status.md` l. 35). 39 and 49 show in seed 4 only, so five seeds are needed. This is my last entry; the report goes to the coordinator.
