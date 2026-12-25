from pathlib import Path
n = Path("$S/work_soc_arch/new")
def sub(f, a, b, k=1):
    p = n / f if not f.endswith(".py") else n.parent / f; s = p.read_text(); assert s.count(a) == k, (f, a[:100], s.count(a)); p.write_text(s.replace(a, b))
# record flag
sub("records.py", "shared:18:1 chunk:19:1\"", "shared:18:1 chunk:19:1 pool:20:1\"")
sub("p2.md", "shared 18+1, chunk 19+1; w1 q1 22+4", "shared 18+1, chunk 19+1, pool 20+1; w1 q1 22+4")
sub("p2.md", "(page 0+22, lane 22+2, channel 24+4, word 32+25): for tables in flash.", "(page 0+22, lane 22+2, channel 24+4, word 32+25), at most count; an item of all ones ends the list: for tables, keys and values in flash (6.5).")
# requirements
sub("req.md", "or chosen entries in units of 1 to 128; two sources in one softmax |", "or chosen entries in units of 1 to 128, also units that stay in flash (6.5: a missing one is in HBM before its attention starts); two sources in one softmax |")
sub("req.md", "a port still gives at least 40 GB/s, 99 % of the blocks within 800 cycles, tiles 95 % busy with 8 streams per port and 32 blocks ahead | C, `notes_soc_noc.md`, `$S/work_soc_critic/c6_port.py`; M `attn_performance.json`: longer times cost tile time |",
    "a port still gives at least 40 GB/s; with 8 lists of weights per half and 32 blocks ahead the tiles are at least 93 % busy, 99 % of the blocks are back within 1,800 cycles | C, `notes_soc_noc.md`, `port_wait.py` (five seeds, port model calibrated with M `hbm_efficiency.json`) |")
sub("p4.md", "port delays random up to 600 cycles, at least 95 % busy; at least 2 fields", "port delays random up to 600 cycles (at least 95 % busy) and up to 1,800 (weights 32 blocks ahead: 93 %); at least 2 fields")
# model file, table tool
sub("p3.md", "(a) memory plan: ring, residents, fixed weights, lists, regions between steps;", "(a) memory plan: ring, residents, fixed weights, lists, pool and maps (6.5), regions between steps;")
sub("p3.md", "index with own or borrowed lists, windows,", "index with own, borrowed or earlier lists (M4: made two layers ahead), pool, windows,")
# build order, outside, assumed
sub("p4.md", "| 18 | flash care: firmware + `eng_copy` | 11.2, section 13 | R21 | commands of the base die | refresh, retired block, table in flash while R1 holds |",
    "| 18 | flash care and pool: firmware, `eng_copy`, port for single pages in `hbf_rd_lane` (change), program `kv_plan` | 6.5, 11.2, section 13 | R21; M4 with 128 requests above 97,000 tokens | commands of the base die; rule of the pool `$W/pool_rule.py` | refresh, retired block, table in flash while R1 holds; pool of 64 blocks, every third chosen unit missing, steps repeated: attention bit-exact, no block given away too early, never more than two open pages per bank |")
