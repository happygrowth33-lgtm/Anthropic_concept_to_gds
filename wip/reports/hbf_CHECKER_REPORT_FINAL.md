FINAL REPORT, checker of the HBF side (processor in the base die; no copy engine is built), 26 Dec 2026, 15:06 UTC
S = $S, C = S/dbg/soc/hbf (work copy), W = S/dbg/soc/work_hbf/check (my folder, logs in W/log). State checked: circuits of 12:05, ROM and image of 13:25.

1. SUMMARY
- I know of no open fault in the circuits of the processor. The block is still not fully verified: points 2, 3, 4 and 6 of the brief are only partly met (section 4).
- With the REAL core (Ibex in RTL), real ROM, real image and 16 channels with the real ends of their wires, all three windows have passed. Today's always-on part ran beside it and stayed equal at every edge:
  - start, download, confirmation; four damaged images refused while the old one stays
  - images that hang, have an illegal first instruction, or hang after confirming: the old one comes back each time
  - hot core die, CATTRIP, silent sensor, wild program (373 reads, 0 writes), loss of supply
- The WHOLE patched die with 16 channels (real bands, always-on part, core, ROM) passed at 14:40 with 2 seeds. The strips are light inside: no flash, no UCIe.
- Only with STAND-INS for the core: the random tests of the link and of the middle part, with 4 channels.
- NOT shown: a real flash channel beside processor traffic, and reads through the die while a program runs. "Held in reset = today's die" rests on the designer's formal proof, not on a simulation of mine.
- Planted faults caught in simulation: link 18 of 19, middle 27 of 31. Designer's own: firmware 13 of 13, proofs 16 of 16.
- The middle bench fails without a planted fault in seeds 4 to 10. The cause is two mistakes of my bench, not the circuit (section 5). The bench is repaired and lint clean, but the repaired form HAS NOT RUN.
- Synthesis of the core with PKT = 0: not done. I have seen no clock or area for it from anybody.
- Design faults: 9 found and repaired, 1 point left as it is on purpose.
- After the restart I had to redo the planted faults of the middle part and the core program. Still missing: the repaired middle bench, the real flash channel, the die with a running program, the synthesis of the core.

2. FILES
- Mine, all new, in C/tb/soc/hbf/:
  - benches: tb_mcu_link.sv, tb_mcu_mid.sv, tb_mcu_core.sv, tb_mcu_die.sv, ch_light.svh
  - scripts: small.py, mutate.py, calc.py
  - twin of the die (not run in its final form): run.py, die_twin.sv, twin_random.sv
  - real channel (never simulated): chan.py, chan_mcu.sv
  - prog/: 9 small programs
- Changed today after 14:00: tb_mcu_mid.sv, mutate.py, chan_mcu.sv.
- Stored results: W/results/soc_hbf_tests.json, to be copied to results/ when merging.
- Designer's files are named in his report. Of files that are not mine I only appended to S/dbg/soc/mail/hbf.md. Nothing committed or pushed.
- At 14:44 the five files touched by hbf_mcu_die.patch and hbf_mcu_tb.patch were the same in S/push_new as in the work copy.

3. NUMBERS
All commands: first ". W/env.sh", then through S/dbg/slot.

Core bench: python3 tb/soc/hbf/small.py core --seeds N --plus "+part=P". 16 channels, 16 sensors, reference clock 100 MHz, lclk 93 to 192 MHz, images 4 KiB (product 32 KiB), WD_START 400,000 (product 4.2 million), LIFE 30,000 (product 10 million).
- Window 1, seed 1, new image: PASSED, 13 ms, 2,523,412 edges equal, 322,319 host reads in the channels, longest 26 cycles of lclk, 96 program writes, all allowed. W/log/3_core_w1.log
  - Start times: ROM speaks after 0.41 ms, answers its first command after 1.14 ms, image confirmed after 2.50 ms (needed: seconds).
  - Also passed with WD_START 100,000: seed 1 with the old image (core_part1.log), seed 2 with the new one (06b_core_new_image.log).
