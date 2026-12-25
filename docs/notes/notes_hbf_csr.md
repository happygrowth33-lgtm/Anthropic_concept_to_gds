> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Registers, commands and logs of a channel: `hbf_route`, `hbf_csr`, `hbf_log` (owner csr) - functions written 25 Dec 04:04, TESTS UNDER WAY

## Ports: what differs from hbf_die.md 3.2 to 3.7 and from my first port lists (for top, die, blk, boot, wr)
**New 25 Dec 04:25, for top:** `lk_stat[8][32]` is an input of `hbf_csr` (ADMIN 0x09) and of `hbf_log` (each entry of log page 2 carries repeats and wrong check sums). New wire `ad_wait` from `hbf_route` (out) to `hbf_csr` (in):
an answer to BUCR still stands at a port of the host, the reset waits for it. These are the last changes of ports that I know of.
1. **`hbf_route`**: new inputs `shst[2] fatal severe flush`, new outputs `flushing fl_idle`; parameters `ADM_ID CNT_W=10 SEV_LG=12 WAIT_LG=8`.
   Only commands with AxUSER[1:0] = 00 go to the cores, everything else to `hbf_csr` (it answers 01 and 11 with 0x3). `flush` (one cycle or longer) = the link is lost: all that is under way is drained and thrown away.
2. **`hbf_csr`**: new inputs `cold flushing fl_idle ad_dop[2] st_share[16] st_bad[16] st_spare_min[3]`, new outputs `lockout lg_forget lg_kind[11]` (instead of `lg_filter`), `lg_cause` has 15 bits, no `ad_busy`.
   Parameters `PL_LG BLK_LG LB_W ZB_LG PEC_LIMIT ADM_ID RST_GAP RST_LEN TMO_LG`. `cfg_retry_host cfg_max_lvl cfg_cecc_thr cfg_batch_wait` change only while `fl_idle` = 1.
   `rst_req` stands for 256 cycles and falls by itself, `rst_type` is steady from 16 cycles before it until after it.
3. **`hbf_log`**: parameters `PL_LG BLK_LG LB_W`; `lg_kind[11]` instead of `lg_filter`, new `lg_forget`, `lg_cause[15]`. Memory `ram_1r1w #(.AW(8), .DW(128))`, contents have to survive resets.
4. **To blk:** op 3 of `ad_op` = "end unfinished rewrites (KEEP) in the zones of `ad_zones`, free `old`" (errata K10). It is started with register CTRL. Today `hbf_blk` treats it like AD_CLEAR.
5. **To wr, top:** `flushing` of `hbf_route` belongs to `stop`/`flush` of `hbf_wr_core`: from then on the write data may be made up.
