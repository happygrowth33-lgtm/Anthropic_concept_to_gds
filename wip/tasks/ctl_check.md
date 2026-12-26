# Task: checker of the RISC-V controller and its firmware
Work copy `$S/dbg/soc/ctl` (you own `tb/soc/ctl/`), work folder `$S/dbg/soc/work_ctl`, mail file `$S/dbg/soc/mail/ctl.md`. The designer works at the same time in `rtl/soc/`, `sw/ctl/`, `third_party/`.

Read soc.md sections 5.3, 5.5, 8, 12, 13, 17, 18 and BRIEF section 7. The processor core itself was verified by its makers; what nobody has checked is our frame, our firmware and that the core survived the changes for our tools.
The bench has to show, or to refute:
1. The core still computes right after the changes: a self-checking program with every instruction class (integer, multiply, divide, compressed, bit instructions, exceptions, interrupts) and random instruction streams compared with a small model of your own of the instruction set (or with the untouched core side by side).
2. Boot from ROM; load a program through the debug module and through the memory window; run it.
3. Every address region, byte strobes, wrong addresses (an error, never a hang), every interrupt line, watchdog, reset at any time.
4. `pkt_if` against a model of the mesh socket: all kinds of packets it may send, masks, the rule "nothing is sent before its place at the target is certain", receive queue full, back-pressure.
5. Firmware: step tables of two models (M4 and V4.1-Flash shapes, small sizes, made with `studies/soc_arch/records.py` and `play.py` or your own maker) give exactly the expected packets, with the patches from step to step, by **the same binary** (hash). A late record only waits.
6. Flash care against a behavioural model of the DMA and of the base die's registers: a page that asks for a rewrite is written in one of the next windows, never outside, nothing starts that cannot end before the window closes, a failed write is repeated elsewhere, no request is lost.
7. The measured times that the designer reports (cycles per record, interrupt, copy command).
8. At least 10 planted faults in frame, packet interface and firmware, every one caught.
End by 14:00 UTC.
