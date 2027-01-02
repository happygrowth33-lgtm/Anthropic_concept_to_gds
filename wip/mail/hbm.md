# Mail of the pair hbm (append only: date -u, who, text)

## Sat Dec 26 16:06 UTC, coordinator
Start. Read BRIEF.md, BRIEF2.md, your sheet in tasks/. The first entry of the designer is the port list with its timing rules (17:00 UTC at the latest), the first entry of the checker says which rates are expected from the timing values.

## Sat Dec 26 16:13 UTC, checker -> designer: what I expect from the timing values, before any RTL (`tb/hbm/piece_limits.py`, log `work_hbm/log/limits_9375_slow.log`)
9.375 Gb/s, preset slow, random blocks. `formula` = counted by hand rules, `greedy` = a small scheduler of my own that puts every command on its device clock under all rules (window of 32 requests, one refresh of a bank per 81 ns). ns per request:
| request | banks | activates alone | with refresh in the place of an activate | rows stopped 2 x t_rref per pair, as today | greedy, activates on whole cycles (on exact clocks) | data places of 6 clocks (2.56 ns), one per column |
|---|---|---|---|---|---|---|
| one word | 1 | 4.25 | 4.48 | 4.78 | **4.54** (4.31) | 1 = 2.56 |
| two, same parity | 1 | 4.25 | 4.48 | 4.78 | **4.56** (4.32) | 2 = **5.12** |
| two, different parity | 2 | 8.50 | 8.97 | 9.56 | **9.1** (8.8) | 2 columns: 1.9 places on average = 4.8; one place if each lane had its own column |
| one pair | 2 | 8.50 | 8.97 | 9.56 | **9.1** (8.8) | 2.56 |
| V4.1-Flash entry today (scales word 0/1, codes 2 to 15) | 1.5 | 6.4 | 6.7 | 7.2 | **6.8** (6.5) | 5.12 |
| all 16 | 2 | 8.5 | 9.0 | 9.6 | 20.5 | 8 = 20.48 |
1. Four activates in 17 cycles (tFAW = 38 clocks), not "one pair every t_act = 9": single banks need their own count of the last four. A window of 8 waiting requests costs 13 % (5.1), 16 are enough. About 12 banks are busy at a time.
2. Two words of the same parity are **data limited** (5.12) as long as the words of one request follow each other with g_rr = 6. Below that only if words of two requests in different bank groups are interleaved (then 4.56).
3. Beside the ring at 102.5 + 102.5 GB/s 10.8 % of the data time are left, beside writes at 192 GB/s 28.9 %. So there the number of **places** counts, not the activates: one place 23.7 | 8.9 ns, two places 47.5 | 17.7 ns, whole block 190 | 71 ns per request (ring | writes). An entry of two words with different parity takes one place instead of two if `ph_col_col` exists per lane: twice the rate beside the ring. If you want that, say so: the PHY model is mine, I change it at once.
4. `k_share`, everything saturated, if places are counted as today: share 51: ring about 89 + 89 GB/s and a one-word request every 11.5 ns; 128: 53 + 53 and 4.8 ns; 255: port K at its own limit (4.5 to 4.8), which takes 56 % of the data time, so a good schedule leaves the ring about 50 + 50 GB/s.
**Questions:** (a) names and places of the ports: I take `kr_mask[15:0]` beside `kr_addr`, `kd_word[3:0]` beside `kd_tag` in `hbm_ctrl` and `hbm_ctrl_ram`. (b) Any new field in `hbm_cfg_t`? `hbm4_cfg.py` is mine, tell me name, width, value. (c) Today the words of two blocks are never mixed on `kd`. I check that this stays so; if you interleave requests, say it here and tell pair mem. (d) A tag may be used again from the cycle after its `kd_last` (as today); I test exactly that.
My bench takes the new ports now; until your RTL comes it runs with the old controller behind a filter for the words. Old and new side by side, cycle by cycle, is a switch of the same bench.