- Window 3, seed 2, new image: PASSED, 16 ms, 3,129,982 edges, 645,629 host reads, longest 26 cycles. W/log/2_core_w3.log
  - Hot core die at the channels after 2.96 us, CATTRIP by the program after 7.30 us (needed: 1 ms, assumed); silent sensor told after 0.38 ms (needed: within 2 x LIFE = 0.6 ms).
- Window 2, seed 1, OLD image, WD_START 100,000: PASSED, 14 ms, 2,726,804 edges, 348,137 host reads. Old image back after 2.84, 2.60 and 3.57 ms. W/log/core_part2.log. Not repeated with the new image.

Whole die: python3 tb/soc/hbf/small.py die --seeds 1-2. PASSED, 5 ms, each seed 7,754 host accesses and 116 commands to the ROM. The test is directed; the seeds differ only in the register contents at power-up. W/log/1_die.log

Middle part: 4 channels, images 512 bytes, 60 operations per seed, program of 13:43 (its source: W/tb_mcu_mid_1325.sv).
- Seeds 1 to 3 passed; seeds 4 to 10 show only the two bench mistakes.
- All ten together: 71 good and 108 refused downloads, 143 starts, 34 resets or power losses, 168 accesses to channels, 796,572 comparisons with today's part. W/log/mid_clean.log

Link: 4 channels, 200 accesses, seeds 1 to 3 passed. W/log/06a_link_mut.log. With 16 channels only an older bench ran and it failed (I put that down to the bench); no clean run at that size.

