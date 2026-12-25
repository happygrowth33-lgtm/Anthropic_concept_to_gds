from pathlib import Path
n = Path("$S/work_soc_arch/new")
def sub(f, a, b, k=1):
    p = n / f; s = p.read_text(); assert s.count(a) == k, (f, a[:90], s.count(a)); p.write_text(s.replace(a, b))
# ---- p1
sub("p1.md", '''"8K | 114K | 294K" = tokens of context.''', '''"8K | 114K | 294K" = tokens of context; two numbers: 8K | 114K.''')
sub("p1.md", '''None of these speeds is measured on RTL.
Bit positions: never type them.''', '''None of these speeds is measured on RTL. Bit positions: never type them.''')
sub("p1.md", "at most 2.05 TB/s per half; a port at most 0.70 busy |", "a port sends at most 179 GB/s on average, its line is 0.70 busy |")
sub("p1.md", "| at most 19 GB/s per port, rows 5 and 7 0.36; row 6 0.58 (busiest line of all), 0.27 per vector tile |", "| at most 21 GB/s per port; busiest line of rows 5 and 7 0.36, of row 6 0.58 (busiest of all); 0.27 per vector tile |")
sub("p1.md", "0.22 of a line with one field in a packet, 0.10 with four; at most 0.15; small |", "0.22 of a line with one field in a packet, 0.15 with the 2.4 fields that groups of eight give (`fields.py`); at most 0.17; small |")
sub("p1.md", "| 236 GB/s of memory words, 188 GB/s of small packets | bridge, two UCIe modules |", "| at most 143 of the 236 GB/s of memory words; 188 GB/s of small packets are there | bridge, two UCIe modules |")
sub("p1.md", '''needs 2.72 mm2, not 1.28 (outlines of runs in the queue, no finished layout yet, `npu_die.py`).''', '''needs 2.72 mm2, not 1.28 (outlines of runs in the queue, no finished layout yet, `npu_die.py`). 96 would take 262 mm2; between PHYs, channels and FP4 blocks there are 175.''')
sub("p1.md", '''p[3] = far. All tiles of a half read any of its 16 ports.
''', '''p[3] = far. All tiles of a half read any of its 16 ports: 16 x 200 GB/s = 3.2 TB/s (C from M).
  **Nobody reads the memory of the other die** (only HRD, 64 bytes): who makes data writes them where they are needed, if need be into both dies.
''')
sub("p1.md", '''- Bandwidth of a half: 16 ports x 200 GB/s = 3.2 TB/s from HBM (C from M). **Nobody reads the memory of the other die** (only HRD, 64 bytes): who makes data writes them where they are needed, if need be into both dies.
''', '')
sub("p1.md", "28 GB/s; needed at most 19 (C); 4 words may be under way;", "28 GB/s; needed at most 23 with the sums (C); 4 words may be under way;")
sub("p1.md", '''7,680 numbers.
The request names''', '''7,680 numbers. The request names''')
sub("p1.md", '''drops the word.
gidx (15 bits)''', '''drops the word. gidx (15 bits)''')
# ---- requirements
sub("req.md", "M4 at least 0.93 up to 114K and 0.90 at 294K, V4.1-Flash at least 0.70 at 114K, in the chain model fed with rates from the RTL benches", "M4 at least 0.92 up to 114K and 0.89 at 294K, V4.1-Flash at least 0.73 at 8K and 0.69 at 114K, in the chain model fed with rates from the RTL benches (section 19 less 2 %)")
sub("req.md", '''| R9 | memory plane | 64 bytes per cycle into all 32 tiles of a half at once, tiles at least 95 % busy, without ring traffic; beside a ring link at full rate a port still gives at least 40 GB/s with `k_share` 0, tiles 95 % busy with 8 streams per port and 32 blocks ahead | C, `notes_soc_noc.md`, `$S/work_soc_critic/c6_port.py` |
| R10 | time for a block | 99 % of the 4 KiB blocks back within 600 cycles (attention) and 400 (matrices) without ring traffic, within 800 beside a ring link at full rate | M `attn_performance.json`: longer times cost tile time; C, `c6_port.py` |
''', '''| R9, R10 | memory plane; time for a block | without ring traffic: 64 bytes per cycle into all 32 tiles of a half at once, tiles at least 95 % busy, 99 % of the 4 KiB blocks back within 600 cycles (attention) and 400 (matrices). Beside a ring link at full rate with `k_share` 0: a port still gives at least 40 GB/s, 99 % of the blocks within 800 cycles, tiles 95 % busy with 8 streams per port and 32 blocks ahead | C, `notes_soc_noc.md`, `$S/work_soc_critic/c6_port.py`; M `attn_performance.json`: longer times cost tile time |
''')
sub("req.md", "| C, need @@WR@@ |", "| C, need 21.4 and 1.6 of sums |")
# ---- p2
sub("p2.md", '''gaps are filled with zero weights.
Inputs above''', '''gaps are filled with zero weights. Inputs above''')
sub("p2.md", '''The newest block is read first: then large scores come early.
`merge` = 1:''', '''The newest block is read first: then large scores come early. `merge` = 1:''')
sub("p2.md", '''**Step table.** The firmware sends entries of 128 bytes one after another: 16 words of a record, w16 queue 0+3, last 8+1 (end of the step), w17 xm 0+10, ym 10+17, w18 to w21 four patches {word 0+4, bit 4+5, mul 16+16}: the 16-bit field at this bit of this word grows by (step number x mul) mod 2^16.
This is how''', '''**Step table.** The firmware sends entries of 128 bytes one after another: a record, then w16 to w21 as above. last: end of the step. Four patches: the 16-bit field at bit p_bit of word p_word grows by (step number x p_mul) mod 2^16. This is how''')
sub("p2.md", '''`unit` of a vector record: cluster 0 to 2.
- gx codes''', '''`unit` of a vector record: cluster 0 to 2. gx codes''')
# ---- p3
sub("p3.md", "all fields of a group for the same row of ports leave in one packet, two to four on average.", "all fields of a group for the same row of ports leave in one packet, 2.4 on average (C, `fields.py`).")
sub("p3.md", '''0.4 to 0.7 % with M4 (C, `play.py`);
(3) after''', '''0.4 to 0.7 % with M4 (C, `play.py`); (3) after''')
# ---- p4
sub("p4.md", '''(finding 1, wrong weights: repaired in `$E` and in `$S/stagefix/repo`, test `writes_held_back` passes (M)), a slot number is reused too early (2: `$E` has a tag against it), `cfg_ring` does not limit the addresses (4, open: put residents behind 2^HA_W); in `hbf_rd_lane` a dead flash costs 134 ms per page (3: repaired in `$S/stagefix/repo`).''',
    '''(finding 1, wrong weights: repaired in `$E` and in `$S/stagefix/repo`), a slot number is reused too early (2: `$E` has a tag against it), `cfg_ring` does not limit the addresses (4, open: put residents behind 2^HA_W); in `hbf_rd_lane` a dead flash costs 134 ms per page (3: repaired in `$S/stagefix/repo`). The tests of both repairs pass and catch the planted bugs (M, `$S/stagefix/t_*.log`).''')
