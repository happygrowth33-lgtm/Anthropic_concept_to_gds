# Formal proofs

A small flow with open-source tools. It proves properties of single modules for every order of events, where a simulation shows only
the orders that the test happens to produce. The first targets are the faults that a review had found by reading, because the stimulus
has to line up within one or two cycles: each of them has a property that fails on the old file and holds on the repaired one.
(For finding 3.7 the result of the old file is not stored: `python run.py adapter --old 7d29c18 --only 3.7` has to be repeated.)

| File | |
|---|---|
| `run.py` | runs the proofs, one command per proof, and writes `formal.json` |
| `proofs.py` | the list of proofs: files, sizes, engines, depths, faults to plant |
| `props/*.sv` | one checker per module, attached from outside with `bind`; the RTL is not touched |
| `goals.py` | induction, one assertion after the other |
| `late_model.py` | not a proof of RTL: every order of events in a small expert engine whose channels wait for the last one, with the rules of its circuits (`docs/design/late.md`) |
| `formal.json` | `properties`: what holds in plain words, for which sizes, and the sizes in the design; `results`: per proof and size the hash of every file, engine, depth, result, time |
| `work/` | copies of the files, models, logs and traces of the last runs (can be deleted) |

## Run

    python run.py                          what there is
    python run.py fifo                     one proof with all its sizes
    python run.py fifo --only LG=2         one size
    python run.py all --stale              only what has changed since its last result: RTL, checker or set-up
    python run.py all --table              the properties and the results, and which of them are out of date
    python run.py route --old REV          the same proof on the files of an old commit: it has to fail there
    python run.py route --old REV --show   the counterexample as a table, one column per cycle (`--signals a,b` others, `--last N` the last ones)
    python run.py all --mutants            plants the faults listed in proofs.py: each has to be found

`--rtl DIR` names the folder that contains `rtl/` (default: the one above this one; or `FORMAL_RTL`, several separated by `:`), `--git DIR`
the repository for `--old`. Files that are not the newest ones get a name with `--label`. `--engine` runs one engine only, `--dry` leaves
`formal.json` alone. `7d29c18` is the state that the review has read, with the faults in it.

A result belongs to the hashes of the RTL files, of the checkers and of the set-up (`setup`). When one of them changes, the result is out of
date: `--table` says so, `--stale` repeats it.

One solver runs at a time, with one thread, `nice`, 2 GB and 10 minutes at most per engine. What does not end in this time is written down
as "time-out" with the depth that was reached.

## Tools

| | Version | From |
|---|---|---|
| Yosys with the slang front end | 0.68 | the image of OpenROAD-flow-scripts, or OSS CAD Suite |
| yosys-abc, yosys-smtbmc | of the same Yosys | the same |
| Yices 2 | 2.6.5 | `pip install yices-solver` |

`run.py` looks for them in `tools/` and then in the path; `YOSYS`, `YOSYS_ABC`, `SMTBMC`, `YICES` name others. SymbiYosys is not needed:
`run.py` calls the same engines.

## Engines

| | |
|---|---|
| `bmc` | from the reset up to a depth, every order of inputs (Yices) |
| `ind` | induction over the cycles: together with `bmc` a proof for all times. Needs helping assertions (`h_*`), which are proven along with the others. With `split` every assertion is a question of its own (`goals.py`): for `stage` 46 s, where one question for all had no answer after 10 minutes |
| `pdr` | finds such helping conditions by itself (abc); a proof for all times when it ends |
| `cover` | the interesting case can be reached at all; without it a proof could be empty |
| "one step" (`blk`) | one step of a state machine from any state that the step before can leave, up to its end: induction over the steps, so a proof for all times |

"Proven, full" means for all times at the size that is named; "to depth n" means for the first n cycles after a reset.

## How a checker is made

* A stream (`props/stream.sv`): one word is marked on its way in, any one. It has to come out unchanged, once, when the words before it are
  gone. That covers order, loss, doubling and changed data at once, with a few flip-flops instead of a copy of the memory.
