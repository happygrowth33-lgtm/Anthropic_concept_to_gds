"""On-die network of a compute die: traffic, topologies, a cycle model of the attention phase, wires, clock crossings.

  nice -n 10 python noc.py [out.json]        about 25 s of processor time
  python noc.py out.json flows nets          only some parts: check flows nets wires clock

Unit of the cycle model: one packet = one 256-byte word of the HBM controller. A link of W bits carries it in
2048/W cycles of 1 GHz. Queues at the inputs and at the outputs, cut-through: a packet leaves only if the next queue has
room for all of it, so no packet ever stands across two routers. Everything printed is calculated; what goes in is
marked (measured), (published) or (assumed) where it is written down.
"""
import heapq, json, math, sys, time
import numpy as np

T0 = time.time()
OUT = {}

# ------------------------------------------------------------------------------------------------ geometry, from fp/draw.py
TILE = 1.1306                                     # mm, FP8 attention tile
COLS, ROWS_ = 9, 5                                # tiles of half a die
AX, AY = 11.9, 3.3                                # corner of the array next to the HBM PHY
NEAR = [3.5 + .5 + i for i in range(8)]           # x of the controllers of the HBM stack above the FP4 block
FAR = [14.5 + .5 + i for i in range(8)]           # and of the one above the FP8 array
PHY_Y = 2.5
# rates in bytes per cycle of 1 GHz = GB/s
CTRL = 200.0                                      # one controller, only reads (measured, hbm_efficiency.json)
TILE_IN = 64.0                                    # a tile takes one 64-byte beat per cycle (RTL)
ATTEND = 4096 / 112                               # attention of M4: 112 cycles per block (measured)
M6, M7 = 11065, 10533                             # usable tracks per mm, horizontal and vertical (from the router's own report)
WIRE_PJ = 0.0252                                  # pJ per bit and mm (measured, wire strip in 7 nm)
HOP_PJ = 0.15 / 8                                 # pJ per bit and router (published: FlooNoC, 0.15 pJ per byte and hop, 12 nm)


# ------------------------------------------------------------------------------------------------ cycle model
class Net:
    """n nodes with ports 0 N, 1 E, 2 S, 3 W, 4 here. width[n, o]: bits of the link that leaves port o."""
    def __init__(s, cols, rows, planes, hop=3, depth=8, credit=2):
        s.C, s.R, s.P, s.n = cols, rows, len(planes), cols * rows * len(planes)
        s.hop, s.depth, s.credit, s.planes = hop, depth, credit, planes
        N = cols * rows
        s.nbr = np.full((s.n, 5), -1)
        s.F = np.ones((s.n, 5), int)
        s.order = [p["order"] for p in planes]
        for k, p in enumerate(planes):
            for r in range(rows):
                for c in range(cols):
                    a = k * N + r * cols + c
                    for o, (dc, dr) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
                        if 0 <= c + dc < cols and 0 <= r + dr < rows:
                            s.nbr[a, o] = k * N + (r + dr) * cols + c + dc
                        s.F[a, o] = 2048 // p["w"][o]
                    s.F[a, 4] = 2048 // p["w"][4]
        s.back = np.array([2, 3, 0, 1, 4])        # input port at the other end

    def at(s, k, r, c):
        return k * s.C * s.R + r * s.C + c

    def out(s, k, r, c, tr, tc):
        """Next output port in dimension order."""
        if s.order[k] == "xy":
            return (1 if tc > c else 3) if tc != c else (2 if tr > r else 0) if tr != r else 4
        return (2 if tr > r else 0) if tr != r else (1 if tc > c else 3) if tc != c else 4

    def fork(s, tiles):
        """[node, input port] -> bit mask of the output ports that a packet for these tiles needs. A packet that is already
        under way only has the tiles ahead of it; one that enters at an edge or here has all of them."""
        m = np.zeros((s.n, 5), np.uint8)
        N = s.C * s.R
        for a in range(s.n):
            k, y = divmod(a, N)
            r, c = divmod(y, s.C)
            for p in range(5):
                for t in tiles:
                    tr, tc = divmod(t, s.C)
                    if p < 4 and s.nbr[a, p] >= 0:
                        ahead = {0: tr >= r, 1: tc <= c, 2: tr <= r, 3: tc >= c}[p]
                        second = p in (0, 2) if s.order[k] == "xy" else p in (1, 3)
                        if not ahead or (second and (tc != c if s.order[k] == "xy" else tr != r)):
                            continue
                    m[a, p] |= 1 << s.out(k, r, c, tr, tc)
        return m


def path_loads(net, flows):
    """flows: (entry node, tiles, bytes per cycle). Returns the load of every link as a share of what it can carry."""
    load = np.zeros((net.n, 5))
    for a, tiles, rate in flows:
        todo = [(a, tuple(tiles))]
        while todo:
            x, sub = todo.pop()
            k, y = divmod(x, net.C * net.R)
            r, c = divmod(y, net.C)
            split = {}
            for t in sub:
                split.setdefault(net.out(k, r, c, *divmod(t, net.C)), []).append(t)
            for o, l in split.items():
                load[x, o] += rate
                if o != 4:
                    todo.append((net.nbr[x, o], tuple(l)))
    return load * net.F / 256


