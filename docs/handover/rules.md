# Rules, requirements and the ontology: how to go on

Key: `rules`. State of 25 December 2026, 22:05 UTC. Everything is plain Python without extra packages (tested with 3.13, tomllib is needed); a simulator is needed only for the last two commands of point 3.

## 1. What this part owns

| Folder | What stands there |
|---|---|
| `rules/hbf.toml`, `link.toml`, `npu.toml` | 240 rules and registers: every number, code, register, parameter range, property and bound that more than one file has to agree on |
| `rules/check.py` | compares RTL, benches, models, documents, layouts and results with the rules, writes `rules/matrix.md` and `matrix.json` |
| `rules/evidence.py`, `ran.json` | which test has passed on the files of today, from the stored rows of the benches |
| `rules/gen.py`, `gen/` | constants and assertions made from the rules, for RTL and Python |
| `rules/rerun.py`, `run.py` | repeat a stored result, run a bench with the assertions |
| `rules/findings.toml`, `answers.json`, `clauses.json` | the 57 findings of the outside review and our own, their answers, the 326 sentences of the specification with their tests |
| `ontology/*.toml` | objects of the page: sources, decisions, requirements, metrics; `hbf_requirements.toml`: the 50 requirements of the specification |
| `ontology/build.py`, `chain.py`, `stored.py`, `coverage.py` | put it all together into `graph.json` and `docs/hbf_spec_coverage.md` |
| `ontology/trace.py`, `page.py`, `index.py`, `take.py`, `test_build.py` | follow a chain, make the page, sign results, take in answers, plant faults |
| `results/index.toml` | which command wrote a result file, its units, and on which sources it ran |

No circuit belongs to this part.

## 2. State

- `ontology/build.py`: 0 errors. Of the 21 requirements of the roofline 0 are confirmed, 10 conditional, 2 older, 8 missed, 1 open. No green verdict from before 25 December has survived the stricter checks.
- Specification: 326 statements, 89 tested on the files of the commit of 20:20, 149 passed on older files, 41 without a stored result, 25 with a weak test, 15 without a test, 7 failed. **With the common set of circuits most of them become "older" until the benches have stored new rows. That is right.**
- `rules/matrix.md` lists every place that differs or is missing, every hole and 11 questions that nobody has decided.
- Known fault own.1 (a link can lock up at its start) counts as failed until `tb/hbf_die/test_die_link.py::test_link_start` has a stored pass on the files of that day.
- 104 of 147 stored values were made from other files than those of today, about 32 of them have no known run time. `python rules/rerun.py --list` shows them, the most important first.
- Not proven: numbers of the UCIe adapter were never compared with the UCIe document (rules with `open` in `link.toml`). Heat, lifetime and tokens per second are calculated, not measured.

## 3. How to work with it

```sh
python rules/check.py                       # all rules -> rules/matrix.md; python rules/check.py page_bytes for one
python ontology/build.py                    # graph.json, docs/hbf_spec_coverage.md; stops with exit code 1 if a link is broken or a state got better
python ontology/build.py --accept           # after you have looked at what got better
python ontology/page.py                     # ontology/index.html
python ontology/trace.py channel_rate       # from the specification to the measured value; also a line number (2285), a module, a test; --holes for all gaps
python ontology/test_build.py               # plants about 100 faults; every one has to be seen (about 35 minutes on a busy machine)
python rules/rerun.py --run heat.json       # repeats one stored result in a copy of the sources and signs it
python rules/run.py tb/hbf_csr/run.py regs PL_LG=4     # needs Verilator and cocotb: a bench with the assertions in it
```
Order after every change: `check.py`, `build.py`, `page.py`. On an idle machine about a minute together.

**Add a rule.** Copy one of the same kind in `rules/hbf.toml` (kinds and all keys are explained at its top). It needs `id`, `kind`, `source` (line of the specification or a decision), `text` (one sentence); then `places` (every file that repeats the number: `file#NAME` or `file~pattern with (one group)`), `test`, `need` (requirement of the specification). Run `check.py <id>`; then `gen.py`. A place with `?` in front may be missing.

**Add a stored result.** The bench writes its JSON into `results/`. Give the file an entry in `results/index.toml` (group, command, units). Rows that carry `sources` are signed by the bench; for others use `rules/rerun.py --run <file>`. Never type a number or a digest. A row is good only if it passed and its digest is that of today.

**Show a value on the page.** Add a `[[metric]]` in `ontology/objects.toml`: `file`, `where` (which row), `field`, `measures` (the requirement it counts for) or `compares` with `why`, `under` (its conditions). A result that is still to come has `pending = "<reason>"` and shows as open. A number inside a sentence is written as `{{metric}}` or `{{metric.field:.1f}}`.

**Add a decision.** `[[decision]]` in `ontology/objects.toml`: `id`, `short`, `name`, `by` (user or design), `at`, `effect`, `before`, `after`. A question that nobody has decided has `open = "<who decides>"`; a requirement names it in `waits_for`, later in `changed_by`.

**A statement of the specification got a test.** `[[added]]` at the end of `ontology/hbf_requirements.toml` with the statement and the test. **You found a fault:** `[[finding]]` at the end of `rules/findings.toml` with `rule`, `statements` and `until` (tests that have to pass before it is settled).

## 4. Next steps

1. Lay the new rows of the benches into `results/`, then `python rules/evidence.py --ran`, `check.py`, `build.py`, `page.py` (minutes). Seen to pass: statements move from older to tested.
2. `python rules/rerun.py --run` for `heat.json` (8 min of processor time), `explore.json` (6,560 designs, time unknown), then the streaming tests `m4_*` (minutes to an hour each). Passed: exit code 0 and a line in `results/reruns.jsonl`.
3. `python ontology/test_build.py` once after the merge.
4. Decide the 11 open questions in `rules/matrix.md`. The largest: the lifetime counts with 100,000 writes per block (`model/step/package.py`), the register MAXPEC says 50,000.
5. Let RTL and benches use `rules/gen/` instead of their own copies of the numbers.

## 5. Traps

- Benches store the number of passed tests, not their names. A row with fewer results than tests proves nothing about any of them. Better: store the names.
- `build.py` compares with the last `graph.json`: when a state gets better, look at it and use `--accept`. When it gets worse it says so and goes on.
- A changed comment in a circuit does not make a result older, any other change does.
- `[[rule.line]]` and `file~pattern` break when a sentence is rewritten: `check.py` then says "no such words". Change the pattern, not the number.
- A result that came in the same commit as a change of its sources cannot be signed later (`explore.json`, `heat.json`): it has to be run again.
- `python ontology/index.py history` needs the full history of the repository, not a shallow clone.
- `docs/design/round2.md` has points 1 to 11 only; the texts speak of points up to 20.
