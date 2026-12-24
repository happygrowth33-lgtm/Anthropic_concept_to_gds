#!/usr/bin/env python3
"""NPU sizing against HBF: which NPU actually needs Speed Grade 3?

Workload numbers: Table 1 of arXiv 2609.15636 (DeepSeek-V4-Pro, Kimi-K3) and
arXiv 2412.19437 (DeepSeek-V3; its INT4 size is an assumption, 0.55 B/param).
HBF numbers: OCP HBF v0.7.0 (link rate, 16 channels, 4 KiB page, 512 GiB stack).
tR and banks per channel are NOT in the spec; they are swept.

Hardware modelled: one NPU tile per HBF channel. A tile takes up to 256 B of
weights per cycle at 1 GHz (4 AXI ports x 64 B) and applies them to ROWS tokens
at once, so a weight used by n tokens is streamed ceil(n/ROWS) times from SRAM
but is read from HBF once.
"""
import math
from dataclasses import dataclass

CH, FEED = 16, 256.0                      # channels per stack, weight bytes/cycle/tile
CLK = 1e9
STACK_BYTES = 512 * 2**30
LINK = {"SG1": 0.384e12, "SG2": 1.536e12, "SG3": 3.072e12}


def nand_bw(banks, tr_us):
    return CH * banks * 4096 / (tr_us * 1e-6)


@dataclass
class Moe:
    name: str
    layers: int
    experts: int
    topk: int
    dim: int                              # expert core input/output width
    hidden: int
    active: float                         # activated parameters per token
    weight_bytes: float                   # quantized checkpoint
    state_per_mtok: float                 # KV/state bytes for a 1M-token context

    @property
    def expert_params(self): return 3 * self.dim * self.hidden          # SwiGLU
    @property
    def routed(self): return self.experts * self.layers * self.expert_params
    @property
    def dense(self): return self.active - self.topk * self.layers * self.expert_params
    @property
    def total(self): return self.routed + self.dense
    @property
    def bpp(self): return self.weight_bytes / self.total


DS = Moe("DeepSeek-V4-Pro", 61, 384, 6, 7168, 3072, 49e9, 865e9, 4.66e9)
K3 = Moe("Kimi-K3", 93, 896, 16, 3584, 3072, 104e9, 1560e9, 28.99e9)
# 58 of 61 layers are MoE; KV is 512+64 values of 2 bytes per layer and token
V3 = Moe("DeepSeek-V3", 58, 256, 8, 7168, 2048, 37e9, 0.55 * 671e9, 61 * 576 * 2 * 1e6)


# --- expert occupancy: each expert's hit rate ~ Beta(a, a(E/k-1)) -------------
def p_n(E, k, a, T, n):
    """Probability that an expert receives exactly n of T tokens."""
    b = a * (E / k - 1)
    lg = math.lgamma
    return math.exp(lg(T + 1) - lg(n + 1) - lg(T - n + 1)
                    + lg(n + a) + lg(T - n + b) - lg(T + a + b)
                    - lg(a) - lg(b) + lg(a + b))


def calibrate():
    """Fit a to the published trace: 256 experts, top-6, 16 tokens -> 51.6 experts."""
    lo, hi = 1e-3, 1e3
    for _ in range(200):
        mid = math.sqrt(lo * hi)
        if 256 * (1 - p_n(256, 6, mid, 16, 0)) < 51.6: lo = mid
        else: hi = mid
    return mid


A = calibrate()


