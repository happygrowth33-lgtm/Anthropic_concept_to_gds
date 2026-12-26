# Rules against everything that repeats them

Written by `rules/check.py`. What the words mean stands at the top of that file, the rules are in `rules/*.toml`.

## hbf

| Rule | Kind | Value or meaning | RTL | Bench | Model | Documents | Layout | Test result |
|---|---|---|---|---|---|---|---|---|
| `channels` | const | 16 : A stack has 16 host channels, each with a UCIe module of its own. | ok | ok | ok | ok | - | older |
| `channel_rate` | const | 192 GB/s: One channel carries 192 GB/s of data in speed grade 3. | - | ok | ok | ok | - | ok |
| `stack_rate` | const | 3.072 TB/s: A stack in speed grade 3 carries 3.072 TB/s. | - | - | ok | ok | - | ok |
| `stack_rate_low` | const | 0.384 TB/s: A stack in speed grade 1 (8 GT/s) carries 0.384 TB/s. | - | - | ok | ok | - | - |
| `stack_rate_mid` | const | 1.536 TB/s: A stack in speed grade 2 (16 GT/s) carries 1.536 TB/s. | - | - | ok | ok | - | - |
| `stack_bytes` | const | 0x8000000000 bytes: A stack holds 512 GiB. | ok | ok | ok | ok | - | - |
| `page_bytes` | const | 4096 bytes: A page, the unit of every write and of the longest burst, has 4,096 bytes. | ok | ok | ok | ok | - | ok |
| `id_bits` | const | 14 : AXI IDs have 14 bits at the host's side of the base die. | ok | ok | - | - | - | ok |
| `address_bits` | const | 36 : AXI addresses have 36 bits. | ok | - | - | - | - | - |
| `user_bits` | const | 9 : All AXI user signals have 9 bits. | ok | - | - | - | - | - |
| `resp_bits` | const | 3 : RRESP and BRESP have 3 bits. | ok | - | - | - | - | - |
| `planes` | const | 128 : A channel has 128 planes: at a read time of 2 us this fills the link. | ok | ok | - | ok | - | ok |
| `block_pages` | const | 1024 : A block has 1,024 pages (4 MiB). | ok | ok | ok | ok | - | - |
| `plane_blocks` | const | 64 : The host sees 64 blocks of each plane. | ok | ok | - | - | - | - |
| `spare_blocks` | const | 4 : Every plane has 4 spare blocks. | ok | ok | - | - | - | ok |
| `zone_blocks` | const | 2 : A zone has two blocks of every plane, 1 GiB. | ok | - | - | - | - | - |
| `zones` | const | 32 : A channel has 32 zones, one for each bit of the bitmap of a Secure Erase. | ok | - | - | - | - | older |
| `page_address_bits` | const | 23 : A page of a channel has a number of 23 bits: page of the block, block, plane. | ok | - | - | - | - | ok |
| `pending_units` | const | 64 : A channel takes 64 writes of 4 KiB at a time; the 65th gets status 0x4. | ok | - | - | - | - | ok |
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
| `read_waits_for_write` | const | 256 cycles: A read waits 256 cycles for an older write to its page at the same port, then it is answered with 0xA. | ok | - | - | - | - | older |
| `admin_id` | const | 16383 : The AXI ID kept for ADMIN commands has all bits set. | ok | ok | - | - | - | older |
| `reset_key` | const | 0x484246 : Only a write of 0x484246 ("HBF") to BUCR[31:8] starts a reset. | ok | ok | - | - | - | older |
| `stop_time_limit` | const | 5 ms: A reset or a loss of power waits at most 5 ms for the tables to be saved. | ok | - | - | - | - | ok |
| `reset_pulse` | const | 21 cycles: A pulse at RESETBD_n counts from 21 cycles of the reference clock on (105 ns at 200 MHz). | ok | ok | - | - | - | ok |
| `always_on_clock` | const | 200 MHz: The always-on part counts its times at 200 MHz; at a slower reference clock they get longer, never shorter. | ok | - | - | **missing** | - | ok |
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
| `command_type` | code | AxUSER[1:0] says what a command is for; the answer repeats it in xUSER[1:0]. | ok | ok | - | - | - | older |
| `read_status` | code | RUSER[5:2] tells how a read ended. | ok | ok | - | - | - | ok |
| `read_info` | code | RUSER[8:6] says more: too many reads or poor health with 0x4 and 0x5, what is retired with 0x8, 1 with 0x9. | ok | - | - | - | - | ok |
| `refusal_info` | code | Status 0x2 of a read and 0xD of a write say in the info why flash is closed. | ok | - | - | - | - | older |
| `write_status` | code | BUSER[8:2] tells how a write ended: status + 16 x info. | ok | ok | - | - | - | ok |
| `axi_resp` | code | xRESP is 2 (SLVERR) with every status that brings no valid data, 0 with 0x0 and 0x5. | ok | - | - | - | - | ok |
| `admin_opcode` | code | AxADDR[7:0] of an ADMIN command is its opcode; 256 is added here for the commands on the write channel. | ok | - | - | - | - | older |
| `admin_answer` | code | What the ADMIN commands answer: status + 16 x info; 1 to 3 as the text of each command says, 0x4 with an info of ours. | ok | ok | - | - | - | older |
| `sideband_answer` | code | Status of a completion on the sideband. | ok | ok | - | - | - | older |
| `fdi_state` | code | The states that the adapter shows to the protocol layer. | ok | ok | - | - | - | older |
| `flash_command` | code | Commands to the core dies. | ok | ok | - | - | - | ok |
| `table_request` | code | What the write path asks the block table. | ok | ok | - | - | - | ok |
| `table_job` | code | Jobs of the block table. | ok | ok | - | - | - | older |
| `block_state` | code | State of a physical block in the tables. | ok | ok | - | - | - | - |
| `event_kind` | code | Kinds of events in the error log; the same numbers are the causes 1 to 10 of the interrupt. | ok | ok | - | - | - | older |
| `interrupt_cause` | code | Bits of ISTAT and IMASK. | - | ok | - | - | - | older |
| `start_kind` | code | How the last start went (STAT.START). | - | ok | - | - | - | ok |
| `link_event` | code | Code of an event of kind 8 (link). | ok | - | - | - | - | older |
| `table_event` | code | Code of an event of kind 9 (tables). | ok | ok | - | - | - | not run |
| `reset_cause` | code | Why a channel was last reset (always-on register 0x25C). | ok | - | - | - | - | ok |
| `heat_stage` | code | The four stages of the heat control. | ok | ok | - | - | - | ok |
| `blocks_of_a_channel` | range | A channel shows at most 8,192 blocks: PL_LG + LB_W is 13 at most, for the maps of hbf_csr and hbf_log have one bit for each. | ok | - | - | - | - | - |
| `pages_of_a_channel` | range | PL_LG + BLK_LG + LB_W is 23 at most, the bits of a page number. | ok | - | - | - | - | - |
| `planes_of_a_channel` | range | A channel has 16 to 256 planes: PL_LG is 4 to 8. | **differs** | - | - | - | - | - |
| `pages_of_a_block` | range | A block has 8 to 1,024 pages (BLK_LG is 3 to 10), and a copy of the tables fits in one. | **differs** | - | - | - | - | - |
| `spares_of_a_plane` | range | Spare blocks and the one for the tables: fewer than the blocks that the host sees, and all together at most 128 of a plane. | ok | - | - | - | - | - |
| `planes_with_tables` | range | Copies of the tables lie on 4 or 8 planes: TP_LG is 2 or 3. | **differs** | - | - | - | - | - |
| `commands_of_the_write_path` | range | hbf_wr_core knows at most 64 commands for each page that waits: CM_LG is UN_LG + 6 at most. | ok | - | - | - | - | - |
| `classes_of_ids` | range | The order of the write answers is kept by at most 14 bits of the ID: it has no more. | ok | - | - | - | - | - |
| `wait_for_a_plane` | range | The write path looks at rd_lat 5 cycles after wr_busy at the earliest. | ok | - | - | - | - | - |
| `reset_needs_the_key` | invariant | Without the key, or with the reserved type 3, a write to BUCR starts nothing. | ok | - | - | - | - | older |
| `units_stay_in_range` | invariant | The write path is never told to take 0 pages or more than 64. | ok | - | - | - | - | older |
| `planes_may_always_write` | invariant | The host cannot forbid all programs or all erases: 0 is refused. | ok | - | - | - | - | older |
| `wear_levelling_known` | invariant | Wear levelling is always one of the two modes that the specification names. | ok | - | - | - | - | older |
| `lockout_stays` | invariant | LOCKOUT falls only when the power has been off, through every reset. | ok | - | - | - | - | older |
| `read_settings_stand_still` | invariant | The settings of the read path change only after 16 cycles in a row without a flash command under way and with an idle read path. | ok | - | - | - | - | older |
| `reset_type_stands_still` | invariant | The type of a reset does not change while it is asked for. | ok | - | - | - | - | older |
| `flash_gets_only_flash` | invariant | Only commands of type 00 reach the read and the write path. | ok | - | - | - | - | older |
| `closed_means_closed` | invariant | While the channel is off or in severe throttling, no new command goes to flash; an offer made before stands until it is taken. | ok | - | - | - | - | older |
| `read_answers_stand` | invariant | A beat for the host does not change before it is taken, unless the link is lost. | ok | - | - | - | - | older |
| `write_answers_stand` | invariant | An answer to a write does not change before it is taken, unless the link is lost. | ok | - | - | - | - | older |
| `flush_ends_empty` | invariant | A flush shows no answers, and it ends only when none from before is left. | ok | - | - | - | - | older |
| `read_status_known` | invariant | The read path answers only with codes of the table; 0x2 comes from hbf_route alone. | ok | - | - | - | - | ok |
| `read_error_response` | invariant | RRESP is an error exactly when the status is neither 0x0 nor 0x5. | ok | - | - | - | - | ok |
| `write_status_known` | invariant | The write path answers only with codes of the table and with 0xD of our own. | ok | - | - | - | - | ok |
| `write_error_response` | invariant | BRESP is an error exactly when the status is not 0x0. | ok | - | - | - | - | ok |
| `severe_from_stt` | invariant | At the severe threshold the channel is closed two cycles later. | ok | - | - | - | - | ok |
| `shutdown_at_the_limit` | invariant | At the temperature of THCFG.SHUT the channel shuts down two cycles later. | ok | - | - | - | - | ok |
| `shutdown_is_final` | invariant | Only a reset ends a shutdown; until then the channel stays closed. | ok | - | - | - | - | ok |
| `cattrip_with_severe` | invariant | Once the start is over, CATTRIP is high in severe throttling and in a shutdown, also while the channel stops. | ok | - | - | - | - | not run |
| `cattrip_only_with_severe` | invariant | CATTRIP is low in all other states and before the start is over. | ok | - | - | - | - | ok |
| `cattrip_pin_waits` | invariant | The pin CATTRIP stays low until the start of the stack is over. | ok | - | - | - | - | older |
| `heat_event_stands` | invariant | An event of the heat control does not change before the log has taken it. | ok | - | - | - | - | ok |
| `reads_at_full_rate` | limit | A complete channel reads pages as fast as the link of speed grade 3 may. | - | - | ok | ok | - | ok |
| `reads_beside_registers` | limit | Reads of registers and logs do not slow the flash down. | - | - | - | ok | - | ok |
| `reads_at_3us` | limit | With a read time of 3 us the planes set the rate, and the circuit takes nothing away from it. | - | - | **differs** | ok | - | older |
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
| `clock_typical` | limit | Every laid out block of the base die reaches 1 GHz in the typical corner, the always-on part 200 MHz. | - | - | - | ok | older | - |
| `clock_slow` | limit | Every laid out block of the base die reaches 1 GHz in the slow corner, too. | - | - | - | ok | **differs** | - |
| `clock_always_on` | limit | The always-on part reaches 200 MHz in the slow corner. | - | - | - | - | **missing** | - |
| `hold_typical` | limit | No register of a laid out block catches a value too early in the typical corner. | - | - | - | - | **missing** | - |
| `hold_slow` | limit | No register of a laid out block catches a value too early in the slow corner. | - | - | - | - | **missing** | - |
| `hold_fast` | limit | No register of a laid out block catches a value too early in the fast corner. | - | - | - | - | **missing** | - |
| `no_routing_violations` | limit | The router leaves no violation. | - | - | - | - | older | - |
| `planted_faults_read` | limit | The bench of the read path finds every fault that was planted in it. | - | - | - | - | - | **differs** |
| `planted_faults_write` | limit | The bench of the write path finds every fault that was planted in it. | - | - | - | - | - | ok |
| `planted_faults_blocks` | limit | The bench of the block table finds every fault that was planted in it. | - | - | - | - | - | ok |
| `planted_faults_control` | limit | The bench of the control block finds every fault that was planted in it. | - | - | - | - | - | ok |
| `planted_faults_ecc` | limit | The bench of the error correction finds every fault that was planted in it, except those that change no output and no register. | - | - | - | - | - | ok |
| `planted_faults_channel` | limit | The bench of the whole channel finds every fault that was planted where its blocks meet. | - | - | - | - | - | **differs** |
| `planted_faults_die` | limit | The bench of the base die finds every fault that was planted in it. | - | - | - | - | - | **missing** |
| `planted_faults_boot` | limit | The bench of the start finds every fault that was planted in it. | - | - | - | - | - | **differs** |
| `planted_faults_heat` | limit | The bench of the heat control finds every fault that was planted in it. | - | - | - | - | - | ok |
| `reg_buccap` | code | What the channel can do. | ok | ok | - | - | - | older |
| `reg_vs` | code | Version of the specification: 0.7. | ok | ok | - | - | - | older |
| `reg_bucc` | code | Settings of the channel. | ok | ok | - | - | - | older |
| `reg_bucsts` | code | State of the channel; RDY = run, not severe, not shut down. | ok | ok | - | - | - | older |
| `reg_bucr` | code | Reset of the channel. The key reads as 0 and is not kept; the type is an ordinary field that a write without the key changes, too, but only the key starts a reset. | ok | ok | - | - | - | older |
| `reg_tmon` | code | Heat: light throttling now; CATTRIP was high since power-up. | ok | ok | - | - | - | older |
| `reg_smemsa` | code | Start of the scratchpad: there is none. | ok | ok | - | - | - | older |
| `reg_smemsz` | code | Size of the scratchpad: there is none. | ok | ok | - | - | - | older |
| `reg_fiosa` | code | Flash starts at address 0. | ok | ok | - | - | - | older |
| `reg_fiosz` | code | A quarter of the channel for each port, in 4 KiB; every port reaches the whole channel. | ok | ok | - | - | - | older |
| `reg_smsz` | code | The smart log has 128 bytes, format 1. | ok | ok | - | - | - | older |
| `reg_vstsz` | code | Telemetry: snapshots of 64 bytes, 16 are kept, one every minute. | ok | ok | - | - | - | older |
| `reg_esz` | code | An entry of the error logs has 16 bytes, format 1. | ok | ok | - | - | - | older |
| `reg_enc` | code | Entries of the error logs: 32 for the link, 64 for the flash. | ok | ok | - | - | - | older |
| `reg_tmr0` | code | Time limit for the 64 parts of a 4 KiB write: 1,000 us; value 0: none. | ok | ok | - | - | - | older |
| `reg_tmr1` | code | Regular reads may wait so long for each other; 0: not at all. | ok | ok | - | - | - | older |
| `reg_tmrx` | code | Timers 2 to 15 are not used and read 0. | ok | ok | - | - | - | older |
| `reg_lockout` | code | Write 1: the direct access port is dead until the power goes; no reset opens it. | ok | ok | - | - | - | older |
| `reg_maxpec` | code | Rated program and erase cycles of a block: 50,000. | ok | ok | - | - | - | older |
| `reg_avgpec` | code | Average erase cycles of the blocks in use. | ok | ok | - | - | - | older |
| `reg_redcap` | code | 1: blocks have been retired. | ok | ok | - | - | - | older |
| `reg_tttemp` | code | Heat: severe from 100 C, light from 84 C, back to normal below 80 C (60 C + n/2). | ok | ok | - | - | - | older |
| `reg_vid` | code | Mark and version of the vendor registers. | ok | ok | - | - | - | older |
| `reg_geo_r1` | code | Core dies of the channel. | ok | ok | - | - | - | older |
| `reg_geo_r2` | code | Banks (planes) of a core die. | ok | ok | - | - | - | older |
| `reg_geo_r3` | code | Pages of a block. | ok | ok | - | - | - | older |
| `reg_geo_r4` | code | Pieces of 64 bytes of a page. | ok | ok | - | - | - | older |
| `reg_geo_r5` | code | Pages from one page of a block to the next one of it. | ok | ok | - | - | - | older |
| `reg_maxdlu` | code | Writes of 4 KiB that may be under way. | ok | ok | - | - | - | older |
| `reg_zones` | code | Zones of the channel. | ok | ok | - | - | - | older |
| `reg_zonesz` | code | Pages of a zone. | ok | ok | - | - | - | older |
| `reg_admid` | code | The AXI ID to keep for ADMIN commands. | ok | ok | - | - | - | older |
| `reg_rdcfg` | code | Reading: retries and the advice to refresh. | ok | ok | - | - | - | older |
| `reg_blkcfg` | code | Blocks: rewrite beside the old data, limit of lost pages. | ok | ok | - | - | - | older |
| `reg_rdlim` | code | Reads of a block after which it should be refreshed. | ok | ok | - | - | - | older |
| `reg_wrcfg` | code | Writing: units under way, planes that program or erase at a time. | ok | ok | - | - | - | older |
| `reg_thcfg` | code | Heat control: both parts of the controller and the temperature of the shutdown. | ok | ok | - | - | - | older |
| `reg_thper` | code | Cycles between two steps of the heat control. Every value is taken: 0 counts as 1, and below 40 one step follows right behind the other. | ok | ok | - | - | - | older |
| `reg_thgap` | code | Heat control: smallest and largest gap between two senses. | ok | ok | - | - | - | older |
| `reg_stat` | code | State of the channel in detail. | ok | ok | - | - | - | older |
| `reg_temp` | code | Temperature and the share of the full rate that is allowed. | ok | ok | - | - | - | older |
| `reg_copy` | code | Number of the newest saved copy of the tables. | ok | ok | - | - | - | older |
| `reg_job` | code | How the jobs in the background go: the answer 0x0 to a Secure Erase only says that it has begun. | ok | ok | - | - | - | older |
| `reg_pecnow` | code | Most erase cycles that a block has had. | ok | ok | - | - | - | older |
| `reg_blocks` | code | Blocks out of use. | ok | ok | - | - | - | older |
| `reg_spare` | code | Spare blocks of the plane that has the fewest. | ok | ok | - | - | - | older |
| `reg_istat` | code | Causes of the interrupt, see interrupt_cause. | ok | ok | - | - | - | older |
| `reg_imask` | code | 1: this cause raises the interrupt. | ok | ok | - | - | - | older |
| `reg_logkind` | code | Kinds of events that go into the error log, one bit each, see event_kind. | ok | ok | - | - | - | older |
| `reg_ctrl` | code | Write 1: do it once. | ok | ok | - | - | - | older |
| `reg_nerr` | code | Number of the newest entry of the flash error log. | ok | ok | - | - | - | older |
| `reg_nlink` | code | Number of the newest entry of the link error log. | ok | ok | - | - | - | older |
| `reg_nsnap` | code | Number of the newest telemetry snapshot. | ok | ok | - | - | - | older |
| `reg_nlost` | code | Events that could not be written down. | ok | ok | - | - | - | older |
| `reg_time` | code | Microseconds since power-up, the lower half. | ok | ok | - | - | - | older |
| `reg_jobz` | code | Zones for the jobs of CTRL, one bit each. | ok | ok | - | - | - | older |
| `reg_scratch` | code | For the host, no effect. | ok | ok | - | - | - | older |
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
| `first_number` | const | 1 : The first flit after a start has number 1. 0 is not a number. | ok | - | - | - | - | ok |
| `last_number` | const | 255 : Behind number 255 comes number 1 again. | ok | ok | - | - | - | - |
| `flits_under_way` | const | 127 : At most 127 flits are on the way without an acknowledgement, less than half of the numbers. | ok | ok | - | - | - | - |
| `crc_polynomial` | const | 32773 : The CRC of a flit is x^16 + x^15 + x^2 + 1 with a start value of 0. | ok | ok | - | - | - | - |
| `retry_places` | const | 64 : The retry buffer keeps 64 flits. | ok | ok | - | - | - | - |
| `acknowledge_flits` | const | 8 : An acknowledgement goes out after 8 good flits at the latest. | ok | ok | - | - | - | - |
| `replay_time` | const | 375 cycles: When nothing is acknowledged for 375 cycles, the flits on the way are sent again. One reason starts one repeat. | ok | - | - | - | - | ok |
| `flit_kind` | code | What the number in the header of a flit says. | ok | ok | - | - | - | - |
| `link_given_up` | code | Why the adapter has given up the link. | ok | ok | - | - | - | - |
| `ack_never_zero` | invariant | An acknowledgement never names flit 0. | ok | - | - | - | - | ok |
| `number_never_zero` | invariant | The receiver never waits for flit 0 and never reports it as the last good one. | ok | - | - | - | - | ok |
| `timer_starts_again` | invariant | When the time limit has started a repeat, it counts from 0 again. | ok | - | - | - | - | ok |
| `planted_faults_adapter` | limit | The bench of the UCIe adapter finds every fault that was planted in it. | - | - | - | - | - | ok |
| `link_starts_every_time` | limit | Every one of the 16 channels gets its link after power-up and after BUCR type 01, whichever end sends its first flit first. | - | - | - | - | - | ok |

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
| `planted_faults_attention` | limit | The bench of the attention tile finds every fault that was planted in it. | - | - | - | - | - | ok |
| `planted_faults_vector` | limit | The bench of the vector tile finds every fault that was planted in it. | - | - | - | - | - | ok |
| `steps_in_documents` | limit | The documents repeat the tokens per second that the model of a whole step has stored. | - | - | - | ok | - | ok |
| `heat_in_documents` | limit | The documents repeat the speeds for hours that model/heat.py has stored. | - | - | - | ok | - | ok |
| `heat_3d_in_documents` | limit | The documents repeat the speeds for hours that model/heat_3d.py has stored. | - | - | - | ok | - | ok |

