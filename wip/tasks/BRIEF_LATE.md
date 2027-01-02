# Brief: one late channel, and the speeds that may stand on the front page (26 December 2026, 15:15 UTC)

Read first: `$S/dbg/soc/BRIEF.md` sections 1 to 6 (task of the owner, places, rules, what "done" means) and `$S/dbg/soc/RESTART.md` (rules for the machine and for stopping processes). `S=$S`, `P=$S/push_new` (today's main, read only).

## What we know (report of the package simulation, 14:58 UTC: `$S/dbg/soc/work_pkg/REPORT_FINAL.md`; its page: `$S/dbg/soc/pkg/docs/notes/notes_package_sim.md`)
1. A program in C++ (`$S/dbg/soc/pkg/model/sim`) moves every page of whole steps of MiniMax M4 and DeepSeek-V4.1-Flash through the 64 flash channels, HBM, tiles and sums. It gives, 294K tokens, 128 requests: M4 29.1 tokens per second and user with new register values, 26.7 with those of `tb/engine`; V4.1-Flash 87.6. Our front page says 29.8 and 97.8 (calculated).
2. **One channel that is late once costs far more than its own time**, seen on the real circuits of dispatcher, staging and sums with 4 channels and stand-in tiles (`$S/dbg/soc/work_pkg/bench_late.patch`, `run.py late`): 8 us late make a V4.1-Flash layer of 16 experts 170.3 instead of 98.8 us, an M4 layer of 8 experts 339.0 instead of about 164.
   Cause as reported: `rtl/engine/eng_maker.sv` opens a lot of tokens only when a space for its inputs is free, a space becomes free when ALL channels have its results; the early channels meet parts whose activations are not there and `rtl/weight_stage_ctl.sv` line 156 stores them in the ring in HBM at once; the spaces stay taken and tile A stands still until the layer is over.
   With 1 page in 100,000 read twice (6 us late) whole steps would fall to 63.0 (V4.1-Flash) and 22.5 (M4) tokens per second and user (simulated, uncertain).
3. Proposed: **M4** needs only other register values (live spaces (2, 3), spaces of tile B (2, 2), `cfg_lead` 2; the circuit with 4 channels then takes 174.0 us instead of 339.0). **V4.1-Flash** needs a bound in the circuit: while the experts of a layer run, a channel may be at most one part ahead of the slowest channel of its stack (simulated: 8 us late then cost 8 us). A counter that waits (`weight_stage_wait.patch`) was tried and is not enough.
4. A complete channel in RTL with the HBM4 model, link, base die and flash cells runs in `$S/dbg/soc/perf/tb/perf` (another engineer, until 15:30; its notes: `$S/dbg/soc/mail/perf.md`): M4 with all 96 experts 2,002.9 us per layer, V4.1-Flash 667.0 us.

## Work copies and folders
- Circuits: work copy `$S/dbg/soc/late` (today's main d3cbe01 with the changed files of the DMA already in it, see `LATE_BASE.txt` there), work folder `$S/dbg/soc/work_late`. Designer: `rtl/`, `docs/design/`; checker: `tb/engine/`, `tb/soc/late/`. Mail file: `$S/dbg/soc/mail/late.md`.
- Sceptic of the simulator: own copy of the program in `$S/dbg/soc/work_sim` (copy `pkg/model/sim` and what it needs; never write into `$S/dbg/soc/pkg` or `work_pkg`). Mail file: `$S/dbg/soc/mail/sim.md`.
- Queue: `$S/dbg/slot <command>` for everything over 20 seconds; one job at a time per person. 4 processors for about ten people.

## Task 1: designer of the bound (late:design)
Build the smallest change of the circuits so that a channel that is late by a few us costs the layer about that time and no more, for both models, and nothing when no channel is late.
- Interface and idea first, in the mail file within 25 minutes: which circuit counts, which signal reaches the 16 channels (they stand beside each other over 27 mm; a signal to all of them takes some cycles and must be allowed to), what a channel does while it waits (it must still take what it needs so that nobody waits for it: say why there is **no deadlock**, also with experts that lie in HBM, with parts that nobody wants, at the end of a layer, after a reset and with the DMA's copies beside it).
- `npu_disp` (dispatcher, with `eng_dispatch` and `eng_maker` inside) has an **accepted layout**, `weight_stage_ctl` has none yet. If one solution leaves `npu_disp` as it is and is as good, take that one; otherwise say what the new pin costs. Look at `cfg_lead`, `n_gone`, the events and the job table that every channel already receives before you add a wire.
- Default: a register bit switches the bound off, and then every wire does what it does today (proof by the scheme of `$S/dbg/soc/dma/tb/soc/dma/same.py`, or a side-by-side simulation).
- Registers for both models as they should be set by the controller's tables (lots, lead, ring, bound), with the lines of the activation RAM they use.
- Proof: no deadlock and no lost part for a small number of channels and parts (`$S/formal/tools`, examples in `formal/` of the repository), next to the simulations of the checker.
- Synthesis of the changed blocks (`flow/synth_sta.sh`), page `docs/design/late.md` (short: problem, circuit, registers, numbers with commands, open points).

## Task 2: checker of the bound (late:check), at the same time
- First make the problem visible yourself: today's circuits, `tb/engine`, one channel late by 4, 6, 8 and 20 us, at the start, in the middle and at the end of a layer; both models with today's and with the new register values; 4 channels and, once, **16 channels** (the claim about 16 has never been tested). Then two layers in a row, so that one sees whether the disturbance ends with the layer.
- Your expectations come from the written rules (time of the layer without disturbance + the delay), not from the circuit. Compare every part and every sum: nothing lost, nothing twice, right order of the activations.
- Then the designer's circuit: the same cases, random lateness of several channels, a channel that stops for good (what does the machine do and what can the program see?), experts in HBM, empty parts, DMA copies beside it, at least 5 seeds, at least 10 planted faults in the new circuit, all caught.
- Is the late channel of the bench like a real weak page? Read how the base die repeats a read (`rtl/hbf/`, `docs/design/hbf_channel.md`) and how long the stream of one channel really stands still for a page with 1, 2 and 3 repeats, with 64 pages on the way per lane; say which delay belongs to which case.

## Task 3: sceptic of the package simulation (sim:sceptic)
Try to refute it. The question for the owner is: which speed may we print for the design as it will be built, and what does it depend on?
- Repeat the main rows yourself with the limit on open lots switched on (both models, 294K and 114K, other seeds): with and without the writes of worn blocks, with 1 page in 100,000 and 1 in 1,000 weak, with and without the bound. Say which rows of the page were made without the limit.
- Build your own account of one V4.1-Flash step and one M4 step by hand or with a small program that shares nothing with theirs: where do the 40.07 and 143.0 ms go? If you differ by more than 2 %, find out who is wrong.
- The inputs that decide most: rows of 512 bytes at the port of attention (9 ns each, no RTL to compare), the sums (`rtl/engine/eng_reduce.sv`: reading opens a row per group?), refresh, the share of the attention at the port, the 60 us for the controller per step (now measurable: 81.5 to 87.6 cycles of 2 ns per record), the shapes of the models (`model/step/models/*.toml` against the published configuration files as far as the repository has them), 128 against 114 planes.
- Its four missed planted errors and the two unexplained differences (M4, 12 experts, long pause: 23 % too fast; late channel M4 with the old registers: 21 % too fast): do they touch the numbers above?
- `work_pkg/step_py.patch` corrects the calculation (`model/step/step.py`): right or wrong, line by line? With it the calculation gives 96.1 for V4.1-Flash. What still separates 96.1 from 89.6?
- The table "where the documents claim more than the simulation gives" (section 5 of the report): check every line against `P` and give the replacement value that you would sign.
- Result: a table "print this": model, context, tokens per second and user, per package, TB/s per stack, condition in one sentence, uncertainty with its reason.

## End
17:15 UTC, first results in the mail file as they come. The final answer goes straight to the coordinator, in the order of BRIEF.md section 8, as plain text. What has not run by then is "not done", with its command.
