> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# HBF base die: everything that is still missing, who builds it, and the interfaces between the parts

S = $S. Repository M = this repository. Specification: `$S/spec/spec.txt` (OCP HBF v0.7.0, line
numbers "l." below refer to it). Common rules, tools and style: `docs/design/common.md` (read it first, it applies in full).
**Corrections to this page are collected in `docs/design/hbf_die_errata.md` by a reviewer who reads the specification at the same time as you build. Read
that file when you start and again before you finish; it wins over this page.**

The owner's order of 25 Dec: *implement the HBF part now, leave the UCIe PHY out*. HBF is a real design down to RTL; only the NAND cells are a model.
Target: one stack = 16 independent channels x 192 GB/s = 3.072 TB/s (speed grade 3), 512 GiB, and every function that chapter 4.4 gives to the base die.

## 1. Where the parts sit

```
 hbf_base_die                                         one stack                                        owner: die
  +- hbf_aon        always-on registers (5.9.1), power-up order, READY, CATTRIP, straps, reference clock domain
  +- hbf_rst        resets of every channel: pins, BUCR types 00 / 01 / 10
  +- 16 x           one UCIe module each, independent of each other
      +- ucie_adapter (exists)    RDI on one side: here the PHY would sit; the bench uses a behavioural one
      +- hbf_link_dev (exists)    AXI over UCIe, four AXI ports
      +- hbf_sbreg                registers reached through the UCIe sideband (5.8), interrupt message to the host
      +- hbf_channel                                                                                   owner: top
          +- hbf_route            splits flash / scratchpad / ADMIN by AxUSER[1:0], joins the answers   owner: csr
          +- hbf_rd_core (exists) read path, two page buffers per plane, error correction, retry
          +- hbf_wr_core          write path: collects 4 KiB, encodes, programs, one answer per command owner: wr
          +- hbf_csr              registers (5.9.2) and ADMIN commands (5.2.4)                          owner: csr
          +- hbf_log              events, error log, interrupt                                          owner: csr
          +- hbf_blk              block table with spare blocks, counters, wear levelling, zones        owner: blk
          +- hbf_cmd              command bus to the core dies: arbitration, host block -> physical     owner: blk
          +- hbf_boot             start of the core dies, factory marks, tables saved in the NAND       owner: boot
          +- hbf_therm            normal / light / severe / shutdown with hysteresis                    owner: boot
 core dies: tb/hbf_boot/nand_full.sv = tb/hbf/nand_model.sv plus reset, spare blocks, factory marks     owner: boot
```
Repository folder `rtl/hbf/` is shared: write only the files of your own row above. Tests: `tb/hbf_wr`, `tb/hbf_blk`, `tb/hbf_csr`, `tb/hbf_boot`,
`tb/hbf_die`; results `results/hbf_<owner>_*.json`; notes `docs/notes/notes_hbf_<owner>.md`; scratch `$S/work_hbf_<owner>/`, builds `$S/build/hbf_<owner>`.
`rtl/hbf/hbf_mgt_pkg.sv` holds the shared codes and table entries. It is fixed; if you need something changed there, say so in your report and in your
notes, and work with a copy in your test folder until it is agreed. **Publish your port lists first**: put `rtl/hbf/<module>.sv` with
complete ports, short comments and tied-off outputs into the repository as your first step, then fill it in; the others wire against it. Keep names and meaning as below. If a port has to be
different, change it, and write the change at the top of your notes file.

Parameters everywhere: `PL_LG` = 7 (planes of a channel, 4..8), `BLK_LG` = 10 (pages of a block; tests may use 3..10), `LB_W` = 6 (blocks of a plane that the
host sees, tests may use fewer: addresses above are outside the capacity), `SPARES` = 4 (assumption: 6 % more blocks than the host sees).
Host page `page[22:0] = {block of the plane, page of the block, plane}`; core-die row = `{physical block [PB_W], page of the block [BLK_LG]}`, one bit wider than in
part 1. Clock: one per channel, 1 GHz at speed grade 3 (UCIe lclk). Resets: active low, asynchronous; RAM contents survive every reset except loss of power.
NAND times for tests: tR 2 us, tPROG 75 us (sweep 50, 100, 200), erase 3 ms (1..3); shorter ones where only the function matters.

## 2. Decisions that hold for all parts
1. **Block table.** Every block that the host sees points to a physical block of the same plane (`map_t`, `phy_t`). A block that fails is replaced by a spare of its
   plane at the next write of page 0; without a spare the host's block is retired (status 0x8 once, 0x1 afterwards) and appears in the bitmap of ADMIN 0x0A.