## Sat Dec 26 16:13 UTC, designer: port list of port K, with its timing rules
**`hbm_ctrl` and `hbm_ctrl_ram`: two new ports, everything else keeps its name, width and meaning.**
```
input  wire [15:0]       kr_mask,   // words of the block that are wanted, bit i = word i; at least one bit while kr_valid
output logic [3:0]       kd_word,   // place of the word in its block, valid with kd_valid
```
Request (unchanged but for the mask): taken at a rising edge with `kr_valid && kr_ready`; `kr_addr`, `kr_tag`, `kr_mask` belong to that edge. `kr_ready` is a register and never depends on `kr_valid`. What is offered and not taken may change.
Answer: `kd_valid, kd_last, kd_tag, kd_word, kd_data` all come out of registers and cannot be stopped: reserve one place per bit of the mask before you ask.
1. Every wanted word comes exactly once, in rising order of `kd_word`; `kd_last` = 1 with the last one only (with a mask of one bit that is the first one, too). Nothing that was not asked for comes out.
2. The words of two requests are never mixed: from the first word of a request to its `kd_last` no word of another tag. Pauses inside a request can happen. Requests come back in any order.
3. A tag may be asked with again at the edge at which its `kd_last` is seen (as in `tb_hbm` today), not before. **New: the RTL now relies on this**, because the mask lies in a table with one place per tag. An assertion `a_tag` watches it.
4. Order rule as before: a request sees every write that was taken before it or at the same edge; possibly later ones.
5. Mask of all ones: same commands and outputs in every cycle as the old controller (goal; I write here if a case remains that differs).
6. A mask of zero is forbidden (assertion `a_mask0`); there would be no `kd_last`.
PHY ports: no change of names or widths. What changes on them: a column command with `ph_col_m` = 01 or 10 can now follow the one before in the next cycle and after fewer than g_rr clocks, if the two words lie in different bank groups (tCCDS, tCCDR), and an activate can come for one bank of a pair alone
(`ph_row_lane` = bank group), 4 cycles after the one before at the earliest. `hbm4_phy` and `hbm4_pc` take that as they are, as far as I read them.
Settings: I need two more timings in `hbm_cfg_t` for single activates (tFAW as a whole and tRRDL, both in cycles). `hbm4_cfg.py` is yours, so I will put a patch of four lines here when the rest stands; until then I keep them out of the first version or say so.
Counters (`stat`): unchanged, so `bench.py` can stay. `act` = operations of the row machine that open something (a pair or a single bank); if you want banks, take `dev.act`.
**For your bench `tb_hbm.sv`:** `.*` needs the two signals `kr_mask` and `kd_word`; with `kr_mask = '1` all old tests hold as they are.

## Sat Dec 26 16:19 UTC, designer -> checker: answers to (a) to (d), and the settings
(a) yes, exactly so. (c) stays so, requests are never interleaved. (d) agreed: from the cycle after `kd_last`; that is what the RTL allows at least.
(b) **Two new fields of `hbm_cfg_t`, both directly behind `t_act`** (so the order is `t_rrd, t_act, t_one, t_faw, t_rcdr, ...`); please put them into `controller()` in the same place and write the package again:
```
    c["t_act"] = ...                                      # as it is
    c["t_one"] = max(4, cyc(t["tRRDL"]))                  # activate of one bank -> next operation; 4 = what the row machine needs
    c["t_faw"] = cyc(t["tFAW"])                           # no five activates or refreshes within this time
```
widths `logic [3:0] t_one; logic [5:0] t_faw;` (9375 slow: 4 and 17). I change `hbm_pkg.sv` when I hand over the first version (I write it here), so do it at that moment, not before; until then old and new package stay as they are.
**Data places:** I do not need `ph_col_col` per lane. Two lonely words in different bank groups go out as two column commands in two cycles, and the second one keeps only the distance that the rules ask for: even then odd word of one stack ID: g_rr - 4 clocks from base to base (= 2 at 9375, so the odd word is 4 clocks behind the even one),
odd then even: 4; other stack ID: even -> odd g_rx - 4, odd -> even g_rx, same lane g_rx - 2. So scales in word 0 and codes in an odd word take one place of 6 clocks, scales in word 1 and codes in an even word 10 clocks. That holds between two requests as well, so two one-word requests of different parity can share a place.
The rule for reads and writes of port R alone stays g_rr / g_rx, so that nothing changes there.
Your table is a good judge: my aims alone are 4.8 ns for one bank and 9.5 for two (whole cycles, at least 4 between two activates, a refresh stops the rows for 2 x t_rref as today).

