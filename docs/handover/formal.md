# Hand-over: formal proofs (key `formal`), 25 December 2026, 22:48 UTC

## 1. What I own

The folder `formal/`: a small flow with open-source tools (Yosys 0.68 with the slang front end, yosys-smtbmc, yosys-abc, Yices 2.6.5) that proves
properties of single modules for every order of events. `run.py` (runner), `proofs.py` (list of proofs, sizes, planted faults, claims), `goals.py`
(induction, one assertion after the other), `props/*.sv` (checkers, attached with `bind`; the RTL is not touched), `props/ref/` (the sender of the
adapter before its last change), `README.md` (how it works, tools, traps, what is not proven), `formal.json` (results with hashes; `properties` = what
holds in plain words with "sizes proven" and "sizes used").

RTL that the results belong to (md5, 8 digits). The last column is the common set (state 21:10):

| File | Proven | Common set |
|---|---|---|
| hbf_fifo, hbf_rr, hbf_pins, hbf_link_slice | 5c348da5, 8a10a616, fd29a8bc, 626643c7 | the same |
| hbf_route, hbf_route_join, hbf_route_ord | 543a2f07, 9312f1b0, ad0a38de | **hbf_route differs: 234ecfae** (rebuilt for the layout in two halves with more registers): `route` has to be repeated, the checker adapted first |
| hbf_rst | 174cc16e | the same |
| hbf_wr_dir, hbf_blk_eng, hbf_blk_look | 99b59a0b, 01037ce5, 5a4d4271 | the same |
| weight_stage | e2e98829 | **differs: 7a07e472** (rebuilt for the split layout): `stage` has to be repeated, the checker adapted first |
| ucie_adapter_tx, _rx, _pkg | d1773439, b434a51c, d1f06573 | the same |

## 2. State

"Full" = for all times (induction or pdr) at the size named. Every full proof also has cover runs that show that the interesting case can be reached.

| Proof (`run.py NAME`) | Property | Result, size proven | Size in the design | Old file (7d29c18) |
|---|---|---|---|---|
| fifo | order, no loss, no overflow, no lost cycle | full, 2 to 128 places | 2 to 64 | - |
| rr | the first request behind the last one served; nobody waits longer than a round | full, 4 to 256 inputs | 4 to 128 | - |
| slice | order, no loss, a word per cycle | full, any width | any | - |
| pins | commands in order, the rest exactly STAGES cycles later, no command overtakes data | full, 1, 2, 4 stages | 4 | - |
| adapter | 3.1 acknowledge window (0 never sent, 255 -> 1); 3.7 one repeat per time-out; order and payload of repeats; `pl_trdy` only when the header stage is free | full, 4 and 64 places, time-out 6 and 375 | 64, 375 | 3.1 fails at cycle 260; 3.7: seen to fail at cycle 12 in an earlier run, but **no result is stored**, repeat `adapter --old 7d29c18 --only 3.7` |
| adapter, size "wrap" | the same from the reset over 255 -> 1 without induction | cycle 264; the cover run ended by time-out, to be repeated | - | - |
| adapter_eq | sender before and after its last change: every pin equal, data where valid | cycle 3 so far; induction stopped at 600 s with 41 of 95 goals shown, none failed; now in four parts | real size | - |
| route | 1.12: every answer belongs to a command taken since the last flush, also after a flush of one cycle | full, IDs of 1 bit, 3 open | 14 bits, 1,023 open | fails at cycle 8 |
| rst | 2.8: no second reset for one request; every request served in limited time | full, 1 channel, short times | 16 channels | fails at cycle 39 |
| stage | 4.1: no read of a word of HBM before its write; the ring never overflows | full, groups of 2, 3, 9, 18 words, rings of 8 and 32 words | 504 and 360 words, 2**20 words | fails at cycle 26 |
| wr_dir | 1.5: pages of a block that is given up have left the read buffers before the answer | full, 2 planes, 2 blocks, 2 places | 128, 64, 64 | fails at cycle 27 |
| lost | 1.10: every lost page goes to the engine once, in order | full, small and REAL size | 128 planes, 64 blocks | fails at cycle 3 |
| blk (14 kinds of steps) | tables right after every step, a block retired once, nothing in use is erased | full, 4 planes, 4 + 1 blocks, 2 pages | 128 planes, 64 + 4 blocks | - |
| erase | Secure Erase as a whole job over all its steps: no erase without a running job, end only after the last erase | full, 4 planes, 4 + 1 blocks | as above | commit a0997c3 fails at cycle 11 |
| **start** | the start of the link: both ends ENABLED within 20 cycles after both FDIs are Active and both starts are asked for, for every order, with empty and cancelled flits | **bounded: cycle 32 after the reset** (so starts asked for by about cycle 11), ways of 1 or 2 cycles, first start only; at least 15 cycles are needed in the worst case | longer ways | commit 6407012: **waits for ever** |
| start, lemma | nothing that comes before the first request counts as pending, so nothing holds up the own ActivateReq | full, same sizes | - | - |

Fault that the proofs found and that is repaired: two repeats when a Nak comes in the last cycle before the time-out (ucie_adapter_tx, property a_single).

