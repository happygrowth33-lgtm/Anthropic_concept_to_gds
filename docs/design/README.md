> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Working papers: the tasks that were given to the designers

They say what every block was built to do, so a reviewer can compare. They are not instructions to the reader. `$S` stands for the designers' scratch folder, which is not here.

| Paper | Block |
|---|---|
| `common.md` | rules, tools and style for everybody |
| `hbf_die.md`, `hbf_die_errata.md` | HBF base die: plan with all interfaces, then 47 corrections, which win over the plan |
| `hbf_read.md`, `hbf_channel.md`, `hbf_top.md`, `hbf_join.md`, `hbf_test.md` | read path; one channel; channel with the NPU's reader; 16 channels; second round (test port, self test) |
| `ecc.md` | error correction |
| `link.md`, `ucie.md` | AXI over UCIe; die-to-die adapter and PHY (the PHY was put aside later) |
| `hbm.md`, `attn.md`, `vec.md`, `engine.md` | HBM4 controller; attention tile; function units; expert engine |
| `whole.md`, `verify.md`, `soc_study.md` | everything of one stack together; independent checks; study of processors, network and other models |

What came out is in `docs/notes/`.
