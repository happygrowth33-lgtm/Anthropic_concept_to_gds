# Hand-over `top`: one complete channel of the HBF base die (`hbf_channel`), its read path, its bench - 25 December, 22:50 UTC

## 1. What I own
- Circuits: `rtl/hbf/hbf_channel.sv` 4172ebd8 (wiring of one channel: 4 AXI ports to the pins of the core dies), `hbf_pins.sv` fd29a8bc (registers on the way to the core dies), `hbf_pkg.sv` d70f0e53, and the function of the read path
  `hbf_rd_core` 48d1bf89, `hbf_rd_dir` 787c9aa8, `hbf_rd_fill` 78f34fdc, `hbf_rd_plane` ef405085, `hbf_rd_port` 13289d48, `hbf_rd_sense` d5d09950, `hbf_rd_xbar` 13feb548, `hbf_ecc_dec` 4e6f1f5f (its layout belongs to `read`).
- These and the other parts of a channel, 59 files, are FROZEN since 20:40: one digest over all of them, `809346c3`, stands in every row of my results (field `rtl`). All files equal those of the common set. Only wrong data or a dead channel may change them; everything else is on the list for round two.
- Bench `tb/hbf_top/` (tests of the assembled channel, real parts only; the core dies are the model `tb/hbf_boot/nand_full.sv`): `host.py` fe1a0058, `ref_top.py` aac06f9c (reference model outside the design), `tb_hbf_top.sv` 4f60fae8, `test_hbf_top.py` f082c51f, `test_hbf_top_start.py` 06291171,
  `test_hbf_rate.py` ecf8cce9, `run.py` 0f2730af, `mutate.py` 755f5142, `synth.py` db2a9f38, `rams.py` 063b691d. Results: `results/hbf_top_{tests,rate,bugs,synth,rams}.json`.

## 2. State (all on 809346c3)
Finished:
- **Function: 33 of 33 tests** (`hbf_top_tests.json`, 20:21 to 20:58, 16 planes, blocks of 16 pages, 4 blocks per plane and 2 spare ones, 4 registers to the core dies, seed 1, 13.8 ms of channel time, no assertion fired). Then `silent` and `half_silent` (core dies that do not answer at a start; 0 registers, time limit of the start 60,000 in place of 16,000,000 cycles): passed. 35 of 35 different tests have passed.
- **Rates and latencies** (`hbf_top_rate.json`, 17 rows, 21:07 to 21:17; 128 planes, tR 2,000 ns, blocks of 1,024 pages, 4 of the 64 blocks per plane, 4 registers to the core dies; latencies without tR, smallest to largest of 24):

| Row | Value |
|---|---|
| rate stripe (4 KiB bursts, planes in turn), retries by the host / by the base die | 192.0 / 192.0 GB/s (the link brings 192) |
| rate runs (236 pages in a row that begin anywhere), host / base die | 192.0 / 192.0 GB/s |
| rate stripe alone / with 2,330 register reads and 48 ADMIN commands | 192.0 / 191.9 GB/s |
| rate single (64-byte reads), 64 open per port, as many as the link hands on | 7.7 GB/s (256 x 64 bytes in 2,114 ns are 7.75) |
| rate single, no limit in the host | 122.8 GB/s (`hbf_route` counts up to 1,022 per port) |
| latency 4 KiB from the array, host / base die retries: first beat; last beat | 114 to 147; 177 to 210 ns (both the same) |
| latency 4 KiB, page is in a buffer, host / base die: first; last beat | 23; 86 ns (both the same) |
| latency 64 bytes from the array, host / base die; page is in a buffer, host / base die | 114 ns; 23 ns (both the same) |
| refresh with KEEP of one page in every plane (512 KiB, 64 planes at a time, tPROG 75 us) beside 16 MiB of reads | reads take 230.2 in place of 89.5 us, 140.7 us lost; calculated 9.22 s per day if all is rewritten once a day |

- **Synthesis check** (`hbf_top_synth.json`): `hbf_channel` with its parts as black boxes, full size: 22,309 flip-flops with 4 stages, 1,597 with 0 stages (so it is laid out), no latch, every net has exactly one driver. **Lint** of the bench with the whole channel at 128 planes, 1,024 pages, 64 blocks: no warning. **RAMs** (`hbf_top_rams.json`): 53 memories of 26 kinds, 11,973 Kibit, all 1 read + 1 write port.
Begun and not finished (stopped at 22:26 and 22:50 to end the work; nothing of it is broken):
- **62 planted bugs** at the borders of the blocks (`tb/hbf_top/mutate.py`, `hbf_top_bugs.json`): 2 of 62 have run, 2 were caught: order to the block management not there a cycle before its valid (erase_under_reads, a_ad_op); time of TMR1 does not reach the reads (batch_wait). Before a bug runs, its tests have to pass with all bugs off; 5 of the 29 tests have so far (`admin_beside_reads`, `all_fail`, `bad_from_the_maker`, `batch_wait`, `erase_under_reads`). Step 1 goes on from there.
- Seven tests with 0 and with 8 registers on the way to the core dies: not run on the frozen files (step 2).
NOT proven:
- Whether the bench finds the other 60 planted bugs. Until `hbf_top_bugs.json` says 62 caught of 62, quote only how many have run. (On the files before the repairs of the morning four tests failed as they must: `refused_then_shutdown`, `reset_before_ready`, `read_codes`, `write_codes`.)
- Any seed but 1 on the frozen set; function with 128 planes (only the rates run at that size); all 64 blocks per plane in one simulation; a stop at full size within 500 ms (calculated by `boot`: 9.67 ms for the tables, 215 ms for a whole channel).
- Why some 4 KiB reads from the array take 33 ns longer than others (114 to 147; 64-byte reads always 114). It costs no rate. Two runs that print every single read were cut off (25 minutes for 0.33 ms of channel time on the full machine).
- Lint of `hbf_channel` alone with 0 stages at full size: stopped by a time limit without a result.
- Known and agreed for round two, never wrong data: a silent plane with a number above 7 takes its partner along on a new device (point 20; its cure passed in the whole channel at 21:12: 8 planes given up in place of 12; the text that ran is `point20_cure.diff`, the one in the note of `boot` is written differently and does the same in every state that can be reached, by reading); a plane that falls silent while the channel works never answers and a stop does not end until BUCR is written (18);
  a read behind more than 256 cycles of writes to its page is refused as a whole with 0xA (15); read path points 1, 4, 7, 8. Text only: `hbf_channel.sv` uses `ic_valid`, `ic_ready`, `ic_block` in line 356 and declares them in line 383.

