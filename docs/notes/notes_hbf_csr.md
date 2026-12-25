> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Registers, commands and logs of a channel: `hbf_route` (+ `_ord _join`), `hbf_csr` (+ `_regs _job _tmr _pkg`), `hbf_log` (owner csr)

Register table as data: `rtl/hbf/gen_csr.py` (`--table` for people, `--json` for programs) -> `hbf_csr_pkg.sv`. The table of the tests (`tb/hbf_csr/spec_regs.py`) was typed from the specification by itself. Both agree in all offsets, masks and
reset values; values that depend on the size of the channel (FIOSZ, MAXPEC, address calculation, zones) are checked against the size of the bench. "l." = line of the text version of the specification.

## 1. Ports: what differs from hbf_die.md 3.2 to 3.7
**New since 25 Dec 06:30** (errata 06:23, 06:37; since 12:00 the repairs after the outside review, answers in `pr1/answers/csr.json`):
(a) **An exchange of zones waits for older flash reads and holds back younger ones.** Three wires, connected in `hbf_channel` since 07:23: `rd_hold` (`hbf_csr` -> `hbf_route`), `rd_none` (`hbf_route` -> `hbf_csr`), `rd_idle` (`idle` of `hbf_rd_core` -> `hbf_csr`). Up to eight registers may stand in each of them.
(b) `hbf_csr` has an input `st_safe`: "the contents would survive a loss of power now" -> STAT.SAFE. `hbf_boot` drives it, `hbf_channel` connects it since 09:36. (c) Reset values: BUCCAP.MOCS and BUCC.MOCS are 7 (256 commands): BUCC reads 0x07040040 after a reset, not 0x0D040040. **Heat control, new (errata 18:20): TTTEMP 0x00D0B028, THCFG 0x00AD80D2**; they come with the merged set (see e), until then the files here say 0x00D0B228 and 0x001010D2.
(d) A flash read that has waited 256 cycles for a write to its page at the same port gets 0xA and never reaches `hbf_rd_core`.
(e) The merged set (integration engineer, 25 Dec evening) takes the place of the files here. It has the layout's versions of `hbf_route` and `hbf_csr` (`lay/rtl_host`): a serial link of 32 bits between the two, `cfg_ask`/`cfg_free` in place of `fl_idle`, and `hbf_csr`, `hbf_log` with its memory and `hbf_therm` together in `hbf_mgt`.
   For the firmware only times change: an ADMIN write holds up the write data behind it at its port for about 50 cycles (notes of host). The numbers of section 6 are those of the files here. A read beside a write to its page (same cycle) could pass it in the layout's version until 08:55, never here (`read_beside_a_write`).
(f) Review 1.12: a flush, however short, ends only when the queues behind `hbf_route_join` are empty, too. 2.9b: if the link is lost while a job is still on offer, its answer is given up at once; the job goes on. 1.13: the settings of the read path wait for `rd_idle` as well as for `fl_idle`.
(g) **`cold` of `hbf_csr` and `hbf_log` means "the channel has not lived yet since the supplies came up"** (errata 13:42): it clears LOCKOUT, JOB.ERASE and the logs all through a reset and in the cycle after it. So it has to stand for 70 cycles after the first reset and to fall while the channel lives, before a later reset begins. `hbf_channel` connects its input `first` (falls after 128 cycles) since 13:18; until then a reset during the first start cleared them as well (review 2.9c). `hbf_boot` keeps the other level: "tables not valid".

1. **`hbf_route`**: inputs `shst[2] fatal severe flush`, outputs `flushing fl_idle ad_wait`; parameters `ADM_ID CNT_W=10 SEV_LG=12 WAIT_LG=8`. Only AxUSER[1:0] = 00 goes to the cores, everything else to `hbf_csr`.
   `flush` (one cycle or longer) = the link is lost: nothing new is taken, what is under way is drained, its answers are thrown away here and only here. `flushing` falls when all has ended.
   While `flushing` = 1 the data on `f_w_data` may be made up: `hbf_wr_core` gets `flush` = `flushing` and must not collect them (errata 13).
