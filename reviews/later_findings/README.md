# Later findings: complete answers, and the tests behind them

The [answers](../2026-12-26_answers_to_the_later_findings.md) say in short what became of each finding. This folder holds the rest.

## Complete answers

`answers/` has one file per checker: `data` (flash channel), `boot` (start-up, always-on part, heat), `link` (link and sideband), `cross` (crossings, timing, layouts), `size` (sizes, start values, memory controller), `method` (tests and evidence), `system` (rate, power, lifetime). All of them describe commit 50a63f3, before the repairs of 26 December.

| Field | Meaning |
|---|---|
| `id`, `title` | the finding, with its number in the review. "own" or "NEW-" with a word instead of a number: found by a checker |
| `state` | `open`: right and not repaired in commit 50a63f3 (12 of these 40 were repaired later that day, the answers say which). `repaired before`, `no fault`, `not for this design` |
| `why`, `where` | the reason, with file and line |
| `test` | what was run or read, with its result |
| `severity`, `fix` | what it does to the design, and what would repair it |
| `second` | what the second checker said: `stands` is `yes` or `partly`, `text` corrects, `ran` says what they ran themselves |

Where `second` is `partly`, the page with the answers follows the correction. The checkers worked in copies of the repository, so some entries say "in my copy". What they mean is here now:

| In the answers | In the repository |
|---|---|
| `python formal/run.py rev2_...`, `notes_link/rev2_*.sv` | the same command in `formal/`, checkers in `formal/props/` |
| `notes_link/diephy.sh`, `diephy_tb.sv` | `link_sim/run.py`, `old_answer_tb.sv` |
| `notes_link/sbphy.sh`, `sbphy_tb.sv` | `link_sim/run.py`, `damaged_header_tb.sv` |
| `notes_size/randrun.py` | `scripts/randrun.py` |

## A page that moves while its read is being repeated (NEW-RD-1)

`new_rd_1/` has eleven tests on the whole channel in two files, one per checker, and two patches: `bench.patch` for the bench and `proposal.patch` for the circuits. The first adds the groups `move` and `ref`, a flash model in which a page can be read at its right level only (`+strict=1`), and a trace of one plane. It is not part of the bench, because the digest of the bench belongs to each of the 71 stored runs of the whole channel: all of them would be out of date. From the main folder of a fresh copy (the runs also write their results into `results/hbf_top_tests.json`; leave these lines out of a commit):

```bash
git apply reviews/later_findings/new_rd_1/bench.patch
cp reviews/later_findings/new_rd_1/test_hbf_top_*.py tb/hbf_top/
CASE='(level_kept|two_wait|false_losses|arrival|without_keep|swap_waits)$' python tb/hbf_top/run.py move PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4
CASE='refresh_moved$' PLUS=+strict=1 python tb/hbf_top/run.py move PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4
PLUS=+strict=1 python tb/hbf_top/run.py ref PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4
```

The same once more with the repair in place, after `git apply reviews/later_findings/new_rd_1/proposal.patch`: ten lines in `hbf_rd_plane.sv`, `hbf_wr_dir.sv` and `hbf_wr_pln.sv`. These files are frozen; whoever takes the repair over has to lay out `hbf_rd_dir`, `hbf_wr_dir` and `hbf_wr_ctl` again, and should measure the speed of a channel first.

| Test | With the circuits of 26 December | With the proposal |
|---|---|---|
| level_kept, two_wait, false_losses | fail: a good page is answered as lost, and a healthy block is given up | pass |
| refresh_moved with `+strict=1` | fails with the starts 1, 3 and 4 (`SEED=`), passes without `+strict=1` | passes, tried with 1 and 4 |
| page0_without_keep | fails: without `KEEP` page 0 is hit as well | passes |
| hot_block | fails in the usual case, a block that was read too often | passes |
| pages_go_back | fails: a program of the rewrite fails, the host starts again, and all pages return to the old block at once | passes |
| arrival, without_keep, swap_waits | pass: one further level, pages other than page 0 without `KEEP`, and an exchange of zones do no harm | pass |
| host_repeats | always passes: it only prints what a host sees that asks for the next level itself (`RETRY_HOST` = 1) | the same: no circuit can help such a host |

After the repair all of them belong into `tb/hbf_top`, where `rules/findings.toml` waits for them (`own.2`).

## Read lanes after a lost link

`lost_link/` runs on the bench of the compute die's flash end. It needs no change of the bench:

```bash
python reviews/later_findings/lost_link/run.py
```

| Test | With the circuits of 26 December |
|---|---|
| nothing_under_way | passes: the link is lost while the lanes are idle, and comes back |
| reads_under_way | fails: of 10,240 words 4,096 came, the last ones while the link was going down. None came in 100,000 cycles after it was up again, and none of a new order |
| reset_of_all | passes: a reset of the whole flash end brings the lanes back |

After the repair all three have to pass and belong into `tb/npu/test_flash_end.py` (`own.3` in `rules/findings.toml`).

## The link: eight proofs and two small simulations

The proofs run with `python formal/run.py NAME`, seven of them in seconds; [formal/README.md](../../formal/README.md) names the tools. `--mutants` plants the faults, `--old 7d29c18` takes the circuits that the review has read.

| Proof | Question | Result |
|---|---|---|
| `rev2_sb` | Can a sideband header leave with two halves that do not fit? | no, for all times |
| `rev2_lsm` | What stands at the message outputs in the first cycle of an error? | what would stand there without the error; from the next cycle on nothing |
| `rev2_old` | Does an answer from before a Retrain open the link behind it? | no, for all times, if the PHY ends it before it is Active again |
| `rev2_wait` | The same behind the multiplexer of the die | not within 50 cycles if the PHY is Active 8 cycles after the last word; with 7 it does. Takes some minutes |
| `rev2_sbrx` | Receiver of the adapter: are credits lost, are data taken for a message? | no, for all times, with a PHY that cuts by the operation code it has received; credits go wrong with any other |
| `rev2_mux` | Multiplexer of the die: more than four credits? | no, under the same condition |
| `rev2_muxrx` | Multiplexer of the die: are data taken for a packet? | no, for all times, one damaged header at a time |
| `rev2_fdi` | Is every handshake finished when the adapter is cut off? | yes, for all times |

The simulations need Verilator 5 and less than a minute:

```bash
python reviews/later_findings/link_sim/run.py
```

`old_answer` shows the open point behind `rev2_wait`: the PHY model of the die bench is Active 5 cycles after the last word, and there the old answer counts in 200 of 200 Retrains; with 8 cycles never. `damaged_header` shows what the PHY that was begun does with a header that has lost the bit "data follow": its data go on as a packet of their own.

## Scripts

The first five read the files of the repository, and write only to `build/later_findings` (or `$BUILD_ROOT/later_findings`). All of them but `slacks.py` need `yowasp-yosys`.

| Script | Question |
|---|---|
| `scripts/holes.py` | Does the crossing check of the base die report the reviewer's crossings when they are put back? |
| `scripts/pay.py` | Is any payload bit read while its valid bit is 0? |
| `scripts/gates.py` | Do the isolation gates still work in two finished layouts? |
| `scripts/npu_end.py` | Which crossings at the compute die's end of a link pass no gate? |
| `scripts/slacks.py` | What is left of the slack of the accepted layouts with the reviewer's margins? 15 when the answers were written, 17 today. (The files in `answers/` count 14: `eng_reduce` came after them.) |
| `scripts/randrun.py` | Does a bench still pass when its registers start at 0, at 1 or at random values? It runs any `tb/<name>/run.py` as it is |
