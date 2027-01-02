SECOND LOOK, PART B (hbf:sceptic): the small processor of the HBF base die and the decision "no copy engine". State of 26 December, 17:11 UTC. Checked against main 1497d7e; the patches also fit 3c4daad and 65bc22f (17:08).
X = $S/dbg/soc/work_hbf/sceptic. Logs are in X/log, patches in X/patches. Numbers are from my own logs unless I name another source. Nothing is committed. Frozen files and the copies of designer and checker are untouched. No facts from memory were used.

(1) VERDICT
1. The processor's circuits and its program: yes, as "built and tested in simulation, no layout". I found no error in what the circuits do, only four weak places in the design (F7, F8, F9, F11). Each failure that I saw was a mistake of a test bench.
2. The connection to the base die: yes, but only with my follow-up patch and switched off (MCU = 0). Without that patch, main's own benches of the die, of both dies and of the performance no longer build (judged by lint and their settings; the builds were not run).
3. The reads of the NPU lose nothing beside register traffic of the processor: every time is the same to the nanosecond with and without it. Limits: one real channel with 16 planes, one seed, a traffic source in place of the core.
4. "No copy engine" is right. An engine would make a step about 1 % shorter at best: it shortens the pause for rewriting a little and does not remove it. What does remove it is 128 instead of 64 programs at a time.
5. The page and the reports: not as they stand. Most numbers hold, but nine statements are wrong, too strong or out of date. The corrections of the page are in one patch. Main has taken over my corrections so far (3c4daad, 65bc22f), except the new count of planted faults, 48 of 50.

