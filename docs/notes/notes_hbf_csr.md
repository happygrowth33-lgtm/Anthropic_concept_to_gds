> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Registers, commands and logs of a channel: `hbf_route` (+ `_ord _join`), `hbf_csr` (+ `_regs _job _tmr _pkg`), `hbf_log` (owner csr)

Register table as data: `rtl/hbf/gen_csr.py` (`--table` for people, `--json` for programs) -> `hbf_csr_pkg.sv`. The table of the tests (`tb/hbf_csr/spec_regs.py`) was typed from the specification by itself; both agree in all registers.
"l." = line of the text version of the specification.

## 1. Ports: what differs from hbf_die.md 3.2 to 3.7
**New since 25 Dec 06:30 (errata 06:23 and 06:37); the files with it are in the repository since 07:16:**
(a) **An exchange of zones waits for older flash reads and holds back younger ones.** Three wires, connected in `hbf_channel` since 07:23: `rd_hold` (`hbf_csr` -> `hbf_route`), `rd_none` (`hbf_route` -> `hbf_csr`), `rd_idle` (`idle` of `hbf_rd_core` -> `hbf_csr`).
   For the layout: up to eight registers may stand in each of the three wires.
(b) `hbf_csr` has an input `st_safe`: "the contents would survive a loss of power now" -> STAT.SAFE. **boot:** please drive an output of this name (1 from S_STOPPED on, only if the copy was written; 0 from the next reset on), **top:** connect it. Until then its default value 0 holds.
(c) Reset values: BUCCAP.MOCS and BUCC.MOCS are 7 (256 commands): BUCC reads 0x07040040 after a reset, not 0x0D040040. (d) A flash read that has waited 256 cycles for a write to its page at the same port gets 0xA and never reaches `hbf_rd_core`.

1. **`hbf_route`**: inputs `shst[2] fatal severe flush`, outputs `flushing fl_idle ad_wait`; parameters `ADM_ID CNT_W=10 SEV_LG=12 WAIT_LG=8`. Only AxUSER[1:0] = 00 goes to the cores, everything else to `hbf_csr`.
   `flush` (one cycle or longer) = the link is lost: nothing new is taken, what is under way is drained, its answers are thrown away here and only here. `flushing` falls when all has ended.
   While `flushing` = 1 the data on `f_w_data` may be made up: `hbf_wr_core` gets `flush` = `flushing` and must not collect them (errata 13).
2. **`hbf_csr`**: inputs `cold flushing fl_idle ad_wait lk_stat[8][32] ad_dop[2] st_share[16] st_bad[16] st_spare_min[3]`, outputs `lockout lg_forget lg_kind[11]` (instead of `lg_filter`); `lg_cause[15]`, no `ad_busy`.
   `cfg_retry_host cfg_max_lvl cfg_cecc_thr cfg_batch_wait` change only while `fl_idle` = 1. **`cfg_t_collect` counts steps of 1,024 cycles, 0 = no limit** (errata R6, changed 25 Dec 04:50, fits `hbf_wr_dir`); `cfg_batch_wait` counts cycles.
   `rst_req` stands for 256 cycles, `rst_type` is steady around it; of several requests that wait the one with the highest type is carried out. `ad_op` 3 = end unfinished rewrites (errata K10). An `ad_valid` that is not taken within 2^20 cycles, or when `run` falls, is taken back.
3. **`hbf_log`**: `lg_kind[11]`, `lg_forget`, `lg_cause[15]`, `lk_stat[8][32]`. Its memory has to keep its contents through resets. `pe_valid`: at most one page per 32 cycles and channel.

## 2. Commands (AxADDR[7:0] = opcode, AxUSER = 010 binary; answers carry {info[8:6], status[5:2], type[1:0]} in R/BUSER)
Use one AXI ID (register ADMID, 0x3FFF) for ADMIN commands and for nothing else: then they never wait for flash commands. Every status other than 0 comes with SLVERR and zero data. Every beat of a burst has a status of its own; a write gets the first one that is not 0.