2. **Wear levelling (BUCC.WLS).** 01b = by the base die: a write of page 0 takes the free block of the plane with the fewest erase cycles; the old one becomes
   free when it is no longer needed. 10b = by the host: the block stays where it is (unless it is bad) and zones are swapped with ADMIN 0x08. Both supported (BUCCAP.WLS = 11b).
3. **Refresh without a gap in reading** (vendor feature, bit KEEP of a vendor register, default off because table 12 expects 0x7 for pages that are not written yet):
   while a block is being rewritten, pages from `next` on are still read from the old physical block; when the last page is programmed the old one becomes free. The NPU
   reads weights all the time and must rewrite them within the retention time (24 h at 85 C, l. 4614), so this is what lets it do so. If a program fails, the host's
   block goes back to the old physical block, and the rewrite starts again at page 0.
4. **Order** (5.4, 5.4.3): a read after a write to the same 64 bytes gets the new data or 0xA, never the old data; decided in the write path (`pw_*`) and by taking the page
   (or the whole block) out of the read buffers at the right moment.
5. **Scrambling.** Data are XORed with a fixed pattern before the encoder and after the decoder. NAND needs evenly distributed cell states, and the
   all-ones word has a code word that looks like an erased one (open point 1 in `docs/notes/notes_ecc.md`). The pattern depends on {page of the block, plane, beat} only, so that it stays valid
   when a block moves. `hbf_scr.sv`: purely combinational, 512 bits from 23 bits, one XOR tree of at most about 8 inputs per bit, no two beats of a block with the same pattern. Owner wr
   writes the module and uses it on the write side; owner top puts it behind the decoders of the read path; owner boot gives `nand_full.sv` a parameter that scrambles its built-in contents with it (own model of the
   function, not the RTL module). Erased and lost beats stay all zeros at the host.
6. **After power-up all data count as lost** unless the tables were saved by an orderly stop (BUCC.EN 1 -> 0, status in BUCSTS.SHST). Wear counts and bad blocks survive in any case,
   from the last save. **A reset without loss of power keeps the data** (7.3): tables stay valid; only blocks with a program or erase under way at the reset are marked `failed`.
7. **EN = 0 or not ready:** flash commands are answered at once with "temporarily restricted" (read 0x2; for writes choose from table 13 and say why); ADMIN commands work as soon as the
   registers are ready.
8. Zones: 32 of 1 GiB = two blocks of every plane (32 bits in the bitmap of 5.2.4.3). Zone z holds blocks {z, 0} and {z, 1} of all planes.
9. ADMIN commands are executed one after the other per channel, in the order in which they arrive at a port; answers of long jobs (Secure Erase) as the specification says.
10. Nothing gets lost silently: each command gets exactly one answer (writes) or exactly its beats (reads), in every state of the machine, also across faults.

## 3. Interfaces inside a channel (packed arrays, all synchronous to `clk`)

### 3.1 Core dies (pins of the channel)
As `docs/design/hbf_read.md`, "Core-die side", with these changes: `nc_row[c]` is `[PB_W+BLK_LG-1:0]`; op 4 `OP_RESET` (plane ignored) stops all planes of core-die channel c, empties all latches;
`nr_ready[1:0]`, one per core-die channel: low after power-up and after OP_RESET for tRST (100 us after power-up, 10 us later: assumptions), then high. Factory marks: page 0 of a block that is bad from the factory
reads as all zeros in its first 128 bytes, before the first erase; everything else is erased at delivery.

### 3.2 hbf_cmd (blk): the only driver of `nc_*`, `nd_*`, `ni_*`
```
 rc_valid[2] rc_ready[2] rc_op[2][3] rc_plane[2][PL_LG] rc_row[2][23-PL_LG] rc_lvl[2][3]     from hbf_rd_core (its nc_*), rows as the host sees them
 rd_valid[2] rd_plane[2] rd_beat[2][5] rd_free[2]                                            from hbf_rd_core (its nd_*)
 wc_valid[2] wc_ready[2] wc_op[2][3] wc_plane[2] wc_row[2][PB_W+BLK_LG]                      from hbf_wr_core, physical rows
 wi_valid[2] wi_plane[2] wi_beat[2][5] wi_data[2][1152]                                      from hbf_wr_core (data for a program)
 own; bc_* (as wc_* plus bc_lvl), bd_* (as rd_*), bi_* (as wi_*)                             from hbf_boot; own = 1: only hbf_boot drives
 mp_valid[2] mp_block[2][LB_W+PL_LG] mp_page[2][BLK_LG]  ->  exactly 2 cycles later mr_phys[2][PB_W]      table look-up in hbf_blk
 ev_valid[2] ev_block[2] ev_phys[2]                                                          one more read of this block, to the counters
 np_idle in, np_idle_o out                                                                   see below
```
Reads before programs and erases, but a program command waits at most a set number of cycles (parameter). A command keeps still until it is taken. The read core needs to see `np_idle` low for at
least one cycle after each SENSE; the write core likewise after PROG and ERASE: `np_idle_o[p]` is low from the cycle after a command for plane p was accepted until the core dies show it. No loss of rate: one command per cycle and
core-die channel, at most 6 cycles more latency.

