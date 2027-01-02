# Rules against everything that repeats them

Written by `rules/check.py`. What the words mean stands at the top of that file, the rules are in `rules/*.toml`.

## hbf

| Rule | Kind | Value or meaning | RTL | Bench | Model | Documents | Layout | Test result |
|---|---|---|---|---|---|---|---|---|
| `channels` | const | 16 : A stack has 16 host channels, each with a UCIe module of its own. | ok | ok | ok | ok | - | older |
| `channel_rate` | const | 192 GB/s: One channel carries 192 GB/s of data in speed grade 3. | - | ok | ok | ok | - | older |
| `stack_rate` | const | 3.072 TB/s: A stack in speed grade 3 carries 3.072 TB/s. | - | - | ok | ok | - | older |
| `stack_rate_low` | const | 0.384 TB/s: A stack in speed grade 1 (8 GT/s) carries 0.384 TB/s. | - | - | ok | ok | - | - |
| `stack_rate_mid` | const | 1.536 TB/s: A stack in speed grade 2 (16 GT/s) carries 1.536 TB/s. | - | - | ok | ok | - | - |
| `stack_bytes` | const | 0x8000000000 bytes: A stack holds 512 GiB. | ok | ok | ok | ok | - | - |
| `page_bytes` | const | 4096 bytes: A page, the unit of every write and of the longest burst, has 4,096 bytes. | ok | ok | ok | ok | - | older |
| `id_bits` | const | 14 : AXI IDs have 14 bits at the host's side of the base die. | ok | ok | - | - | - | older |
| `address_bits` | const | 36 : AXI addresses have 36 bits. | ok | - | - | - | - | - |
| `user_bits` | const | 9 : All AXI user signals have 9 bits. | ok | - | - | - | - | - |
| `resp_bits` | const | 3 : RRESP and BRESP have 3 bits. | ok | - | - | - | - | - |
| `planes` | const | 128 : A channel has 128 planes: at a read time of 2 us this fills the link. | ok | ok | - | ok | - | older |
| `block_pages` | const | 1024 : A block has 1,024 pages (4 MiB). | ok | ok | ok | ok | - | - |
| `plane_blocks` | const | 64 : The host sees 64 blocks of each plane. | ok | ok | - | - | - | - |
| `spare_blocks` | const | 4 : Every plane has 4 spare blocks. | ok | ok | - | - | - | older |
| `zone_blocks` | const | 2 : A zone has two blocks of every plane, 1 GiB. | ok | - | - | - | - | - |
| `zones` | const | 32 : A channel has 32 zones, one for each bit of the bitmap of a Secure Erase. | ok | - | - | - | - | ok |
| `page_address_bits` | const | 23 : A page of a channel has a number of 23 bits: page of the block, block, plane. | ok | - | - | - | - | older |
| `pending_units` | const | 64 : A channel takes 64 writes of 4 KiB at a time; the 65th gets status 0x4. | ok | - | - | - | - | older |
| `nand_read_time` | const | 2000 ns: The base configuration reads a page of the array in 2 us (assumption). | - | ok | - | ok | - | - |
| `nand_program_time` | const | 75,000 ns: A page is programmed in 75 us (assumption). | - | ok | - | ok | - | not run |
| `nand_erase_time` | const | 3,000,000 ns: A block is erased in 3 ms (assumption). | - | ok | - | ok | - | - |
| `nand_start_time` | const | 100,000 ns: The core dies are ready 100 us after power-up (assumption). | - | ok | - | - | - | - |
| `nand_reset_time` | const | 10000 ns: The core dies are ready 10 us after a RESET command (assumption). | - | ok | - | - | - | - |
| `read_limit` | const | 500,000 reads: After 500,000 reads a block should be written again. | ok | ok | ok | ok | - | ok |
| `rated_cycles` | const | 50000 cycles: A block stands 50,000 programs and erases. | ok | - | **differs** | **differs** | - | - |
| `read_energy` | const | 8 pJ/bit: Reading takes 8 pJ per bit. | - | ok | ok | ok | - | - |
| `heat_rate` | const | 0.6 TB/s: For hours a stack of 16 dies may be read at 0.6 TB/s: the hottest place of its flash then has 85 C, with liquid of 35 C and 8 pJ per bit. | - | - | ok | ok | - | - |
| `heat_rate_calculated` | limit | The speed for hours is the one that model/heat.py has calculated. | - | - | - | - | - | ok |
| `ecc_corrects` | const | 6 : The code corrects up to 6 wrong cells in the code word of 64 bytes. | ok | ok | - | ok | - | not run |
| `ecc_word_cells` | const | 576 : A code word takes 576 cells: 512 of data, 60 of the code, 1 parity, 3 that are 0. | ok | - | - | ok | - | - |
| `ecc_field` | const | 1033 : The code works in the field of 2^10 elements with the polynomial x^10 + x^3 + 1. | ok | ok | - | - | - | - |
| `ecc_erased_zeros` | const | 8 : A word with at most 8 cells that are 0 counts as erased. | ok | ok | - | - | - | not run |
| `reads_under_way` | const | 64 : The link hands on 64 reads of each port at a time. | ok | - | - | - | - | - |
| `writes_under_way` | const | 128 : The base die builds its link for 128 writes of a port that are under way; a page in 64 single writes needs 64 of them. | ok | - | - | - | - | older |
| `read_waits_for_write` | const | 256 cycles: A read waits 256 cycles for an older write to its page at the same port, then it is answered with 0xA. | ok | - | - | - | - | ok |
| `admin_id` | const | 16383 : The AXI ID kept for ADMIN commands has all bits set. | ok | ok | - | - | - | ok |
| `reset_key` | const | 0x484246 : Only a write of 0x484246 ("HBF") to BUCR[31:8] starts a reset. | ok | ok | - | - | - | older |
| `stop_time_limit` | const | 5 ms: A reset or a loss of power waits at most 5 ms for the tables to be saved. | ok | - | - | - | - | ok |
| `reset_pulse` | const | 21 cycles: A pulse at RESETBD_n counts from 21 cycles of the reference clock on (105 ns at 200 MHz). | ok | ok | - | - | - | ok |
| `always_on_clock` | const | 200 MHz: The always-on part counts its times at 200 MHz; at a slower reference clock they get longer, never shorter. | ok | - | - | ok | - | ok |
| `sideband_credits` | const | 4 : Each side of the sideband may have 4 requests under way. | ok | - | - | - | - | - |
| `read_counter_bits` | const | 20 : The reads of a physical block are counted in 20 bits. | ok | ok | - | - | - | - |
| `wear_counter_bits` | const | 16 : The erase cycles of a physical block are counted in 16 bits. | ok | ok | - | - | - | - |
| `physical_block_bits` | const | 7 : A physical block of a plane has a number of 7 bits. | ok | ok | - | - | - | - |
| `table_magic` | const | 0x48424654 : A saved copy of the tables begins with "HBFT". | ok | ok | - | - | - | - |
| `table_version` | const | 1 : The form of the saved tables has version 1. | ok | ok | - | - | - | - |
| `table_planes` | const | 8 : The saved tables lie in 8 planes, each with a block of its own for them. | **differs** | - | - | - | - | - |
| `lookup_delay` | const | 1 cycles: The block table answers a read exactly 1 cycle after the question. | ok | - | - | - | - | - |
| `lookup_delay_at_the_pins` | const | 4 cycles: At the pins of the read path and of the write path the answers of the look-ups stand exactly 4 cycles after the question. | ok | - | - | - | - | - |
| `place_delay` | const | 2 cycles: The block table tells the physical block of a page exactly 2 cycles after the question of the command bus. | ok | - | - | - | - | - |
| `command_type` | code | AxUSER[1:0] says what a command is for; the answer repeats it in xUSER[1:0]. | ok | ok | - | - | - | ok |
| `read_status` | code | RUSER[5:2] tells how a read ended. | ok | ok | - | - | - | older |
| `read_info` | code | RUSER[8:6] says more: too many reads or poor health with 0x4 and 0x5, what is retired with 0x8, 1 with 0x9. | ok | - | - | - | - | ok |
| `refusal_info` | code | Status 0x2 of a read and 0xD of a write say in the info why flash is closed. | ok | - | - | - | - | ok |
| `write_status` | code | BUSER[8:2] tells how a write ended: status + 16 x info. | ok | ok | - | - | - | older |
| `axi_resp` | code | xRESP is 2 (SLVERR) with every status that brings no valid data, 0 with 0x0 and 0x5. | ok | - | - | - | - | ok |
| `admin_opcode` | code | AxADDR[7:0] of an ADMIN command is its opcode; 256 is added here for the commands on the write channel. | ok | - | - | - | - | ok |
| `admin_answer` | code | What the ADMIN commands answer: status + 16 x info; 1 to 3 as the text of each command says, 0x4 with an info of ours. | ok | ok | - | - | - | ok |
| `sideband_answer` | code | Status of a completion on the sideband. | ok | ok | - | - | - | older |
| `fdi_state` | code | The states that the adapter shows to the protocol layer. | ok | ok | - | - | - | older |
| `flash_command` | code | Commands to the core dies. | ok | ok | - | - | - | older |
| `table_request` | code | What the write path asks the block table. | ok | ok | - | - | - | ok |
| `table_job` | code | Jobs of the block table. | ok | ok | - | - | - | ok |
| `block_state` | code | State of a physical block in the tables. | ok | ok | - | - | - | - |
| `event_kind` | code | Kinds of events in the error log; the same numbers are the causes 1 to 10 of the interrupt. | ok | ok | - | - | - | ok |
| `interrupt_cause` | code | Bits of ISTAT and IMASK. | - | ok | - | - | - | ok |
| `start_kind` | code | How the last start went (STAT.START). | - | ok | - | - | - | older |
| `link_event` | code | Code of an event of kind 8 (link). | ok | - | - | - | - | older |
| `table_event` | code | Code of an event of kind 9 (tables). | ok | ok | - | - | - | not run |
| `reset_cause` | code | Why a channel was last reset (always-on register 0x25C). | ok | - | - | - | - | ok |
| `heat_stage` | code | The four stages of the heat control. | ok | ok | - | - | - | older |
| `blocks_of_a_channel` | range | A channel shows at most 8,192 blocks: PL_LG + LB_W is 13 at most, for the maps of hbf_csr and hbf_log have one bit for each. | ok | - | - | - | - | - |
| `pages_of_a_channel` | range | PL_LG + BLK_LG + LB_W is 23 at most, the bits of a page number. | ok | - | - | - | - | - |
| `planes_of_a_channel` | range | A channel has 16 to 256 planes: PL_LG is 4 to 8. | **differs** | - | - | - | - | - |
| `pages_of_a_block` | range | A block has 8 to 1,024 pages (BLK_LG is 3 to 10), and a copy of the tables fits in one. | **differs** | - | - | - | - | - |
| `spares_of_a_plane` | range | Spare blocks and the one for the tables: fewer than the blocks that the host sees, and all together at most 128 of a plane. | ok | - | - | - | - | - |
| `planes_with_tables` | range | Copies of the tables lie on 4 or 8 planes: TP_LG is 2 or 3. | **differs** | - | - | - | - | - |
| `commands_of_the_write_path` | range | hbf_wr_core knows at most 64 commands for each page that waits: CM_LG is UN_LG + 6 at most. | ok | - | - | - | - | - |
| `classes_of_ids` | range | The order of the write answers is kept by at most 14 bits of the ID: it has no more. | ok | - | - | - | - | - |
| `wait_for_a_plane` | range | The write path looks at rd_lat 5 cycles after wr_busy at the earliest. | ok | - | - | - | - | - |
| `reset_needs_the_key` | invariant | Without the key, or with the reserved type 3, a write to BUCR starts nothing. | ok | - | - | - | - | ok |
| `units_stay_in_range` | invariant | The write path is never told to take 0 pages or more than 64. | ok | - | - | - | - | ok |
| `planes_may_always_write` | invariant | The host cannot forbid all programs or all erases: 0 is refused. | ok | - | - | - | - | ok |
| `wear_levelling_known` | invariant | Wear levelling is always one of the two modes that the specification names. | ok | - | - | - | - | ok |
| `lockout_stays` | invariant | LOCKOUT falls only when the power has been off, through every reset. | ok | - | - | - | - | ok |
| `read_settings_stand_still` | invariant | The settings of the read path change only after 16 cycles in a row without a flash command under way and with an idle read path. | ok | - | - | - | - | ok |
| `reset_type_stands_still` | invariant | The type of a reset does not change while it is asked for. | ok | - | - | - | - | older |
| `flash_gets_only_flash` | invariant | Only commands of type 00 reach the read and the write path. | ok | - | - | - | - | ok |
| `closed_means_closed` | invariant | While the channel is off or in severe throttling, no new command goes to flash; an offer made before stands until it is taken. | ok | - | - | - | - | ok |
| `read_answers_stand` | invariant | A beat for the host does not change before it is taken, unless the link is lost. | ok | - | - | - | - | ok |
| `write_answers_stand` | invariant | An answer to a write does not change before it is taken, unless the link is lost. | ok | - | - | - | - | ok |
| `flush_ends_empty` | invariant | A flush shows no answers, and it ends only when none from before is left. | ok | - | - | - | - | ok |
| `read_status_known` | invariant | The read path answers only with codes of the table; 0x2 comes from hbf_route alone. | ok | - | - | - | - | ok |
| `read_error_response` | invariant | RRESP is an error exactly when the status is neither 0x0 nor 0x5. | ok | - | - | - | - | ok |
| `write_status_known` | invariant | The write path answers only with codes of the table and with 0xD of our own. | ok | - | - | - | - | older |
| `write_error_response` | invariant | BRESP is an error exactly when the status is not 0x0. | ok | - | - | - | - | older |
| `severe_from_stt` | invariant | At the severe threshold the channel is closed two cycles later. | ok | - | - | - | - | ok |
| `shutdown_at_the_limit` | invariant | At the temperature of THCFG.SHUT the channel shuts down two cycles later. | ok | - | - | - | - | ok |
| `shutdown_is_final` | invariant | Only a reset ends a shutdown; until then the channel stays closed. | ok | - | - | - | - | ok |
| `cattrip_with_severe` | invariant | Once the start is over, CATTRIP is high in severe throttling and in a shutdown, also while the channel stops. | ok | - | - | - | - | not run |
| `cattrip_only_with_severe` | invariant | CATTRIP is low in all other states and before the start is over. | ok | - | - | - | - | ok |
| `cattrip_pin_waits` | invariant | The pin CATTRIP stays low until the start of the stack is over. | ok | - | - | - | - | older |
| `heat_event_stands` | invariant | An event of the heat control does not change before the log has taken it. | ok | - | - | - | - | ok |
| `reads_at_full_rate` | limit | A complete channel reads pages as fast as the link of speed grade 3 may. | - | - | ok | ok | - | older |
| `reads_beside_registers` | limit | Reads of registers and logs do not slow the flash down. | - | - | - | ok | - | older |
| `reads_at_3us` | limit | With a read time of 3 us the planes set the rate, and the circuit takes nothing away from it. | - | - | ok | ok | - | older |
| `stack_rate_over_the_link` | limit | Sixteen modules together carry more than the effective rate of the specification. | - | - | - | ok | - | older |
| `die_through_the_link` | limit | The whole die gives a channel's full rate through its real link. | - | - | - | - | - | older |
| `lost_bits` | limit | At a raw error rate of 7.5 x 10^-5 per cell, fewer than one bit in 10^16 is lost. | - | - | - | - | - | not run |
| `heat_control_holds` | limit | With the values after a reset, the heat control brings the hottest flash back below 85 C and keeps it there, at full demand. | - | - | - | ok | - | ok |
| `heat_control_rate` | limit | The heat control lets through what the cooling allows, not less. | - | - | - | ok | - | ok |
| `ready_in_time` | limit | RDY comes within 500 ms, also when a new device is started for the first time. | - | - | - | - | - | older |
| `scrambler_every_input` | limit | For every plane, page and beat the scrambler turns the same cells, whatever the data are: the pattern of the reference model, checked for all 2^24 inputs. | - | - | - | - | - | ok |
| `ready_with_silent_planes` | limit | A start ends within 500 ms, whatever flash planes do not answer: with RDY, or with BUCFS if no table can be read. The longest start is calculated, the shorter ones are simulated. | - | - | - | - | - | not run |
| `crossings_with_a_method` | limit | Every signal that changes its clock or its reset domain does so in one of the ways agreed. | - | - | - | - | - | ok |
| `results_are_exact` | limit | No wrong result came out of the NPU: the number has to stand in the file, a file without it proves nothing. | - | - | - | - | - | older |
| `clock_typical` | limit | Every laid out block of the base die reaches 1 GHz in the typical corner, the always-on part 200 MHz. | - | - | - | ok | **missing** | - |
| `clock_slow` | limit | Every laid out block of the base die reaches 1 GHz in the slow corner, too. | - | - | - | ok | **missing** | - |
| `clock_always_on` | limit | The always-on part reaches 200 MHz in the slow corner. | - | - | - | - | older | - |
| `hold_typical` | limit | No register of a laid out block catches a value too early in the typical corner. | - | - | - | - | **missing** | - |
| `hold_slow` | limit | No register of a laid out block catches a value too early in the slow corner. | - | - | - | - | **missing** | - |
| `hold_fast` | limit | No register of a laid out block catches a value too early in the fast corner. | - | - | - | - | **missing** | - |
| `no_routing_violations` | limit | The router leaves no violation. | - | - | - | - | older | - |
| `planted_faults_read` | limit | The bench of the read path finds every fault that was planted in it. | - | - | - | - | - | **differs** |
| `planted_faults_write` | limit | The bench of the write path finds every fault that was planted in it. | - | - | - | - | - | older |
| `planted_faults_blocks` | limit | The bench of the block table finds every fault that was planted in it. | - | - | - | - | - | older |
| `planted_faults_control` | limit | The bench of the control block finds every fault that was planted in it. | - | - | - | - | - | older |
| `planted_faults_ecc` | limit | The bench of the error correction finds every fault that was planted in it, except those that change no output and no register. | - | - | - | - | - | older |
| `planted_faults_channel` | limit | The bench of the whole channel finds every fault that was planted where its blocks meet. | - | - | - | - | - | **differs** |
| `planted_faults_die` | limit | The bench of the base die finds every fault that was planted in it. | - | - | - | - | - | **missing** |
| `planted_faults_boot` | limit | The bench of the start finds every fault that was planted in it. | - | - | - | - | - | **differs** |
| `planted_faults_heat` | limit | The bench of the heat control finds every fault that was planted in it. | - | - | - | - | - | ok |
| `levels_in_one_block` | limit | All read levels that the base die tries for one reading of a page are sensed in the same block, also while the page is being rewritten to another one; only then does 0x4 mean that the page cannot be corrected. | - | - | - | - | - | **missing** |
| `reg_buccap` | code | What the channel can do. | ok | ok | - | - | - | ok |
| `reg_vs` | code | Version of the specification: 0.7. | ok | ok | - | - | - | ok |
| `reg_bucc` | code | Settings of the channel. | ok | ok | - | - | - | ok |
| `reg_bucsts` | code | State of the channel; RDY = run, not severe, not shut down. | ok | ok | - | - | - | ok |
| `reg_bucr` | code | Reset of the channel. The key reads as 0 and is not kept; the type is an ordinary field that a write without the key changes, too, but only the key starts a reset. | ok | ok | - | - | - | older |
| `reg_tmon` | code | Heat: light throttling now; CATTRIP was high since power-up. | ok | ok | - | - | - | ok |
| `reg_smemsa` | code | Start of the scratchpad: there is none. | ok | ok | - | - | - | ok |
| `reg_smemsz` | code | Size of the scratchpad: there is none. | ok | ok | - | - | - | ok |
| `reg_fiosa` | code | Flash starts at address 0. | ok | ok | - | - | - | ok |
| `reg_fiosz` | code | A quarter of the channel for each port, in 4 KiB; every port reaches the whole channel. | ok | ok | - | - | - | ok |
| `reg_smsz` | code | The smart log has 128 bytes, format 1. | ok | ok | - | - | - | ok |
| `reg_vstsz` | code | Telemetry: snapshots of 64 bytes, 16 are kept, one every minute. | ok | ok | - | - | - | ok |
| `reg_esz` | code | An entry of the error logs has 16 bytes, format 1. | ok | ok | - | - | - | ok |
| `reg_enc` | code | Entries of the error logs: 32 for the link, 64 for the flash. | ok | ok | - | - | - | ok |
| `reg_tmr0` | code | Time limit for the 64 parts of a 4 KiB write: 1,000 us; value 0: none. | ok | ok | - | - | - | older |
| `reg_tmr1` | code | Regular reads may wait so long for each other; 0: not at all. | ok | ok | - | - | - | older |
| `reg_tmrx` | code | Timers 2 to 15 are not used and read 0. | ok | ok | - | - | - | ok |
| `reg_lockout` | code | Write 1: the direct access port is dead until the power goes; no reset opens it. | ok | ok | - | - | - | ok |
| `reg_maxpec` | code | Rated program and erase cycles of a block: 50,000. | ok | ok | - | - | - | ok |
| `reg_avgpec` | code | Average erase cycles of the blocks in use. | ok | ok | - | - | - | ok |
| `reg_redcap` | code | 1: blocks have been retired. | ok | ok | - | - | - | ok |
| `reg_tttemp` | code | Heat: severe from 100 C, light from 84 C, back to normal below 80 C (60 C + n/2). | ok | ok | - | - | - | ok |
| `reg_vid` | code | Mark and version of the vendor registers. | ok | ok | - | - | - | ok |
| `reg_geo_r1` | code | Core dies of the channel. | ok | ok | - | - | - | ok |
| `reg_geo_r2` | code | Banks (planes) of a core die. | ok | ok | - | - | - | ok |
| `reg_geo_r3` | code | Pages of a block. | ok | ok | - | - | - | ok |
| `reg_geo_r4` | code | Pieces of 64 bytes of a page. | ok | ok | - | - | - | ok |
| `reg_geo_r5` | code | Pages from one page of a block to the next one of it. | ok | ok | - | - | - | ok |
| `reg_maxdlu` | code | Writes of 4 KiB that may be under way. | ok | ok | - | - | - | ok |
| `reg_zones` | code | Zones of the channel. | ok | ok | - | - | - | ok |
| `reg_zonesz` | code | Pages of a zone. | ok | ok | - | - | - | ok |
| `reg_admid` | code | The AXI ID to keep for ADMIN commands. | ok | ok | - | - | - | ok |
| `reg_rdcfg` | code | Reading: retries and the advice to refresh. | ok | ok | - | - | - | ok |
| `reg_blkcfg` | code | Blocks: rewrite beside the old data, limit of lost pages. | ok | ok | - | - | - | ok |
| `reg_rdlim` | code | Reads of a block after which it should be refreshed. | ok | ok | - | - | - | ok |
| `reg_wrcfg` | code | Writing: units under way, planes that program or erase at a time. | ok | ok | - | - | - | older |
| `reg_thcfg` | code | Heat control: both parts of the controller and the temperature of the shutdown. | ok | ok | - | - | - | ok |
| `reg_thper` | code | Cycles between two steps of the heat control. Every value is taken: 0 counts as 1, and below 40 one step follows right behind the other. | ok | ok | - | - | - | ok |
| `reg_thgap` | code | Heat control: smallest and largest gap between two senses. | ok | ok | - | - | - | ok |
| `reg_stat` | code | State of the channel in detail. | ok | ok | - | - | - | ok |
| `reg_temp` | code | Temperature and the share of the full rate that is allowed. | ok | ok | - | - | - | ok |
| `reg_copy` | code | Number of the newest saved copy of the tables. | ok | ok | - | - | - | ok |
| `reg_job` | code | How the jobs in the background go: the answer 0x0 to a Secure Erase only says that it has begun. | ok | ok | - | - | - | ok |
| `reg_pecnow` | code | Most erase cycles that a block has had. | ok | ok | - | - | - | ok |
| `reg_blocks` | code | Blocks out of use. | ok | ok | - | - | - | ok |
| `reg_spare` | code | Spare blocks of the plane that has the fewest. | ok | ok | - | - | - | ok |
| `reg_istat` | code | Causes of the interrupt, see interrupt_cause. | ok | ok | - | - | - | ok |
| `reg_imask` | code | 1: this cause raises the interrupt. | ok | ok | - | - | - | ok |
| `reg_logkind` | code | Kinds of events that go into the error log, one bit each, see event_kind. | ok | ok | - | - | - | ok |
| `reg_ctrl` | code | Write 1: do it once. | ok | ok | - | - | - | ok |
| `reg_nerr` | code | Number of the newest entry of the flash error log. | ok | ok | - | - | - | ok |
| `reg_nlink` | code | Number of the newest entry of the link error log. | ok | ok | - | - | - | ok |
| `reg_nsnap` | code | Number of the newest telemetry snapshot. | ok | ok | - | - | - | ok |
| `reg_nlost` | code | Events that could not be written down. | ok | ok | - | - | - | ok |
| `reg_time` | code | Microseconds since power-up, the lower half. | ok | ok | - | - | - | ok |
| `reg_jobz` | code | Zones for the jobs of CTRL, one bit each. | ok | ok | - | - | - | ok |
| `reg_scratch` | code | For the host, no effect. | ok | ok | - | - | - | ok |
| `reg_id` | code | Device 1; no vendor has been named. | ok | ok | - | - | - | older |
| `reg_sts` | code | What of the channel is ready; the reset value is that of a channel that has started. | ok | ok | - | - | - | older |
| `reg_rid` | code | Revision 1. | ok | ok | - | - | - | older |
| `reg_maddr` | code | Where the host sees the MMIO registers in register packets of the sideband, in whole 4 KiB. | ok | ok | - | - | - | older |
| `reg_pwr` | code | Power management: kept for the host, nothing stands behind it. | ok | ok | - | - | - | older |
| `reg_uconfig` | code | The link runs at up to 32 GT/s and has 4 AXI ports. | ok | ok | - | - | - | older |
| `reg_cap` | code | Three kinds of reset; reads and writes of 64 bytes to 4 KiB; no scratchpad. | ok | ok | - | - | - | older |
| `reg_vpr` | code | Five supplies, described from 0x204 on. | ok | ok | - | - | - | older |
| `reg_vstart` | code | First and last entry of the list of supplies. | ok | ok | - | - | - | older |
| `reg_volt` | code | The supplies VCCE, VCCQ, VCCT, VPPH and VPPL, each as tens, ones, tenths and hundredths of a volt with 8 bits. | ok | ok | - | - | - | older |
| `reg_volt_ok` | code | The host says that the supplies are up; 1 after the start. | ok | ok | - | - | - | older |
| `reg_die` | code | State of the whole die. | ok | ok | - | - | - | older |
| `reg_channels` | code | One bit per channel in each word: started, given up, stopped, tables kept, in reset; the last word has the cause of the last reset. | ok | not run | - | - | - | older |

