# Report late:design: the bound for a late flash channel (26 December 2026)

L = $S/dbg/soc/late (work copy), W = $S/dbg/soc/work_late (my folder). Nothing was committed. No fact here comes from memory.

## Summary
One flash channel that is late by some microseconds no longer costs the layer more than its own delay while the experts of the layer run. (One weak page silences a channel for 2 to 6 us; the checker measured that on the real read path.)
The rule: a channel puts a part of the layer in work into the ring in HBM only while it is fewer than `cfg_ahead` parts ahead of the slowest channel of its stack; else it waits. A part that has its tokens is never held. `cfg_ahead` = 0 switches the rule off.
What it needs: the news "all channels have this part" existed at the first strip. It now also goes back down the chain, on one wire with one register per strip, and every channel counts its lead: 20 registers and about 105 um2 per channel. `npu_disp`, whose layout is accepted, is untouched.
Measured on the circuits (4 channels, one of them 8 us late): V4.1-Flash 106.6 instead of 170.4 us (98.7 without a delay); M4 with today's registers 174.1 instead of 339.0 us, with the new registers 174.0 (166.2 without a delay). Nobody late: no loss.
The simulator gives the same times with 4 and with all 16 channels of a stack, and the whole steps below have 16.
Simulated for whole steps at 294K tokens: with 1 weak page in 100,000 V4.1-Flash runs at 88.1 instead of 63.0 tokens/s per user, M4 at 29.0 instead of 20.3. Without weak pages 88.6 (87.6 without the bound) and 29.1 (29.1).
Registers: `cfg_ahead` = 1 for both. V4.1-Flash live (2,3), background (2,3), lead 2: 536 lines of the activation RAM. M4 live (3,4), background (1,2), lead 2: 928 of 1,024 lines.
Proof with 2 and 3 channels, for all times: the count is right, the slowest channel is never held, and it always moves on. 16 channels are not proven.
The checker showed independently that with `cfg_ahead` = 0 all eight changed files are today's circuits in every cycle (his mail of 16:59).
One weakness stays: a delay in the pause before the experts that the channel cannot make up in time still costs V4.1-Flash up to 77 us beyond itself in a small case, as today (81). In whole steps it hardly shows.
A simpler rule, the bound also in the pause, was built first and thrown away: it costs 10 % of the speed when nobody is late (78.8 tokens/s).

## Files
- Circuits, L/rtl: weight_stage_ctl.sv (the rule, md5 da1c487f), weight_stage.sv, engine/eng_xnet.sv, engine/eng_channel.sv, engine/expert_engine.sv (new input `cfg_ahead`), npu/npu_mid_core.sv, npu/npu_strip.sv, npu/npu_channel.sv. They contain the newest strips of the DMA, so nothing has to be joined by hand: copy all eight. The joined tree dbg/soc/integ (16:08) has only four of them and cannot be built like that.
- Page L/docs/design/late.md. Proofs L/formal: props/late_chain.sv, late_model.py, entries in proofs.py, README.md, formal.json; the older proof `stage` repaired (props/weight_stage.sv, run.py).
- Patches W/for_repo: rtl_late (the eight files as one patch), dma_dut_gn, two_die_gn, perf_gn, eng_stack_gn (benches and the engine adapter need the new pins of the strip), pins_gn (layout pins of npu_mid_core), bench_timing_ahead (tb/engine), package_sim_bound with model/sim/late.py (simulator).

