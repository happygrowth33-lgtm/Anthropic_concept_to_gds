# Rules

Everything that more than one file has to agree on stands here once: numbers, codes, registers, parameter ranges, properties of the circuit, bounds
for results. `hbf.toml` is the base die, `link.toml` the UCIe adapter, `npu.toml` the compute die. The words are explained at the top of `hbf.toml`.

```sh
python rules/check.py                  # compares RTL, benches, models, documents, layouts and results with the rules -> matrix.md, matrix.json
python rules/check.py channel_rate     # one rule: every place, with file and line
python rules/gen.py                    # writes gen/: constants for RTL and Python, the properties as assertions, the tables for people
python rules/gen.py --check            # are the files in gen/ those of today's rules?
python rules/run.py lint               # do the assertions fit the modules?
python rules/run.py tb/hbf_csr/run.py regs PL_LG=4     # a bench with the assertions in it -> results/hbf_rules_tests.json
python ontology/trace.py channel_rate  # what stands before and behind a rule, from the specification to the measured value
python rules/rerun.py --list           # stored results that did not run on the files of today: what hangs on them, their command, their time
python rules/rerun.py --run gap_a      # repeats a command in a copy of the sources, stores the rows with date and digest, or that it failed
python rules/rerun.py --check          # exit code 1 as long as a value of the ontology hangs on a result of other files
```

**Change a number:** change it in the rule, run `check.py`, repair every place that it names, run `gen.py`. A place that nobody has listed does not show
up, so a new file that repeats a rule goes into its `places`.

**A sentence with a measured or calculated number** does not follow by itself. `[[rule.line]]` names a line of a document and, for each number in it, the
row and the field of the result file that it repeats; `check.py` says which number is old. Sentences of the ontology take their numbers themselves:
`{{heat_limit_own:.1f}}` is the value of a metric, `{{heat_limit_own.low}}` another field of its row, `{{page_bytes}}` the number of a rule.

**A new rule** needs the line of the specification or the decision behind it, one sentence, the files that repeat it and the tests that would fail if it
were broken. A rule without a test, without a place in the RTL or with a missing file is shown as a hole or as an error, never as passed.

**After a change of the circuit** every result that depends on it is older: its value still stands in the ontology, but it confirms nothing. `rerun.py`
repeats what decides a verdict first, `ontology/build.py` then shows what has changed. A repeat that failed is stored as failed. Layouts are not repeated
from here: `flow/collect.py` writes the circuits that each one was made from into its row. `test_rerun.py` tries `rerun.py` against benches that lie,
`ontology/test_build.py` plants faults into the ontology.

**What nobody checks here:** a bench that reports a pass by mistake, and a number that somebody types into a result file and signs with a new digest.

**Which test has passed** follows from the stored rows (`evidence.py`). Most benches store how many tests passed and the names of those that failed, so a
row counts for a test only if the numbers show that the test ran: not if its condition leaves it out, not if it was written later, not if a failure has
a name that nobody can place. A test that expects a known fault is a failure as long as it finds it. `ran.json` keeps which tests older rows had
(`python rules/evidence.py --ran`, from the commit that brought them).

**A fault that we find ourselves** goes to the end of `findings.toml`, with the rules and statements that it breaks. They count as failed until every
test in its list `until` has passed on the files of that day. When only one kind of run can show the fault, name it: `<test> in run.py stack`.

`findings.toml` also lists what the outside review found, with the rule that each finding broke; `answers.json` holds the answers of the owners, `clauses.json`
the sentences of the specification with their tests, checked by a second reader. Both come from `ontology/take.py`.

The source files of the circuit do not use `gen/` yet: today the generated files are only compared with them.
