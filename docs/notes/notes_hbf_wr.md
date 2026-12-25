> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Write path of a channel: `hbf_wr_core` (+ `hbf_wr_*`) and `hbf_scr` (owner wr) - RTL finished, last runs under way (25 Dec 10:45)

RTL `rtl/hbf/`: `hbf_wr_pkg` (codes), `hbf_wr_core` (wrapper with all memories; port list and rules in its header) = `hbf_wr_in` (AW, W) + `hbf_wr_dir` (table of the pages that wait) + `hbf_wr_ans` (B) + `hbf_wr_pln` (planes)
+ `hbf_wr_ld` (scramble, encode, load, commands) + `hbf_wr_fw` (reads of pages that wait); `hbf_scr`. Tests: `tb/hbf_wr` (`run.py`, `mutate.py`, `synth.py`), results: `results/hbf_wr_*.json`.
Sources of a channel besides these: packages, `hbf_fifo`, `hbf_rr`, `ram_1r1w`, `hbf_ram_bw`, `bch_enc`.

**Last change of the RTL: 25 Dec 10:24, `hbf_wr_dir.sv` and `hbf_wr_ans.sv`, no port** (layout engineer `write`: please take both files again, and `hbf_wr_pln.sv` if yours is older than 08:33; everything else in rtl/hbf/hbf_wr_*.sv and hbf_scr.sv is unchanged since 07:20).
- 10:24 `hbf_wr_dir`: with the largest time limit (`cfg_t_collect` all ones) a page that never becomes complete was never given up; one line. `hbf_wr_ans`: `p2_free` is declared before its use (yosys-slang reads all files of this part to the letter of the standard now);
  `al_ready` no longer depends on `al_valid`: same behaviour in every cycle, but the longest path of the layout, out of `hbf_wr_dir` and back into it, loses its first half.
- 08:33 `hbf_wr_pln`: `n_take` counts a plane until its first command has really begun: with all planes at once a plane was away for its program + 185 cycles, now + 141 at most (limit 200), so there is room for registers on long ways: every cycle more on the way there or back costs one.

## Interface: what differs from hbf_die.md 3.4
1. **Since 07:20 input `rd_pend[NP]`** (it is in the list of 3.4, my first port list had left it out; connected in `hbf_channel` since 07:23). A plane that was given back is not taken again before a read that waits for it has had its turn (review "data" of 06:41, finding 7; at most 3 to 4 x 2**16 cycles).
   The input has the default 0; left open, such a read has 64 cycles for its turn. A slow level: any fixed number of registers up to about 30 does no harm.
2. **boot:** the loan of the wrong plane (your notes, point 1) is gone, both of your changes are in. Condition: `lp_req` stays low for 2 cycles or more between two requests.
3. **Inputs** `stop` (EN = 0 or stop_req), `flush` (`flushing` of hbf_route), `ib_valid ib_block -> ib_ready` (hbf_blk), `lp_req lp_plane -> lp_gnt` (hbf_boot); **output** `wr_idle` (into `quiet`).
4. **Look-up of the read path**: `pw_valid pw_page pw_tag[PL_LG+1]` together with `lk_block`; one cycle later `pw_hit`, `pw_part`. `pw_tag` = the page buffer that waits, {kr_b, group}; it comes back with the data.
5. **Data of a waiting page** `fw_valid fw_ready fw_tag fw_pair[5] fw_there[2] fw_data[2][512]`: 32 pairs in order, only after `pw_hit` with `pw_part` = 1. Not scrambled. `fw_there` = 0: this beat gets 0xA.
   `pw_hit` with `pw_part` = 0: all beats get 0xA, nothing follows. Nothing of such a page may be kept for later reads.
6. `inv_block` = 1: every page of the block of `inv_page`. `inv_page` goes out exactly 2 cycles after AWREADY, for every command, also for a refused one.
7. `cfg_max_prog` <- `thr_max_prog` of hbf_therm, `cfg_severe` <- its `severe`. 0 in `cfg_max_prog` or `cfg_max_erase` counts as 1. `cfg_t_collect`: steps of 1,024 cycles, 0 = no limit (errata R6).
8. `np_data` is not needed. `np_idle` = `np_idle_o` of hbf_cmd, `np_fail` from the pins. `st_units st_pages st_erases` have 32 bits and count from the reset on.
9. To hbf_blk: the plane is given back at the end of the program; for page 0 only after DONE has been answered and `inv_block` is out. `ib_ready` comes when the waiting pages of the block have their code and `inv_block` is out.
10. `WB_WAIT` (parameter of `hbf_wr_pln`, default 5): cycles from `wr_busy` to the first look at `rd_lat`. Layout: set it to the way there and back plus 1.

## Limits a host sees
- `cfg_max_units` pages (64 at most), one more gets 0x4. A page counts until its last answer is known, so the next page may follow in the cycle after that answer.
- 992 commands of a channel wait at a time, one more gets 0x4 (32 places are kept for refused ones). With 64-byte single writes that is 15 pages. No command ever blocks a port.
- Answers with the same ID stay in order; IDs of one port that differ only in bits 13:12 also wait for each other (parameter OID_W = 12; 14 costs 3 x 45 kbit more and 4 times the start time).
- AWREADY comes 2**(OID_W+2) = 16,384 cycles after a reset: the tables of the IDs are cleared.
- A page that fails gets 0x7, all pages of its block that wait behind it 0x6/2 at once, without being programmed; the host starts again with page 0.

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

## How it works, in short
- **Search:** `hbf_wr_dir` does one operation at a time: 4 cycles for the first command of a page, 6 for each further one (64 single writes of a page: 382 cycles, 10.7 GB/s). 64 comparators for "same block", "page kp" and "page behind k" end in 3 x 64 flip-flops; the next cycle puts them together. "The page before it" is the same search with kp = page - 1.
  A new page 0 "closes" the older pages of its block: they are finished first, commands do not meet them any more.
- **Answers:** `hbf_wr_ans` chains the commands of a page and the commands of a class {port, ID}. A finished page is walked along once; a command behind another one of its class keeps its code and follows as soon as that one is answered.
  A port that does not take its answers gets them into a list of its own and holds up nobody else.
- **A page fails:** 0x7 for its commands, all pages of the block behind it get 0x6/2 (or 0x6/1, 0x1) in the same step, whatever is missing of them; beats that still come are swallowed, answers wait for them.
- **Planes:** `wr_busy` up, 5 cycles, then rd_lat = 0 and np_idle = 1 are waited for, so a sensed page is always fetched first. At most 4 planes at a time are taken without working yet. A plane that the read path does not give for 4,096 to 8,192 cycles is given up for now, others go first.
- **Read of a waiting page:** `hbf_wr_fw` sends 32 pairs with one bit per beat, what the host sees is exact to 64 bytes. Two generations of a page: the younger one counts.
