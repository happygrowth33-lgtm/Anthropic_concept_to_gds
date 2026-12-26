# Answers to the outside review of 25 December 2026

Another agent reviewed commit 7d29c18 and wrote down its findings in [2026-12-25_redteam.md](2026-12-25_redteam.md) ([pull request 1](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/pull/1), merged on 26 December). The owner of each block judged them on the circuit and repeated the reviewer's stimulus wherever there was one. The numbers are those of the review; findings with several points are answered one by one.

| | Answers |
|---|---|
| Right, repaired after the review | 34 |
| Right for commit 7d29c18, already repaired when the review arrived | 20 |
| Right, still open | 2 |
| No fault | 3 |
| **Together** | **59** |

"Right" also stands where only a part of a finding holds; the text then says which part does not. "Planted" means that the old fault was put back into the circuit and the test named had to find it.

## 1. Base die: wrong or lost data

### 1.1 An exchange of zones changes what older reads get

**Right for commit 7d29c18, already repaired when the review arrived.** An exchange now stops new flash reads first, waits until none is under way in the router and the read core, exchanges the entries and then lets reads go on. A read taken before the exchange still gets the old zone, one taken later finds both zones blank (status 0x7).

Test: `tb/hbf_top` zones_under_reads (your stimulus, with the exchange 1 to 3,100 cycles after the read), exchange_cut_short, admin_beside_reads; `tb/hbf_csr` exchange_waits_for_reads. Old state planted in both benches.

### 1.2 Marks of an earlier page are still set in a new one

**Right for commit 7d29c18, already repaired when the review arrived.** Every new page now starts with all marks cleared, and its first beat writes all 64 of them. Nothing from an earlier page, or from the time before a reset, can show.

Test: `tb/hbf_wr` warm_reset (your stimulus on all 64 places, three resets), look, storm_reads.

### 1.3 The die believes its tables although the supplies were gone

**Right for commit 7d29c18, already repaired when the review arrived.** The note that the tables are valid is now taken over only while the host's word stands and the die is not held in reset. Neither a withdrawn VOLT_OK nor a dip of the supplies of one cycle can set it again.

Test: `tb/hbf_die` rst/test_rst_tables, review/test_review_100mhz, func/test_power_down. Planted: tables believed after the word was taken back, after a loss of power, and after a short dip.

### 1.4 The time limit for a page hits the page beside it, so every write fails

**Right for commit 7d29c18, already repaired when the review arrived.** The place of a page and its age now go through the same number of register stages.

Test: `tb/hbf_wr` late, rounds, late_long. Old state planted and caught.

### 1.5 A retired block still answers from the page buffers

**Right, repaired after the review.** When the block management answers "retired", the page buffers now drop that block before the host gets its answer. This holds at the opening of a page and while one is being programmed.

Test: `tb/hbf_wr` gone_block and storm_worn, both new. Old state planted.

### 1.6 Half a copy of an orderly stop can be believed later

**Right, repaired after the review.** A copy written at a stop now counts as the newest as soon as its last page has been tried, even if that page fails. Before the channel runs again, a newer copy must be written, otherwise the start ends as an error. A search through all orders of failures, power losses and resets found two more cases of this kind; they are repaired as well. Later tests of a whole channel with planes that do not answer found two further faults of the start-up (no way back after a start at which all table planes were silent, and a start that takes too long); both are repaired. One case is left for the second round and needs three faults at once: see section 7 of REVIEW.md.

Test: `tb/hbf_boot` half_a_stop and damaged_newest (8 scenes each, new); `tb/hbf_boot/protocol.py` for the search. Nine planted faults.

### 1.7 The last pair of table blocks is written over its newest copy

**Right for commit 7d29c18, already repaired when the review arrived.** The last pair of table blocks is now written on the plane that does not hold the newest copy, whatever its number. With a single plane left, it is not overwritten as long as an older copy of a stop could be believed instead.

Test: `tb/hbf_boot` last_pair (48 losses of power). Old state planted.

### 1.8 A warm reset forgets failed table blocks and erase counts

