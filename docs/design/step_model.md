> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# The whole-step model of the repository: brief (coordinator, 25 December 2026, 13:50 UTC)
S = $S, W = $S/work_soc_arch, N = $S/push_new (the clone that is pushed; ONLY the coordinator commits and pushes there; you write new files under N/model/step/ and the files named below, nothing else)

## Why
The owner asked for a review of roofline and verification matrix. Four independent reviewers recalculated everything ($S/roofreview/{numbers,model,physical}.json, evidence to come; sceptics try to refute them now, the coordinator sends you their verdicts).
Main result: the published whole-step values are the upper end, because `model/package_model.py` lets all work between two layers overlap. Your chain model (`W/play.py`, `final.json` "base") counts it in its real order: V4.1-Flash 12,772 instead of 17,125 tok/s at 294K, M4 3,917 instead of 4,014.
So your model becomes THE model of the repository for every headline number; the overlap model stays as the fast one for the search and as the named upper limit.

## What to deliver
1. `N/model/step/`: your model, cleaned (no scratch names: perf3 -> perf, no private paths, no names of agents, comments in plain English, as short as they are good; only what is needed to run it), with the model files (`models/*.toml`, `format.toml`), the C core compiled on first use as `model/package_model.py` does with `channel.c`,
   and `N/model/whole_step.py`: prints a table and writes `N/results/whole_step.json`, a flat list of rows: model, ctx, requests, hbf, hbm, tiles_per_die, clock_mhz, case, tok_s, tok_s_user, tbs_used (TB/s per stack in use), use, step_ms, hbm_share, compute and memory shares, and `limit` (what holds the step up most). Every row carries `source` = short hash over the files that made it.
   `python model/whole_step.py --check` runs the tests of point 4 in about a minute and ends with an error if one fails.
2. The base case = what has a place in the floor plan (lay/plan/npu_die.json): 4 HBF + 8 HBM4, two dies with 64 attention tiles each = 16,384 FP8 rows = 1.78 PFLOPS effective at 85 % (2.10 peak). 2.5 PFLOPS needs 180 tiles and has no place; it stays only as a point of the search (needs a third die or fewer other parts).
3. Corrections of the review to settle one by one (right -> repair, wrong -> say why; file $S/roofreview/answers_model.json, entries id, state, where, test, effect in %):
   a. M4: the last step computes 8 + 7 = 15 products with the output matrix (7 for the drafted tokens): numbers F10, model F12.
   b. M4's index search is missing in the FP8 work (numbers F11), key and value writes to flash (model: -0.1 to -3.3 %).
   c. Rewrites after read disturb: rate = pages read / (reads per block allowed) x pages per block. Two parameters: pages per NAND block (256 | 1,024) and reads allowed (1,000,000 published | 500,000 after reset in our register). Three schedules: planned into the pause between two steps, spread over the planes, nobody plans them.
      Published: M4 -6 % with 1,024 pages and 500,000 reads if started in the pause, -43 % or worse unplanned (model F2). Give speed and lifetime for each.
   d. Ring: the circuit has 64 part slots (`PART_LG` 6), a ring of half a layer of 96 experts needs 96 to 128. Put the number of slots into the model (parameter, 128 = planned value, a run in RTL is under way) and into `model/channel.c`.
   e. Fixed weights stand in both dies (numbers F4) with their second reading, and the traffic between the dies (yours has it already: say so).
   f. More FP8 must never make a step longer (model F8: rule `left`, package_model.py:189).
   g. HBM share between ring and attention as measured with the real controller; waiting under load (outside claim 5.4).
   h. At a slow part the channel falls back to speed grade 2: the specification knows only 8, 16, 32 GT/s and the base die runs on the clock of the UCIe PHY, so 739 MHz with 162 GB/s does not exist (physical P3). Slow case = link 96 GB/s by specification (109.7 with our link) and the compute dies at 676 MHz.
4. Tests that must hold, for all model files: more of any one resource never lowers tok/s (0.1 % tolerance); with everything but the flash free the result equals the roofline of the flash; with "everything overlaps" it meets `package_model.py` within a limit that you state and explain; the channel part meets the RTL rows of `results/m4_*.json` as `package_model.py --check` does;
   half the bandwidth never gives more than before. Plant three errors and show that the tests see them.
5. Cases for M4 and V4.1-Flash at 8K, 32K, 114K, 294K, 128 requests (and the largest number that fits): "2 us, 128 planes" (192.0 GB/s per channel); "3 us, 114 planes" (155.6); "3 us, 128 planes" (174.8); "2 us, 64 planes" (131.1: today's circuits know only powers of two, and 128 planes of the published 1.43 mm2 do not fit, physical P5);
   "slow parts" (h); "heat limit" (0.6 TB/s per stack, 85 C with 8 pJ/bit, calculated in `docs/heat.md`; this task first said 0.94); "all work overlaps" as the named upper limit; with and without pinned experts.
6. The search (`N/model/explore.py`, `results/explore.json`): add the area of the compute dies to what must fit (physical P8: 2.72 mm2 per attention tile, 83.7 mm2 per stack for the FP4 strips, 6.5 for UCIe, 20 per HBM PHY, 56.1 cells and RAM of network, vector tiles, controller; free space as you judge it, named), keep the fast model for all designs, then run the chain model for every design
   within 15 % of the front and give the front from the chain model. Keep the file format readable for `tools/filldoc.py` and `ontology/build.py`; tell me which fields change.
7. A short text `N/docs/parts/step_model.md` (one page): what the model counts, what it leaves out, how far it is tested, its values beside the upper limit.

## Rules
Calculated values are called calculated. No number typed in by hand that a file of the repository holds. Everything reproducible with the commands in the head of the file. English, plain, short. No private names or paths in N. Machine: 4 processors with a load of 45, memory tight: one process at a time, long runs in the background with nice 5.
Report to me ("main") when points 1 to 5 stand, then go on with 6 and 7.
