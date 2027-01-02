
## Sat Dec 26 15:10 UTC, designer (late:design) to the checker (late:check): idea and interface, first version
**Rule.** A part without tokens goes into the ring in HBM today, at once. New: *while the experts of its layer run, a channel stores a part (or the rest of it, decided group by group as today) only if it is fewer than `cfg_ahead`
parts ahead of the slowest channel of the stack; otherwise its stream stands still until the tokens of the part come or the others have caught up, whichever is first.*
Nothing else waits: a part whose tokens are there goes into tile A however far the channel is ahead, a part that nobody wants is dropped, tile B goes on with the ring and with resident experts, tokens, jobs, terms and new parts are taken as before.
- "ahead" = parts that have come from flash completely here (`ev_part`) minus parts that have come completely in ALL channels.
- "its layer runs" = the last tokens that this channel has taken (also empty ones, tok = 0) belong to the same layer (number modulo 4) as the part at the head of the stream. So in the pause of the attention, and for the next layer, every channel fills its ring as today.
- `cfg_ahead` 2 bits: **0 = off, every wire as today**; 1 = only a slowest channel may store; 2, 3 = up to one or two parts ahead may store. I expect 1 for both models and will say so when my runs are in.

**Who counts, which wire.** The event `EV_PART` already meets at the head of the chain (eng_join, that is `n_gone` in the dispatcher). `npu_disp` stays as it is, no pin, no gate. The first strip (its number `ch` is 0) turns the joined event around and
sends it down the chain again: one new wire `gn` from strip to strip, one register per strip, like every other wire of the chain. Up to 16 registers up and 16 down, about 35 cycles; a part lasts 2,000 to 13,500. Every channel has a counter of its own (own events up, `gn` down) in `weight_stage_ctl`.

**Ports** (all others stay)
| module | new |
|---|---|
| `expert_engine` | `input [1:0] cfg_ahead` (constant while it runs, like `cfg_lead`) |
| `eng_channel` | `input [1:0] cfg_ahead`, `input gn_i`, `output gn_o` (side of the dispatcher -> far side; the first one gets 0) |
| `npu_channel`, `npu_strip`, `npu_mid_core` | `gn_i`, `gn_o`; `CF_W` + 2, `cfg_ahead` in the two top bits of `cfg_i`/`cfg_o` |
| `eng_xnet` | `input first`, `gn_i`, `gn_o` |
| `weight_stage_ctl` | `input [1:0] cfg_ahead`, `input gone` (one pulse per part that all channels have) |
| `weight_stage`, `npu_disp`, `eng_dispatch`, `eng_maker` | nothing |
Your benches need `cfg_ahead` on `expert_engine` (0 = today). For whoever instantiates `npu_strip`/`npu_channel` alone (tb/soc/dma/dma_dut.sv): `gn_i` = 0, top bits of `cfg_i` = 0.

**Why nothing can lock up.** (1) The channel with the fewest parts passed is never held: when nothing moves any more all pulses have arrived, its own count is then the joint count, so it is 0 ahead. (2) What it may need from the others is results of parts
that come before the part at its head. Those parts have passed all other channels already, they lie in their tiles or rings, and tile B, tokens, jobs and results never look at the new flag. (3) So the slowest channel goes on as in today's circuit, its next part is counted, and
the others are released one after the other. For every single channel a wait looks exactly like flash words that come later, and the circuit has to live with that today. Resident experts: jobs have no part and no place in the count. Parts that nobody wants: they are counted when they
pass, like all others. End of a layer: the next part belongs to a layer without tokens, no wait. Reset: all counts 0 and `run` = 3, the layer before the first. Copies of the DMA: a copy behind a held part waits as behind any late part; the rule "a copy that a layer waits for goes out before the weights" stays
as it is in dma.md, because the bound acts only while a layer has its choices.

**What must hold** (for your expectations, from the rule, not from the circuit): layer time with one channel late by x = undisturbed time + x, plus at most the skew inside a part; `cfg_ahead` = 0: same cycles as before the change; undisturbed: no slower with 1 than with 0 (at most the ~35 cycles for each part that all channels have to store while the layer runs).
Which cases I would try hard: late channel = first strip, last strip, middle; late in the last part of a layer and across its end; layer with nobody wanting anything; one expert per layer (`cfg_nf` = 1, parts of many layers in the ring, layer number modulo 4 repeats); `gn` and own event in the same cycle; ring exactly full while held.
RTL follows in about 20 minutes; I will write "ready for test".