## link

| Rule | Kind | Value or meaning | RTL | Bench | Model | Documents | Layout | Test result |
|---|---|---|---|---|---|---|---|---|
| `flit_bytes` | const | 256 bytes: A flit has 256 bytes. | ok | - | - | - | - | - |
| `flit_payload` | const | 250 bytes: 250 bytes of a flit belong to the protocol layer: 256 without 2 of header and twice 2 of CRC. | ok | - | - | - | - | - |
| `first_number` | const | 1 : The first flit after a start has number 1. 0 is not a number. | ok | - | - | - | - | older |
| `last_number` | const | 255 : Behind number 255 comes number 1 again. | ok | ok | - | - | - | - |
| `flits_under_way` | const | 127 : At most 127 flits are on the way without an acknowledgement, less than half of the numbers. | ok | ok | - | - | - | - |
| `crc_polynomial` | const | 32773 : The CRC of a flit is x^16 + x^15 + x^2 + 1 with a start value of 0. | ok | ok | - | - | - | - |
| `retry_places` | const | 64 : The retry buffer keeps 64 flits. | ok | ok | - | - | - | ok |
| `acknowledge_flits` | const | 8 : An acknowledgement goes out after 8 good flits at the latest. | ok | ok | - | - | - | - |
| `replay_time` | const | 375 cycles: When nothing is acknowledged for 375 cycles, the flits on the way are sent again. One reason starts one repeat. | ok | - | - | - | - | older |
| `flit_kind` | code | What the number in the header of a flit says. | ok | ok | - | - | - | - |
| `link_given_up` | code | Why the adapter has given up the link. | ok | ok | - | - | - | - |
| `ack_never_zero` | invariant | An acknowledgement never names flit 0. | ok | - | - | - | - | older |
| `number_never_zero` | invariant | The receiver never waits for flit 0 and never reports it as the last good one. | ok | - | - | - | - | older |
| `timer_starts_again` | invariant | When the time limit has started a repeat, it counts from 0 again. | ok | - | - | - | - | older |
| `planted_faults_adapter` | limit | The bench of the UCIe adapter finds every fault that was planted in it. | - | - | - | - | - | older |
| `link_starts_every_time` | limit | Every one of the 16 channels gets its link after power-up and after BUCR type 01, whichever end sends its first flit first. | - | - | - | - | - | **differs** |