### 3.3 hbf_blk (blk): tables, allocation, counters
```
 lk_valid lk_block[23-BLK_LG] -> one cycle later lk_retired lk_over lk_blank                 flags for the read core; blocks above 2**LB_W: retired. lk_blank is new:
                                                                                             "answer 0x7 without a sense" (owner top adds it to the read path)
 ue_valid[2] ue_block[2] -> one cycle later ue_retire[2]                                     page lost at the last stage: is the block given up by this read (0x8)?
 mp_* mr_* ev_*                                                                              see 3.2
 wb_valid wb_ready wb_op[3] wb_block[LB_W+PL_LG] wb_page[BLK_LG]                             one question or report at a time
 wa_valid wa_status[4] wa_info[3] wa_phys[PB_W] wa_erase wa_next[NEXT_W]                     its answer, some cycles later (aim: at most 100)
 er_valid er_ready er_plane er_phys  ->  ed_valid ed_plane ed_fail                           erase this block (jobs of hbf_blk, done by the write core's plane machine)
 ad_valid ad_ready ad_op[2] ad_a[ZN_W] ad_b[ZN_W] ad_zones[32]  ->  ad_done ad_status[4]     jobs of ADMIN commands; ad_busy, ad_left[16] = progress of an erase
 bm_req bm_idx[8]  ->  bm_ack bm_data[512]                                                   bitmap of retired blocks, 64 bytes at a time, may take 600 cycles
 tb_valid tb_ready tb_we tb_sel tb_addr[LB_W+PL_LG+1] tb_wdata[40] -> tb_rvalid tb_rdata[40] tables for hbf_boot (sel 0 map_t, 1 phy_t; addr {block, plane}); only while `own`
 walk, walk_done                                                                             after a reset without loss of power: entries with `busy` become `failed`
 lv_valid lv_ready lv_event                                                                  events to hbf_log (event_t)
 st_pec_sum[32] st_pec_max[16] st_retired[16] st_bad[16] st_spare_min[3] st_avg[32]          for registers and logs (AVGPEC = average over all physical blocks in use or free)
 cfg_wls[2] cfg_keep cfg_rd_limit[RDC_W] cfg_lost_limit[2]                                   settings
```
`WB_ASK`: first part of a new 4 KiB unit arrived. Answer: `wa_next`, and `wa_status` 0, 0x1 (retired) or 0x6 with info 2 (block failed, page is not 0). The write core compares page with `wa_next` and with its own waiting units.
`WB_OPEN`: the unit is complete and it is its turn: answer = where to program; for page 0 a block is chosen and `wa_erase` = 1. `WB_DONE`: next = page + 1; for page 0 the table switches to the new block here (KEEP off: old block free; KEEP on: old block
stays readable). `WB_FAIL`, `WB_ERFAIL`: the physical block is bad from now on; `WB_ERFAIL` answers like `WB_OPEN` with another block, or with 0x8 and the reason in info if there is none.
Counters: reads per physical block (every sense), erase cycles, lost pages with a healthy read count: after `cfg_lost_limit` of them the physical block counts as bad at its next rewrite.
A write to a table entry and a look-up of the same entry in the same cycle must give either the old or the new entry, never a mixture.

