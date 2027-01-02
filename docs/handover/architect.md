# Architecture: step model, fast model, search of packages (key: architect)

Every speed here is calculated. Nothing of the package was measured; the RTL runs that the models are compared with are simulations. State of 25 December 2026, 22:47 UTC.

## 1. What I own

| file | what it is | md5 |
|---|---|---|
| model/channel.c | one flash channel in time steps, same rules as rtl/weight_stage.sv | fd0411d6 |
| model/package_model.py | the fast model: all work between two layers overlaps, so it is an upper limit | d6c7bb44 |
| model/step/ (step.py, chain.py, chain.c, package.py, modelfile.py, flash.py, check.py, format.toml, models/*.toml) | the step model: all work of a decode step in its real order | step.py f49ad3c5, package.py bd75479c, chain.py a3bd363a, chain.c 4a9c49f0 |
| model/whole_step.py | cases, tables and tests of the step model | 6a478728 |
| model/explore.py | search over packages, packages that keep their speed for hours | d6428b28 |
| results/package_model.json, whole_step.json, gap_curve.json, lasting.json, explore.json | made by the three programs above | |
| docs/step_model.md | one page: what is counted, what is left out, how far it is tested | |

These are in the repository and belong together (version 1). A second version lies in work/step_model/one_tile, see 3.

## 2. How the models hang together

1. channel.c is compared with the RTL runs in results/m4_*.json: 113 runs, worst 2.2 %, mean 0.28 %.
2. package_model.py makes the pauses of attention out of requests, tokens and tiles and calls channel.c for each layer. Result: tokens per second if everything overlaps.
3. model/step reads a model file (one toml file per language model, 35 published ones and 3 invented future ones; format.toml explains every field) and a package (dataclass Package in
   package.py; every field can be set on the command line). It puts all work of a step in order: attention, routing, experts, sums, bridge between the dies, HBM, writes to flash.
   For the experts it uses a closed form (class Experts in step.py) that check.py compares with channel.c.
4. explore.py runs the fast model for all designs and the step model for those that could be among the best.
5. Inputs that others own: results/heat.json (heat limits), flow/plan/npu_die.json (area of the dies), results/hbm_efficiency.json (what HBM reaches). If they change, whole_step.py and explore.py must run again.

## 3. State

Finished, in the repository (version 1, all files consistent with each other):
- `python model/whole_step.py --check`: all tests hold (more of a part never slower, roofline, upper limit, channel against the RTL runs, order, capacity, planted errors seen).
- Main results, 294,000 tokens per request, 4 HBF stacks of 16 dies + 8 HBM4, two dies with 64 attention tiles each (1.78 PFLOPS of FP8 at 85 %), 128 requests, tokens per second per user / of the package:
  - MiniMax M4: 29.8 / 3,818 (upper limit 31.2 / 3,991); with experts in free HBM 31.8 / 4,070; at the heat limit of the flash (85 C, 0.60 TB/s per stack) 6.5 / 833.
  - DeepSeek-V4.1-Flash: 97.8 / 12,514 (upper limit 128.4 / 16,437); with experts in HBM 101.2 / 12,954; at the heat limit 29.1 / 3,719, with experts in HBM 90.8 / 11,623.
- Best packages for hours (results/lasting.json): M4 wants more flash with fewer dies per stack (8 stacks of 8 dies + 4 HBM4: 24.8 / 2,385 with 96 requests); V4.1-Flash is best on the base package (90.8 / 11,623).
- **These are calculated. Simulated page by page and checked by a second engineer on 26 December (results/package_sim_checked.json, model/sim):** M4 29.1 / 3,724, V4.1-Flash 87.6 / 11,213 (90.2 / 11,551 with 4-bit activations; 79.8 / 10,217 with the two result ports of today's layouts); at the heat limit 6.4 / 818 and 28.3 / 3,628, with experts in HBM 6.9 / 882 and 73.8 / 9,441. The eight stacks of 8 dies were never simulated.
- The base package does not go beyond the roofline of HBF for a whole step (M4 31.8 against 33.5, V4.1-Flash 101.2 against 148.8 per user). It gets close to it for M4 only.

Work in progress (work/step_model/one_tile, same folder layout as the repository; copy it over the repository to try it): one FP4 tile per flash channel instead of two.
The documents do NOT use it. They stay on version 1.
- New: parameter `tiles`/`fp4` = 1 in channel.c, package_model.py, step model and search; only 95 % of HBM may be filled in the fast model, too; the search calculates every design that could
  still be among the best of the step model; fields wait_first_ms, wait_later_ms, wait_heat_ms, wait_writes_ms say why a step is longer than the time to read; two rows
  "writes spread over the planes" repaired (they lost capacity, M4 105 instead of 128 requests).
- Tested: the complete `whole_step.py --check` passed on it. With two tiles all results are identical to version 1 except the two repaired rows. whole_step.json, gap_curve.json, lasting.json there are its final results.
- NOT finished: results/explore.json of this version was never made in one run (about 6 processor minutes, 50 minutes on this machine). The folder holds none.
- NOT good enough: for 8 flash stacks of 16 dies + 4 HBM stacks at full flash speed the closed form of the experts (class Experts in step.py) is up to 6.9 % faster than channel.c
  (4 + 8 stacks: 1.4 %, 6 + 6: 3.0 %; pauses of 0.1 to 1.5 times the read time, equal layers). The test `channel` does not see it, because it only takes 128 requests; it shows with 32 and 64.
  Cause: when a pause ends, the first parts of the last two experts are still in the ring, so their second parts have to go through HBM as well, and the ring is full then.
- late_parts.patch (model/step/step.py of that folder) counts this. Against channel.c: 8 + 4 between -0.4 and +4.0 %, 6 + 6 -2.0 to +1.9 %, 4 + 8 -0.8 to +0.6 % (minus = too fast).
  It does NOT pass the complete check: test `channel` 3.1 % against a limit of 1.5 % (M4, 8,000 tokens, 8 + 4 stacks, one tile), now on the careful side.
  All other tests hold with it, and all six planted errors are seen. Output: work/step_model/check_with_patch.log.
- What the error means for version 1: none of the 33 best designs of its search has 8 + 4 stacks, and the packages that last for hours are off by 1.6 % at most in the time of the experts
  (M4 on 8 stacks of 12 dies; the best ones: 0.7 % for M4 on 8 stacks of 8 dies, 0.1 % for V4.1-Flash on the base). So the documents are not touched.
- Finding, only calculated and only between two programs, no circuit is built: with one tile per channel that takes the stream and the ring, the place of the other can hold attention tiles.
  6 HBF + 6 HBM4 with 80 attention tiles per die then gives about 5 % more than the base for M4 and 4 % for V4.1-Flash with 128 requests. The closed form is 1.4 % too fast there for M4 and
  0.4 % for V4.1-Flash, so 3 to 4 % are left. For 8 HBF + 4 HBM4 with 64 requests it gives 35 % more for M4 with twice the flash; there the error is 0.8 %.

## 4. How to make every table again

Python with numpy and a C compiler are enough; the two C files are compiled at the first call. One process each, below 1 GB.

| command | makes | processor time, memory |
|---|---|---|
| python model/package_model.py --check | nothing, compares with the RTL runs | 1 s, 32 MB (measured) |
| python model/package_model.py | results/package_model.json | 1 s, 20 MB (measured) |
| python model/whole_step.py NAME ctx=32000 requests=64 flash=6 hbm=8 ... | prints one model on one package | 1 s, 36 MB (measured) |
| python model/whole_step.py --check | nothing, all tests | 69 s, 93 MB (measured) |
| python model/whole_step.py | results/whole_step.json, results/gap_curve.json, table of docs/step_model.md | about 10 minutes on this loaded machine |
| python model/explore.py --lasting | results/lasting.json | about 15 minutes on this loaded machine |
| python model/explore.py | results/explore.json, then results/lasting.json | 4 minutes for the fast part, 0.3 s for each of about 400 designs of the step model |
| python model/explore.py NAME (work in progress only) | prints the lasting packages for any model file | 1 to 2 minutes on this loaded machine |
| python3 tools/filldoc.py | puts the numbers into the documents | seconds; must end without a message about a missing field |

Only the lines with "measured" were timed on their own; the others are read from the logs of runs beside many other programs.

## 5. What is assumed

- Two microseconds to read a page, 128 planes per channel, FP8 tiles reach 85 % of their peak, 95 % of HBM may be filled, drafts are accepted at the rate in each model file.
- 128 planes of a published size do not fit on a flash die (`planes_fit` is false for the base). Chips up to 105 C need the word of the flash maker.
- Heat limits come from model/heat.py, not from a measurement. A separate program, model/heat_3d.py, agrees with it when both get the same inputs; with its own it gives less (docs/heat.md). Life counts with 100,000 writes per block; the register MAXPEC of the base die says 50,000, which would halve all years.
- Rewrites of worn blocks go into the pauses between the reads (nothing places them there yet), every attention tile has eight result ports (the circuit has two), and no page has to be read a second time. If the rewrites come at any moment, M4 falls to 6.7 and V4.1-Flash to 26.2 tokens per second and user, for hours to 3.2 and, with experts in HBM, 47.5. With two ports V4.1-Flash gets 86.5 (`results/whole_step.json`).
- Every expert is chosen equally often unless `skew` is given. Large fixed matrices are held once per package.
- The sources of the interposer sizes on offer (links in model/step/package.py) were only seen as excerpts of a search, never opened.

## 6. Next steps, in this order

1. Copy work/step_model/one_tile over the repository, then `patch -p0 < work/step_model/late_parts.patch`.
2. `python work/step_model/tools/compare_channel.py .` : bring "best ring" below 1.5 % for every package. The patch always counts two late parts. It is only one if the ring becomes
   full just behind a second part; for M4 on 8 + 4 stacks with a pause of 0.3 this one part makes the 40 us by which the closed form is too slow (1,236 against 1,196 us per layer). So count them from
   the place in the stream at which the ring is full, or take channel.c itself for the experts of the chosen step. Room in HBM for two more second parts beyond the limit of the ring would save
   the waiting altogether (channel.c with 10 % more ring: 2.3 % faster); that is a small change of rtl/weight_stage.sv, not made.
3. Add cases with 32 and 64 requests and 8 + 4 stacks with two tiles to the test `channel` in model/step/check.py. `python model/whole_step.py --check` must end with "all tests hold".
4. `python model/whole_step.py`, then `python model/explore.py` (makes explore.json and lasting.json). The search ends with an error if its rule for leaving out designs is broken.
5. Put the scripts of work/step_model/tools to use: filldoc2.py changes tools/filldoc.py, text2.py the sentences of README.md and docs/parts/npu_hbf_design.in.md, onto_tiles.py the page of the ontology
   (the head of each file says how to call it; if a text has changed since, they stop with an error). Then `python3 tools/filldoc.py` and `python ontology/build.py --check`.
6. Decide whether one tile per channel is worth a circuit: rtl/weight_stage.sv would have to share one tile between the stream and the ring.

## 7. Traps

- The field `source` of whole_step.json and lasting.json is a hash over the program files: any change of model/whole_step.py or model/step/*.py, even of a comment, means that both files must be made again.
- channel.c belongs to package_model.py: take both or none.
- The ring in HBM has a best size: too small and the flash waits, too large and reading it back takes longer than it saves. Let the program choose it (pins=best); never compare packages with a fixed ring.
- More requests than fit do not raise an error in the fast model of version 1 for HBM between 95 and 100 % full; the step model refuses them.
- filldoc.py picks rows of whole_step.json by their `case` names; a renamed case shows up there first.
- The search takes about 6 processor minutes and prints nothing during the first part; start it in the background and keep its log.

FINAL 22:53 UTC

FINAL 22:53 UTC