sub("p4.md", "| R9, R10, R23; 64 bytes per cycle to a group of 16 |", "| R9, R10, R11, R23; 64 bytes per cycle to a group of 16 |")
sub("p4.md", "the forms of all 38 files (`forms.py`), exact integers; tasks beside 32 block places as in step 4 |", "the forms of all 38 files (`forms.py`), exact integers; at least 95 % busy with the port delays that step 4 measured beside the ring |")
sub("p4.md", "attention over listed blocks, W_O,", "attention over listed blocks (lists from the reference, the scan comes in step 15), W_O,")
sub("p4.md", '''(V4.1-Flash, 16 experts) (M);
(4) with''', '''(V4.1-Flash, 16 experts) (M); (4) with''')
sub("p4.md", '''2. Outline of the attention tile: 2.72 mm2 comes from runs in the queue, no group of rows has a finished layout. Every 10 % more take a column or a row; 64 tiles are 137 of the 171 mm2 between the channels. Fewer tiles cost more than anything else here (first limit of 15 models at 114K).''',
    '''2. Outline of the attention tile: 2.72 mm2 comes from runs in the queue, no group of rows has a finished layout, and 64 tiles fill their place. 10 % more height would take 1 of the 5.1 mm through which the ring links pass (59 to 74 % of the tracks, C). The narrower near channel (section 16) is asked for, not agreed. Attention tiles are the first limit of 15 models at 114K.''')
sub("p4.md", "**Measured:** rates of `hbm_ctrl` at `k_share` 0 and 20 %, of engine, attention tile and flash reader, the FP4 tile's layout, speed of a 512-bit router, latches of Spatz, start of Ibex.", "**Measured:** rates of `hbm_ctrl` at `k_share` 0 and 20 %, of engine, attention tile and flash reader; layout of the FP4 tile; speed of a 512-bit router; that the open tools read Ibex, Croc and Spatz.")
sub("p4.md", '''5. A router of 2,048 bits is extrapolated from 512 bits (M). Areas of general attention, scan, lists and adapters are counted by hand, not synthesised.
6. HBM is''', '''5. A router of 2,048 bits is extrapolated from 512 bits (M). Areas of general attention, scan, lists and adapters are counted by hand, not synthesised. HBM is''')
for a, b in (("7. The weight ring had", "6. The weight ring had"), ("8. Quality: FP8", "7. Quality: FP8"), ("9. HBM and FP8 tiles", "8. HBM and FP8 tiles")): sub("p4.md", a, b)
sub("models.md", '''"-": the model has no such context.
The eight models''', '''"-": the model has no such context. The eight models''')
sub("obj.md", "So the busiest line has 0.22 with one field per packet, not 0.63. Still, `tile_ctl` must collect at least two fields, and requests and ACKs are in the loads (section 3, R13).", "So the busiest line has 0.22 with one field per packet, not 0.63. Still, `tile_ctl` asks in groups of eight (2.4 fields per packet, 0.15 of a line), and requests and ACKs are in the loads (section 3, R13).")
sub("obj.md", "at most @@SUMSX@@ (`sums.py`)", "at most 25.7 (Ergo) (`sums.py`)")
sub("obj.md", "With that 16 MiB of scratch RAM bring only @@SCRATCHX@@, so the scratch RAM is gone (-5.8 mm2).", "With that, 16 MiB of scratch RAM bring only @@SCRATCHX@@ for 5.8 mm2, so the scratch RAM is gone.")
