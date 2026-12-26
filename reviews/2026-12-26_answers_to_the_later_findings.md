# Answers to the later findings of the outside review

Another agent reviewed commit 7d29c18 (25 December 2026, 05:34 UTC). Its first 53 findings have [their own answers](2026-12-25_answers_to_pull_request_1.md). This page answers what came later in the same [pull request 1](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/pull/1): the [report on the whole system](2026-12-25_whole_system_verification_report.md), with its proofs fv1 to fv23, and the [audit of the layouts](2026-12-25_layout_status_and_asap7_support.md).

On 26 December, seven checkers compared every finding with the circuits of commit 50a63f3. Each worked in a copy of its own and repeated the reviewer's run or proof wherever there was one. Two others then tried to prove every answer wrong; what they corrected is in the text below. Points marked "own" are not in the review, the checkers came across them.

| | Answers |
|---|---|
| Right, repaired on 26 December | 12 |
| Right for commit 7d29c18, repaired before this check | 35 |
| Right, still open | 28 |
| No fault | 18 |
| Does not concern this design | 5 |
| **Together** | **98** |

"Right" also stands where only a part of a finding holds; the text then says which part. "Planted" means that the old fault was put back and the test named had to find it. Where the text counts the 15 accepted layouts, it means those of 05:20 UTC on 26 December; `hbf_mgt` and `npu_disp` were accepted after them ([layout_state.md](../docs/layout_state.md)). The complete answers with every command, and the tests that show the two open faults of the circuits, are in [later_findings](later_findings/README.md).

The planted faults (993) and the tests (409) are counted at the time of this check, too. Since then the heat control has got 25 planted faults and two tests more, and all its 37 faults have been tried on today's circuits and found. So there are 1,018 planted faults today: 198 have a verdict on today's circuits, 392 one on an earlier version and 428 none. Of 411 tests in the benches of the base die and of the link, 181 are named by no statement.

## What is still open, the most important first