## npu

| Rule | Kind | Value or meaning | RTL | Bench | Model | Documents | Layout | Test result |
|---|---|---|---|---|---|---|---|---|
| `m4_inputs` | const | 7168 : An expert of M4 has 7,168 inputs. | - | ok | ok | - | - | - |
| `m4_inner` | const | 5120 : Inside, an expert of M4 is 5,120 wide. | - | ok | ok | - | - | - |
| `experts_of_a_layer` | const | 384 : Both models have 384 experts per layer. | - | ok | ok | ok | - | - |
| `tile_rows` | const | 32 : An FP4 tile works on 32 tokens at a time. | ok | - | ok | ok | - | - |
| `tile_input` | const | 256 bytes per cycle: An FP4 tile takes in 256 bytes of weights per cycle. | - | - | ok | ok | - | - |
| `row_products` | const | 128 : A row of the FP4 tile makes 128 products per cycle. | ok | - | ok | - | - | - |
| `pages_of_a_lane` | const | 64 : A read lane keeps up to 64 pages under way. | ok | - | ok | - | - | - |
| `read_levels_of_the_lane` | const | 7 : The lane asks for a page again with a higher read level up to seven times. | ok | - | - | - | - | - |
| `parts_of_the_ring` | const | 128 : The staging ring keeps 128 parts between the request to the flash and their release. | ok | - | - | - | - | - |
| `bytes_of_the_ring` | const | 0x10000000 bytes: The staging ring may take 256 MiB of HBM per channel. | ok | - | - | - | - | - |
| `hbm_rate` | const | 2.4 TB/s: An HBM4 stack gives 2.4 TB/s. | - | - | ok | - | - | - |
| `hbm_bytes` | const | 36 GB: An HBM4 stack holds 36 GB. | - | - | ok | ok | - | - |
| `compute_dies` | const | 2 : The package has 2 compute dies. | - | - | - | ok | - | - |
| `die_area` | const | 858 mm²: A compute die has at most 858 mm2. | - | - | ok | - | - | - |
| `attention_rows` | const | 128 : An attention tile has 128 rows. | ok | - | - | ok | - | - |
| `attention_multipliers` | const | 64 : A row of the attention tile has 64 multipliers. | ok | - | ok | ok | - | - |
| `attention_tile_rate` | const | 16.384 TFLOPS per attention_tile: An attention tile makes 16.384 TFLOPS at 1 GHz. | ok | - | ok | - | - | - |
| `attention_tiles` | const | 128 : 128 attention tiles have a place in the package, 64 on each compute die. | - | - | ok | ok | - | - |
| `attention_use` | const | 0.85 : The attention tiles work in 85 % of the cycles. | - | - | ok | - | - | - |
| `planted_faults_attention` | limit | The bench of the attention tile finds every fault that was planted in it. | - | - | - | - | - | older |
| `planted_faults_vector` | limit | The bench of the vector tile finds every fault that was planted in it. | - | - | - | - | - | older |
| `steps_in_documents` | limit | The documents repeat the tokens per second that the model of a whole step has stored. | - | - | - | ok | - | ok |
| `sim_in_documents` | limit | The documents repeat the tokens per second that the checked simulation of whole steps has stored. | - | - | - | ok | - | older |
| `heat_in_documents` | limit | The documents repeat the speeds for hours that model/heat.py has stored. | - | - | - | ok | - | ok |
| `heat_3d_in_documents` | limit | The documents repeat the speeds for hours that model/heat_3d.py has stored. | - | - | - | ok | - | ok |
| `lanes_end_after_a_lost_link` | limit | When the link of a channel is lost, every page that a read lane has ordered ends as lost, and the lane takes new orders as soon as the link is up again. | - | - | - | - | - | **missing** |