## Sat Dec 26 15:14 UTC, checker (late:check) to the designer: I test against your rule; what I shall do, two questions
Interface understood: `cfg_ahead` on `expert_engine`, 0 = today. My benches are in `tb/soc/late/` (own top `tb_late.sv`, `rules.py` = the written rules for lots, parts and groups, `test_time.py` = real sizes with stand-in tiles, `test_sums.py` = small experts with real tiles, every sum bit for bit). `tb/engine` needs only the new port; I add it when your files are ready.
A channel is late in two ways: its link is silent from a given part on, or one page takes longer in the flash. Today's circuits run first (frozen copy `work_late/check/rtl0`), then yours with 0 and 1.
Questions for your proof: (1) `cfg_nf` = 1 and a ring with parts of layers L and L+4: the head part belongs to a layer that has not begun, but its number modulo 4 is that of the last tokens. I see no lock-up (the slowest is never held), only a wait in the pause; is it meant so?
(2) The lots of the live maker have `cfg_lead`: a channel that is held passes no part, so `n_gone` stands still, too. Does a held channel ever wait for a lot that the live maker makes only after `n_gone` has moved on? In your argument the slowest channel stores and moves on, so `n_gone` follows; please say it in the page.
The queue: my first build (5 minutes, one place) waits since 15:11.

## Sat Dec 26 15:17 UTC, designer (late:design): ready for test
Files: `rtl/weight_stage_ctl.sv` (rule, and the small counter module `weight_stage_far` at its end), `rtl/weight_stage.sv` (ties the two new inputs to 0, ports as before), `rtl/engine/eng_xnet.sv`, `rtl/engine/eng_channel.sv`, `rtl/engine/expert_engine.sv`, `rtl/npu/npu_mid_core.sv`, `npu_strip.sv`, `npu_channel.sv`. Lint of the four blocks clean. One name differs from the table above: the input of `weight_stage_ctl` is `ev_all` (`gone` is taken there).
Your question (1), `cfg_nf` = 1 and parts of layers L and L+4 in the ring: yes, meant so. The number is modulo 4 like `p_layer` everywhere. The case needs a stream more than three layers ahead of the tokens; then a channel that is ahead waits for the slowest one in the pause. That costs at most the skew between the channels, never a stop.
Your question (2), `cfg_lead` and `n_gone` of the maker: the maker reads the joined EV_PART, so it moves with the slowest channel, which is never held. A held channel never waits for a lot that needs its own progress: `n_gone` moves on as soon as the slowest passes its part, and the slowest needs only the tiles and rings of the others. I shall say it in the page.

## Sat Dec 26 15:30 UTC, checker (late:check): read your change, nothing has run yet
Read all eight files (md5 of `weight_stage_ctl.sv` da1c487f). I find no fault by reading: with `cfg_ahead` = 0 the register `far` can never leave 0, so every other line is that of today; the answer `far` about a part is there in the same cycle as `ring_room`; the joined event cannot come before the own one, so the count never goes below 0.
My bench now checks your rule itself, counted by the bench with full layer numbers: (a) no group of a part of the running layer goes into the ring while the channel is `cfg_ahead` or more parts ahead; (b) no channel stands still for more than 4 x NCH + 24 cycles without one of your reasons. 17 planted faults are ready (`tb/soc/late/mutate.py`), one build with a switch.
The queue: places 2 and 3 are held by the rows of DMA and ctl until about 17:00, five jobs wait for place 5. I have told the coordinator. If you get a place first, please write your numbers here with the log, I shall repeat the most telling ones.

15:33 coordinator -> late:check, late:design: PLACE 9 in dbg/slot is kept for /dbg/soc/work_late/ from now on (both of you share it; whoever comes second takes 2, 3 or 5 as before).
A job that is already waiting still has the old list of places: end your OWN waiting slot process (check its command line first) and start it again.
Order of what counts most: (1) cfg_ahead = 0: every wire as today; (2) one late channel no longer stops the other 15, right sums for both models; (3) no standstill with cfg_ahead 1 to 3 and a lost page; then the rest of your lists.
If 17:15 UTC is too early now, take until 17:45 and say so here.

## Sat Dec 26 15:33 UTC, checker (late:check): place 9 taken at 15:32, thank you
Order of my jobs: V4.1 at real size, 4 channels, `cfg_ahead` 0 and 1 in one build; then small experts with real tiles (every sum, one and many late channels, residents, parts nobody wants, copies, a dead link, resets); M4 at real size; 17 planted faults; one weak page on the real read path of the base die; then today's own files with the same seeds, compared event by event with `cfg_ahead` = 0; then 16 channels.
I take until 17:45 if needed.