* The same for numbers and addresses: one block, one address, one ID is followed, any one. What holds for it holds for all.
* A table in a RAM is not modelled: the entries that are followed are kept in the checker, all others are open but obey the same rules,
  and the rules are proven for the followed ones.
* What is far away from the property is cut off and left open (`cut`): then more can happen than in the real module, so a proof stays valid.
* Assumptions on the environment begin with `r_`, assertions with `a_`, helping ones with `h_`, covers with `c_`.

### Traps

* An assertion or assumption inside a procedural `for` loop: all rounds have the same name, and all but one vanish without a word. Use a
  generate loop or one expression over the vector.
* A variable without a driver becomes a constant x. `setundef -undriven -anyseq` directly after `flatten` makes it open in every cycle.
* A register that only keeps itself (`j <= j`) is removed and becomes x. An arbitrary constant is loaded from an open variable during the reset.
* In an induction every checker with its own flag "the reset has been" needs its own assumption that it begins with a reset, and counters need
  a bound, else the sum wraps.
* The checkers must not have the same path as RTL files, else one replaces the other.
* `(* anyconst *)` and `$onehot` are not known to the front end. `SYNTHESIS` is defined by default, so the assertions of the RTL itself are not there.
* Sizes made smaller for the proof have to keep the rules between them, else it finds "faults" that the real size cannot have (`stage`:
  2**HA_W words of the ring >= 2**FIFO_LG + the words of a group).
* The name in `keep` is the end of a path (`c:*NAME`): `a_order` means the ones in all checkers, `u_pins.*` those of one.
* Vectors of 2,048 data bits make a bounded proof ten times slower: one bit of each part is enough when the RTL never looks at them.
* Products of two variables in an invariant stop the solver (words of a group times number of groups): a table over the few values does not.

## What is proven

"For all times": from every reset on, without a limit of cycles, at the sizes that are named. `python run.py all --table` prints this table with
times, `formal.json` has it with the hashes of the files.