def step(m, T, stacks, bw, rows, bubble_us=0.0):
    """One forward step over T tokens. Returns dict of times (s) and bytes."""
    pn = [p_n(m.experts, m.topk, A, T, n) for n in range(T + 1)] if T <= 512 else None
    if pn:
        touched = m.experts * (1 - pn[0])
        streams = m.experts * sum(p * math.ceil(n / rows) for n, p in enumerate(pn))
    else:                                 # large prefill chunk: integrate the tail coarsely
        touched, streams, stepn = 0.0, 0.0, max(1, T // 4096)
        for n in range(1, T + 1, stepn):
            p = p_n(m.experts, m.topk, A, T, n) * stepn
            touched += p; streams += p * math.ceil(n / rows)
        touched *= m.experts; streams *= m.experts
    eb = m.expert_params * m.bpp * m.layers
    db = m.dense * m.bpp
    hbf = touched * eb + db
    feed = streams * eb + db * math.ceil(T / rows)
    t_hbf = hbf / (stacks * bw)
    t_mac = feed / (stacks * CH * FEED * CLK)
    t = max(t_hbf, t_mac) + m.layers * bubble_us * 1e-6
    reuse = m.active * T / (hbf / m.bpp)  # average tokens that share one weight read
    return dict(touched=touched, hbf=hbf, t_hbf=t_hbf, t_mac=t_mac, t=t,
                per_expert=T * m.topk / touched, reuse=reuse)


def roofline_point(m, T, stacks=1, bw=LINK["SG3"], rows=64):
    """(ops per HBF byte, TOPS per stack) with every weight counted as INT4."""
    r = step(m, T, stacks, bw, rows)
    eff = min(1.0, r['t_hbf'] / r['t_mac'])          # 1 when HBF is the limit
    return 4 * r['reuse'], bw * 4 * r['reuse'] * eff / 1e12


if __name__ == "__main__":
    print("0. Checks")
    for m in (DS, K3, V3):
        print(f"  {m.name}: rebuilt total {m.total/1e12:.2f}T params, dense {m.dense/1e9:.1f}B, {m.bpp:.3f} B/param")
    one = 16 * 0 + 256 * p_n(256, 6, A, 16, 1) / (256 * (1 - p_n(256, 6, A, 16, 0)))
    print(f"  occupancy fit a={A:.3f}; experts with one token {one*100:.1f}% (trace: 57.8%)")

    print("\n1. DeepSeek-V4-Pro, 2 stacks, 64 token rows per tile")
    print("   T  experts/layer tok/expert  GB/step | ms/step and tok/s/user: SG3        SG2        NAND 64 banks tR=4us")
    slow = nand_bw(64, 4)
    for T in (1, 8, 16, 32, 64, 128, 256):
        r = [step(DS, T, 2, bw, 64) for bw in (LINK["SG3"], LINK["SG2"], slow)]
        print(f"{T:5d} {r[0]['touched']:9.1f} {r[0]['per_expert']:10.2f} {r[0]['hbf']/1e9:9.0f}  |"
              + "".join(f"  {x['t']*1e3:6.1f} {1/x['t']:5.1f}" for x in r)
              + ("   HBF-bound" if r[0]['t_hbf'] > r[0]['t_mac'] else "   MAC-bound"))

    print("\n2. How many token rows per tile? (DeepSeek-V4-Pro, 2 stacks, SG3)")
    print("  rows  MACs/tile(INT8)  peak TOPS/stack INT8  INT4w | T=32 step ms | 8K prefill ms, tok/s | knee tok/weight")
    for rows in (8, 16, 32, 64, 128, 256):
        d, p = step(DS, 32, 2, LINK["SG3"], rows), step(DS, 8192, 2, LINK["SG3"], rows)
        macs = rows * 256
        print(f"{rows:6d} {macs:12d} {macs*CH*2*CLK/1e12:18.0f} {macs*CH*4*CLK/1e12:12.0f}  | {d['t']*1e3:8.1f}     |"
              f" {p['t']*1e3:7.0f} {8192/p['t']:8.0f}      | {rows*FEED/192:.0f}")

    print("\n3. Capacity and memory tiers, T=32 sessions x 128K context")
    for m, s in ((DS, 2), (K3, 4)):
        r = step(m, 32, s, LINK["SG3"], 64)
        st = 32 * m.state_per_mtok * 0.128
        print(f"  {m.name}: {m.weight_bytes/1e9:.0f} GB on {s} stacks ({m.weight_bytes/(s*STACK_BYTES)*100:.0f}% full),"
              f" step {r['t']*1e3:.1f} ms, {32/r['t']:.0f} tok/s; KV {st/1e9:.0f} GB, {st/r['t']/1e12:.2f} TB/s if all read each step")

    print("\n4. Per-layer bubble when the router result arrives (T=32, DeepSeek-V4-Pro, 2 stacks)")
    for b in (0, 2.5, 5, 21):
        r1, r32 = step(DS, 1, 2, LINK["SG3"], 64, b), step(DS, 32, 2, LINK["SG3"], 64, b)
        print(f"  {b:4.1f} us/layer: T=1 {r1['t']*1e3:.2f} ms, T=32 {r32['t']*1e3:.2f} ms")

    print("\n5. SG3 link vs NAND: DeepSeek-V4-Pro T=32 on 2 stacks")
    for banks in (64, 128, 256):
        row = []
        for tr in (1, 2, 3, 4):
            bw = min(LINK["SG3"], nand_bw(banks, tr))
            row.append(f"tR={tr}us {bw/1e12:.2f}TB/s {step(DS,32,2,bw,64)['t']*1e3:.0f}ms")
        print(f"  {banks:3d} banks/ch: " + "  ".join(row))

    print("\n6. One stack, 16 tiles, 3.07 TB/s: DeepSeek-V3 in INT4")
    print(f"  weights {V3.weight_bytes/1e9:.0f} GB, {V3.weight_bytes/STACK_BYTES*100:.0f}% of a stack;"
          f" KV for 32 sessions x 32K: {32*32768*V3.state_per_mtok/1e6/1e9:.0f} GB")
    print("     T   GB/step | ms/step, tok/s/user, tok/s: SG3 | SG2 | NAND 64 banks tR=4us | ops/byte  TOPS")
    for T in (1, 8, 16, 32, 64, 128, 256, 8192):
        r = [step(V3, T, 1, bw, 64) for bw in (LINK["SG3"], LINK["SG2"], slow)]
        x, y = roofline_point(V3, T)
        print(f"  {T:5d} {r[0]['hbf']/1e9:7.0f}  |" + " |".join(f" {v['t']*1e3:6.1f} {1/v['t']:6.1f} {T/v['t']:7.0f}" for v in r)
              + f" | {x:6.1f} {y:7.1f}" + ("  HBF" if r[0]['t_hbf'] > r[0]['t_mac'] else "  MAC"))