| opcode | what it does | refused with |
|---|---|---|
| 0x01 Set Feature, write, AWLEN 0 | AWADDR[31:8] = byte offset of the register, WDATA[31:0]. All or nothing | 0x1 no such register, 0x3 nothing in it can be written, 0x2 reserved value or bit |
| 0x02 Get Feature, read, ARLEN 0 | RDATA[31:0], the rest 0 | 0x1 no such register |
| 0x03 Secure Erase, write | [10] = 1 and [9:8] = 10 zones of WDATA[31:0], 00 or 01 the whole channel. **0x0 means "has begun"**, see 3. [11:10] = 00: nothing is done, 0x0 | 0x1 SES 1x or CT 11, 0x2 no zone, zone that is not there, 0x3 one runs already |
| 0x04 Get Log Page, read | [9:8] = 0 smart, 1 HBF errors, 2 UCIe errors, 3 telemetry; [31:16] = first piece of 64 bytes; ARLEN + 1 pieces | 0x1 page, 0x2 behind the end (2, 16, 8, 16 pieces), 0x3 log is empty |
| 0x07 self test | not there | 0x1 |
| 0x08 Zone Remapping, write | [15:8] = 0; WDATA = 16 pairs {destination[31:16], source[15:0]}, twice the same number = unused place. Answered at the end. Both zones read as blank (0x7) afterwards. **All flash reads of the channel stand still** until it is over: it waits for the answers to older reads (up to 3 ms if one waits for an erase), then takes some microseconds, or up to 3 ms if a block of the two zones is being programmed or erased. An ADMIN read behind such a flash read at the same port waits with it; writes and the sideband go on | 0x1 zone (too large, twice), 0x2 type, 0x5 BUCC.WLS is not 10, 0x6 info 6 another job runs, 0x6 info 3 an older read had no answer for 2^22 cycles (4 ms): in all these cases nothing is exchanged. 0x4 info 3 after 2^26 cycles: the exchange still goes on, reads go on, too: none to the two zones until JOB.REMAP = 0 |
| 0x09 Read UCIe Errors, read | eight words of the same moment: link state, wrong check sums, wrong numbers, repeats, retrains, damaged adapter messages, flits out, flits in | 0x2 |
| 0x0A Reduced Capacity, read | [15:8] = 0: one bit per block, 1 = retired. 1: blocks that should be written anew. 2: the same, and forget what was read. [31:16] = piece of 64 bytes (16 of them), bit = block {block of plane[5:0], plane[6:0]} | 0x1 type, 0x2 place |
| 0x20 registers, read or write | AxUSER[2] = 1: this channel, 0: always-on registers. AxADDR[31:8] = byte offset, plain (MADDR counts for the sideband only). Beat i = offset + 4 i, one register per beat in [31:0] | 0x1 not there |

Unknown opcode, or type 01 or 11: 0x3. All opcodes: 0x4 with info 2 core dies not ready, 3 a part inside did not answer (or link lost), 4 the job failed, 5 length of the burst, 6 another job runs. Info 7 = a reserved bit is set in address or user:
the specification does not say "ignored", so they are refused. Register writes with 0x20 are answered with 0x0 also if nothing in the register can be written; fields that get a reserved value keep the old one.

Flash commands that never reach the cores: read 0x2, write 0xD (vendor code), info 1 EN = 0, 2 start under way, 3 stopping or stopped, 4 core dies dead (BUCFS); 0x9 info 1 severe throttling, then all ready signals go low; the sideband goes on.

**Order.** Answers with one ID come in the order of their commands, flash or ADMIN. An ADMIN command waits only if an older flash command of its port and direction with its ID, or (new ID) one that could have it, has no answer yet. A read waits for writes to its page that still stand at
the same port; after 256 cycles it gets 0xA (write is pending): repeat it. Between two ports, and between other reads and writes, there is no order: wait for the answer. An ADMIN write with the ID of a half-sent page (or a new ID that could be one of its IDs) waits until this page ends or its time limit (TMR0) is over, for ever if TMR0 is 0. After a loss of the link a write without an answer is unknown: start the block again with page 0.
Limits: the link hands on 64 reads and 128 writes of a port at a time (1,022 fit in here). Of single 64-byte writes one port can have two pages open. Every port reaches the whole channel (errata T4).