(2) STATEMENTS (statement | verdict | proof: command; log)
- Middle part, repaired bench (never run before), 5 seeds of 60 operations | holds, with 4 channels only | mutate.py mid --seeds 1-5 --ops '{"mid": 60}'; j1_mid.log
- "The repaired bench brings all four planted faults that were missing" | wrong: three of them (28, 31, 35), not number 24 (F5). In all 30 of 31. Five seeds are needed: 39 and 49 show in the fourth only | mutate.py mid --only 19-47,49,50 --seeds 1-5; j1_mid.log, j7_mid_rest.log, j7c_mid_rest.log
- Wire ends, 5 seeds, 16 channels (first run ever) | holds after a repair of the bench; as delivered, seed 1 fails without a fault in the circuit (F6). Planted faults with 16 channels: 6 of 6 found, three of the checker (1, 2, 3) and three new ones of mine (51, 52, 53) | j4_link16.log (before), j4b_link16.log (after)
- One real flash channel beside a working program (first run ever) | holds with limits: 16 planes, 4 pipeline stages, a stand-in for the decoder, a traffic source on the real wires instead of the core. 223 accesses answered, longest 176 reference cycles, none without an answer | sceptic_chan.py top ... CASE='erase_under_reads$'; j2_chan.log
- "The read path of the NPU is not touched" by a working program | holds with the same limits, one seed. 768 pages in 16,777 ns (192.0 GB/s in the steady part), 128 pages at tR 2 us in 16,652 ns (33.83 GB/s), 768 pages beside a rewrite in 22,812 ns: identical with 250 accesses of the program and with none | sceptic_chan.py mcu; j2_chan.log, mcu_rate.txt
- Whole die with programs that run, hang or run wild (run.py twin) | NOT DONE, see (5)
- Core with PKT = 0 | holds: 4,283 um2, 1,775 ps = 563 MHz against 200 MHz needed, without wires and without the net of the reset | own timing run on the netlist that the controller's designer made at 16:13 (PKT 0, NSTK 1); sta_base_die.log
- Base die's program with today's settings of the core (changed 15:48: multiplier of several cycles, no adder for branches, no write-back stage) | holds for window 1 (start, damaged and good images, new version, log), seed 1: PASSED, 2,920,243 edges equal to today's always-on part. It is slower: the ROM speaks after 535.5 us (412.1 before), answers after 1,431.7 (1,143.1), an image has confirmed itself after 2,959.1 (2,496.4). Windows 2 (bad images) and 3 (heat, wild program) have run with the old settings only (checker) | small.py core --seeds 1 --plus "+part=1"; j3_w1b.log
- "Held in reset the die is the die of today", MCU = 1 and MCU = 0 | holds: 46,820 of 46,820 pairs each, 2 channels; parts ch, mid, mid0, wild with 3, 5, 6 and 7 goals proven; planted faults 3 of 3 and 4 of 4. The value for 16 channels (372,172) is only the designer's, from 13:25, before the last change of the script | held_small.log, held_no_mcu.log, held_faults_*.log
- "For every input and all times" | holds only if STRAP[0] = 0 (a pin without effect today; with MCU = 1 it starts the processor), the host never sets H_CTL[0], no core-die sensors are connected, and 0x280, 0x284, 0x2A4 are left out (0 today) | read in hbf_mcu_held.py
- The proof command that page and report print | wrong: it compares the die with itself (F1)
- The three patches fit today's main | holds, together with my follow-up patch | patches_3c4daad.log; nothing in rtl, tb or formal changed from there to 65bc22f
- "After it, existing die benches need the checker's run.py" | too weak: main's own programs stop (F2) | merged_cdc.log
- Clocks | holds: with all patches 7,273 flip-flops, 500 kinds of crossings, 208 of the processor, 0 without a method, 2 allowed. Main's own cdc.py: 4,591 flip-flops, 302 kinds, 0 without a method | merged_cdc_mcu.log, merged_after.log
- The repository's own rule check | holds: the same output with and without the new files and the patched die (37 known differences on main itself) | rules/check.py; rules_m4.log, rules_m4b.log
- "Without the processor nothing changes" | holds for the function only. Also with MCU = 0 the patch gives hbf_base_die_ch two pins and 179 um2 of cells (designer's value) and hbf_die_band 36 pins, so their three layouts have to be made again. Main says so since 3c4daad. The patch does not change hbf_die_aon | read in hbf_mcu_die.patch
- "11 of 11 planted holes found" | holds with a footnote: 10 by name; the 11th ends the script with a KeyError, which it counts as found | cdc_mcu.log
- Copies at 2.76 TB/s: 5.65 GB/s = 0.18 % of the link, 0.35 % of the HBM ports, 0.47 W | holds | calc_own.log
- Would an engine remove the pause for rewriting? | no, it makes it a little shorter. Per step at 294K tokens: M4 5.60 ms as built, 5.32 with an engine, 0 with 128 programs; V4.1-Flash 0.40, 0.33, 0.03 ms. Speed: M4 28.7 to 28.9 tokens/s (+0.8 %), V4.1-Flash 88.7 to 89.3 (+0.6 %); with 128 programs 29.8 and 89.5. The speeds 28.7, 88.7, 29.8 and 89.5 are the package report's (section 2.1); if a step takes longer, the gain is smaller | own calculation with the pause function of the package simulation; calc_own.log
- "At most 0.8 % of a step" (written by me at 16:46, in main from 16:51 to 17:08) | TOO TIGHT, my mistake. It holds only if a round of 64 programs still takes 77 us (75 of the flash and 2 around it). The best engine that I can think of only has to bring the pages into the planes (1.37 us): then it is +1.2 % (M4) and +0.8 % (V4.1-Flash). With nothing beside the 75 us, which is not possible, +2.0 and +1.3 % | calc_bound.log
- "The specification forbids it by its letter" (page) | wrong: "does not support" (l. 4958-4961); wear levelling inside the base die is even left to the vendor (l. 4951-4955). The designer's report says it correctly
- "An engine would cost 0.18 to 1.4 mm2 of buffers" | holds (0.177 and 1.42, memory with one port) | calc_own.log
- "What would help is 128 instead of 64 programs at a time" | holds, but its price is told nowhere: 2.13 mm2 per stack with the repository's own factor for a memory with two ports, in hbf_dat, which is already short of room for its wires | calc_own.log
- "0.47 W of 227 W" | 0.47 holds, 227 has no source. Reading alone is 177 W at 8 pJ/bit | calc_own.log
- "Host reads beside a running program: 2,466,783 in six runs, longest 27 cycles" | the sum is right, the wording is not: one of the six runs ended with "FAILED: 2" (a mistake of the bench), two used an older image | the checker's six logs
- Firmware tests 11 of 11; product start 4.75 / 6.03 / 10.50 / 139.47 ms | hold as an upper estimate from the instruction model. Its comments say 1.4 or 1.5 cycles per instruction, but it counts exactly 2.0. The real core needs 1.80 until it speaks and 1.53 until it answers (same ROM, 4 KiB memories, today's settings) | fw_test.log, fw_test_rest.log, fw_product_15.log, cpi.log
- "It can do no more than read registers and raise the alarm" | too weak: a wild program that writes the key can throttle or stop the traffic of the whole stack (F8)

(3) FAULTS (none in what the circuits do; F1 to F4 must be settled with the merge)
F1 formal/hbf_mcu_held.py l. 150-151: --old and --new have the same default, so the printed command compares the die with itself and says "proven for all times", also on a main without a processor. Smallest test: python formal/hbf_mcu_held.py --nch 2 die on main as it is. Patch: held_two_dies.patch (refuses equal dies; exit 2 in both wrong cases tried).
F2 After hbf_mcu_die.patch main's own programs stop. tb/hbf_die/run.py, cdc.py and synth.py miss hbf_mcu_pkg and hbf_mcu_ch. tb/hbf_die/tb_die.sv and tb/two_die/tb_two.sv leave 10 pins of the die open, tb/perf/tb_perf.sv 2, and an open pin ends the build with their settings. Smallest test: python tb/hbf_die/cdc.py after the patch. Patch: after_die_patch.patch, on top of the three (also: MCU = 0 as default; the checker's run.py and bench ask for MCU = 1). With it cdc.py runs (merged_after.log) and lint finds no open pin in the three benches (open_pins.log). Not run: the builds themselves, synth.py.
F3 The checker's cdc_mcu.py (to go to tb/soc/hbf/) needs cdc_mcu_default.patch with that default; run with it.
F4 NEW, a false green: tb/hbf_die_parts/tb_band.sv compares the finished netlist of the band with its RTL and is built with -Wno-lint. After the die patch it leaves the 36 new pins open without a word. Test: a netlist with two of the new wires exchanged gives "passed: 0 wrong vectors of 3000". With band_bench_mcu.patch: "FAILED: 1511 wrong vectors of 3000", and passed without the fault (band2.log). To be merged together with the die patch, before the next layout of the band is accepted.
F5 tb/soc/hbf/tb_mcu_mid.sv l. 774-775: the interrupt always comes in the same idle cycle of the 60 reads, so fault 24 (a rise during an access is lost) cannot show. Smallest test: mutate.py mid --only 24. Patch: mid_bench_phase.patch, NOT run.
F6 tb/soc/hbf/tb_mcu_link.sv l. 262 and 299: a request that the registers took while slow lasts up to 1,500 cycles of lclk after the slow time; the bench allows 200 reference cycles. Smallest test: mutate.py link --nch 16 --seeds 1. Patch: link_bench_slow.patch, run: same seed, same counts, passed.
F7 rtl/hbf/hbf_mcu_heat.sv l. 40-61: a core-die sensor that is stuck hot throttles the stack for ever, and a sensor that falls silent keeps its last value. Neither host nor program can mask one. Before sensors are connected: a mask register for the host only. No patch from me (a change of the circuit).
F8 rtl/hbf/hbf_mcu_mid.sv l. 260 and 268: with the key 0x4845 a program can write "lift" and so throttle or stop all 16 channels. It stays through restarts by the watchdog and falls only when the host stops the processor. Allowed by design, but the page says less; the wording is in page_hbf_ctl.patch.
F9 rtl/hbf/hbf_mcu_link.sv, input "forget" (register 0x040, write): no bench and no program uses it (tb_mcu_link.sv l. 60 ties it to 0). Test it or take it out.
F10 sw/hbf/common.c l. 48-57: the self test of the wires (only with the lock open) puts the old value of SCRATCH back; what the host writes there in the meantime is lost. A sentence on the page is enough.
F11 rtl/soc/ctl_core.sv l. 374: the limit of the watchdog takes any value without a key, and 0 switches it off (feeding it does need a key). One wrong store of a wild program removes the guard, and then only the host can stop it. Suggestion for the base die: refuse 0 and values above WD_START. No patch for the circuit, the core belongs to another part; the page patch says it.
F12 main, tb/hbf_die/run.py l. 137-146: lint never looks at the return code; a linter that was killed for lack of memory counts as "0 messages". One line: raise if p.returncode is negative or nothing was printed. Not tried.
F13 cdc_mcu.py l. 68: any KeyError counts as "found".
F14 sw/hbf/test_fw.py l. 6 and 175: the comments say 1.4 and 1.5 cycles per instruction, the line counts 2.0 (its odd case never comes). Harmless, because it is slower than the real core; correct the two comments.
F15 main, rules/check.py l. 45: --tree DIR always stops with a ValueError, because path_of("rtl") does not take the other tree. Patch: rules_tree.patch (one line, tried: same output as without the option).

(4) PRINT
May be printed:
- "The small processor of the base die is built and tested in simulation; no layout yet. It is switched off by default." (The last sentence only with my follow-up patch: the designer's patch switches it on.)
- "Held in reset, the die behaves as before: proven for all inputs, with the conditions named on the page." (2 channels by me, 16 by the designer.)
- "One flash channel (16 planes) gives every read at the same time with and without register traffic of the processor."
- "No copy engine in the base die: the copies need 0.18 % of the link and 0.35 % of the HBM ports, and an engine would make a step about 1 % shorter at best."
- "5 random runs each: middle part with 4 channels, wire ends with 16 channels."
- "48 of 50 planted faults found": middle part 30 of 31 (my runs), wires 18 of 19 (the checker's runs; the last one is found by the proof). docs/block_status.md l. 35 still says 45 of 50.
Not to be printed:
- "every read of the NPU is proven untouched while the processor runs" (proven only while it is held; measured for one small channel);
- "forbidden by the specification"; "of 227 W" (page l. 7 and 53, report l. 8; no source); "no time";
- "at most 0.8 % of a step";
- "the NPU's reads lose nothing beside the processor" without its limits (main has them since 17:08);
- "every other plane" (page): it reads like every second plane and means all that the reads leave free, 548 of 2,048;
- the start times 0.41 / 1.14 / 2.50 ms: with today's core they are 0.54 / 1.43 / 2.96 ms. The 2.84 / 2.60 / 3.57 ms for the way back to the old image are from the old settings, too, and not repeated. 4.75 / 6.03 / 10.5 / 139 ms only as an upper estimate from the instruction model;
- the proof command without --old.
What concerns the page is corrected in X/patches/page_hbf_ctl.patch (for docs/design/hbf_ctl.md of the designer's copy). The reports of designer and checker themselves are not changed.

(5) NOT DONE (first line of each: . X/env.sh, which sets the paths and goes into my copy)
1. The whole die with programs that run wild, hang or are busy, beside today's die. This is the largest gap that is left: export GIT_DIR=$S/push_new/.git FAULTS=1 SIM_OPT=-O1; BUILD_ONLY=1 python3 tb/soc/hbf/run.py twin NCH=2; then REUSE=1 GO=rom_wild (rom_hang, rom_busy) python3 tb/soc/hbf/run.py twin NCH=2
2. The repair for planted fault 24, and my own faults 54 to 57 in the middle part, with 16 channels: BUILD_ROOT=$X/build16 python3 tb/soc/hbf/mutate.py mid --nch 16 --only 24,54,55,56,57 --seeds 1-2 --limit 400 --ops '{"mid": 40}'
3. Windows 2 (bad images) and 3 (heat, wild program) with today's core: $X/j3_w2.sh, and the same with +part=3
4. Synthesis of the core with exactly the parameters of the base die (RAM_LG 16, BANK_LG 1 instead of 17, 2): $X/j10_syn_core.sh
5. The proof for 16 channels with today's script, and its planted faults of the connections: $X/j6_held16.sh
6. A planted fault in the bench with the real channel, to see that it is awake: $X/j9_chan_mut.sh
7. The real channel with the real decoder, with 128 planes, and with the core itself inside: no command yet. For 128 planes main has a stored result with a far denser stream of register reads (191.9 of 192.0 GB/s, results/hbf_top_rates.json, beside_registers), which I have not repeated.
8. The 13 planted faults of ROM and image: python3 sw/hbf/mutate_fw.py --iss <repository>/tb/soc/ctl; seen only in the designer's log.
9. Builds of tb/hbf_die, tb/two_die and tb/perf and of synth.py after the merge: python tb/hbf_die/run.py lint NCH=2 ($X/j8_merged_lint.sh), then each program's own shortest run.
10. Any layout.
A permission check refused one command of mine (about 16:48: removing a folder, written with variables in the path). I did not do that removal in another way; the folder did not exist, so nothing was missing. No process and no container of mine is left. Changed by me outside my folder: only entries appended to mail/hbf.md.

(6) QUESTIONS AT THE END OF THE REPORTS
For the owner:
(a) Processor yes or no? My answer: yes. Nothing that the die does today needs it; it is for the temperature of the core dies, for watching and for tests in the field. Three of the four layouts that its wires touch are still under way (hbf_die_band0, hbf_die_band1, hbf_base_die_ch). The fourth, hbf_die_aon, is accepted and has to be made again if the processor's registers for the host go into it, as the floor plan wants. So it is cheapest now.
(b) 128 instead of 64 programs at a time? It costs about 2.1 mm2 per stack and a change of finished blocks, against 3.8 % (M4) and 0.9 % (V4.1-Flash) of speed at 294K tokens (from the package report's speeds). My answer: first look whether a page can leave the memory once the plane holds it, which might need no more memory.
(c) What belongs into round 2 (test port, self tests)?
Not for the owner, but engineering: copy engine (no), programs lost with the supply (acceptable, the host loads them again), signature, restarting an image for ever, the wires of the temperature sensors (vendor).
If the processor hangs, nothing is lost: the watchdog restarts it, and the host can stop it. A start without a host works neither today nor with it.