## What differs

- `rated_cycles` model/step/package.py:130: 100000 (the rule says 50000 cycles)
- `rated_cycles` docs/npu_hbf_design.md:366: 100,000 (the rule says 50000 cycles)
- `rated_cycles` docs/hbf_base_die.md:115: 100,000 (the rule says 50000 cycles)
- `table_planes` rtl/hbf/hbf_mgt_pkg.sv:11: 2 (the rule says 8)
- `planes_of_a_channel` rtl/hbf/hbf_boot.sv:129 (PL_LG = 9, BLK_LG = 10, LB_W = 3, SPARES = 4 is taken)
- `pages_of_a_block` rtl/hbf/hbf_boot.sv:129 (PL_LG = 4, BLK_LG = 2, LB_W = 3, SPARES = 2 is taken)
- `pages_of_a_block` rtl/hbf/hbf_boot.sv:129 (PL_LG = 7, BLK_LG = 11, LB_W = 5, SPARES = 4 is taken)
- `planes_with_tables` rtl/hbf/hbf_boot.sv:129 (TP_LG = 1 is taken)
- `planes_with_tables` rtl/hbf/hbf_boot.sv:129 (TP_LG = 4 is taken)
- `clock_slow` results/layout.json: 738 (hbf_blk cg_v3 1000, instead of at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_slow` results/layout.json: 669 (hbf_boot cg_hard 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 690 (hbf_ecc_dec TAG_W7_cg_hard_d2 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 748 (hbf_link_dev RX_W168_cg_d19_e1 1000, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 795 (hbf_mgt cg_hard_e1 900, instead of at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_slow` results/layout.json: 793 (hbf_rd_dir PL_LG7NP_Q0LAT_Q0_cg_hard_p3 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 725 (hbf_rd_lane 1000, instead of at least 1000 MHz; nobody wrote down on which sources it ran)
- `clock_slow` results/layout.json: 734 (hbf_rd_port PL_LG7XD3_cg_hard_p3 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 709 (hbf_route cg_hard 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 870 (hbf_sbreg_host cg 900, instead of at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_slow` results/layout.json: 793 (hbf_wr_ctl cg_v2_e1 1000, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 841 (hbf_wr_dir cg_hard_v4 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 736 (hbf_wr_pln cg_hard 900, instead of at least 1000 MHz; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: -4.1 (router_unit cg 1000, instead of at least 0 ps)
- `planted_faults_read` results/hbf_read_bugs.json: 19 (instead of 60; made with earlier circuits or tests)
- `planted_faults_channel` results/hbf_top_bugs.json: 2 (instead of 62; made with earlier circuits or tests)
- `planted_faults_boot` results/hbf_boot_mutants.json: 0 (contents kept although the newest copy was damaged, instead of at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 0 (failed program taken as good, instead of at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 0 (news during a copy forgotten, instead of at least 1; the record does not say on which circuits it was made)
- `levels_in_one_block` rules/findings.toml (known fault own.2: A page that moves to its new block while its read is being repeated is reported as lost: the read goes on in the new block at the higher level, although the lower levels were never tried there. The status is 0x4 for a good page, and the loss is booked on the healthy new block. No wrong data pass without a mark. Named by the outside review as NEW-RD-1, confirmed on 26 December with today's circuits; the tests stand in reviews/later_findings/new_rd_1 and move to tb/hbf_top together with the repair)
- `link_starts_every_time` rules/findings.toml (known fault own.1: The start of a link can lock up, about one of 120 starts of a channel: the receivers count empty flits as something that waits, both ends wait for ever, and no error bit says so. Found on 25 December at 21:08 in the new receive path (hbf_link_rx.sv, npu_host_rx.sv), which comes with the merged set; the receive path that is here now does not have it, but has no test of many starts either. Settled when 1,000 starts have passed, with the first flit before and after the own Active, after power-up and after BUCR type 01)
- `lanes_end_after_a_lost_link` rules/findings.toml (known fault own.3: The read lanes of the compute die wait for ever if the link of their channel is lost while pages are under way: the link comes up again, but neither the old order nor a new one ends until the whole flash end is reset. Found on 26 December; the tests stand in reviews/later_findings/lost_link and move to tb/npu together with the repair)

## What is missing

- `clock_typical` results/layout.json (hbf_die_band ODD0_hard_v2 1000: no value fmax_mhz_TT)
- `clock_typical` results/layout.json (hbf_die_band ODD1_hard 1000: no value fmax_mhz_TT)
- `clock_typical` results/layout.json (hbf_die_band ODD1_hard_e1 1000: no value fmax_mhz_TT)
- `clock_slow` results/layout.json (hbf_die_band ODD0_hard_v2 1000: no value fmax_mhz_SS)
- `clock_slow` results/layout.json (hbf_die_band ODD1_hard 1000: no value fmax_mhz_SS)
- `clock_slow` results/layout.json (hbf_die_band ODD1_hard_e1 1000: no value fmax_mhz_SS)
- `hold_typical` results/layout.json (pe_group_fp4 1000: no value hold_wns_ps_TT)
- `hold_slow` results/layout.json (pe_group_fp4 1000: no value hold_wns_ps_SS)
- `hold_fast` results/layout.json (pe_group_fp4 1000: no value hold_wns_ps_FF)
- `planted_faults_die` results/hbf_die_bugs.json (no such file: nobody has measured it, or the last run failed)
- `levels_in_one_block` tb/hbf_top/test_hbf_top_move.py::level_kept (no such test)
- `levels_in_one_block` tb/hbf_top/test_hbf_top_move.py::two_wait (no such test)
- `levels_in_one_block` tb/hbf_top/test_hbf_top_move.py::false_losses (no such test)
- `lanes_end_after_a_lost_link` tb/npu/test_lost.py::reads_under_way (no such test)
- `lanes_end_after_a_lost_link` tb/npu/test_lost.py::nothing_under_way (no such test)

## Passed on older sources or never run

- `channels` tb/hbf_die/test_die_stack.py::test_stack (python tb/hbf_die/run.py npu NCH=16)
- `channels` tb/hbf_die/test_die.py::test_ready (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `channel_rate` tb/hbf_top/test_hbf_rate.py::rates (CASE=rates python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4)
- `channel_rate` tb/hbf_die/test_die_stack.py::test_stack (python tb/hbf_die/run.py npu NCH=16)
- `stack_rate` tb/hbf_die/test_die_stack.py::test_stack (python tb/hbf_die/run.py npu NCH=16)
- `page_bytes` tb/hbf_wr/test_hbf_wr.py::one_page (SEED=1 python tb/hbf_wr/run.py write)
- `id_bits` tb/hbf_wr/test_hbf_wr.py::same_id (SEED=1 python tb/hbf_wr/run.py write)
- `planes` tb/hbf_top/test_hbf_rate.py::rates (CASE=rates python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4)
- `spare_blocks` tb/hbf_top/test_hbf_top.py::no_spares_left (CASE=no_spares_left python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4)
- `page_address_bits` tb/hbf_top/test_hbf_top.py::weights (CASE=weights python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4)
- `pending_units` tb/hbf_wr/test_hbf_wr.py::limit (SEED=1 python tb/hbf_wr/run.py write)
- `pending_units` tb/hbf_wr/test_hbf_wr.py::limit_edge (SEED=1 python tb/hbf_wr/run.py write)
- `nand_program_time` tb/hbf_wr/test_wr_rate.py::program (no stored result has it)
- `ecc_corrects` tb/hbf_ecc/test_ecc.py::test_random_1_to_6 (no stored result has it)
- `ecc_corrects` tb/hbf_ecc/test_ecc.py::test_seven (no stored result has it)
- `ecc_erased_zeros` tb/hbf_ecc/test_ecc.py::test_erased (no stored result has it)
- `ecc_erased_zeros` tb/hbf_ecc/test_ecc.py::test_programmed_never_erased (no stored result has it)
- `writes_under_way` tb/link/test_link.py::page_in_single_writes (python tb/ucie/adapter/run.py link func)
- `writes_under_way` tb/hbf_die/test_die_link.py::test_link_single_writes (python tb/hbf_die/run.py npu NCH=2)
- `reset_key` tb/hbf_die/test_die.py::test_bucr (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `read_status` tb/hbf_top/test_hbf_top.py::read_codes (CASE=read_codes python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4)
- `write_status` tb/hbf_wr/test_hbf_wr.py::fields (SEED=1 python tb/hbf_wr/run.py write)
- `write_status` tb/hbf_wr/test_hbf_wr.py::skipped (SEED=1 python tb/hbf_wr/run.py write)
- `write_status` tb/hbf_wr/test_hbf_wr.py::twice (SEED=1 python tb/hbf_wr/run.py write)
- `write_status` tb/hbf_wr/test_hbf_wr.py::limit (SEED=1 python tb/hbf_wr/run.py write)
- `write_status` tb/hbf_wr/test_hbf_wr.py::late (SEED=1 python tb/hbf_wr/run.py write)
- `write_status` tb/hbf_wr/test_hbf_wr.py::program_fails (SEED=1 python tb/hbf_wr/run.py write)
- `write_status` tb/hbf_top/test_hbf_top.py::write_codes (CASE=write_codes python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4)
- `sideband_answer` tb/hbf_die/test_die.py::test_sideband_packets (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `fdi_state` tb/ucie/adapter/test_ucie_adapter.py::bring_up (python tb/ucie/adapter/run.py func)
- `fdi_state` tb/link/test_link.py::link_lost (python tb/ucie/adapter/run.py link func)
- `flash_command` tb/hbf_blk/test_hbf_cmd.py::one_by_one (SEED=1-2 python tb/hbf_blk/run.py cmd PL_LG=4 STAGES=0)
- `flash_command` tb/hbf_blk/test_hbf_cmd.py::traffic (SEED=1-2 python tb/hbf_blk/run.py cmd PL_LG=4 STAGES=0)
- `start_kind` tb/hbf_boot/test_hbf_boot.py::first_start (SEED=1-1 CASE='first_start|service|warm|cuts' python tb/hbf_boot/run.py boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2)
- `start_kind` tb/hbf_boot/test_hbf_boot.py::service (SEED=1-1 CASE='first_start|service|warm|cuts' python tb/hbf_boot/run.py boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2)
- `start_kind` tb/hbf_top/test_hbf_top.py::first_start (CASE=first_start python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4)
- `link_event` tb/hbf_die/test_die.py::test_bucr (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `link_event` tb/hbf_die/test_die.py::test_link_error (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `table_event` tb/hbf_boot/test_hbf_boot.py::damage (no stored result has it)
- `table_event` tb/hbf_boot/test_hbf_boot.py::silent (no stored result has it)
- `table_event` tb/hbf_boot/test_hbf_boot.py::foreign (SEED=1-1 CASE=foreign python tb/hbf_boot/run.py boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2)
- `heat_stage` tb/hbf_top/test_hbf_top.py::heat (CASE=heat python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4)
- `reset_type_stands_still` tb/hbf_die/test_die.py::test_second_bucr (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `write_status_known` tb/hbf_wr/test_hbf_wr.py::storm_faults (SEED=1 python tb/hbf_wr/run.py write)
- `write_error_response` tb/hbf_wr/test_hbf_wr.py::fields (SEED=1 python tb/hbf_wr/run.py write)
- `cattrip_with_severe` tb/hbf_boot/test_hbf_boot.py::cattrip_stays (no stored result has it)
- `cattrip_pin_waits` tb/hbf_die/test_die.py::test_heat (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reads_at_full_rate` results/hbf_top_rates.json: 192 (bound at least 190.08 GB/s; an earlier run, the sources have changed since)
- `reads_at_full_rate` tb/hbf_top/test_hbf_rate.py::rates (CASE=rates python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4)
- `reads_beside_registers` results/hbf_top_rates.json: 191.9 (bound at least 190.08 GB/s; an earlier run, the sources have changed since)
- `reads_beside_registers` tb/hbf_top/test_hbf_rate.py::beside_registers (CASE=beside_registers python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4)
- `reads_at_3us` results/hbf_read_bandwidth.json: 174.6 (bound at least 173 GB/s; 2026-12-25 04:59 UTC, the sources have changed since)
- `stack_rate_over_the_link` results/link_stack.json: 3482.6 (bound at least 3072 GB/s; 2026-12-25 04:59 UTC, the sources have changed since)
- `die_through_the_link` tb/hbf_die/test_die_link.py::test_link_rate (python tb/hbf_die/run.py npu NCH=2)
- `lost_bits` tb/hbf_ecc/test_ecc_stat.py::test_stat (no stored result has it)
- `ready_in_time` tb/hbf_boot/test_hbf_boot_time.py::start_times (python tb/hbf_boot/run.py time PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 LIMIT=16000000 REST_LG=10 AGE_LG=44)
- `ready_with_silent_planes` tb/hbf_boot/test_hbf_boot.py::silent_times (no stored result has it)
- `ready_with_silent_planes` tb/hbf_top/test_hbf_top.py::silent (CASE=\.silent$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=0 BOOT_LIMIT=60000)
- `results_are_exact` results/m4_ROWS2_HA_W17_MEM_LG21_3us_seq1.json: 0 (bound at most 0; nobody wrote down on which sources it ran)
- `clock_typical` results/layout.json: 1094 (hbf_blk cg_v3 1000, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_typical` results/layout.json: 1204 (hbf_mgt cg_hard_e1 900, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_typical` results/layout.json: 1107 (hbf_rd_lane 1000, bound at least 1000 MHz; nobody wrote down on which sources it ran)
- `clock_typical` results/layout.json: 1626 (hbf_sbreg cg 900, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_typical` results/layout.json: 1313 (hbf_sbreg_host cg 900, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_typical` results/layout.json: 1092 (hbf_wr_pln cg_hard 900, bound at least 1000 MHz; nobody wrote down on which sources it ran)
- `clock_slow` results/layout.json: 1099 (hbf_sbreg cg 900, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_always_on` results/layout.json: 773 (bound at least 200 MHz; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 28.6 (bch_enc cg 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 22.1 (block_topk cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 19.6 (eng_reduce cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 32.5 (fp8_row cg 860, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 13.2 (hbf_blk cg_v3 1000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 23.8 (hbf_die_aon cg_hard_e1 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 28.8 (hbf_mgt cg_hard_e1 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 43.4 (hbf_rd_lane 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 44 (hbf_sbreg cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 49.9 (hbf_sbreg_host cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 34 (hbf_wr_pln cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 54 (pe_row 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 18.8 (pe_row_fp4 cg_hard 800, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 47.3 (pe_row_fp4 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 46.1 (bch_enc cg 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 36.2 (block_topk cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 34.2 (eng_reduce cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 49.5 (fp8_row cg 860, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 26.3 (hbf_blk cg_v3 1000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 46.7 (hbf_die_aon cg_hard_e1 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 49.4 (hbf_mgt cg_hard_e1 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 64.5 (hbf_rd_lane 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 62.7 (hbf_sbreg cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 73.9 (hbf_sbreg_host cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 55.3 (hbf_wr_pln cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 16.4 (pe_row 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 33.1 (pe_row_fp4 cg_hard 800, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 26 (pe_row_fp4 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 16.2 (bch_enc cg 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 6.9 (block_topk cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 8.2 (eng_reduce cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 20.2 (fp8_row cg 860, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 2.6 (hbf_blk cg_v3 1000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 7.1 (hbf_die_aon cg_hard_e1 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 12.8 (hbf_mgt cg_hard_e1 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 29.2 (hbf_rd_lane 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 29.1 (hbf_sbreg cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 34 (hbf_sbreg_host cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 18.6 (hbf_wr_pln cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 37.1 (pe_row 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 10 (pe_row_fp4 cg_hard 800, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 32 (pe_row_fp4 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (bch_enc cg 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (block_topk cg_hard 900, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (eng_reduce cg_hard 900, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (fp8_row cg 860, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (hbf_blk cg_v3 1000, bound at most 0; an earlier run, the sources have changed since)
- `no_routing_violations` results/layout.json: 0 (hbf_die_aon cg_hard_e1 5000, bound at most 0; an earlier run, the sources have changed since)
- `no_routing_violations` results/layout.json: 0 (hbf_mgt cg_hard_e1 900, bound at most 0; an earlier run, the sources have changed since)
- `no_routing_violations` results/layout.json: 0 (hbf_rd_lane 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (hbf_rd_lane 900, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (hbf_rd_lane 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (hbf_sbreg cg 900, bound at most 0; an earlier run, the sources have changed since)
- `no_routing_violations` results/layout.json: 0 (hbf_sbreg_host cg 900, bound at most 0; an earlier run, the sources have changed since)
- `no_routing_violations` results/layout.json: 0 (hbf_wr_pln cg_hard 900, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (noc_wire L1000 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (noc_wire L400 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (pe_group_fp4 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (pe_row 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (pe_row 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (pe_row 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (pe_row_fp4 cg_hard 800, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (pe_row_fp4 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (pe_row_fp4 1000, bound at most 0; nobody wrote down on which sources it ran)
- `planted_faults_write` results/hbf_wr_bugs.json: 55 (bound 55; the record does not say on which circuits it was made)
- `planted_faults_blocks` results/hbf_blk_bugs.json: 73 (bound 73; the record does not say on which circuits it was made)
- `planted_faults_control` results/hbf_csr_bugs.json: 117 (bound 117; made with earlier circuits or tests)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (check bits in reverse order, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 8 (parity cell over data only, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 6 (received word in cell order, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 6 (swap when L < s, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 2 (B moves one place, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 5 (new length off by one, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 4 (gamma kept on a swap, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 3 (parity cell ignored, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 4 (root count modulo 4 ignored, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 4 (L - 4 roots taken for L, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 5 (carry lost in the root sum, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 3 (last position never counted, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 5 (correction one cell off, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (erased with 9 zeros, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 2 (one marker cell is enough, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (zero count wraps, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (syndromes of clean words loaded, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 6 (tag of the previous stage, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 2 (erased data corrected, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 3 (parity cell alone not counted, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 5 (squaring table entry wrong, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (reset leaves stage 8 valid, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 2 (reset leaves the uecc flag, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (reset leaves a word in the encoder, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (reset leaves the encoder answer, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (Lambda_5 dropped after step 2, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (B_5 dropped after step 2, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 2 (register length wraps at 8, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 2 (length 7 let through, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (zero count waits for the markers of the next word, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (erased by the markers of the next word, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (zero in cell 571 not counted, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (stale roots flip clean words, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 1 (a marker cell in the parity, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_ecc` results/ecc_mutate.json: 2 (one bit of one multiplier wrong, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (oldest copy taken instead of the newest, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (copy of a stop stays in the array, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (next copy on the pair of the newest one, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (check sum not compared, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (read retry without another level, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (second plane of a copy never tried, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (copies on silent planes not outnumbered, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (no copy before run with a silent plane, bound at least 1; the record does not say on which circuits it was made)
- `planted_faults_boot` results/hbf_boot_mutants.json: 1 (cold start forgotten by a reset, bound at least 1; the record does not say on which circuits it was made)
- `reg_bucr` tb/hbf_die/test_die.py::test_bucr (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_tmr0` tb/hbf_csr/test_tmr.py::every_unit (python tb/hbf_csr/run.py tmr)
- `reg_tmr1` tb/hbf_csr/test_tmr.py::every_unit (python tb/hbf_csr/run.py tmr)
- `reg_wrcfg` tb/hbf_wr/test_hbf_wr.py::limits (SEED=1 python tb/hbf_wr/run.py write)
- `reg_wrcfg` tb/hbf_wr/test_hbf_wr.py::limits_moving (SEED=1 python tb/hbf_wr/run.py write)
- `reg_id` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_sts` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_rid` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_maddr` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_maddr` tb/hbf_die/test_die.py::test_maddr (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_pwr` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_uconfig` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_cap` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_vpr` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_vstart` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_volt` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_volt_ok` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_volt_ok` tb/hbf_die/test_die.py::test_power_up (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_volt_ok` tb/hbf_die/test_die.py::test_steps_left_out (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_die` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `reg_channels` tb/hbf_die/host.py (0x24C is not in the table AON)
- `reg_channels` tb/hbf_die/host.py (0x250 is not in the table AON)
- `reg_channels` tb/hbf_die/host.py (0x258 is not in the table AON)
- `reg_channels` tb/hbf_die/test_die.py::test_always_on_registers (LCLK=250 python tb/hbf_die/run.py func NCH=3)
- `first_number` tb/ucie/adapter/test_ucie_adapter.py::number_zero (python tb/ucie/adapter/run.py func)
- `replay_time` tb/ucie/adapter/test_review_adapter.py::timer_starts_once (python tb/ucie/adapter/run.py func)
- `replay_time` tb/ucie/adapter/test_ucie_adapter.py::last_flits (python tb/ucie/adapter/run.py func)
- `ack_never_zero` tb/ucie/adapter/test_ucie_adapter.py::number_zero (python tb/ucie/adapter/run.py func)
- `ack_never_zero` tb/ucie/adapter/test_ucie_adapter.py::false_numbers (python tb/ucie/adapter/run.py func)
- `number_never_zero` tb/ucie/adapter/test_ucie_adapter.py::number_zero (python tb/ucie/adapter/run.py func)
- `timer_starts_again` tb/ucie/adapter/test_review_adapter.py::timer_starts_once (python tb/ucie/adapter/run.py func)
- `planted_faults_adapter` results/ucie_adapter_mutants.json: 91 (bound 91; made with earlier circuits or tests)
- `link_starts_every_time` tb/hbf_die/test_die_link.py::test_link_start (python tb/hbf_die/run.py npu NCH=2)
- `planted_faults_attention` results/attn_mutants.json: 36 (bound 36; the record does not say on which circuits it was made)
- `planted_faults_vector` results/vec_bugs.json: 46 (bound 46; the record does not say on which circuits it was made)
- `sim_in_documents` results/package_sim_checked.json: 29.09 (bound none of its own tok/s; source model/sim/channel.h is not there)

## Holes

- `channel_rate`: no place in the RTL is compared
- `stack_rate`: no place in the RTL is compared
- `stack_rate_low`: no test is named
- `stack_rate_low`: no place in the RTL is compared
- `stack_rate_mid`: no test is named
- `stack_rate_mid`: no place in the RTL is compared
- `stack_bytes`: no test is named
- `address_bits`: no test is named
- `user_bits`: no test is named
- `resp_bits`: no test is named
- `block_pages`: no test is named
- `plane_blocks`: no test is named
- `zone_blocks`: no test is named
- `nand_read_time`: no test is named
- `nand_read_time`: no place in the RTL is compared
- `nand_program_time`: no place in the RTL is compared
- `nand_erase_time`: no test is named
- `nand_erase_time`: no place in the RTL is compared
- `nand_start_time`: no test is named
- `nand_start_time`: no place in the RTL is compared
- `nand_reset_time`: no test is named
- `nand_reset_time`: no place in the RTL is compared
- `rated_cycles`: no test is named
- `read_energy`: no test is named
- `read_energy`: no place in the RTL is compared
- `heat_rate`: no test is named
- `heat_rate`: no place in the RTL is compared
- `ecc_word_cells`: no test is named
- `ecc_field`: no test is named
- `reads_under_way`: no test is named
- `sideband_credits`: no test is named
- `read_counter_bits`: no test is named
- `wear_counter_bits`: no test is named
- `physical_block_bits`: no test is named
- `table_magic`: no test is named
- `table_version`: no test is named
- `table_planes`: no test is named
- `lookup_delay`: no test is named
- `lookup_delay_at_the_pins`: no test is named
- `place_delay`: no test is named
- `command_type`: scratchpad has no name in the RTL
- `command_type`: admin has no name in the RTL
- `command_type`: reserved has no name in the RTL
- `command_type`: flash has no name in the bench
- `command_type`: scratchpad has no name in the bench
- `command_type`: reserved has no name in the bench
- `write_status`: block_retired has no name in the RTL
- `admin_answer`: good has no name in the bench
- `admin_answer`: first has no name in the bench
- `admin_answer`: second has no name in the bench
- `admin_answer`: third has no name in the bench
- `admin_answer`: not_host_levelled has no name in the bench
- `admin_answer`: exchange_beside_job has no name in the bench
- `admin_answer`: reads_do_not_end has no name in the bench
- `fdi_state`: pmnak has no name in the bench
- `fdi_state`: link_reset has no name in the bench
- `fdi_state`: disabled has no name in the bench
- `block_state`: no test is named
- `interrupt_cause`: no place in the RTL is compared
- `start_kind`: no place in the RTL is compared
- `link_event`: phy has no name in the RTL
- `link_event`: protocol has no name in the RTL
- `link_event`: capabilities has no name in the RTL
- `link_event`: time has no name in the RTL
- `link_event`: retry has no name in the RTL
- `blocks_of_a_channel`: no test is named
- `pages_of_a_channel`: no test is named
- `planes_of_a_channel`: no test is named
- `pages_of_a_block`: no test is named
- `spares_of_a_plane`: no test is named
- `planes_with_tables`: no test is named
- `commands_of_the_write_path`: no test is named
- `commands_of_the_write_path`: hbf_wr_core takes UN_LG = 6, CM_LG = 13 without a word
- `classes_of_ids`: no test is named
- `classes_of_ids`: hbf_wr_ans takes OID_W = 15 without a word
- `wait_for_a_plane`: no test is named
- `wait_for_a_plane`: hbf_wr_pln takes WB_WAIT = 4 without a word
- `die_through_the_link`: results/hbf_die_rate.json does not say on which sources it was measured
- `lost_bits`: results/ecc_strength.json does not say on which sources it was measured
- `ready_in_time`: results/hbf_boot_times.json does not say on which sources it was measured
- `ready_with_silent_planes`: results/hbf_boot_times.json does not say on which sources it was measured
- `planted_faults_write`: results/hbf_wr_bugs.json does not say on which sources it was measured
- `planted_faults_blocks`: results/hbf_blk_bugs.json does not say on which sources it was measured
- `planted_faults_ecc`: results/ecc_mutate.json does not say on which sources it was measured
- `planted_faults_boot`: results/hbf_boot_mutants.json does not say on which sources it was measured
- `reg_geo_r1`: DIES: gen_csr.py names line 2557 of the specification, the text stands in line 2562
- `reg_geo_r2`: BANKS: gen_csr.py names line 2558 of the specification, the text stands in line 2563
- `reg_geo_r3`: PAGES: gen_csr.py names line 2559 of the specification, the text stands in line 2564
- `reg_geo_r4`: PIECES: gen_csr.py names line 2560 of the specification, the text stands in line 2565
- `reg_geo_r5`: STRIPE: gen_csr.py names line 2561 of the specification, the text stands in line 2566
- `flit_bytes`: no test is named
- `flit_payload`: no test is named
- `last_number`: no test is named
- `flits_under_way`: no test is named
- `crc_polynomial`: no test is named
- `acknowledge_flits`: no test is named
- `flit_kind`: no test is named
- `link_given_up`: no test is named
- `link_given_up`: nothing has no name in the bench
- `m4_inputs`: no test is named
- `m4_inputs`: no place in the RTL is compared
- `m4_inner`: no test is named
- `m4_inner`: no place in the RTL is compared
- `experts_of_a_layer`: no test is named
- `experts_of_a_layer`: no place in the RTL is compared
- `tile_rows`: no test is named
- `tile_input`: no test is named
- `tile_input`: no place in the RTL is compared
- `row_products`: no test is named
- `pages_of_a_lane`: no test is named
- `read_levels_of_the_lane`: no test is named
- `parts_of_the_ring`: no test is named
- `bytes_of_the_ring`: no test is named
- `hbm_rate`: no test is named
- `hbm_rate`: no place in the RTL is compared
- `hbm_bytes`: no test is named
- `hbm_bytes`: no place in the RTL is compared
- `compute_dies`: no test is named
- `compute_dies`: no place in the RTL is compared
- `die_area`: no test is named
- `die_area`: no place in the RTL is compared
- `attention_rows`: no test is named
- `attention_multipliers`: no test is named
- `attention_tile_rate`: no test is named
- `attention_tiles`: no test is named
- `attention_tiles`: no place in the RTL is compared
- `attention_use`: no test is named
- `attention_use`: no place in the RTL is compared
- `planted_faults_attention`: results/attn_mutants.json does not say on which sources it was measured
- `planted_faults_vector`: results/vec_bugs.json does not say on which sources it was measured

## Questions that nobody has decided

- `block_pages`: A block of 1,024 pages reaches its read limit four times as fast as one of 256: with it the flash lasts 0.2 years or less, not 5. Smaller blocks or a counter for every quarter of a block are point 6 of docs/design/round2.md.
- `read_limit`: An assumption. The literature counts with 1,000,000 reads of a block of 256 pages.
- `rated_cycles`: Both numbers are assumptions, but the lifetime in the documents counts with twice as many cycles as MAXPEC tells the host: with 50,000 it is half as long.
- `link_event`: The counter NLINK of the log leaves code 12 out: point 3 of docs/design/round2.md.
- `reg_thgap`: MIN = 0 makes every gap 0: light throttling does nothing then. No place says whether the register has to refuse it.
- `first_number`: Not compared with the UCIe document.
- `last_number`: Not compared with the UCIe document.
- `flits_under_way`: Not compared with the UCIe document.
- `crc_polynomial`: Not compared with the UCIe document.
- `flit_kind`: Not compared with the UCIe document.
- `attention_use`: No stored measurement gives this number: the bench has 100 % with a fast memory and 51 to 100 % with answers after 100 to 1,000 cycles.
