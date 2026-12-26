#!/usr/bin/env python3
"""The requests of one memory port in one attention record of a real model, as a list for tb_hbm.sv (+klist, k_list).

  python tb/hbm/record_list.py <stimulus.npz> <out> [port, default the busiest] [moved]

The stimulus comes from tb/soc/ref/stimulus.py: every word of 256 bytes that every tile reads, in the order of the tile. Words of one block that a tile
asks for one behind the other make one request. All tiles start together and go on at the same pace, so requests are put in the order of their first word
in the tile. moved: the 32 bytes of scales of an entry lie in the word (0 or 1) that has the parity of its codes (word 2 to 15), not in word 0 for the first
eight entries of a block and in word 1 for the other six. One line per request: mask, block (hexadecimal).
"""
import sys

import numpy as np


def requests(path, port=None, moved=False, die=0):
    """[(block, mask, kind of the words, tile)] of one port (0 to 31: half x 16 + port), in order; and the port"""
    d = np.load(path)
    on = d["die"] == die
    p, w, seq, kind = d["half"][on] * 16 + d["port"][on], d["word"][on], d["seq"][on], d["kind"][on]
    tile = d["y"][on] * 16 + d["x"][on]
    if port is None: port = int(np.bincount(p, minlength=32).argmax())
    on = p == port
    w, seq, kind, tile = w[on], seq[on], kind[on], tile[on]
    out = []
    for t in np.unique(tile):
        o = np.flatnonzero(tile == t)
        o = o[np.argsort(seq[o], kind="stable")]
        last = None
        for i in o:
            b, place = int(w[i]) >> 4, int(w[i]) & 15
            if last and last[0] == b and last[5] == seq[i] - 1 and not last[1] >> place & 1:        # the next word of the tile, in the same block
                last[1] |= 1 << place
                last[5] = int(seq[i])
            else:
                last = [b, 1 << place, int(kind[i]), int(t), int(seq[i]), int(seq[i])]
                out.append(last)
    out.sort(key=lambda r: (r[4], r[3]))
    if moved:
        for r in out:                                                   # words in a row are entries without scales or whole blocks: word 0 goes with 2 to 9, word 1 with 10 to 15
            code, low = r[1] & 0xFFFC, r[1] & -r[1]
            if r[2] == 4 and r[1] & r[1] + low: r[1] = code | (1 if code & 0x5555 else 0) | (2 if code & 0xAAAA else 0)
    return out, port


def split(out):
    """requests by their number of words"""
    n = {}
    for r in out: n[r[1].bit_count()] = n.get(r[1].bit_count(), 0) + 1
    return dict(sorted(n.items()))


def main(path, out, *more):
    moved = "moved" in more
    port = next((int(x) for x in more if x.isdigit()), None)
    req, port = requests(path, port, moved)
    with open(out, "w") as f:
        for r in req: f.write(f"{r[1]:04x} {r[0]:x}\n")
    words = sum(r[1].bit_count() for r in req)
    two = [r[1] for r in req if r[1].bit_count() == 2]
    same = sum((m & 0x5555).bit_count() != 1 for m in two)
    print(f"{out}: port {port}, {len(req)} requests, {words} words, requests by number of words {split(req)}, {same} of the {len(two)} with two words of one parity, "
          f"{len({r[0] for r in req})} different blocks, words in whole blocks {16 * len(req)}")


if __name__ == "__main__": main(*sys.argv[1:])