2. **`hbf_csr`**: inputs `cold flushing fl_idle ad_wait lk_stat[8][32] ad_dop[2] st_share[16] st_bad[16] st_spare_min[3]`, outputs `lockout lg_forget lg_kind[11]` (instead of `lg_filter`); `lg_cause[15]`, no `ad_busy`.
   `cfg_retry_host cfg_max_lvl cfg_cecc_thr cfg_batch_wait` change only while `fl_idle` and `rd_idle` are 1. **`cfg_t_collect` counts steps of 1,024 cycles, 0 = no limit** (errata R6, changed 25 Dec 04:50, fits `hbf_wr_dir`); `cfg_batch_wait` counts cycles.
   `rst_req` stands for 256 cycles, `rst_type` is steady around it; of several requests that wait the one with the highest type is carried out. `ad_op` 3 = end unfinished rewrites (errata K10). An `ad_valid` that is not taken within 2^20 cycles, or when `run` falls, is taken back.
3. **`hbf_log`**: `lg_kind[11]`, `lg_forget`, `lg_cause[15]`, `lk_stat[8][32]`. Its memory has to keep its contents through resets. `pe_valid`: at most one page per 32 cycles and channel.
**Sizes:** PL_LG 4 to 8 with PL_LG + LB_W at most 13 (8,192 blocks, 32 GiB with BLK_LG 10) and at most 32 zones; anything else stops at elaboration (`run.py sizes`, 13 sizes).

## 2. Commands (AxADDR[7:0] = opcode, AxUSER = 010 binary; answers carry {info[8:6], status[5:2], type[1:0]} in R/BUSER)
Use one AXI ID (register ADMID, 0x3FFF) for ADMIN commands and for nothing else: then they never wait for flash commands. Every status other than 0 comes with SLVERR and zero data. Every beat of a burst has a status of its own; a write gets the first one that is not 0.

| opcode | what it does | refused with |
|---|---|---|
| 0x01 Set Feature, write, AWLEN 0 | AWADDR[31:8] = byte offset of the register, WDATA[31:0]. All or nothing | 0x1 no such register, 0x3 nothing in it can be written, 0x2 reserved value or bit |
| 0x02 Get Feature, read, ARLEN 0 | RDATA[31:0], the rest 0 | 0x1 no such register |
| 0x03 Secure Erase, write | [10] = 1 and [9:8] = 10 zones of WDATA[31:0], 00 or 01 **the whole channel, whichever AXI port asks**: no part of it belongs to one port (errata 16:53), so erase a part by zones. **0x0 means "has begun"**, see 3. [11:10] = 00: nothing is done, 0x0 | 0x1 SES 1x or CT 11, 0x2 no zone, zone that is not there, 0x3 one runs already |
| 0x04 Get Log Page, read | [9:8] = 0 smart, 1 HBF errors, 2 UCIe errors, 3 telemetry; [31:16] = first piece of 64 bytes; ARLEN + 1 pieces | 0x1 page, 0x2 behind the end (2, 16, 8, 16 pieces), 0x3 log is empty |
| 0x07 self test | not there | 0x1 |
| 0x08 Zone Remapping, write | [15:8] = 0; WDATA = 16 pairs {destination[31:16], source[15:0]}, twice the same number = unused place. Answered at the end. Both zones read as blank (0x7) afterwards. **All flash reads of the channel stand still** until it is over: it waits for the answers to older reads (up to 3 ms if one waits for an erase), then takes some microseconds, or up to 3 ms if a block of the two zones is being programmed or erased. An ADMIN read behind such a flash read at the same port waits with it; writes and the sideband go on | 0x1 zone (too large, twice), 0x2 type, 0x5 BUCC.WLS is not 10, 0x6 info 6 another job runs, 0x6 info 3 an older read had no answer for 2^22 cycles (4 ms): in all these cases nothing is exchanged. 0x4 info 3 after 2^26 cycles: the exchange still goes on, reads go on, too: none to the two zones until JOB.REMAP = 0. If the link is lost: wait for JOB.REMAP = 0; the pairs have been exchanged up to the end of the list (or to the first failure), or none has: the blocks of an exchanged zone are blank (0x10000 + 8 b) |
| 0x09 Read UCIe Errors, read | eight words of the same moment: link state, wrong check sums, wrong numbers, repeats, retrains, damaged adapter messages, flits out, flits in | 0x2 |
| 0x0A Reduced Capacity, read | [15:8] = 0: one bit per block, 1 = retired. 1: blocks that should be written anew. 2: the same, and forget what was read. [31:16] = piece of 64 bytes (16 of them), bit = block {block of plane[5:0], plane[6:0]} | 0x1 type, 0x2 place |
| 0x20 registers, read or write | AxUSER[2] = 1: this channel, 0: always-on registers. AxADDR[31:8] = byte offset, plain (MADDR counts for the sideband only). Beat i = offset + 4 i, one register per beat in [31:0] | 0x1 not there |