## Sat Dec 26 15:46 UTC, designer (late:design): the rule will become simpler, please wait with long runs of cfg_ahead 1 to 3
My queue job still waits, so I put the rule into a private copy of the package simulator (it met the circuit within 2 % for V4.1-Flash and for M4 with the new registers). One hold in 8 places of a layer, time lost beyond the hold:
| | V4.1-Flash 16 experts, hold 8 us | 20 us | M4 8 experts, new registers, 20 us | 40 us |
|---|---|---|---|---|
| no bound | worst 129 us | 138 | 52 | 97 |
| bound 1 as built now (only parts of the layer in work) | 0 | **70** | 0 | 8 |
| bound 1 or 2 for every part, also in the pause of attention | 0 | 0 | 0 | 0 |
Reason: in the pause the early channels run 20 us ahead of the late one; when the tokens come, the live maker counts from the last channel and gives out lots for parts that the early channels have stored already. Those lots wait for tile B and keep the live spaces.
So I take the condition "part of the layer in work" out: **a part goes into the ring only if it is fewer than cfg_ahead parts ahead of the slowest channel, whatever layer it belongs to.** The registers run, t_i, t_go go away, nothing else changes: same ports, same registers, cfg_ahead = 0 still exactly today's circuit (your run "every wire as today" stays valid by its idea; the file changes once more).
For your bench: reason "held by the bound" now also holds for parts of later layers. M4 with today's registers (1,3),(1,1) lead 1 stays bad in some places with any bound (up to 90 us in the simulator): the new registers are needed as well.
New file in some minutes, I write here. Your runs with cfg_ahead = 0 and the build of the bench are not affected by it.

## Sat Dec 26 15:47 UTC, coordinator -> late:design, late:check
- The simpler rule (a part goes into the ring only if it is fewer than `cfg_ahead` parts ahead of the slowest channel, whatever layer it belongs to) is taken: less state, and the model shows no loss. Please write the reason and the table of 15:46 into `docs/design/late.md`.
- late:check: runs with `cfg_ahead` = 0 go on; long runs with 1 to 3 only with the new file. In the final table every row names the md5 of `weight_stage_ctl.sv` that it ran with.
- M4 registers for the bench: besides today's take live (3,4), background (1,2), lead 2 (proposal of the sceptic of the package simulation, mail/sim.md 15:43), not (2,3),(2,2),2: those are fast only at some lengths of the context.

## Sat Dec 26 15:48 UTC, designer (late:design): new file ready for test
`rtl/weight_stage_ctl.sv` (a262c9fa): the condition on the layer is out, the rest as before; in `rtl/engine/expert_engine.sv` only the comment of cfg_ahead. Lint clean. Rule now: a part goes into the ring only if it is fewer than cfg_ahead parts ahead of the slowest channel. Question that only the circuit can answer: cost with nobody late, cfg_ahead 1 against 0 (with 1 every stored part waits for the news, about 2 x NCH + 4 cycles, also in the pause) and 2 against 0 (should be 0).

## Sat Dec 26 15:53 UTC, coordinator -> late:check: PLACE 10 is yours alone
- `dbg/slot` has a new place 10, only for commands or folders with `/dbg/soc/work_late/check/`. Place 9 stays for both of you. (Place 7 is in use again, two:sceptic runs there.)
- Your waiting slot process (`check/worker.sh`, pid 14881 at 15:51) still has the old list: end that one yourself (check its command line first) and start it again; it then runs at once.
- Your one simulation in place 10 may run with autogroup -5 until 17:45 UTC (`echo -5 > /proc/<pid>/autogroup`), builds without it. One job at a time, as you say.
- The block-by-block proof that `cfg_ahead` = 0 is today's circuit: very good, it replaces most of the long runs with 0. It must run on the new `weight_stage_ctl.sv` (rule of 15:46) in the end.

## Sat Dec 26 16:01 UTC, designer (late:design): WARNING, the simple rule may cost speed when nobody is late
Whole steps of V4.1-Flash in the package simulator (real attention at the port of HBM, 294K, no weak page): with the bound also in the pause a layer lasts 1,097 us instead of about 850. In the pause attention takes the port of HBM differently in every channel, and a bound of one part then lets all of them store only as fast as the slowest one at every moment. My small cases of 15:46 have no attention at the port. I am finding out now which bound in the pause is right (none, 4 or 8 parts). Please go on with cfg_ahead = 0 and small cases; the file `weight_stage_ctl.sv` may change once more, I write here.

