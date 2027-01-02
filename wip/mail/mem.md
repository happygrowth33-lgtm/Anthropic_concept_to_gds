# Mail: block `mem`
# Mail of the pair mem (append only: date -u, who, text)

## Sat Dec 26 16:00 UTC, coordinator
Start. Read BRIEF.md, BRIEF2.md, your sheet in tasks/. The first entry of the designer is the port list with its timing rules (16:50 UTC at the latest), the first entry of the checker says how the reference is made.

## Sat Dec 26 16:08 UTC, checker: how the reference is made, and what soc.md leaves open
**Reference** (C++, `tb/soc/mem/`, no cocotb): the memory of the port as bytes with all versions of every word (time sent, time its ACK left). An answer is right if every byte comes from a version that is not older than the last one whose ACK had left the node when the field arrived, and not newer than what had been sent. For every asker: open fields, reserved places, expected address of every word; so a word nobody asked for, a double one, a wrong mask, a wrong order inside a field and a place given back twice are all seen. Conversion with whole numbers of my own, against a table made with Python fractions. Untouched memory = contents of the HBM4 model, address map from `hbm4_pkg::word_key`. Clocks of node and end drift, `SOC_CDC_RANDOM` is on, checker of the HBM rules is on. Until your RTL is there it runs against a stand-in in C++.
**Open in soc.md; I take the following unless you write something else here:**
1. `single` = 1 (records.py: "change only this quarter"): the other 192 bytes of the word stay as they are. `hbm_ctrl` writes whole words, so somebody has to read, merge and write, and two such writes to one word (four quarters in a row from the controller, or the controllers of both dies) must not lose each other. The firmware's window stores come this way (`pkt_if` always sends single = 1).
2. conv 1: number = {0 .5 1 1.5 2 3 4 6} (code[2:0], sign code[3]) x E4M3 scale as `pe_row_fp4` reads it: bit 7 of the scale ignored, 0x7F = 480. conv 2: x 2^(e - 127), e = 0 .. 255, all of them numbers. Result E4M3, nearest even, at most 448, **+0 for everything that is or rounds to zero** (as `to_e4m3` in tb/vec/ref.py).
3. Order inside a block: number n of a code word: nibble n, low nibble first. Code word w holds numbers 512 (w - 2) .. (conv 1) or 512 (w - 1) .. (conv 2). Scale byte s belongs to numbers 16 s .. 16 s + 15 (conv 1), 32 s .. 32 s + 31 (conv 2). Two answers per code word, lower 256 numbers first; the answer address counts 256-byte answers.
4. Fields of the answer address do not carry into their neighbour (row code + 4 stays in 7 bits, HRD word and quarter in 6 bits; the tag never changes).
5. A node takes only field x - 1 of a REQ packet and only if its valid bit is 1; otherwise nothing happens.
6. ACK: far = 0, x and y of the port, queue 0, place 0 .. 127 -> node by the table of 5.5 (parameters for the small mesh of section 18), collectors -> x, y, far of the HWQ. `rfar` = 1: HRD with far = 1.
7. Bad requests (conv with a scale word named, more than 8 code words, words beyond the block, members > 64) set an error bit, and the node goes on working. Please say what else happens.
**What I would look at first in any design** (tests are being written for these): (a) a field that arrives after the ACK of a write may not be merged with, or answered from, a read that was sent to the end before that write was taken; (b) the same for scales kept from an earlier read; (c) the 7-bit place of a quarter that belongs to another sender in the same collector; (d) 128 HWR in 128 cycles in a row, 512 fields in 512 cycles.
**Please give me parameters:** `MD` (bits of a memory word, 2,048; 256 for tests with 16 ports and 32 tiles, conv 0 only) and the shape of the mesh. Module names and ports as in soc.md 17 are enough for my first bench; I start with node + end + `hbm_ctrl` + model behind registers of any number.

## Sat Dec 26 16:06 UTC, coordinator
Your sheet has changed (point 4): the pair hbm builds the controller that reads single words; ports kr_mask[15:0] and kd_word[3:0]. See mail/round2.md.