Unknown opcode, or type 01 or 11: 0x3. All opcodes: 0x4 with info 2 core dies not ready, 3 a part inside did not answer (or link lost), 4 the job failed, 5 length of the burst, 6 another job runs. Info 7 = a reserved bit is set in address or user:
the specification does not say "ignored", so they are refused. Register writes with 0x20 are answered with 0x0 also if nothing in the register can be written; fields that get a reserved value keep the old one.
Flash commands that never reach the cores: read 0x2, write 0xD (vendor code), info 1 EN = 0, 2 start under way, 3 stopping or stopped, 4 core dies dead (BUCFS); 0x9 info 1 severe throttling, then all ready signals go low; the sideband goes on.
**Order.** Answers with one ID come in the order of their commands, flash or ADMIN. An ADMIN command waits only if an older flash command of its port and direction with its ID, or (new ID) one that could have it, has no answer yet. A read waits for writes to its page that still stand at
the same port, also for one that came in the same cycle; after 256 cycles it gets 0xA (write is pending): repeat it. A read is not compared with writes at other ports or with those that still wait in the link although AWREADY has been given: whoever has to be sure of the new contents waits for the answer to the write. **The other way round nothing waits:** a write is not held back behind an older read of its page, so a read that still waits inside can get the new data or 0xA. Wait for the answers to all reads of a block before you write its page 0 with other contents (errata 15:50; planned for round two). An ADMIN write with the ID of a half-sent page (or a new ID that could be one of its IDs) waits until this page ends or its time limit (TMR0) is over, for ever if TMR0 is 0; as the rest of the page stands behind it at the same port, it is normally the time limit, and the page gets 0x5. After a loss of the link a write without an answer is unknown: start the block again with page 0.
Limits: the link hands on 64 reads of a port at a time, further ones wait. Writes: 64 pages and 992 commands of the whole channel, **one more is not made to wait but gets 0x4**; sent as single 64-byte writes that is 15 pages (the link before the merged set hands on only 128 writes of a port: two such pages per port). The length of a write comes from AWLEN alone, WLAST is not looked at. Every port reaches the whole channel (errata T4).

