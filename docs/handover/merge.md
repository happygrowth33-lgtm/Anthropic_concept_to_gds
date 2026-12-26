# Merge: one common set of circuits and test benches

State of 25 December, 23:09 UTC. The set is a git repository of its own (`merge/repo`), state **a95cbcf**: 526 files under `rtl/` and `tb/`, sum 9a58376a
(first 8 digits of sha256 over all bytes, files in the order of `git ls-files rtl tb`). `md5sum -c --quiet merge/frozen/handover.md5` in the root of a copy
shows whether a copy is this state. In the published repository the set is its own `rtl/` and `tb/`, and the folder `merge/` of this note is `plan/merge/`.

**26 December, 02:33 UTC:** another agent put the attention tile for the layout into the set (commit a8b6a1c: `attn_tile`, `attn_group`, `attn_head` replaced, `attn_turn`, `attn_trunk`, `attn_spine` new). It is the version of the npu note, byte for byte. `merge/frozen/handover.md5` was made anew after that: 530 files under `rtl/` and `tb/`.

## What belongs to me

- `merge/repo`: the common set. Circuits had stood in up to four versions (shared folder, copies for the layout, folders of the block engineers). Now every file has one.
- `merge/table.toml`: for every file which version was taken, from whom, why. `merge/merge.py` writes the set from it; `merge/merge.py --check` names files that an owner has changed since.
- `merge/frozen/channel.md5`: the 59 files of a complete channel (list of `tb/hbf_top/run.py`), sum 809346c3, **frozen since 20:40**. Only wrong data or a dead channel changes one of them.
- `merge/frozen/die.candidate.md5`: the 49 files of the level of the die, the link and the adapter (md5 of today), **not frozen yet**, see below.
- `merge/round2/`: a patch of 8 files that changes text only (three assertions, a name, comments, order of two declarations), with proof.
- Tools: `report.py` (writes `report.md`), `layouts.py` (which layouts were made from the circuits of the set), `rows.py` (test results of all engineers that ran on
  the files of the set), `lost_tests.py`, `bugs.py` (every planted bug finds its place), `lintrun.py` (reads a bench with Verilator without building it), `runs_queue.py` + `run.sh` (queue).

## State

**Finished**
- Nothing is lost: 622 names of test functions in the set (counted per folder). Two older ones are not there as tests: `test_link_registers` (lives on as a helper) and `given_up_by_a_read` (its owner dropped it on 25 December, 16:16).
- Every bench is read by Verilator without a message: 18 of the compute die's side, 36 of the HBF side; of the level of the die `func`, `review`, `npu`, `rst`, `parts`, `real`, `link`, `stack`, and `tb/npu` on the state of now.
  Only the complete die with everything real (`tb/hbf_die/run.py whole NCH=2 ...`) has not been read to the end: stopped after 15 minutes. (Built and passed on 26 December, with 2 and with 16 channels: [chip_level](chip_level.md), section 1a.)
- Simulated on the files of the set, all passed (number of tests; my runs, `merge/results/runs.md`): read path with the software decoder 30; write path 46, and 46 with the
  registers of `hbf_dat` (`DAT=1`); `hbf_cmd` 8; registers with `hbf_mgt` and `hbf_therm` (`MGT=2`) 63; staging of the weights with the reader of the flash 2 + 4; `channel` 10; `fp4` 8; `slice` 7;
  engine `out` 3, `lists` 6; vector units 31 (`swiglu`, `norm`, `topk`, `router`, `fn`, `expert`); **with the repaired link**: compute die's end with the flash reader 6 (22:16), wire format of the link 14 (22:29),
  function of the link against the model of the other end 35 of 36 (22:45, see traps); attention `exp` 4, `norm` 1.
- Of the owners, on the same files: complete channel 33 of 33, two starts with silent core dies, four tests of rates and latencies; block management 28 of 28 with three seeds and more; heat sensor 8;
  adapter 45 + 6 (`func`, `rate`). By their notes (rows not read by me): link 36 of 36 with the open core and with `npu_host` as the other end, 12 of 12 bandwidth, planted bugs 50 of 50 in our end and 14 of 18 in the open core's end;
  `hbf_boot` silent planes; die bench: starts of the link in a row, none dead, 256 with the open core and 1,024 with `npu_host`; its check of the clock crossings.
  Rows that I have read: `hbf_boot` first start, service, warm start and power cuts 8 of 8; die bench `parts` 3, `review` 2, `rst` 9 with two seeds.
- Round-two patch: yosys with slang reads the units before and after to the same statements (`merge/round2/proof.json`: channel, block engine, registers, write loader, read port: all five the same).
  The patched files have been neither read with Verilator nor simulated.

**Repaired today at the end: a start that stayed dead.** `rtl/link/hbf_link_rx.sv` (37ed890f) and `rtl/link/npu_host_rx.sv` (d3bf79f7) counted empty flits as waiting messages; one start in about
120 never came up. Both are in the set with the bench that shows it (`tb/link`). Older results with the link in it are results of the old circuit: `tb/link_stack`, `tb/ucie/adapter link`,
`tb/hbf_die link, stack, whole`; only `tb/link` and `tb/npu` have run again.

**Why `stage.all` ended with 1 at 21:01**: 33 of 35 cases passed, the two with the real HBM controller (`tb/stage/run.sh -r +shape=0` and `+shape=2`) stopped at the assertion `a_pop` of
`rtl/weight_stage_ctl.sv`. It was the bench: its tile B took words without having work for them. The real tile (`rtl/mac_tile_fp4.sv`, `w_ready` needs `act`) does not do that, and the split circuit shows words a
little before the work. `tb/stage/tb_stage.sv` is corrected (`owed`); both cases passed at 21:20. The whole list of 35 has not been repeated on the corrected bench (`stage.all2` in the queue).