**Right, repaired after the review.** Right for the failed table blocks and the erase counts: both now survive a warm reset, and only a cold start clears them. The third point is no fault. The flag `undone` has to survive the reset; otherwise a cold start that is interrupted would be reported as a warm one, and the host would never hear that its data are gone. The reset proposed for it is one of our planted faults.

Test: `tb/hbf_boot` reset_forgets_nothing (new), reset_before_run. Four planted faults.

### 1.9 A block that refuses page 0 for a moment stays marked as failed

**No fault.** The behavior is as described, but intended. `failed` means "page 0 has to come again", and the next accepted page 0 clears it. Until then the old contents can be read. With the proposed change, page 1 of the refused contents would land behind the old page 0 with a good status, and the repeated page 0 would then erase it.

Test: `tb/hbf_blk` page_0_refused (new), write_path_out_of_order. The proposed change is planted as a fault, for both reasons of the refusal, and caught.

### 1.10 Two lost pages in one block at the same time are counted wrongly

**Right for commit 7d29c18, already repaired when the review arrived.** Lost pages now go through a list to the engine, which counts them one by one. A read never gives a block up any more; a weak block is given up once, at its next page 0.

Test: `tb/hbf_blk` two_lost_pages (your stimulus, 1 to 4 cycles apart), lost_once_more, lost_pages_all_at_once. Three planted faults.

### 1.11 A lowered read limit is not noticed

**Right for commit 7d29c18, already repaired when the review arrived.** A count above the limit is now reported again with every 64th read, and at the end of its scale the counter goes round within its last 64 values. A lowered limit, a report that found the list full and a full counter therefore all show within 64 reads. With your stimulus (5 reads, limit 1, 3 reads more) the status is still 0x0 three times; that is intended, because a report with every read would take up to a quarter of the engine's time.

Test: `tb/hbf_blk` limit_lowered (new), counters, reported_at_the_end_of_the_scale. Planted: reported only once.

### 1.12 Two old answers come out behind a flush

**Right, repaired after the review.** A flush now ends only when the output queues are empty too. The second remark is no fault: a command sent in the same cycle as the flush is counted from the next cycle on, so the flush waits for it and drops its answer.

Test: `tb/hbf_csr` route/flush_behind_the_last_answer (new). Two planted faults.

### 1.13 Settings of the read path change while a page is being filled

**Right, repaired after the review.** The settings now change only when nothing is under way in the read core either, and an assertion watches this. We could not produce wrong data with the old wiring: a command is answered only when its page is complete.

Test: `tb/hbf_top` settings_beside_reads (new), assertion `a_cfg`. The planted fault runs with the final files.

### 1.14a Address window of the block states at 16,384 blocks

**Right for commit 7d29c18, already repaired when the review arrived.** 16,384 blocks (`PL_LG=8` with `LB_W=6`) is not a size of this channel. The specification gives a channel 32 GiB, which is 8,192 blocks, and the window has room for them. A wrong size now stops the build instead of being accepted without a word.

Test: `python tb/hbf_csr/run.py sizes` (new): four wrong sizes refused, three right ones pass.

### 1.14b The log cuts block numbers above 13 bits

**Right for commit 7d29c18, already repaired when the review arrived.** 13 bits are enough for the 8,192 blocks of the largest channel. A larger channel stops the build with a message.

Test: `python tb/hbf_csr/run.py sizes` (new).

### 1.15 Releasing a block without contents

**Right for commit 7d29c18, already repaired when the review arrived.** A block without contents that is released now stays marked as empty. Our own test had found the same fault. The failures you counted in `results/hbf_blk_tests.json` belong to runs on older files.

Test: `tb/hbf_blk` jobs. Old state planted, and caught with the message from your report.

## 2. Base die: standstill, heat, resets and the specification

### 2.1 Refused reads and a heat shutdown block each other

**Right, repaired after the review.** Reproduced with your numbers. In severe heat, the ports of the read core closed while the router stood there with a command that it must not take back. The read core now always takes a command and refuses it with 0x9. The stop ends, the tables are saved, and the next start loads them.

