# boot: start-up, saved tables and heat control of one HBF channel

## 1. What I own
Start-up controller `hbf_boot` (with `hbf_boot_io`, `hbf_boot_tab`, `hbf_boot_dat`, `hbf_boot_pkg`), heat control `hbf_therm`, core-die model `tb/hbf_boot/nand_full.sv` (used by the benches of channel, die and host as well), bench `tb/hbf_boot/`, results `results/hbf_boot_*.json`.
The full notes (interface, product data, waits, times, open points, plan for round two) are `work/boot/notes_hbf_boot.md`; this page is the short way in.

| file (`rtl/hbf/`) | common set (`merge/repo`, for tests and layout), FROZEN 20:38 | first form in one piece (`rtl/hbf` of the repository before the merge) |
|---|---|---|
| `hbf_boot.sv` | 2a0d4e7d | 8e0f5e3e |
| `hbf_boot_io.sv` | 8adab787 | ec659181 |
| `hbf_boot_dat.sv` | 182f0c8d | does not exist |
| `hbf_boot_tab.sv` | 006d1014 | 006d1014 |
| `hbf_boot_pkg.sv` | 7204bb61 | b27c9e1c |
| `hbf_therm.sv` | 3e425b14 | 3e425b14 |

Bench, common set: `nand_full.sv` 77f1a667, `tb_hbf_boot.sv` 3e5f106c, `tb_hbf_therm.sv` 977110f3. Both forms have the same logic; the common one cuts the block in two (72-bit messages to `hbf_boot_dat` beside the pins, decoder step by step) and needs about 3.9 times as many cycles for the same scene in the small size.
Frozen means: only a fault that gives wrong data or a dead channel changes a circuit file. Everything else waits for round two (`round2.md`).

## 2. State (22:46 UTC). Nothing of mine runs any more. Small size = `PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2`
| what | on which files | state |
|---|---|---|
| first_start, service, warm, cuts (power cut in every erase and program of a save: scenes first, news, stop, start, twice; 195 starts after a cut) | frozen | 8 of 8 passed, 41.8 ms simulated, 22:39; row with the md5 of the files in `results_common_set/hbf_boot_tests.json`, log mgc. No wrong contents, no dead channel. Kept / given up as on earlier states, except in scene twice: 20 / 25 instead of 24 / 21. The second cut waits up to 100,000 ns for its operation in this bench (9,000 in the first form), so it comes later and more often after the new copy is complete: safe direction. Read from the test, not tried separately; every start is judged by itself in the test |
| silent_and_back (5 scenes), all_fail_and_back, silent_times, silent_resets | frozen | passed 20:16 to 21:02, 17.4 ms simulated (logs mg0, mg1, mgn, mgt, mgr); no stored row yet |
| known_not_read_back, known_partner_lost | frozen | find the two known faults (points 19 and 20), as they should; expected failures |
| 22 other tests (random lives, damage, failing blocks, silent planes, saves beside the traffic, foreign sizes, ...) | state of 17:43, first form, without the last seven lines | passed, 15.5 ms. NOT repeated on the frozen files |
| planted bugs, 101 in `mutate.py` | frozen | The 37 of `hbf_therm` have run and are found. Of the 64 of `hbf_boot`, NONE has run yet. Stored rows of an earlier state (06:55): 12 run, 9 caught. Not caught: "contents kept although the newest copy was damaged", "failed program taken as good", "news during a copy forgotten" (all three aim at other scenes since then, not run yet) |
| search over all orders of events, `protocol.py` | rules of 13:42 | 31,710 and 217,752 states, no error; 8 old rules are found |
| random lives of the rules, `protocol_random.py` | rules of 17:43 (rows of 18:13) | 2,161,089 starts, no wrong one; with silent planes AND failing blocks together 5 of 480,272 and 2 of 480,275 believe an old copy (known limit). Today's rules only in a short trial |
| heat control, `run.py therm`, also `NCH=8` | today's | passed; `results/hbf_boot_therm.json`, `hbf_boot_heat_loop.json` |
| core-die model: `nand`, `full`, `full SCR=1`, `wrong`, `misuse`, `pair`, `speed` | model of 04:48 (unchanged since) | passed; the rows count as older because two helper files changed later |
| synthesis alone, 1,000 ps, typical, no wires | state of 13:08 | hbf_boot 16,010 um2, 837 ps; hbf_therm 304.5 um2, 753 ps; no RAM. The layout of `lay/rtl_host` replaces it |
| step "read" of the layout (synthesised reading beside the RTL, full size) | frozen | equal: 228 registers over 20,835,798 clocks, random run too (22:29). The difference in `age` at 21:43 was a parameter: the bench has AGE_LG = 40 as its default, the circuit 44; with `AGE_LG=44` in the command it is gone |

**Times at full size, simulated on the frozen files (22:28, same run, `run.py time`, 2 of 2 passed, `full_size/hbf_boot_times.json`):** reset to run 1,548.8 us new device, 700.0 after a loss of power, 8,401.1 after an orderly stop, 242.1 warm reset (calculated 1,683.6 / 746.6 / 8,449.9 / 245.7); orderly stop of the block 9,695.2 us (calculated 9,671.5).
**Not proven:** the stop of a whole channel, 215 ms (calculated); the longest start with silent planes, 0.43 s (calculated, checked in the small size); the 64 planted bugs of `hbf_boot`, the 22 other tests and today's rules of `protocol_random.py` on the frozen files; all heat values (first-order model of the stack, nothing measured); the bounds of the waits for `hbf_boot_dat`, `hbf_blk` and `hbf_log` (read, not proven).
**Known faults, for round two:** 18 a plane that falls silent in the middle of an operation keeps the stop waiting for ever (no bit; the host writes BUCR when SHST is not 2 after 500 ms); 19 a copy of the tables is not read back (three faults at once, then old contents are believed); 20 a silent plane above number 7 takes its good partner along on a new device.