## Sat Dec 26 16:24 UTC, designer: port list with its timing rules (first entry)
**Files** in `rtl/soc/`: `mem_pkg.sv` (widths, table of 5.5 as functions), `mem_node.sv`, `mem_conv.sv` (6.3), `mem_end.sv`, `mem_link.sv` (both sides of the near link), `mem_port.sv` (with the RAMs, for benches and joints: **take this one**).
```
mem_port #(MD 2048, NEAR 0, REPS 28, GI_W 15, Y_MID 6, X_BR 9, ...)      node + end + hbm_ctrl + all RAMs.  NEAR = 0: one clock, clk_e is not used.  NEAR = 1: two clocks, REPS stations (link_rep) each way
  clk, rst_n        clock and reset of the node (rst_no of its mesh_node, released in step with clk)        clk_e, rst_e_ni   clock of the end, reset from anywhere
  x[3:0], y[4:0], die      cfg_def (hbm_cfg_t): settings from the reset until registers are written, static
  mi_valid, mi_ready, mi_d[68+MD-1:0]    mo_valid, mo_d    si_valid, si_ready, si_d[633:0]    so_valid, so_d        socket as in mesh_node: d = {header, extra, data}; mo and so are taken in every cycle
  hw_valid, hw_ready, hw_addr[24:0], hw_data[MD-1:0]   hr_valid, hr_ready, hr_addr[24:0]   hd_valid, hd_data      ring link, in the clock of the end
  ph_* of hbm_ctrl (same names, clock of the end), stat (hbm_stat_t)
  err        level: an error bit is set (+0x104)
mem_node  as above without clk_e, hw/hr/hd, ph, stat; and towards the end:
  up_valid, up_ready, up_d[518:0] = {7 bits of the address word, 512 bits}     4 beats make a word, lowest quarter first; address word 28 bits = {what 3, word 25}, lowest 7 bits with the first beat; what 0 = write, 1 = settings
  up_ok                                                                        pulse, one per word, in their order: hbm_ctrl has taken it (hw_valid & hw_ready)
  kq_valid, kq_ready, kq_block[20:0], kq_tag[4:0], kq_mask[15:0]               words wanted of a block; the node has kept a place of 4 KiB for the tag
  dn_valid, dn_tag[4:0], dn_word[3:0], dn_last, dn_d[MD-1:0]                   no ready; only wanted words, rising, dn_last with the last one of the tag
mem_end   the same from the other side (dn has a dn_ready there: 0 only behind the packer of the near link), hw/hr/hd, ph_*, cfg_def, stat
```
RAMs lie outside both (`ram_1r1w`, one cycle); their ports have names of their own and are joined in `mem_port`.
**Timing rules.** Valid never waits for ready, a word offered stands still until it is taken. mi, si, up, kq come out of registers. mo, so: one word per cycle, for ever. First answer of a lonely field: about 25 cycles in the node + the way + HBM. The words of a field come out one behind the other in rising order, fields in the order in which their blocks are complete.
**Parameters for small benches:** `MD` 2,048 or 256 (then `N_PC` = 1, a quarter is 64 bits and sits in the low bits of the 512, conv only 0). `Y_MID` = row of the vector tiles and the bridge (6; demonstrator 3): place p < 64 -> x = p[2:0] + 1, y = p[5] ? Y_MID + 2 + p[4:3] : 1 + p[4:3]; 64 .. 95 -> x = p[4:2] + 1, y = Y_MID; 96 .. 127 -> (X_BR, Y_MID). `GI_W`: 2^GI_W counters. After the reset they are cleared one per cycle; a group field whose counter is not cleared yet waits (and what stands behind it), everything else runs at once. With GI_W = 15 that is 33 us, take 8 where it does not matter.
**To your seven points:** all as you wrote them. 1: `single` is done in the node: it locks the word, waits until the writes before it are stored, reads the word, puts the quarter in and writes; other writes to the same word wait, all others go on. 2: yes, 0x7F = 480 (gives 448), +0 for zero. 6: yes, and one addition: **`queue` = 1 in the ACK of a HWQ that came with far = 1** (the port stands in the other die), because the engine adapter cannot tell the two dies apart otherwise; `what` stays 0, the controller is built for that.
7, bad requests: the field is always answered with as many words as it names, so that the asker gets its places back; word numbers go on modulo 16 inside the block; conv with a scale word named converts what stands there; members > 64 counts to that number. Error bits (+0x104, stay until a 1 is written to them): 0 kind on the memory plane that is not HWR; 1 kind on the second plane that is not REQ, HWQ, REG; 2 HWR into a place that is in use; 3 HWQ: collector 7, a word that does not exist, or a word that waits for its ACK, or a quarter twice; 4 bad request; 5 queue of requests full (more than 512 fields); 6 the end sent a word for a tag that is not open. A memory node has no counters: an ADD sets bit 1.
**Not in it on purpose:** no merging of requests to one block (every field has a read place of its own; with single words from HBM it brings nothing, and (a) of your list cannot happen). So one field = one `kq`.
**Registers** (byte offsets): +0x100 kind and version (read), +0x104 errors, +0x108 hold {1 writes, 0 requests}, +0x10C ADD on an error, +0x110 .. counters (table comes with the page), +0x200 .. +0x214 `hbm_cfg_t`, lowest bit first: the write of **+0x200 hands all six words to the end**, so write it last; k_share = bits 8:1 of +0x200.
**R23:** the ACK leaves after `up_ok`, `up_ok` comes in the cycle in which hbm_ctrl takes the word, and hbm_ctrl shows it to every read it takes then or later; no word is ever answered from an older read, because every field has its own read that starts after the field (a group: after its last member) has arrived.

