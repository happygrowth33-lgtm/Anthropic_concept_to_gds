from pathlib import Path
n = Path("$S/work_soc_arch/new")
def sub(f, a, b, k=1):
    p = n / f; s = p.read_text(); assert s.count(a) == k, (f, a[:100], s.count(a)); p.write_text(s.replace(a, b))
# ---- long links
sub("p1.md", "| 193 GB/s up, 192 down per channel; 256 GB/s down, 28 up per port | fixed: 32 ring links per die, channel c of a stack to port c of the same half; 16 near links of 20 mm |",
    "| 193 GB/s up, 192 down per channel; 200 GB/s down, 23 up per port on average | fixed: 32 ring links per die, channel c of a stack to port 15 - c of the same half (6.2); 16 near links of 22 to 24 mm (C, `wires.py`) |")
sub("p1.md", "FIFO of 16 words with Gray pointers through 3 registers at the end.", "FIFO of 16 words with Gray pointers through 3 registers at the end; more places where the way is long (6.2), because a credit has to come back.")
sub("p1.md", "Near: 20 mm apart.", "Near: 22 to 24 mm apart, up to 30 registers.")
sub("p1.md", '''| to the end, writes | 256 + 8, a 256-byte word in 9 beats, first beat = address 25 | 28 GB/s; needed at most 23 with the sums (C); 4 words may be under way; answer "stored" as soon as `hw` took the word |''',
    '''| to the end, writes | 512 + 8: a 256-byte word in 4 beats, each with 7 bits of the address and valid | 64 GB/s. At most 23 are needed on average, but results come in bursts: 28 GB/s would cost @@W28@@, no limit would bring @@W256@@ (C, `runs_final.py`). 32 words may be under way, each has a place at the end; answer "stored" as soon as `hw` took the word |''')
sub("p1.md", "| to the node, words | 2,048 + tag 5 + last 1 + valid | `kd` as it is; cannot be stopped, so the node reserves a block of its read buffer (32 x 4 KiB) before it asks |",
    "| to the node, words | 1,792 + 8 (tag 5, last, valid, first beat of eight) | 7 words in 8 beats = 224 GB/s, the same packer as in `ring_link` (HBM: at most 200, M). `kd` cannot be stopped: the end has room for 64 words of a burst, and the node reserves a block of its read buffer (32 x 4 KiB) before it asks |")
sub("p1.md", "The end gives a read to `hbm_ctrl` only after these writes were taken. A register every 0.8 mm; 8.3 mm (near) and 16 mm (far).",
    "The end gives a read to `hbm_ctrl` only after these writes were taken. A register every 0.8 mm. Channel c, counted from the side of the HBM, belongs to port 15 - c: so no ring link is longer than 16.8 mm = 21 registers (25.7 mm with port c; C, `wires.py`). Places at the HBM end: 64 beats coming in, because a credit needs 56 cycles (16 places would carry 64 GB/s), and 64 words of `hd`, which cannot be stopped (C, `under_way.py`).")
sub("p1.md", "a place comes back after 160 cycles (own die) or 332 (other die). 2 words per port give 2.3 GB/s per stack, 4: 5.4, 8: 13 to 14, 16: 31 (C, `sums.py`; needed: section 3).",
    "a place comes back after 162 cycles (own die) or 334 (other die). 2 words per port give 2.3 GB/s per stack, 4: 5.3, 8: 13 to 14, 16: 31 (C, `sums.py`; needed: section 3).")
