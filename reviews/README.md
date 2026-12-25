# Reviews

One file per review, `<date>_<name>.md`. What to look at and how to describe a finding: [REVIEW.md](../REVIEW.md), sections 6 and 8.

## 25 December 2026: five reviews of commit 7d444d3

Five reviewers had this repository, the public specification and the published papers, and no contact with the designers. A second reader then follows every finding through the code and tries to prove it wrong.

| File | Question | Second reader | What happens with the findings |
|---|---|---|---|
| [2026-12-25_start.md](2026-12-25_start.md) | Can somebody work from this repository alone, and is what it says true? | none | Commands, exit codes and missing files repaired; key/value cache of M4 now counted in the model; speeds with attention gaps recalculated for long steps. Open: a test named for every requirement of the specification |
| [2026-12-25_data.md](2026-12-25_data.md) | Can a read get wrong or old data with a good status? | done, 8 of 8 findings stand | All decided, changes in work: see the lines of 06:37 and 08:38 in `docs/design/hbf_die_errata.md` |
| [2026-12-25_commands.md](2026-12-25_commands.md) | Commands, registers, start-up, heat | done, all findings stand | All decided, changes in work: lines of 06:23 and 08:50 in the same file |
| [2026-12-25_npu.md](2026-12-25_npu.md) | The circuits of the NPU | under way | Findings 1 and 3 repaired on 25 December, the ring and the flash reader; 2 is solved in the version of `wip/expert_engine` that will replace the one in `rtl/` |
| [2026-12-25_die.md](2026-12-25_die.md) | Die level, link, adapter | under way | All decided, changes in work: line of 06:19 in the same file |