## What differs

- `rated_cycles` model/step/package.py:130: 100000 (the rule says 50000 cycles)
- `rated_cycles` docs/npu_hbf_design.md:345: 100,000 (the rule says 50000 cycles)
- `rated_cycles` docs/hbf_base_die.md:113: 100,000 (the rule says 50000 cycles)
- `table_planes` rtl/hbf/hbf_mgt_pkg.sv:11: 2 (the rule says 8)
- `planes_of_a_channel` rtl/hbf/hbf_boot.sv:129 (PL_LG = 9, BLK_LG = 10, LB_W = 3, SPARES = 4 is taken)
- `pages_of_a_block` rtl/hbf/hbf_boot.sv:129 (PL_LG = 4, BLK_LG = 2, LB_W = 3, SPARES = 2 is taken)
- `pages_of_a_block` rtl/hbf/hbf_boot.sv:129 (PL_LG = 7, BLK_LG = 11, LB_W = 5, SPARES = 4 is taken)
- `planes_with_tables` rtl/hbf/hbf_boot.sv:129 (TP_LG = 1 is taken)
- `planes_with_tables` rtl/hbf/hbf_boot.sv:129 (TP_LG = 4 is taken)
- `reads_at_3us` model/explore.py:90: 174.8 (measured 174.6 GB/s)
- `clock_slow` results/layout.json: 738 (hbf_blk cg_v3 1000, instead of at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_slow` results/layout.json: 690 (hbf_ecc_dec TAG_W7_cg_hard_d2 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 793 (hbf_rd_dir PL_LG7NP_Q0LAT_Q0_cg_hard_p3 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 725 (hbf_rd_lane 1000, instead of at least 1000 MHz; nobody wrote down on which sources it ran)
- `clock_slow` results/layout.json: 734 (hbf_rd_port PL_LG7XD3_cg_hard_p3 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 870 (hbf_sbreg_host cg 900, instead of at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_slow` results/layout.json: 793 (hbf_wr_ctl cg_v2_e1 1000, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 841 (hbf_wr_dir cg_hard_v4 900, instead of at least 1000 MHz)
- `clock_slow` results/layout.json: 736 (hbf_wr_pln cg_hard 900, instead of at least 1000 MHz; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: -8 (hbf_die_aon cg_hard 5000, instead of at least 0 ps; an earlier run, the sources have changed since)
- `planted_faults_read` results/hbf_read_bugs.json: 19 (instead of 60)
- `planted_faults_channel` results/hbf_top_bugs.json: 2 (instead of 62)
- `planted_faults_boot` results/hbf_boot_mutants.json: 0 (contents kept although the newest copy was damaged, instead of at least 1)
- `planted_faults_boot` results/hbf_boot_mutants.json: 0 (failed program taken as good, instead of at least 1)
- `planted_faults_boot` results/hbf_boot_mutants.json: 0 (news during a copy forgotten, instead of at least 1)

## What is missing

- `always_on_clock` docs/hbf_base_die.md~which has a clock of (\d+) MHz (no such words)
- `clock_always_on` results/layout.json (2 rows fit {'node': 'asap7', 'block': 'hbf_die_aon'})
- `hold_typical` results/layout.json (pe_group_fp4 1000: no value hold_wns_ps_TT)
- `hold_slow` results/layout.json (pe_group_fp4 1000: no value hold_wns_ps_SS)
- `hold_fast` results/layout.json (pe_group_fp4 1000: no value hold_wns_ps_FF)
- `planted_faults_die` results/hbf_die_bugs.json (no such file: nobody has measured it, or the last run failed)

## Passed on older sources or never run

- `channels` tb/hbf_die/test_die.py::test_ready (python tb/hbf_die/run.py func NCH=3)
- `zones` tb/hbf_csr/test_cmd.py::erase (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `zones` tb/hbf_csr/test_cmd.py::remap (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `nand_program_time` tb/hbf_wr/test_wr_rate.py::program (no stored result has it)
- `ecc_corrects` tb/hbf_ecc/test_ecc.py::test_random_1_to_6 (no stored result has it)
- `ecc_corrects` tb/hbf_ecc/test_ecc.py::test_seven (no stored result has it)
- `ecc_erased_zeros` tb/hbf_ecc/test_ecc.py::test_erased (no stored result has it)
- `ecc_erased_zeros` tb/hbf_ecc/test_ecc.py::test_programmed_never_erased (no stored result has it)
- `writes_under_way` tb/link/test_link.py::page_in_single_writes (python tb/ucie/adapter/run.py link func)
- `writes_under_way` tb/hbf_die/test_die_link.py::test_link_single_writes (python tb/hbf_die/run.py stack NCH=2)
- `read_waits_for_write` tb/hbf_csr/test_route.py::read_does_not_wait_for_ever (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `read_waits_for_write` tb/hbf_csr/test_route.py::read_after_write (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `admin_id` tb/hbf_csr/test_route.py::admin_passes_slow_flash (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `reset_key` tb/hbf_csr/test_cmd.py::reset_command (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `reset_key` tb/hbf_die/test_die.py::test_bucr (python tb/hbf_die/run.py func NCH=2)
- `command_type` tb/hbf_csr/test_cmd.py::unknown (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `command_type` tb/hbf_csr/test_route.py::mixed (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `refusal_info` tb/hbf_csr/test_route.py::not_ready (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `refusal_info` tb/hbf_csr/test_route.py::on_and_off (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `admin_opcode` tb/hbf_csr/test_cmd.py::unknown (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `admin_opcode` tb/hbf_csr/test_cmd.py::random_commands (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `admin_answer` tb/hbf_csr/test_cmd.py::erase (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `admin_answer` tb/hbf_csr/test_cmd.py::remap (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `admin_answer` tb/hbf_csr/test_cmd.py::log_pages (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `admin_answer` tb/hbf_csr/test_cmd.py::bist_and_capacity (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `admin_answer` tb/hbf_csr/test_cmd.py::nobody_answers (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `admin_answer` tb/hbf_csr/test_regs.py::features (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `sideband_answer` tb/hbf_die/test_die.py::test_sideband_packets (python tb/hbf_die/run.py func NCH=3)
- `fdi_state` tb/link/test_link.py::link_lost (python tb/ucie/adapter/run.py link func)
- `table_job` tb/hbf_csr/test_cmd.py::jobs_of_ctrl (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `event_kind` tb/hbf_csr/test_log.py::errors_of_all_sources (SEED=1-3 python tb/hbf_csr/run.py log PL_LG=4)
- `interrupt_cause` tb/hbf_csr/test_log.py::interrupt (SEED=1-3 python tb/hbf_csr/run.py log PL_LG=4)
- `link_event` tb/hbf_die/test_die.py::test_bucr (python tb/hbf_die/run.py func NCH=2)
- `link_event` tb/hbf_die/test_die.py::test_link_error (python tb/hbf_die/run.py func NCH=3)
- `table_event` tb/hbf_boot/test_hbf_boot.py::damage (no stored result has it)
- `table_event` tb/hbf_boot/test_hbf_boot.py::silent (no stored result has it)
- `table_event` tb/hbf_boot/test_hbf_boot.py::foreign (SEED=1-1 CASE=foreign python tb/hbf_boot/run.py boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2)
- `reset_needs_the_key` tb/hbf_csr/test_cmd.py::reset_command (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `units_stay_in_range` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `planes_may_always_write` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `wear_levelling_known` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `lockout_stays` tb/hbf_csr/test_regs.py::things_that_happen (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `read_settings_stand_still` tb/hbf_csr/test_regs.py::read_settings_wait (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `read_settings_stand_still` tb/hbf_csr/test_route.py::settings_under_traffic (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `reset_type_stands_still` tb/hbf_csr/test_cmd.py::reset_command (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `reset_type_stands_still` tb/hbf_die/test_die.py::test_second_bucr (python tb/hbf_die/run.py func NCH=3)
- `flash_gets_only_flash` tb/hbf_csr/test_route.py::mixed (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `closed_means_closed` tb/hbf_csr/test_route.py::on_and_off (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `closed_means_closed` tb/hbf_csr/test_route.py::severe (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `read_answers_stand` tb/hbf_csr/test_route.py::nobody_takes_the_answers (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `write_answers_stand` tb/hbf_csr/test_route.py::nobody_takes_the_answers (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `flush_ends_empty` tb/hbf_csr/test_route.py::link_lost (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `flush_ends_empty` tb/hbf_csr/test_route.py::flush_behind_the_last_answer (SEED=1-3 python tb/hbf_csr/run.py route PL_LG=4)
- `cattrip_with_severe` tb/hbf_boot/test_hbf_boot.py::cattrip_stays (no stored result has it)
- `cattrip_pin_waits` tb/hbf_die/test_die.py::test_heat (python tb/hbf_die/run.py func NCH=3)
- `reads_at_3us` results/hbf_read_bandwidth.json: 174.6 (bound at least 173 GB/s; 2026-12-25 04:59 UTC, the sources have changed since)
- `stack_rate_over_the_link` results/link_stack.json: 3482.6 (bound at least 3072 GB/s; 2026-12-25 04:59 UTC, the sources have changed since)
- `die_through_the_link` tb/hbf_die/test_die_link.py::test_link_rate (python tb/hbf_die/run.py stack NCH=2)
- `lost_bits` tb/hbf_ecc/test_ecc_stat.py::test_stat (no stored result has it)
- `ready_in_time` tb/hbf_boot/test_hbf_boot_time.py::start_times (python tb/hbf_boot/run.py time PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 LIMIT=16000000 REST_LG=10 AGE_LG=44)
- `ready_with_silent_planes` tb/hbf_boot/test_hbf_boot.py::silent_times (no stored result has it)
- `results_are_exact` results/m4_ROWS2_HA_W17_MEM_LG21_3us_seq1.json: 0 (bound at most 0; nobody wrote down on which sources it ran)
- `clock_typical` results/layout.json: 1094 (hbf_blk cg_v3 1000, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_typical` results/layout.json: 1107 (hbf_rd_lane 1000, bound at least 1000 MHz; nobody wrote down on which sources it ran)
- `clock_typical` results/layout.json: 1626 (hbf_sbreg cg 900, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_typical` results/layout.json: 1313 (hbf_sbreg_host cg 900, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `clock_typical` results/layout.json: 1092 (hbf_wr_pln cg_hard 900, bound at least 1000 MHz; nobody wrote down on which sources it ran)
- `clock_slow` results/layout.json: 1099 (hbf_sbreg cg 900, bound at least 1000 MHz; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 28.6 (bch_enc cg 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 32.5 (fp8_row cg 860, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 13.2 (hbf_blk cg_v3 1000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 2.6 (hbf_die_aon cg_hard 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 23.8 (hbf_die_aon cg_hard_e1 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 43.4 (hbf_rd_lane 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 44 (hbf_sbreg cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 49.9 (hbf_sbreg_host cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_typical` results/layout.json: 34 (hbf_wr_pln cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 54 (pe_row 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 18.8 (pe_row_fp4 cg_hard 800, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_typical` results/layout.json: 47.3 (pe_row_fp4 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 46.1 (bch_enc cg 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 49.5 (fp8_row cg 860, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 26.3 (hbf_blk cg_v3 1000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 15.4 (hbf_die_aon cg_hard 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 46.7 (hbf_die_aon cg_hard_e1 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 64.5 (hbf_rd_lane 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 62.7 (hbf_sbreg cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 73.9 (hbf_sbreg_host cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_slow` results/layout.json: 55.3 (hbf_wr_pln cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 16.4 (pe_row 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 33.1 (pe_row_fp4 cg_hard 800, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_slow` results/layout.json: 26 (pe_row_fp4 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 16.2 (bch_enc cg 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 20.2 (fp8_row cg 860, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 2.6 (hbf_blk cg_v3 1000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 7.1 (hbf_die_aon cg_hard_e1 5000, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 29.2 (hbf_rd_lane 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 29.1 (hbf_sbreg cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 34 (hbf_sbreg_host cg 900, bound at least 0 ps; an earlier run, the sources have changed since)
- `hold_fast` results/layout.json: 18.6 (hbf_wr_pln cg_hard 900, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 37.1 (pe_row 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 10 (pe_row_fp4 cg_hard 800, bound at least 0 ps; nobody wrote down on which sources it ran)
- `hold_fast` results/layout.json: 32 (pe_row_fp4 1000, bound at least 0 ps; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (bch_enc cg 1000, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (fp8_row cg 860, bound at most 0; nobody wrote down on which sources it ran)
- `no_routing_violations` results/layout.json: 0 (hbf_blk cg_v3 1000, bound at most 0; an earlier run, the sources have changed since)
- `no_routing_violations` results/layout.json: 0 (hbf_die_aon cg_hard 5000, bound at most 0; an earlier run, the sources have changed since)
- `no_routing_violations` results/layout.json: 0 (hbf_die_aon cg_hard_e1 5000, bound at most 0; an earlier run, the sources have changed since)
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
- `reg_buccap` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_buccap` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_vs` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_vs` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_bucc` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_bucc` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_bucsts` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_bucsts` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_bucr` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_bucr` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_bucr` tb/hbf_csr/test_cmd.py::reset_command (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `reg_bucr` tb/hbf_die/test_die.py::test_bucr (python tb/hbf_die/run.py func NCH=2)
- `reg_tmon` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmon` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmon` tb/hbf_csr/test_regs.py::things_that_happen (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_smemsa` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_smemsa` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_smemsz` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_smemsz` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_fiosa` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_fiosa` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_fiosz` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_fiosz` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_smsz` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_smsz` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_vstsz` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_vstsz` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_esz` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_esz` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_enc` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_enc` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmr0` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmr0` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmr0` tb/hbf_csr/test_tmr.py::every_unit (python tb/hbf_csr/run.py tmr)
- `reg_tmr0` tb/hbf_csr/test_regs.py::settings_reach_their_places (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmr1` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmr1` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmr1` tb/hbf_csr/test_tmr.py::every_unit (python tb/hbf_csr/run.py tmr)
- `reg_tmrx` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tmrx` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_lockout` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_lockout` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_lockout` tb/hbf_csr/test_regs.py::things_that_happen (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_maxpec` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_maxpec` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_avgpec` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_avgpec` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_redcap` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_redcap` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tttemp` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tttemp` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_tttemp` tb/hbf_csr/test_regs.py::settings_reach_their_places (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_vid` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_vid` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r1` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r1` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r2` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r2` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r3` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r3` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r4` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r4` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r5` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_geo_r5` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_maxdlu` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_maxdlu` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_zones` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_zones` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_zonesz` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_zonesz` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_admid` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_admid` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_rdcfg` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_rdcfg` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_rdcfg` tb/hbf_csr/test_regs.py::read_settings_wait (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_rdcfg` tb/hbf_csr/test_regs.py::settings_reach_their_places (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_blkcfg` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_blkcfg` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_rdlim` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_rdlim` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_wrcfg` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_wrcfg` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_wrcfg` tb/hbf_csr/test_regs.py::settings_reach_their_places (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_thcfg` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_thcfg` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_thper` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_thper` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_thgap` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_thgap` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_stat` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_stat` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_temp` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_temp` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_copy` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_copy` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_job` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_job` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_job` tb/hbf_csr/test_cmd.py::jobs_of_ctrl (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `reg_job` tb/hbf_csr/test_cmd.py::erase (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `reg_pecnow` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_pecnow` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_blocks` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_blocks` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_spare` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_spare` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_istat` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_istat` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_istat` tb/hbf_csr/test_log.py::interrupt (SEED=1-3 python tb/hbf_csr/run.py log PL_LG=4)
- `reg_imask` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_imask` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_imask` tb/hbf_csr/test_log.py::interrupt (SEED=1-3 python tb/hbf_csr/run.py log PL_LG=4)
- `reg_logkind` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_logkind` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_ctrl` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_ctrl` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_ctrl` tb/hbf_csr/test_cmd.py::jobs_of_ctrl (SEED=1-2 python tb/hbf_csr/run.py cmd PL_LG=4 ASK_LG=12 OLD_LG=13 RUN_LG=14)
- `reg_ctrl` tb/hbf_csr/test_log.py::telemetry (SEED=1-3 python tb/hbf_csr/run.py log PL_LG=4)
- `reg_nerr` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nerr` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nlink` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nlink` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nsnap` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nsnap` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nlost` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nlost` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_nlost` tb/hbf_csr/test_log.py::lost_events (SEED=1-3 python tb/hbf_csr/run.py log PL_LG=4)
- `reg_time` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_time` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_jobz` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_jobz` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_scratch` tb/hbf_csr/test_regs.py::after_reset (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_scratch` tb/hbf_csr/test_regs.py::every_bit (SEED=1-3 python tb/hbf_csr/run.py regs PL_LG=4)
- `reg_id` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_sts` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_rid` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_maddr` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_maddr` tb/hbf_die/test_die.py::test_maddr (python tb/hbf_die/run.py func NCH=3)
- `reg_pwr` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_uconfig` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_cap` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_vpr` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_vstart` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_volt` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_volt_ok` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_volt_ok` tb/hbf_die/test_die.py::test_power_up (python tb/hbf_die/run.py func NCH=3)
- `reg_volt_ok` tb/hbf_die/test_die.py::test_steps_left_out (python tb/hbf_die/run.py func NCH=3)
- `reg_die` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)
- `reg_channels` tb/hbf_die/host.py (0x24C is not in the table AON)
- `reg_channels` tb/hbf_die/host.py (0x250 is not in the table AON)
- `reg_channels` tb/hbf_die/host.py (0x258 is not in the table AON)
- `reg_channels` tb/hbf_die/test_die.py::test_always_on_registers (python tb/hbf_die/run.py func NCH=3)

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
- `crossings_with_a_method`: results/hbf_die_cdc.json does not say on which sources it was measured
- `planted_faults_write`: results/hbf_wr_bugs.json does not say on which sources it was measured
- `planted_faults_blocks`: results/hbf_blk_bugs.json does not say on which sources it was measured
- `planted_faults_control`: results/hbf_csr_bugs.json does not say on which sources it was measured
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
- `retry_places`: no test is named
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