## 3. Registers and MMIO space (sideband: offsets below 0x1000 only; main band: opcode 0x20)
Table 16 below 0x300, all with the resets of `--table`. Beyond it:
- `0x400 + 4 z`: erase cycles of all blocks of zone z. `0x10000 + 8 b`: block b = {block of plane, plane}: {retired, failed, blank, over, keep, busy, lost[2], 4'd0, reads[20]}; `+ 4`: {5'd0, next[11], cycles[16]}. Only while STAT.RUN = 1.
- 0x300 VID, 0x304..0x314 R1..R5 of the address calculation (4, 32, 1024, 64, 128), 0x318 MAXDLU (64), 0x31C/0x320 ZONES (32) / pages of a zone, 0x324 ADMID, 0x330 RDCFG, 0x334 BLKCFG, 0x338 RDLIM, 0x33C WRCFG, 0x340..0x348 heat control.
- 0x350 STAT, 0x354 TEMP, 0x358 COPY, 0x35C JOB, 0x360 PECNOW, 0x364 BLOCKS, 0x368 SPARE, 0x370 ISTAT, 0x374 IMASK, 0x378 LOGKIND, 0x37C CTRL, 0x380 NERR, 0x384 NLINK, 0x388 NSNAP, 0x38C NLOST, 0x390 TIME, 0x394 JOBZ, 0x3F8 SCRATCH.

Rules for the firmware:
- **Start:** wait for BUCSTS.RDY = 1 (BUCCAP.TO: 500 ms; or cause 11), read STAT.START (2, 5: contents lost; 5: the bad blocks found since delivery are forgotten, too, so keep a list of your own if the stack may be without power for long), geometry, bitmap 0x0A; set BUCC.EN. RDY = 0 also in severe throttling and shutdown.
- **Stop:** BUCC.EN 1 -> 0, wait for SHST = 2 (cause 12); a running Secure Erase is cut short (JOB.SE = 3). STAT.SAFE = 1: power may go now. EN = 1 starts again. What a stop has saved serves for one start: before the power goes again write EN 1 and then 0, also if nothing was read or written.
- **Secure Erase** and jobs of CTRL run in the background: JOB.ERASE, JOB.LEFT (blocks to go), at the end JOB.SE = 2 (all erased) or 3 (not all: a block failed, a stop or a reset came in between), event 10, cause 10. Until JOB.SE = 2 the data are not gone.
- **Remap** needs BUCC.WLS = 10. **KEEP** (BLKCFG) is made for writing the **same** contents again (refresh): the block stays readable meanwhile, and moves also with WLS = 10. The rewrite has to go on to the last page, or be ended with CTRL.RELEASE for the zones in JOBZ.
  With new contents take care: a rewrite that starts again at page 0 shows the contents from before the rewrite once more, also in pages that had been answered as written. Read what is still needed before page 0 is written again.
- **CTRL**: CLEAR and RELEASE in one write are refused, JOB.CJ = 3 (Set Feature still answers 0x0). SNAP and FORGET go with either.
- **BUCR** = 0x484246 << 8 | type: the reset comes when the answer has left (1,024 cycles without a waiting answer; 65,536 cycles at most). Requests that come before the last reset is over: one more reset, with the highest type of them.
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
- word 3: [29:23] physical block, [22:0] page {block of plane[6], page of block[10], plane[7]}; kind 7: [7:0] temperature. In the UCIe error log: [31:16] repeats, [15:0] wrong check sums of the link so far (low halves)