| Module | What holds | Finding | Shown | Sizes proven | Sizes in the design |
|---|---|---|---|---|---|
| `hbf_fifo` | words leave in the order in which they came; none is lost, none comes twice, none is taken when all places are full |  | for all times | 2, 4, 8, 16, 32, 64, 128 places | 2, 4, 8, 32, 64 places |
| `hbf_fifo` | it takes a word whenever a place is free and shows one whenever one is inside |  | for all times | 2, 4, 8, 16, 32, 64, 128 places | 2, 4, 8, 32, 64 places |
| `hbf_rr` | it chooses one of the requests: the first one behind the last that was served |  | for all times | 4, 8, 16, 32, 64, 128, 256 inputs; `done` one or more cycles late: 4, 16, 64, 128 | 4, 8, 16, 64, 128 inputs |
| `hbf_rr` | nobody waits longer than one round, one more if `done` comes late |  | for all times | 4, 8, 16, 32, 64, 128, 256 inputs; `done` one or more cycles late: 4, 16, 64, 128 | 4, 8, 16, 64, 128 inputs |
| `hbf_link_slice` | order, no loss, no word twice; it stops the input only if the output stood still in the cycle before |  | for all times | any width: one word is followed, nothing looks at it | all widths |
| `hbf_pins` | commands keep their order, none is lost, and none overtakes data |  | PL_LG=1 ROW_W=1 DAT_W=1 STAGES=2: not shown; the other sizes for all times | 1, 2, 4 stages; 2 planes, rows and data of 1 bit | 4 stages; 128 planes, rows of 17 bits, data of 1,152 bits |
| `hbf_pins` | everything else comes exactly STAGES cycles later |  | PL_LG=1 ROW_W=1 DAT_W=1 STAGES=2: not shown; the other sizes for all times | 1, 2, 4 stages; 2 planes, rows and data of 1 bit | 4 stages; 128 planes, rows of 17 bits, data of 1,152 bits |
| `ucie_adapter_tx`, `_rx` | a flit leaves the window when, and only when, the partner has named it or a newer one that was sent; number 0 never gets to the sender (after 255 comes 1) | 3.1 | for all times; the old file fails | 4 and 64 places, time-out 6 and 375 cycles | 64 places, time-out 375 cycles |
| `ucie_adapter_tx`, `_rx` | every repeat has a reason of its own: the link came up, a Nak, or the full time without progress; so one repeat per time-out | 3.7 | for all times | 4 and 64 places, time-out 6 and 375 cycles | 64 places, time-out 375 cycles |
| `ucie_adapter_tx`, `_rx` | flits leave in the order of their numbers, after a repeat from the first one that is not acknowledged, each with the payload that was taken under its number |  | for all times | 4 and 64 places, time-out 6 and 375 cycles | 64 places, time-out 375 cycles |
| `ucie_adapter_tx`, `_rx` | the same from the reset over the wrap 255 -> 1, without any help of an induction |  | to cycle 264 | 16 places, time-out 20 cycles | 64 places, time-out 375 cycles |
| `ucie_adapter_tx`, `_rx` | the two places at the pins are used in turn: order, no loss, no flit twice |  | for all times | any size: the sender before them is open | 64 places, time-out 375 cycles |
| `ucie_adapter_tx`, `_rx` | pl_trdy is 1 only when the header stage is free and nothing comes from the buffer: so it may load its data with pl_trdy |  | for all times | 4 and 64 places, time-out 6 and 375 cycles | 64 places, time-out 375 cycles |
| `ucie_adapter_tx` | with that change every pin has the same value in every cycle as before, data where they are valid |  | to cycle 3 | 64 places, time-out 375 cycles, 256 bytes | the same |
| `hbf_route`, `hbf_route_join`, `hbf_route_ord` | every answer belongs to a command that this port has taken since the last flush, with this ID; also after a flush of one cycle | 1.12 | for all times; the old file fails | IDs of 1 bit, up to 3 commands open | IDs of 14 bits, up to 1,023 open |
| `hbf_route`, `hbf_route_join`, `hbf_route_ord` | nothing goes in or out during a flush |  | for all times | IDs of 1 bit, up to 3 commands open | IDs of 14 bits, up to 1,023 open |
| `hbf_rst` | no reset without a request that came after the last one; also if it came during the answer | 2.8 | for all times; the old file fails | 1 channel, filter 2, answer 5, cut 2, reset 3, drain 7 cycles | 16 channels, filter 21, answer 400, cut 16, reset 64, drain 1,000,000 cycles |
| `hbf_rst` | the host has its time for the answer, the parts go off and on in their order, nothing is reported that has not happened |  | for all times | 1 channel, filter 2, answer 5, cut 2, reset 3, drain 7 cycles | 16 channels, filter 21, answer 400, cut 16, reset 64, drain 1,000,000 cycles |
| `hbf_rst` | every request is served, in a limited time |  | for all times | 1 channel, filter 2, answer 2, cut 1, reset 1, drain 3 cycles | 16 channels, filter 21, answer 400, cut 16, reset 64, drain 1,000,000 cycles |
| `weight_stage` | a word is never asked for while its write still waits at the port | 4.1 | for all times; the old file fails | 2 slots; rings of 8 and 32 words; groups of 2 and 3, 9 and 18 words; 2 groups | 64 slots; 2**20 words; 504 and 360; 20 and 14 |
| `weight_stage` | what HBM holds at a place when a read of it is taken is the word that the read wants; no write goes to a place while a read of it is under way |  | for all times | 2 slots; rings of 8 and 32 words; groups of 2 and 3, 9 and 18 words; 2 groups | 64 slots; 2**20 words; 504 and 360; 20 and 14 |
| `weight_stage` | the ring and the places for the words from HBM never overflow; parts that stay are read from their own area |  | for all times | 2 slots; rings of 8 and 32 words; groups of 2 and 3, 9 and 18 words; 2 groups | 64 slots; 2**20 words; 504 and 360; 20 and 14 |
| `weight_stage_far`, `eng_xnet` | every channel counts the parts that have come to it and not yet to all the others; the count never overflows and no news gets lost |  | for all times | 2 and 3 channels, up to 4 parts on their way, bounds 1, 2 and 3 | 16 channels, up to 128 parts, bound 1 |
| `weight_stage_far`, `eng_xnet` | the last channel is never held, 2 x channels + 3 cycles after the last end of a part at the latest |  | for all times | 2 and 3 channels, up to 4 parts on their way, bounds 1, 2 and 3 | 16 channels, up to 128 parts, bound 1 |
| `weight_stage_far`, `eng_xnet` | a channel is held when it is `cfg_ahead` parts or more before the last one and its part belongs to the layer in work, and only then |  | for all times | 2 and 3 channels, up to 4 parts on their way, bounds 1, 2 and 3 | 16 channels, up to 128 parts, bound 1 |
| `weight_stage_far`, `eng_xnet` | as long as every channel that is not held moves on within B cycles, the last channel moves on, too: the hold makes no ring of waiting channels |  | for all times | 2 and 3 channels, up to 4 parts on their way, bounds 1, 2 and 3 | 16 channels, up to 128 parts, bound 1 |
| `hbf_wr_dir` | the pages of a block that is given up, written anew or taken away have left the read buffers before anybody gets an answer that says so | 1.5 | for all times; the old file fails | 2 planes, 2 blocks each, 2 pages, 2 places | 128 planes, 64 blocks each, 1,024 pages, 64 places |
| `hbf_wr_dir` | one page per plane is between its OPEN and its end, and what is reported is this page |  | for all times | 2 planes, 2 blocks each, 2 pages, 2 places | 128 planes, 64 blocks each, 1,024 pages, 64 places |
| `hbf_blk_look` | every lost page goes to the engine once, in order, with its block and page, also two in a row (up to 8 may wait) | 1.10 | for all times; the old file fails | 4 planes, 4 blocks each, 2 pages; and the size of the design | 128 planes, 64 blocks each, 1,024 pages |
| `hbf_blk_eng` | every lost page counts once, in the physical block it was read from | 1.10 | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | a block is retired once, by a command that is told so, with one event, and stays retired | 1.10 | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | no physical block belongs to two blocks of the host |  | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | no block is erased, by a write or by Secure Erase, that can still be read or that a page 0 is on its way to; only a page 0 is told to erase first |  | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | no new contents go into a bad block or one that has lost as many pages as allowed; a bad block stays bad |  | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | after every step the tables agree with each other, and no change of an entry loses another one; every step ends |  | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | a second page 0 in a plane is never on its way: the answer 0x4 of this case does not occur with hbf_wr_dir |  | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | Secure Erase: an erase begins only for a job that runs, for zones that exist, and the end of the job is not reported before its last erase has ended |  | for all times; the old file fails | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_blk_eng` | Secure Erase: every block of every plane is looked at before the end is reported, every one that has to be erased is erased; an erase that failed is not reported as done |  | for all times | 4 planes, 4 blocks each and 1 spare, 2 pages | 128 planes, 64 blocks each and 4 spares, 1,024 pages |
| `hbf_link_rx`, `npu_host_rx (pending)`, `AOU_ACTIVATION_CTRL` | once both FDIs are Active and both starts are asked for, both ends are ENABLED within 20 cycles, whatever came before and in between (empty and cancelled flits too) |  | to cycle 32; the old file fails | first start; a flit is 1 or 2 cycles on its way, a message waits up to 1 cycle for the sender | longer ways: PHY and adapter on both sides |
| `hbf_link_rx`, `npu_host_rx (pending)`, `AOU_ACTIVATION_CTRL` | nothing that comes before the first request counts as pending, so nothing holds up the own ActivateReq |  | for all times | first start; a flit is 1 or 2 cycles on its way, a message waits up to 1 cycle for the sender | longer ways: PHY and adapter on both sides |
| `ucie_adapter_sb` | every header that is sent is bit for bit one of the eight that exist, so its two halves belong together, whatever changes while it goes out | NEW-SB-1 | for all times | as built | the same |
| `ucie_adapter_sb` | a vendor message says what held when its second word was made, and when nothing waits any more the partner has the last value | NEW-SB-1 | for all times | as built | the same |
| `ucie_adapter_lsm` | what stands at the outputs for messages in the first cycle of an error is what a machine without the error says there; from the second cycle on they are 0 | NEW-LSM-1 | for all times | times of 2 to 8 cycles | times of 1 to 8 million cycles |
| `ucie_adapter_lsm` | a partner that alone was reset gets our capabilities once more together with the end of the link |  | for all times | times of 2 to 8 cycles | times of 1 to 8 million cycles |
| `ucie_adapter_lsm` | after a Retrain the link opens only with an answer from after it, or with a flit that has come | 3.3, NEW-ADP-1 | for all times; the old file fails | times of 2 to 8 cycles; a PHY that ends an old message before it is Active again | times of 1 to 8 million cycles |
| `ucie_adapter_sb` | receiver of messages: no credit goes back too often, and none is lost | 3.2 | for all times | as built; a PHY that cuts packets by the operation code it has received | the same |
| `ucie_adapter_sb` | data behind a damaged header are never taken for a message; behind the next sound packet without data all is in order again | 3.2 | for all times; the old file fails | as built; a PHY that cuts packets by the operation code it has received | the same |
| `hbf_sbreg_mux` | never more than four credits, none given back too often, none lost, never a packet without a place | 3.2 | for all times | as built; a PHY that cuts packets by the operation code it has received | the same |
| `hbf_sbreg_mux` | the adapter behind it sees the end of a packet where the multiplexer has put it | 3.2 | to cycle 14 | as built; a PHY that cuts packets by the operation code it has received | the same |
| `hbf_sbreg_mux` | what is handed on, to the registers or to the adapter, is a packet that was sent; behind a sound packet without data all is in order again | 3.2 | for all times | as built; one damaged header at a time, damage that the parity shows | the same |
| `hbf_base_die_fdi` | every handshake of the FDI is finished when the adapter is cut off at any time: receiver, clock, wake-up, presence | 2.9 | for all times; the old file fails | as built | the same |
| `hbf_sbreg`, `hbf_sbreg_mux`, `ucie_adapter_sb`, `ucie_adapter_lsm` | an answer from before a Retrain does not count behind it, also behind the multiplexer of the die | NEW-ADP-1 | to cycle 50 | RDI Active 8 cycles after the last word of the sideband; with 7 it fails at cycle 38 | 65,536 cycles for a register, times of 1 to 8 million cycles |
| `hbf_sbreg`, `hbf_sbreg_mux`, `ucie_adapter_sb`, `ucie_adapter_lsm` | nor with a register request in front (with two in front the old answer can come late: cycle 43) | NEW-ADP-1 | to cycle 56 | RDI Active 11 cycles after the last word, one register request in front, with and without interrupts | 65,536 cycles for a register, times of 1 to 8 million cycles |

The old files are those of commit `7d29c18`, which the review has read. For the Secure Erase it is `a0997c3`: that fault was found later, by random
runs, and none of the steps of `blk` could have found it, because they look at the tables and not at the job as a whole. Now a proof of its own does.

### What it rests on

* **Small sizes.** The code is the same, the parameters are smaller, and the step from there to the size of the design is an argument, not a
  proof. The table names both.
* **Open inputs.** The environment may do anything, except what the assumptions `r_*` in the checkers forbid. Those of two neighbours are proven
  on the other side: what `hbf_blk_eng` expects from the write path (one page per plane between OPEN and its end, `r_wb`) is `a_open` and `a_rep` of
  `hbf_wr_dir`, and what `hbf_wr_dir` expects from it (only a page 0 is told to erase, `r_wa`) is `a_erase` of `hbf_blk_eng`.
* Adapter: the check of the CRC is cut, so every flit may be good or bad. The retry buffer is a model that follows one bit of one payload.
  `adapter_eq` compares the sender with the version before one change for timing (`props/ref`). It has done its work when the sender changes again.
* `hbf_route`: port 0 is followed, the other three are open. IDs of one bit.
* `hbf_rst`: one channel. The type of a request may come up to a cycle late, the parts tell of a change of their reset within three cycles.
* `weight_stage`: the proof runs on its control, `weight_stage_ctl`, a module of its own since the layout; the words themselves are not looked at. The first size needs one changed line (`edit` in `proofs.py`), because the RTL has no groups of 2 or 3 words.
* `late` (one flash channel is late): the streams are open, a channel begins and ends its parts whenever it likes. For `a_moves` only: a channel that is not held begins and ends within 2 cycles.
  That the last channel never needs anything that a held one keeps back is not in it; `late_model.py` tries that, for the rules of the engine and not for its RTL.
* `hbf_wr_dir`: "all beats of the page are there" is open, so a page may be complete at any time.
* `hbf_blk_eng`: the tables hold anything that obeys the rules, and the rules are proven for every step. The counters of the reads answer within two
  cycles. A question of the registers (`bm_req`) stands until it is answered, as `hbf_csr` asserts it.
* `erase`: the end of an erase comes once, for one that has been taken since the last reset; the tables begin as the walk after a reset leaves them.
* `start`: two real `AOU_ACTIVATION_CTRL`; the lines for `pending` and for the message that waits are cut out of the RTL files (`take`), the rest is a
  model: a flit is only its kind, a direction is a queue. The time-outs of 2**18 cycles are taken out. On the old lines both ends wait for ever: with
  an empty flit in every cycle the base die never sends its own ActivateReq, and from one cycle to the next nothing changes any more but the counter
  that measures. A bound alone does not show that: with one of 20 cycles the old lines also "failed" by a start that was only slow.
* The assertions, not the solver, are what a reader should check: `props/*.sv` begins with the list of them in words.
* `rev2_*` (the later findings of the outside review, 26 December 2026): three rules for the PHY; no PHY has been checked against them. It cuts sideband packets by the
  operation code it has received (`rev2_sbrx`, `rev2_mux`; the sizes "cut open" show that credits go wrong otherwise), it ends an old message before it is Active
  again (`rev2_old`), and behind the multiplexer of the die it waits 8 cycles after the last word (`rev2_wait`; the PHY model of the die bench waits 5).

### What is not proven

* `start`: the limit of 20 cycles is shown for the first 32 cycles after the reset, so for starts that both ends have asked for by about cycle 11, and for
  ways of 1 or 2 cycles. Longer ways, any delay (`D=0`), a deactivation and a second start have not been run.
* `weight_stage` at the size of the design: two helping inequalities (`h_need`, `h_keep`) got no answer in 10 minutes each.
* Nothing about time: that something happens at last is shown only for `hbf_fifo`, `hbf_rr`, `hbf_link_slice`, `hbf_rst` and, within the limits above, for `start`.
* The CRC itself; that data arrive (only the followed bits do); statistics and events other than "retired".
* `hbf_blk`: the walk over the tables after a start, the time in which `hbf_boot` has them, the read counters (`hbf_blk_rdc`).
* `hbf_blk_look`: when eight lost pages wait already, a ninth is dropped. The header of the module says so.
* An `hbf_rr` whose `done` is tied to 0 (four in `hbf_wr_dir`, one in `hbf_wr_in`) is a fixed order, the lowest number first: no fairness there.
* `weight_stage` needs 2**HA_W words of the ring >= 2**FIFO_LG + the words of a group. The sizes of the design keep far away from it (2**20 against
  512 + 504), but nothing in the RTL checks it.
* Crossings between clocks, contents of flip-flops after power-up, and timing.
