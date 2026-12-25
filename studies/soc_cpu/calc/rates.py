"""Rates, bytes, lead times, firmware load, area and power of the control system. Plain arithmetic, every constant names its source.
  python3 -I rates.py"""
# brief/soc_study.md and dev7/model/package_model.py: 128 requests, 294K tokens of context
M = {"M4":    dict(layer=2039., exp=20.2, tok=1024, k=4, att=0.28, step=130.5, acc=4.16, act=112, d=7168, ff=5120, moe=64, other=9, voc=200e3, kinds=3, kv=0.787e9),
     "V4.1F": dict(layer=658.,  exp=6.1,  tok=768,  k=6, att=0.35, step=26.3,  acc=3.51, act=80,  d=5120, ff=2304, moe=40, other=5, voc=129280., kinds=5, kv=890*294e3+3.04e6)}
CLK = 0.6                                    # GHz of the control domain, planned (see notes)
TILES, CLUSTERS = 180, 12                    # brief; clusters of 15 tiles are the proposal
JOBS = 1024 + TILES*9                        # M4: a job per query token, nine products per tile at most (W_Q 1, W_O 3 slices, up+gate 1, down 1, small ones and rounding)
INSTR, IO = 29, 20 + 4*4                     # instructions of a job in fw/cluster.lst (measured); one read of 20 cycles and four writes of 4 from and to the tile (assumed)
print("== 1. rates")
for n, m in M.items():
    print(f"{n}: {1e6/m['layer']:.0f} layers/s; {96e6/m['layer']/1e3:.0f} K experts/s and stack, one every {m['layer']/96:.1f} us; choices {m['tok']*m['k']} a layer, {m['tok']*m['k']/m['layer']:.1f} M/s; "
          f"activation lines {m['tok']*m['act']} a layer, {m['tok']*m['act']/m['layer']:.0f} M/s; steps/s {1e3/m['step']:.1f}; requests done/s at 500 tokens each (assumed) {128*m['acc']/m['step']/0.5:.0f}")
print("== 2. lead times")
need = 64*16384/192e3 + 3.0 + 0.044          # us: page buffers of a channel at 192 GB/s, tR of 3 us, link
for n, m in M.items():
    print(f"{n}: part table lets the announcer finish a layer {64*m['exp']:.0f} us before the stream does; the next record is needed {need:.1f} us before; four queued layers last {4*m['layer']/1e3:.1f} ms")
print(f"tile: queue of 4 attention jobs {4*14.336:.0f} us at 1 GHz; layer work of M4 {(14336*1024+(28672+21504+8960+4480+224+1792+112)*1024)/TILES/1e3:.0f} us on {TILES} tiles")
print("== 3. jobs of the attention tiles")
for n, m in M.items():
    per = JOBS/CLUSTERS; win = m['att']*m['layer']; t = (INSTR+IO)/CLK/1e3
    print(f"{n}: {JOBS} records of 16 B = {JOBS*16/1024:.0f} KiB a layer, {JOBS/m['layer']:.1f} M/s; {per:.0f} a cluster, one every {win/per:.2f} us of the attention window ({win:.0f} us); "
          f"a job costs {t*1e3:.0f} ns: load {t*per/win*100:.0f} %, one core for a die would have {t*per*6/win*100:.0f} %; with 300 instructions a job {336/CLK/1e3*per/win*100:.0f} %")
print(f"block lists: {1024*128} entries = {1024*128*4/1e3:.0f} kB a layer of M4; 20 instructions each (assumed) would be {1024*128*20/1e3/(0.28*2039)/CLK:.0f} cores")
print("== 4. who may stand in the loop of a layer: 12 waits a layer (assumed)")
for who, us in (("hardware counters, 0.1 us", .1), ("firmware, 0.7 us", .7), ("host over PCIe, 3 us", 3.)):
    print(f"{who} (assumed): {12*us:.1f} us a layer = {12*us/2039*100:.2f} % (M4), {12*us/658*100:.2f} % (V4.1F)")