## 3. Next steps in order
All from the root of the repository, one simulator is single-threaded: 65 MB with 16 planes, 150 MB with 128; a build needs below 700 MB. Processor minutes are estimates from the wall-clock time on the shared machine. Give `JOBS=<n>` for the build and `BUILD_ROOT=<folder>`.
1. Planted bugs: `KEEP=1 LOCK=build/l1,build/l2,build/l3,build/l4 JOBS=4 SIM_OPT=-O1 python tb/hbf_top/mutate.py` (as many runs at once as lock files; KEEP=1 leaves out what stands in `hbf_top_bugs.json` for the same files); about 60 to 90 processor minutes. Passed: `caught` = `planted` = 62.
   Bugs with a certain name: `ONLY=<regular expression>`. "sense started for a pair of which nobody answers" must be found by the assertion `a_side`. A bug that survives needs a new test in a file of its own, see traps.
2. Other lengths: `SEED=2 CASE='\.(mixture|unfinished|failures|stop_and_start|warm_resets|read_codes|write_codes)$' python tb/hbf_top/run.py top PL_LG=5 BLK_LG=4 LB_W=2 STAGES=0` and `SEED=3 ... top PL_LG=4 BLK_LG=3 LB_W=3 STAGES=8`; about 15 minutes each. Passed: "7 passed, 0 failed", a row each.
3. `CASE='\.silent$' python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=0 BOOT_LIMIT=60000` (2 minutes): its row takes the place of the one with `CASE=silent$`, which also ran a first, wrong form of `half_silent` that still stands in `test_hbf_top.py` and must fail there. **Done on 26 December** (1 of 1, 26 minutes on a busy machine).
4. The spread of the latency: print `c.addr`, port and times of every read in `latency` of `test_hbf_rate.py`, `CASE=latency python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4` (about 4 minutes, 0.6 ms of channel time).
5. More seeds, new on a bigger machine: `SEED=2-20 python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4` (30 to 60 processor minutes per seed); then `mixture`, `weights`, `unfinished`, `failures` with `PL_LG=7 BLK_LG=10 LB_W=2`.
6. After any change of a circuit of the channel: 33 tests, rates, bugs once more, because all rows hang on the digest. All runs of a row: `python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`; rates: `python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4` (about 15 minutes).

## 4. Traps
- The rows hang on the bytes of the circuits, `tb_hbf_top.sv`, `nand_full.sv`, `host.py`, `ref_top.py` and their own test file (field `sources`). Put new tests into a new file and a line into `SETS` of `run.py` (not part of the digest), else 33 rows are worthless.
- `CASE` is a regular expression that is searched in `file.test`: `silent$` also finds `half_silent`; write `'\.silent$'`. `silent` and `half_silent` need `BOOT_LIMIT=60000`, otherwise they are skipped and the run counts as failed.
- Every test needs a simulation of its own: what one test leaves behind (bad blocks, counters, tables) changes the next one.
- A planted bug counts as caught only if a test really failed: early runs "caught" bugs because a job had waited for a lock until its time was over. `mutate.py` now takes the lock before the clock starts.
- Hand out AXI IDs in turn. With random IDs reads wait for older ones with the same ID (19.5 GB/s for 64-byte reads in place of 122.8).
- For a rate wait until the tables have been saved (`tables_saved`): `hbf_boot` borrows planes twice after a start and then every 4.9 hours.
- Zone Remapping is refused (0x5) unless `WLS` = 10b was set when the channel was enabled.
- `nand_full` ends a simulation when a command that waits at its pins vanishes with a reset of the base die alone; the holder in `tb_hbf_top.sv` is there for that.
- slang takes `hbf_channel.sv` only with `--compat=vcs` (names used before their declaration).
- `synth.py` and `rams.py` read the files of `rtl/hbf` as they lie there; their results carry no digest, so run them again on the set you mean.
- The documents, the ontology and `rules/hbf.toml` quote `results/hbf_top_rates.json`, the rows of 07:03 on old files. The bench writes `results/hbf_top_rate.json` with the same row names. Take the new rows, best under one name.

FINAL 22:50 UTC