## 3. Next steps, in this order. All in the root of the common set, tools as in the main README, `JOBS=1`
A simulation needs 30 MB and about 6.1 s of processor time per simulated ms in the small size; the build of the simulator about 300 MB and 8 minutes of wall time on the loaded machine. With `KEEP=1` a built simulator is used again as long as the RTL is the same.
1. Done at 22:39 (first_start, service, warm, cuts). To repeat: `SEED=1-1 CASE='first_start|service|warm|cuts' python tb/hbf_boot/run.py boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2`, about 4.5 processor minutes.
2. `BASE='silent_and_back.*no_copy' python tb/hbf_boot/mutate.py 'all have failed|tables call bad tried|silent planes believed|came from an older|kept the contents repeated|doubted although|nobody is left|as for an erase'`, then the same with `'newest copy was damaged|program taken as good|news during a copy'`, then `python tb/hbf_boot/mutate.py left` for the rest. One build with all bugs in it, then 5 to 60 s per bug. Good: every line says "caught" and the message fits the bug; "MISSED" means that the test has to be improved.
3. `SEED=1-1 CASE='silent_and_back|all_fail_and_back|silent_times|silent_resets|known_' python tb/hbf_boot/run.py boot ...` : 2 minutes. Good: 8 passed, 2 "known fault, round two" under `failed`, exit code 0.
4. `python tb/hbf_boot/protocol_random.py` : 2 minutes, 1 process. Good: all rows that start with "planted" have been found, the others have 0 wrong starts, except the ones with silent planes and failing blocks together.
5. `SEED=1-1 CASE='life|damage|levels|failing|last_pair|program_fails|half_a_stop|damaged_newest|reset_forgets|cattrip_stays|silent$|silent_again|silent_lives|foreign|ram_lost|news_again|lending|reset_beside|reset_before' python tb/hbf_boot/run.py boot ...` : 6 minutes. Good: 22 passed.
6. Done at 22:28 inside the step "read": full size, times. To repeat on the RTL alone: `python tb/hbf_boot/run.py time PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 LIMIT=16000000 REST_LG=10 AGE_LG=44`; 20.8 ms simulated, 320 s in the test itself besides the build. Compares with the calculation (10 % allowed).
7. Model rows again: `run.py nand PL_LG=6`, `misuse PL_LG=6`, `full PL_LG=4 BLK_LG=3`, the same with `SCR=1`, `wrong PL_LG=4 BLK_LG=3 NBLK=69`, `SEED=1-3 ... pair PL_LG=6` : under a minute each besides the build.
8. Round two. Point 20 is written (three lines, `work/boot/round2/hbf_boot_merged.sv`), tried in the complete channel by top (`run` after 350,764 instead of 378,537 cycles, the good partners stay), not in this bench; then in `silent_times` the costs (0, 2, 2, 1) become (0, 1, 1, 1) and the mark of `known_partner_lost` goes. Point 19: plan of five steps, about 15 lines, in the notes. A counter in S_QUIET that raises BUCFS after 256 ms (beside point 18). One register in front of the counter in `bch_dec_seq` (`loc` to `found` has 18.5 ps left at 1,000 ps before routing, found by host). AGE_LG = 44 as the default of `tb_hbf_boot.sv`.

## 4. Traps
- `run.py` stores a row only for a full run or with a range of seeds (`SEED=1-1`); with `CASE` alone nothing is stored.
- A row counts only for the digest of circuit AND test files: one changed line in `test_hbf_boot.py` makes every row old.
- Read the summary lines (`** TESTS=`, `PASS`, `FAIL`), not the end of the log: a failed scene can be followed by passed ones.
- `CASE` is a pattern: `silent` also takes silent_and_back, silent_times, silent_resets; use `silent$`.
- Limits in new scenes: a start that keeps the contents needs 79,000 cycles in the small size of the common set (20,000 in the first form).
- `nand_full` ends the simulation if a command vanishes that it has not taken. A reset of the base die alone with `cfg_stall_pm` > 0 needs a holder in front of the model (signals `w_*` in `tb_hbf_boot.sv`).
- `hbf_boot_dat` never answers an operation with an empty set of planes (assertion `a_side`).
- `hbf_log`: a logged page sets the pointer of the round robin back, so the later sources can wait longer than one round when failures come without a pause.
- The heat loop in RTL (`run.py therm`, 10 tests) takes less than a minute beside the build on a free machine; for more cases use `tb/hbf_boot/heat_loop.py`: the same integers, agrees within 0.03 K and 0.04 %. `SEED=1-20 CASE='states|arithmetic'` gives the two random tests 20 different sequences.
- A synthesis in a container with default processor shares gets about 1 % of a processor beside running layouts.

- Two failed rows of the morning are in the first form's `results/hbf_boot_tests.json`: `pair PL_LG=6` (model before 09:31; the row `SEED=1-3` with 3 passed replaces it) and `time` (state before 09:30, cause never recorded; the same test passes on the frozen files).

FINAL 22:46 UTC

FINAL 22:46 UTC