Test: `tb/hbf` throttle_severe (your ten refused reads), `tb/hbf_top` refused_then_shutdown (new). Two planted faults.

### 2.2 All ports stay closed in severe throttling

**No fault.** The specification asks for exactly this (9.2, lines 4679 to 4684): commands under way are completed, then the ready signals go low "until CATTRIP signal goes low", and the host gets no credits until severe throttling ends. The ports open again one cycle after that; your stimulus kept the temperature at 102.5 °C for good. The host still reaches all registers over the sideband, and CATTRIP is a pin.

Test: `tb/hbf_csr` route/severe, `tb/hbf_top` heat and refused_then_shutdown.

### 2.3 One waiting loan stops the writes of all 128 planes

**Right for commit 7d29c18, already repaired when the review arrived.** A loan is now chosen only when its plane is free. Until then nothing new begins on that plane, and all the others go on.

Test: `tb/hbf_wr` lend_busy (a loan waits 30 µs for its plane, 45 and 56 pages are written on others meanwhile), jobs, storm_faults. Old state planted.

### 2.4 CATTRIP falls when the heat shutdown begins

**Right for commit 7d29c18, already repaired when the review arrived.** CATTRIP is low only until the first start after a reset, as section 7.4 asks. After that it stays high in severe throttling and in the shutdown.

Test: `tb/hbf_boot` therm/states and cattrip_stays; `tb/hbf_top` heat, refused_then_shutdown. Old state planted.

### 2.5 A throttling period of 0 stops the control

**Right, repaired after the review.** A period of 0 went round to the longest possible one and stopped the control for 16.8 ms, longer than the stack needs from the light to the severe limit (corrected on 26 December; this said 4.3 s). It now counts as 1. A period that is made shorter than the time already counted takes effect at once.

Test: `tb/hbf_boot` therm/periods (new, ten periods from 0 to 1,000). Old state planted.

### 2.6 The reset register keeps a value written without the key

**No fault.** The specification (lines 3111 to 3121) lets only the key field read as 0; the type of reset is an ordinary register field. A write without the key changes that field and starts nothing, and a reset always takes the type that was written together with the key. Our own note R13 had put this too briefly and is corrected.

Test: `tb/hbf_csr` regs/every_bit, cmd/reset_command.

### 2.7 Addresses inside a 64-byte beat are rounded down without a word

**Right, repaired after the review.** The low address bits were dropped without a word, for reads and writes. Such a command now gets 0x3 at every beat, and nothing is read or collected.

Test: `tb/hbf` codes; `tb/hbf_top` read_codes and write_codes (each of the six bits); `tb/hbf_wr` fields. Old state planted.

### 2.8 Kind of reset across clocks, and a second reset too many

**Partly right, repaired after the review.** A second reset request during the answer time gave two resets, the second one after the host was back at work. It is now served by the reset under way, and a stronger type takes over with its own answer time. The skew between the two bits of the type is no fault: the type stands still from the moment the request rises, and it is read a cycle after the edge has been seen. All benches delay every synchronized bit at random, and a planted fault shows that they would notice.

Test: `tb/hbf_die` rst/test_rst_pairs and func/test_second_bucr (new), review/test_review_200mhz and _100mhz.

### 2.9a Handshake of the link interface is cut short

**Right, repaired after the review.** The handshake for the receiver now stays until the link layer has answered. Three neighboring signals (`pl_clk_req`, `pl_wake_ack`, `pl_inband_pres`) had the same gap, which the review does not name; they are closed as well.

Test: `tb/hbf_die` parts/test_parts_fdi_core and test_parts_fdi_slow (new, 468 cases each: the adapter is cut off in every single cycle of a start). Five planted faults.

### 2.9b A flush waits for a command that nobody takes

**Partly right, repaired after the review.** A flush no longer waits for a command that the block management has not taken. A command that has been taken completely is still carried out to its end although the link is gone, as every write is: stopping in the middle would leave the host with a list of which it cannot know how much was done.