| kind (bit in LOGKIND) | code |
|---|---|
| 1 page (page lost: bit 1; many corrections: bit 0) | 4 lost after the last stage, 5 corrected, but RDCFG.CECC_THR or more bits in 64 bytes |
| 2 program | 7 failed |
| 3 erase | 7 failed before a rewrite, 2 failed in a Secure Erase, 3 the same, block was out of use before |
| 4 refresh | 5 (info 1) block read more often than RDLIM |
| 5 retired | 8 (info 1) this block of the host is gone, its contents must be written elsewhere |
| 6 spare | 0 the last spare block of a plane is in use, 1 block rewritten in place although KEEP is set |
| 7 heat | new state: 0 normal, 1 light, 2 severe, 3 shutdown |
| 8 link (always in the UCIe log; bit 8 off: not in the other one) | 1 up, 2 retrain, 3 PHY error, 4 asked for by the protocol layer, 5 partner cannot do it, 6 no answer over the sideband, 7 repeats did not help, 8 error of AXI over UCIe, 9 sideband packet damaged, 10 / 11 BUCR 00 / 01 carried out |
| 9 tables | 1 copy damaged, older one used, 2 rebuilt from the factory marks, 3 copy of another size, 4 table block failed (page = its plane, physical block = its number), 5 could not be saved, 6 core dies do not answer, 7 power lost without a stop: contents given up |
| 10 job | end of a Secure Erase: 0 done, 2 a block could not be erased, 3 only blocks that were out of use before, 4 cut short |

**Smart log** (page 0): 32 words. "high / low" = [31:16] / [15:0].
0 starts / flags. 1 share of the full rate / highest [15:8] and present [7:0] temperature. 2, 3 time low, high. 4, 5 pages read low, high. 6 pages corrected. 7 with many corrections. 8 read at a later stage. 9 lost. 10 erased pages read. 11 pages of which a write was accepted. 12 pages programmed.
13 blocks erased. 14 failed programs. 15 failed erases. 16 physical blocks out of use / blocks of the host retired. 17 spare blocks of the poorest plane [18:16] / most erase cycles. 18 average erase cycles. 19 their sum. 20 NERR. 21 NLINK. 22 NSNAP. 23 NLOST. 24 number of the saved copy of the tables.
25 seconds in light, 26 in severe throttling. 27 link errors / retrains. 28 [16] Secure Erase runs / blocks still to erase. 29 to 31 zero.
flags: 0 run, 1 EN, 2 core dies dead, 3 light, 4 severe, 5 shutdown, 6 CATTRIP was high, [9:8] SHST, [12:10] STAT.START. Temperatures: 0.5 C per step from 0 C.

**Telemetry** (page 3): 16 snapshots of 16 words, number k at place (k - 1) mod 16, every minute (VSTSZ[31:16]: value, unit 0 s, 1 min, 2 h) or by CTRL.SNAP.
0 number. 1 time low. 2 flags / time high. 3 share / highest temperature since the last snapshot [15:8], present one [7:0]. 4 pages read low. 5 spare blocks [18:16] / pages read high. 6 corrected. 7 many corrections. 8 later stage. 9 lost. 10 writes accepted. 11 programmed. 12 blocks erased.
13 out of use / retired. 14 NERR. 15 NLOST. A snapshot with a number above NSNAP was cut short by a reset.

Counters 6 to 15 have 32 bits and turn round; take differences. What does not fit into the queues is counted in NLOST and raises cause 0, never dropped silently. Not counted: pages and programs of the last 2 to 4 cycles before a reset; a reset may cost up to 1 us of time.

## 5. Where the specification contradicts itself or is silent, and what stands here
- Table 16 calls BUCR and TMON read-only, their fields are RW (l. 3107, 3125): the fields win. LOCKOUT is RO in l. 3289, written by the host in l. 3766: write 1. VSTSZ: the fields 31:16 and 17:16 overlap (l. 3224): value [31:18], unit [17:16].
- ENC has 4 bytes and fields up to bit 63: the lower 4 bytes. TMR: 64 bytes = 16 timers, not 64 (l. 2910, 3262); 0 and 1 are used. BUCC.SNAU is mentioned, never defined. TO and FIOSZ have a reset value of 0 that is reserved: the real ones stand there.
- MAXPEC: rated limit (l. 4621), not the present maximum (l. 3295): that is PECNOW. Secure Erase answered at its start: judgement (errata 4), l. 1625 needs it.
- FIOSZ: a quarter of the channel per port, but every port reaches all of it (errata T4). Reduced Capacity type 1 and 2, Remap status 0x5 and 0x6: product-specific.

(Section 6 with memories, tests, areas and planted bugs follows this morning: they are measured again with the files of 07:16.)
