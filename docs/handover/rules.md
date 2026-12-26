# Rules, requirements and the ontology: how to go on

Key: `rules`. State of 25 December 2026, 23:50 UTC, on the common set of circuits (commit d52f905); numbers of section 2 renewed on 26 December, 08:20 UTC. Everything is plain Python without extra packages (tested with 3.13, tomllib is needed); a simulator is needed only for the last two commands of point 3.

## 1. What this part owns

| Folder | What stands there |
|---|---|
| `rules/hbf.toml`, `link.toml`, `npu.toml` | 245 rules and registers: every number, code, register, parameter range, property and bound that more than one file has to agree on |
| `rules/check.py` | compares RTL, benches, models, documents, layouts and results with the rules, writes `rules/matrix.md` and `matrix.json` |
| `rules/evidence.py`, `ran.json` | which test has passed on the files of today, from the stored rows of the benches |
| `rules/gen.py`, `gen/` | constants and assertions made from the rules, for RTL and Python |
| `rules/rerun.py`, `run.py` | repeat a stored result, run a bench with the assertions |
| `rules/findings.toml`, `answers.json`, `clauses.json` | the 57 findings of the outside review and three of our own, their answers, the 326 sentences of the specification with their tests |
| `ontology/*.toml` | objects of the page: sources, decisions, requirements, metrics; `hbf_requirements.toml`: the 50 requirements of the specification |
| `ontology/build.py`, `chain.py`, `stored.py`, `coverage.py` | put it all together into `graph.json` and `docs/hbf_spec_coverage.md` |
| `ontology/trace.py`, `page.py`, `index.py`, `take.py`, `test_build.py` | follow a chain, make the page, sign results, take in answers, plant faults |
| `results/index.toml` | which command wrote a result file, its units, and on which sources it ran |

No circuit belongs to this part.

## 2. State

- `ontology/build.py`: 0 errors. Of the 21 requirements of the roofline 0 are confirmed, 10 conditional, 2 older, 8 missed, 1 open. No green verdict from before 25 December has survived the stricter checks.
- `stack_bw` (3.07 TB/s for a stack) is conditional since 26 December: 3.072 TB/s at tR 2 µs with 128 planes, missed at 3 µs or with 64 planes. Before, it stood as missed, because the bench that measured it had a stored row with a failed test: `CASE=silent$` ran an old form of `half_silent` (`tb/hbf_top/test_hbf_top.py`), too. That form allows a start 100,000 cycles where every first start takes 143,765, and wants the partners of silent planes to work, which they do not yet on a new device (round two, point 20). `test_hbf_top_start.py` has the right form; it has passed on the same circuits. `silent` alone was run again (26 minutes here, 1 of 1), and its row has taken the place of the old one.
- Specification: 326 statements, 279 tested on the files of today, 6 passed on older files, 9 without a stored result, 18 with a weak test, 12 without a test, 2 failed. By requirement (50): 14 tested, 3 older, 23 open, 2 failed, 1 built in part, 7 left out. The two that failed do so until own.2 is repaired. (On 25 December the table said 202 and 74: `evidence.py` had overlooked a switch of the register bench, and nine statements had tests that nobody had linked.)
- Rules: 78 numbers, 93 tables of codes (70 of them registers), 39 bounds, 26 assertions, 9 parameter ranges. `rules/matrix.md`: 39 places differ or are missing, 92 rules have a hole, 11 questions are undecided. Seven of the places belong to own.2 and own.3: their tests are not in the benches yet.
- Findings: 52 repaired, 3 no fault, 5 open (5.2 and 5.4: missing in the performance model; 7.1: its answer is older than the 326 statements; own.2: a page that moves while its read is being repeated; own.3: the read lanes after a lost link). The 98 answers to the two later documents are not in this list, they stand in [reviews](../../reviews/README.md).
- Our own fault own.1 (a link locks up at its start) counts as repaired: `test_link_start` has passed on the files of today in both kinds of run, `stack` (4 seeds, 256 starts) and `npu` (16 seeds, 1,024 starts).
- All 16 channels at once: 3,509 GB/s for whole pages, 215.6 GB/s in the slowest channel (`results/hbf_die_stack.json`; real: adapters and the base die's end of the link; stand-ins: flash channels, PHY, and at the compute side a generator of traffic with the open link core; with the compute die's own end of the link 3,509.9 and 215.6). It counts under a condition of its own, the requirement `ucie_modules` stays conditional.
- 99 stored results ran on the files of today, 74 did not. The known times of those 74 add up to 7.2 h on one core without the builds, 23 have no time, 9 cannot be repeated as they stand. `python rules/rerun.py --list` shows them, the most important first.
- `ontology/test_build.py`, run completely on the files of 26 December, 06:12 UTC: 102 faults planted, all seen. (Shortly before, 101: C-12 took the verdict out of a result whose requirement rests on a second one since 26 December. It plants its fault in another file now.) `rules/test_rerun.py` passed on 26 December with two new cases, 20 of 20.

**Not proven:** the numbers of the UCIe adapter were never compared with the UCIe document (rules with `open` in `link.toml`). Heat, lifetime and tokens per second are calculated, not measured. The assertions were checked by lint against the common set only for `hbf_csr`; in a simulation they ran twice: with `tb/hbf_csr/run.py tmr` on older files, and with `tb/hbf_boot/run.py therm` on 26 December, where the six on heat held. Nothing uses `rules/gen/hbf_rules_pkg.sv` yet. The check cannot see a wrong number that somebody types into a result file and signs, nor a bench that reports a pass by mistake.

## 3. How to work with it