### 3.4 hbf_wr_core (wr): flash writes
```
 aw_valid[4] aw_ready[4] aw_id[4][14] aw_addr[4][36] aw_len[4][8] aw_user[4][9]   w_valid[4] w_ready[4] w_data[4][512] w_last[4]   b_valid[4] b_ready[4] b_id[4] b_resp[4][3] b_user[4][9]
 wb_* wa_* er_* ed_*                      3.3
 wr_busy[NP] rd_pend[NP] rd_lat[NP]       ownership of planes, rules in the header of rtl/hbf/hbf_rd_core.sv
 pw_valid pw_page[23] -> one cycle later pw_hit       question of the read path: is a write to this page not finished?
 fw_*                                     data of collected parts for reads of a waiting page (5.4.3); define it together with the hook in the read path
 inv_valid inv_page[23] inv_block         take a page, or with inv_block every page of its block, out of the read buffers (inv_block is new in the read path)
 wc_* wi_*                                3.2;  np_idle (from hbf_cmd) np_data np_fail
 cfg_max_units[8] cfg_t_collect[32] cfg_max_prog[8] cfg_max_erase[8] cfg_severe       limits; time in cycles
 we_valid we_ready we_event               events;  st_units, st_pages, st_erases        counters
```
Up to 64 units of 4 KiB waiting (parameter); 64 single writes in any order, bursts of any length inside the page, or both; one beat of 64 bytes per cycle for the whole channel is enough (the planes program at most
128 x 4 KiB / 75 us = 7 GB/s). Every rule and code of 5.4 and table 13 (l. 2263-2550) and 11.5.2 (l. 5140-5258). AXI order of answers with the same ID. Planes work at the same time.
The write path owns `hbf_scr.sv` and two `bch_enc`.

### 3.5 hbf_route, hbf_csr, hbf_log (csr)
`hbf_route`: four host ports (ar, r, aw, w, b) -> flash read ports, flash write ports, ADMIN port of `hbf_csr`. AxUSER[1:0]: 00 flash, 01 scratchpad (not present: 0x3), 10 ADMIN, 11 -> 0x3; the
read and write cores already answer 0x3 for 01 and 11. R bursts of different sources are joined at the end of a burst. Write data follow their command. A blocked flash path must not block ADMIN commands of other ports, and
must not dead-lock with them on the same port. `run`, `en` low: decision 7.
`hbf_csr`: ADMIN opcodes 0x01-0x04, 0x07-0x0A, 0x20 (l. 1277-2060) and all registers of table 16 (l. 2760-3380) with reset values, access rights and side effects; vendor registers from byte offset 0x300 (KEEP,
read limit, retry settings, throttle settings, interrupt mask and status, counters). Outputs all `cfg_*` of the other parts. Ports besides:
```
 ao_valid ao_ack ao_we ao_addr[12] ao_wdata[32] ao_rdata[32]          always-on registers, live in hbf_aon (other clock): hold valid until ack
 sb_valid sb_ack sb_we sb_mmio sb_addr[20] sb_wdata[32] sb_rdata[32] sb_err       the same registers for the sideband (hbf_sbreg)
 rst_req rst_type[2]                                                 write of 0x484246 to BUCR, after its answer has gone out
 stop_req, shst[2], run, fatal                                        with hbf_boot (EN, SHST, RDY, BUCFS)
 irq                                                                 level, to the host
```
Timers TMR (l. 3200 ff.): value and unit are turned into cycles of `clk` (1, 2 or 4 ns per cycle, from the selected speed grade).
`hbf_log`: takes events (`event_t`) from read path (`pe_*` of hbf_rd_core: two ports without back-pressure), write path, hbf_blk, hbf_boot, hbf_therm, link; the newest 64 with a running number and a time stamp in a RAM, readable with ADMIN 0x04;
smart log and telemetry are assembled from counters. The host software must learn number and code of every lost page, that a block wants a refresh, and that something waits (irq). No event is dropped without a visible count.

### 3.6 hbf_boot, hbf_therm (boot)
`hbf_boot`: `cold` (tables are not valid), `own`, `run`, `stop_req`, `shst`, `fatal`, `tables_ok` (to the always-on domain, which keeps it), the `bc_* bd_* bi_*` buses, `nq_*`, `np_*`, `nr_ready`, `tb_*`, `walk`, `walk_done`, events. Own `bch_enc` and `bch_dec` for its few pages.
Order: OP_RESET -> ready -> `cold`: newest valid copy of the tables from the table blocks (block 2**LB_W + SPARES of planes 0 and 1, copies written in turn, with number, length and check sum) -> else first start of a new device: look at page 0 of every physical block for factory marks, build the tables ->
all entries `blank` unless the copy came from an orderly stop -> save -> `run`. Not `cold`: `walk`, then `run`. Save also after every N new bad or retired blocks (only when the planes 0 and 1 are free: define with `hbf_cmd` how, or save at stop only and say so). Loss of power at any moment must leave a valid older copy.
`hbf_therm`: temperature in steps of 0.5 C (8 bits, 0 = 0 C, hottest sensor of the stack), register TTTEMP (l. 3350 ff.), chapter 9.2 (l. 4636-4730): RTT / LTT / STT; light: the gap between senses is regulated so that the temperature stays at the threshold (integrating controller, step, period, smallest and largest gap from registers: the
stack should deliver as much as the cooling allows, not fall to a fixed low rate); severe: `thr_severe`, CATTRIP; shutdown threshold; sticky CES.