print("== 5. model table, bytes")
for n, m in M.items():
    r = m['moe'] + m['other']; print(f"{n}: header 64 + engine constants 64 + {r} layers x 64 + {m['kinds']} programs x 14 operators x 32 = {128 + r*64 + m['kinds']*14*32}")
print("bytes across the chip per layer: layer record 64, broadcast; four engine records of 16; together 128")
print("== 6. flash")
BLK = 4*2**20
for rate, why in ((512*2**30/86400, "24 h retention"), (0.8e9, "plus read disturb, low"), (3.4e9, "plus read disturb, high")): print(f"refresh, {why}: {rate/1e6:.1f} MB/s and stack = {rate/BLK:.1f} blocks/s")
for n, tb in (("M4", 11.70), ("V4.1F", 11.03)): print(f"{n}: {tb} TB/s x 8 x UBER 1e-16: one uncorrectable page every {1/(tb*8e12*1e-16):.0f} s and package")
for n, m in M.items(): print(f"{n}: context of a request {m['kv']/1e9:.3f} GB = {m['kv']/BLK:.0f} blocks; read back from four stacks {m['kv']/12.288e12*1e6:.0f} us; written at 0.8 to 3.4 GB/s and stack {m['kv']/13.6e9*1e3:.0f} to {m['kv']/3.2e9*1e3:.0f} ms")
print(f"loading M4, 1.57 TB: {1.57e12/13.6e9:.0f} to {1.57e12/3.2e9:.0f} s at the same write rates; {1.57e12/50e9:.0f} s at 50 GB/s from the host (assumed)")
print("== 7. sampling and routing in vector units")
for n, m in M.items():
    x = m['tok']*m['voc']; lm = m['tok']*m['voc']*m['d']/(TILES*8.2e12)
    print(f"{n}: logits {x/1e6:.0f} M a step; LM head {lm*1e3:.2f} ms on all tiles; to the host {2*x/1e6:.0f} MB = {2*x/m['step']/1e6:.1f} GB/s; router {m['tok']*384/1e3:.0f} K logits a layer = {m['tok']*384/m['layer']/1e3:.2f} G/s")
    y = m['tok']*m['k']*m['ff']; print(f"   another activation function: {y/1e6:.1f} M hidden numbers a layer; two sums out (BF16) and one FP4 back = {y*4.56/m['layer']/1e3:.0f} GB/s; 10 operations each (assumed) = {y*10/m['layer']/1e6:.2f} TFLOPS")
    z = m['tok']*7088*8*m['d']/7168; print(f"   norm and rotation: {z/1e6:.0f} M numbers a layer; 6 operations each (assumed) = {z*6/m['layer']/1e6:.2f} TFLOPS, {z*6/m['layer']/m['att']/1e6:.2f} within the window")