**Not frozen: level of the die, link, adapter.** It waits for 1,024 starts of the link with the open core as the other end (256 done; the 1,024 with `npu_host` are done). The run with 16 channels has passed on the repaired files after this note was written (23:26, `results/hbf_die_stack.json`). The starts with `npu_host` pass with the old line in `npu_host_rx.sv` as well: against our base die that line did no harm, only `tb/link` shows it. If they pass, `die.candidate.md5` becomes part 2 of the freeze.

**Not run on the common set** (I have read no result with these files): `tb/link_stack`, `tb/ucie/adapter link`; `tb/hbf_boot`: 22 older tests and `time` at full size (its owner's note);
`tb/hbf_die`: `func` (23 of 23, but before the last change of its bench), `real`, `link`, `stack NCH=16`, `stack NCH=2` and `npu` except the starts, `whole` (never built); `m4`, `m4` with 32-bit weights; engine `dispatch` and `engine`; attention `tile`; `tb/hbf/run.py client, latency, nand`; `tb/hbf_client`; `tb/hbf_ecc`;
`tb/hbf_wr/run.py places, rate`; `tb/hbf_blk/run.py reset, size, wear`; registers without `MGT` and with `MGT=1`, `tmr`; adapter `phy`, `plain`;
`tb/hbm`, `tb/ucie/phy`, `tb/hbf_die_parts` and `tb/run.py bandwidth` (not even in the queue). Planted bugs: only the link's list has run on
its final files (above), no other on the set (the write path found 55 of 55 on the shared folder's state); every list fits the set, each planted text is found exactly once.

114 stored results (of 60 files) that the documents use ran on older files: `merge/results/old_rows.md`, commands in `old_rows.txt`. Four of them decide confirmed requirements (`m4.*` in the queue).

## Next steps

`merge/queue_rest.txt` holds all of it (35 runs), one line per run: name | settings | command; what has ended stands at its bottom. All commands start in the root of the repository. Passed = exit code 0 and the line `FAIL=0` at the end of the log.
Times measured here with 40 to 50 processes on 4 cores; alone about a tenth. Memory: under 1.5 GB each, `engine` and `link` 1.5 to 2 GB while they compile.

1. The starts and the 16 channels of the die bench (its note, steps 1 and 4); `python tb/link/run.py func` (open core as the other end, 20 minutes and more to build; its owner had 36 of 36 on the same circuits).
2. `FUNC=1 MODEL=small LAYERS=3 EXPERTS=6 python tb/run.py m4 ROWS=4 HA_W=9 FIFO_LG=5`, the same with `MODEL=small32`.
3. `python tb/hbf_ecc/run.py func`, `python tb/hbf_wr/run.py places UN_LG=3 CM_LG=8 OID_W=4`, `python tb/hbf_csr/run.py regs,cmd,route,log,all PL_LG=4` (11 minutes), the same with `MGT=1`.
4. `python tb/hbf/run.py client BANK_LG=4`, `latency PL_LG=7`; `python tb/attn/run.py tile ROWS=4`; `HBF=read NPU=slice CASE=first python tb/hbf_client/run.py experts ROWS=2 BANK_LG=4`.
5. The rest of `queue_rest.txt` in its order; last `python tb/hbf_csr/mutate.py` (planted bugs, 90 minutes and more).
6. When the die bench reports its starts and the run with 16 channels: freeze part 2 (step above).
7. Round two: `git apply merge/round2/text_only.patch`, then read the benches again with `merge/lintrun.py` (`tb/hbf_csr regs PL_LG=4` with and without `MGT=2`, `tb/hbf_wr write`, `tb/hbf_blk blk`, `tb/hbf read`, `tb/hbf_top top`) and run them, then the points of the list for round two.
8. When a circuit changes: `merge.py --check`, `take` or `hand`, `write`; then `layouts.py` and `rows.py` show which layouts and results have become older.

## Traps

- Verilator 5.054: `disable iff` does not switch off an assertion that joins two properties with `and` if both halves fail at the first clock edge. False alarm; split it (round-two patch).
- `tb/hbf/run.py read` with SEED=2 stops at 1,000 ps in `hbf_rd_dir.sv` (`a_there`): random start values before the first edge, no fault. Another seed, or `hbf_rd_core.sv` of the round-two patch.
- The digests of the benches differ: some count bytes, some leave comments out; `run.py` itself is never counted. A changed comment in `tb/hbf`, `tb/hbf_wr`, `tb/hbf_blk`, `tb/hbf_top` makes all rows older.
- `tb/ucie/adapter/run.py link` puts `d2d_adapter.sv` in the place of `tb/link/d2d_model.sv`: whoever adds a port to the model has to add it there too.
- `lintrun.py` cannot only read that kind: it starts another process, which builds everything.
- `tb/link/run.py func HOST=core RX_W=168 WR_MO=0` runs all 36 cases for the reading test of `hbf_link_dev`. Use the core for `second_session`, which restarts the link through registers on both ends.
  The simplified host lacks those registers. With `HOST=model` the runner selects the other 35 cases explicitly because cocotb 2.1 runs a skipped case if selected by name. The runner rejects a direct request for `second_session` on the model.
- Never change a shell script while it runs; write a new file and move it over the old one. Never give a script the name of a module of Python (`queue.py`).
- Two rows with failures that are none: `hbf_top_tests.json`, `CASE=silent$` names an older form of `half_silent` (the right one is the row with `run.py start`); `known_*` in `tb/hbf_boot` stand under "failed" with "(known fault, round two)".

FINAL 23:09 UTC

FINAL 23:09 UTC