## 3. Registers and MMIO space (sideband: offsets below 0x1000 only; main band: opcode 0x20)
Table 16 below 0x300, all with the resets of `--table`. Beyond it:
- `0x400 + 4 z`: erase cycles of all blocks of zone z (each read adds up 256 blocks: some microseconds in which no other ADMIN command or sideband access of the channel is served). `0x10000 + 8 b`: block b = {block of plane, plane}: {retired, failed, blank, over, keep, busy, lost[2], 4'd0, reads[20]}; `+ 4`: {5'd0, next[11], cycles[16]}. Only while STAT.RUN = 1.
- 0x300 VID, 0x304..0x314 R1..R5 of the address calculation (4, 32, 1024, 64, 128), 0x318 MAXDLU (64), 0x31C/0x320 ZONES (32) / pages of a zone, 0x324 ADMID, 0x330 RDCFG, 0x334 BLKCFG, 0x338 RDLIM, 0x33C WRCFG, 0x340..0x348 heat control (reset values from errata 18:20: THCFG 0x00AD80D2 = prop 173, step 128, shutdown at 105 C; with TTTEMP 0x150 = 0x00D0B028: severe 100, light 84, released 80 C).
- 0x350 STAT, 0x354 TEMP ([7:0] in steps of 0.5 C = the lowest flash die, 2 to 3 mm behind the edge at the compute die, new at least every ms; the far edge is about 20 C colder), 0x358 COPY, 0x35C JOB, 0x360 PECNOW, 0x364 BLOCKS, 0x368 SPARE, 0x370 ISTAT, 0x374 IMASK, 0x378 LOGKIND, 0x37C CTRL, 0x380 NERR, 0x384 NLINK, 0x388 NSNAP, 0x38C NLOST, 0x390 TIME, 0x394 JOBZ, 0x3F8 SCRATCH.
Rules for the firmware:
- **Start:** wait for BUCSTS.RDY = 1 (BUCCAP.TO: 500 ms; or cause 11), read STAT.START (2, 5: contents lost; 5: no copy of the tables could be read, bad and retired blocks and wear counts are forgotten, too: use your own list), geometry, bitmap 0x0A; set BUCC.EN. RDY = 0 also in severe throttling and shutdown.
- **Stop:** BUCC.EN 1 -> 0, wait for SHST = 2 (cause 12); a running Secure Erase is cut short (JOB.SE = 3). STAT.SAFE = 1: power may go now. EN = 1 starts again. What a stop has saved serves for one start: before the power goes again write EN 1 and then 0, also if nothing was read or written.
- **Secure Erase** and jobs of CTRL run in the background: JOB.ERASE, JOB.LEFT (blocks to go), at the end JOB.SE = 2 (all erased) or 3 (not all: a block failed, a stop or a reset came in between), event 10, cause 10. Until JOB.SE = 2 the data are not gone.
- **Remap** needs BUCC.WLS = 10. **KEEP** (BLKCFG) is made for writing the **same** contents again (refresh): the block stays readable meanwhile, and moves also with WLS = 10. The rewrite has to go on to the last page, or be ended with CTRL.RELEASE for the zones in JOBZ.
  With new contents take care: a rewrite that starts again at page 0 shows the contents from before the rewrite once more, also in pages that had been answered as written. Read what is still needed before page 0 is written again.
- **CTRL**: CLEAR and RELEASE in one write are refused, JOB.CJ = 3 (Set Feature still answers 0x0). SNAP and FORGET go with either.
- **BUCR** = 0x484246 << 8 | type: the reset comes when the answer has left (1,024 cycles without a waiting answer; 65,536 cycles at most). Requests that come before the last reset is over: one more reset, with the highest type of them. **Write it (type 10) when** BUCSTS.BUCFS = 1 (cause 13): the start is tried again and finds what the last stop saved (`hbf_boot` after the change of errata 19:26); and when an answer stays out longer than the host's own limit: a flash plane that falls silent while the channel works never answers its reads and its write, and a stop does not end (errata 19:26, a time limit is planned for round two).
- **Failed reads:** with RDCFG.RETRY_HOST = 1 a page that cannot be corrected says 0x6 in all its beats, and the host repeats it at the next stage (AxUSER). If a beat says 0x4, in either mode, throw the whole 4 KiB page away: other beats of it may be wrong with a good status.
- RDCFG and TMR1 take effect when no flash command is under way (STAT.RDWAIT). TMR0 = time to collect a page (1,000 us; counted in steps of 1,024 cycles, 0 = no limit; longest 73 minutes at 1 GHz).
- LOCKOUT stays set until power goes; nothing looks at it yet, there is no direct access port. TMON.CES: write 0 to clear. MADDR is a register of the die level.
- Sideband writes of single bytes are read, merged and written by `hbf_sbreg` (bytes not written: ISTAT gets 0, TMON.CES gets 1, so nothing is cleared by accident).

**Interrupt** = level = any bit of ISTAT & IMASK. ISTAT: write 1 to clear; a cause that comes in the same cycle stays. Causes: 0 an event was lost (NLOST), 1 page lost, 2 program failed, 3 erase failed, 4 block should be written anew, 5 block retired, 6 spare blocks, 7 heat, 8 link, 9 tables,
10 job done, 11 ready, 12 stop done, 13 core dies dead, 14 new snapshot. A lost page sets 1 and 4.

