# Task: designer of the RISC-V controller and its firmware (one design for both dies)
Work copy `$S/dbg/soc/ctl`, work folder `$S/dbg/soc/work_ctl`, mail file `$S/dbg/soc/mail/ctl.md`. A checker works beside you (`tb/soc/ctl/`). The designer of the HBF side will use your core in the base die: tell him in `$S/dbg/soc/mail/hbf.md` when it can be used.

Read first: soc.md sections 5.3, 5.5, 8, 12, 13, 17 (rows 8 and 11, port list of `pkt_if`), 18; `docs/notes/notes_soc_cpu.md`; earlier trials in `$S/work_soc_cpu/{check,fw}`; BRIEF section 7.

Build:
1. `third_party/ibex/` and what else you take (debug module): only the needed files, licence texts, commit number, list of every change. Ibex 35c95d7 (Apache-2.0); `ibex_top.sv` line 732 has to be split for yosys-slang; Croc 76a7693 (Solderpad) carries a debug module that elaborates.
2. `rtl/soc/ctl_core.sv`: Ibex RV32IMC with bit instructions, boot ROM 4 KiB, RAM 128 KiB (ports outside), timer, UART, debug module, interrupt lines, the register bus of BRIEF section 7, system registers with the pins of the base die (BRIEF section 7). Parameter PKT = 1: with the packet interface (compute die), 0: without (base die). Watchdog: if the program hangs, an output says so; nothing in the data path waits for it.
3. `rtl/soc/pkt_if.sv`: section 13 (send with places and masks, receive queue, HBM window).
4. `rtl/soc/dma_regs.sv`: registers for the copy commands of up to 32 channels (BRIEF section 7): command, window, share, done and error queue with interrupt.
5. `sw/ctl/`: C without libraries, built with the installed clang (`--target=riscv32`, `ld.lld`, `llvm-objcopy`), one binary for every model: boot; `play` of step tables; driver of the DMA; **flash care**: collect the pages that ask to be written again, open the window when the flash has nothing to read (end of a step), start the rewrites, close it in time; loading pinned experts and a model; faults (lost page: mark, repeat the step); console.
Measure: cycles per record in `play` (at most 150 cycles of 2 ns), cycles from an interrupt to the first instruction of its handler, time to start one copy command, code size, clock (500 MHz needed; 650 MHz after synthesis) and area (plan 0.093 mm2).
First milestone (within about an hour): the core boots from its ROM in simulation and writes a line over the UART. End by 14:00 UTC with what stands then.