**NOT proven:** the real sizes of route, rst, stage, wr_dir and blk (only small ones); anything about data paths (CRC, ECC, contents of flits); real
delays or clock crossings; liveness, except where a limit in cycles is named. weight_stage at the real size (rings of 2**20 words, groups of 504 and 360)
is OPEN: two helping inequalities, `h_need` and `h_keep` in `props/weight_stage.sv`, get no answer in 10 minutes each (Yices, Bitwuzla); the third, `h_base`, has one.
Marked "out of date" in `run.py all --table`: fifo LG 2, 4, 5, rr 4, 8, 16 and late, slice, pins, all old files, erase. There only the set-up of the
proof changed (depth or a comment), not RTL; they are in the queue.

## 3. Next steps, in this order

Set once: `export FORMAL_RTL=<repository> FORMAL_GIT=<repository>` (several folders with `:`). Memory below 0.2 GB everywhere, so many can run side by side;
`run.py` itself runs one solver at a time (lock files in `formal/work`), so use one copy of the folder per process. Processor time is small: waiting for a processor was the cost here (1 s of processor time took 30 to 45 s).

1. **Start of the link** (`python run.py start`, 5 minutes here, 13 s of processor time; old lines: `python run.py start --old 6407012`). Model: `props/link_start.sv`. Done: old lines fail, new lines
   (hbf_link_rx 37ed890f, npu_host_rx d3bf79f7) hold, both as in the table. The old trace: base die in ACTIVATE, `fv` = 1 in every cycle (empty flits), so `pending` = 1 and its own ActivateReq never leaves; the
   NPU in ACTIVATE waits for it; cycles 20 and 21 are equal in every signal but the counter of the measurement. `--table` calls the new result "out of date" only because the checker
   got one more `ifdef` (EVERY, used by the old lines alone) after the run: repeat it.
   Also asked on the new lines, by hand, not in `formal.json`: `a_once`, `a_valid`, `a_wait`, `a_act`, `a_cred` (one ActivateReq per session, no message refused, no time-out near): no violation in the
   first 17 cycles, then the time limit; so the second start edge feared below did not show up that far.
   **Open:** (a) longer ways (D and N 3 and more, K = about 2(D+T)+14) and any delay (`D=0`, K counts rounds): `pdr` was undecided after 595 s; (b) without the define `ONCE`: deactivation with data right before it,
   second start (`a_left`, `a_data`, `a_act`, `a_cred`, covers `c_second`, `c_next`, `c_tail`): NEVER RUN; (c) the old line at one end only, as a planted fault.
   Look first at `a_once` (one ActivateReq per session): `pending` that toggles while an ActivateAck waits at the head of the queue could make a second start edge.
2. `python run.py route stage --stale` on the common set. Both files were rebuilt since the proof (see above), and `props/hbf_route.sv` and `props/weight_stage.sv` name internal signals
   and the exact delay from `flush`: expect that the build stops at a missing name; adapt the helping assertions (`h_*`), not the properties (`a_*`). About 20 s of processor time each.
3. `python run.py adapter_eq --stale` (about 2 minutes of processor time), then `python run.py adapter --only wrap --stale`.
4. `python run.py all --stale`, `python run.py all --old 7d29c18 --stale` (every one has to FAIL), `python run.py all --mutants --stale` (every one has to be "found"; never run completely yet).
5. `python run.py blk --only "from reset"`: bounded, 16 cycles; never run.
6. `python run.py all --table --old 7d29c18`: passed when nothing says "out of date"; then renew the table in `README.md` from it.

## 4. Traps

- A bound that fails is not yet a dead lock: with a limit of 20 cycles the old lines of the link "failed" by a start that was only slow. Look at the trace, and ask whether the state repeats.
- An assertion or assumption inside a procedural `for` loop: only one of its rounds stays in the model, without a word. Use a generate loop. This made my first run of `start` wrong.
- `rst`, `stage`, `wr_dir`, `blk`: planted faults (`--mutants`) and `blk --only "from reset"` were prepared and never run to the end, so nothing is known about how many the checkers find.
- A single labelled statement in an `always` block can lose its name in the model; `run.py` then prints "not in the model". A second statement in the block keeps it.
- Wide vectors: compare 2,048 bits in 16 parts, one question per part. Registers without a reset may be compared only while they are in use.
- Products of two variables in an invariant stop every solver: use a table over the few values.
- `abc` covers: `chtype` of a cover to an assert asks the wrong question; the condition has to be inverted (done in `run.py`, engine `acover`).
- Making parameters smaller must keep the relations between them (weight_stage needs 2**HA_W >= 2**FIFO_LG + words of a group; the RTL does not check it).
- yosys needs only seconds of processor time for a model but took up to 11 minutes here: the limits in `run.py` are wall-clock times (`LIMIT`).

FINAL 22:59 UTC

## 5. Added on 26 December 2026

Eight proofs of the second look at the outside review, `rev2_*` in `proofs.py`: sideband messages (`rev2_sb`, `rev2_sbrx`), link state machine (`rev2_lsm`, `rev2_old`), multiplexer of the
sideband (`rev2_mux`, `rev2_muxrx`, `rev2_wait`), FDI of the base die (`rev2_fdi`). Sizes, planted faults and runs on 7d29c18 are stored; `rev2_wait` takes some minutes, the others seconds.
The answers that rest on them are in `reviews/later_findings/answers/link.json`. Sizes that have to fail: "cut open", "property of the reviewer", CALM=3 and CALM=6 of `rev2_wait`.
Nothing else in this folder was run again, so the results marked "out of date" are the same as before.
