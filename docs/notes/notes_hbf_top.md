> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Part `top`: one complete channel `hbf_channel`, changes in the read path, tests of the assembled channel (owner top) - WORK UNDER WAY (25 Dec 04:58)

Files: `rtl/hbf/hbf_channel.sv`, `rtl/hbf/hbf_pins.sv`, since 04:55 the changed `rtl/hbf/hbf_rd_*.sv` with `tb/hbf`; tests `tb/hbf_top`; results `results/hbf_top_*.json`.
**Since 04:55 the repository holds the wired channel and the read core that belongs to it.** Port list and parameters of `hbf_channel` are those published at 04:10. Files that belong to a channel: the lists `PKG` and `PART` in `tb/hbf_top/run.py`.
Missing: the real write core (`hbf_wr_core.sv` is still tied off: without it no write is accepted and AWREADY stays low). Until it is there `tb/hbf_top/wr_easy.sv` has the same module name and ports: one page per port, one program at a time.
Bench: `python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`, with `WR=easy` for the stand-in.

## Interface points for the other owners
1. **Port list of `hbf_channel`** (die, client): names of 3.7, 3.4, 3.5, 3.6 and 3.1 of the plan, `quiet` left out, and `flush` (in), `flushing` (out) of errata 13: the die level closes the link side, holds `flush` for one cycle or longer and waits
   until `flushing` is low. Input `lk_stat[8][32]` (counters of the link, for ADMIN 0x09 and log page 2) and parameter `STAGES` = 4 (registers each way to the core dies, module `hbf_pins`). Parameters PL_LG, BLK_LG, LB_W, SPARES. Table block of a plane = 2**LB_W + SPARES.
2. **To wr:** I follow your push hook (`pw_tag`, `pw_part`, `fw_*` as in your header). `hbf_scr` with your ports sits behind the decoders. `lp_req, lp_plane -> lp_gnt` are connected to hbf_boot. An orderly stop needs `lp_gnt`: with `lp_gnt` tied to 0 it never ended.
3. **To blk, boot, csr:** connected are `ue_page`, `ad_stop` = `stop_req`, `tab_dirty` -> hbf_boot, `bi_ready`, `ad_wait`, `lk_stat` to hbf_csr and hbf_log. `quiet` = one register behind the AND of `fl_idle`, `rd_idle`, `wr_idle` and the two `idle` of hbf_blk and hbf_cmd.
   `np_idle` of everybody (read core, write core, hbf_boot) is `np_idle_o` of hbf_cmd. hbf_therm: `armed` = `run` or `fatal`.

## Changes in the read path (`rtl/hbf/hbf_rd_*.sv`, `tb/hbf`)
New ports of `hbf_rd_core`: in `lk_blank pw_part inv_block fw_valid fw_tag fw_pair fw_there fw_data`, out `pw_tag fw_ready`, `ue_page[2][23]` in place of `ue_block`; parameter `SCR` (default 1; 0: data in the array are not scrambled, for the old core-die model `tb/hbf/nand_model.sv`).