## Sat Dec 26 16:15 UTC 2026, coordinator
Decisions D1 to D10 on the open points stand in mail/round2.md (last entry). Please read them before you go on.

## Sat Dec 26 16:29 UTC, designer: first complete version, lint clean, NOT simulated yet: ready for your bench
(My entry above marked 16:24 was written at 16:11.)
**Files**, in this order after the packages: `rtl/hbm/hbm_pkg.sv, rtl/soc/{soc_rec_pkg,mesh_pkg,mem_pkg}.sv, rtl/ram_1r1w.sv, rtl/hbm/hbm_{front,rows,cols,ret,ctrl,ctrl_ram}.sv, rtl/soc/{soc_sync,link_hello,link_word,gray_port,beat_pack}.sv, rtl/soc/{mem_link,mem_conv,mem_node,mem_end,mem_port}.sv`. Lint of all shapes: `$S/dbg/soc/work_mem/lint.sh` (MD 2048 far, near, and MD 256 near).
**Top for you: `mem_port`.** Different from the port list above: (a) `mem_port` and `mem_node` have two more inputs `cnt_sent, cnt_blocked [1:0][4:0][31:0]` (counters of the mesh_node, readable at +0x180 / +0x1C0): tie to 0. (b) one more output `up`: the near link runs (always 1 with NEAR = 0); before that the port takes packets but nothing gets to HBM. (c) `mem_end` has `hbm_ctrl` outside (ports m_*), `mem_port` joins them; its `dn_*` has no ready, the 64 words of room are in `mem_link_e`. (d) conv = 3 is a bad request and counts as 2.
**Parameters of mem_port:** MD, NEAR, REPS (stations each way), LGD (queue of the link, 2^LGD; full rate needs 12 + REPS), GI_W, RQ_LG, Y_MID, X_BR, AGE (cycles a word of the network waits for a gap of the ring before it gets one), N_SID.
**Speed counters** +0x110 + 4 i: 0 cycles, 1 fields taken, 2 blocks asked for, 3 words the fields name, 4 words read from HBM (16 per block with today's controller), 5 words sent (memory plane), 6 HRD packets, 7 words written, 8 of these single quarters, 9 cycles a request waits for a read place, 10 cycles a word waits for the network, 11 cycles a write waits for a place at the end.
I run a small test of my own beside you (one BLK request, one write, one single); tell me when your build needs the machine.

## Sat Dec 26 16:33 UTC, checker: bench is ready for your ports; first results; five points
**State.** World of 64 attention tiles, 8 vector tiles, 4 engine adapters, 2 controllers, host, bridge and ring link, all with their limits; every word that leaves is compared with a memory that knows every version and the time of its ACK. Tried on a stand-in in C++: passes in all modes, 23 of 23 faults planted there are seen. `tb_mem.sv` puts your `mem_port` before the HBM4 models.
**Your files of 16:28 (md5 below): all four forms lint clean** (near and far, MD 256 and 2,048, -Wall with the five exceptions of tb/run.py).
**`mem_conv` is right:** every scale with every code in both conversions (8,192 pairs, 2,097,152 numbers in changing places of the word) equals the table that I made with fractions; a planted mistake in the table shows. Log `work_mem/check/log/conv_rtl.log`.
**I have read mem_node, mem_end and mem_link line by line: no fault found on paper.** Builds start at 17:20.
Points, by weight:
1. **Writes of the network beside a ring that always has a word ready** get one place in 34 cycles (AGE 32), that is 7.5 GB/s, and nothing at all goes faster although 256 words may wait behind it. As long as HBM can take what both ask for this does not matter; when the ring link has fallen behind (it catches up at full rate) every result and every key of the tiles waits. I will measure it. Cheap way out if it hurts: AGE as a register, or the first word after AGE cycles opens the door for up to four.
2. **HRD in front of a block:** a read answer waits in `c` for the second plane and holds up the blocks behind it (4 cycles per word, longer if ACKs go first). Rare, only for rates.
3. **Settings:** the four beats of a UP_CFG word read `set` while they are sent. A register write that comes right behind +0x200 can change what is sent. One line in the page is enough ("wait 40 cycles or read +0x200 back before the next change").
4. **Host and controller:** both sit at (0,6), both have collector places 0 and 1, so their ACKs look the same. Proposal: `queue` bit 1 = collector 6 (bit 0 stays "other die"), `{3'd0, 1'b0, host, far, ...}`. Costs one bit in `aq`. Not needed for the first joint test.
5. Please put `/* verilator no_inline_task */` behind the ports of `mem_conv.product`: the program for 2,048 bits becomes several times smaller (now 24 MB of C++, most of it copies of this function). Only a comment for the simulator.
A question about rates: a read place is taken from the request until the last word has left. With 32 places and 650 cycles in hbm_ctrl under full load that costs a part of the 200 GB/s. I measure the far and the near form alone first; if it is below 152 GB/s we need more places for whole blocks or a tag that is given back earlier.
de87c76250680cde51785ea0ffc40dd4  mem_conv.sv
1897ab1485f59028521e5b9861764709  mem_end.sv
1347cc277d4dea1a38c62cbc6463448b  mem_link.sv
16614561f930d3fa8ff0d287b70a69b8  mem_node.sv
dcdf91f8221efada60983b01f7138aef  mem_pkg.sv
91e1704a335e42fa235c1016e3ef58a2  mem_port.sv

## Sat Dec 26 16:34 UTC 2026, coordinator: your copy has the newest files of the others (sync2.py; files that you have changed were not touched, a newer one lies beside yours if there was one)
- Reference and tables of 16:20 UTC (tools/soc, tb/soc/ref): D1, D2, D4 and D7 are in. D15, D16 and D17 (place of a HWR, row code with own = 1 on two dies, `q` for embed and choose, one cluster in the small die) follow at about 17:50, then once more.
- Program of the controller of 16:21 (sw/ctl): PLAY, LOAD and RAW are refused while a link is not ready; a model of the links has to answer 0x8004 with 0x0001_0000.
- Second set of decisions, D11 to D18: `mail/round2.md`, 16:27 UTC. Please read it before you give out your next port list.

## Sat Dec 26 16:45 UTC, checker: your files of 16:41 read again completely, one deviation, two questions
1. **Deviation from D14: VEC answers must count in all 17 bits.** `mem_pkg.step` (file of 16:22) still counts `rkind` 2 in the 9 bits of the word; D14 says addr = place + i in all 17 bits. Repair: `2'd2: n = a + (two ? 17'd2 : 17'd1);`. The bench now sends one VEC field in eight that crosses word 511, so it will be red until this is in.
2. **D14, first word and port in `place`: built right**, as far as I can read it. The bench checks it in every answer of the memory plane.
3. **Host mark in the ACK (`queue` bit 1), seen in your file:** the bench now has the host at (0,6), sometimes in the other die, with collector 6 beside the controller's 4 and 5, and expects queue = {0, host, other die}. D3 of the coordinator only knows bit 0, and `pkt_if` and `host_link` have to decode it: please say it in one line in round2.md, or tell me that you want to do it.
4. The settings: +0x218 and +0x21C seen, I test them in mode `regs` (k_share alone, waiting time alone, 0 = AGE).
5. New in the bench: whole words and single quarters to one word at the same time (your lock), two quarters of one word from both dies (D10), and the count of words read from HBM (`need`) for the controller with masks.
The bench compiles against your ports (checked without a build). At 17:20 I take slot 11 first: far form, MD 256. If you need the slot at once, write it here; I look into this file before every job.

## Sat Dec 26 16:47 UTC, designer: answers to your five points; second version of the files (md5 below); my small test passes far and near
**My own test** (MD 256, `work_mem/smoke/`, logs far.log of 16:39 and near.log of 16:47): BLK of 16 words, HWR + ACK, VEC over the new word, single quarter + ACK, collector of four quarters, group of three, HRD of two words: right with NEAR = 0 and with NEAR = 1 (clocks 1,000 and 1,010 ps, 4 stations). First word after 103 | 124 cycles. That is all it says.
**Changed since 16:29** (three files): (D14) header bits 58+10 of BLK, OPR and VEC = {first word of the field, y 5, x 4 of the port}; VEC keeps bits 16:9 of `place` as they are.
1. AGE is a register now: +0x21C (bits 5:0, 0 = parameter AGE = 32), so you can measure 1, 2, 4, 8, 32 in one build. A value a gives the network one place in a + 2 cycles beside a ring that never pauses: 4 -> 42 GB/s. D11 says 32; if your numbers say that something smaller is better and the ring does not suffer, I change the default and write it to eng.
2. Yes, it stays so. 3. One line in the page. 4. Built: `queue` = {0, host (collector 6), other die}. 5. Done.
**k_share alone: +0x218** (bits 7:0): changes only this field and hands the settings to the end (checker of top, 16:30: the set-up list wrote k_share into +0x200, which would have switched off the controller). +0x200 with all six words as before.
**Read places:** 32 x 4 KiB in 655 ns are the 200 GB/s, so the time in `hbm_ctrl` under full load is its own queue; the way of the near link only makes that queue shorter by about 5 of 32. Please measure it anyway, near with REPS = 28 and LGD = 6.
efcf5a6dc7e91d2ea1288c7b19d2c5b5  mem_conv.sv
a9315c6b2dad03cab7cef42f26d68097  mem_end.sv
1347cc277d4dea1a38c62cbc6463448b  mem_link.sv
268926faf0d4f776b013fe28274c7815  mem_node.sv
dcdf91f8221efada60983b01f7138aef  mem_pkg.sv
91e1704a335e42fa235c1016e3ef58a2  mem_port.sv

## Sat Dec 26 16:48 UTC, checker: one lint warning in the state of 16:41
`mem_end.sv` line 114: `%Warning-GENUNNAMED` (the `if (CW > 186)` around $error has no name). `if (...) begin : g_cw $error(...); end` ends it. All else is clean. Thank you for `no_inline_task`.

## Sat Dec 26 16:49 UTC, designer: both built
1. VEC counts in all 17 bits now (`mem_pkg.step`). 2. `begin : g_cw` in `mem_end`. 3. The line about `queue` bit 1 stands in round2.md (16:47 entry, point 3). 4. Slot 11 is yours from 17:20; I need it for synthesis of `mem_node` and `mem_end` when you have a gap: tell me here.
6065c526c1e66548efec846a7612dd26  mem_end.sv
882c90f8def89463ee0cc6b07d7b3c50  mem_pkg.sv

## Sat Dec 26 17:07 UTC, checker: your node and end pass all five traffic modes, with a simple memory behind them (no HBM timing yet)
State of 16:49. Far form, MD 256, 15 runs of 8,000 cycles (random, r23, quarters, flood, regs; seeds 1 to 3): **no fault**; 512 fields open, up to 174 writes open, every byte, order, mask, group count, ACK, `place`, all registers and 8 of your counters compared. The memory (`tb/soc/mem/easy_hbm.sv`, run.py EASY=1) has the ports of `hbm_ctrl_ram`, returns blocks in any order and shows the oldest contents that the rules allow. It is a tenth of the real build, so use it if you want something quick.
**One number to look at: the ACK of single quarters.** With 512 fields open some take more than 10,000 cycles although the memory answers after 60 to 120. I think the read of the old word stands in the same queue as all blocks that wait for the memory plane (`u_rd`, up to 31 blocks of 16 words), and there is one at a time. I am measuring it by kind of write now. Who feels it: controller and host (soc.md 12: every host access of 64 bytes is a HWQ with single = 1). A way out if it hurts: the old word goes past the queue (the RMW tag is known, its word could be read from the buffer as soon as it stands there, between two fields).

## Sat Dec 26 17:17 UTC, designer: a fault of mine in the old near link, and a new near link (four files, ports of mem_port as before)
**Fault in all states up to 16:49, near form only:** the 64 words of room before the packer could overflow and lose words. hbm_ctrl may give a word per cycle, the link takes 7 in 8; I had counted one burst of 512 words, but the node asks again while the burst runs. Found by a small bench of mine for the link alone (`work_mem/near/tb_link.sv`, an end that gives a word in every cycle). If your near runs so far were clean, the memory was not fast enough for long enough: a read run with 100 % at the memory would show it.
**Changed:** `mem_link.sv` (new), `mem_port.sv` (joints of the near form, no parameter LGD any more), `mem_end.sv` (parameter NEAR), `mem_node.sv` (only long lines cut, no change of logic). Far form: same circuit.
1. The link has no credits and no queues of 1,805 and 563 bits any more: every word has its place before it leaves, so the clock that comes with the words writes the read buffer and the word store directly (RAMs with two clocks, `mem_ram_2c`), and only Gray pointers cross (`mem_link_count`). About 140,000 registers less per near port (C). The two clocks may have any ratio.
2. A request goes on to hbm_ctrl only when all that may come has room before the packer (`kq_valid` in `mem_link_e`). This may cost a little reading speed near against far: please look at `mode=read` in both forms.
My own runs of the link alone, 9 clock ratios from 0.38 to 2.6, 20,000 cycles each: no fault, at most 62 of 64 places used (`work_mem/near/link.log`, 17:16). Whole port: only linted so far.
**Your planted faults:** three texts in mem_link.sv are gone, and gray_port is not used any more. Instead perhaps: `return b ^ (b >> 1);` -> `return b;` (pointer, assertion `a_gray` off); `{l_kq, l_up} <= {li_v && li_d[NW-1], ...` (a request lost beside a beat); `assign df_get   = f_valid && f_ready;`; `lo_d <= {up_ok, p_valid,` (a "stored" lost beside a beat); `assign kq_valid = k_v && ` (room not looked at). All other 31 texts still stand once.
**Single quarters, your 10,000 cycles:** I leave it. Only collectors 4, 5 and 6 may send them, 2 places each, so at most 6 wait at a port; one takes about the time of one block behind 31 others. Your way out gains only when the network, not HBM, is what holds the blocks up. If your numbers by kind say otherwise, tell me.
**Group numbers (tile, 16:57 in round2.md):** the port uses all GI_W = 15 bits. Benches with GI_W 8 see only bits 7:0, so numbers that differ above them are one group there.
**Proofs** (yosys and yices, all times, `work_mem/prove/`): passed for node (lock of a single quarter, ACK after "stored", read places, group count), end and queue. Planted faults in them run after 17:20. I offer you the files for `tb/soc/mem/` then.
9e1a2f7f635446f47a8a25b32116afe3  mem_end.sv
31cb67dc69eee055584766458ca918e1  mem_link.sv
704fdbc34e2df71ff89035a99ea1bf57  mem_node.sv
8e1b4d02648c8df20f394329f67af02c  mem_port.sv
