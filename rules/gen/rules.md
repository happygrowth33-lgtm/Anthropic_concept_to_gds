# Rules

Written by rules/gen.py from rules/*.toml. Changes belong there, not here. `rules/matrix.md` shows who keeps them.

245 rules: 78 numbers, 93 tables of codes and registers, 9 ranges of parameters, 26 properties, 39 bounds of measured values. `l.` is a line of the text version of the specification, a decision stands in `docs/design/hbf_die_errata.md`.

## HBF base die

### Numbers

| Rule | Value | What it says | Source |
|---|---|---|---|
| `channels` | 16 | A stack has 16 host channels, each with a UCIe module of its own. | table 2, l. 586 |
| `channel_rate` | 192 GB/s | One channel carries 192 GB/s of data in speed grade 3. | table 2, l. 581-589: 32 GT/s x 64 bit x 75 % |
| `stack_rate` | 3.072 TB/s | A stack in speed grade 3 carries 3.072 TB/s. | tables 2 and 4, l. 589, l. 609 |
| `stack_rate_low` | 0.384 TB/s | A stack in speed grade 1 (8 GT/s) carries 0.384 TB/s. | table 4, l. 607 |
| `stack_rate_mid` | 1.536 TB/s | A stack in speed grade 2 (16 GT/s) carries 1.536 TB/s. | table 4, l. 608 |
| `stack_bytes` | 549,755,813,888 bytes | A stack holds 512 GiB. | table 3, l. 596: 512 GiB |
| `page_bytes` | 4,096 bytes | A page, the unit of every write and of the longest burst, has 4,096 bytes. | table 3, l. 595 |
| `id_bits` | 14 | AXI IDs have 14 bits at the host's side of the base die. | table 11, l. 2138 |
| `address_bits` | 36 | AXI addresses have 36 bits. | table 11, l. 2139 |
| `user_bits` | 9 | All AXI user signals have 9 bits. | table 11, l. 2148, l. 2174 |
| `resp_bits` | 3 | RRESP and BRESP have 3 bits. | table 11, l. 2113, l. 2126 |
| `planes` | 128 | A channel has 128 planes: at a read time of 2 us this fills the link. | decision R1; plan, sizes |
| `block_pages` | 1,024 | A block has 1,024 pages (4 MiB). | decision R1; plan, sizes |
| `plane_blocks` | 64 | The host sees 64 blocks of each plane. | plan, sizes; decision, checked: 16 x 32 GiB |
| `spare_blocks` | 4 | Every plane has 4 spare blocks. | plan, sizes; l. 2529-2531 |
| `zone_blocks` | 2 | A zone has two blocks of every plane, 1 GiB. | plan, zones; decision, checked: zones of 1 GiB |
| `zones` | 32 | A channel has 32 zones, one for each bit of the bitmap of a Secure Erase. | l. 1584-1620: a bitmap of 32 zones |
| `page_address_bits` | 23 | A page of a channel has a number of 23 bits: page of the block, block, plane. | 5.7, l. 2550-2566; decision, checked: page address |
| `pending_units` | 64 | A channel takes 64 writes of 4 KiB at a time; the 65th gets status 0x4. | 11.5.2.4, l. 5158; decision W2 |
| `nand_read_time` | 2,000 ns | The base configuration reads a page of the array in 2 us (assumption). | plan, times; docs/npu_hbf_design.md, section 4 |
| `nand_program_time` | 75,000 ns | A page is programmed in 75 us (assumption). | plan, times |
| `nand_erase_time` | 3,000,000 ns | A block is erased in 3 ms (assumption). | plan, times |
| `nand_start_time` | 100,000 ns | The core dies are ready 100 us after power-up (assumption). | plan, core die pins: 100 us after power-up, 10 us later |
| `nand_reset_time` | 10,000 ns | The core dies are ready 10 us after a RESET command (assumption). | plan, core die pins: 100 us after power-up, 10 us later |
| `read_limit` | 500,000 reads | After 500,000 reads a block should be written again. | decision, registers of this product (RDLIM); l. 2336-2339 |
| `rated_cycles` | 50,000 cycles | A block stands 50,000 programs and erases. | decision R2; table 33, l. 4621-4626: product specific |
| `read_energy` | 8 pJ/bit | Reading takes 8 pJ per bit. | assumption: measured on another flash prototype (arXiv 2607.10186); other papers use 3 to 30 |
| `heat_rate` | 0.6 TB/s | For hours a stack of 16 dies may be read at 0.6 TB/s: the hottest place of its flash then has 85 C, with liquid of 35 C and 8 pJ per bit. | model/heat.py: the middle of 400 draws, 0.47 to 0.79; nobody has measured it; decision d_heat |
| `ecc_corrects` | 6 | The code corrects up to 6 wrong cells in the code word of 64 bytes. | table 33, l. 4617: UBER 1e-16; plan, error correction |
| `ecc_word_cells` | 576 | A code word takes 576 cells: 512 of data, 60 of the code, 1 parity, 3 that are 0. | plan, error correction |
| `ecc_field` | 1,033 | The code works in the field of 2^10 elements with the polynomial x^10 + x^3 + 1. | plan, error correction |
| `ecc_erased_zeros` | 8 | A word with at most 8 cells that are 0 counts as erased. | l. 2387-2389; plan, error correction |
| `reads_under_way` | 64 | The link hands on 64 reads of each port at a time. | plan, link; l. 2954-2967 |
| `writes_under_way` | 128 | The base die builds its link for 128 writes of a port that are under way; a page in 64 single writes needs 64 of them. | decision 7; decision 12:51, point 2 |
| `read_waits_for_write` | 256 cycles | A read waits 256 cycles for an older write to its page at the same port, then it is answered with 0xA. | decision 06:23, csr 1 |
| `admin_id` | 16,383 | The AXI ID kept for ADMIN commands has all bits set. | l. 1460-1462; decision 06:23, csr 3 |
| `reset_key` | 4,735,558 | Only a write of 0x484246 ("HBF") to BUCR[31:8] starts a reset. | l. 3111-3115 |
| `stop_time_limit` | 5 ms | A reset or a loss of power waits at most 5 ms for the tables to be saved. | decision D13; decision R3 |
| `reset_pulse` | 21 cycles | A pulse at RESETBD_n counts from 21 cycles of the reference clock on (105 ns at 200 MHz). | table 23, l. 3530: tRSTF 100 ns |
| `always_on_clock` | 200 MHz | The always-on part counts its times at 200 MHz; at a slower reference clock they get longer, never shorter. | decision D13: 1,000,000 cycles at 200 MHz |
| `sideband_credits` | 4 | Each side of the sideband may have 4 requests under way. | plan, sideband |
| `read_counter_bits` | 20 | The reads of a physical block are counted in 20 bits. | decision, checked: widths of phy_t |
| `wear_counter_bits` | 16 | The erase cycles of a physical block are counted in 16 bits. | decision, checked: widths of phy_t |
| `physical_block_bits` | 7 | A physical block of a plane has a number of 7 bits. | plan, tables |
| `table_magic` | 1,212,302,932 | A saved copy of the tables begins with "HBFT". | plan, saved tables |
| `table_version` | 1 | The form of the saved tables has version 1. | plan, saved tables |
| `table_planes` | 8 | The saved tables lie in 8 planes, each with a block of its own for them. | plan, saved tables; notes of hbf_boot: eight planes |
| `lookup_delay` | 1 cycles | The block table answers a read exactly 1 cycle after the question. | plan, core die pins: exactly 1 cycle later |
| `lookup_delay_at_the_pins` | 4 cycles | At the pins of the read path and of the write path the answers of the look-ups stand exactly 4 cycles after the question. | layout of the channel, decision of 25 December, 07:01: registers in the long ways |
| `place_delay` | 2 cycles | The block table tells the physical block of a page exactly 2 cycles after the question of the command bus. | plan, core die pins: exactly 2 cycles later |

### Codes

**`command_type`** AxUSER[1:0] says what a command is for; the answer repeats it in xUSER[1:0]. (table 8, l. 1378-1387, l. 1408-1416)

0x0 flash, 0x1 scratchpad, 0x2 admin, 0x3 reserved

**`read_status`** RUSER[5:2] tells how a read ended. (table 12, l. 2316-2421)

0x0 ok, 0x1 address, 0x2 restricted, 0x3 field, 0x4 lost, 0x5 corrected, 0x6 retry, 0x7 erased, 0x8 retired, 0x9 blocked, 0xA pending; reserved: 0xB, 0xC; vendor: 0xD, 0xE, 0xF

**`read_info`** RUSER[8:6] says more: too many reads or poor health with 0x4 and 0x5, what is retired with 0x8, 1 with 0x9. (table 12, l. 2335-2411)

0x1 count, 0x2 health, 0x1 block, 0x1 severe

**`refusal_info`** Status 0x2 of a read and 0xD of a write say in the info why flash is closed. (l. 2328-2330: vendor-specific info; decision T5)

0x1 off, 0x2 starting, 0x3 stopping, 0x4 dead

**`write_status`** BUSER[8:2] tells how a write ended: status + 16 x info. (table 13, l. 2433-2547; decisions W1 to W3)

0x00 ok, 0x01 address, 0x02 overlap, 0x03 field, 0x04 too many, 0x05 too late, 0x16 page skipped, 0x26 page before failed, 0x07 program failed, 0x18 block retired, 0x19 severe, 0x3D stopped; reserved: 0xA, 0xB, 0xC; vendor: 0xD, 0xE, 0xF

**`axi_resp`** xRESP is 2 (SLVERR) with every status that brings no valid data, 0 with 0x0 and 0x5. (tables 10 and 11, l. 2113, l. 2126; AXI)

0x0 okay, 0x2 slverr

**`admin_opcode`** AxADDR[7:0] of an ADMIN command is its opcode; 256 is added here for the commands on the write channel. (table 9, l. 1465-1491)

0x101 set feature, 0x002 get feature, 0x103 secure erase, 0x004 get log page, 0x107 bist, 0x108 zone remapping, 0x009 ucie errors, 0x00A reduced capacity, 0x020 register read, 0x120 register write

**`admin_answer`** What the ADMIN commands answer: status + 16 x info; 1 to 3 as the text of each command says, 0x4 with an info of ours. (l. 1517-1523, l. 1564-1567, l. 1621-1627, l. 1675-1681, l. 1746-1756, l. 1834-1842, l. 1898-1911, l. 1982-1989; decisions R5, R7, R8)

0x00 good, 0x01 first, 0x02 second, 0x03 third, 0x05 not host levelled, 0x24 not ready, 0x34 no answer, 0x44 job failed, 0x54 wrong length, 0x64 other job, 0x66 exchange beside job, 0x36 reads do not end

**`sideband_answer`** Status of a completion on the sideband. (5.8; UCIe, completions)

0x0 good, 0x1 unsupported, 0x4 abort, 0x6 too late

**`fdi_state`** The states that the adapter shows to the protocol layer. (5.1; UCIe, states of the FDI)

0x0 reset, 0x1 active, 0x3 pmnak, 0x9 link reset, 0xA link error, 0xB retrain, 0xC disabled

**`flash_command`** Commands to the core dies. (plan, core die pins)

0x0 sense, 0x1 program, 0x2 erase, 0x3 drop, 0x4 reset

**`table_request`** What the write path asks the block table. (plan, write path and block table)

0x0 ask, 0x1 open, 0x2 done, 0x3 fail, 0x4 erase fail

**`table_job`** Jobs of the block table. (plan, jobs of ADMIN commands; decision K10)

0x0 swap, 0x1 erase, 0x2 clear, 0x3 free

**`block_state`** State of a physical block in the tables. (plan, tables)

0x0 free, 0x1 used, 0x2 bad, 0x3 table

**`event_kind`** Kinds of events in the error log; the same numbers are the causes 1 to 10 of the interrupt. (plan, events; 5.2.4.4)

0x1 read, 0x2 program, 0x3 erase, 0x4 rewrite, 0x5 retired, 0x6 spare, 0x7 heat, 0x8 link, 0x9 tables, 0xA job

**`interrupt_cause`** Bits of ISTAT and IMASK. (plan, interrupt; table 11, l. 2137)

0x0 dropped, 0x1 read, 0x2 program, 0x3 erase, 0x4 rewrite, 0x5 retired, 0x6 spare, 0x7 heat, 0x8 link, 0x9 tables, 0xA job, 0xB ready, 0xC stopped, 0xD dead, 0xE snapshot

**`start_kind`** How the last start went (STAT.START). (decision R12; STAT.START; decision 08:50, point 7)

0x0 running, 0x1 new device, 0x2 contents lost, 0x3 contents kept, 0x4 warm, 0x5 from marks

**`link_event`** Code of an event of kind 8 (link). (plan, events; decision of 25 December 15:30)

0x1 up, 0x2 retrain, 0x3 phy, 0x4 protocol, 0x5 capabilities, 0x6 time, 0x7 retry, 0x8 inside, 0x9 packet, 0xA soft 00, 0xB soft 01, 0xC partner reset

**`table_event`** Code of an event of kind 9 (tables). (plan, saved tables)

0x1 older copy, 0x2 rebuilt, 0x3 foreign, 0x4 table block failed, 0x5 not saved, 0x6 dies silent, 0x7 contents given up

**`reset_cause`** Why a channel was last reset (always-on register 0x25C). (plan, resets; 5.9.2.5)

0x0 power, 0x1 pin, 0x4 adapter, 0x5 link, 0x6 channel, 0x7 link took channel

**`heat_stage`** The four stages of the heat control. (table 34, l. 4642-4655)

0x0 normal, 0x1 light, 0x2 severe, 0x3 shutdown

### Registers of a channel

| Offset | Register | Bits | Field | Access | After a reset | Meaning |
|---|---|---|---|---|---|---|
| 0x000 | **BUCCAP** |  |  |  |  | What the channel can do. (5.9.2.1, l. 2929-3015) |
|  |  | 43:40 | NCDU | RO | 0x2 | 4 core dies per channel (decision R1) |
|  |  | 39:36 | NCBB | RO | 0x1 | 2 page buffers per bank |
|  |  | 35:32 | MOCS | RO | 0x7 | 256 commands under way (decision 06:23, csr 9) |
|  |  | 31:24 | TO | RO | 0x1 | longest wait for RDY: 500 ms (decision R3) |
|  |  | 23:16 | SSG | RO | 0x7 | speed grades 1 to 3 |
|  |  | 9:8 | BCS | RO | 0x3 | bursts for reads and writes |
|  |  | 7:6 | WLS | RO | 0x3 | wear levelling by the base die or by the host |
|  |  | 5 | SECS | RO | 0x0 | no security functions |
|  |  | 4 | SMEMS | RO | 0x0 | no scratchpad |
|  |  | 3:0 | VER | RO | 0x1 | version of this structure |
| 0x008 | **VS** |  |  |  |  | Version of the specification: 0.7. (5.9.2.2, l. 3017-3029) |
|  |  | 31:16 | MJR | RO | 0x0 |  |
|  |  | 15:0 | MNR | RO | 0x7 |  |
| 0x00C | **BUCC** |  |  |  |  | Settings of the channel. (5.9.2.3, l. 3033-3076; decision R13) |
|  |  | 27:24 | MOCS | RW | 0x7 |  Allowed: 0, 7..13. |
|  |  | 23:16 | SSG | RW | 0x4 | speed grade 3 Allowed: 1, 2, 4. |
|  |  | 7:6 | WLS | RW | 0x1 | 1: the base die spreads the wear, 2: the host Allowed: 1, 2. |
|  |  | 0 | EN | RW | 0x0 | 1: flash commands are taken |
| 0x010 | **BUCSTS** |  |  |  |  | State of the channel; RDY = run, not severe, not shut down. (5.9.2.4, l. 3078-3098; decision R12) |
|  |  | 3:2 | SHST | RO | state | stop: 0 none, 1 under way, 2 done |
|  |  | 1 | BUCFS | RO | state |  |
|  |  | 0 | RDY | RO | state |  |
| 0x014 | **BUCR** |  |  |  |  | Reset of the channel. The key reads as 0 and is not kept; the type is an ordinary field that a write without the key changes, too, but only the key starts a reset. (5.9.2.5, l. 3107-3121; decisions R13 and 12:43) |
|  |  | 31:8 | BUCRC | WO | 0x0 | 0x484246 starts the reset |
|  |  | 1:0 | UCRST | RW | 0x0 | 0 PHY and adapter, 1 the link, too, 2 the channel Allowed: 0..2. |
| 0x018 | **TMON** |  |  |  |  | Heat: light throttling now; CATTRIP was high since power-up. (5.9.2.6, l. 3125-3137; decision R4) |
|  |  | 1 | LTMS | RO | state |  |
|  |  | 0 | CES | W0C | state | sticky, not cleared by a reset; the host writes 0 |
| 0x01C | **SMEMSA** |  |  |  |  | Start of the scratchpad: there is none. (5.9.2.7, l. 3141-3148) |
|  |  | 63:6 | SMEMSA | RO | 0x0 |  |
| 0x024 | **SMEMSZ** |  |  |  |  | Size of the scratchpad: there is none. (5.9.2.8, l. 3150-3170) |
|  |  | 127:0 | SMEMSZA | RO | 0x0 |  |
| 0x034 | **FIOSA** |  |  |  |  | Flash starts at address 0. (5.9.2.9, l. 3174-3182) |
|  |  | 63:12 | FIOSA | RO | 0x0 |  |
| 0x03C | **FIOSZ** |  |  |  |  | A quarter of the channel for each port, in 4 KiB; every port reaches the whole channel. (5.9.2.10, l. 3184-3200; decisions R1 and T4) |
|  |  | 127:96 | FIOSZA4 | RO | 0x200000 |  |
|  |  | 95:64 | FIOSZA3 | RO | 0x200000 |  |
|  |  | 63:32 | FIOSZA2 | RO | 0x200000 |  |
|  |  | 31:0 | FIOSZA1 | RO | 0x200000 |  |
| 0x04C | **SMSZ** |  |  |  |  | The smart log has 128 bytes, format 1. (5.9.2.11, l. 3202-3209) |
|  |  | 63:32 | SIZE | RO | 0x80 |  |
|  |  | 15:0 | REV | RO | 0x1 |  |
| 0x054 | **VSTSZ** |  |  |  |  | Telemetry: snapshots of 64 bytes, 16 are kept, one every minute. (5.9.2.12, l. 3216-3233) |
|  |  | 63:40 | SIZE | RO | 0x40 |  |
|  |  | 39:32 | COUNT | RO | 0x10 |  |
|  |  | 31:18 | VALUE | RW | 0x1 | time between two snapshots, 0: none |
|  |  | 17:16 | UNIT | RW | 0x1 | 0 seconds, 1 minutes, 2 hours Allowed: 0..2. |
|  |  | 15:0 | REV | RO | 0x1 |  |
| 0x05C | **ESZ** |  |  |  |  | An entry of the error logs has 16 bytes, format 1. (5.9.2.13, l. 3237-3248) |
|  |  | 63:48 | UCIE_SIZE | RO | 0x10 |  |
|  |  | 47:32 | HBF_SIZE | RO | 0x10 |  |
|  |  | 31:16 | UCIE_REV | RO | 0x1 |  |
|  |  | 15:0 | HBF_REV | RO | 0x1 |  |
| 0x064 | **ENC** |  |  |  |  | Entries of the error logs: 32 for the link, 64 for the flash. (5.9.2.14, l. 3252-3259) |
|  |  | 31:16 | UCIE | RO | 0x20 |  |
|  |  | 15:0 | HBF | RO | 0x40 |  |
| 0x100 | **TMR0** |  |  |  |  | Time limit for the 64 parts of a 4 KiB write: 1,000 us; value 0: none. (5.9.2.15, l. 3261-3281; decisions R6 and R16) |
|  |  | 31:8 | VALUE | RW | 0x3E8 |  |
|  |  | 7:0 | UNIT | RW | 0x1 | 0 ns, 1 us, 2 ms, 3 s, 4 min, 5 h Allowed: 0..5. |
| 0x104 | **TMR1** |  |  |  |  | Regular reads may wait so long for each other; 0: not at all. (5.9.2.15, l. 3261-3281; decision R16) |
|  |  | 31:8 | VALUE | RW | 0x0 |  |
|  |  | 7:0 | UNIT | RW | 0x0 |  Allowed: 0..5. |
| 0x108 | **TMRX** |  |  |  |  | Timers 2 to 15 are not used and read 0. (5.9.2.15, l. 3261-3281; decision R16) |
| 0x140 | **LOCKOUT** |  |  |  |  | Write 1: the direct access port is dead until the power goes; no reset opens it. (5.9.2.16, l. 3285-3290; 8.3.4, l. 3766-3770; decision R4) |
|  |  | 0 | LOCK | W1S | state |  |
| 0x144 | **MAXPEC** |  |  |  |  | Rated program and erase cycles of a block: 50,000. (5.9.2.17, l. 3292-3297; l. 4621-4626; decision R2) |
|  |  | 31:0 | PEC | RO | 0xC350 |  |
| 0x148 | **AVGPEC** |  |  |  |  | Average erase cycles of the blocks in use. (5.9.2.18, l. 3299-3304) |
|  |  | 31:0 | PEC | RO | state |  |
| 0x14C | **REDCAP** |  |  |  |  | 1: blocks have been retired. (5.9.2.19, l. 3306-3314) |
|  |  | 0 | REDUCED | RO | state |  |
| 0x150 | **TTTEMP** |  |  |  |  | Heat: severe from 100 C, light from 84 C, back to normal below 80 C (60 C + n/2). (5.9.2.20, l. 3316-3335; decision S1; LTT by decision of 18:20) |
|  |  | 23 | SEV_EN | RW | 0x1 |  |
|  |  | 22:16 | STT | RW | 0x50 |  |
|  |  | 15 | LIGHT_EN | RW | 0x1 |  |
|  |  | 14:8 | LTT | RW | 0x30 |  |
|  |  | 6:0 | RTT | RW | 0x28 |  |
| 0x300 | **VID** |  |  |  |  | Mark and version of the vendor registers. (plan 3.5: vendor registers) |
|  |  | 31:16 | MARK | RO | 0x4246 |  |
|  |  | 15:0 | REV | RO | 0x1 |  |
| 0x304 | **GEO_R1** |  |  |  |  | Core dies of the channel. (5.7, l. 2562; decision R1) |
|  |  | 31:0 | DIES | RO | 0x4 |  |
| 0x308 | **GEO_R2** |  |  |  |  | Banks (planes) of a core die. (5.7, l. 2563; decision R1) |
|  |  | 31:0 | BANKS | RO | 0x20 |  |
| 0x30C | **GEO_R3** |  |  |  |  | Pages of a block. (5.7, l. 2564; decision R1) |
|  |  | 31:0 | PAGES | RO | 0x400 |  |
| 0x310 | **GEO_R4** |  |  |  |  | Pieces of 64 bytes of a page. (5.7, l. 2565; decision R1) |
|  |  | 31:0 | PIECES | RO | 0x40 |  |
| 0x314 | **GEO_R5** |  |  |  |  | Pages from one page of a block to the next one of it. (5.7, l. 2566; decision R1) |
|  |  | 31:0 | STRIPE | RO | 0x80 |  |
| 0x318 | **MAXDLU** |  |  |  |  | Writes of 4 KiB that may be under way. (11.5.2.4, l. 5158) |
|  |  | 31:0 | UNITS | RO | 0x40 |  |
| 0x31C | **ZONES** |  |  |  |  | Zones of the channel. (11.4.1, l. 4964-4965) |
|  |  | 31:0 | COUNT | RO | 0x20 |  |
| 0x320 | **ZONESZ** |  |  |  |  | Pages of a zone. (11.4.1, l. 4965) |
|  |  | 31:0 | PAGES | RO | 0x40000 |  |
| 0x324 | **ADMID** |  |  |  |  | The AXI ID to keep for ADMIN commands. (l. 1460-1462; decision 06:23, csr 3) |
|  |  | 13:0 | ID | RO | 0x3FFF |  |
| 0x330 | **RDCFG** |  |  |  |  | Reading: retries and the advice to refresh. (plan 3.5; decisions 08:38 and R15) |
|  |  | 10:8 | CECC_THR | RW | 0x5 | so many corrected cells in 64 bytes: 0x5; 7: never |
|  |  | 6:4 | MAX_LVL | RW | 0x3 | last stage of a retry |
|  |  | 0 | RETRY_HOST | RW | 0x0 | 1: the host repeats a damaged read (0x6) |
| 0x334 | **BLKCFG** |  |  |  |  | Blocks: rewrite beside the old data, limit of lost pages. (plan 3.5; decisions K2, K7 and 06:37) |
|  |  | 5:4 | LOST_LIMIT | RW | 0x2 | lost pages after which a block is thrown away at its next page 0; 0: never |
|  |  | 0 | KEEP | RW | 0x0 | 1: a block stays readable while it is written again |
| 0x338 | **RDLIM** |  |  |  |  | Reads of a block after which it should be refreshed. (plan 3.5; l. 2336-2339) |
|  |  | 19:0 | READS | RW | 0x7A120 |  |
| 0x33C | **WRCFG** |  |  |  |  | Writing: units under way, planes that program or erase at a time. (plan 3.5) |
|  |  | 23:16 | MAX_ERASE | RW | 0x10 |  Allowed: 1..255. |
|  |  | 15:8 | MAX_PROG | RW | 0x80 |  Allowed: 1..255. |
|  |  | 7:0 | MAX_UNITS | RW | 0x40 |  Allowed: 1..64. |
| 0x340 | **THCFG** |  |  |  |  | Heat control: both parts of the controller and the temperature of the shutdown. (plan, heat control; decision of 18:20) |
|  |  | 23:16 | PROP | RW | 0xAD | share per 0.5 C, 1/1024 |
|  |  | 15:8 | STEP | RW | 0x80 | share per 0.5 C and period, 1/65536 |
|  |  | 7:0 | SHUT | RW | 0xD2 | 0.5 C from 0 C: 105 C; 0: never |
| 0x344 | **THPER** |  |  |  |  | Cycles between two steps of the heat control. Every value is taken: 0 counts as 1, and below 40 one step follows right behind the other. (plan, heat control; review 2.5) |
|  |  | 23:0 | PERIOD | RW | 0x186A0 | 100 us at 1 GHz |
| 0x348 | **THGAP** |  |  |  |  | Heat control: smallest and largest gap between two senses. (plan, heat control) |
|  |  | 31:16 | MAX | RW | 0x800 |  |
|  |  | 15:0 | MIN | RW | 0x15 |  |
| 0x350 | **STAT** |  |  |  |  | State of the channel in detail. (decision R12) |
|  |  | 19 | DEAD_LOG | RO | state |  |
|  |  | 18 | DEAD_BLK | RO | state |  |
|  |  | 17 | DEAD_AON | RO | state |  |
|  |  | 16 | RESET | RO | state |  |
|  |  | 13 | SAFE | RO | state |  |
|  |  | 12:10 | START | RO | state | see start_kind |
|  |  | 9:8 | SHST | RO | state |  |
|  |  | 7 | RDWAIT | RO | state |  |
|  |  | 6 | STOP | RO | state |  |
|  |  | 5 | SHUTDOWN | RO | state |  |
|  |  | 4 | SEVERE | RO | state |  |
|  |  | 3 | LIGHT | RO | state |  |
|  |  | 2 | FATAL | RO | state |  |
|  |  | 1 | EN | RO | state |  |
|  |  | 0 | RUN | RO | state |  |
| 0x354 | **TEMP** |  |  |  |  | Temperature and the share of the full rate that is allowed. (plan, heat control) |
|  |  | 31:16 | SHARE | RO | state |  |
|  |  | 7:0 | TJ | RO | state | 0.5 C from 0 C |
| 0x358 | **COPY** |  |  |  |  | Number of the newest saved copy of the tables. (plan, saved tables) |
|  |  | 31:0 | NUMBER | RO | state |  |
| 0x35C | **JOB** |  |  |  |  | How the jobs in the background go: the answer 0x0 to a Secure Erase only says that it has begun. (decision 4; decision 06:23, csr 5) |
|  |  | 31 | ERASE | RO | state |  |
|  |  | 30 | REMAP | RO | state |  |
|  |  | 29:28 | SE | RO | state | 0 none, 1 runs, 2 all erased, 3 not all |
|  |  | 27:26 | CJ | RO | state | 0 none, 1 runs, 2 done, 3 failed or refused |
|  |  | 15:0 | LEFT | RO | state |  |
| 0x360 | **PECNOW** |  |  |  |  | Most erase cycles that a block has had. (decision R2) |
|  |  | 15:0 | PEC | RO | state |  |
| 0x364 | **BLOCKS** |  |  |  |  | Blocks out of use. (plan 3.5) |
|  |  | 31:16 | BAD | RO | state |  |
|  |  | 15:0 | RETIRED | RO | state |  |
| 0x368 | **SPARE** |  |  |  |  | Spare blocks of the plane that has the fewest. (plan 3.5) |
|  |  | 2:0 | MIN | RO | state |  |
| 0x370 | **ISTAT** |  |  |  |  | Causes of the interrupt, see interrupt_cause. (plan, interrupt) |
|  |  | 14:0 | CAUSE | W1C | state |  |
| 0x374 | **IMASK** |  |  |  |  | 1: this cause raises the interrupt. (plan, interrupt) |
|  |  | 14:0 | CAUSE | RW | 0x0 |  |
| 0x378 | **LOGKIND** |  |  |  |  | Kinds of events that go into the error log, one bit each, see event_kind. (plan, events) |
|  |  | 10:0 | KIND | RW | 0x6EE |  |
| 0x37C | **CTRL** |  |  |  |  | Write 1: do it once. (plan 3.5; decisions K10 and 06:23, csr 5) |
|  |  | 3 | RELEASE | WO | 0x0 |  |
|  |  | 2 | CLEAR | WO | 0x0 |  |
|  |  | 1 | FORGET | WO | 0x0 |  |
|  |  | 0 | SNAP | WO | 0x0 |  |
| 0x380 | **NERR** |  |  |  |  | Number of the newest entry of the flash error log. (plan, events) |
|  |  | 31:0 | NUMBER | RO | state |  |
| 0x384 | **NLINK** |  |  |  |  | Number of the newest entry of the link error log. (plan, events) |
|  |  | 31:0 | NUMBER | RO | state |  |
| 0x388 | **NSNAP** |  |  |  |  | Number of the newest telemetry snapshot. (plan, events) |
|  |  | 31:0 | NUMBER | RO | state |  |
| 0x38C | **NLOST** |  |  |  |  | Events that could not be written down. (plan, events) |
|  |  | 31:0 | NUMBER | RO | state |  |
| 0x390 | **TIME** |  |  |  |  | Microseconds since power-up, the lower half. (plan, events) |
|  |  | 31:0 | US | RO | state |  |
| 0x394 | **JOBZ** |  |  |  |  | Zones for the jobs of CTRL, one bit each. (decision K10) |
|  |  | 31:0 | ZONES | RW | 0x0 |  |
| 0x3F8 | **SCRATCH** |  |  |  |  | For the host, no effect. (plan 3.5) |
|  |  | 31:0 | DATA | RW | 0x0 |  |

### Registers of the always-on part

| Offset | Register | Bits | Field | Access | After a reset | Meaning |
|---|---|---|---|---|---|---|
| 0x000 | **ID** |  |  |  |  | Device 1; no vendor has been named. (5.9.1.1, l. 2679-2693) |
|  |  | 31:16 | DEVICE | RO | 0x1 |  |
|  |  | 15:0 | VENDOR | RO | 0x0 |  |
| 0x004 | **STS** |  |  |  |  | What of the channel is ready; the reset value is that of a channel that has started. (5.9.1.2, l. 2702-2723) |
|  |  | 7 | SPR | RO | 0x0 | no scratchpad |
|  |  | 6 | CSR | RO | 0x1 | registers: the channel is not in reset |
|  |  | 5 | ISR | RO | 0x1 | flash |
|  |  | 4 | CAPS | RO | 0x0 | no list of further capabilities |
|  |  | 0 | IMR | RO | 0x1 | these registers answer at any time |
| 0x008 | **RID** |  |  |  |  | Revision 1. (5.9.1.3, l. 2727-2734) |
|  |  | 31:0 | REV | RO | 0x1 |  |
| 0x010 | **MADDR** |  |  |  |  | Where the host sees the MMIO registers in register packets of the sideband, in whole 4 KiB. (5.9.1.4, l. 2738-2745; decision D12) |
|  |  | 31:12 | BASE | RW | 0x0 |  |
| 0x018 | **PWR** |  |  |  |  | Power management: kept for the host, nothing stands behind it. (5.9.1.5, l. 2750-2757; decision D5) |
|  |  | 63:32 | EXT | RO | 0xFFFFFFFF |  |
|  |  | 31:16 | PMCSR | RW | 0x0 |  |
|  |  | 15:0 | PMC | RW | 0x0 |  |
| 0x058 | **UCONFIG** |  |  |  |  | The link runs at up to 32 GT/s and has 4 AXI ports. (5.9.1.6, l. 2764-2786; decision D5) |
|  |  | 15:8 | SPEED | RO | 0x4 |  |
|  |  | 1:0 | PORTS | RO | 0x2 |  |
| 0x098 | **CAP** |  |  |  |  | Three kinds of reset; reads and writes of 64 bytes to 4 KiB; no scratchpad. (5.9.1.7, l. 2790-2859; decision D5) |
|  |  | 23:20 | POWER | RO | 0x0 |  |
|  |  | 19:16 | RESETS | RO | 0x7 |  |
|  |  | 7:6 | MAX_READ | RO | 0x3 |  |
|  |  | 5:4 | MAX_WRITE | RO | 0x3 |  |
|  |  | 3:2 | MIN_READ | RO | 0x0 |  |
|  |  | 1:0 | MIN_WRITE | RO | 0x0 |  |
| 0x200 | **VPR** |  |  |  |  | Five supplies, described from 0x204 on. (5.9.1.8, l. 2863-2871; 7.5) |
|  |  | 31:16 | OFFSET | RO | 0x204 |  |
|  |  | 15:0 | COUNT | RO | 0x5 |  |
| 0x204 | **VSTART** |  |  |  |  | First and last entry of the list of supplies. (7.5, l. 3590-3601) |
|  |  | 63:32 | LAST | RO | 0x220 |  |
|  |  | 31:0 | FIRST | RO | 0x210 |  |
| 0x210 | **VOLT** |  |  |  |  | The supplies VCCE, VCCQ, VCCT, VPPH and VPPL, each as tens, ones, tenths and hundredths of a volt with 8 bits. (table 18, l. 3416, case 1; 7.5, l. 3611-3622; decision D4) |
|  |  | 159:128 | VPPL | RO | 0x50000 |  |
|  |  | 127:96 | VPPH | RO | 0x1020000 |  |
|  |  | 95:64 | VCCT | RO | 0x705 |  |
|  |  | 63:32 | VCCQ | RO | 0x10200 |  |
|  |  | 31:0 | VCCE | RO | 0x20500 |  |
| 0x240 | **VOLT_OK** |  |  |  |  | The host says that the supplies are up; 1 after the start. (7.4, l. 3589-3604; decision 1) |
|  |  | 0 | OK | RW | 0x0 |  |
| 0x244 | **DIE** |  |  |  |  | State of the whole die. (plan, always-on part) |
|  |  | 20:0 | STATE | RO | state |  |
| 0x248 | **CHANNELS** |  |  |  |  | One bit per channel in each word: started, given up, stopped, tables kept, in reset; the last word has the cause of the last reset. (plan, always-on part) |
|  |  | 162:160 | CAUSE | RO | state | see reset_cause |
|  |  | 143:128 | IN_RESET | RO | state |  |
|  |  | 111:96 | KEPT | RO | state |  |
|  |  | 79:64 | STOPPED | RO | state |  |
|  |  | 47:32 | FATAL | RO | state |  |
|  |  | 15:0 | RUNS | RO | state |  |

### Ranges of parameters

| Rule | What it says | Modules | Has to be taken | Has to be refused |
|---|---|---|---|---|
| `blocks_of_a_channel` | A channel shows at most 8,192 blocks: PL_LG + LB_W is 13 at most, for the maps of hbf_csr and hbf_log have one bit for each. | hbf_csr, hbf_log | PL_LG 7, BLK_LG 10, LB_W 6, ZB_LG 1; PL_LG 8, BLK_LG 10, LB_W 5, ZB_LG 1; PL_LG 4, BLK_LG 4, LB_W 3, ZB_LG 1 | PL_LG 8, BLK_LG 9, LB_W 6, ZB_LG 1 |
| `pages_of_a_channel` | PL_LG + BLK_LG + LB_W is 23 at most, the bits of a page number. | hbf_log | PL_LG 7, BLK_LG 10, LB_W 6 | PL_LG 8, BLK_LG 11, LB_W 5 |
| `planes_of_a_channel` | A channel has 16 to 256 planes: PL_LG is 4 to 8. | hbf_boot | PL_LG 7, BLK_LG 10, LB_W 6, SPARES 4; PL_LG 8, BLK_LG 9, LB_W 5, SPARES 4; PL_LG 4, BLK_LG 4, LB_W 3, SPARES 4 | PL_LG 3, BLK_LG 10, LB_W 6, SPARES 4; PL_LG 9, BLK_LG 10, LB_W 3, SPARES 4 |
| `pages_of_a_block` | A block has 8 to 1,024 pages (BLK_LG is 3 to 10), and a copy of the tables fits in one. | hbf_boot | PL_LG 7, BLK_LG 10, LB_W 6, SPARES 4; PL_LG 4, BLK_LG 3, LB_W 3, SPARES 2 | PL_LG 4, BLK_LG 2, LB_W 3, SPARES 2; PL_LG 7, BLK_LG 11, LB_W 5, SPARES 4 |
| `spares_of_a_plane` | Spare blocks and the one for the tables: fewer than the blocks that the host sees, and all together at most 128 of a plane. | hbf_boot | PL_LG 7, BLK_LG 10, LB_W 6, SPARES 4 | PL_LG 7, BLK_LG 10, LB_W 3, SPARES 8 |
| `planes_with_tables` | Copies of the tables lie on 4 or 8 planes: TP_LG is 2 or 3. | hbf_boot | TP_LG 3; TP_LG 2 | TP_LG 1; TP_LG 4 |
| `commands_of_the_write_path` | hbf_wr_core knows at most 64 commands for each page that waits: CM_LG is UN_LG + 6 at most. | hbf_wr_core | UN_LG 6, CM_LG 10; UN_LG 4, CM_LG 10 | UN_LG 6, CM_LG 13 |
| `classes_of_ids` | The order of the write answers is kept by at most 14 bits of the ID: it has no more. | hbf_wr_ans | OID_W 12; OID_W 14 | OID_W 15 |
| `wait_for_a_plane` | The write path looks at rd_lat 5 cycles after wr_busy at the earliest. | hbf_wr_pln | WB_WAIT 5; WB_WAIT 8 | WB_WAIT 4 |

### Properties

| Rule | What it says | Module | As an expression | Source |
|---|---|---|---|---|
| `reset_needs_the_key` | Without the key, or with the reserved type 3, a write to BUCR starts nothing. | hbf_csr_regs | `rg_wdata[31:8] != 24'h484246 \|\| rg_wdata[1:0] == 2'd3` → `!rb_go`, 1 cycles later | 5.9.2.5, l. 3111-3115; decision 12:43 |
| `units_stay_in_range` | The write path is never told to take 0 pages or more than 64. | hbf_csr_regs | `1'b1` → `cfg_max_units != '0 && cfg_max_units <= 8'd64` | 11.5.2.4, l. 5158; review 2.5 |
| `planes_may_always_write` | The host cannot forbid all programs or all erases: 0 is refused. | hbf_csr_regs | `1'b1` → `cfg_max_prog != '0 && cfg_max_erase != '0` | plan 3.5, WRCFG |
| `wear_levelling_known` | Wear levelling is always one of the two modes that the specification names. | hbf_csr_regs | `1'b1` → `cfg_wls == 2'd1 \|\| cfg_wls == 2'd2` | 5.9.2.3, l. 3067-3072 |
| `lockout_stays` | LOCKOUT falls only when the power has been off, through every reset. | hbf_csr_regs | `lockout && !(fresh && cold)` → `lockout`, 1 cycles later | 8.3.4, l. 3766-3770; decision R4; review 2.9c |
| `read_settings_stand_still` | The settings of the read path change only after 16 cycles in a row without a flash command under way and with an idle read path. | hbf_csr | as long as `!(cfg_ask && cfg_n == 5'd15)`: `{cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait}` stays | decision 08:38; review 1.13 |
| `reset_type_stands_still` | The type of a reset does not change while it is asked for. | hbf_csr | as long as `rst_req`: `rst_type` stays | 5.9.2.5, l. 3117-3121 |
| `flash_gets_only_flash` | Only commands of type 00 reach the read and the write path. | hbf_route | `f_ar_valid[{p}] \|\| f_aw_valid[{p}]` → `(!f_ar_valid[{p}] \|\| f_ar_user[{p}][1:0] == 2'd0) && (!f_aw_valid[{p}] \|\| f_aw_user[{p}][1:0] == 2'd0)` | table 8, l. 1378-1387 |
| `closed_means_closed` | While the channel is off or in severe throttling, no new command goes to flash; an offer made before stands until it is taken. | hbf_route | `!ok && !f_ar_valid[{p}] && !f_aw_valid[{p}]` → `ok \|\| !f_ar_valid[{p}] && !f_aw_valid[{p}]`, 1 cycles later | table 12, l. 2320-2330, l. 2393-2411; decision T5 |
| `read_answers_stand` | A beat for the host does not change before it is taken, unless the link is lost. | hbf_route | as long as `r_valid[{p}] && !r_ready[{p}]` and not `flushing`: `{r_valid[{p}], r_id[{p}], r_resp[{p}], r_last[{p}], r_user[{p}], r_data[{p}]}` stays | AXI: a valid beat stands until it is taken |
| `write_answers_stand` | An answer to a write does not change before it is taken, unless the link is lost. | hbf_route | as long as `b_valid[{p}] && !b_ready[{p}]` and not `flushing`: `{b_valid[{p}], b_id[{p}], b_resp[{p}], b_user[{p}]}` stays | AXI: a valid answer stands until it is taken |
| `flush_ends_empty` | A flush shows no answers, and it ends only when none from before is left. | hbf_route | `flushing` → `flushing && !r_valid[{p}] && !b_valid[{p}] \|\| r_valid == '0 && b_valid == '0`, 1 cycles later | decision D11; review 1.12 |
| `read_status_known` | The read path answers only with codes of the table; 0x2 comes from hbf_route alone. | hbf_rd_core | `r_valid[{p}]` → `r_user[{p}][5:2] <= 4'hA && r_user[{p}][5:2] != 4'h2` | table 12, l. 2316-2421 |
| `read_error_response` | RRESP is an error exactly when the status is neither 0x0 nor 0x5. | hbf_rd_core | `r_valid[{p}]` → `(r_resp[{p}] != 3'd0) == (r_user[{p}][5:2] != 4'h0 && r_user[{p}][5:2] != 4'h5)` | table 12; table 10, l. 2113 |
| `write_status_known` | The write path answers only with codes of the table and with 0xD of our own. | hbf_wr_core | `b_valid[{p}]` → `b_user[{p}][5:2] <= 4'h9 \|\| b_user[{p}][5:2] == 4'hD` | table 13, l. 2433-2547; decision T5 |
| `write_error_response` | BRESP is an error exactly when the status is not 0x0. | hbf_wr_core | `b_valid[{p}]` → `(b_resp[{p}] != 3'd0) == (b_user[{p}][5:2] != 4'h0)` | table 13; table 10, l. 2126 |
| `severe_from_stt` | At the severe threshold the channel is closed two cycles later. | hbf_therm | `cfg_tttemp[23] && st_tj >= 8'd120 + 8'(cfg_tttemp[22:16])` → `severe`, 2 cycles later | table 34, l. 4642-4655; figure 36; decision S1 |
| `shutdown_at_the_limit` | At the temperature of THCFG.SHUT the channel shuts down two cycles later. | hbf_therm | `cfg_shut != '0 && st_tj >= cfg_shut` → `shutdown`, 2 cycles later | table 34, l. 4642-4655 |
| `shutdown_is_final` | Only a reset ends a shutdown; until then the channel stays closed. | hbf_therm | `shutdown` → `shutdown && severe`, 1 cycles later | table 34, l. 4655 |
| `cattrip_with_severe` | Once the start is over, CATTRIP is high in severe throttling and in a shutdown, also while the channel stops. | hbf_therm | `severe && awake` → `cattrip`, 1 cycles later | table 34; 7.4, note, l. 3607; review 2.4 |
| `cattrip_only_with_severe` | CATTRIP is low in all other states and before the start is over. | hbf_therm | `!severe \|\| !awake` → `!cattrip`, 1 cycles later | table 34; 7.4, note, l. 3607 |
| `cattrip_pin_waits` | The pin CATTRIP stays low until the start of the stack is over. | hbf_aon | `!booted` → `!cattrip`, 1 cycles later | 7.4, note, l. 3607 |
| `heat_event_stands` | An event of the heat control does not change before the log has taken it. | hbf_therm | as long as `he_valid && !he_ready`: `{he_valid, he_event}` stays | plan, events |

### Bounds

| Rule | What it says | Bound | File | Source |
|---|---|---|---|---|
| `heat_rate_calculated` | The speed for hours is the one that model/heat.py has calculated. | at least 0.55 and at most 0.65 TB/s | `results/heat.json` | rule heat_rate, rounded to one digit |
| `reads_at_full_rate` | A complete channel reads pages as fast as the link of speed grade 3 may. | at least 190.08 GB/s | `results/hbf_top_rates.json` | table 2, l. 581-589; tolerance 1 % |
| `reads_beside_registers` | Reads of registers and logs do not slow the flash down. | at least 190.08 GB/s | `results/hbf_top_rates.json` | table 2; tolerance 1 % |
| `reads_at_3us` | With a read time of 3 us the planes set the rate, and the circuit takes nothing away from it. | at least 173.0 GB/s | `results/hbf_read_bandwidth.json` | 128 planes x 4 KiB in 3 us = 174.8 GB/s; tolerance 1 % |
| `stack_rate_over_the_link` | Sixteen modules together carry more than the effective rate of the specification. | at least 3,072 GB/s | `results/link_stack.json` | tables 2 and 4, l. 609 |
| `die_through_the_link` | The whole die gives a channel's full rate through its real link. | at least 190.08 GB/s | `results/hbf_die_rate.json` | table 2; tolerance 1 % |
| `lost_bits` | At a raw error rate of 7.5 x 10^-5 per cell, fewer than one bit in 10^16 is lost. | at most 1e-16 | `results/ecc_strength.json` | table 33, l. 4617: UBER 1e-16 |
| `heat_control_holds` | With the values after a reset, the heat control brings the hottest flash back below 85 C and keeps it there, at full demand. | at most 85 C | `results/hbf_boot_heat_loop.json` | table 33, l. 4617: data last at 85 C; decision of 18:20 |
| `heat_control_rate` | The heat control lets through what the cooling allows, not less. | at least 0.577 TB/s | `results/hbf_boot_heat_loop.json` | the model of the stack in the test allows 0.607 TB/s at 85 C; tolerance 5 % as in the test |
| `ready_in_time` | RDY comes within 500 ms, also when a new device is started for the first time. | at most 500,000 us | `results/hbf_boot_times.json` | 5.9.2.1, l. 2968-2975: BUCCAP.TO; decision R3 |
| `scrambler_every_input` | For every plane, page and beat the scrambler turns the same cells, whatever the data are: the pattern of the reference model, checked for all 2^24 inputs. | at most 0 cells | `results/hbf_wr_scr.json` | decision d_scramble: data are scrambled before the error correction |
| `ready_with_silent_planes` | A start ends within 500 ms, whatever flash planes do not answer: with RDY, or with BUCFS if no table can be read. The longest start is calculated, the shorter ones are simulated. | at most 500 ms | `results/hbf_boot_times.json` | 5.9.2.1, l. 2968-2975: BUCCAP.TO; decision of 19:26 |
| `crossings_with_a_method` | Every signal that changes its clock or its reset domain does so in one of the ways agreed. | at most 0 | `results/hbf_die_cdc.json` | plan, clocks and resets; review 2.8, 2.9d |
| `results_are_exact` | No wrong result came out of the NPU: the number has to stand in the file, a file without it proves nothing. | at most 0 | `results/m4_ROWS2_HA_W17_MEM_LG21_3us_seq1.json` | goal `exact` of the ontology; review 7.1 |
| `clock_typical` | Every laid out block of the base die reaches 1 GHz in the typical corner, the always-on part 200 MHz. | at least 1,000 MHz | `results/layout.json` | plan, clock: 1 GHz in the typical corner |
| `clock_slow` | Every laid out block of the base die reaches 1 GHz in the slow corner, too. | at least 1,000 MHz | `results/layout.json` | goal `slow_corner` of the ontology |
| `clock_always_on` | The always-on part reaches 200 MHz in the slow corner. | at least 200 MHz | `results/layout.json` | rule always_on_clock |
| `hold_typical` | No register of a laid out block catches a value too early in the typical corner. | at least 0 ps | `results/layout.json` | plan, layout; review 6.2 |
| `hold_slow` | No register of a laid out block catches a value too early in the slow corner. | at least 0 ps | `results/layout.json` | plan, layout; review 6.2 |
| `hold_fast` | No register of a laid out block catches a value too early in the fast corner. | at least 0 ps | `results/layout.json` | plan, layout; review 6.2 |
| `no_routing_violations` | The router leaves no violation. | at most 0 | `results/layout.json` | goal `to_layout` of the ontology |
| `planted_faults_read` | The bench of the read path finds every fault that was planted in it. | exactly `planted` of the same row | `results/hbf_read_bugs.json` | plan, tests: every planted fault has to be found |
| `planted_faults_write` | The bench of the write path finds every fault that was planted in it. | exactly `planted` of the same row | `results/hbf_wr_bugs.json` | plan, tests: every planted fault has to be found |
| `planted_faults_blocks` | The bench of the block table finds every fault that was planted in it. | exactly `planted` of the same row | `results/hbf_blk_bugs.json` | plan, tests: every planted fault has to be found |
| `planted_faults_control` | The bench of the control block finds every fault that was planted in it. | exactly `planted` of the same row | `results/hbf_csr_bugs.json` | plan, tests: every planted fault has to be found |
| `planted_faults_ecc` | The bench of the error correction finds every fault that was planted in it, except those that change no output and no register. | at least 1 | `results/ecc_mutate.json` | plan, tests: every planted fault has to be found |
| `planted_faults_channel` | The bench of the whole channel finds every fault that was planted where its blocks meet. | exactly `planted` of the same row | `results/hbf_top_bugs.json` | plan, tests: every planted fault has to be found |
| `planted_faults_die` | The bench of the base die finds every fault that was planted in it. | exactly `planted` of the same row | `results/hbf_die_bugs.json` | plan, tests: every planted fault has to be found |
| `planted_faults_boot` | The bench of the start finds every fault that was planted in it. | at least 1 | `results/hbf_boot_mutants.json` | plan, tests: every planted fault has to be found |
| `planted_faults_heat` | The bench of the heat control finds every fault that was planted in it. | at least 1 | `results/hbf_boot_mutants.json` | plan, tests: every planted fault has to be found |
| `levels_in_one_block` | All read levels that the base die tries for one reading of a page are sensed in the same block, also while the page is being rewritten to another one; only then does 0x4 mean that the page cannot be corrected. | tests only |  | 5.4.1, l. 2335; 5.5, l. 2380; later finding NEW-RD-1 of the outside review |

## UCIe link

### Numbers

| Rule | Value | What it says | Source |
|---|---|---|---|
| `flit_bytes` | 256 bytes | A flit has 256 bytes. | 5.1.1.3, l. 1008-1031: 256-byte flits |
| `flit_payload` | 250 bytes | 250 bytes of a flit belong to the protocol layer: 256 without 2 of header and twice 2 of CRC. | 5.1.1.3, l. 1008-1031; rtl/ucie/ucie_adapter_pkg.sv, flit format 6 |
| `first_number` | 1 | The first flit after a start has number 1. 0 is not a number. | UCIe, retry; written from memory; review 3.1 |
| `last_number` | 255 | Behind number 255 comes number 1 again. | UCIe, retry; written from memory |
| `flits_under_way` | 127 | At most 127 flits are on the way without an acknowledgement, less than half of the numbers. | UCIe, retry; written from memory |
| `crc_polynomial` | 32,773 | The CRC of a flit is x^16 + x^15 + x^2 + 1 with a start value of 0. | UCIe, CRC of a flit; written from memory |
| `retry_places` | 64 | The retry buffer keeps 64 flits. | decision of the adapter |
| `acknowledge_flits` | 8 | An acknowledgement goes out after 8 good flits at the latest. | decision of the adapter |
| `replay_time` | 375 cycles | When nothing is acknowledged for 375 cycles, the flits on the way are sent again. One reason starts one repeat. | decision of the adapter; review 3.7 |

### Codes

**`flit_kind`** What the number in the header of a flit says. (UCIe, header of a flit; written from memory)

0x0 number of the flit, 0x1 acknowledged, 0x2 again

**`link_given_up`** Why the adapter has given up the link. (decision of the adapter)

0x0 nothing, 0x1 phy, 0x2 protocol, 0x3 capabilities, 0x4 time, 0x5 retry, 0x6 partner reset

### Properties

| Rule | What it says | Module | As an expression | Source |
|---|---|---|---|---|
| `ack_never_zero` | An acknowledgement never names flit 0. | ucie_adapter_rx | `ack_v` → `ack_num != 8'd0` | UCIe, retry; review 3.1 |
| `number_never_zero` | The receiver never waits for flit 0 and never reports it as the last good one. | ucie_adapter_rx | `link_up` → `want != 8'd0 && last != 8'd0` | UCIe, retry; review 3.1 |
| `timer_starts_again` | When the time limit has started a repeat, it counts from 0 again. | ucie_adapter_tx | `late` → `tmo == '0`, 1 cycles later | review 3.7 |

### Bounds

| Rule | What it says | Bound | File | Source |
|---|---|---|---|---|
| `planted_faults_adapter` | The bench of the UCIe adapter finds every fault that was planted in it. | exactly `planted` of the same row | `results/ucie_adapter_mutants.json` | plan, tests: every planted fault has to be found |
| `link_starts_every_time` | Every one of the 16 channels gets its link after power-up and after BUCR type 01, whichever end sends its first flit first. | tests only |  | 5.1.1.4, l. 1064; 5.9.2.3, l. 3118-3119; 7.2, l. 3557; decision of 25 December, 21:08 |

## NPU

### Numbers

| Rule | Value | What it says | Source |
|---|---|---|---|
| `m4_inputs` | 7,168 | An expert of M4 has 7,168 inputs. | MiniMax M4, arXiv 2612.11484, 3.3.3 |
| `m4_inner` | 5,120 | Inside, an expert of M4 is 5,120 wide. | MiniMax M4, arXiv 2612.11484, 3.3.3 |
| `experts_of_a_layer` | 384 | Both models have 384 experts per layer. | MiniMax M4, arXiv 2612.11484; DeepSeek-V4.1-Flash, arXiv 2609.19969 |
| `tile_rows` | 32 | An FP4 tile works on 32 tokens at a time. | decision: tokens per pass of a tile |
| `tile_input` | 256 bytes per cycle | An FP4 tile takes in 256 bytes of weights per cycle. | decision: four lanes of 64 bytes per cycle |
| `row_products` | 128 | A row of the FP4 tile makes 128 products per cycle. | rtl/pe_row_fp4.sv: 8 outputs x 16 inputs |
| `pages_of_a_lane` | 64 | A read lane keeps up to 64 pages under way. | decision: 256 KiB of buffer per lane |
| `read_levels_of_the_lane` | 7 | The lane asks for a page again with a higher read level up to seven times. | 5.5, l. 2352-2358: the host repeats a read with the next level |
| `parts_of_the_ring` | 128 | The staging ring keeps 128 parts between the request to the flash and their release. | decision of 25 December: 64 slots hold a layer of 96 experts back |
| `bytes_of_the_ring` | 268,435,456 bytes | The staging ring may take 256 MiB of HBM per channel. | decision: half a layer of M4 per channel |
| `hbm_rate` | 2.4 TB/s | An HBM4 stack gives 2.4 TB/s. | arXiv 2611.08299: 19.2 TB/s over 8 stacks |
| `hbm_bytes` | 36 GB | An HBM4 stack holds 36 GB. | HBM4, 12 dies high |
| `compute_dies` | 2 | The package has 2 compute dies. | decision: every stack stands at the edge of a compute die |
| `die_area` | 858 mm² | A compute die has at most 858 mm2. | largest field of a mask, 26 x 33 mm, arXiv 2611.35524 |
| `attention_rows` | 128 | An attention tile has 128 rows. | decision: rtl/attn/attn_tile.sv |
| `attention_multipliers` | 64 | A row of the attention tile has 64 multipliers. | decision: rtl/attn/attn_pkg.sv |
| `attention_tile_rate` | 16.384 TFLOPS per attention_tile | An attention tile makes 16.384 TFLOPS at 1 GHz. | 128 rows x 64 products and sums x 1 GHz |
| `attention_tiles` | 128 | 128 attention tiles have a place in the package, 64 on each compute die. | floor plan of the compute die, version 1: 64 places of 2.15 x 1.27 mm between the channels of a die; second review, P1 |
| `attention_use` | 0.85 | The attention tiles work in 85 % of the cycles. | assumption of model/explore.py |

### Bounds

| Rule | What it says | Bound | File | Source |
|---|---|---|---|---|
| `planted_faults_attention` | The bench of the attention tile finds every fault that was planted in it. | exactly `planted` of the same row | `results/attn_mutants.json` | every planted fault has to be found |
| `planted_faults_vector` | The bench of the vector tile finds every fault that was planted in it. | exactly `planted` of the same row | `results/vec_bugs.json` | every planted fault has to be found |
| `steps_in_documents` | The documents repeat the tokens per second that the model of a whole step has stored. | tok/s | `results/whole_step.json` | model/whole_step.py, 294,000 tokens |
| `heat_in_documents` | The documents repeat the speeds for hours that model/heat.py has stored. | TB/s | `results/heat.json` | model/heat.py |
| `heat_3d_in_documents` | The documents repeat the speeds for hours that model/heat_3d.py has stored. | TB/s | `results/heat_3d.json` | model/heat_3d.py |
| `lanes_end_after_a_lost_link` | When the link of a channel is lost, every page that a read lane has ordered ends as lost, and the lane takes new orders as soon as the link is up again. | tests only |  | docs/design/round2.md, point 23: every wait of one side for the other has a limit or a bit that the host can read |

## Where we leave the specification

| Rule | What is different, and why |
|---|---|
| `planes` | table 3 has 16 banks per channel (l. 594). With one plane in each, a page per 2 us gives 33 GB/s, so every bank has to hold 8 planes. |
| `reg_buccap` | TO: the specification prints the reset value 0, which it calls reserved itself (l. 2972-2973). |
| `reg_bucr` | Table 16 prints R (l. 2897), the section RW (l. 3115): RW, for it could not reset anything otherwise. |
| `reg_tmon` | LTMS is printed as RW (l. 3130-3132), but it shows a state that the device sets and clears: a write has no effect. CES is cleared by writing 0. |
| `reg_fiosz` | The specification prints the reset value 0 for a size that depends on the product. |
| `reg_vstsz` | The specification gives bits 17:16 to the value and to its unit (l. 3224-3225): the unit has them, the value the 14 bits above. |
| `reg_enc` | The table gives it 4 bytes (l. 2908), the section 64 bits, of which the upper half is reserved. |
| `reg_tmrx` | The section speaks of 64 timers, the table has room for 16 (64 bytes, l. 2910). |
| `reg_lockout` | Table and section print RO; 8.3.4 lets the host write 0x01 to byte 0 (l. 3767-3768). |
| `reg_maxpec` | The section says "current maximum" (l. 3295), note 2 of table 33 "static MAXPEC limit" (l. 4625): the static one; the measured one is PECNOW. |
| `reg_maddr` | Bits 11:0 read 0: the space of the registers takes a whole 4 KiB. |

## Nobody has decided yet

| Rule | Question |
|---|---|
| `block_pages` | A block of 1,024 pages reaches its read limit four times as fast as one of 256: with it the flash lasts 0.2 years or less, not 5. Smaller blocks or a counter for every quarter of a block are point 6 of docs/design/round2.md. |
| `read_limit` | An assumption. The literature counts with 1,000,000 reads of a block of 256 pages. |
| `rated_cycles` | Both numbers are assumptions, but the lifetime in the documents counts with twice as many cycles as MAXPEC tells the host: with 50,000 it is half as long. |
| `link_event` | The counter NLINK of the log leaves code 12 out: point 3 of docs/design/round2.md. |
| `reg_thgap` | MIN = 0 makes every gap 0: light throttling does nothing then. No place says whether the register has to refuse it. |
| `first_number` | Not compared with the UCIe document. |
| `last_number` | Not compared with the UCIe document. |
| `flits_under_way` | Not compared with the UCIe document. |
| `crc_polynomial` | Not compared with the UCIe document. |
| `flit_kind` | Not compared with the UCIe document. |
| `attention_use` | No stored measurement gives this number: the bench has 100 % with a fast memory and 51 to 100 % with answers after 100 to 1,000 cycles. |