Test: `tb/hbf_csr` cmd/link_lost_before_a_job_is_taken (new). Two planted faults.

### 2.9c The first reset after power-up forgets LOCKOUT and the log

**Right, repaired after the review.** This is wider than described: the first reset after every power-up lost LOCKOUT, the log and the temperature flag. The marks are now cleared only before the channel has run for 128 of its cycles for the first time.

Test: `tb/hbf_die` rst/test_rst_marks and real/test_real_marks (new), `tb/hbf_top` reset_before_ready. Planted fault.

### 2.9d Four signals between clock and reset areas

**Right, repaired after the review.** Four points. The raw shutdown signal and the link state could do no harm, because every reset of the channel resets the adapter too; both now go through the gate of the channel all the same. The false events from three separate synchronizers are repaired. A reset of type 00 without waiting for traffic is no fault: by sections 7.3 and 5.9.2.5 it resets only PHY and adapter, and the host stops its traffic first.

Test: `tb/hbf_die/cdc.py` (3,867 flip-flops, no crossing without a method, 17 of 17 planted holes found); func/test_heat, test_bucr, test_random; stack/test_link_bucr.

## 3. Link and die-to-die adapter

### 3.1a An acknowledgement with the number 0 releases flits

**Right, repaired after the review.** The distance of number 0 was calculated like that of 255, so it released three flits that nobody had confirmed. An acknowledgement with the number 0 now says nothing and is counted as an error. Our reference model had the same gap.

Test: `tb/ucie/adapter` number_zero (your stimulus), false_numbers. Planted fault.

### 3.1b A flit that calls itself number 0

**Right, repaired after the review.** A plain flit that calls itself 0 is now treated like one with a wrong checksum: dropped, requested again at once, and counted. A flit whose own number is right but that acknowledges number 0 is still taken; only its acknowledgement does not count.

Test: `tb/ucie/adapter` number_zero. Two planted faults.

### 3.2a Sideband packets are cut by an unchecked opcode (adapter)

**Partly right, repaired after the review.** The credits are no fault: the bit flips on the wire, and the PHY behind it cuts the packets by the same received opcode, so both sides count alike. Data taken for a message was a real fault: nothing behind a header with wrong parity is believed any more until the order is certain again. What is dropped is counted, its credit is returned, and the sender repeats it.

Test: `tb/ucie/adapter` data_as_message, sideband_bits (each bit of each message wrong once), sideband_losses, garbled_capabilities. Four planted faults.

### 3.2b Sideband packets are cut by an unchecked opcode (die)

**Right, repaired after the review.** The same rule as in 3.2a now holds in the multiplexer of the die. Small numbers that are written can look like headers for a long time; the NPU end therefore sends one message without data after an access that got no answer, and the order is restored.

Test: `tb/hbf_die` parts/test_parts_sideband (new, 1,043 cases), func/test_sideband_packets, test_sideband_errors, test_sideband_order. Five planted faults.

### 3.3 An old answer opens the link too early

**Right for commit 7d29c18, already repaired when the review arrived.** An answer that arrives while the interface to the PHY is not active is now ignored. Our review of the base die had found the same.

Test: `tb/ucie/adapter` old_answer (your stimulus), late_answer, lost_request, retrain_and_losses. Planted fault.

### 3.4 Software can hide the loss of the link

**Right, repaired after the review.** Both ends now find the loss of the link in the link state itself and report it within four cycles. Software can read the mask register but no longer write it.

Test: `tb/link` link_lost (four link states, masks written before), bring_up. Three planted faults.

### 3.5 A page written as 64 single writes stops after 32

**Right, repaired after the review.** The new device end of the link has no limit on open writes, so all 64 single writes of a page arrive before the first answer. The lists with 32 entries in the open core hold requests back only if software switches on a certain check; software can no longer write these registers.

Test: `tb/link` page_in_single_writes (new), many_open_writes. Planted: no more than 32 open writes.

### 3.6 One lost message leaves a direction without protection

