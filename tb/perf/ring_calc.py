#!/usr/bin/env python3
"""How large should the ring in HBM be? The time of a layer after its choices, step by step with the rates that the runs of tb_perf.sv showed.

  python tb/perf/ring_calc.py          the runs of MiniMax M4 beside the measured times, then the best rings

A layer comes in the order GU0 GU1 D0 GU2 D1 .. (GU: gate+up part, D: down part of an expert). The pause fills the ring. With the choices tile B starts on the experts in
the ring; the part in which the stream stands and all parts of experts that have begun go through the ring, all later experts straight into tile A. Room in the ring gets free in the
order of the stream. gap: time without a word at tile B between two experts (2.1 us if it has one space for down inputs, 0.2 us with two).
"""
LINK, READ, BOTH_W, BOTH_R = 0.857, 0.781, 0.43, 0.45   # words of 256 B per cycle: the link; reading HBM alone; writing and reading HBM at the same time
STEP = 0.1                                              # us


def layer(n, ring, gu=10080, d=5040, lead=1, gap=2.1, start=2.6):
    """n experts, ring in words: us from the last choice to the end of both tiles, and what happened on the way."""
    parts = [(0, 0, gu)]                                # expert, 0 GU or 1 D, words
    for e in range(1, n):
        parts += [(e, 0, gu), (e - 1, 1, d)]
    parts.append((n - 1, 1, d))
    first = [0]
    for p in parts:
        first.append(first[-1] + p[2])
    k = next(i for i in range(len(parts)) if first[i + 1] > ring)                   # the stream stands in part k
    live = next((p[0] for i, p in enumerate(parts) if p[1] == 0 and i >= k + lead), n)      # first expert that goes straight into tile A
    staged = [p[0] < live for p in parts]
    order = sorted((i for i in range(len(parts)) if staged[i]), key=lambda i: parts[i][:2])  # tile B: expert after expert
    there = [float(p[2]) if i < k else 0.0 for i, p in enumerate(parts)]
    there[k], read = float(ring - first[k]), [0.0] * len(parts)
    i, r, old, wait, t, still, a_start, a_end, b_end = k, 0, 0, start, 0.0, 0.0, None, None, 0.0
    c = STEP * 1000                                     # cycles of a step
    while r < len(order) or i < len(parts):
        while old < i and (not staged[old] or read[old] >= parts[old][2] - 1e-6):
            old += 1                                    # the oldest part that still needs its place
        held = sum(there[j] for j in range(old, min(i + 1, len(parts))) if staged[j]) - (read[old] if old < len(parts) and staged[old] else 0)
        write = i < len(parts) and staged[i] and held < ring - 1
        got = 0.0
        if wait > 0:
            wait -= STEP
        elif r < len(order):
            j = order[r]
            got = min((BOTH_R if write else READ) * c, there[j] - read[j])
            read[j] += got
            if read[j] >= parts[j][2] - 1e-6:
                r, wait, b_end = r + 1, gap if parts[j][1] else 0.0, t + STEP
        if write:
            there[i] += min((BOTH_W if got else LINK) * c, parts[i][2] - there[i], ring - held)
        elif i < len(parts) and not staged[i]:
            a_start = t if a_start is None else a_start
            there[i] += min(LINK * c, parts[i][2] - there[i])
        elif i < len(parts):
            still += STEP
        if i < len(parts) and there[i] >= parts[i][2] - 1e-6:
            i += 1
            a_end = t + STEP
        t += STEP
    return dict(us=max(a_end, b_end) + 0.3, tile_a_starts=a_start, tile_a_ends=a_end, tile_b_ends=b_end, staged=sum(p[2] for p, s in zip(parts, staged) if s) / first[-1], stream_stood=still)


def main():
    words = 15120
    for name, n, ring, pause, gap in (("4 experts", 4, 29514, 35.3, 2.1), ("4 experts, two spaces", 4, 29514, 35.3, 0.2), ("24 experts", 24, 177085, 232.3, 2.1),
                                      ("96 experts", 96, 708342, 941.4, 2.1), ("96 experts, two spaces", 96, 708342, 941.4, 0.2)):
        x = layer(n, ring, gap=gap)
        print(f"{name:24s} ring {ring / n / words:.3f}: layer {pause + 4.1 + x['us']:.0f} us; tile A starts {x['tile_a_starts']:.0f} us after the last choice, link ends after {x['tile_a_ends']:.0f}, tile B after "
              f"{x['tile_b_ends']:.0f}; staged {x['staged']:.3f}, stream stood still {x['stream_stood']:.0f} us")
    for n, pause in ((96, 941.4), (24, 232.3)):
        for gap in (2.1, 0.2):
            all_ = sorted((pause + 4.1 + layer(n, r, gap=gap)["us"], r / n / words) for r in range(round(0.38 * n * words), round(0.5 * n * words), 126 * n // 8))
            print(f"{n} experts, gap {gap} us: best ring {all_[0][1]:.4f} of a layer with {all_[0][0]:.0f} us; within 1 %: {min(b for a, b in all_ if a < 1.01 * all_[0][0]):.3f} to {max(b for a, b in all_ if a < 1.01 * all_[0][0]):.3f}")


if __name__ == "__main__":
    main()
