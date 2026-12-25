> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Write path of a channel: `hbf_wr_core` (+ `hbf_wr_*`) and `hbf_scr` (owner wr) - WORK IN PROGRESS, ports are published and meant to stay

## Interface: what differs from hbf_die.md 3.4 (port list and rules: header of rtl/hbf/hbf_wr_core.sv)
1. **New inputs** `stop` (EN = 0 or stop_req), `flush` (connect `flushing` of hbf_route), `ib_valid ib_block -> ib_ready` (hbf_blk); **new output** `wr_idle` (into `quiet`).
2. **Look-up of the read path**: `pw_valid pw_page pw_tag[PL_LG+1]` together with `lk_block`; one cycle later `pw_hit`, `pw_part`. `pw_tag` = the page buffer that waits, {kr_b, group}; it comes back with the data.
3. **Data of a waiting page** `fw_valid fw_ready fw_tag fw_pair[5] fw_there[2] fw_data[2][512]`: 32 pairs in order, only after `pw_hit` with `pw_part` = 1. Not scrambled. `fw_there` = 0: this beat gets 0xA.
   `pw_hit` with `pw_part` = 0: all beats get 0xA, nothing follows (as the read path does today). Nothing of such a page may be kept for later reads.
4. `inv_block` = 1: every page of the block of `inv_page`. `cfg_max_prog` <- `thr_max_prog` of hbf_therm, `cfg_severe` <- its `severe`. `np_data` is not needed. `np_idle` = `np_idle_o` of hbf_cmd, `np_fail` from the pins.
5. `st_units st_pages st_erases` have 32 bits and count from the reset on (as hbf_log wants them).
6. To hbf_blk: `er_ready` is always 1. The plane is given back at the end of the program; for page 0 only after DONE has been answered and `inv_block` is out. Until DONE is answered `pw_hit` keeps reads away from the page.

## Scrambler `hbf_scr` (final): `pg[10] plane[8] beat[6] -> pat[512]`, purely combinational, at most 8 inputs per bit
Place in the block, filled up with zeros from above. data in the NAND = encode(data of the host XOR pat); behind the decoder XOR the same pat, but leave erased and lost beats at zero. Formula in Python:
```
def scr(pg, plane, beat):                              # -> list of 512 bits, bit 0 first
    k = pg << 14 | plane << 6 | beat; out = []
    for j in range(512):
        h = (j + 1) * 0xB5F55337 & 0xFFFFFFFF; h ^= h >> 16
        m = (1 + h % 3) << 14
        for t in (2, 6, 10):
            if (h >> t) % 9 < 8: m ^= 1 << 16 + (h >> t) % 9
        m ^= 1 << 6 + (h >> 14) % 8
        for t in (17, 20):
            if (h >> t) % 7 < 6: m ^= 1 << (h >> t) % 7
        out.append((bin(h).count("1") + bin(k & m).count("1")) & 1)
    return out
```
Test values (bit 511 on the left): pg 0 plane 0 beat 0 -> d5353353 18170fbc ... a7c786f473; pg 72 plane 209 beat 22 -> baaf8899 dde2b43e ... e6c254b570f. All of them:
    key pg 0 plane 0 beat 0 -> d535335318170fbc993df0e808ca498da23bd28ebc3b9faed2287151619b8e92e9e7681a3da39d63f3008a09df64d0d45b2a493ebd04fdacac4a56a7c786f473
    key pg 0 plane 0 beat 1 -> d56f33e308172f35d82ff2cc0ccb51afd2ff130fbf3bd9b65e116131615a1f15caeb280a2d83b922bb829a0dd9e4ddd4092ac97fbca474ecbcca7eb7d7aed623
    key pg 1 plane 0 beat 0 -> 2384ec7457a8e243a2fbbf78350d7f73ddc52faaa7876caa27f7feb4906c654c0e38bb66a37c6ad966ff7366ebbba22abcd53c11c5fc095b1cb5a35c74b1cfe5
    key pg 72 plane 209 beat 22 -> baaf8899dde2b43e9febbf33ade4d4aa3b5fd7daf172af521307edec669a3ec03306bffec7d0393f02f843518a4db882e058af84ce2a4bd0d6b79e6c254b570f