## Numbers
Circuit rows: weight_stage_ctl.sv da1c487f, `python3 tb/engine/run.py late` in W/t1, settings and results in W/log/run_t1.log. Whole steps: `python3 W/whole.py`, W/log/whole.log. Synthesis: ASAP7, typical, no wires, W/syn_all.sh and W/sta_new.sh, W/syn/*.sta, W/log/sta_new.log.

| What | Off | `cfg_ahead` = 1 | Unit |
|---|---|---|---|
| V4.1-Flash, 16 experts, layer, nobody late | 98.8 | 98.7 | us |
| 8 us late / 20 us late | 170.4 / 156.6 | 106.6 / 118.8 | us |
| M4, 8 experts, new registers, nobody late | 166.1 | 166.2 | us |
| 8 us late | 174.1 | 174.0 | us |
| second layer (161.5), 40 us late | 203.8 | 201.4 | us |
| M4, today's registers, nobody late | 166.1 | 166.1 | us |
| 8 us late | 339.0 | 174.1 | us |
| V4.1-Flash, whole step, weak pages none / 1 in 100,000 / 1 in 10,000 | 87.6 / 63.0 / 58.8 | 88.6 / 88.1 / 85.8 | tokens/s |
| M4, new registers, the same | 29.1 / 20.3 / not run | 29.1 / 29.0 / 27.2 | tokens/s |

| Synthesis | Before | After |
|---|---|---|
| weight_stage_ctl, area; registers; shortest clock | 10,949 um2; 14,297; 1,374 ps | 11,052 um2; 14,316; 1,332 ps |
| eng_xnet | 1,421 um2; 3,028; 398 ps | 1,423 um2; 3,029; 398 ps |
| new paths, to and from the register `far` | | 589 and 211 ps |

| Proof | Result | Log |
|---|---|---|
| `python3 formal/run.py late` | 6 of 6 sizes for all times | W/log/formal_late_5.log |
| the same with `--mutants` | 5 of 5 planted faults found | W/log/formal_late_5m.log |
| `python3 formal/late_model.py`, every order of events in a small engine | @@MODEL@@ | W/log/model_sel.log, model_sel2.log |
| 4 wrong rules in it | all lock up | W/log/model_faults.log |

## Done (points of the brief)
1. RTL, lint clean: yes (W/log/lint.log, lint_eng.log).
2. Bench with a reference of its own and random traffic: the checker's (tb/soc/late), see his report. Mine measures times.
3. Ten planted faults: the checker's list, 19 of 19 caught (his mail of 17:07); mine are the nine above.
4. Synthesis: done. The target of 1.15 GHz is missed by weight_stage_ctl, before (728 MHz) and after (751 MHz): an old path, the write pointer of the ring behind a net that synthesis leaves without buffers. The new paths hold it.
5. Rate: measured. A late channel costs its delay plus or minus 0.2 us while the experts run.
6. Joined: with dispatcher, staging, sums and HBM model. With the DMA strips and the engine adapter only lint.
7. Page: written.

## Not done
- 16 channels in the circuit bench: the program would need about an hour of compiling; I stopped it (W/log/run16.log). Command: `cd W/t1 && MODEL=v41f EXPERTS=16 LAYERS=2 ATT=0.4 RING=1.0 RUNS="1/0:1:10:8 1/none 0/0:1:10:8" python3 tb/engine/run.py late NCH=16`.
- 16 channels in the proof: only 2 and 3. The model of the engine ran only partly (bounds 2, 3 and 0 with the final registers are missing): `cd L && python3 formal/late_model.py`.
- No layout of the changed blocks. First step: put W/for_repo/pins_gn.patch in, then lay out npu_mid_core and weight_stage_ctl again.
- The patches dma_dut_gn and eng_stack_gn are lint clean, but not simulated; two_die_gn and perf_gn could not be linted, because main does not have the strips of the DMA yet.
- The delay in the pause (see summary) is not repaired. A sign from `npu_disp` at the moment of the choices would do it for delays up to 8 us (W/log/early.log), so for single weak pages, but in whole steps only 0.5 tokens/s are left to win. I propose to leave it.
- The model files of the table maker still say `ahead = 0` (studies/soc_arch/models/*.toml, section [engine]); 1 is right as soon as the circuits are merged.

## Faults
- formal/proofs.py, lines 98 to 110, and props/weight_stage.sv: the proof `stage` (nothing is read from the ring before it is written) could not be built since the control became `weight_stage_ctl`; also in main. Test: `python3 formal/run.py stage --dry` stops with unknown modules (W/log/stage_dry.log). Repaired in L/formal: it runs on the new module; one sentence was missing, because `pt_ready` is a register now. Both sizes hold for all times on da1c487f (W/log/stage_8.log), and its planted fault is found (stage_8m.log).
- rtl/engine/eng_channel.sv, line 121, assertion `a_live`: it stops every simulation in which a page is lost, although the engine is made to survive that (found by the checker). Proposal: put it inside `ifndef LOST_PAGES` and let the benches that lose pages on purpose define that.
- model/sim/package_sim.py, line 479: a setting with several values stops the program. Test: `values(["spaces=1,3,1,1"])` gives a ValueError. Proposal: read "1,3,1,1" as a list.

## Questions for the owner
None.