**Right, repaired after the review.** The link now waits for that message and requests it again. Only 4 ms after the partner's capabilities have arrived does it take the partner for one of another make. The checksum was never wrong in this state; what was missing was the protection against lost and doubled flits.

Test: `tb/ucie/adapter` vendor_message_lost. Five planted faults.

### 3.7 The repeat timer fires twice

**Right for commit 7d29c18, already repaired when the review arrived.** The timer is now set back in the cycle in which it fires. No flit was ever wrong; a repeat was started and counted twice. A formal proof then found one more case, a request for a repeat in the last cycle before the timer fires; it is repaired and proven too. We do not take over your stricter rule, never two repeats in a row, because a request that comes in between may start one.

Test: `tb/ucie/adapter` last_flits, timer_starts_once, nak_at_the_time_out. Two planted faults.

## 4. NPU and HBM controller

### 4.1 Reading back from HBM a word that is still on its way there

**Right for commit 7d29c18, already repaired when the review arrived.** When the read-back of a group from HBM begins, only the last word of the group can still stand at the write port. The circuit remembers this and holds the last read back until that word has gone. The rule looks at the port and not at the state of the stream, so it covers all three cases you name, and an assertion compares the two addresses in every simulation. With your stimulus the old file gives 68 wrong words in 200 groups, the present one none; the speed is the same.

Test: `tb/stage/run.sh`: your stimulus, 40 random runs, and 6 runs in front of the real HBM controller. Planted in `tb/mutate.py`: "word read back before it is written".

### 4.2 One failed page after another waits its full time

**Right, repaired after the review.** All waiting pages are now given up in the same round. Your six pages end after 1.2 µs instead of 3.3 µs, 100 pages after 15 µs instead of 893 µs. Our first repair (commit 63fb02e) cured this case and opened another one: a page that answers "try again" and "not now" in turns was asked for without end. Now only the end of a page starts the long wait again.

Test: `tb/stage/lane.sh` with modes 0, 1 and 4; `tb/run.py channel`, 12 of 12. Four planted faults, all found.

### 4.3 Two events at once for one page

**Right, repaired after the review.** A page now gets exactly one verdict, that of its worst beat: lost, later, try again, good. Only a good page can ask for a refresh.

Test: `tb/stage/lane.sh` with modes 2 and 3: no error in 10,200 pages with a random status on every beat; the old file had 43 in 300. Planted: a page lost and to be refreshed at once.

### 4.4 A page with mixed answers is given up too early

**Right, repaired after the review.** "Not now" goes before "try again": the whole page waits, begins again at the first read level and keeps all its seven tries. If its block never comes free, the page is given up after the waiting time with the real status 0x9, not with 0x4 after 4.6 µs.

Test: `tb/stage/lane.sh` with modes 2, 3 and 4. Planted: "try again" before "not now".

### 4.5 Registers without reset in the HBM controller

**Right, repaired after the review.** In a simulation with unknown start values the netlist never answered a request, because the first row command had unknown bits; with a reset only in `hbm_rows.sv`, the first column command had them. Both files are repaired: no control output is unknown, and all 84 requests are answered by cycle 355. In a real chip only the two registers in `hbm_rows.sv` could do harm, until each stream has opened its first row.

Test: `tb/hbm/x_start.py` (netlist with unknown start values), `tb/hbm/test_ctrl.py` reset_forgets_everything.

## 5. Architecture model: capacity, speed and power

### 5.1 554 GB of key/value cache are missing

**Right for commit 7d29c18, already repaired when the review arrived.** The part of M4's key/value cache that HBM cannot hold stood nowhere. It is counted since commit 3d981e5: 5.12 GB per request at 294K tokens, 655 GB for 128 requests. Together with the weights, that fills 2,182 of the 2,199 GB of four stacks. Your fill of 94.7 % leaves out the spare blocks. 192 requests need six stacks. Reading the cache is in the step, and since the evening of 25 December the writing of new cache blocks as well.

Test: `python3 model/package_model.py --check`

### 5.2 Rewrites for read disturb are not in the model

