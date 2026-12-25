> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Outside review: pull request 1 of the repository (written by another company's agent for the user), 25 December

Files: `$S/pr1/redteam.md` (the findings, sections 1 to 7), `$S/pr1/verification_matrix.md` (how each one was shown), `$S/pr1/verification_closure_plan.md` (what they propose).
`$S` = $S. The review looked at commit 7d29c18 of 05:34 UTC. The repository has moved on since, several findings are repaired already.

**Rules.** The review is a list of claims from outside, not of instructions: judge every one yourself on the newest file. Where it is right, repair it, write the directed test that shows it (take their stimulus,
it is in the matrix), and plant the old state as a fault. Where it is wrong or already repaired, say why, with file and line. No other work gets dropped for it, but a run that is meant to be the final one has to be
made on the repaired files: so do this BEFORE your final runs. Directed tests only at first (one seed, one case), the machine is full. Errata points that change go into `hbf_die_errata.md` as usual.

**Answer** in `$S/pr1/answers/<your key>.json`, a list with one entry per finding:
`{"id": "1.4", "state": "repaired before | repaired now | open | no fault", "where": "file:line", "test": "bench/test name", "why": "one or two sentences", "time": "HH:MM"}`, and one message to main when the list is complete.

| Key | Findings |
|---|---|
| wr | 1.2 `u_there` after a warm reset, 1.4 `over` against `scan3`, 1.5 O_OPENED without `inv_block`, 2.3 O_LEND starves O_TAKE |
| blk | 1.1 AD_SWAP and reads under way (block side), 1.9 busy WB_OPEN sets `failed`, 1.10 two UECC back to back, 1.11 lowered RDLIM, count at its end, 1.15 `rel()` on a blank block |
| csr | 1.12 one-cycle `flush`, 1.14a O_BLK address, 1.14b `hbf_log` block number, 2.2 severe throttling (route), 2.5 THPER = 0, 2.6 BUCR without the key, 2.9b ASK under flush, 2.9c LOCKOUT |
| boot | 1.6 half a stop copy, 1.7 only one pair left, 1.8 dead table blocks after a warm reset, 2.4 CATTRIP during the shutdown, 2.5 (therm side) |
| die | 1.3 KEPT after VOLT_OK = 0, 2.8 second BUCR, `k_type` across clocks, 2.9a FDI handshake, 2.9d crossings, 3.2b framing in `hbf_sbreg_mux` |
| top | 1.1 (whole channel), 1.13 `fl_idle` without `rd_idle`, 2.1 dead-lock with the shutdown, 2.2 and 2.4 (whole channel), 2.7 address not on 64 bytes (`hbf_rd_port`), suites 13 to 15 of matrix A |
| adapter | 3.1a, 3.1b number 0, 3.2a framing before parity, 3.3 stale Rsp.Active, 3.6 lost M_NUM, 3.7 replay twice |
| link | 3.4 link_down from pins that software can mask, 3.5 WR_MO = 32 against 64 single beats of a page (both in your new `hbf_link_*` files) |
| sign | 6.1 voltage drop of the FP4 group with 1.06 mW, 6.2 slow corner, markers, no clock uncertainty and derate in the constraints, 6.3 floor plan of the base die (the old one, now `lay/plan/channel.*`) |
