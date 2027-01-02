# Working papers: the tasks that were given to the designers

They say what every block was built to do, so a reviewer can compare. They are not instructions to the reader. `$S` stands for the designers' scratch folder, which is not here. "l. 2656" means line 2656 of the
specification's text (see REVIEW.md, section 4).

| Paper | Block |
|---|---|
| `common.md` | rules, tools and style for everybody |
| `hbf_die.md`, `hbf_die_errata.md` | HBF base die: plan with all interfaces, then its corrections: the numbered points and the dated decisions above them. They win over the plan, and the newest one wins |
| `hbf_read.md`, `hbf_channel.md`, `hbf_top.md`, `hbf_join.md`, `hbf_test.md` | read path; one channel; channel with the NPU's reader; 16 channels; second round (test port, self test) |
| `ecc.md` | error correction |
| `link.md`, `ucie.md` | AXI over UCIe; die-to-die adapter and PHY (the PHY was put aside later) |
| `hbm.md`, `attn.md`, `vec.md`, `engine.md` | HBM4 controller; attention tile; function units; expert engine |
| `late.md` | one flash channel is late: the bound `cfg_ahead` that keeps the channels of a stack together; a page with results, not a task |
| `whole.md`, `verify.md`, `soc_study.md` | everything of one stack together; independent checks; study of processors, network and other models |

What came out is in `docs/notes/`. For the HBM4 controller, the die-to-die adapter and the function units there are no notes yet; the text at the top of their files says how they work.