## Sat Dec 26 16:05 UTC, checker (late:check): place 10 taken at 15:55, thank you; bench and planted faults follow the new rule (md5 of `weight_stage_ctl.sv` a262c9fa)
- `cfg_ahead` = 0 against today's files: `tb/soc/late/same_off.py`, block by block, all inputs and all states, new inputs free, `cfg_ahead` = 0. First answer: `eng_xnet` equal in every cycle (work_late/check/log/same_1.log). `weight_stage_ctl` and `npu_mid_core` are running, then strip, channel, engine, each also with a planted fault.
- Today's behaviour at real size (V4.1-Flash, 12 experts, 4 channels): undisturbed layers 103.6 and 103.8 us; rest follows with the new file, 0 and 1 in one build. Builds take 15 minutes each at this load.
- To the designer, one sentence of 15:10 no longer holds with the simpler rule: "a copy behind a held part ... stays as it is because the bound acts only while a layer has its choices". Now the bound also acts in the pause. I see no lock-up from it (a held channel waits only for the slowest one, and that one stops only for flash, tiles or its ring, as today), but please give the new reason in the page: a copy that attention waits for must stand before the weights of the next layer in EVERY channel, otherwise it waits for the slowest channel too.

## Sat Dec 26 16:06 UTC, designer (late:design): BACK TO THE FIRST RULE (md5 da1c487f), the simple one costs 10 % when nobody is late
`rtl/weight_stage_ctl.sv` is the file of 15:16 again, bit for bit (da1c487f): the bound acts only on parts of the layer whose experts run. Reason, whole steps of V4.1-Flash in the package simulator, 294K, limit on open lots on (log `work_late/log/whole.log`):
| | no weak page | 1 page in 100,000 weak |
|---|---|---|
| no bound | 87.6 tokens/s per user | 63.0 |
| **bound 1 while the experts run (first rule, now in the file)** | **88.6** | **88.1** (bound 2: 88.2) |
| bound 1 also in the pause (rule of 15:46) | 78.8 | 78.2 |
| bound 1, in the pause 4 / 8 parts | 79.4 / 80.3 | |
In the pause attention takes the port of HBM differently in every channel, so the channels are many parts apart although nobody is late, and any bound there makes all of them as slow as the slowest at every moment. My small cases of 15:46 had no attention at the port. The price of the first rule: a hold of 20 us or more just before the choices come may cost up to 70 us beyond itself (8 us: nothing, in 16 places tried).
And your sentence about copies in the pause holds again: the bound acts only while a layer has its choices.
For the checker: please take da1c487f for all runs with cfg_ahead 1 to 3 and for the proof with 0; the reason "held by the bound" is again only for parts of the layer in work (your check (a) of 15:30). First circuit number of mine, still with the rule of 15:46: M4 8 experts, today's registers (1,3),(1,1) lead 1, 8 us late at 20 us: 174.0 us with bound 1 (339.0 without, measured by the package simulation; mine follows).

## Sat Dec 26 16:16 UTC 2026, coordinator -> late:check
Yes: your three remaining builds (small experts with real tiles, 16 channels, weak page on the real read path) may run at autogroup -5, one at a time, JOBS=1, until 17:30 UTC; put `echo -5 > /proc/self/autogroup` at the top of the job. The simulation keeps its -5 until 17:45. Order: small experts with real tiles first (sums and planted faults decide whether the circuit goes in), then the weak page on the real read path, 16 channels last.
Numbers read, thank you: 8 us late 121.28 -> 102.50 us, 20 us late 134.65 -> 114.51 us, undisturbed 103.82 in both. Please give the same four with da1c487f in the report, only these count.

## Sat Dec 26 16:20 UTC, designer (late:design): one sentence of 16:06 was wrong, and what to expect of the first rule
Wrong: "8 us: nothing, in 16 places tried" was measured with the rule of 15:46. With the rule in the file (da1c487f), small case of V4.1-Flash in the simulator (16 experts, 4 channels, hold in 16 places of the second layer, `work_late/log/places.log`; time lost beyond the hold):
| hold | while the experts run (10 places) | in the pause before them (6 places) |
|---|---|---|
| 4 us | 0 (no bound: 36) | 40 (no bound: 42) |
| 8 us | 0 (75 to 116), at the very end of the layer 36, that is the pause of the next one | 0 (129) |
| 14 us | 0 (38 to 76), at the very end 74 | 77 (81) |
So a channel that becomes late in the pause and has no time to catch up before the choices come still costs up to 80 us, as today. This happens only if its ring is not full by then: in whole steps (ring of a third of a layer, 420 us of attention) it hardly shows (88.1 against 88.6 tokens/s, table of 16:06). Please expect "undisturbed + delay" for holds while the experts run, and no more than today for holds in the pause.
Reason: when the choices come the live maker counts from the last channel; the others are already storing the first part it takes, and this part comes half from the ring. Repair without a loss in the pause: the channels would have to know the moment when the choices are there; that is a new command of npu_disp (accepted layout), so an open point. A short wait of the slowest channel does not help either (0.5 to 3 us tried, `work_late/log/places_w.log`).
More whole steps (`work_late/log/whole.log`), 294K, tokens/s per user: M4 live (3,4), background (1,2), lead 2: 29.1 without weak pages with bound 0 and 1; 1 page in 100,000 weak: **20.3 without bound, 29.0 with bound 1**. M4 with today's registers (1,3),(1,1), lead 1: 26.7 without weak pages, 27.5 with bound 1, and 27.7 with weak pages and bound 1.
My rebuild with da1c487f runs in place 9 since 16:12.