print("== 8. area in 7 nm")
GE, UTIL, RAM = 0.08748, 3735.9/5690.9, 0.043     # um2: NAND2x1 of ASAP7 (liberty, measured); cells/core of hbf_rd_lane (layout.json, measured); RAM um2/bit (assumed, fp/draw.py)
lg = lambda kge: kge*1e3*GE/UTIL/1e6
ram = lambda kib, ecc=39/32: kib*8192*ecc*RAM/1e6
IBEX, UNCORE = 66.02, 150                    # kGE: maxperf-pmp-bmfull (Ibex README, published); crossbar, debug, timer, DMA, counters (assumed)
ctl = lg(2*IBEX + UNCORE) + ram(128)
print(f"one core maxperf 32.48 kGE {lg(32.48)*1e6:.0f} um2, maxperf-pmp-bmfull {lg(IBEX)*1e6:.0f} um2; control macro: two cores in lockstep {lg(2*IBEX):.4f} + rest {lg(UNCORE):.4f} + 128 KiB with ECC {ram(128):.4f} = {ctl:.3f} mm2")
die = 9*ctl + ram(1024)
print(f"a die: 9 macros {9*ctl:.2f} + 1 MiB with ECC {ram(1024):.2f} = {die:.2f} mm2 = {die/858*100:.2f} % of 858 mm2; without lockstep and ECC {9*(lg(IBEX+UNCORE)+ram(128,1))+ram(1024,1):.2f} mm2")
print(f"   to compare: Snitch 21 kGE {lg(21)*1e6:.0f} um2, CVA6 210 kGE {lg(210):.3f} mm2, with caches 904 kGE {lg(904):.3f} mm2")
mw = lambda kge, busy: kge*1e3*GE*(16.76 if busy else 11.22)/3735.9*CLK
p = 9*(mw(2*IBEX, 1) + mw(UNCORE, 0))
print(f"power at the density of hbf_rd_lane (measured 16.76 mW busy, 11.22 idle at 1 GHz), no clock gating, RAM not counted: {p/9:.0f} mW a macro, {p/1e3:.2f} W a die, {2*p/1e3:.2f} W = {2*p/1e3/1140*100:.2f} % of 1,140 W")
print("== 9. programmable vector unit: Spatz clusters of 2 cores x 4 FPUs, 128 KiB")
cl = lg(2*1010 + 400) + ram(128, 1)          # 1.01 MGE a core complex (arXiv 2309.10137, published); interconnect, instruction cache, DMA 400 kGE (assumed)
print(f"a cluster {cl:.2f} mm2; 32 GFLOPS FP32, 64 BF16 at 1 GHz; sixteen on a die {16*cl:.1f} mm2 = {16*cl/858*100:.2f} %; the package 32 clusters: {32*.032:.2f} TFLOPS FP32, {32*.064:.2f} BF16, at most {32*15.7/95.7:.1f} W (15.7 GFLOPS at 95.7 GFLOPS/W in 12 nm, published)")
sc = 32*32*1e9/10*230e-6/768                 # BF16 lanes of 32 clusters at 1 GHz, 10 operations a score (assumed), window of a V4.1F layer
print(f"softmax in the vector units: {sc/1e3:.0f} K scores per token and layer; M4 needs 128 heads x 2,048 = {128*2048/1e3:.0f} K, {128*2048/sc:.0f} times as many")
print("== 10. lost pages, block map, other small things")
for n, m, tb in (("M4", M["M4"], 11.70), ("V4.1F", M["V4.1F"], 11.03)):
    every, blk = 1/(tb*8e12*1e-16), 1024*0.1     # ms to rewrite a block: 1,024 pages of one plane at tPROG = 100 us (assumed)
    print(f"{n}: a lost page costs the step again, {m['step']:.0f} ms, and rewriting its 4 MiB block, {blk:.0f} ms, every {every:.0f} s: {(m['step']+blk)/every/10:.2f} %")
bits = 8192*6
print(f"block map: 8,192 blocks x 6 bits = {bits/1e3:.0f} Kbit a channel = {bits*RAM/1e6:.4f} mm2, 64 channels {64*bits*RAM/1e6:.2f} mm2; one spare of 64 blocks of a plane = {100/64:.1f} % of the capacity; M4 fills {1.57/2.199*100:.0f} % of 2.2 TB")
print(f"operands of 128 tokens for one product: 128 x 7,168 bytes = {128*7168/1e3:.0f} kB, wanted by {TILES/8:.1f} tiles at once: multicast saves a factor of {TILES/8:.0f}")
print(f"tile address: 288 GB / 64 ports = 4.5 GB = 21 bits of 4 KiB blocks; the package needs 6 more = 27 bits, attn_tile has HA_W = 21")
print(f"counter messages: 12 waits x 12 clusters x 18 controllers x 1,520 layers/s = {12*12*18*1520/1e6:.1f} M/s; step record and batch table: 64 B + 1,024 x 8 B = 8 KB a step")
print(f"draft model of M4: 7 passes x 5 layers = 35 short layers in the {8*(9*541.3e6+7168*200e3)*128/(TILES*8.2e12)*1e3:.1f} ms after the last layer")
print(f"refresh with read disturb keeps {0.8e9/BLK*0.1024:.0f} to {3.4e9/BLK*0.1024:.0f} of the 2,048 planes of a stack busy with programming at tPROG = 100 us (assumed) = {0.8e9/BLK*0.1024/20.48:.1f} to {3.4e9/BLK*0.1024/20.48:.1f} %")