**Right, still open.** By our calculation the four stacks together need 2,810 rewrites per second at full speed with 1 million reads per block, and one stack with the 500,000 of the base die 1,406 (corrected on 26 December; this said that one stack needs 2,810). 99.6 % of M4's layers meet at least one. Programming costs more time than erasing, which the finding does not mention. Our new model of a whole step counts them: placed in the gaps between two layers they cost M4 0.8 % of its speed at 294K tokens and 2.4 % at 114K, with the blocks as built (1,024 pages). If nobody plans them, M4 loses far more, 38 to 48 % even with the published block size. So this is a question of scheduling, and no circuit does this scheduling yet. The larger blocks also shorten the life of the flash; read counters for smaller parts of a block come first in the second round.

Test: `python model/whole_step.py --check`, part writes; `docs/step_model.md`.

### 5.3 The check of the model leaves out 45 of 101 runs

**Partly right, repaired after the review.** The check did leave out 45 of 101 runs without saying so; now every stored run is compared. The lower rate at 3 µs was measured correctly, but neither the circuit nor the flash caused it: the test bench had stored every part of the experts beginning on the same plane. Stored in the order in which they are read, the parts come at 174.8 GB/s per channel, which is the limit of 128 planes (2.80 TB/s per stack). The model now knows the order of storage.

Test: `python3 model/package_model.py --check`: 109 runs, none left out, at most 2.2 % off, 0.3 % on average; more than 3 % is an error.

### 5.4 Attention waits for the HBM controller

**Partly right, still open.** The 1,098 to 52,771 cycles are the longest waits of single commands under a load that always keeps 32 blocks waiting, so most of it is their own queue and not a gap in the data. By calculation M4 loses nothing and V4.1-Flash 4 to 9 %. What remains: attention tile, HBM controller and staging ring have never run together in one simulation.

Test: none yet for the three together.

### 5.5 Draft model, dense layers and traffic between the dies

**Partly right, repaired after the review.** "Six to eight times too low" is wrong: M4's draft model computes its seven positions in one pass, so its layers are read once ([report of M4](https://arxiv.org/abs/2612.11484)); only the output matrix was counted for too few positions, 0.8 % of the speed. Right: the traffic between the two compute dies was missing. The 4.16 accepted tokens per step come from a [published simulation](https://arxiv.org/abs/2612.09588); M4's own report measures 4.23 to 4.42. Without a draft model M4 gives 7.6 to 7.8 tokens per second and user, and we now say so.

Test: [our own review of the same day](2026-12-25_own_roofline_review.md); the new model of a whole step counts the traffic between the dies.

### 5.6 Power of HBM at rest and of the FP8 units is missing

**Right for commit 7d29c18, already repaired when the review arrived.** Commit 3d981e5 added 287 W: HBM at rest 67 W, FP8 units 192 W, wires 28 W. Error correction takes only 6 to 8 W. Base die, buffers, network and vector units are still missing; the design document says so below its power table (since 26 December; before, this answer promised it but the document did not say it).

Test: `python3 model/package_model.py --check` (power of the HBM part within 0.6 % of 16 runs; since 26 December, more than 2 % is an error).

## 6. Layout and sign-off

### 6.1 Voltage drop of the FP4 group calculated with 1/741 of its power

**Right, repaired after the review.** The timing model of a row knows no power, so 1.06 mW were analyzed instead of 786.6 mW. Calculated again on the same layout, the drop at the rows is 4.0 mV on VDD and 4.3 mV on VSS instead of 0. The worst place stays as it was (5.1 and 5.4 mV) because it lies in the glue logic. So the method was wrong, but the power grid holds: 10.5 mV together, 1.5 % of 0.70 V. The drop inside a row and in the metal layers above M7 is not in this number. Every block now gets this step with the real power of its macros.

Test: step "drop" of the layout flow; a macro without power is reported and keeps the block open.

### 6.2 Timing sign-off in the slow and fast corners

