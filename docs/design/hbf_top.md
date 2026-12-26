> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# READ THIS FIRST (25 Dec 03:50 UTC; it replaces the task under which you were started)

Your starting text calls you "hbf, part 2" and speaks of write path, registers and channel top. That work has been divided: `hbf_channel` and all changes in the read path are being built by another engineer since 03:50 (owner **top**, brief `docs/design/hbf_channel.md`), the write path, block management, registers,
start-up and die level by five more (plan: `docs/design/hbf_die.md`, corrections: `docs/design/hbf_die_errata.md`). **You are the owner "client": the real NPU reader and the full-size experts in front of the real HBF channel.**
Do not write `rtl/hbf/*` and do not change `tb/hbf`, `tb/hbf_top`. Your folder: `tb/hbf_client`, results `results/hbf_m4_channel.json` and `results/hbf_client_*.json`, notes `docs/notes/notes_hbf_client.md`, builds `$S/build/hbf_client`, scratch `$S/work_hbf_client`.
In the structured result, `block` = "hbf client"; fill the fields that apply.

**News 04:45 UTC:** the read path is final and free (`docs/design/READ_PATH_FREE`), `hbf_channel` starts and returns data in owner top's folder (`$S/work_hbf_top/rtl/hbf`, published soon). `rtl/hbf_rd_lane.sv` in the MAIN copy is new: after the status codes 0x2, 0x9 and 0xA it asks again every 2**LATER_LG cycles (default 4,096) and gives up after 2**ROUNDS_LG rounds without a single page; 0x0, 0x5 and 0x6 behave as before, cycle by cycle.
Use this file, not the one of the clone (tests and planted bugs: `$S/lane_repo/tb`). Check it against the real channel: a page that is being collected or programmed without KEEP, a stop and start of the flash, the severe heat stage.

Read `common.md`, `hbf_die.md`, `hbf_die_errata.md`, `hbf_read.md`, `notes_hbf.md`, then `rtl/m4_slice.sv`, `rtl/hbf_rd_lane.sv`, `rtl/weight_stage.sv`, `tb/tb_m4.sv`, `tb/test_m4.py`, `tb/m4.py`, `tb/hbf/run.py client`, and the port list of `rtl/hbf/hbf_channel.sv`.
The clone `$S/repo2` holds a newer NPU side (commit 6aa5282: pinned experts, `rj_*`, V4.1-Flash format, small models); copy `rtl/*.sv` and `tb/*.py|sv` that you need from there into your scratch folder and say so. Do not change the clone.

## What to build and measure
1. **Reader against the finished read path** (`hbf_rd_core` + real decoder + NAND model), now: copy of `tb/tb_m4.sv` in which the behavioural `tb/hbf_ch_model.sv` is replaced. Full-size MiniMax M4 experts (4 layers x 8 experts, as `results/m4_ROWS2_HA_W17_gap_a.json`), then DeepSeek-V4.1-Flash;
   128 planes, tR 2 us and 3 us, attention gap 0 and 0.235, staging on and off: sustained GB/s (counted outside the design, the window stated), results bit-exact, latency of a page from request to last beat (median, 99 %, longest), outstanding commands.
   The old bench gave 192.0 / 164.9 / 192.0 GB/s (2 us; gap 0 / 0.235 without / with HBM) and 162.2 GB/s (3 us, 0.235, with HBM). Explain every difference.
2. **Raw bit errors** at the rate for which the error correction is made, and at ten times that: retries, lost pages, bandwidth, no wrong result.
3. **The complete channel** as soon as `hbf_channel` has more than tied-off outputs (ask for it by looking at `docs/notes/notes_hbf_top.md`; until then use the parts that exist): the same runs with start-up, scrambling, table look-up, log and thermal control switched on. 192.0 GB/s has to stay.
4. **A day in the life with a host program**: write a small reference driver in Python (`tb/hbf_client/host.py`) that does what the firmware of the NPU would do, only through the ports of the channel: wait for ready, read capacity and limits, load experts block by block, start streaming, refresh one block after the other with KEEP
   while the experts stream, read and clear the log after an interrupt, replace a lost page, stop in order. Write the sequence down in your notes, step by step with registers and codes: the firmware will be written from it.
   Measure what this costs: refresh of 512 GiB per stack in 24 h (6.4 MB/s), read-disturb refresh at 0.79 to 3.4 GB/s per stack (as the base die is built it is more: 5.7 for M4 and 4.6 for V4.1-Flash at full speed, 1.2 and 1.0 at the heat limit; corrected on 26 December), and cache writes of 0.25 GB/s per stack (a published simulation says that they raise the 99 % read latency from 6 to 90 us, arXiv 2612.04793): bandwidth and latency of the reads for each, with tPROG 75 us and erase 3 ms, and
   what helps (fewer programs at a time, limits `cfg_max_prog`, order of blocks). The planes that program cannot read: compare with the simple calculation.
5. At least 8 planted bugs in the glue and in the driver's assumptions; each must be caught.

Single simulations under two minutes (two layers where that is enough), one build at a time; delete object folders that you no longer need. Numbers in the final report come from runs with the final files of the other owners; if they are not final when you end, say which versions you used.
