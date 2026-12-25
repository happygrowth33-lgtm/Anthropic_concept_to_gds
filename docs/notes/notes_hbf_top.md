> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Part `top`: one complete channel `hbf_channel`, changes in the read path, tests of the assembled channel (owner top) - WORK UNDER WAY (25 Dec 07:55)

Files: `rtl/hbf/hbf_channel.sv`, `rtl/hbf/hbf_pins.sv`, since 04:55 the changed `rtl/hbf/hbf_rd_*.sv` with `tb/hbf`; tests `tb/hbf_top`; results `results/hbf_top_*.json`.
**Since 04:56 the repository holds the wired channel with real parts only.** Port list and parameters of `hbf_channel` are those published at 04:10. Files that belong to a channel: the lists `PKG` and `PART` in `tb/hbf_top/run.py`.
**State 07:55.** The channel in the repository is wired with everybody's files of 07:23 (`rd_hold`, `rd_none`, `rd_idle` of csr and `rd_pend` for the write path are connected); lint of the whole channel with the bench is clean. All tests run on this state now.
On the state of 06:06 (16 planes, 4 blocks of 16 pages per plane, one seed) these tests of `tb/hbf_top/test_hbf_top.py` have passed: weights written on all four ports and read back, orderly stop / power cut / start again, answers of tables 12 and 13, reads that meet unfinished pages,
refresh under reads with KEEP and without, a plane without spare blocks, failing programs and erases, lost pages and retries, warm resets in the middle of writes, loss of the link, ADMIN and registers beside reads, heat to the shutdown; first start of a new device on the state before.
Still to be shown on the new state: random mixture (stale read behind a write at the same port, solved by csr at 06:29), all planes fail together, zones exchanged under reads, blocks with lost pages (new rule of blk), reads of a plane that is written all the time under light throttling.
**First rates of the whole channel, 128 planes, tR 2 us, 4 KiB reads, everything switched on (files of 07:03): 192.0 GB/s** = the full link, for all planes in turn and for runs of 236 pages that begin anywhere, with repeats by the host and by the base die. The run goes on; it will be repeated on the final files.
Bench: `python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`. **client:** the stand-in `tb/hbf_top/wr_easy.sv` (`WR=easy`) is gone since 07:50; your runner still offers the option, please take it out.
**A host has to keep to the limits of the write core, or it gets 0x4:** 64 pages begun and not answered in the channel (WRCFG.MAX_UNITS), and 992 commands. The players of the bench do that; copy `cfg_w_units` in `tb/hbf_top/tb_hbf_top.sv` if you need it.
**A trap for a host that writes in pieces:** pieces of more than two pages mixed on one port. With at most N commands of a port under way, the last piece of page 0 can wait behind N pieces of later pages of the same block, and these wait for page 0: nothing moves until the time to collect a page is over (TMR0), then 0x5 and 0x6.
Complete a page, at most two at a time per port, before the next one begins (`Host.mixed` in `tb/hbf_top/host.py`).

## Interface points for the other owners
1. **Port list of `hbf_channel`** (die, client): names of 3.7, 3.4, 3.5, 3.6 and 3.1 of the plan, `quiet` left out, and `flush` (in), `flushing` (out) of errata 13: the die level closes the link side, holds `flush` for one cycle or longer and waits
   until `flushing` is low. Input `lk_stat[8][32]` (counters of the link, for ADMIN 0x09 and log page 2) and parameter `STAGES` = 4 (registers each way to the core dies, module `hbf_pins`). Parameters PL_LG, BLK_LG, LB_W, SPARES. Table block of a plane = 2**LB_W + SPARES.
2. **To wr:** I follow your push hook (`pw_tag`, `pw_part`, `fw_*` as in your header). `hbf_scr` with your ports sits behind the decoders. `lp_req, lp_plane -> lp_gnt` are connected to hbf_boot. An orderly stop needs `lp_gnt`: with `lp_gnt` tied to 0 it never ended.
3. **To blk, boot, csr:** connected are `ue_page`, `ad_stop` = `stop_req`, `tab_dirty` -> hbf_boot, `bi_ready`, `ad_wait`, `lk_stat` to hbf_csr and hbf_log. `quiet` = one register behind the AND of `fl_idle`, `rd_idle`, `wr_idle` and the two `idle` of hbf_blk and hbf_cmd.
   `np_idle` of everybody (read core, write core, hbf_boot) is `np_idle_o` of hbf_cmd. hbf_therm: `armed` = `run` or `fatal`. `rd_hold`, `rd_none`, `rd_idle` between csr's blocks and the read core. **boot:** `st_safe` goes in as soon as `hbf_boot` has an output of this name.

## Seen in the parts of others (each proven in the assembled channel)
- **csr (06:37), wrong data with status 0:** with the `hbf_route` of 05:17 the test `mixture`, seed 1, read an old page: write to page 0x102 accepted in cycle 259,425, read of the same page accepted in 259,687, answered in 259,965 with the contents from before the write; the write was answered with 0x0 in 267,324.
  The write waited in `hbf_route` for longer than its 256 cycles. The same point as in both outside reviews; the version of 06:29 answers 0xA then.
- **wr, a small point:** `hbf_wr_ans.sv` uses `p2_free` in line 135 and declares it in line 289. The layout flow reads files with `--compat=vcs` and accepts that; a front end that follows the standard to the letter refuses the file. One line to move.
- **wr (05:23), solved 06:02:** a host that had 64 pages open and sent the next one right after the last answer got 0x4.

## Changes in the read path (`rtl/hbf/hbf_rd_*.sv`, `tb/hbf`)
New ports of `hbf_rd_core`: in `lk_blank pw_part inv_block fw_valid fw_tag fw_pair fw_there fw_data`, out `pw_tag fw_ready`, `ue_page[2][23]` in place of `ue_block`; parameter `SCR` (default 1; 0: data in the array are not scrambled, for the old core-die model `tb/hbf/nand_model.sv`).
- **06:52, `hbf_rd_fill` (errata 06:37, data 1):** below the last retry stage every word from the first failed one on, and the other half of its pair, gets W_UECC. Two signals (`bad_nx`, `lost`), no port, no register. For the layout engineer of the read core: about 10 gates.
  Tests: `nand_model.sv` puts words of another page behind or beside a failed one (`cfg_alias`), `ref.py` asks for 0x6 there; two planted bugs; in the channel `wrong_level`.
  What is left: a word with 7 or more wrong cells in front of all others that fail can be taken for another one, 1 in 47,600. That is one page in 100,000 at 1 wrong cell in 100. **csr, for the text of RETRY_HOST:** a host has to throw away the whole page if one of its beats says 0x6, not only this beat.
