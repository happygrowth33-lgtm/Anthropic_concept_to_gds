#!/usr/bin/env python3
"""HBF read-bandwidth ceiling model (one host channel, scaled to the stack).

From OCP HBF v0.7.0: line rates, 16 channels, 75% interface efficiency (Table 2),
4 KiB page, 2 cache buffers per bank, one sense at a time per bank (5.3.1),
16 banks x 4 dies = 64 banks per channel in the 4.6 example.
NOT in the spec, so swept here: tR, banks per channel, fixed round-trip latency.
Not modelled: TSV/core-channel bandwidth, ECC retry, refresh, writes, throttling.
"""
import heapq, random

PAGE = 4096
GRADES = {1: (8, 8), 2: (16, 16), 3: (32, 16)}       # GT/s, channels


def link_gbs(grade, eff=0.75):
    return GRADES[grade][0] * 8 * eff                  # x64 lanes = 8 B per UI


def analytic(grade, banks, tr_us):
    """Stack ceiling in TB/s: min(link, NAND sensing)."""
    ch = GRADES[grade][1]
    return ch * min(link_gbs(grade), banks * PAGE / (tr_us * 1e3)) / 1e3


def simulate(grade, banks, tr_us, window, pattern="seq", rtt_ns=100, pages=60000, seed=1):
    """Closed loop: `window` pages outstanding per channel. Returns stack TB/s."""
    tr, xfer = tr_us * 1e3, PAGE / link_gbs(grade)
    rng = random.Random(seed)
    sense_free = [0.0] * banks                         # when the bank can sense again
    bufs = [[0.0, 0.0] for _ in range(banks)]          # when each cache buffer is free
    bus = 0.0
    ready = []                                         # (data ready, order, bank, buffer)
    issued = done = 0
    warm, t_warm, t = pages // 4, 0.0, 0.0

    def issue(now):
        nonlocal issued
        b = issued % banks if pattern == "seq" else rng.randrange(banks)
        k = 0 if bufs[b][0] <= bufs[b][1] else 1
        start = max(now, sense_free[b], bufs[b][k])
        sense_free[b] = start + tr
        # The buffer is held until its page has left on the link; estimated here
        # as sense end + one transfer, corrected when the page is really sent.
        bufs[b][k] = start + tr + xfer
        heapq.heappush(ready, (start + tr, issued, b, k))
        issued += 1

    for _ in range(window):
        issue(0.0)
    while done < pages:
        r, _, b, k = heapq.heappop(ready)
        bus = max(bus, r) + xfer
        bufs[b][k] = max(bufs[b][k], bus)
        done += 1
        t = bus
        if done == warm:
            t_warm = t
        issue(t + rtt_ns)
    return GRADES[grade][1] * (pages - warm) * PAGE / (t - t_warm) / 1e3


if __name__ == "__main__":
    print("A. SG3 ceiling, TB/s per stack = min(link 3.072, NAND)")
    trs = [1, 1.365, 2, 3, 4]
    print("banks/ch " + "".join(f"tR={t:<6}" for t in trs) + " max tR for 3.072 (us)")
    for b in (16, 64, 128, 188, 256):
        need = b * PAGE / link_gbs(3) / 1e3
        print(f"{b:<9}" + "".join(f"{analytic(3, b, t):<9.2f}" for t in trs) + f" {need:.2f}")

    print("\nB. Banks and pages in flight needed to fill each grade")
    print("grade GB/s/ch  tR  banks/ch  in-flight/ch(KiB)  in-flight/stack(MB)  64B cmds/ch")
    for g in (2, 3):
        for t in (1, 2, 4):
            bw = link_gbs(g)
            fl = bw * (t * 1e3 + 100)
            print(f"SG{g}   {bw:<8.0f} {t}   {bw*t*1e3/PAGE:<9.0f} {fl/1024:<18.0f} {fl*GRADES[g][1]/1e6:<20.1f} {fl/64:.0f}")

    print("\nC. Simulated SG3 stack TB/s: striped vs random pages")
    print("banks tR  window(pages/ch)  striped  random")
    for b, t in ((64, 1), (64, 2), (64, 4), (128, 2), (128, 4), (256, 4)):
        base = int(link_gbs(3) * (t * 1e3 + 100) / PAGE) + 1
        for w in (base, 2 * base, 4 * base):
            print(f"{b:<5} {t}   {w:<17} {simulate(3,b,t,w):<8.2f} {simulate(3,b,t,w,'rand'):.2f}")

    print("\nD. Side limits")
    for g in (1, 2, 3):
        bw = GRADES[g][1] * link_gbs(g) * 1e9
        print(f"SG{g}: {bw/1e12:.3f} TB/s, read power at 8.0 pJ/bit = {bw*8*8e-12:.0f} W, at 84 pJ/byte = {bw*84e-12:.0f} W")
    raw = 16 * 256e9 * 8
    print(f"SG3 raw bit errors at BER 1e-15: one per {1/(raw*1e-15):.0f} s per direction per stack")
    cap = 512 * 2**30
    print(f"24 h refresh: {cap/86400/1e6:.1f} MB/s per stack, {365*10} full rewrites in 10 years")
    for tp in (50, 75):
        w = 16 * 64 * PAGE / (tp * 1e-6)
        print(f"write ceiling, 64 banks/ch, tPROG {tp} us: {w/1e9:.0f} GB/s per stack, full load {cap/w:.0f} s")