## 4. Formats of the logs (words of 32 bits, lowest first; time = microseconds since power-up, 48 bits). All of them outlive every reset but power-up
**HBF error log** (page 1): 64 entries of 16 bytes, entry number k at place (k - 1) mod 64, newest number in NERR. **UCIe error log** (page 2): 32 entries, newest in NLINK. A place without an entry is all 0. The log is empty: 0x3.
So entry k is in piece ((k - 1) mod 64) >> 2, words 4 ((k - 1) mod 4) and up. 64 bytes are always of one moment, a longer read is not: check the numbers, an older entry may have been written over meanwhile.
- word 0: number, 1 = first since power-up. word 1: time, low half
- word 2: [31] = 1, [30:27] kind, [26:23] code, [22:20] info, [19:17] read-retry stage, [16] 0, [15:0] time, high half
- word 3: [29:23] physical block, **filled in only for kinds 2 to 6 and kind 9 code 4: for pages that were read (kind 1) it is always 0, and 0 is also the number of a real block**; [22:0] page {block of plane[6], page of block[10], plane[7]}, for kind 3 code 2 and 3 and kind 6 code 0 only the plane, the rest 0; kind 7: [7:0] temperature. In the UCIe error log: [31:16] repeats, [15:0] wrong check sums of the link so far (low halves)

| kind (bit in LOGKIND) | code |
|---|---|
| 1 page (page lost: bit 1; many corrections: bit 0) | 4 lost after the last stage, 5 corrected, but RDCFG.CECC_THR or more bits in 64 bytes |
| 2 program | 7 failed |
| 3 erase | 7 failed before a rewrite, 2 failed in a Secure Erase, 3 the same, block was out of use before |
| 4 refresh | 5 (info 1) block read more often than RDLIM |
| 5 retired | 8 (info 1) this block of the host is gone, its contents must be written elsewhere |
| 6 spare | 0 the last spare block of a plane is in use, 1 block rewritten in place although KEEP is set |
| 7 heat | new state: 0 normal, 1 light, 2 severe, 3 shutdown |
| 8 link (always in the UCIe log; bit 8 off: not in the other one) | 1 up, 2 retrain, 3 PHY error, 4 asked for by the protocol layer, 5 partner cannot do it, 6 no answer over the sideband, 7 repeats did not help, 8 error of AXI over UCIe, 9 sideband packet damaged, 10 / 11 BUCR 00 / 01 carried out, 12 the other die has reset its adapter alone |
| 9 tables | 1 copy damaged, older one used, 2 rebuilt from the factory marks, 3 copy of another size, 4 table block failed (page = its plane, physical block = its number), 5 could not be saved, 6 core dies do not answer, 7 power lost without a stop: contents given up |
| 10 job | end of a Secure Erase: 0 done, 2 a block could not be erased, 3 only blocks that were out of use before, 4 cut short |

**Smart log** (page 0): 32 words. "high / low" = [31:16] / [15:0].
0 starts / flags. 1 share of the full rate / highest [15:8] and present [7:0] temperature. 2, 3 time low, high. 4, 5 pages read low, high. 6 pages corrected. 7 with many corrections. 8 read at a later stage. 9 lost. 10 erased pages read. 11 pages of which a write was accepted. 12 pages programmed.
13 blocks erased. 14 failed programs. 15 failed erases. 16 physical blocks out of use / blocks of the host retired. 17 spare blocks of the poorest plane [18:16] / most erase cycles. 18 average erase cycles. 19 their sum. 20 NERR. 21 NLINK. 22 NSNAP. 23 NLOST. 24 number of the saved copy of the tables.
25 seconds in light, 26 in severe throttling. 27 link errors (codes 3, 5 to 9 of kind 8) / retrains. 28 [16] Secure Erase runs / blocks still to erase. 29 to 31 zero.
flags: 0 run, 1 EN, 2 core dies dead, 3 light, 4 severe, 5 shutdown, 6 CATTRIP was high, [9:8] SHST, [12:10] STAT.START. Temperatures: 0.5 C per step from 0 C.

**Telemetry** (page 3): 16 snapshots of 16 words, number k at place (k - 1) mod 16, every minute (VSTSZ[31:16]: value, unit 0 s, 1 min, 2 h) or by CTRL.SNAP.
0 number. 1 time low. 2 flags / time high. 3 share / highest temperature since the last snapshot [15:8], present one [7:0]. 4 pages read low. 5 spare blocks [18:16] / pages read high. 6 corrected. 7 many corrections. 8 later stage. 9 lost. 10 writes accepted. 11 programmed. 12 blocks erased.
13 out of use / retired. 14 NERR. 15 NLOST. A snapshot with a number above NSNAP was cut short by a reset.