**Partly right, repaired after the review.** The hold violation of −21.0 ps lies at an input pin, where the real neighbor decides; between registers the reserve is +49.5 ps. The other points hold. Set-up in the slow corner is reported and not met; our target is 1.0 GHz in the typical corner. The hold check in the fast corner used a time from the typical corner, which hid about 60 ps; the constraints now scale it. There was no reserve for uncertainty, variation and load; a second, stricter set now stands beside the first (its values are assumed, the kit gives no statistics). And no comparison followed the routing: now every finished netlist is compared formally with that of the synthesis and with the RTL. Most rule markers came from the vias of an old power grid; the new one has none.

Test: `results/layout.json` (three corners, both sets), formal comparison per block, `results/layout/`.

### 6.3 Floor plan of the base die leaves out memories

**Right for commit 7d29c18, already repaired when the review arrived.** Right for the old plan: seven of its twelve areas were estimates. The new plan takes every box from a circuit whose netlist holds all its memories. The strips did not overlap, only the grid cells drawn around them. The area of the link (`AOU_TOP`) was a guess; our own data path has replaced most of it. Four boxes have not been laid out yet and are therefore not proven. The old plan, its script and its picture have been taken out (`docs/img/src/base_floor.*`).

Test: `flow/plan/channel.md` and the layouts themselves: a block whose memories do not fit its box cannot be placed.

## 7. Evidence and test results

### 7.1.1 "Bit-exact" was proved by a field that does not exist

**Right, repaired after the review.** Right, and worse than described: of 43 wrong inputs that we planted, 40 passed the old builder without an error, because a missing field counted as 0. The bench now writes the number of wrong results into every row, and a missing file, field or unit is an error. The results themselves were exact in every run, because the bench stops at the first difference; only the proof was missing in the file.

Test: `ontology/test_build.py` plants wrong inputs.

### 7.1.2 TFLOPS compared with TB/s

**Right, repaired after the review.** Compute in TFLOPS was compared with a bandwidth in TB/s. The verdict is the same with the right unit.

Test: `ontology/build.py` compares only equal units.

### 7.1.3 No requirement is linked to a test

**Right, repaired after the review.** None of the requirements taken from the HBF specification was linked to a test. We have now read all of its normative statements that concern the base die, 326 of them. 284 have a real test, 26 a weak one, and 16 none. The tables name the test for each line of the specification.

Test: `python ontology/trace.py <line of the specification>`; `docs/hbf_spec_coverage.md`.

### 7.1.4 Missing and outdated reports

**Partly right, repaired after the review.** `results/quick.json` is written by the reviewer's own run, and the text now says so. The 22 failures of `hbf_blk` belong to older versions of the file; the newest runs, 75 of 75 with three seeds, belong to the present one. The headline runs used a model of the flash side, and the text said so; the real read path has a run of its own with M4's experts, at 192.0 GB/s. The rule for the FP4 group limits how many tokens one lot may hold; it does not exclude models with short expert inputs.

Test: `tb/quick.py`, `results/hbf_blk_tests.json`, `results/hbf_m4_channel.json`.

### 7.2 Causes of the failed runs

**Right, repaired after the review.** Seven of the eight causes are right. The faults in the circuits (1.4, 1.11, 1.12) and the two mistakes in the benches of `hbf_boot` are repaired. The eighth, `heat`, is no fault of the circuit: see 2.2.

Test: newest rows of `tb/hbf_top`, `tb/hbf_boot` and `tb/hbf_die`.

### A13 Write tests of the whole channel: 0 of 12

**Right for commit 7d29c18, already repaired when the review arrived.** One cause for all twelve: finding 1.4.

Test: all tests of `tb/hbf_top` that write.

### A14 Eight tests with a stand-in for the write path

**Right for commit 7d29c18, already repaired when the review arrived.** The stand-in for the write path is gone. The eight tests now run with the real parts.

Test: `tb/hbf_top`

### A15 The test `heat` hangs

**Right, repaired after the review.** The old test sent commands that nothing can take in severe heat, and waited for their answers. Behind it stood the standstill of 2.1, which is repaired.

Test: `tb/hbf_top` heat, refused_then_shutdown.