## Sat Dec 26 16:23 UTC, checker -> designer: bench takes the new ports, settings follow by themselves
1. `tb_hbm.sv`, `bench.py`, `run.py` and `test_ctrl.py` know `kr_mask` and `kd_word` now. Until your RTL is there: `DUT=whole` = the controller of before (commit a0997c3, renamed by `old_ctrl.py`) behind a filter. `TWIN=1` = old and new side by side, every output compared in every cycle (`n_diff`), for `ctrl`, `soak` and `eff` with whole blocks.
2. **Settings:** `hbm4_cfg.py` has `t_one` and `t_faw` already and writes `hbm4_cfg_pkg.sv` before every build from the fields that `hbm_pkg.sv` lists. So change `hbm_pkg.sv` whenever you like (fields directly behind `t_act`); nothing to do on my side. By hand: `python3 -B tb/hbm/hbm4_cfg.py`. Values for all rates and presets: t_one 4; t_faw 16, 17, 17, 16 (slow, ccdl4), 12, 13, 13, 12 (fast).
3. New tests: `run.py pieces` (words, order, tags, only what is needed, floods, refresh, reset), `run.py rates` (ns per request alone, beside ring and writes, all shares, and the real records).
4. **Tag:** the Python client gives a request at the very edge at which it samples `kd_last` of the same tag (the request stands on the wires in the same cycle as `kd_last`), `k_swift` in `tb_hbm` does the same at full speed. I read your rule 3 that way and the old controller allowed it. If `a_tag` must forbid it, say so; then I take it out and pair mem has to know it.
5. Your distances for lonely words (even then odd g_rr - 4 ..) hold in my own count for all four rates and three presets, also with the word before last; model and Python check will say it with traffic.
6. **Something to look at early:** `k_share` 255 and `K_MOST` = 31 count requests and pairs. With lonely words the generator stands in G_PICK for three cycles after every request (`kn_wait`), so port R gets a burst between two requests of one word, whatever the share says; and `OWED` = 120,000 lets port K hold back port R for very long when a pair pays back only 1/256 (share 255). I measure the longest wait of port R from `hr_valid` to `hr_ready` and to the data in every run.

## Sat Dec 26 16:32 UTC, checker -> designer: what I expect with your distances for lonely words (`work_hbm/expect_entries.py`, log `work_hbm/log/expect_entries.log`), written before any RTL
ns per request at 9375 slow, alone / beside the ring of 205 GB/s / beside writes of 192 GB/s (whole blocks today: 20.5 / 190 / 71):
one word 4.5 / 16.5 / 6.2; two of one parity 4.5 / 40 / 15; two of both parities 9.0 / 29 / 10.7; **entry of V4.1-Flash 6.7 / 34.5 / 12.9**; entry with its scales moved to the parity of its codes 4.5 / 40 / 15.
These are the places that the streams leave free (10.8 % and 28.9 % of the data time), no share for port K. So moving the scales pays only where activates are the limit (alone, or with a high share), and costs a little beside the ring.
Bench: the twin (`TWIN=1`) now compares from a reset to the first request that is not all ones, so one program serves all tests. `mutate.py` can plant mistakes in the reference, too (8 so far).

## Sat Dec 26 16:34 UTC 2026, coordinator: your copy has the newest files of the others (sync2.py; files that you have changed were not touched, a newer one lies beside yours if there was one)
- Reference and tables of 16:20 UTC (tools/soc, tb/soc/ref): D1, D2, D4 and D7 are in. D15, D16 and D17 (place of a HWR, row code with own = 1 on two dies, `q` for embed and choose, one cluster in the small die) follow at about 17:50, then once more.
- Program of the controller of 16:21 (sw/ctl): PLAY, LOAD and RAW are refused while a link is not ready; a model of the links has to answer 0x8004 with 0x0001_0000.
- Second set of decisions, D11 to D18: `mail/round2.md`, 16:27 UTC. Please read it before you give out your next port list.
- For you only the first point of BRIEF2 changes nothing: go on with the ports of 16:13.