Counters 6 to 15 have 32 bits and turn round; take differences. What does not fit into the queues is counted in NLOST and raises cause 0, never dropped silently. Not counted: pages and programs of the last 2 to 4 cycles before a reset; a reset may cost up to 1 us of time.

## 5. Where the specification contradicts itself or is silent, and what stands here
- Table 16 calls BUCR and TMON read-only, their fields are RW (l. 3107, 3125): the fields win; TMON.LTMS alone is a status bit and read-only. LOCKOUT is RO in l. 3289, written by the host in l. 3766: write 1. VSTSZ: the fields 31:16 and 17:16 overlap (l. 3224): value [31:18], unit [17:16].
- ENC has 4 bytes and fields up to bit 63: the lower 4 bytes. TMR: 64 bytes = 16 timers, not 64 (l. 2910, 3262); 0 and 1 are used. BUCC.SNAU is mentioned, never defined. TO and FIOSZ have a reset value of 0 that is reserved: the real ones stand there.
- MAXPEC: rated limit (l. 4621), not the present maximum (l. 3295): that is PECNOW. Secure Erase answered at its start: judgement (errata 4), l. 1625 needs it.
- FIOSZ: a quarter of the channel per port, but every port reaches all of it (errata T4). Reduced Capacity type 1 and 2, Remap status 0x5 and 0x6: product-specific.

## 6. Architecture, requirements, memories, results
```
 hbf_link_dev --ar,aw,w--> hbf_route --f_*--> hbf_rd_core, hbf_wr_core       hbf_blk <--ad,bm,bq-- hbf_csr_job, hbf_csr
      ^                    | per port: queue -> hbf_route_ord -> one of three   hbf_boot, hbf_therm --levels, settings--> hbf_csr_regs
      +--r,b-- hbf_route_join <-- flash | ADMIN (m_*) | refused in the route    events of 7 sources --> hbf_log --> irq causes, log pages
                                         hbf_csr: one engine, one beat of 64 bytes after the other   hbf_sbreg --sb,ao--> hbf_csr
```
`hbf_route`: per port and direction the head of the queue goes to flash, to `hbf_csr`, or is answered in there; it waits while an older command with its ID is in another unit. `hbf_csr`: every port has a place for a read, a write, a beat of read data and a write answer, so a port that does not take its
answers holds up nobody else; a part that does not answer within 2^16 cycles counts as dead (STAT.DEAD_*) and costs no more waiting. `hbf_log`: one queue per source, one entry of 128 bits per event, counters beside it.

| requirement | source | where it is tested |
|---|---|---|
| all registers of table 16: address, reset value, access, side effects | l. 2760-3380 | `test_regs.py` against `spec_regs.py`, main band and sideband |
| all ADMIN commands with all answers they can give | l. 1277-2060, table 9 | `test_cmd.py` against `ref.py` |
| four ports beside flash traffic, order of equal IDs, every command answered | 5.2, l. 1461, plan 4 | `test_route.py`, `test_all.py` |
| read behind a write to its page: never the old contents | 5.4.3, l. 2303-2311 | `test_route.read_after_write`, `read_beside_a_write`, `read_behind_a_queue_of_writes`, `test_cmd.read_behind_a_write_behind_an_exchange` |
| exchange of zones beside reads | errata 06:37, l. 4968 | `test_cmd.exchange_waits_for_reads`, `exchange_after_exchange`; rules `a_alone`, `a_none` in the bench, always on |
| severe throttling: commands finished first, then ready low | 9.2, l. 4681 | `test_route.severe`, `test_all.py` |
| lost link: all drained, no old answer afterwards, nothing carried out twice | errata 13, review 1.12, 2.9b | `test_route.link_lost`, `commands_during_a_flush`, `flush_behind_the_last_answer`, `test_cmd.link_lost_before_a_job_is_taken`; rule `a_clean` |
| logs, overflow, snapshots, interrupt; LOCKOUT and logs kept through resets | 5.2.4.4, 11.5, errata R4 | `test_log.py`, `test_regs.things_that_happen` |
| timers in every unit and speed grade | l. 2910, errata R6 | `test_tmr.py` |