| Point | What it means | What would settle it |
|---|---|---|
| [NEW-RD-1](#new-rd-1-a-page-moves-to-another-block-while-its-read-is-being-repeated): a page moves while its read is being repeated | During a rewrite the host can be told that a good page is lost, and a healthy block can be taken out of service. No wrong data pass without a mark | Two small changes in three frozen files. They are [tried](later_findings/README.md#a-page-that-moves-while-its-read-is-being-repeated-new-rd-1): every test that showed the fault passes with them. Two finished blocks and one macro inside have to be laid out again |
| [Rewrites that nobody places](#l5-read-disturb-forces-2861-erases-per-second) | All our speeds count on rewrites of worn blocks in the pauses between reads. No circuit or program does that yet. Without it M4 falls from 29.8 to 6.7 tokens per second and user or less, V4.1-Flash from 98.1 to 26.2 | A program for the control processor, which is itself a plan ([soc.md](../docs/design/soc.md), step 18) |
| [Read lanes after a lost link](#own-read-lanes-of-the-compute-die-wait-for-ever-after-a-lost-link) | If a link is lost while pages are under way, the read lanes of this channel stand still until the whole strip of the channel is reset | The lane ends every page under way as lost. `rtl/hbf_rd_lane_ctl.sv`, not frozen |
| [Second reads](#l2-ten-times-the-bit-errors-halve-the-read-rate) | If 1 page in 1,000 needs another read voltage, a channel delivers 186 instead of 219 GB/s. No speed in our documents contains such reads | A number from a flash maker, then a term in the model; a reader that begins at the voltage that worked last |
| [Margins for the clock](#l6-the-constraints-hold-no-uncertainty-and-no-derate) and the slow corner | With usual margins, 9 of 15 accepted layouts miss hold in the fast corner. In the slow corner 10 of 15 miss 1 GHz | A decision on the margins, more hold cells in nine layouts |
| [Planted faults without a verdict](#own-most-planted-faults-have-no-verdict-on-todays-circuits) | Of 993 planted faults, 161 have been tried on today's circuits | Machine time, first for the die and the whole channel |
| Parts that never ran together: [the strip of a channel](#own-the-complete-strip-of-a-channel-on-the-compute-die-has-never-been-simulated), [the die with its real flash channels](#l4-the-die-bench-replaces-channel-link-and-phy), [HBM controller and attention beside them](#l2-no-bench-of-ours-joins-the-whole-chain) | A mistake in a joint would not be noticed | Three benches, no circuit |

## 1. Flash channel

### NEW-RD-1 A page moves to another block while its read is being repeated

**Right, still open; the repair is tried.** This is the one fault of the base die that the two documents name and that is still there. When the error correction cannot repair a page, the die senses it again at the next of four read levels, and before every sense it looks up anew in which block the page lies. While a block is being rewritten, the page can change its block between two of these senses. The read then goes on at the higher level in the other block, the lower levels are never tried there, and the host gets "lost" (status 0x4) for a good page. The same read repeated right behind it succeeds, and no wrong data pass without a mark.

It happens in three ways: with `KEEP` = 1 to any page, when its new copy is written; without `KEEP` only to page 0; and to all pages already written at once, if a program of the rewrite fails and the host starts again. The die also books such a read as a loss on a healthy block, and with the settings after a reset a block with two losses is taken out of service at its next rewrite. It books nothing if the block is being rewritten because it was read too often, which is the usual reason.

How often it happens depends on numbers that only a flash maker has. By our calculation it is about 110 false answers each time a whole channel is rewritten, times the share of pages that need two further levels; more if several reads wait behind a program.

Proposal: a page between two levels keeps its plane (`hbf_rd_plane.sv`), and the write path gives a plane back only when the table knows the new place (`hbf_wr_pln.sv`, `hbf_wr_dir.sv`), together ten lines. The second checker built both parts in a copy: every test that showed the fault passes with them, and so do seven of the channel's own tests around rewrites, erases and heat. Each part alone has not been tried, and the speed has not been measured. The change stands ready as [a patch](later_findings/new_rd_1/proposal.patch). The files are frozen, so `hbf_rd_dir` and `hbf_wr_ctl` with its macro `hbf_wr_dir` would have to be laid out again; the third file lies in `hbf_dat`, which has no finished layout yet. The two repairs that the review proposes leave gaps: a block that is held fast can still be erased between two levels, and starting again at level 0 needs a read path that knows of the move.

One case no circuit can settle: with `RETRY_HOST` = 1 the host asks for the levels itself, and the die cannot know that two reads belong together. Such a host has to begin again at level 0 after it has written the page.

Until the repair: whoever reads repeats a page with 0x4 once from the first level before it counts as lost, and after a rewrite the host clears the counted losses of the zone (register `CTRL`, bit `CLEAR`). [hbf_base_die.md](../docs/hbf_base_die.md) says so since 26 December.

Test: eleven tests of two checkers on the whole channel, in [later_findings/new_rd_1](later_findings/README.md). On today's circuits: level_kept, 1 of 64 beats comes with 0x4; two_wait, 33 of 64; false_losses, a healthy block is given up; page0_without_keep, 40 of 64; pages_go_back, 30 of 64; hot_block, both reads. refresh_moved, random reads beside four rewrites: 5 of 4,400 reads get 0x4 with a flash model in which a page can be read at its right level only, 0 of 1,400 with the model of the repository, which is why our tests had not seen it. arrival and without_keep pass: a single read that needs one further level is not hit, and neither is a page other than page 0 without `KEEP`.

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| NEW-RD-1, the exchange of zones and wear levelling | 1.1 | An exchange waits for the end of every read: 8 exchanges at different moments of a repeated read, all right. The base die never moves data by itself |
| NEW-WR-1 The time limit of a write hits the place beside it | 1.4 | `tb/hbf_wr` one_page, late, late_long, rounds: 4 of 4; the last three fail with the old state planted. The three channel tests that the review names pass |
| NEW-BLK-1 A block that is empty already is erased again | 1.15 | `tb/hbf_blk` jobs passes; with the old release planted it fails with the review's message. One case remains on purpose: after a reset the channel no longer knows which free blocks are erased, so the next Secure Erase erases them once more (3 ms and one erase count each, no data at risk; [notes_hbf_blk.md](../docs/notes/notes_hbf_blk.md), open point 4) |
| Coverage: `hbf_blk_eng.sv` line 431 is never true | 1.9 | page_0_refused and write_path_out_of_order, both newer than the review, take the branch 24 times |
| `WR=easy`: channel tests without the real write path, no bench for it | first answers, section 7 | Option and stand-in are gone since 25 December, 09:27 UTC. `tb/hbf_wr` has 46 tests of its own. The last mention in `tb/quick.py` was taken out on 26 December |

## 2. Start-up, always-on part, heat

### NEW-BOOT-1 to -3: the circuit blamed for the three failures

**No fault.** The report blames two lines of `hbf_boot.sv` that count the table copies still to be written. They do what they should: a copy written before the channel takes commands goes to both planes of a pair at once, a copy written beside the traffic goes to one and counts down from two. If one plane of the pair is bad, or it is the last usable pair, the first kind goes to one plane as well, and then there is one copy only. That is intended. The start-up circuit of the reviewed commit passes all three tests once the mistakes in the bench are repaired.

Test: `tb/hbf_boot` cuts, damage and levels, in all four combinations of old and new circuit with old and new bench. With the old bench, both circuits fail with exactly the numbers of the review.

### L3 test_always_on_registers takes its own die down

**Right, repaired on 26 December.** The review calls it a fault of the bench, and that is so. The test writes random values to random registers. A write of 64 bits to register 0x244 also reaches 0x240, the host's word that the supplies are good, and half of the time it took this word back. The bench now keeps that bit at 1 in both cases.

Test: `tb/hbf_die` func with 3 channels. Before the repair, starts 6, 13 and 14 of 1 to 14 failed, and start 1 with 16 channels. Now all 14 starts pass with 3 channels, and so do all 23 tests of the group in each of three runs: with the usual clocks, and with a link clock of 250 and of 500 MHz. The start with 16 channels has not been repeated.

### L3 test_silent_registers fails when the reference clock is fast

**Right, repaired on 26 December.** Also a fault of the bench. The test expects a refusal from a channel that is just being reset. With a reference clock of 200 MHz the channel is back before the request arrives, and answers rightly. The test now runs with 100 MHz. The price: the refusal by a channel that is cut off is no longer tested at 160 and 200 MHz.

Test: starts 4, 13 and 14, the three with 200 MHz, failed before. All starts from 1 to 14 pass now.

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| NEW-AON-1 Tables believed again after the host takes its word back | 1.3 | `tb/hbf_die` rst 9 of 9, review 2 of 2, test_power_down. The old line planted: test_rst_tables fails. A proof with all inputs open fails on the old files and holds for all times on today's. One case is left: after the pin RESETSB_n the host's word reads 0 while the marks stay, and writing 0 then clears nothing. Before the supplies go off, the host therefore writes 1 and then 0 to register 0x240, or the die gets a detector for its supplies |
| NEW-BOOT-1 The test of power cuts fails | 7.2 | The bench was wrong: after a time limit it gave a pulse of 0 ns, so the circuit never heard that a block had changed |
| NEW-BOOT-2 The test with damaged copies hangs | 7.2 | The same pulse. Behind it stood a second mistake: the bench wanted the data given up although every page could still be read on one of two planes |
| NEW-BOOT-3 The test of read levels counts one message too few | 7.2 | The bench counted planes instead of copies |
| fv6 A throttling period of 0 stops the heat control | 2.5 | `tb/hbf_boot` therm/periods; proven that a step always begins within three cycles. The old state lasted 16.8 ms, not the 4.3 s that our first answer gave |
| fv7 The overheat pin falls when the heat shutdown begins | 2.4 | `tb/hbf_boot` therm/states and cattrip_stays; proven for all times once a start has been over. Until then the pin stays low: a few milliseconds, at most 0.2 s at 200 MHz if a channel never reports. The register with the temperature range shows the heat at once |

## 3. Link and sideband

### NEW-LSM-1 (fv14) Messages still go out for one cycle after a link error

**Right, repaired on 26 December.** It is true and does no harm. When the adapter gives the link up, the sideband messages that it had decided on in that very cycle still go out, at most one of each kind. The link stays closed until a reset, and the other die behaves the same with or without them. Messages that were noted earlier and still wait go out in any case. Only the sentence in our design text was not exact, and it is corrected. We leave the circuit as it is.

Test: proven for all times that these messages are the ones that would have gone out if the error had come one cycle later. 2,116 runs in which the link ends at every possible cycle: with and without the messages, both sides end in the same state, with the same cause, at the same cycle.

### NEW-SB-1 (fv17) A flag of a message changes between its two halves

**No fault.** The flag can change while the message leaves, but the flag and the parity bit that covers it lie in the same 32-bit word, and this word is taken over as a whole at one clock edge. The other die gets the old or the new value with the right parity, never a mixture. The new value is the right one.

Test: proven for all times, on today's file and on the reviewed one, that every header at the pins is one of the eight legal ones.

### fv16 and fv23, credits: a damaged header changes the count of packets

**No fault.** The counterexamples need a PHY that counts packets as they were sent. A bit turns over on the wire, before the receiving PHY cuts the stream into packets, so PHY and adapter read the same damaged header and count the same packets. This rests on a rule for the PHY that stands in [notes_ucie_adapter.md](../docs/notes/notes_ucie_adapter.md).

Test: proven for all times, for the adapter and for the multiplexer, that no credit is lost and none too many comes back. With the rule taken away, the counterexamples of the review come out again.

### Own: behind the multiplexer of the dies an old answer can still count

**Right, repaired on 26 December.** This limits our earlier answer 3.3, which is right for the adapter alone. In both dies a multiplexer stands between PHY and adapter and hands a sideband message on only when it has all of it. The rule for the PHY, 3 cycles between the last message and the return to Active, was therefore too short; it now says 8. That holds as long as the other die sends one register request at a time, as ours does. If a PHY breaks the rule, flits are sent too early and repeated, and none is lost. Two models of the PHY do not keep it yet. The one in the die bench comes back after 5 cycles; it will be changed together with the next long run of that bench, because the change makes all its stored runs out of date. The one in `tb/npu` does not wait for the sideband at all, but that bench never retrains the link.

Test: 200 returns with an answer under way: with 5 cycles the old answer counts in 200 of 200, with 6 and 7 still in 176 and 122, with 8 never. A search through all orders gives the same limit.

### Own: the PHY that was begun drops damaged headers without a word

**Does not concern this design.** The two answers above need a PHY that hands damaged messages on or drops the data behind them as well. The unfinished PHY in the repository drops the data together with the damaged header. Only if the damaged bit is the one that says that data follow, it takes the data for the next packet, and nothing marks that packet as damaged. It is put aside and part of no result, but whoever takes it up has to change this first (`rtl/ucie/ucie_sideband_rx.sv`, lines 52 and 92 to 102).

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| NEW-ADP-1 retrain_any_time fails with one start value | 3.3 | The start value only shifts the random numbers; the reviewed file fails in 9 of 18 runs. Today 30 of 30 pass (`tb/ucie/adapter`, three start values, ten seeds) |
| L0.3 last_flits fails with all start values | 3.7 | 30 of 30 pass |
| fv1 A wish for the receiver is taken back before it is answered | 2.9a | Proven for all times as long as the link is not in its error state, where the link layer no longer answers; test_parts_fdi_core and test_parts_fdi_slow, 468 cases each |
| fv9 An acknowledgement with the number 0 frees flits | 3.1a | `formal/run.py adapter` proven for all times, also at the real size; number_zero and false_numbers pass |
| fv10 The receiver hands on the number 0 | 3.1b | The same proof; fails on the old file at step 3 |
| fv11, fv8 A time-out starts the same repeat twice | 3.7 | Proven that a repeat needs a reason of its own; fails on the old file at step 12 |
| fv13 An answer from before a Retrain counts | 3.3 | Proven with the rule for the PHY; old_answer, late_answer, lost_request pass |
| fv16 Data behind a damaged header are taken for a message | 3.2a | Proven for any data and any number of damaged headers, if the damage of each shows in its parity bit (an odd number of wrong bits) |
| fv23 The same in the multiplexer | 3.2b | Proven for one damaged header at a time, under the same condition. Two within three groups of 64 bits could still pass; the error rate of the sideband makes that practically impossible |

## 4. Crossings between clocks and resets

### NEW-RDC-3 The signal that the gate is shut leaves the reset area without isolation

**No fault.** The line that the review quotes already combined it with the channel's own connected bit, which falls 16 reference clocks before the reset. Today it passes the same isolation cell as all others.

Test: `tb/hbf_die/cdc.py` reports it when the cell is taken out.

### NEW-RDC-4 The handshake between link and channel is gated by a plain AND only

**No fault.** The plain AND stands only in the direction from the channel to the link. A reset of the channel always resets the link too, so nobody is awake to read a moving line. The other direction passes isolation cells at every port.

Test: the die's function tests with random values on every output of a part in reset: 23 of 23, seven of them with three more starts 21 of 21. With one gate held open, they fail.

### NEW-RDC-4 More than 600 payload bits cross without isolation

**No fault.** That is so on purpose: the receiver looks at them only when their valid bit is 1, and every valid bit passes a gate. Today the header of the file says it. The exceptions stand in a table that the crossing check believes and does not prove, so a new reader that forgets the valid bit would not be reported.

Test: in the netlists of both receivers, with the valid bits at 0, no cell reads any of the 2,588 and 2,048 bits.

### NEW-RDC-5 The link's outputs to the adapter have no isolation

**No fault.** Every reset of the link takes the adapter along, and an assertion watches this. At the end of a reset all eight control lines are 0, because the registers behind them start at 0 and the adapter's state is still held back by its gate.

Test: `tb/hbf_die` rst 9 of 9; random values on the eight lines in the first six cycles of every reset: 28 of 28 runs pass.

### NEW-RDC-6 The channel's interrupt line is not isolated

**No fault.** Its gate stands at the receiver, in `hbf_sbreg.sv`, and it stood there at the reviewed commit as well.

Test: taken out, `tb/hbf_die/cdc.py` reports it. In the finished netlist, no register input follows the line while the channel is cut off.

### Own: read lanes of the compute die wait for ever after a lost link

**Right, still open.** When the link of a channel is lost, software resets link and adapter at both ends and brings them up again. The pages that the four read lanes had ordered are lost, but the lanes are not part of this reset. They go on waiting and finish neither the old order nor any new one. Their time limit does not help: it counts only for pages that the base die has put off, not for pages without any answer. With idle lanes the recovery works.

Resetting the lanes alone is no repair, because words that still lie in the stores below would mix with the new order. The right one is in `rtl/hbf_rd_lane_ctl.sv`: when the link goes down, every page under way ends as lost and its words are still handed on, marked. Until then, a link that is lost with reads under way costs a reset of the whole strip of that channel.

Test: [later_findings/lost_link](later_findings/README.md). Of 10,240 words ordered, 4,096 came, then none in 100,000 cycles with the link up again, and none of a new order. Repeated by the second checker with a test of their own.

### Own: crossings at the compute die's end are neither gated nor checked

**Right, still open.** The crossing check reads the base die only. On the compute die, nine control lines and the data of a register answer run from the link's reset area into circuits that live on. With idle lanes nothing moves in them and no harm was seen. The repair is a connected bit of the link's own that shuts valid and ready in both directions, as the base die has it, and a check that reads `npu_flash_end` as well. The bit that is there today (`adp_on`) is not enough: it also falls when only the adapter is reset, and then words are lost.

Test: a count over the netlist of `npu_flash_end`; the bench `tb/npu` with the simple gate: 4,096 of 5,120 words arrive, with today's circuit all of them.

### Own: nothing checks the isolation gates in the finished netlists

**Right, still open.** The gates are plain ANDs, and synthesis may merge them with other logic. Three finished blocks contain such gates (`hbf_sbreg`, `hbf_base_die_fdi`, `hbf_sbreg_host`), and all of them work. But nothing in the flow would notice if one did not. It needs one more step in `flow/judge.py`, with a list of the gates per block.

Test: each finished netlist with one truth table per cell: with the connected bit at 0, no register input and no output follows the other side.

### Own: the stored result of the crossing check was older than the circuits

**Right, repaired on 26 December.** It listed 289 kinds of crossings, today there are 292; the three new ones have a proper method. The result did not say on which files it was made. Now it does, and `python tb/hbf_die/cdc.py stale` compares them.

Test: made again on 26 December with today's circuits: 4,121 flip-flops, 292 kinds of crossings, 0 without a method, and 21 of 21 planted holes are found.

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| RDC-1 The shutdown signal reaches the adapter without isolation | 2.9d | It passes the channel's gate and a register. No stored test would notice if the gate went missing; it was harmless without it, too, because every reset of the channel takes the adapter along |
| RDC-2 The link's status is isolated with the wrong bit | 2.9d | First the link's own bit, then the adapter's. Without any gate: 20 reports |
| L6 Nine of nine crossings are violations | 2.8, 2.9d | Behind two of the nine stood real faults, repaired since. 4,121 flip-flops, 292 kinds of crossings, 0 without a method; five planted faults that open a hole are all reported |

## 5. Timing, sign-off, layouts

### L6 The constraints hold no uncertainty and no derate

**Right, still open.** It also answers the "SDC margin gap" of the layout audit. Of today's 49 constraint files two set an uncertainty and none a derate. Reserves exist in another form: 12 of the 15 accepted blocks were laid out for 900 ps and are checked at 1,000 ps. The sign-off also times every block a second time, with 5 % spread on the chip and 25 ps (set-up) and 10 ps (hold) of uncertainty, but this second set is only reported. With it, hold fails in the fast corner in 9 of the 15, in the typical corner in 6 and in the slow one in 1; set-up fails in the typical corner in 2 between registers and in 4 with the pins. The kit gives no margins, so somebody has to decide on them. Then the second set becomes a condition in `flow/judge.py`, and nine finished layouts need more hold cells.

Test: calculated from the stored sign-off of all accepted layouts (`results/layout.json`).

### Layout audit, section 4: what 5 % spread and 40/20 ps cost

**Right, still open.** For the 15 blocks accepted today, 40 ps of set-up uncertainty alone leave 14 that pass 1 GHz between registers in the typical corner (the decoder of the error correction misses by 2.8 ps) and 13 with the pins. All margins of the review together would fail set-up in 4, and hold in 11, 9 and 3 of the 15 (fast, typical, slow). The decision is the same as in the point above.

Test: arithmetic on the stored slacks; no layout was timed again.

### L6 The slow corner is below 1 GHz, and the FP4 rows have no new sign-off

**Right, still open.** The aim of this study is 1 GHz in the typical corner. In the slow one, 10 of the 15 accepted blocks miss 1 GHz and reach 690 to 870 MHz (an eleventh, the always-on part, needs no more than 200 MHz), and our own rule for the base die (`clock_slow`) shows this as not met. The new layout of the FP4 row has reached its clock tree, that of the group of 32 rows has no result. So the old numbers of both still stand.

Test: stored sign-off; the slowest is the decoder `hbf_ecc_dec` with 690 MHz.

### Own: a published report still gave the voltage drop for 1.06 mW

**Right, repaired on 26 December.** The report of the old group of 32 rows was made with the power of the glue logic alone. [gds/README.md](../gds/README.md) now says so and gives the right values: 787 mW, 5.1 and 5.4 mV, together 1.5 % of the supply.

Test: `lay/sign/ir/old_group/drop_1.json`.

### L6 Seven of twelve areas in the floor plan are guesses

**Right, repaired on 26 December.** The old plan of the base die was still in the repository, and the guide for reviewers pointed to its picture. Plan and picture are deleted; the texts point to [today's plan of a channel](../docs/img/hbf_channel_floorplan.svg). Its nine boxes are outlines from synthesis and memories, not from finished layouts: two of the nine blocks are accepted so far.

### L6 48,574 markers of the design rule check

**Right, still open.** The number belongs to two old layouts. The 15 blocks accepted today have no marker in their power grids, but 195,420 inside the cells of the kit, which come with these cells, and 29,462 in wires that the router drew, mostly the spacing of line ends. The router's own check knows fewer rules and shows 0. Our hand-over note asks for no markers but the known groups; until today the acceptance did not enforce it. Since 26 December `flow/judge.py` refuses a layout with a marker in its power grid. That showed at once: `hbf_mgt`, laid out by another agent after this check (commit adeb909), has 54 of them at the uppermost strap of its power grid and is not accepted until its grid is repaired ([HANDOVER.md](../HANDOVER.md), section 4, step 3). For the wires nothing is enforced yet; there the router has to learn the missing rules and route again.

Test: stored results of the 15 accepted runs, added up again.

### Layout audit, section 1: only one of twelve blocks of the base die is laid out

**Right, still open.** The number is out of date, the statement still holds in the main: neither die has a finished layout. Of 53 layouts 15 are accepted, 3 more are routed and 30 have their clock tree ([layout_state.md](../docs/layout_state.md)). The review's own layout of the encoder still fits today's circuit, its layout of the read lane does not.

Test: check sums of the sources. All 15 accepted layouts show today's circuits.

### Layout audit, section 3: the read lane is slower in the slow corner

**Right, still open.** The lane has been cut into control and data path since, but the path that the review names, from the end of a slot to the counter of used slots, is still among the slowest. The new layout has reached its clock tree and is at about 916 MHz in the typical corner, 92 ps short of 1 GHz. In the slow corner the finished blocks reach 0.65 to 0.68 of their typical clock; four lanes would then not carry the 192 GB/s of a channel. The proposal is a register between the end of a slot and the counter; in simulation it costs no speed.

Test: `docs/layout_state.md`, row `npu_rd_lane`; the changed lane in `tb/npu`.

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| L6 The FP8 row misses set-up and hold | 6.2 | Accepted layout `fp8_row_core`: 82.4 ps to spare in the typical corner, hold met in all three; the slow corner is in the point above |
| L6 The voltage drop was calculated with 1.06 instead of 786 mW | 6.1 | Every hard macro now gets the power of its own sign-off, and a macro without a number keeps its block open. The 15 accepted blocks: 0.7 to 12.5 mV, limit 35 mV |

## 6. Sizes, start values, memory controller

### NEW-PL8-1 to -4: four places do not compile at 64 GiB per channel

**Does not concern this design.** They are as described, but no such size exists here. The design has 128 planes and 32 GiB per channel, 16 channels, together the 512 GiB of the specification. 64 GiB per channel would be a stack of 1 TiB. In simulation, whoever asks for it gets a sentence that names the limit. The layout flow does not: read as for the layout, the channel gives its parts no sizes, and all that comes is 49 warnings about widths. The same check in `hbf_channel.sv` itself would close this gap; the file is frozen, so it waits for the next change of the channel.

Test: Verilator's lint on each of the 36 modules that take the number of planes: at the design's size, and with 256 planes of 32 blocks, no message about a size.

### NEW-PL8-5 The read port refuses every address from 32 GiB on

**No fault.** That is the answer the specification has for an address behind the capacity (status 0x1).

Test: `tb/hbf` codes.

### NEW-PL8-8 The command unit loses a block bit at 64 GiB

**Does not concern this design.** All 16 bits of the row number are used at the design's size. At 64 GiB the compiler stops at that line.

### NEW-PL8-9 to -12: address bits are dropped without a word

**Does not concern this design.** The parts of a page number have exactly the 23 bits to which they are cast. At 64 GiB each place would cut a bit, but every larger unit that contains them stops.

Test: the casts taken out in a copy, so that the compiler compares the widths: no message at the design's size, one at each place at 64 GiB.

### L0.3 `mac_tile_fp4`: one variable written with both kinds of assignment

**No fault.** The language allows it, because no bit has two drivers. Verilator refuses it only when every signal is made visible to the test program, which is the default of cocotb. Our runners show only the signals of the bench.

Test: lint in both ways; `python tb/run.py fp4`.

### NEW-HBM-1 Checks in the memory controller look before the first reset

**Right, still open.** It is a false alarm of the bench and no fault of the controller. Since the afternoon of 25 December the bench keeps its checks off until the reset, but this switch has a hole: 5 of 72 random starts still stop at time 0. The bench of the weight buffer with this controller has no switch, and 4 of 40 stop. Two lines per bench repair it (`initial $assertoff;` and `always @(posedge clk) if (!rst_n) $asserton;`), and `tb/hbm/run.py` should start with random values by itself; today it does so only with `PLUS=+verilator+rand+reset+2`. It will be done together with the next complete run of these benches, because the change makes their stored results out of date.

Test: with these lines 72 of 72 and 40 of 40 starts pass, and all 20 tests from a start that stopped before. A fault planted in the check that the review names is still found.

### NEW-HBM-1, error correction: the bench checks before the first reset

**Right, still open.** The same false alarm: 4 of 21 random starts stop at time 0. The same two lines repair it, in `tb/hbf_ecc/tb_ecc.sv`.

Test: with them 21 of 21 starts pass, and 18 of 18 tests from start 5, from which the review had 1 of 18.

### L0.3 Not every bench starts its registers with random values

**Right, still open.** Of our 18 runners 11 do, six start everything at zero unless told otherwise (`tb/engine`, `tb/hbm`, `tb/link`, `tb/npu`, `tb/vec`, `tb/run.py`; the last three have no option for it), and `tb/hbf_ecc` does it in one of its three groups. A register that no reset reaches would look harmless there. The build option that the review names is not enough; the values become random only with `+verilator+rand+reset+2` at the start of the simulation. Fifteen groups of these benches were tried with it: no wrong result came to light, but in nine groups some starts stop at time 0, because a check looks before the first reset. `tb/hbf_client` has the same weakness with the read path of the base die: 7 of 12 starts stop in the first nanosecond. Two benches that do start with random values know the same false alarm: `tb/hbf` and the whole channel, `tb/hbf_top`, both with start value 2. It matters because a runner leaves out the start values behind such a stop, so a run can end early although no test has failed.

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| NEW-PL8-6 and -7: register window and log know 8,192 blocks only | 1.14 | Both stop with a sentence at any larger size in simulation: `python tb/hbf_csr/run.py sizes` 13 of 13 (for the layout flow see NEW-PL8-1). The design has exactly 8,192 blocks per channel |

## 7. Tests and evidence

### L0.2 The tests reach 81 % of the lines and 64 % of the signal changes

**Right, still open.** Nothing in the repository counted this at the reviewed commit, and today only the bench of the block management does, for lines. With one row counted properly (next point), the reviewer's eight groups reach 92.8 % of the lines and 86.3 % of the signal changes. For the other circuits nobody knows which lines no test reaches. The repair is one shared helper for all benches and one run of each.

Test: our own count for the registers: all five groups together reach 689 of 690 lines and branches and 24,693 of 26,062 signal changes. Counted the reviewer's way, every place of a module for itself, it is 769 of 771 and 94.9 %.

### L0.2 Only 28 % of the register block's lines are tested

**No fault.** The number belongs to a run in which no test did any work: the simulation standing in reset gives exactly the reviewer's 189 of 683. The group reaches 523 of them, and its 11 tests pass.

Test: Verilator's counters on the reviewed commit, with the tests and with the reset alone.

### L0.5 Six benches have no planted faults

**Right, still open.** The count was right: 14 lists with 600 planted faults. Today there are 17 with 993. The speed bench of the 16 links and the flash end of the compute die still have none.

Test: the lists read as data by a script.

### L0.5 Most circuit files of the flash side have no planted fault

**Right, still open.** It was 44 of 59 files in `rtl/hbf`, today it is 30 of 74 with 20 % of the lines; most of them hold constants, wiring or clock-crossing cells. Logic of its own is left in six: `hbf_adm_rt`, `hbf_blk_core`, `hbf_boot_dat`, `hbf_rd_core`, `hbf_rr` and `hbf_way`. The larger gap is now on the compute die, where 13 of 15 files in `rtl/npu` and 8 of 21 in `rtl/link` have none.

### L0.5 Error correction: only 22 of 36 planted faults have a result

**Right, still open.** Today 35 of 42 have one, and 34 were noticed; the last only costs power. All were made before the last change of the decoder. One run of `python tb/hbf_ecc/mutate.py` settles it.

### L0.5 Read path: only 47 of 57 planted faults have a result

**Right, still open.** The list was written anew and has 60 now; 19 have a result, all noticed, and not on today's files. An older note still said 47 of 47 for today's list; it is corrected. One run of `python tb/hbf/mutate.py` settles it.

### Own: most planted faults have no verdict on today's circuits

**Right, still open.** Of the 993, 161 have a verdict on today's circuits: 91 of the link adapter, 2 of the whole channel, and 68 of the link behind the adapter, which stand only in its [hand-over note](../docs/handover/link.md) and of which 4 were not found. For 392 the verdict belongs to an earlier version of the block, and 440 have none, among them all 90 of the die and all 50 of the memory controller.

Until 26 December our table of rules counted such old records as good. Now it calls a record older unless it carries the check sum of today's circuits, and the overview says the same. What is left is that check sum in the other lists, and machine time.

### L1 Combinations of conditions: 48 % covered, 40 never met

**Right, still open.** The reviewer's list of 252 combinations is not in the repository, so the numbers cannot be counted again. What is certain: there is no common list of combinations that should occur. Four benches demand some for their own subject and fail when one is missing: heat control, start-up, write path, and wear beside reads in the whole channel. The registers, the link and the rest of the whole channel have none. The wanted pairs have to be written down there and counted in every run.

### L4 The die bench replaces channel, link and PHY

**Right, still open.** Three kinds of runs contain the real link at both ends today, and the one with all 16 channels passed on today's files. A run with one real flash channel exists as well. The run in which the real link and the real flash channel stand together (`python tb/hbf_die/run.py whole NCH=2`) has never been built. The PHY is a model in all of them, on purpose.

### L4 Two circuit files are read by no test

**No fault.** `ucie_logphy_syn` and `aou_tpsram_edge` are aids for the synthesis and no part of the chip. All other 204 circuit files are read by at least one bench.

### Own: the complete strip of a channel on the compute die has never been simulated

**Right, still open.** `npu_channel.sv` joins the flash end of a channel with the rest of its strip by 2,516 wires, of which 2,096 carry something. Each half has a bench of its own, but no test contains both. A lint of the file with five kinds of message switched off gives none, so names and widths fit; two exchanged bundles of the same width would not be noticed.

### L4 Seven of eight parts of the chip have no circuits

**Right, still open.** Missing are the top of the compute die, the on-chip network, the control processor, the sum across both dies, the paging of keys and values, clock, reset and test, and the interface to the host. Our overviews named only the network, the processor and the general attention tiles, the rest stood in the plan alone ([soc.md](../docs/design/soc.md)). [HANDOVER.md](../HANDOVER.md) lists all of them now. No whole step of a model has ever run in circuits; its speed is calculated.

### L6 No requirement has a complete, clean verification

**Right, still open.** Of the 43 requirements that the design has to meet, 13 are complete today: each of their statements has a test that would notice a breach, and it passed on today's files. At four points the circuit does something else than the specification says, on purpose: it ignores the end mark of a write whose length does not fit, a hit waits behind an older command of its port, nobody senses a page again because of many corrected errors, and a write may overtake an older read of the same page. That was [decided on 25 December](../docs/design/hbf_die_errata.md); our [table](../docs/hbf_spec_coverage.md) still called some of them undecided and says it now. Two requirements count as failed until [NEW-RD-1](#new-rd-1-a-page-moves-to-another-block-while-its-read-is-being-repeated) is repaired. 13 statements have no test: 8 concern parts that are not built or data that a maker has to publish, 5 are waiting for one.

### Own: our table called 46 tested statements outdated by mistake

**Right, repaired on 26 December.** The script overlooked a switch with which the register bench reads three more circuit files. Instead of 202 of the 326 statements 248 were tested on today's files, and instead of 4 requirements 10 were complete.

Test: `python tb/hbf_csr/run.py stale` no longer names these runs; `python ontology/coverage.py --check`.

### Own: the list of statements did not know some newer tests

**Right, repaired on 26 December.** For nine statements a test existed that the list did not name: `always_on_786`, `batch_2241`, `power_up_3557`, `read_sizes_2205`, `read_sizes_616`, `batch_2240_2`, `resets_3527`, `nand_init_3088` and `channels_554`. They are linked now, each after a look at whether the test would notice a breach. One statement had been written the wrong way round: READY does not wait for the links, as decided on 25 December, and the test shows exactly this. 179 of the 409 tests of the base die's benches are still named by no statement. (First counted as 155 of 381: that count looked for the name of the function alone and missed 28 tests of the start-up bench.) That hides no fault, but nobody has gone through all of them.

Test: the nine new `[[added]]` entries in `ontology/hbf_requirements.toml`; `python ontology/coverage.py --check`.

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| L0.2 A branch of the block management was never reached | 1.9 | The test page_0_refused takes it 18 times |
| L0.5 Link adapter: the record shows 42 of 47 faults found | first answers, section 7 | 91 planted, 91 found, on today's circuits and bench |
| L4 Eleven circuit files differ between two copies | first answers, section 7 | The folder `wip/expert_engine` is gone since 25 December, 23:24 UTC; the functions of both sides stand in `rtl` |
| L4 Eight files of the write path have no bench | 1.4 | `tb/hbf_wr`: 46 of 46 on today's files |
| L4 A test file named in the die bench is missing | first answers, section 7 | All eight files exist; a missing one stops the script |
| L6 None of the 50 requirements is linked to a test | 7.1 | 326 statements: 294 with a test that would notice a breach, 19 with a weak one, 13 without. All tests named there exist |

## 8. The whole system

### L2 The whole channel reads 210.6 GB/s at 2 µs

**No fault.** The rate is right and lies above the 192 GB/s that the specification promises. The link packs 24 pieces of 64 bytes into 7 packets of 256 bytes, so 219.4 GB/s of data can arrive. All our speeds are calculated with 192.

Test: read lanes, both ends of the link and the real read path joined in a bench of our own: 219.4 GB/s, 1,024,000 words compared, 0 wrong.

### L2 Remark: read times set to zero make the results optimistic

**No fault.** It is the other way round. The two settings are shorter times for a page on an open word line or in an open block; zero switches this shortcut off, so every page costs the full read time.

Test: `tb/hbf_client`, experts of M4, 3 µs: 163.1 GB/s with zero, 192.0 with 250 and 350 ns.

### L2 Ten times the bit errors halve the read rate

**Right, still open.** The loss is real, but bit errors do not cause it: with ten times as many wrong cells the rate stays the same. The run had a second setting: in 2 of 100 pages the right read voltage had moved, and such a page must be sensed one to three more times. The reader has almost no reserve against waiting. One such page in 1,000 costs about 15 % of the rate, 20 in 1,000 cost 48 %. Our documents said that second reads are left out, but not what they cost; now they do. No maker has published how often they happen. A [study](https://arxiv.org/abs/2611.14776) sets 1 read in 10,000, which would cost M4 at least 1.6 % of its speed (calculated for one channel; the slowest of 64 channels loses more). The repair is a term in the model of a whole step, and a reader that begins at the voltage that last worked for the block.

Test: the joined bench: 219.4 GB/s with ten times the wrong cells, 186.3 with 1 moved page in 1,000, 113.8 with 20. The second checker ran a shorter list of pages without the link, in which more moved pages happened to come (14 further reads in 3,792 pages): 138.8 instead of 192.0 GB/s.

### L2 No bench of ours joins the whole chain

**Right, still open.** The review ran expert units, HBM controller, both ends of the link and the real read path in one simulation, all right; its bench is not in the repository. Our benches replace either the link or the flash side by a model. For this check we joined read lanes, link and read path (3,430,400 words, 0 wrong, also with broken packets on the link), without HBM, attention and expert units. The real read path should become a second flash side in `tb/npu`; its ports are the same as those of the model, so only the list of files changes. HBM controller, its buffer and attention beside them are a new bench.

### L5 The package takes 945 W instead of the claimed 612 W

**No fault.** The sum mixes two ways of running: its 240 W for flash reads belong to the old heat limit, its 118 W for the link are the full speed counted once more for each of the four stacks. We never gave 612 W for this package; the number belongs to one with three flash stacks. For M4 today's model gives 1,427 W at full speed and 384 W at the speed that heat allows for hours, both without the base dies.

Test: recalculated from the power of the layouts and the counted HBM commands.

### Own: the check behind our answer 5.6 did not notice missing standby power

**Right, repaired on 26 December.** `python3 model/package_model.py --check` printed how far the power is off, but only the times decided. Now more than 2 % is an error. The answer also promised the words "at least" beside the power numbers; the design document now says below its table what the sum leaves out.

Test: planted, HBM at rest takes 0 W: 29.2 % off, the check fails. The same holds when writes, reads or whole-block reads take nothing (85 to 88 % off).

### L5 The worst case of 1,038 W exceeds a limit of 1,000 W

**Right, repaired on 26 December.** The 1,000 W are the review's own number; neither the specification nor our documents name a limit for the package. But the doubt was right. At full speed the package takes 1,427 W with M4, and the sum left out the four base dies, 93 to 114 W, without saying so. The largest of all calculated cases was not named either: 1,583 W for M4 with 192 requests of 114,000 tokens, roughly 1.7 kW with the base dies. The design document says all of this now, and that no limit is settled. At the speeds for hours the package stays below 1,000 W: about 420 W with M4 and up to about 920 W with V4.1-Flash, base dies included.

### L5 Read disturb forces 2,861 erases per second

**Right, still open.** The number is right for four stacks at full speed if a block may be read 1 million times. With the 500,000 of the base die it is 5,700, and 1,170 at the speed for hours.

What this costs in speed depends on a part that nobody has built. The rewrites have to be placed into the pauses between the reads. The base die only reports which block is due; the control processor that should place the rewrite is a plan. Placed well, the rewrites cost M4 0.8 % of its speed. Without any plan, M4 falls from 29.8 to 6.7 tokens per second and user or less, V4.1-Flash from 98.1 to 26.2 or less (calculated, `results/whole_step.json`). Our earlier answer 5.2 said that this loses far more; our design documents and the README named the speeds without this condition. They name it now.

The cost in lifetime stood in our documents, but with 100,000 writes per block, while a register of the base die promises only 50,000: 0.7 instead of 1.4 years with M4. The texts name both now. A longer life needs read counters for smaller parts of a block, planned for the second round.

### L5 Flash with four bits per cell lasts 0.53 years

**No fault.** The design assumes one bit per cell: the program time comes from a chip of that kind. Flash with four bits per cell would be worn out within days here. Our documents asked for cells with two states because of the error rate; since 26 December the design document says that the lifetime needs them as well.

### L5 Qwen3.5 and Kimi K3 do not fit the circuits

**Does not concern this design.** That is right and stands in our documents: the circuits have room for 8 experts per token and 512 per layer, and the unit that chooses the experts picks 4, as M4 needs. Kimi K3 also uses another activation function than the circuit has. The model of a whole step gave speeds for both without a warning. Since 26 December it says what is missing when a model has more than 8 choices per token, 512 experts per layer or 128 per flash stack; of the 38 models in its table that concerns nine.

### L5 Fewer steps per second than our headline

**No fault.** The 8.1 steps per second for M4 stand in a table that calls itself an upper limit set by the flash alone. Our model of a whole step gives 7.2, and 1.6 at the speed for hours, both with [planned rewrites](#l5-read-disturb-forces-2861-erases-per-second).

### NO-GO: not ready for a tape-out

**Right, still open.** The repository does not claim otherwise, and the README now says it at the top. All layouts use research kits that no factory can make. Missing are the PHY, the test port with self test, an address map for the number of planes that fits on a flash die, the network and control processors of the compute die, the sum of the results over both compute dies, and whatever places the rewrites of worn blocks. With slow transistors a whole channel reaches 538 MHz instead of 1 GHz.

### Already repaired

| Finding | Earlier answer | Checked on today's circuits |
|---|---|---|
| L2 The rate falls to 163.3 GB/s at 3 µs | 5.3 | The bench stored every expert beginning on the same plane. Stored in the order of reading it is 174.8 GB/s, 2.80 TB/s per stack; the model takes the order into account (113 runs, at most 2.2 % off) |
| L5 The power of HBM at rest is missing | 5.6 | 67.4 W for eight stacks, the review's own value |
| L5 A cache of 256 requests with 256K tokens does not fit | 5.1 | Right for M4: the model limits the requests to what fits, 147 at this length. It fits with V4.1-Flash |
