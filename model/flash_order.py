#!/usr/bin/env python3
"""How fast one HBF channel reads experts when the NAND is the limit, and what the order of the experts in flash costs.

  python model/flash_order.py [m4|v41f]      table: read time, planes per channel, order -> GB/s of a channel

A plane reads one page at a time and keeps two (its two cache buffers). A lane of the NPU's reader (rtl/hbf_rd_lane.sv) looks 8 pages ahead, has
64 page slots, two pages per plane at most, and hands the pages on in their order. So the planes all stay busy only if pages that are asked for
one after the other lie on different planes. Page n of a lane is on plane n modulo its planes.

The parts of a layer are read in the order G0 G1 D0 G2 D1 ... (G: gate and up matrix of an expert, D: its down matrix). Three ways to store them:
  "as read"                    in just this order: no jump, no loss
  "expert by expert"           G0 D0 G1 D1 ...: a jump at every part
  "all from the same plane"    every expert starts at plane 0
"""
import heapq
import sys

LANE = 4096 / 48.0                       # ns that a page takes on a quarter of the link, 192 GB/s
SLOTS, AHEAD = 64, 8                     # of a lane of the reader
ORDERS = ("as read", "expert by expert", "all from the same plane")


def pages(order, sizes, experts, layers, planes):
    """Lane pages in the order of reading. sizes: (gate+up, down) of an expert on a lane."""
    g, d = sizes
    parts = [(0, 0)] + [p for e in range(1, experts) for p in ((e, 0), (e - 1, 1))] + [(experts - 1, 1)]
    if order == "as read":
        return list(range(layers * experts * (g + d)))
    pitch = -(-(g + d) // planes) * planes if order == "all from the same plane" else g + d
    return [(l * experts + e) * pitch + k * g + i for l in range(layers) for e, k in parts for i in range((g, d)[k])]


def lane(seq, planes, tr, skip=0.1):
    """GB/s of a lane that reads the pages `seq` from `planes` planes with a read time of tr ns; the first `skip` of them are not counted."""
    n = len(seq)
    count, queue, busy = [0] * planes, [[] for _ in range(planes)], [False] * planes
    window, given, taken = [], 0, 0                                     # pages looked at, pages with a slot, pages handed on
    there, ready, link, events, now, marks = [False] * n, [], False, [], 0.0, {}
    while taken < n:
        while given < n and given - taken < SLOTS and len(window) < AHEAD:
            window.append(given)
            given += 1
        k = next((k for k in window if count[seq[k] % planes] < 2), None)
        if k is not None:                                               # ask for it
            window.remove(k)
            p = seq[k] % planes
            count[p] += 1
            queue[p].append(k)
            if not busy[p]:
                busy[p] = True
                heapq.heappush(events, (now + tr, 0, p, queue[p].pop(0)))
            continue
        if ready and not link:
            link = True
            heapq.heappush(events, (now + LANE, 1, 0, ready.pop(0)))
            continue
        now, kind, p, k = heapq.heappop(events)
        if kind == 0:                                                   # the array has read page k
            ready.append(k)
            busy[p] = bool(queue[p])
            if queue[p]:
                heapq.heappush(events, (now + tr, 0, p, queue[p].pop(0)))
        else:                                                           # page k has arrived
            link = False
            count[seq[k] % planes] -= 1
            there[k] = True
            while taken < n and there[taken]:
                taken += 1
                marks[taken] = now
    first = min(m for m in marks if m >= skip * n)
    return (n - first) * 4096 / (marks[n] - marks[first])


def channel_rate(order, sizes, experts=16, layers=4, planes=128, tr=3000):
    """GB/s of a channel: four lanes with a quarter of the planes each."""
    p = planes // 4
    return 4 * lane(pages(order, sizes, experts, layers, p), p, tr)


if __name__ == "__main__":
    from package_model import MODELS
    for m in sys.argv[1:] or MODELS:
        print(f"{MODELS[m].name}: GB/s of a channel, {MODELS[m].pages} pages of an expert on a lane")
        print("  tR us  planes  limit " + "".join(f"{o:>26s}" for o in ORDERS))
        for tr in (2000, 3000, 4000):
            for planes in (128, 112, 64):
                print(f"  {tr / 1000:5.1f} {planes:7d} {min(192, planes * 4096 / tr):6.1f} " + "".join(f"{channel_rate(o, MODELS[m].pages, planes=planes, tr=tr):26.1f}" for o in ORDERS))