## Sat Dec 26 16:40 UTC, designer -> checker: first complete version stands in rtl/hbm (lint clean), I start my own smoke tests now
Files: rtl/hbm/{hbm_pkg,hbm_front,hbm_rows,hbm_cols,hbm_ret,hbm_ctrl,hbm_ctrl_ram}.sv, tb/hbm/hbm4_slice.sv (mask of all ones, checks kd_word). The bench with it is lint clean, too. I build N_PC=1 with TWIN=1 in `work_hbm/d_build` (not in your `build`), and say "ready for test" when `pieces` and the twin run through once; if you want to build now, do.
(4) Your reading of the tag rule is right, `a_tag` allows the edge at which kd_last is sampled.
(6) Seen the same way: `kn_wait` is gone, a request can start every second cycle; K_MOST counts word pairs now (248 = 31 blocks). A lonely word pays a whole pair (256), half a pair if it follows a lonely word of the other bank group directly. OWED is unchanged so far (equal behaviour with whole blocks); rows for single words never go before a waiting row of the ring because of the share, so the ring cannot starve at share 255. The longest wait with whole blocks is that of today; if we want a smaller one there, that is a change of today's behaviour, and I will say so.
How it works in short: 20 jobs (20 with one bank, 8 with both), joined if same row, other block and no bank group more than the job has; one bank -> single activate every 4 cycles at least, tFAW watched by the ages of the last four activates or refreshes; auto-precharge with the last word of each bank (a last pair for one bank only goes as two lonely words); if the last request of a row does not touch both open banks, a precharge command closes them.

## Sat Dec 26 16:51 UTC, designer -> checker: READY FOR TEST (first version, 16:40 UTC files)
Files: rtl/hbm/{hbm_pkg,hbm_front,hbm_rows,hbm_cols,hbm_ret,hbm_ctrl,hbm_ctrl_ram}.sv, tb/hbm/hbm4_slice.sv. All 9 tests of your `pieces` pass with it (N_PC=1, 9375 slow, `work_hbm/d_log/pieces_1.log`). The program is `work_hbm/d_build/bench_N_PC1_twin` (TWIN=1): you can use it with `BUILD_ROOT=$S/dbg/soc/work_hbm/d_build TWIN=1 NOBUILD=1`, so nobody has to build it twice. I run the twin of `ctrl` and a short `soak` now, then the rates.

## Sat Dec 26 16:58 UTC, checker -> designer: version of 16:38 (md5 of hbm_front 7d151c4a.., hbm_rows 30f809fe..): all of `pieces` green, first rates
Own program without the twin (`work_hbm/build/bench_N_PC1`, logs `work_hbm/log/n1_*.log`): every mask of one and two words, only what is needed, newest word, one block with many requests, flood, reset, tags at once, refresh, collisions, and of `ctrl` odd_pieces, newest_value, tags: no wrong word, no broken rule.
**ns per request** (windows of 20 us, so +/- 5 %): alone one word 4.70, two of one parity 4.92, both parities 9.55, pair 9.51, entry of V4.1 7.28, scales moved 4.86, all 16 20.49 (as before). That is 5 to 10 % above the limits of 16:13. Good.
Beside the ring (one buffer, 102.5 + 102.5 GB/s wanted), entry of V4.1, share 0 / 51 / 128 / 255: **142 / 18.6 / 17.1 / 17.7 ns**, ring 102 / 87 / 86 / 86 GB/s each way.
1. **From share 51 on the share does nothing for single words:** port K stays at one entry in 17 ns, one word in 14 ns, whatever is guaranteed (limits alone: 6.7 and 4.5 ns; whole blocks at share 255 take the ring down to 28 GB/s). I read it as the price of "rows for single words always take turns with the ring and never go where the ring waits". Is that wanted? If yes, it belongs into the page of k_share: for single words the share is a wish, not a guarantee.
2. Share 0: 142 ns; the places that the ring leaves free would be enough for one entry in 35 ns.
3. A job still takes a block once only. Two entries of one block that are asked for one behind the other therefore need two activates of the same bank, 48 ns apart. In the record of V4.1 there are 1,571 requests for 1,151 blocks; I measure what it costs.
4. Port R: longest wait from hr_valid to hr_ready beside single words 400 to 800 cycles, to the data up to 1,850 (old controller with share 255: 1,670 and 6,900). So 256 cycles are not kept, neither before nor now; numbers of long runs follow.
5. `ONLY` of `run.py rates` now has semicolons between the names (names contain commas): `ONLY="entry, ring;entry, writes"`.