```sh
python rules/check.py                       # all rules -> rules/matrix.md; python rules/check.py page_bytes for one
python ontology/build.py                    # graph.json, docs/hbf_spec_coverage.md; stops with exit code 1 if a link is broken or a state got better
python ontology/build.py --accept           # after you have looked at what got better
python ontology/page.py                     # ontology/index.html
python ontology/trace.py channel_rate       # from the specification to the measured value; also a line number (2285), a module, a test; --holes for all gaps
python ontology/test_build.py               # plants about 100 faults; every one has to be seen (40 seconds; 35 minutes when layouts run on every core)
python rules/rerun.py --run heat.json       # repeats one stored result in a copy of the sources and signs it
python rules/run.py tb/hbf_csr/run.py regs PL_LG=4     # needs Verilator and cocotb: a bench with the assertions in it
```
Order after every change: `gen.py`, `check.py`, `build.py`, `page.py`. Together a few seconds of processor time and 75 MB; on the busy machine it took 3 to 15 minutes.

**Add a rule.** Copy one of the same kind in `rules/hbf.toml` (kinds and all keys are explained at its top). A rule needs `id`, `kind`, `source` (line of the specification or a decision), `text` (one sentence); then `places` (every file that repeats the number: `file#NAME` or `file~pattern with (one group)`), `test`, `need` (requirement of the specification). Run `check.py <id>`; then `gen.py`. A place with `?` in front may be missing.

**Add a stored result.** The bench writes its JSON into `results/`. Give the file an entry in `results/index.toml` (group, command, units). Rows that carry `sources` are signed by the bench; for others use `rules/rerun.py --run <file>`. Never type a number or a digest. A row is good only if it passed and its digest is that of today.

**Show a value on the page.** Add a `[[metric]]` in `ontology/objects.toml`: `file`, `where` (which row), `field`, `measures` (the requirement it counts for) or `compares` with `why`, `under` (its conditions). A result that is still to come has `pending = "<reason>"` and shows as open. A number inside a sentence is written as `{{metric}}` or `{{metric.field:.1f}}`.

**Add a decision.** `[[decision]]` in `ontology/objects.toml`: `id`, `short`, `name`, `by` (user or design), `at`, `effect`, `before`, `after`. A question that nobody has decided has `open = "<who decides>"`; a requirement names it in `waits_for`, later in `changed_by`.

**A statement of the specification got a test.** `[[added]]` at the end of `ontology/hbf_requirements.toml` with the statement and the test. **You found a fault:** `[[finding]]` at the end of `rules/findings.toml` with `rule`, `statements` and `until` (tests that have to pass before it is settled).

## 4. Next steps

1. Take the old form of `half_silent` out of `tb/hbf_top/test_hbf_top.py` with the next complete run of that bench (it changes the digest of the bench, so every row of it has to be repeated). Until then call the other test as `CASE='\.silent$'`: `silent$` finds both.
2. After every new row of a bench the same three commands. It worked when statements move from older to tested.
3. `python rules/run.py lint` (all modules with assertions; `hbf_rd_core` alone took more than 8 minutes on the busy machine), then `python rules/run.py tb/hbf_csr/run.py regs PL_LG=4`.
4. `python rules/rerun.py --run` for `explore.json` (6,560 designs, time unknown; `heat.json` has been repeated on 26 December, it takes 8 s), then the streaming tests `m4_*` (minutes to an hour each). Passed: exit code 0 and a line in `results/reruns.jsonl`.
5. Decide the 11 open questions in `rules/matrix.md`. The largest: the lifetime counts with 100,000 writes per block (`model/step/package.py`), the register MAXPEC says 50,000.
6. Write the tests for the 32 statements that have none or a weak one: `docs/hbf_spec_coverage.md` says for each what is missing. Nobody has set a bound for the speed of writes yet: a channel reaches 3.48 of the 3.495 GB/s that its planes allow at a program time of 75 µs (`results/hbf_wr_rate.json`), without a rule.
7. Let RTL and benches use `rules/gen/` instead of their own copies of the numbers.

## 5. Traps

- Benches store the number of passed tests, not their names. A row with fewer results than tests proves nothing about any of them. Better: store the names.
- `build.py` compares with the last `graph.json`: when a state gets better, look at it and use `--accept`. When it gets worse it says so and goes on.
- A changed comment in a circuit does not make a result older, any other change does.
- `[[rule.line]]` and `file~pattern` break when a sentence is rewritten: `check.py` then says "no such words". Change the pattern, not the number.
- A result that came in the same commit as a change of its sources cannot be signed later (`explore.json`): it has to be run again.
- `python ontology/index.py history` needs the full history of the repository, not a shallow clone.
- Lay new rows beside the old ones in `results/*_tests.json`, do not replace the file: the old rows show what passed before and count as older by themselves.
- One failed test in a stored row counts against every number that comes from the same bench. Repeat the run or repair the test, do not delete the check.
- `trace.py` builds everything first; with `--stored` it takes the graph of the last build and answers at once.

## 6. Contradictions that the check does not show

- The same code stands in two circuits instead of a package: `AD_FREE = 3` in `hbf_csr_job.sv` and `hbf_blk_eng.sv`; the write status 0xD in `hbf_route.sv` and `hbf_wr_pkg.sv`. A change in one place is noticed only by a simulation.
- Read status 0x8 (page retired): `hbf_blk` no longer asks for it since the decision of 25 December, 07:15, but the read path and `tb/hbf/tb_hbf_rd.sv` still carry the wires for it (`ue_retire`, parameter `UE_RET`).
- `gen_csr.py` names lines 2557 to 2561 of the specification for GEO_R1 to GEO_R5, the text stands in lines 2562 to 2566. The registers themselves are right.
- `model/explore.py`, `FP8_USE = 0.85`: the comment names `tb/attn` as the source, no stored result has this number. It is one of the 11 open questions.

FINAL 23:54 UTC