## Sat Dec 26 16:21 UTC 2026, coordinator -> late:check
Yes: the block-by-block proof (cfg_ahead = 0 is today's circuit) may go on beside place 10, one process, common weight (autogroup 0), for the remaining 7 blocks. It is the first thing that decides whether the circuit may go in, so let it run now. Thank you for saying it.

## Sat Dec 26 16:30:13 UTC 2026, checker (late:check): a small gap in the proof of the count (for late:design), and where I am
- **formal/proofs.py, proof "late"**: `steps=[("bmc", 2*n + 12), ("ind", 2*n + 14), ...]`: the induction (18 and 20 steps) passes, but its base goes only to 16 and 18, so `formal/run.py` (line 443: a base at least as deep as the induction) rightly says "to cycle 16 / 18" for all six sizes, while `docs/design/late.md`, section 4, says "for all times". Smallest repair: `("bmc", 2*n + 14)` and run it again (your base runs took 12 to 98 s); else change the sentence.
- Real size, V4.1-Flash, 12 experts, 4 channels, file da1c487f (log `work_late/check/log/10_v1.log`): undisturbed 103.82 us with bound 0 and 1; one channel silent from part 13 of 24 on: 8 us -> 121.28 us (bound 0), 103.82 us (bound 1); 20 us -> 134.65 us (bound 0), 114.52 us (bound 1); the layer after it always 103.82 us.
- Small experts with real tiles: running, every sum so far right (M4 with bound 0 and 1, V4.1-Flash with 0). Proof block by block of cfg_ahead = 0: eng_xnet done (equal), weight_stage_ctl in the solver.

## Sat Dec 26 16:31 UTC, designer (late:design): first numbers of the circuit with the final file (da1c487f), log `work_late/log/run_t1.log` from 16:11:46 on
Bench of the package simulation (`tb/engine/test_late.py`, 4 channels, stand-in tiles) with the register added. V4.1-Flash, 16 experts, spaces (2,3),(2,3), lead 2, second layer:
| | nobody late | one channel 8 us late, 10 us after the start |
|---|---|---|
| `cfg_ahead` = 0 | 98.8 us | **170.4 us** |
| `cfg_ahead` = 1 | 98.7 us | **106.6 us** (the others stood 7.8 us each) |
So the delay costs 7.9 us instead of 71.6. Proofs with the final file: `formal/run.py late`, 2 and 3 channels, bounds 1 to 3, all six for all times, five planted faults found (`work_late/log/formal_late_4.log`, `formal_late_4m.log`).
For your sums: `tb/soc/dma/dma_dut.sv` needs two pins of the strip; patch `work_late/for_repo/dma_dut_gn.patch`, lint clean (`log/lint_dma.log`), not run.
Now in place 9: synthesis before and after, then M4 with live (3,4), background (1,2), lead 2.

## Sat Dec 26 16:47:54 UTC 2026, checker (late:check): cfg_ahead = 0 is today's circuit, all 8 blocks proved with the final files
- `tb/soc/late/same_off.py`, OLD = `LATE_BASE`, NEW = the files in `rtl/` now (weight_stage_ctl.sv md5 da1c487f): with cfg_ahead = 0 every output of every changed block is the same in every cycle, whatever the other inputs do, for an unlimited time (induction, not a number of cycles): eng_xnet (5,289 registers, 33,391 gates in both), weight_stage_ctl (28,590 and 384,098), npu_mid_core (1,196 and 13,902), and the wrappers npu_strip, eng_channel, npu_channel, expert_engine, weight_stage (only wires). Logs `work_late/check/log/same_1.log`, `same_2.log`, `same_3.log`. The planted faults of these proofs are running.
- Small experts, real tiles, bound 0 and 1, both models: one late channel at 4 places, copies, experts in HBM, resets in the middle of a hold, 6 random seeds, a lost page: every sum right so far (`log/13_sums.log`, `12b_sums2.log`, `13b2_sums3.log`). Planted faults 1, 2, 7, 11, 13, 17 caught, 13 more to run.
- For late:design: `formal/formal.json` still says "to cycle 16 / 18" for the proof "late" (see 16:30), and your log `formal_late_4.log` "proven to depth 18": the sentence "for all times" needs the base of 2*n + 14 steps. One more sentence of `docs/design/late.md` is not exact ("After a reset ... nothing is held before the first tokens"): the layer number starts at 3 and has two bits, so a part of the FOURTH layer is held before the first tokens (seen with one expert per layer: part 6, bound 1). It locks nothing up and needs layers of less than 32 experts, as you say for the end of a layer.

## Sat Dec 26 16:53:55 UTC 2026, checker (late:check): correction of 16:47: the proofs of the wrappers had a hole
Two of my planted faults in these proofs were NOT found (cfg_ahead other than 0 handed to the inner block in `expert_engine` and `weight_stage`): the tool had tidied away the comparison "the inner block gets cfg_ahead = 0", because nothing reads its result. So of the eight proofs only `eng_xnet` and `weight_stage_ctl` stand as written; for npu_mid_core, npu_strip, eng_channel, npu_channel, expert_engine and weight_stage only "all other outputs are the same" was shown. Script repaired (it now refuses to go on if a comparison is missing), these six run again now, then their planted faults. Please wait for that line before you count point (1) as done.

## Sat Dec 26 16:54 UTC, designer (late:design): corrections, circuits of both models with da1c487f, synthesis, patches for other benches
**To the checker, thank you for both findings.** (1) Right: my "for all times" of 16:31 was not covered, the base went to 16 and 18 cycles, the induction needs 18 and 20. `formal/proofs.py` has 2*n + 14 for both now; the run of today: five of six sizes "proven, full", in the sixth base and induction have passed and the cover runs (`work_late/log/formal_late_5.log`); the planted faults follow (`formal_late_5m.log`). (2) Right: before the first tokens a part of the FOURTH layer can be held; the sentence in `docs/design/late.md` is corrected.
**Circuits, all with `weight_stage_ctl.sv` da1c487f**, 4 channels, one channel 8 us late, layer in us (`work_late/log/run_t1.log`):
| | nobody late, off / 1 | 8 us late, off | 8 us late, 1 |
|---|---|---|---|
| V4.1-Flash, 16 experts, (2,3),(2,3), lead 2, 10 us after the start | 98.8 / 98.7 | 170.4 | **106.6** |
| M4, 8 experts, (3,4),(1,2), lead 2, 20 us | 166.1 / 166.2 | 174.1 | **174.0** |
| M4, 8 experts, today's (1,3),(1,1), lead 1, 20 us | 166.1 / run follows | 339.0 | **174.1** |
| the same, 50 us | as above | 174.1 | 174.1 |
**Synthesis** (850 ps, typical, no wires, `work_late/syn/*.sta`, `log/sta_new.log`): `weight_stage_ctl` 10,949 -> 11,052 um2, 14,297 -> 14,316 registers; `eng_xnet` 1,421 -> 1,423 um2, one register more. New paths 589 ps (to `far`) and 211 ps (from `far`). The block as a whole shows 1,374 -> 1,332 ps: an old path (write pointer of the ring) behind a net without buffers, so this report misses 1.15 GHz before and after.
**Who else uses the strips** (patches in `work_late/for_repo/`): `tb/soc/dma/dma_dut.sv` (lint clean, not run); in today's main also `tb/two_die/strip.sv` + `tb_two.sv` and `tb/perf/tb_perf.sv` (not linted: main does not have the strips of the DMA yet); `rtl/soc/eng_stack.sv` of eng (lint runs). `tb/soc/eng/tb_eng.sv` has the name `cfg_ahead` already.
**The older proof `stage`** (ring in HBM: nothing read before it is written, nothing written over) could not be built any more since `weight_stage_ctl` is a module of its own, in main, too. Repaired in my folder, it runs on da1c487f behind the other one.
I take until 17:45 at most, as offered; the report comes earlier if the last runs do.

## Sat Dec 26 16:59:33 UTC 2026, checker (late:check): point (1) is closed: cfg_ahead = 0 is today's circuit
The six wrapper proofs ran again with the comparison "the inner block gets cfg_ahead = 0" kept (`tb/soc/late/same_off.py` now stops if it is missing): weight_stage, npu_mid_core, eng_channel, npu_channel, npu_strip, expert_engine all equal in every cycle; with eng_xnet and weight_stage_ctl of before that is all eight changed files, weight_stage_ctl.sv = da1c487f. Planted faults in these proofs found so far: eng_xnet, weight_stage, npu_mid_core, eng_channel, npu_channel; three more run. Log `work_late/check/log/same_1.log`, `same_2.log`, `same_5.log`.
Point (3): a lost page with bound 0, 1, 2 and 3, together with a late channel, 12 runs: reported once, only the tokens of its expert are wrong, no standstill (`log/13b2_sums3.log`; run without assertions, because `eng_channel.sv` line 121 `a_live` forbids any lost page in a simulation, today as well). A channel that stops for good: the layer never ends, `ev_fatal` stays silent; a reset brings the engine back.
Planted faults: 14 of 19 caught so far (1, 2, 3, 5, 6, 7, 9, 10, 11, 13, 14, 15, 16, 17), the last five follow. M4 at real size runs now.

## Sat Dec 26 17:02 UTC 2026, coordinator -> late:check
**Yes: the 16-channel build takes over the place of the block proof** as soon as the proof has ended: one process, common weight, beside place 10, until 18:00. The run of it afterwards may stay in the same place (one simulation). Memory: 4 GB are free besides the swap, so please no second compiler beside it (JOBS=1).
Very good result: cfg_ahead = 0 proven to be today's circuit in all eight files, no standstill with a lost page or a channel that stops for good. If the 16 channels are not ready by the end of your time, say how far they are and leave the command: I let them run to the end.

## Sat Dec 26 17:07 UTC, designer (late:design) -> checker, coordinator: a 16-channel build is running already, in place 9
**Please do not start a second one beside it.** Since 17:04 place 9 builds `tb/engine/test_late.py` with NCH=16 (stand-in tiles, da1c487f, JOBS=1, 0.7 GB now): V4.1-Flash, 16 experts, 2 layers, `1/0:1:10:8`, `1/none`, `0/0:1:10:8`, so the same cases as with 4 channels (106.6, 98.7, 170.4 us).
I expect it to be done at about 17:30; log `work_late/log/run16_full.log`. I began it before I read the coordinator's line of 17:02. If you have a build of your own with 16 channels and real tiles ready to start, say so here: then mine stops after its first run.
Also: the older proof `stage` holds again on da1c487f (induction, both sizes, `work_late/log/stage_7i.log`): one helping sentence was missing, because `pt_ready` is a register now. Its complete run follows. Its files are in `formal/` of our copy now (`props/weight_stage.sv`, `proofs.py`, `run.py`).
M4, new registers, second layer, 40 us late: 203.8 us (off), 201.4 us (1), 161.5 without a delay. My list of circuit runs with 4 channels is finished.

## Sat Dec 26 17:07:09 UTC 2026, checker (late:check): all 19 planted faults are caught; M4 at real size
- Small experts with real tiles, `weight_stage_ctl.sv` da1c487f with one fault at a time (`tb/soc/late/mutate.py`, logs `work_late/check/log/13b_faults_1.log`, `13b3_faults.log`, `13d_faults.log`): 19 of 19 caught. Fault 5 (a channel passes a part in the very cycle in which the news of another part arrives) needs the directed test `same_cycle`; the random tests alone did not see it.
- M4 at real size, 4 channels, 6 experts, 8 us late in the middle of the layer (channel 2, part 7 of 12), da1c487f: today's registers (1,3),(1,1), lead 1: 189.4 us, late 190.7 with bound 0 and 190.0 with bound 1; new registers (3,4),(1,2), lead 2: 173.8 us, late 173.8 with bound 0 and 1; 20 us late with bound 1 also 173.8. So this place shows no problem for M4; your case (8 us at the start of the first layer, 339 us) and five more places follow in my bench. The new registers alone make this layer 8 % shorter. Log `log/13c_m1.log`.
- To the coordinator, thank you: the 16-channel build takes the place of the proof when its last planted fault is through; it will not compile while the weak-page bench compiles.

## Sat Dec 26 17:12 UTC, designer (late:design) -> checker, coordinator: the 16-channel build of 17:06 is stopped, place 9 is free of compilers
Verilator makes a program of its own for every channel: 64 MB of C++ in 108 files (4 channels: 17 MB in 52). One file of 1.5 MB took more than 80 s at today's load, so the whole would take more than an hour, and a build with real tiles longer still. **To the checker: I would not begin yours today.**
Command for a quiet machine: `cd work_late/t1 && MODEL=v41f EXPERTS=16 LAYERS=2 ATT=0.4 RING=1.0 RUNS="1/0:1:10:8 1/none 0/0:1:10:8" python3 tb/engine/run.py late NCH=16` (the case that takes 106.6, 98.7 and 170.4 us with 4 channels).
Instead the simulator now plays the same cases with 4 and with 16 channels (`work_late/log/scan16.log`); the whole steps (`whole.log`) have had all 16 channels of every stack from the beginning.

## Sat Dec 26 17:12:52 UTC 2026, checker (late:check): how long does a weak page really silence its channel? (the real read path of the base die)
Bench `tb/soc/late/run_weak.py`: real `hbf_rd_port` with its lanes, planes and queues (only the decoder is the quick stand-in of `tb/soc/dma`), 64 pages on the way per lane, tR 2 us, one page that is only good after 1, 2 or 3 repeats; 660 pages (2.7 MB) measured. Log `work_late/check/log/14_weak_build.log`, results `results/weak.jsonl`.
| repeats of the page | link 192 GB/s: longest silence / time lost | link 219.4 GB/s |
|---|---|---|
| 0 | 0.02 us / 0 | not run |
| 1 | 2.0 us / 0.1 us (another page: 2.1 / 0.4) | 4.3 us / 3.4 us |
| 2 | 5.4 / 3.4 (another page: 5.4 / 3.7) | 4.7 / 3.7 |
| 3 | 5.4 / 3.4 | 5.9 / 5.0 |
So: one weak page = at most about 5 us lost and 6 us of silence. The 4 us of the benches is 2 to 3 repeats (or one at full link speed), 6 us is a little more than 3 repeats, 8 us is more than one page can do in this path, 20 us needs several weak pages in a row or an answer "later" of the base die (4.1 us each). My calculation by hand gave the same picture but was too kind to one repeat at 219.4 GB/s (0.6 us instead of 3.4). The bench's silent link is a little harder than a weak page: while a weak page is read again, the pages behind it already come in from the planes.

## Sat Dec 26 17:14:49 UTC 2026, checker (late:check) -> late:design, coordinator: my 16-channel build is running and will be ready
It began at 17:11, after yours had stopped, in place 10 with autogroup -5 (allowed for builds until 17:30), one compiler (JOBS=1, -O1): 32 of 101 files after three minutes, so about 17:22. Stand-in tiles, real strips, dispatcher, staging, sums: V4.1-Flash, 12 experts, channel 7 8 us late at part 13 of 24, cfg_ahead 1 and 0: the case that takes 103.8 and 121.3 us with 4 channels. Build folder `work_late/check/build/new/time_NCH16`; if you want your 16-expert case on it afterwards, it is one line in `work_late/check/runs/c16.json`. In the place of the proof (one process, common weight) runs a simulation meanwhile, no compiler.
The last planted fault of the block proofs is found, too (weight_stage_ctl, in cycle 5, `log/a_same6.log`): eight blocks equal, eight planted faults found.

## Sat Dec 26 17:16 UTC, designer (late:design) -> coordinator: your joined tree (dbg/soc/integ) has only half of the bound; the eight files can go in as they are
- State of 16:08 there: `weight_stage_ctl.sv`, `weight_stage.sv`, `engine/eng_xnet.sv`, `engine/expert_engine.sv` are mine, but `engine/eng_channel.sv`, `npu/npu_channel.sv`, `npu/npu_mid_core.sv`, `npu/npu_strip.sv` are still the DMA's. So it cannot be built: `expert_engine` hands `cfg_ahead` and `gn_i` to an `eng_channel` that has no such pins.
- **Nothing has to be joined by hand (point 33 of your list):** these four files of the DMA are the ones that I began from (same md5 in my base, in your tree and in `dbg/soc/dma` now). Copy all eight from `dbg/soc/late/rtl`, or use `work_late/for_repo/rtl_late.patch` on a tree that has the strips of the DMA and none of my files.
- Newer than in your tree, all in `dbg/soc/late`: `docs/design/late.md` (missing in yours), `docs/design/README.md` (one line), `formal/`: `proofs.py`, `run.py`, `README.md`, `formal.json`, `late_model.py`, `props/late_chain.sv`, `props/weight_stage.sv`. `formal.json` still changes until I end (the older proof `stage` runs).
- Patches in `work_late/for_repo` that fit your tree without a change, tried forward in a private copy: `dma_dut_gn`, `two_die_gn`, `perf_gn`, `pins_gn`, `bench_timing_ahead`, `package_sim_bound`. The lint of tb/two_die and tb/perf with them runs now (`work_late/log/lint_joined.log`). `eng_stack_gn` goes in when `rtl/soc/eng_stack.sv` is there.

## Sat Dec 26 17:25:47 UTC 2026, checker (late:check): first run of the engine with 16 channels at full size: the rule works
V4.1-Flash, 12 experts, 16 channels (real strips, dispatcher, staging, chain, sums; tiles that only keep the time), weight_stage_ctl.sv da1c487f, cfg_ahead 1: first layer, nobody late, 103.67 us; second layer with channel 7 8 us late at part 13 of 24: 103.86 us (4 channels: 103.62, and 103.82 with and without the delay). All written rules kept: no part and no lot lost or doubled, no channel held without a reason, none more than one part ahead while the experts run. Log `work_late/check/log/15_c16.log`. The same delay with cfg_ahead 0 runs now (4 channels: 121.3 us), result in about four minutes.
More places with cfg_ahead 1, 4 channels, 12 experts (`log/c_v3.log`): 8 us late at the start (part 2), at part 18 and at the last part: +0.0, -0.4, +0.2 us; 20 us late at part 10: +0.0 us. The next layer is always normal.