class Sim:
    """Packets through the net. Every input has a queue of `depth` flits as wide as its link, at least two packets, every
    output one of `oq` packets; the switch inside a router passes one packet per output and cycle. Sources hand packets
    over in the order of their ready times; `sink` is called with all that arrives in a cycle."""

    def __init__(s, net, groups, srcF, seed=1, oq=2):
        n = net.n
        s.net, s.t, s.Q = net, 0, oq
        s.fork = np.stack([net.fork(g) for g in groups])              # [group, node, input] -> output ports
        s.cap = np.full((n, 5), net.depth)                             # packets in the queue of an input
        for x in range(n):
            for p in range(4):
                if net.nbr[x, p] >= 0:                                 # the link comes from port back[p] of that neighbour
                    s.cap[x, p] = max(2, net.depth // net.F[net.nbr[x, p], net.back[p]])
        s.D = int(s.cap.max())
        z = lambda d: np.zeros((n, 5, d), int)
        s.iq, s.oqs = [z(s.D) for _ in range(3)], [z(oq) for _ in range(3)]          # group, tag, time of birth
        s.ih, s.ic, s.oh, s.oc = (np.zeros((n, 5), int) for _ in range(4))          # heads and counts of both kinds of queue
        s.link = np.zeros((n, 5), int)                                 # link busy until
        s.cred = np.where(net.nbr >= 0, s.cap[net.nbr, net.back[None, :]], 0)
        s.last = np.full((n, 5), 4)                                    # input served last by an output
        s.H = max(net.hop, net.credit) + 4
        s.infl, s.cret = [[] for _ in range(s.H)], [[] for _ in range(s.H)]
        s.multi = any(len(g) > 1 for g in groups)
        s.rng = np.random.default_rng(seed)
        s.busy = np.zeros((n, 5))
        s.N, s.I5 = np.arange(n)[:, None], np.arange(5)
        s.src, s.srcF, s.srcfree, s.seq = {}, srcF, {}, 0

    def push(s, node, port, ready, g, tag):
        s.seq += 1
        heapq.heappush(s.src.setdefault((node, port), []), (ready, s.seq, g, tag))

    def step(s, sink):
        net, t, D, Q, I5 = s.net, s.t, s.D, s.Q, s.I5
        for (x, o) in s.cret[t % s.H]:                                 # a place in the next queue became free
            s.cred[x, o] += 1
        s.cret[t % s.H] = []
        for (n, p, v) in s.infl[t % s.H]:
            pos = (s.ih[n, p] + s.ic[n, p]) % D
            for q, x in zip(s.iq, v):
                q[n, p, pos] = x
            s.ic[n, p] += 1
        s.infl[t % s.H] = []
        for key, h in s.src.items():
            if h and h[0][0] <= t and s.srcfree.get(key, 0) <= t and s.ic[key] < s.cap[key]:
                ready, _, g, tag = heapq.heappop(h)
                pos = (s.ih[key] + s.ic[key]) % D
                for q, x in zip(s.iq, (g, tag, ready)):
                    q[key][pos] = x
                s.ic[key] += 1
                s.srcfree[key] = t + s.srcF.get(key, 1)
        # switch: input queues -> output queues
        have = s.ic > 0
        g = s.iq[0][s.N, I5, s.ih]
        want = np.where(have, s.fork[g, s.N, I5], 0)                   # [node, input] -> outputs it needs
        room = s.oc < Q
        grant = np.zeros_like(have)
        if s.multi:                                                    # all branches of a packet at once, inputs in random order
            left = (room * (1 << I5)).sum(1)
            first = s.rng.integers(0, 5, net.n)
            i = np.arange(net.n)
            for j in range(5):
                p = (first + j) % 5
                w = want[i, p]
                ok = (w != 0) & ((w & ~left) == 0)
                grant[i, p] |= ok
                left = np.where(ok, left & ~w, left)
        else:                                                          # per output the first input after the one served last
            req = ((want[:, :, None] >> I5) & 1).astype(bool) & room[:, None, :]
            key = np.where(req, (I5[None, :, None] - s.last[:, None, :] - 1) % 5, 9)
            win = key.argmin(1)
            nn, oo = np.nonzero(key.min(1) < 9)
            ii = win[nn, oo]
            grant[nn, ii] = True
            s.last[nn, oo] = ii
        n, p = np.nonzero(grant)
        if len(n):
            v = [q[n, p, s.ih[n, p]] for q in s.iq]
            w = want[n, p]
            s.ih[n, p] = (s.ih[n, p] + 1) % D
            s.ic[n, p] -= 1
            u = p < 4
            up = net.nbr[n[u], p[u]]
            m = up >= 0
            if m.any():
                s.cret[(t + net.credit) % s.H].append((up[m], net.back[p[u][m]]))
            for o in range(5):
                m = (w >> o) & 1 == 1
                if m.any():
                    x = n[m]
                    pos = (s.oh[x, o] + s.oc[x, o]) % Q
                    for q, y in zip(s.oqs, v):
                        q[x, o, pos] = y[m]
                    s.oc[x, o] += 1
        # links: output queues -> next input queues, or the tile
        go = (s.oc > 0) & (s.link <= t) & (s.cred > 0)
        go[:, 4] = (s.oc[:, 4] > 0) & (s.link[:, 4] <= t)
        n, o = np.nonzero(go)
        if len(n):
            v = [q[n, o, s.oh[n, o]] for q in s.oqs]
            s.oh[n, o] = (s.oh[n, o] + 1) % Q
            s.oc[n, o] -= 1
            F = net.F[n, o]
            s.link[n, o] = t + F
            s.busy[n, o] += F
            here = o == 4
            if here.any():
                sink(t + net.hop + F[here] - 1, n[here], *(x[here] for x in v))
            m = ~here
            if m.any():
                s.cred[n[m], o[m]] -= 1
                s.infl[(t + net.hop) % s.H].append((net.nbr[n[m], o[m]], net.back[o[m]], [x[m] for x in v]))
        s.t += 1


# ------------------------------------------------------------------------------------------------ 1 cases that can be solved by hand
def copies(words):
    """One router. Inputs 0 and 1 each hold a packet of `words` words for the same two outputs. An output stays with a packet until its last
    word, a word leaves its input when both outputs have taken it. The outputs start with different inputs. Cycles, or "stuck"."""
    at, got, hold, first = [0, 0], [set(), set()], [None, None], [0, 1]
    for t in range(1, 100):
        moved = False
        for o in (0, 1):
            for i in [first[o], 1 - first[o]] if hold[o] is None else [hold[o]]:
                if at[i] < words and o not in got[i]:
                    got[i].add(o)
                    hold[o] = i if at[i] < words - 1 else None
                    first[o], moved = 1 - i, True
                    break
        for i in (0, 1):
            if len(got[i]) == 2:
                at[i], got[i] = at[i] + 1, set()
        if at == [words, words]:
            return t
        if not moved:
            return "stuck"


def hand_checks():
    ok = {}
    # a) one packet alone: hops x 3 cycles + cycles of the last link; nothing waits
    net = Net(8, 8, [dict(order="xy", w=[1024] * 5)], hop=3)
    s = Sim(net, [[i] for i in range(64)], {})
    got = []
    s.push(net.at(0, 0, 0), 4, 0, net.at(0, 5, 6), 0)
    while not got:
        s.step(lambda when, *a: got.append(when))
    hand = (6 + 5 + 1) * 3 + 2 - 1
    ok["one packet, 11 links, 1,024 bits: cycles"] = (hand, int(np.ravel(got[0])[0]))
    # b) four sources in a line, one sink at its end, round robin at every merge: shares 1/2, 1/4, 1/8, 1/8
    net = Net(5, 1, [dict(order="xy", w=[2048] * 5)], hop=3)
    s = Sim(net, [[i] for i in range(5)], {})
    for c in range(4):
        for k in range(4000):
            s.push(c, 4, 0, 4, c)
    cnt = np.zeros(4)
    def sink(when, x, g, b, t):
        np.add.at(cnt, b[when > 500], 1)
    for _ in range(3500):
        s.step(sink)
    ok["line with one sink: shares of the sources, nearest first"] = ([.5, .25, .125, .125], [round(float(v), 3) for v in (cnt / cnt.sum())[::-1]])
    ok["  and packets per cycle at the sink"] = (1.0, round(cnt.sum() / 3000, 3))
    # c) 8 x 8 mesh, uniform traffic: the busiest link carries k/4 = 2 times what a node sends
    net = Net(8, 8, [dict(order="xy", w=[2048] * 5)], hop=3)
    load = path_loads(net, [(a, [b], 256 / 64) for a in range(64) for b in range(64)])
    ok["8 x 8 mesh, uniform: load of the busiest link per packet sent by a node"] = (2.0, round(float(load[:, :4].max()), 6))
    # so no router can pass more than 0.5; queues that lose their head to a busy output pass less
    s = Sim(net, [[i] for i in range(64)], {})
    rng = np.random.default_rng(3)
    for a in range(64):
        for k in range(1500):
            s.push(a, 4, 0, int(rng.integers(64)), 0)
    n = [0]
    def sink2(when, x, *a):
        n[0] += int((when > 600).sum())
    for _ in range(1600):
        s.step(sink2)
    ok["  packets per node and cycle when all sources push (hand: at most 0.5)"] = (0.5, round(n[0] / 64 / 1000, 3))
    # d) four Bernoulli sources to one output at load p: mean wait (N-1)/N p / (2 (1-p)) cycles
    for p in (0.5, 0.8):
        net = Net(3, 3, [dict(order="xy", w=[2048] * 5)], hop=1, depth=512)
        s = Sim(net, [[i] for i in range(9)], {})
        rng = np.random.default_rng(5)
        T = 9000
        for port, q in ((0, 0), (1, 1), (2, 2), (3, 3)):
            for t in np.nonzero(rng.random(T) < p / 4)[0]:
                s.push(4, port, int(t), 4, 0)
        w = []
        def sink3(when, x, g, b, t):
            w.extend((when - 1 - t).tolist())
        for _ in range(T):
            s.step(sink3)
        ok[f"queue of four inputs in front of one output, load {p}: mean wait"] = (round(.75 * p / (2 * (1 - p)), 3), round(float(np.mean(w)), 3))
    # e) copies: with packets of one word each output serves one input after the other; with two words each output waits for the other
    ok["two inputs, copies to the same two outputs, packets of one word: cycles"] = (2, copies(1))
    ok["  packets of two words"] = ("stuck", copies(2))
    return ok


# ------------------------------------------------------------------------------------------------ 2 the attention phase
def mesh(kind, hop=5, depth=10, cols=COLS, rows=ROWS_, credit=4):
    """Networks of half a die. Entries: list per controller of (plane, row, column, port).
    1x<bits>  one plane, along the row first; the near HBM stack enters from the west and the south, the far one from the north
    2x<bits>  two planes; what enters from the side goes along the row first, what enters from above or below along the column
    trunk     the same two planes, 2,048 bits only in the direction of entry, 512 or 1,024 bits for the rest
    1y<bits>  one plane, along the column first; the far stack enters at the upper end of the columns, the near one at the lower"""
    def ent(plane_w, plane_n):
        mid = (3, 4, 5) if cols == 9 else (3, 4)
        near = [(plane_w, r, 0, 3) for r in range(rows)] + [(plane_n, rows - 1, c, 2) for c in mid]
        return [[e] for e in near + [(plane_n, 0, c, 0) for c in range(cols - 8, cols)]]
    xy, yx = lambda *w: dict(order="xy", w=list(w)), lambda *w: dict(order="yx", w=list(w))      # N, E, S, W, here
    if kind == "trunk":
        return Net(cols, rows, [xy(512, 2048, 512, 512, 2048), yx(2048, 1024, 2048, 1024, 2048)], hop, depth, credit), ent(0, 1)
    b = int(kind[2:])
    if kind[:2] == "1x":
        return Net(cols, rows, [xy(*[b] * 5)], hop, depth, credit), ent(0, 0)
    if kind[:2] == "2x":
        return Net(cols, rows, [xy(*[b] * 5), yx(*[b] * 5)], hop, depth, credit), ent(0, 1)
    side = lambda r, p: [[(0, r, c, p)] for c in range(cols - 8, cols)]
    return Net(cols, rows, [yx(*[b] * 5)], hop, depth, credit), side(rows - 1, 2) + side(0, 0)


def attention(kind, cycles, share=1, hop=5, credit=4, depth=10, oq=4, hbm_lat=100, T=3000, warm=1400, seed=1, seq=False, slots=8, ctrl=CTRL, mix=1, cols=COLS, rows=ROWS_):
    """45 tiles read 4 KiB blocks from 16 controllers through `slots` slots each (RTL: 8) and use a block in `cycles` cycles.
    share: so many neighbouring tiles use the same stream (weights of a matrix product), sent once and copied in the net.
    seq: blocks in address order over the controllers, else at random. mix: blocks that a controller reads at the same time,
    word by word in turn (RTL: 1). oq: packets in the queue of an output. hop: cycles from router to router (one clock: 3),
    credit: cycles until the place of a word that has left is known upstream (one clock: 2); a change of clock adds to both.
    hbm_lat: cycles from the request to the first word of an idle controller (assumed)."""
    net, entries = mesh(kind, hop, depth, cols, rows, credit)
    n_t = net.C * net.R
    # groups of `share` tiles: along a column, then across
    order = [r * net.C + c for c in range(net.C) for r in range(net.R)]
    groups = [order[i:i + share] for i in range(0, n_t, share)]
    gid = np.zeros(n_t, int)
    for i, g in enumerate(groups):
        gid[g] = i
    srcF = {}
    for es in entries:
        for (k, r, c, p) in es:
            srcF[(net.at(k, r, c), p)] = int(net.F[net.at(k, r, c), {0: 2, 1: 3, 2: 0, 3: 1}[p]])   # an entry is as wide as the link that goes on
    s = Sim(net, groups, srcF, seed, oq)
    rng = np.random.default_rng(seed)
    G = len(groups)
    issued = np.zeros(G, int); used = np.zeros(n_t, int); busy = np.zeros(n_t, int); work = np.zeros(n_t, int)
    words = np.zeros((n_t, slots), int); done = np.full((n_t, slots), 1 << 30)
    start = np.zeros((G, slots)); lat = []
    cfree = np.zeros((16, mix)); turn = np.zeros(16, int); off = rng.integers(0, 16, G)
    first = [g[0] for g in groups]
    dist = 25                                      # request: cycles from tile to controller on the narrow request net
    late = {}
    back = 0
    def sink(when, x, g, b, t):
        tile = x % n_t
        np.add.at(words, (tile, b), 1)
        full = words[tile, b] == 16
        done[tile[full], b[full]] = when[full]
        if s.t > warm:
            lat.extend((when[full] - start[gid[tile[full]], b[full]]).tolist())
    for t in range(T):
        # tiles: the next block can start when all its words are there and the one before is finished
        for i in late.pop(t, []):
            used[i] += 1
        sl = used % slots
        go = (busy <= t) & (done[np.arange(n_t), sl] <= t)
        if go.any():
            i = np.nonzero(go)[0]
            busy[i] = t + cycles
            if t >= warm:
                work[i] += np.minimum(cycles, T - t)
            words[i, sl[i]] = 0; done[i, sl[i]] = 1 << 30
            late.setdefault(t + cycles, []).append(i)
        low = np.array([used[g].min() for g in groups]) if share > 1 else used[first]
        while True:                                # free slots ask for the next block, one per stream in turn
            ask = np.nonzero(issued - low < slots)[0]
            if not len(ask):
                break
            for g in ask:
                k = issued[g]
                c = int((off[g] + k) % 16) if seq else int(rng.integers(16))
                b = int(k % slots)
                start[g, b] = t
                m = int(cfree[c].argmin())
                at = max(cfree[c, m], t + dist)
                cfree[c, m] = at + 4096 / ctrl * mix
                e = entries[c][turn[c] % len(entries[c])]; turn[c] += 1
                node = (net.at(*e[:3]), e[3])
                for j in range(16):
                    s.push(node[0], node[1], int(at + hbm_lat + j * 256 / ctrl * mix), int(g), b)
                issued[g] += 1
        s.step(sink)
        if t % 25 == 0 and t > warm:                                   # words that a controller has read and the net has not taken
            back = max(back, max(sum(1 for x in h if x[0] <= t) for h in s.src.values()))
    # a stream shared by tiles counts once at the controllers
    util = work.sum() / (n_t * (T - warm))
    taken = util * n_t * 4096 / cycles
    load = s.busy / T
    bits = load[:, :4] * (2048 / net.F[:, :4])                         # bits per cycle on every link
    hops = (load * 2048 / net.F).sum()                                 # bits per cycle through all routers
    watt = (bits.sum() * TILE * WIRE_PJ + hops * HOP_PJ) * 1e-3        # pJ per ns = mW, here W
    pj = watt * 1e3 / (util * n_t * 4096 * 8 / cycles)
    return dict(watt=round(float(watt), 2), pj_per_bit=round(float(pj), 3), kind=kind, cycles_per_block=cycles, share=share, hop=hop, credit=credit, depth=depth, oq=oq, mix=mix, slots=slots, tile_busy=round(float(util), 3),
                into_tiles_tbs=round(taken / 1e3, 3), from_hbm_tbs=round(taken / share / 1e3, 3),
                hbm_busy=round(taken / share / (16 * ctrl), 3), block_latency=round(float(np.mean(lat))), block_latency_p99=round(float(np.percentile(lat, 99))),
                busiest_link=round(float(load[:, :4].max()), 3), waiting_at_entry_kib=round(back / 4, 1))


def flow_level(kind, cycles, share=1, cols=COLS, rows=ROWS_):
    """The same traffic as a steady flow: which share of the wanted rate the busiest link allows."""
    net, entries = mesh(kind, cols=cols, rows=rows)
    n_t = net.C * net.R
    order = [r * net.C + c for c in range(net.C) for r in range(net.R)]
    groups = [order[i:i + share] for i in range(0, n_t, share)]
    rate = 4096 / cycles
    flows, entry = [], {}
    for es in entries:
        for (k, r, c, p) in es:
            a = net.at(k, r, c)
            f = net.F[a, {0: 2, 1: 3, 2: 0, 3: 1}[p]]
            entry[(a, p)] = entry.get((a, p), 0) + rate * len(groups) / 16 / len(es) * f / 256
            for g in groups:
                flows.append((a, g, rate / 16 / len(es)))
    load = path_loads(net, flows)
    ctrl = rate * len(groups) / 16 / CTRL
    worst = max(load[:, :4].max(), max(entry.values()))
    hops = [abs(r - t // net.C) + abs(c - t % net.C) for es in entries for (k, r, c, p) in es for t in range(n_t)]
    return dict(kind=kind, link=round(float(load[:, :4].max()), 3), entry=round(max(entry.values()), 3), controller=round(ctrl, 3),
                limit=round(min(1, 1 / max(worst, ctrl)), 3), mean_links=round(float(np.mean(hops)), 2))


# ------------------------------------------------------------------------------------------------ 3 traffic
# Whole package: 180 FP8 tiles in four halves of a die, 64 flash channels, 64 HBM controllers.
# Taken from dev7/model/package_model.py (128 requests, 294K tokens): layers, tokens, step, share, weights and cache per step, ring.
# tile_*: cycles of a tile per token and layer, results/attn_performance.json (measured). GLM-4.5 at 131K tokens stands for models with grouped
# queries that read their whole cache in every step (shape: arXiv 2508.06471); 8 requests with 8 tokens each.
MODELS = {
    "MiniMax M4": dict(layers=64, tok=1024, topk=4, hidden=7168, step=130.5, att=.281, fixed=40.9, kv=128 * 64 * 8 * 524288 / 1e9, index=54.4, kv_rate=ATTEND,
                       new_kv=256, direct=8.92, ring=2.78, ring_ch=182, operands=5.64, down=14.7),
    "DeepSeek-V4.1-Flash": dict(layers=40, tok=768, topk=6, hidden=5120, step=26.3, att=.348, fixed=16.4, kv=18.2, index=0, kv_rate=64,
                                new_kv=900 / 40, direct=8.47, ring=2.56, ring_ch=171, operands=0, down=11.8 * .82 / 1),
    "GLM-4.5, 131K, 8 requests": dict(layers=92, tok=64, topk=8, hidden=5120, step=8 * 24.7e3 / (180 * 64), att=1.0, fixed=12.5, kv=8 * 24.7, index=0, kv_rate=64,
                                      new_kv=2048, direct=0, ring=0, ring_ch=0, operands=0, down=0),
}


def flows():
    """TB/s of the package as a mean over a step, and the worst moment of half a die or of one link."""
    rows = {}
    for name, m in MODELS.items():
        step, lay = m["step"], m["step"] / m["layers"]
        groups = max(1, m["tok"] / 128)                                # a tile holds the inputs of 128 tokens
        act = m["tok"] * m["hidden"] * 4.5 / 8 / 1e6                   # MB per layer, FP4 with an 8-bit scale per 16
        some = 1 - .75 ** m["topk"]                                    # share of the tokens with an expert on a given stack
        rows[name] = dict(
            step_ms=round(step, 1), layer_us=round(lay * 1e3), attention_us=round(lay * m["att"] * 1e3),
            kv_mean_tbs=round(m["kv"] / step, 3), index_mean_tbs=round(m["index"] / step, 3), fixed_mean_tbs=round(m["fixed"] / step, 3),
            kv_worst_half_die_tbs=round(45 * m["kv_rate"] / 1e3, 2),
            fixed_worst_half_die_from_hbm_tbs=round(min(1, 1 / (groups / 4)) * 2.88, 2), fixed_worst_half_die_into_tiles_tbs=2.88,
            fixed_between_halves_one_copy_per_die_tbs=round(5.76 / max(1, groups / 2) / 2, 2),
            fixed_between_dies_one_copy_tbs=round(11.52 / groups / 2, 2) if groups > 1 else None,
            weights_direct_tbs=m["direct"], ring_each_way_tbs=m["ring"], ring_worst_channel_gbs=m["ring_ch"],
            operands_mb_per_tile_and_layer=m["operands"], operands_us_at_512_bit=round(m["operands"] / .064, 1),
            activations_mb_per_stack_and_layer=round(act * some, 2), activations_us_at_36_bytes=round(act * some / .036, 1), activations_us_at_64_bytes=round(act * some / .064, 1),
            activations_other_die_mb_per_layer=round(act / 2 * (1 - .5 ** m["topk"]), 2),
            new_kv_gbs=round(m["tok"] * m["layers"] * m["new_kv"] / step / 1e6, 3),
            block_requests_gbs=round((m["kv"] + m["index"] + m["fixed"]) / 4096 * 8 / step * 1e3, 1))
    return rows


def distances():
    """Mean way in mm between blocks of half a die, along x plus along y (plan of fp/draw.py)."""
    tiles = [(AX + (c + .5) * TILE, AY + (r + .5) * TILE) for c in range(COLS) for r in range(ROWS_)]
    strips = [3.94 + (i + .5) * .5184 for i in range(16)]              # y of the channel strips, x 2.02 to 8.13
    m = lambda a, b: float(np.mean([abs(x1 - x2) + abs(y1 - y2) for x1, y1 in a for x2, y2 in b]))
    near, far = [(x, PHY_Y) for x in NEAR], [(x, PHY_Y) for x in FAR]
    south = 8.95 + 1.1                                                 # the near stack goes round the west side to the lower end of the columns
    round_way = float(np.mean([abs(x - 10.5) + south - PHY_Y + abs(AX + (c + 1.5) * TILE - 10.5) + (r + .5) * TILE + 1.1 for c, x in enumerate(NEAR) for r in range(ROWS_)]))
    d = dict(near_to_tiles=m(near, tiles), near_to_tiles_round_the_array=round_way, far_to_tiles=m(far, tiles), tile_to_tile=m(tiles, tiles),
             strip_to_near=m(near, [(5.1, y) for y in strips]), strip_to_far=m(far, [(8.13, y) for y in strips]),
             tile_to_engine=m(tiles, [(8.64, 8.09)]), half_to_half=float(33 - 2 * (AY + 2.5 * TILE)),
             tile_to_other_die=m(tiles, [(25.5, 16.5)]), host_to_near=m([(.5, 16.5)], near), host_to_far=m([(.5, 16.5)], far))
    return {k: round(v, 1) for k, v in d.items()}


def queries_to_the_cache(cache_bytes, rows, outs, shards=16):
    """Work on the cache next to its controllers: queries go to all of them, partial sums of 4 bytes come back. Against moving the cache."""
    sums = rows * outs * 4 * shards
    return dict(cache_mb=round(cache_bytes / 1e6, 2), sums_mb=round(sums / 1e6, 2), ratio=round(sums / cache_bytes, 3))


# ------------------------------------------------------------------------------------------------ 4 wires and area
CTL = 40                                                               # wires of a link besides data: valid, target or tile mask, tag, word, clock, credit (assumed)
A_ROUTER = (4050.27 - 2238.74) / 128 / 5                               # um2 per wire and port: synthesis of a 5-port router, 128 and 256 bits (measured)
# The published router of FlooNoC with copies, 128 and 512 bits, same script: 16.12 um2 per bit for five ports instead of 14.15; 1.75 of them are the resets of its data registers
A_WORD = (821.99 - 383.07) / (4 * 128)                                 # um2 per bit of one more word of queue (measured, 8 against 4 words)
A_RX = 383.07 / 129                                                    # um2 per wire of a mesochronous receiver with 4 words (measured)
A_GRAY = 821.99 / 128                                                  # um2 per wire of a FIFO with Gray pointers, 8 words, 3 registers (measured)
TILE_MM2, DENS = 1.2782, .6                                            # tile of the plan; share of an area that cells fill (assumed)


def wires(kind, depth=10, oq=4):
    """Wires over one tile, share of the usable tracks of M6 (east-west) and M7 (north-south), area of the routers of a tile."""
    planes = mesh("1x64")[0].planes if kind == "control 64" else mesh(kind)[0].planes
    ew = ns = switch = queues = bits = 0
    for p in planes:
        n, e, s, x, _ = p["w"]
        ew += e + x + 2 * CTL
        ns += n + s + 2 * CTL
        bits += n + e + s + x + 4 * CTL
        wide = max(n, e, s, x)
        switch += 5 * (wide + CTL) * A_ROUTER                          # with two words per input and per output
        queues += (n + e + s + x + 4 * CTL) * (depth - 2) * A_WORD
        if wide >= 1024:                                               # blocks of 256-byte words need room at the outputs, messages do not
            queues += 5 * (wide + CTL) * max(0, oq * 2048 // wide - 2) * A_WORD
    mm2 = (switch + queues) / DENS / 1e6
    return dict(kind=kind, wires_ew=ew, wires_ns=ns, m6=round(ew / (TILE * M6), 3), m7=round(ns / (TILE * M7), 3), mm2_per_tile=round(mm2, 3), of_tile=round(mm2 / TILE_MM2, 3),
                mm2_per_die=round(90 * mm2, 1), crossing_4_words_um2=round(bits * A_RX), crossing_gray_8_words_um2=round(bits * A_GRAY))


def other_structures():
    """Structures without a cycle model, for half a die at the full intake of its 45 tiles."""
    want, bus, w = 45 * TILE_IN, 2048 + CTL, COLS * TILE
    out = dict(want_tbs=want / 1e3)
    out["switch 16 x 45, a private link of 512 bit per tile"] = dict(
        tracks_m7_top_row=round(5 * (512 + CTL) / (TILE * M7), 3), switch_wires=16 * bus, channel_mm=round(16 * bus / M6, 2), channel_mm2=round(16 * bus / M6 * w, 1), link_load=1.0)
    out["the same with 2,048 bit per tile"] = dict(tracks_m7_top_row=round(5 * bus / (TILE * M7), 3), switch_wires=16 * bus, channel_mm=round(16 * bus / M6, 2), link_load=.25)
    # ring, uniform traffic: the mean way is a quarter of the stops, so all links together carry 8 links' worth whatever the number of stops is
    out["ring of 2,048 bit, both ways"] = dict(most_tbs=8 * 256 / 1e3, of_wanted=round(8 * 256 / want, 2), rings_needed_at_80_percent=math.ceil(want / (8 * 256 * .8)), mean_stops=round((45 + 16) / 4, 1))
    out["matrix weights for 2 and 4 tiles at once"] = dict(from_hbm_tbs=[want / 2e3, want / 4e3], without_copies_in_the_net_tbs=want / 1e3)
    return out


def passages():
    """Wires that must pass the two narrow places of the plan, per half die. Share of the usable tracks if every one is used."""
    out = {}
    for ring in (1536, 2048):
        link, k = 2 * (ring + CTL), 2048 + CTL                         # a ring link has both directions
        side = 2 * 2 * (512 + CTL)                                     # writes, sums, activations: two links both ways
        # a: line above the FP4 block, y 3.94, from x 2.02 to the array: 16 ring links go up, 8 links of the near stack come down
        # b: line x = 11.9 left of the array, y 2.5 to 16.5 without the 5.65 mm of the array: 8 ring links to the far stack, 8 links of the near one
        a, b = 16 * link + 8 * k + side, 8 * link + 8 * k + side
        out[f"ring links of 2 x {ring} bit"] = dict(
            load_at_1_ghz=round(182 / (ring / 8), 2), gbs_at_824_mhz=round(ring / 8 * .824), above_fp4_wires=a, above_fp4_mm=round(a / M7, 2), above_fp4_of_9_88_mm=round(a / M7 / 9.88, 2),
            above_fp4_of_11_88_mm=round(a / M7 / 11.88, 2), left_of_array_wires=b, left_of_array_mm=round(b / M6, 2), left_of_array_of_8_35_mm=round(b / M6 / 8.35, 2),
            channel_above_array_mm=round(8 * link / M6 / .8, 1), channel_below_array_mm=round((8 * k + side) / M6 / .8, 1))
    out["trunk between the halves, 4 links of 2,048 bit each way"] = dict(wires=8 * (2048 + CTL), mm=round(8 * (2048 + CTL) / M7, 2), tbs_each_way=round(4 * .256, 2))
    out["other die: UCIe modules of 188 GB/s each way"] = {n: dict(tbs=round(n * .188, 2), mm_of_edge=round(n * .3888, 1)) for n in (4, 6, 8)}
    return out


def power():
    """Mean and worst power of the big flows of a die, wires with their registers (measured 0.0277 pJ per bit and mm)."""
    pj, d = .0277, distances()
    ring = (d["strip_to_near"] + d["strip_to_far"]) / 2
    f = lambda tbs, mm: round(tbs * 8 * mm * pj, 1)                    # TB/s x bits x mm x pJ = W
    return dict(ring_mean_w=f(2.78 / 2 * 2, ring), ring_worst_w=f(32 * .182, ring), hbf_to_strips_worst_w=f(6.144, 4.5), near_to_array_worst_w=f(1.44 * 2, d["near_to_tiles_round_the_array"] - 5))


# ------------------------------------------------------------------------------------------------ 5 clock crossings
def meso(depth, start, swing, read_ps=258, n=400, phases=400, seed=1):
    """Two clocks of the same period (1,000 ps) and any phase. Every cycle a word is written; reading starts `start` registers after the
    first write was seen. swing: how far the phase then moves, peak to peak, in ps. Smallest margins in ps, mean time in the FIFO in cycles."""
    phi = np.random.default_rng(seed).random(phases) * 1000
    k = np.arange(n)
    lo = hi = 1e9; wait = []
    for sign in (1, -1):
        d = sign * swing * .5 * (1 - np.cos(2 * np.pi * k / n))        # starts at 0, reaches the whole swing, comes back
        r = (np.ceil((phi + 20) / 1000) + start)[:, None] * 1000 + k * 1000 + d                       # word k is read here
        w = phi[:, None] + k * 1000                                    # and was written here
        lo, hi = min(lo, float((r - w).min() - read_ps)), min(hi, float((w + depth * 1000 - r).min()))
        wait.append(float((r - w).mean()) / 1000)
    return lo, hi, float(np.mean(wait))


def gray(depth, sync, link, eps, n=2500, phase=.3):
    """FIFO with Gray pointers through `sync` registers; `link` cycles of wire for data and pointers each way; the reader is slower by eps."""
    tr, wt, rt = 1.0 + eps, [], []                                     # times of writes and reads, period of the writer 1
    i = j = a = b = 0
    seen_w, seen_r, lat = [0] * sync, [0] * sync, 0.0                  # what an edge sees was sampled `sync` edges before
    while len(rt) < n:
        t1, t2 = float(i), phase + j * tr
        if t1 <= t2:                                                   # writer's edge
            if len(wt) - seen_r[-1] < depth:
                wt.append(t1)
            while b < len(rt) and rt[b] + link < t1:
                b += 1
            seen_r = [b] + seen_r[:-1]
            i += 1
        else:
            if seen_w[-1] > len(rt):
                lat += t2 - wt[len(rt)]
                rt.append(t2)
            while a < len(wt) and wt[a] + link < t2:
                a += 1
            seen_w = [a] + seen_w[:-1]
            j += 1
    return len(rt) / (rt[-1] - rt[0]) * max(1.0, tr), lat / len(rt)


PS_MM = (1036.8 - 576.4) / .6                                          # delay of a wire: strips of 1 mm and 0.4 mm in 7 nm (measured)
TREE = 725                                                             # ps, clock tree of a hard tile of two levels (measured)
DRIFT = .1                                                             # each branch of a clock may get 10 % slower or faster after the start (assumed)


def clocks():
    out = {}
    for d, st in ((3, 2), (4, 2), (5, 2), (8, 2), (8, 3)):
        s = 0
        while s < 4000 and min(meso(d, st, s + 20)[:2]) >= 0:
            s += 20
        lo, hi, wait = meso(d, st, 0)
        out[f"same source, any phase: {d} words, start after {st}"] = dict(margin_early_ps=round(lo), margin_late_ps=round(hi), swing_allowed_ps=s, cycles=round(wait, 2))
    for d, sy, link in ((4, 2, 0), (8, 2, 0), (8, 3, 0), (8, 2, 1), (8, 3, 1), (16, 3, 1)):
        r = [gray(d, sy, link, e, phase=p) for e in (0, .003) for p in (.05, .5, .95)]
        out[f"Gray pointers: {d} words, {sy} registers, {link} cycle of link"] = dict(rate=round(min(x[0] for x in r), 3), cycles=round(float(np.mean([x[1] for x in r])), 2))
    way = 13 + 16.5
    out["one tree for the die"] = dict(ps_per_mm=round(PS_MM), centre_to_corner_mm=way, cycles_deep=round(way * PS_MM / 1000, 1), ps_if_two_branches_differ_by_5_percent=round(.05 * way * PS_MM))
    # neighbours whose trunks split: twice the tile's tree and the trunk that they do not share, each branch moves by DRIFT up or down
    pitch = 1.23                                                       # mm, tile with its router
    out["phase swing of two neighbours, ps"] = {f"{mm:.2f} mm of trunk not shared": round(2 * DRIFT * (2 * TREE + mm * PS_MM)) for mm in (pitch, 5 * pitch, 16)}
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    path = args.pop(0) if args and args[0].endswith(".json") else None
    parts = args or ["check", "flows", "nets", "wires", "clock"]
    show = lambda d: print("   ", ", ".join(f"{k} {v}" for k, v in d.items()), flush=True)
    each = lambda d: [print("   ", k, v) for k, v in d.items()]
    if "check" in parts:
        OUT["check"] = hand_checks()
        print("cases solved by hand (hand, model)")
        for k, v in OUT["check"].items():
            print(f"  {k}: {v[0]}  {v[1]}")
    if "flows" in parts:
        OUT["flows"] = flows(); OUT["distances_mm"] = distances(); OUT["power_per_die"] = power()
        OUT["queries_to_the_cache"] = {
            "M4, a token and layer: 128 blocks, 128 heads, 192 sums and the weight": queries_to_the_cache(128 * 4096, 128, 193),
            "GLM-4.5 at 131K tokens, a request and layer: 8 tokens, 96 heads, 128 sums and the weight": queries_to_the_cache(131072 * 2048, 768, 129)}
        print("traffic"); each(OUT["flows"])
        print("mean ways, mm"); show(OUT["distances_mm"])
        print("power of the big flows of a die, W"); show(OUT["power_per_die"])
        print("moving the queries to the cache instead"); each(OUT["queries_to_the_cache"])
    if "nets" in parts:
        print("attention phase of half a die, 45 tiles, 16 controllers")
        OUT["nets"] = []
        # M4: blocks of the cache at random, 112 cycles each. dense: one after the other, 64 cycles. weights: every stream for two or four tiles
        cases = {"M4": (112, 1, False), "dense": (64, 1, True), "weights x2": (64, 2, True), "weights x4": (64, 4, True)}
        def run(kind, nm, **kw):
            c, sh, sq = cases[nm]
            size = {k: kw[k] for k in ("cols", "rows") if k in kw}
            f = flow_level(kind, c, sh, **size)
            r = attention(kind, c, sh, seq=sq, **kw)
            r.update(case=nm, flow_limit=f["limit"], flow_link=f["link"], flow_entry=f["entry"], links=f["mean_links"], **size)
            OUT["nets"].append(r)
            show({k: r[k] for k in ("kind", "case", "flow_link", "flow_entry", "tile_busy", "into_tiles_tbs", "from_hbm_tbs", "hbm_busy", "block_latency",
                                    "block_latency_p99", "busiest_link", "waiting_at_entry_kib", "watt", "pj_per_bit")} | {k: r[k] for k in kw})
        for kind, names in (("1x2048", ("M4", "dense")), ("2x1024", ("M4", "dense")), ("trunk", ("M4", "dense")), ("2x2048", ("dense",)),
                            ("1y1024", ("M4", "dense")), ("1y2048", ("M4", "dense", "weights x2"))):
            for nm in names:
                run(kind, nm)
        print("  chosen net: one clock; same source, any phase, short queues; one more cycle in the router, two depths; own clocks with Gray pointers, two depths; 8 x 6 tiles")
        for kw in (dict(hop=3, credit=2, depth=8), dict(depth=4), dict(hop=6), dict(hop=6, depth=12), dict(hop=7, credit=6), dict(hop=7, credit=6, depth=16), dict(cols=8, rows=6)):
            run("1y2048", "dense", **kw)
    if "wires" in parts:
        OUT["wires"] = [wires(k) for k in ("1x512", "1y1024", "1y2048", "2x1024", "trunk", "2x2048", "control 64")]
        OUT["other"], OUT["passages"] = other_structures(), passages()
        OUT["queue_depth"] = {k: dict(words=d, mm2_per_die=wires("1y2048", d)["mm2_per_die"]) for k, d in (("one clock", 8), ("same source, any phase", 10), ("own clocks", 16))}
        print("wires over a tile, routers of a tile"); [show(r) for r in OUT["wires"]]
        print("routers of the wide net with the queues that each clock scheme needs"); show(OUT["queue_depth"])
        print("other structures"); each(OUT["other"])
        print("narrow places of the plan"); each(OUT["passages"])
    if "clock" in parts:
        OUT["clocks"] = clocks()
        print("clock crossings"); each(OUT["clocks"])
    OUT["seconds"] = [round(time.time() - T0, 1), round(time.process_time(), 1)]
    print("seconds, wall and processor", OUT["seconds"])
    if path:
        json.dump(OUT, open(path, "w"), indent=1)