sub("p1.md", "at 114K 255 for 21 models, 128 for 11, 0 for 5.", "at 114K @@KS@@.")
sub("p1.md", '''- `mem_node` per cycle: take one HWR or finished HWQ word; take one REQ field; send one word from the read buffer.
- Step 4 reads''', '''- `mem_node` per cycle: take one HWR or finished HWQ word; take one REQ field; send one word from the read buffer. Step 4 reads''')
# ---- header: one line less
sub("p1.md", '''Section 20 sums up what is decided, measured and assumed.
"8K | 114K | 294K"''', '''Section 20 sums up what is decided, measured and assumed. "8K | 114K | 294K"''')
# ---- requirements
sub("req.md", "193.3 GB/s up and 192 down on every ring link at once; with `hbm_ctrl`:", "193.3 GB/s up and 192 down on every ring link at once, 21 registers each way; with `hbm_ctrl`:")
sub("req.md", "writes of the network at least 28 GB/s while 200 GB/s are read (HBM as a simple memory) | C, need 21.4 and 1.6 of sums |", "writes of the network at least 60 GB/s while 200 GB/s are read (HBM as a simple memory), 30 registers each way | C: @@WR@@ and 1.6 of sums on average, but in bursts (6.2) |")
sub("req.md", "C (55.5; 59, 55, 43 and 39 %)", "C (56.1; 59, 55, 43 and 39 %)")
# ---- tile_out
sub("p3.md", "so one place per port is enough from 5 beats on in the own die (C: 160 cycles for a place to come back, 16 ports).", "so one place per port is enough from 6 beats on in the own die (C: 162 cycles for a place to come back, 32 ports).")
# ---- areas
sub("answer.md", "55.5 mm2 of cells and RAM = 6.5 % of the die, 85 mm2 at 65 % filled", "56.1 mm2 of cells and RAM = 6.5 % of the die, 86 mm2 at 65 % filled")
sub("p4.md", "`mem_node` 0.310 mm2; node 0.180 and end 0.184 mm2;", "`mem_node` 0.310 mm2; node 0.180 and end 0.203 mm2;")
sub("p4.md", "`hbm_ctrl`, ring end, near link end: 0.184 mm2", "`hbm_ctrl`, ring end, near link end: 0.203 mm2")
sub("p4.md", "near link 2,353;", "near link 2,363;")
sub("p4.md", "repeater 3,704 or 2,353 |", "repeater 3,704 or 2,363 |")
sub("p4.md", "78,088 wires of the ring and near links", "78,168 wires of the ring and near links")
sub("p4.md", "ends 4.4,", "ends 5.0,")
sub("p4.md", "55.5; at 65 % filled 85 mm2 of die.", "56.1; at 65 % filled 86 mm2 of die.")
sub("p4.md", "| 6.2; 0.18 to 0.31 and 0.18 mm2 |", "| 6.2; 0.18 to 0.31 and 0.20 mm2 |")
sub("p4.md", "28 GB/s of sums into both dies with ACKs after 160 to 375 cycles", "28 GB/s of sums into both dies with ACKs after 160 to 380 cycles")
sub("p4.md", "| 2 | `ss_link`, `gray_link`: new RTL |", "| 2 | `ss_link`, `gray_link`, packer for 7 words in 8 beats: new RTL |")
sub("p4.md", "up_valid, up_ready, up_d[263:0];", "up_valid, up_ready, up_d[518:0];")
sub("p4.md", "10 % more height would take 1 of the 5.1 mm through which the ring links pass (59 to 74 % of the tracks, C).", "10 % more along x would take 1.0 of the 5.1 mm through which the ring and near links pass (59 to 74 % of the tracks, C).")
# ---- two blank lines before lists, commands of the host as list
sub("p1.md", '''before it asks |

- In the end, port R''', '''before it asks |
- In the end, port R''')
sub("p4.md", '''2,363 |

- **Abutment**''', '''2,363 |
- **Abutment**''')
sub("p3.md", '''```
host_cmd: w0''', '''- `host_cmd` (64 bytes): w0''')
sub("p3.md", '''top_p 16+16 (BF16)
host_ans: w0''', '''top_p 16+16 (BF16). `host_ans` (64 bytes): w0''')
sub("p3.md", '''token numbers of 32 bits
```
''', '''token numbers of 32 bits.
''')
# ---- left out: one line less
sub("left.md", '''own units for the index: at most 0.6 %, first issue.
- 96 attention tiles per die would bring @@T96@@, but at the outlines of today they need 262 mm2 and there is room for 175 (section 4).''', '''own units for the index: at most 0.6 %, first issue. 96 attention tiles per die would bring @@T96@@, but at the outlines of today they need 262 mm2 and there is room for 175 (section 4).''')
# ---- found while repairing
s = (n / "obj.md").read_text().rstrip("\n")
(n / "obj.md").write_text(s + '''
18. **Found while repairing, checked by nobody else yet.** Credits did not cover the long ways: the ring link would have carried 64 instead of 193 GB/s, writes on the near link 12 instead of 28. More places, writes over 512 bits, reads over 1,792 (6.2), channel c to port 15 - c. The model now also limits the writes into a port and the words into row 6 inside every record: V4.1-Flash @@V41S@@ instead of 0.75 | 0.70, mean -1.0 | -0.6 %.
''')
