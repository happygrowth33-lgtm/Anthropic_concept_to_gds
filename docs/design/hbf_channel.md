> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# One complete HBF channel: `hbf_channel` (owner **top**, folder rtl/hbf, tests tb/hbf_top)

Started 25 Dec 03:50 UTC, before the read-path engineer (owner of `hbf_rd_*`, `hbf_ecc_dec`, `tb/hbf`) has finished their last round of tests, because everything after this waits for you.
S = $S, M = this repository.

Read first, completely: `common.md`, `hbf_die.md` (plan; you are the owner "top"), `hbf_die_errata.md` (wins over the plan; read it again before you finish), `hbf_read.md`, `notes_ecc.md`, the notes of the other owners as they stand
(`notes_hbf_{blk,csr,boot,die}.md`, later `notes_hbf_wr.md`, `notes_hbf.md`), then `M/rtl/hbf/*.sv`, `M/tb/hbf`, and `hbf_base_die_ch.sv`, which instantiates you.

## Who does what
- **You**: `rtl/hbf/hbf_channel.sv` (top of one channel, all RAMs of the channel sit here), the changes that the read path needs (below), the tests of the assembled channel in `tb/hbf_top`, results `results/hbf_top_*.json`, notes `docs/notes/notes_hbf_top.md`,
  builds `$S/build/hbf_top`, scratch `$S/work_hbf_top`.
- Written at the same time by others, in `M/rtl/hbf`: `hbf_wr_core`, `hbf_scr` (wr), `hbf_blk`, `hbf_cmd` (blk), `hbf_csr`, `hbf_route`, `hbf_log` (csr), `hbf_boot`, `hbf_therm`, `tb/hbf_boot/nand_full.sv` (boot), the die level (die). Do not write those files. Their port lists are published;
  `python3 $S/dbg/ports.py` compares names and widths of all of them.
- Another engineer (owner **client**, `hbf_top.md`) starts when the read path is finished and puts the real NPU reader with full-size experts in front of your channel. You do not do that part.
- **Files of the read path** (`hbf_rd_*.sv`, `hbf_ecc_dec.sv`, `hbf_pkg.sv`, `tb/hbf`): their engineer is still running the last tests on them. Until the file `docs/design/READ_PATH_FREE` exists, make your changes in a copy (`$S/work_hbf_top/rtl/hbf`). When it exists (their report is then in
  `docs/design/report_hbf.json` and `notes_hbf.md`), carry your changes over into M, small and clean, and run their tests again (`tb/hbf/run.py`), extended where your changes add behaviour.

## Order of work
1. Publish `hbf_channel.sv` in M: complete ports (3.7 of the plan, names as `hbf_base_die_ch.sv` uses them), outputs tied off.
2. Wire everything. `hbf_channel` holds wiring, RAMs and, where a wire is long, register slices; no other logic, so that every block below it can be laid out as a macro of its own. Use stand-ins in `tb/hbf_top/` for what is not there yet and replace them as the real parts arrive.
3. Changes in the read path (errata T1, T2, 8, 9, K7, R10; notes of blk):
   a) `lk_blank`: answer 0x7 without a sense. b) EN = 0 / not ready: 0x2, decided inside the read core so that the order per ID holds. c) `inv_page` with `inv_block`: takes a page, or every page of a block, out of the read buffers, also a page that is on its way from the array into a buffer.
   d) descrambling behind the decoders with `hbf_scr` (pattern from page of the block, plane, beat); erased and lost beats stay zeros at the host. e) reads that meet a waiting write: collected parts from the write path (`fw_*`), 0xA for missing ones (5.4.3); agree on `fw_*` with the port list of `hbf_wr_core`.
   f) `ue_page` instead of the block only. g) 0x5 info 1 with valid data when `lk_over` is set. h) throttling inputs from `hbf_therm`.
   None of them may cost read rate: 192.0 GB/s for 4 KiB bursts at 2 us and 128 planes, before and after.
4. The assembled channel with the real parts only, core dies = `tb/hbf_boot/nand_full.sv`:
   - power-up to the first data; first start of a new device; orderly stop, power cut, start again (which data are there, which are not); warm reset in the middle of writes;
   - weights written on all four ports (64 single writes, 64-beat bursts, mixtures), read back at full rate, each byte checked against a model outside the design; answers and their extra information for every case of tables 12 and 13;
   - refresh with KEEP at full read rate; all spares of a plane used up; failing programs and erases; lost pages and retries; ADMIN and register traffic beside full-rate reads; heat: light, severe, shutdown;
   - at least 12 planted bugs at the block boundaries (swapped lanes, wrong page bit in the scrambler, invalidation missing or too early, table look-up one cycle off, event lost, ...).
   Small sizes (PL_LG 4 or 5, short blocks) for function, PL_LG 7 only for the rate.
5. Lint of the complete channel, synthesis check of `hbf_channel` without the big blocks if it holds any logic.
6. A table in your notes for the layout: every RAM of the channel (words x bits, ports, bit enables, how many, which block uses it) and every module that is meant to become a macro.

If a part of somebody else is wrong, prove it with a small test, tell the coordinator in your notes, and fix it only if its owner has finished (their notes file says so). Decide yourself where two parts do not fit: the specification first, then the plan, then the simpler wiring.
The owner of the project waits for this part: get a complete first version standing early, then harden it. Memory and processors are short: one build at a time, delete object folders that you no longer need.
