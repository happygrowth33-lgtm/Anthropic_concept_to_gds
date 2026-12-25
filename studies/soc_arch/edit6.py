from pathlib import Path
n = Path("$S/work_soc_arch/new")
def sub(f, a, b, k=1):
    p = n / f; s = p.read_text(); assert s.count(a) == k, (f, a[:100], s.count(a)); p.write_text(s.replace(a, b))
# 6.5
p = n / "p1.md"; s = p.read_text().rstrip("\n")
s += """
### 6.5 Units that stay in flash: the pool (step 18)
- M4 is served with the keys and values of 66 of its 68 layers in flash. HBM holds the index, layers 0 and 1, and a pool of hot units, 16,384 tokens per layer and request (P, arXiv 2612.09588). All speeds of M4 above 97,000 tokens count on it: without a pool 109 requests fit at 114K and 42 at 294K instead of 128, 3,444 and 1,373 tokens/s instead of 4,018 and 3,917 (C, `pool.py`). M4 alone of the 38 files uses it; a file may switch it on. At 294K the keys take 636 GB, the four stacks are then 98 % full (C).
- One unit (16 entries of 256 bytes) = one page of 4 KiB = one block of the pool, in the port of its flash channel (unit + layer) mod 16. Each request has in HBM: per layer a **map**, 8 bytes per unit = an item of `eng_copy` with two more bits (there 28+1, in flash 29+1); per block of the pool its **owner** (unit 0+17, layer 17+10, last use 32+16 = step x layers + layer); 16 pointers. In sum 0.48 GB per request at 114K, 0.80 at 294K.
- Program `kv_plan`, one per request and layer, on the vector tile of its first token, after the scan: (a) marks the units chosen by all its tokens once; (b) a unit that is there gets the new last use; for a missing one the pointer of its channel moves on to the next block that is in flash and was last used three layers ago or earlier: the old owner loses it, the new one gets it, its item goes into a list for `eng_copy`; (c) writes the lists of the tokens again, block 32+25 in place of the score. Unit 0 and the newest units always stay. `eng_copy` (list = 1) fetches the pages; `tile_att` with pool = 1 (entry e at place e mod 2^unit of the block named in its item) waits for the counter to which both add. A block is always found, also if three layers choose from one channel only, a repeated step gives the same lists, 3 % more reads than with an exact LRU (C, `pool_rule.py`, invented choices).
- Reads go through `hbf_rd_lane` (new port `one_valid`, `one_ready`, `one_page`): its scheduler takes such a page as soon as its bank has a free place, so the limit of two open pages per bank stays in one hand. A full new unit goes to flash (`eng_copy`, write = 1) into flash blocks that belong to this request alone and are erased when it ends: nothing is ever moved. If a page cannot be read, the request is computed again (once in 9 days at 1e-16, C).
- Load: 205.9 MB per step at 128 requests (P) = 12 pages per channel and layer, 0.01 % of the stream; new units 17 MB/s per stack (C). Time: program 60 us per layer on the busiest cluster (by hand), copies 20 to 40 us (A). M4: 0.937 | 0.937 | 0.908 if the layer waits for both. M4 chooses two layers ahead (P), so scan, program and copies run beside the experts of the layers before: 0.940 | 0.938 | 0.934 (C).
"""
p.write_text(s)
# lines saved
sub("p1.md", "- The expert weights keep their own way. Nothing of the network lies between flash and FP4 tiles: 192 GB/s per channel as today.\n", "")
sub("p1.md", "A new kind of tile needs that socket and the same outline, nothing else.", "A new kind of tile needs that socket and the same outline, nothing else. Only the expert weights keep their own way: nothing of the network lies between flash and FP4 tiles, 192 GB/s per channel as today.")
s = (n / "p1.md").read_text(); a = "Own ports of routers (to the node) have no ready signal. A node that cannot take a word is an error: assertion.\n"
assert s.count(a) == 1; s = s.replace(a, ""); b = "Two words of one plane from the same sender to the same target keep their order. Nothing else is promised."; assert s.count(b) == 1
s = s.replace(b, b + " Own ports of routers (to the node) have no ready signal: a node that cannot take a word is an error (assertion)."); (n / "p1.md").write_text(s)
sub("p2.md", "\n\n**Matrix** (outputs O", "\n- **Matrix** (outputs O")
sub("p2.md", "\n\nRecords have 64 bytes = 16 words", "\n- Records have 64 bytes = 16 words")
sub("p2.md", "\n- eng_const: the constants of `expert_engine`", " eng_const: the constants of `expert_engine`")
sub("p2.md", "\n\n**Step table.** The firmware", "\n- **Step table.** The firmware")
sub("p2.md", "\nEvent (queue 0 of the controller, 64 bytes):", "\n- Event (queue 0 of the controller, 64 bytes):")