### 3.7 hbf_channel (top)
Ports: `clk`, `rst_n`, `cold`; four AXI ports as in `hbf_rd_core` and 3.4; `irq`; `ao_*`, `sb_*`, `rst_req`, `rst_type`; `tj[8]`, `cattrip`, `light`, `shutdown`; `run`, `fatal`, `shst`, `tables_ok`; `lk_event_valid`, `lk_event_code[4]` (from the link); core-die pins 3.1.
All RAMs of the channel sit in here, as `ram_1r1w` and `hbf_ram_bw`.

### 3.8 Die level (die)
`hbf_aon`: reference clock 200 MHz (100 to 200 MHz are allowed), reset RESETSB_n: registers of table 15 for every channel (l. 2660-2760), voltage list (7.5, l. 3590-3627), "voltages are ready" register, power-up order (7.4, l. 3539-3580), READY, CATTRIP, 2-bit temperature range, STRAP, CHIPID, `tables_ok` of every channel, hand-shake with the 16 clock domains.
`hbf_rst`: BUCR 00 = PHY + adapter, 01 = and AXI-over-UCIe layer, 10 = whole channel without the tables; RESETBD_n: all channels; reset is released synchronously in every clock domain; filter 100 ns (7.3).
`hbf_sbreg`: 32/64-bit register requests and completions of the UCIe sideband (5.8, table 14) on the adapter's sideband interface (RDI `cfg` words), target on this side and a small requester for the host side; the interrupt as a vendor message (opcode 10011b) or another way that you find better. The open AXI-over-UCIe core has no path for `irq`.
`hbf_base_die`: everything together, `NCH` channels (parameter; 16). The existing link is in `rtl/link`, the adapter in `$S/ucie_repo/rtl/ucie` (final soon; use the files from there, do not copy or change them; the PHY files `ucie_logphy*`, `ucie_sideband*`, `ucie_phy_pkg.sv` are not part of this work).
Until `hbf_channel` exists, use a stand-in with the same ports (read core + NAND model + a few registers).

## 4. What each owner proves
Rules for tests, planted bugs (at least 12 per owner) and synthesis: `common.md`. In addition:
- **wr**: every rule and code of 5.4 / table 13 with its information; all orders of 64 single writes; units of one plane, of all planes, 64 at once, 65th -> 0x4; fail of program and erase at every point of a unit's life; time-out; read of collected and of missing parts; same-ID order; no plane is taken from the read path for longer than
  the program itself plus 200 cycles; write rate = min(units, planes) x 4 KiB / tPROG within 3 %.
- **blk**: random mix of all requests against an independent Python model of the tables; every state transition of a block incl. retirement; swap of zones; erase of zones and of everything; counters exact; look-ups at one per cycle and core-die channel while transactions run; wear spread after 10^5 random rewrites with WLS = 01b against the theoretical one.
- **csr**: every register: reset value, writable bits, side effects, by mainband and sideband; every ADMIN command: good case and every error code; log overflow; irq; four ports at once with flash traffic beside; no command without answer for random commands of all types.
- **boot**: first start, normal start, start after an orderly stop with data kept, power cut at every step of a save (a loop over cut times), damaged table pages (retry, older copy), factory marks, warm reset during programs; time from reset to `run`, calculated and simulated. Thermal: heat-up and cool-down through all states with a first-order thermal model of the
  stack: what rate does the controller reach when the cooling allows 0.94 TB/s (`$S/brief` notes: published value for 85 C at 8 pJ/bit), and how much does the temperature swing?
- **die**: power-up order with every wait, reset types while the other channels work at full rate, READY, CATTRIP, register access by sideband before the main link is up, irq to the host side, 16 channels with skewed clocks; sustained rate of all 16 with the stand-in.
- **top** (with the finished parts): the tests listed in `docs/design/hbf_top.md`, plus refresh with KEEP at full read rate, plus power-up to first data.

## 5. Not part of this round (say so where it matters)
UCIe PHY; IEEE 1500 port, DA port, firmware download, BIST patterns, TSV lane repair (4.4, chapter 8); security features (chapter 12, optional); scratchpad (optional, 11.3).