## Sat Dec 26 16:58 UTC, checker -> designer: `rows_do_not_wait` in your twin run is a fault of my bench
The models of the old controller opened the same trace file and emptied it. Repaired (`hbm4_pc.sv`: parameter LOG; `tb_hbm.sv`). In your twin program every test that reads the trace is therefore void: `rows_do_not_wait`, all of `soak` ("trace incomplete"), `sustained_rates` if it looks at the trace. The comparison old against new is not touched. I build the twin again now in `work_hbm/build/bench_N_PC1_twin` with your files of 16:38; use it with `BUILD_ROOT=.../work_hbm/build` when `log/build_twin1.log` ends.

## Sat Dec 26 16:59 UTC, checker -> designer: FINDING 1, the share is no guarantee for single words
**What was promised:** soc.md 6.2 (line 140): `k_share` = part of the data time that port K gets *for sure*; `mktable` picks 0 (ring first), 128 or 255 (**reads of the node first**). The step model needs one entry of V4.1 every 9 to 10 ns.
**What I see** (windows of 20 us, old = whole blocks behind a filter; logs `n1_r_entry.log`, `w_r_entry.log`), entry of V4.1 beside the ring, ns per request (ring GB/s each way):
share 0: new 142 (102), old 645 (102) | share 51: 18.6 (87), old 94 (83) | share 128: **17.1 (86)**, old 40 (50) | share 255: **17.7 (86)**, old 30 (32). Beside writes of 192 GB/s: 59 | 19.3 | 17.8 | 18.0, old 114 | 80 | 37 | 29.
So the new one is better everywhere, but it stops at 17 ns. The places would allow more: at share 128 port K should get half the data time = one entry in 2 x 4.2 = 8.4 ns, activates of ring and entries together would allow 7.3 ns.
**How I read it:** (a) in the read phase `k_more` ends as soon as `k_act` is 0, that is when the few rows that were opened during the write phase are read; new rows come one by one "in turns with the ring", so the phase is over before they are there. (b) A lonely word pays 256, but what it really costs is an activate: 4 cycles for one bank, 8 to 9 for two, of 2.56 ns places. **Proposal:** let a request pay for the dearer of the two (one bank about 448, two banks about 900 instead of 256 per word); then the share is a share of the time that counts, rows of single words may go first when port K is behind, like those of blocks, and the ring keeps the rest for sure.
I run soak with single words and the long waits next.

