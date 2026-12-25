> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# HBF base die, second round: test port, self test, repair of the vertical connections

Read first, completely: `common.md` (rules, tools, style), `hbf_die.md` with `hbf_die_errata.md` (its corrections and the coordinator's decisions win), all `notes_hbf_*.md`, then the specification `$S/spec/spec.txt`:
4.1 and 4.4 (l. 544-709), 5.2.4.5 (l. 1698-1756, BIST command), 5.9.2 LOCKOUT (l. 3281-3292), 8.3 to 8.9 (l. 3700-4600). The first round has left these duties out on purpose. The UCIe PHY stays out (the user said so),
and so does everything that needs firmware (8.8) or belongs to the PHY (EXTEST, INT_TRAINING): these instructions behave as BYPASS (note 2 of table 32), the notes say so.
"Vendor specific" and "TBD" in the specification mean: we define it, simply, and write the definition into the notes and the register table.

Two owners, who start only when the first round is finished. They may then change files of the first round where this brief says so, with all old tests passing afterwards.

## Owner `tp`: test port of the die (`rtl/hbf/hbf_1500*.sv`, `tb/hbf_tp`)
1. **IEEE 1500 port** (8.5): pins `wrck wrst_n wsi select_wir capture_wr shift_wr update_wr wso[16]` at `hbf_base_die`. WIR of 14 bits, channel selection by table 29 (single, two halves, four quarters, all), WSO one bit per channel, LSB first, output changes with the falling
   edge of WRCK; WRST_n low: BYPASS, mission mode. The port works without `lclk` and without a link wherever the registers behind it live in the reference clock.
2. Instructions of table 32: BYPASS, HBF_RESET (as BUCR 10 for the selected channels), DEVICE_ID (64 bits: always-on 0x000 and 0x008), TEMPERATURE (9 bits: valid, code), CHANNEL_TEMPERATURE (16 x 9 bits, one per core die; new input `tj_die[16][8]` of the die, `tj` = the largest),
   CHANNEL_DISABLE (the channel is held in reset and no longer counts for READY; new input of `hbf_rst` and `hbf_aon`), ECS_ERROR_LOG (counters of `hbf_log`), HS_REP_CAP, SELF_REP, SELF_REP_RESULTS (owner `bist`), SET/GET_CONFIG_REGISTER, SET/GET_MMIO_REGISTER (third client of `hbf_sbreg`:
   request `tp_*` with the same signals as `ao_*`), GET_DEVICE_INFORMATION, SW_BIST_EXECUTE (starts the self test of owner `bist` in the selected channels), GET_RESULT, GET_STATUS (8 bits: busy, result valid, error).
3. **Direct-access port** (8.3): not supported ("support may vary by product"). What has to be there: DA[12] is looked at, LOCKOUT of table 16 works as the text says (set once, kept over all resets until power is lost), and `da_active` stays 0. Nothing else.
4. Clocks: WRCK, reference clock and every `lclk` are unrelated. Only `hbf_sync*` modules cross. 100 MHz WRCK.
5. Proofs: own Python driver of the port written from 8.5.5 to 8.5.8; every instruction, every channel mode, unknown opcodes, WRST_n in the middle, two updates in a row faster than the register behind can answer, registers read by 1500 and by the sideband at the same time, all of it while 15 channels carry traffic.

## Owner `bist`: self test and repair in the channel (`rtl/hbf/hbf_bist*.sv`, `rtl/hbf/hbf_pins*.sv`, `tb/hbf_bist`)
1. **ADMIN 0x07** (5.2.4.5): AWADDR[15:8] = type, WDATA = parameters. Answer at the start: 0x0 accepted, 0x1 no such type, 0x2 a self test runs already or flash commands are under way. While it runs, flash commands of the host get "temporarily restricted" as with EN = 0. End: vendor registers (result, counters, first
   failing page), EV_JOB, irq. The test port starts the same engine. BUCR and WRST_n end it at once.
   - type 1, vertical connections (item 2);
   - type 2, write, read back, compare a range of blocks (destroys the data; pattern from a seed, erase and program through the normal write path, so that ECC, scrambler, tables and order of pages are in the loop); counts of wrong pages, corrected cells, program and erase failures;
   - type 3, read scan of a range at full rate, nothing is changed: histogram of corrected cells per 64 bytes, lost pages. This is the tool for deciding on refresh.
   The engine is a client in front of `hbf_route`'s flash side; it has no path of its own to the array.
2. **Spare lines for the vertical connections** (4.1 "failure detection and redundancy mapping of TSVs", 4.4): all lines of a core-die channel between `hbf_pins` and the pins 3.1 are cut into groups of 32 with one spare each. Repair by shifting: line i of the group uses TSV i, or i + 1 from the failed one on. The number of the
   failed line per group sits in registers (kept with the tables of `hbf_boot`, applied before OP_RESET at the start). Detection: a test mode over two lines that exist twice; the core die sends back what it has received; walking one, walking zero and a pseudo-random pattern find open, stuck and bridged lines. Result: list of
   failed lines, repaired yes/no, spares left (HS_REP_CAP). Test and repair at every start, on type 1, and on SELF_REP.
   Core-die side: a wrapper around `nand_full` with the counterpart of the shifting, the test mode, and faults to plant (open, stuck at 0 or 1, bridge between neighbours, one weak line that fails 1 bit in 1,000).
   Say how many TSVs that makes per stack and what it costs in area (7 nm synthesis) and delay (one multiplexer per line: is 1 GHz kept?).
3. Proofs: each fault type on each class of line is found and repaired, two faults in one group are reported as not repairable and the channel reports `fatal`; a stack with one failed line in every group runs at the full 192 GB/s per channel; without repair the same faults show up as corrected cells or as wrong commands (so the
   test sees something); types 2 and 3 against the counters of the NAND model; stop, reset and link loss in the middle of a self test.

Results as for the first round: notes `docs/notes/notes_hbf_tp.md`, `notes_hbf_bist.md`, results `results/hbf_{tp,bist}_*.json`, planted bugs, synthesis, list of RAMs and macros.
