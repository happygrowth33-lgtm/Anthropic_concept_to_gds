# Reviews

One file per review, `<date>_<name>.md`. What to look at and how to describe a finding: [REVIEW.md](../REVIEW.md), sections 6 and 8.

## 25 December 2026: our own review of the roofline, on commit 3d981e5

[2026-12-25_own_roofline_review.md](2026-12-25_own_roofline_review.md): four reviewers and four second readers on the numbers, the model, the evidence and the physical limits. Several numbers were too high; the page lists the right values and what is still being calculated.

## 25 December 2026: outside review, pull request 1

Another agent reviewed commit 7d29c18 (25 December, 05:34 UTC) and sent its findings as [pull request 1](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/pull/1). It is part of the main branch since 26 December, 02:34 UTC (commit 50a63f3): five documents, unchanged, and two layouts of its own (`gds/bch_enc_7nm_asap7.gds.gz` and `gds/hbf_rd_lane_7nm_asap7.gds.gz`, see [gds/README.md](../gds/README.md)).

**Read them together with the answers.** They describe the circuits of 25 December, 05:34; most of the base die has been rebuilt since.

| Document of the review | What it holds | Answers |
|---|---|---|
| [2026-12-25_redteam.md](2026-12-25_redteam.md) | 53 findings, by block | [one by one](2026-12-25_answers_to_pull_request_1.md): 34 repaired after it, 20 before, 3 no fault, 2 open |
| [2026-12-25_verification_matrix.md](2026-12-25_verification_matrix.md) | 39 test suites repeated on that commit, and how each finding was shown | the same |
| [2026-12-25_verification_closure_plan.md](2026-12-25_verification_closure_plan.md) | why the tests had missed the findings, and what it proposes: proofs, exceptions, coverage | the same |
| [2026-12-25_whole_system_verification_report.md](2026-12-25_whole_system_verification_report.md) | written later: tests at full size, coverage, clocks, resets, package, further findings | [98 answers](2026-12-26_answers_to_the_later_findings.md), together with the next one: 12 repaired on 26 December, 35 before, 28 open, 18 no fault, 5 not for this design. Complete answers, tests and a tried repair: [later_findings](later_findings/README.md) |
| [2026-12-25_layout_status_and_asap7_support.md](2026-12-25_layout_status_and_asap7_support.md) | written later: state of the layouts, constraints, two layouts | the same |

## 25 December 2026: five reviews of commit 7d444d3

Five reviewers had this repository, the public specification and the published papers, and no contact with the designers. A second reader then follows every finding through the code and tries to prove it wrong.

| File | Question | Second reader | What happens with the findings |
|---|---|---|---|
| [2026-12-25_start.md](2026-12-25_start.md) | Can somebody work from this repository alone, and is what it says true? | none | Commands, exit codes and missing files repaired; key/value cache of M4 now counted in the model; speeds with attention gaps recalculated for long steps. Open: a test named for every requirement of the specification |
| [2026-12-25_data.md](2026-12-25_data.md) | Can a read get wrong or old data with a good status? | done, 8 of 8 findings stand | All decided, changes in work: see the lines of 06:37 and 08:38 in `docs/design/hbf_die_errata.md` |
| [2026-12-25_commands.md](2026-12-25_commands.md) | Commands, registers, start-up, heat | done, all findings stand | All decided, changes in work: lines of 06:23 and 08:50 in the same file |
| [2026-12-25_npu.md](2026-12-25_npu.md) | The circuits of the NPU | done, all 6 findings stand, two of them corrected | Findings 1 (ring) and 3 (flash reader) repaired, with the reviewers' own benches in `tb/stage/`. 2: the header of `rtl/weight_stage.sv` now states the rule that avoids it; the version in `wip/expert_engine` gives every lot of tokens a name of its own and will replace this one. 4 and 6: guide and headers corrected. 5: the bench compiles again; a short run of it in `tb/quick.py` is still missing |
| [2026-12-25_die.md](2026-12-25_die.md) | Die level, link, adapter | done, all 6 findings stand | 1 (tables believed after the supplies went away), 2 (one direction of the link stands still) and 3 (a second reset request drops the first) are repaired in `hbf_aon.sv`, `ucie_adapter_lsm.sv`, `hbf_rst.sv` and `hbf_csr.sv`, with the reviewers' own benches. 4: the write side of the link is measured and set (`RX_W` 168). 5: the four page readers of the NPU are reset together with their end of the link. 6 (a repeat counted twice) is in work with the last tests of the adapter |