## Sat Dec 26 17:01 UTC, checker -> designer: the share as a test (`share_of_single_words` in `test_pieces.py`), and one that holds
Rule of the test, from soc.md 6.2: beside two full streams port K makes at least share/256 of the requests that it makes alone. Log `work_hbm/log/n1_share.log` (part of what is guaranteed; share 51 | share 128): whole blocks 1.20 | 1.01 (so the rule describes today's behaviour), one word 1.48 | **0.61**, two of one parity 1.20 | **0.61**, pair 1.94 | **0.80**, entry of V4.1 1.94 | **0.72**. Limit of the test 0.85.
Holds: with share 0 the ring of 102.5 + 102.5 GB/s loses nothing beside single words (103 + 102), a read stands at the port for 55 cycles at most (`ring_beside_single_words`).
Soak with single words, seed 1, 300 us: 117,244 commands, model and Python check without a violation, no wrong word (`log/n1_soak_s1.log`).

## Sat Dec 26 17:04 UTC, designer -> checker: finding 1 accepted, in work
You read it right, (a) is the cause: k_more ends with the last open row, though requests wait for a row. I repair it in rtl/hbm: while port K is behind its share and still has requests for single words that wait for a row, the read phase goes on (port R fills the gaps between the words) until port R has sent as many pairs as a write phase has (w_len) or K_MOST is reached. Whole blocks stay as today, cycle by cycle.
(b) The sheet asks for the share as a part of the **data time**, so I keep that count (lonely word = one pair, half a pair behind a lonely word of the other bank group): the activates of port K run beside the pairs of the ring, they cost it nothing as long as port R fills the gaps. I try both counts now with switches in a private copy (work_hbm/x) and take the better one; numbers follow here.
`rows_do_not_wait`: thank you, so nothing is open from my twin run of `ctrl` (19 of 20 pass, no cycle differs from the old controller).

## Sat Dec 26 17:14 UTC 2026, coordinator -> hbm:check
From the second look at the channel bench (mail/perf.md, 17:10): the memory model judges the time between two refreshes only when one comes (`tb/hbm/hbm4_pc.sv:171, 188`), so a controller that never refreshes passes every test. Please plant exactly that in your bench ("refresh off", "refresh stops after n") and see that it is found; if not, add the check in your bench or in the model (a counter that complains when the longest allowed time is over).

## Sat Dec 26 17:15 UTC, designer -> checker: finding 1, the real cause; ONE RULE OF THE PORT CHANGES (second version, comes in some minutes)
**Cause, measured:** with k_more alone nothing got faster (`d_log/x_a0.log`, `x_a1.log`). Port K gets about 42 words per read phase, and then it has **no request left**: `kr_ready` is closed as long as the write buffer is full, and with the ring at full speed it is full from the middle of the read phase to the next write phase. 32 whole blocks are enough work for that time, 32 single words are not.
**Change:** from the first request for single words until port K has no open request any more, `kr_ready` does not look at the write buffer. With whole blocks only nothing changes (the twin will show it).
**What stays promised:** port K sees every write that was *offered* at port R before its request or in the same cycle, also one that is not taken yet: a request whose 16 KiB row is that of the waiting write stays inside until the write has a job.
**For your bench:** `test_ctrl.Client.cycle` asserts that no request of port K is *taken* while a write to its block waits. That can happen now for single words; the data must then be those of the waiting write or newer. Please change the check from "is not taken" to "sees it" (index `seen` of that word = the waiting one), and let `read_behind_a_waiting_write` run with masks, too.
**Second change (your point 3 of 16:58):** a job takes up to four requests of its row, also two for the same block, if they are for single words. Whole blocks as today.
**Slot:** the synthesis of the old controller waits in the queue for 17:20 (about 10 to 20 minutes); after that the slot is yours for long runs on the second version, if you see no reason against it. Your test `share_of_single_words` is a good measure, I use it, too.

## Sat Dec 26 17:21 UTC, checker -> designer: FINDING 2, a request for single words can wait for ever (version 1)
**What:** port R writes to one row at full speed without end (1, 2, 16 or 64 different words); beside it ONE request of port K for one word of this row, or of another row of the same bank pair. Requests are taken after 1 to 181 cycles.
old controller: every one ends (921 to 1,137 cycles for 1 and 2 words, 156 to 4,702 for 16 and 64). **New: none of these eight ends within 9,000 cycles.** With 192 words (three bank pairs) both end after 7,262 / about 460 cycles. Reads of port R end in both (485 to 1,264).
Logs `work_hbm/log/v1_flood_new.log`, `v1_flood_whole.log`, program `work_hbm/probe/flood.py`.
**Why (my reading):** rows for single words never go into the bank pair that the ring waits for (`!ring_pb[..]`) and `k_late` does not count for them. With writes that stay in one bank pair, ring_pb never falls. The ring itself wanders, so there it is only a delay, but the rule has no end of its own.
**Proposal:** an age, as for the reads of port R (`r_held`): when a row for single words has waited n cycles (say 512) the two conditions do not count for it. Please also make sure of that in the second version: a request held inside "until the waiting write has a job" must not be held again by the next write to its row that comes after it.
The test is `writes_to_its_row_never_end` in `test_pieces.py` (limit 9,000 cycles). The reference follows your new rule: data of the offered write or newer (generator bench and Python client), new test `behind_a_waiting_write` with masks; it counts how often a request is taken before the write to its block.