**Memories:** one per channel, outside the three modules: `ram_1r1w #(.AW(8), .DW(128))` at `hbf_log.lm_*`, 256 words x 128 bits, one write and one read port, no bit enables, keeps its contents through every reset but the loss of power (words 0..63 error log, 64..127 blocks to be written anew, 128..159 link log, 192..255 snapshots).
**Macros:** `hbf_route`, `hbf_csr`, `hbf_log`; all outputs but the ready signals, `f_*`/`m_*` valids and `fl_idle`, `ad_wait` come out of registers.

**Synthesis** (`python tb/hbf_csr/synth.py <unit>`, ASAP7 typical, target 1,000 ps, 200 ps at every port, no wires, 25 Dec; `results/hbf_csr_synth.json`):
| module | area | of it flip-flops | shortest period | memory | worst path |
|---|---|---|---|---|---|
| `hbf_route` | 9,807.4 um2 | 4,207.6 um2 | 685.7 ps | - | input `run` -> `f_ar_valid[1]` |
| `hbf_csr`, PL_LG 7 | 3,868.3 um2 | 1,538.5 um2 | 657.4 ps | - | calculation of the timers |
| `hbf_log`, PL_LG 7 | 1,557.0 um2 | 630.1 um2 | 709.0 ps | 32,768 bits | growth of the counters of the write path |

**Tests** (`python tb/hbf_csr/run.py <group> PARAM=...`; bench with stand-ins for flash, block management and always-on registers; every run with its parameters and a digest of its sources in `results/hbf_csr_tests.json`, no failure):
small channel (PL_LG 4) regs 11, cmd 17, route 18, log 15 tests with 3 seeds each, `all` (mixed traffic, resets, losses of the link) with 20 seeds; 128 planes (PL_LG 7, BLK_LG 10, LB_W 6) regs, cmd, log, `all`; 256 planes (LB_W 5) regs, log, `all`;
16 zones (ZB_LG 2, LB_W 4) regs, cmd, log, `all`; special builds: short limits (18 cmd tests, 2 seeds), counters of flash commands with 3 bits (route 17), fast clock for the snapshots; the timers alone; 13 sizes. (One cmd test needs the short limits, one route test cannot run with counters of 3 bits.)
Measured by `route` (seeds 1 to 3): every port both ways at once 1.000 beats per cycle of reads and 0.982 to 0.990 of writes; slowest of 16 ADMIN commands under endless flash traffic 167 cycles; longest flush 442 cycles; 928 reads met a write to their page, 778 waited for it, 116 were refused with 0xA, none got old data.
**Planted bugs** (`python tb/hbf_csr/mutate.py`, `results/hbf_csr_bugs.json`): 117 of 117 caught on the final files (`hbf_csr` 28, `hbf_route` 25, `_csr_job` 19, `hbf_log` 17, `_route_ord` 11, `_csr_regs` 9, `_csr_tmr` 6, `_route_join` 2).
The eight tests of the outside reviewers on the final files: 5 pass. The other three ask for more than was decided: one does not allow 0xA for a read behind a queue of writes to its page, two send register writes in the middle of a page with another ID than ADMID (they wait then, see "Order").
**Simulation and synthesis read the RTL alike** (`python tb/hbf_csr/as_read.py`, `results/hbf_csr_as_read.json`): all 62 tests of the small channel (route 18, cmd 17, regs 11, log 15, `all` 1) pass on what yosys and slang make of the RTL, and none of its 718 registers (426 with a reset) differs from the RTL at any clock. The check sees a line that both read differently: with `left[4'(i)]` planted in `hbf_csr_job` its tests fail and `an_valid` differs, while a search for undefined values in the netlist finds nothing. Not run at the full size; there the layout flow does it with the same tests (step "read": `hbf_route` done, `hbf_mgt` to come).

**Assumptions and open points**
- Limits of 2^20, 2^22 and 2^26 cycles are tested with 2^12 to 2^14; the reset gap with 64 cycles instead of 1,024. Timing without wires: the finished layouts (`lay/rtl_host`) decide.
- The bench is mine on both sides of every port to the neighbours; the real ones only run in the tests of owner top (`tb/hbf_top`).
- `lockout` has no user yet; the self test (0x07), the scratchpad (type 01) and security are not there.
- A host that does not take the answers of its reads delays an exchange of zones by up to 4 ms, and with it the reads of all ports.