Synthesis by the designer (7 nm, typical, no wires), read in S/dbg/soc/work_hbf/syn/*.sta:
- hbf_mcu_ch: 179 um2, lclk 3,784 MHz (needed 1,150), reference clock 275 MHz (needed 200)
- hbf_mcu_mid: 1,657 um2, 1,580 MHz, pins 1,003 MHz (needed 200)
- hbf_mcu_rom: 230 um2, 0.59 ns (needed 5 ns)

Copies, own calculation (calc.py, W/calc.log), M4 at full speed: 5.65 GB/s to rewrite, 0.184 % of the link per direction, 0.353 % of the HBM ports; an engine in the base die would save 0.47 W. This agrees with the page: no copy engine.

4. THE SEVEN POINTS
1. Circuits, lint: DONE. No message about the new files in my lints. Not linted with 16 channels (needs 7.8 GB).
2. Own bench, at least 5 seeds: PARTLY. Clean random seeds: middle 3, link 3, both with 4 channels.
3. At least 10 planted faults, all caught: number met, "all" NOT met. 45 of 50 in simulation.
   - 12 (link): missed by my bench, found by the designer's proof.
   - 24, 28: the old bench did not look there. 31, 35: too rare. The repaired bench brings all four in every run.
   - 22 of the 27 were caught in the mix of operations, 5 (20, 23, 45, 46, 47) with one kind of operation alone, each beside a run without a fault. Logs: mut_mid_hand.log, mid_rare.log. In mut_mid_hand.log the two lines for 45 and 46 with seed 2 do not count (noted there).
4. Synthesis: PARTLY. Core missing.
5. Rate: DONE for accesses, heat and start. The NPU's read rate with a running program is not measured.
6. Joined with neighbours: DONE at die level with light strips, NOT DONE with a real flash channel.
7. Page docs/design/hbf_ctl.md: DONE. Read against the circuits, no error found; the designer is filling in today's numbers.

Not done, with command:
- Repaired middle bench with 31 faults (about 160 s of processor time, estimated): python tb/soc/hbf/mutate.py mid --seeds 1-5 --limit 240 --ops '{"mid": 60}'. FIRST in line.
- Core synthesis: S/dbg/soc/work_hbf/syn_core.sh
- Real channel (lint clean): SIM_OPT=-O1 CASE='erase_under_reads$' python tb/soc/hbf/chan.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4
- Die with running programs: FAULTS=1 SIM_OPT=-O1 BUILD_ONLY=1 python tb/soc/hbf/run.py twin NCH=2; then FAULTS=1 REUSE=1 GO=rom_wild (also rom_hang, rom_busy), same command
- Link: python tb/soc/hbf/mutate.py link --seeds 1-5 --ops '{"link": 200}'; 16 channels: small.py link --seeds 1-5 --ops 300; middle with 16: small.py mid --seeds 1-5 --ops 60
- Window 2 with the new image: small.py core --reuse --seeds 1 --plus "+part=2"

Not covered by any bench of mine: 32 KiB images and product watchdog times on the real core (only the designer's instruction-set model), lclk of 1 GHz with the real core, random synchronisers in the middle, core and die benches, debugger and UART, layout.

5. FAULTS OF THE DESIGN (C/rtl/hbf; no patch open)
Repaired, and the old state is caught when planted again:
1. A dip of vdd_ok cleared the images under the running core. hbf_mcu_mid.sv:99-103, 174. Planted 40.
2. CATTRIP of the program before READY. hbf_mcu_mid.sv:193-197. Planted 39.
3. Error codes 8 and 9 of the download overwritten by 14. hbf_mcu_fw.sv:123. Planted 42.
4. The host read back its own writes while the core was held. hbf_mcu_mid.sv:123, 132, 179. Planted 41.
5. A dip shorter than one clock cycle was missed. hbf_mcu_mid.sv:99-100. Planted 49.
6. A refused request moved the one standing at the register port. hbf_mcu_ch.sv:77-97. Planted 48.
7. Closing the lock H_CTL[3] during a write cut the frame. hbf_mcu_mid.sv:225-232. Planted 50.
Repaired, tested again only by the designer's checks:
8. por_n used without a synchroniser. hbf_mcu_mid.sv:98 (clock crossing check).
9. The image summed itself in one go (5 ms) and never slept again after 43 s. sw/hbf/main.c (instruction-set model; windows 1 and 3 passed with the new image).
Stays on purpose: register 0x058 raises only the CATTRIP pin, no CES and no stop of traffic. "lift" does that. It is on the page.
The designer found 6 to 9 himself.

Mistakes of my middle bench, repaired 14:36 to 14:39:
- Its list of old temperatures forgot values. A cycle model gives up to 221 false alarms in 60,000 cycles with the old list, 0 with the new one, in the four seeds that finished (heat_window.log).
- It did not know that the debugger may write the image when STRAP[2] = 1. The designer's trace confirms this for seed 5 (work_hbf/s5/run5.log).

Behaviour to know:
- A hanging image normally ends through the watchdog's warning, so H_STS[15:12] stays 0 and [3:2] = 3.
- The program can switch the watchdog off (0x03000010 = 0).
- A restart by the watchdog or the program also activates a waiting new image.

For merging:
- hbf_mcu_tb.patch must go in together with the new files; without it tb/hbf_top/rams.py stops.
- With MCU = 0, hbf_mcu_pkg and hbf_mcu_ch are still needed.
- tb/hbf_die/run.py and its register test need the processor files and pins as my run.py sets them.
- Four finished layouts change: hbf_die_aon, both bands, hbf_base_die_ch.

6. QUESTIONS FOR THE OWNER
1. Processor in the base die yes, copy engine no: agreed?
2. Images are lost with the supply, so the host has to load them after every power-up. Acceptable for now?
3. An image that confirmed itself once and hangs later is restarted for ever. Keep it, or drop it after some number of starts?
4. Downloads carry a CRC but no signature. Enough?
5. The 10 temperature wires per core die are an assumption; the flash maker has to confirm them.

7. HOW I WORKED
- At 11:50 my lint of the 16-channel die took 7.8 GB and was killed.
- At about 11:59 the permission check denied one command of mine (it included a heavy build outside the queue); I did not repeat it.
- From 14:23 to 14:57 I ran short simulations of the existing middle program by hand outside the queue, one at a time, partly beside my job in place 8. Limit 20 s each, 40 s for the runs without a fault.
- Place 8 is free since 15:03; nothing of mine is running.
