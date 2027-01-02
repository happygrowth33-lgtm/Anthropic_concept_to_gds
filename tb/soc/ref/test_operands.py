"""Operands of a matrix: requests, group numbers, row codes and delivery, written from sections 5.2 to 5.5, 6.4 and 7 of soc.md and decision D16 (row code and set of a row come from the row itself), not from the reference.

  python tb/soc/ref/test_operands.py [own | planted | tables]          env NUMBER (old: group number without the tag, as it was before decision D26)

own (default): small matrices on the chip (two dies, 64 tiles each), own = 0 and 1, one line of 1 to 128 beats, N = 1 to 32, common and own inputs of the shares. The ports count the members of a group, read once and send to the
mask; the requests come in random order. In the end every row of every tile at work must hold the line of its token, whole and once. Then the requests of soc_ref.ask_matrix are compared field by field.
tables: pairs of records of the product tables that may be open at the same time and use one group number at one port for two different places: the count would mix them.
Planted: row code from the line, set of row 0 for all rows, N members instead of 2 N, bank turned round."""
import os
import random
import sys
from pathlib import Path
from types import MethodType, SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import shares as S  # noqa: E402

LOW, HALF, VT, DIE = 2, 1, 3, 1                                         # T = {set 4, die 1, vector tile 3, half 1, low 2}
TILE_Y = ((1, 2, 3, 4), (8, 9, 10, 11))


def token(own, d, s, r):
    """section 7: own = 0: T = {s, r[6:0]};  own = 1: T = {s[2:0], r[6], d, r[5:0]}"""
    return s << 7 | r if not own else (s & 7) << 8 | (r >> 6) << 7 | d << 6 | r & 63


def line(T): return T >> 3 << 2 | T & 3                                 # v = {T[10:3], T[1:0]}
def code(r): return (r >> 2 & 1) << 6 | r >> 3 << 2 | r & 3            # {half, r[6:3], r[1:0]}
def row(c): return (c >> 2 & 15) << 3 | (c >> 6) << 2 | c & 3


OLD = os.environ.get("NUMBER") == "old"


def number(f, piece, set_, ln):
    """group number, 15 bits: {1, piece + 1 (2), tag[1:0], set 4, line 6} since decision D26; before that {11, bank, set 4, piece 2, line 6}, which two records can share"""
    if OLD: return 3 << 13 | f["bank"] << 12 | set_ << 8 | piece << 6 | ln
    assert piece < 3, "a line in more than three blocks"
    return 1 << 14 | piece + 1 << 12 | (f["tag"] & 3) << 10 | set_ << 6 | ln


def asks(f, d, h, c, p, wrong=""):
    """requests of one tile for the operands of a record: dicts, or nothing for a tile without work"""
    gx, gy = 1 << f["gx"], 1 << f["gy"]
    N, mi, gn = gx * gy, c % gx + gx * (p % gy), c // gx + 8 // gx * (p // gy)
    s, beats = f["sfirst"] + gn, f["beats1"] + 1
    if s < 0 or s > f["slast"]: return None
    fs = h * N + mi if f["own"] else (2 * d + h) * N + mi
    lay = 0 if beats == 1 else 1 if beats == 2 else 2
    xm = sum(2 << k for k in range(8) if k // gx == c // gx)            # all tiles with this set: the same rectangle in both halves
    ym = sum(1 << TILE_Y[k][q] for k in (0, 1) for q in range(4) if q // gy == p // gy)
    out = []
    for r in range(0, 128, 4 >> lay):                                   # a word holds four, two or one row
        T = token(f["own"], d, s, r)
        u = f["xbase"] + line(T) * f["xstep"] + fs * f["xshare"]
        first, last, piece = u >> 2, u + (beats if lay == 2 else 4) - 1 >> 2, 0
        w = first
        while w <= last:
            e = min(last, w | 15)                                       # words of one field lie in one block of 4 KiB
            rc = code(r) if wrong != "row code from the line" else (T >> 2 & 1) << 6 | line(T) & 63
            st = T >> 7 if wrong != "set of row 0" else token(f["own"], d, s, 0) >> 7
            alone = f["xshare"] != 0
            out.append(dict(port=(d, T >> 2 & 1, int(S.port(S.CHIP, w >> 4))), word=int(S.place(S.CHIP, w >> 4)) << 4 | w & 15, words=e - w + 1,
                            place=(w - first) * 4 | rc << 7 | (f["bank"] ^ (wrong == "bank turned round")) << 14 | lay << 15,
                            members=0 if alone else 2 * N if wrong != "N members" else N, gidx=0 if alone else number(f, piece, st, line(T) & 63),
                            xm=2 << c if alone else xm, ym=1 << TILE_Y[h][p] if alone else ym))
            w, piece = e + 1, piece + 1
    return out


def play(f, fields, seed):
    """fields: {(d, h, c, p): requests}: the ports count, read and send; -> [texts]"""
    r, out, count, got = random.Random(seed), [], {}, {}
    wait = {t: list(a) for t, a in fields.items()}
    for a in wait.values(): r.shuffle(a)
    todo = [t for t, a in wait.items() for _ in a]
    r.shuffle(todo)
    beats = f["beats1"] + 1
    lay = 0 if beats == 1 else 1 if beats == 2 else 2
    opened = {t: {} for t in fields}
    for t in todo:
        q = wait[t].pop()
        opened[t].setdefault((q["port"], q["place"]), 0)
        opened[t][q["port"], q["place"]] += 1
        k = (q["port"], q["gidx"])
        if q["members"]:
            n, first = count.get(k, (0, q))
            if any(first[x] != q[x] for x in ("word", "words", "place", "xm", "ym", "members")): out.append(f"group {q['gidx']:x} at port {q['port']}: two different requests, words {first['word']} and {q['word']}")
            count[k] = (n + 1, first)
            if n + 1 < q["members"]: continue
            del count[k]
        d, half, port = q["port"]
        for g in fields:                                                # copies of every word to the mask
            if g[0] != d or not q["xm"] >> g[2] + 1 & 1 or not q["ym"] >> TILE_Y[g[1]][g[3]] & 1: continue
            for i in range(q["words"]):
                w, rc = (q["place"] & 127) + (4 * i if lay == 2 else 0), (q["place"] >> 7 & 127) + (0 if lay == 2 else i * (4 >> lay))
                unit = (q["word"] + i, port, half)
                for x in range(4 >> lay): got.setdefault((g, row(rc + x), w), []).append((unit, x))
    if count: out.append(f"{len(count)} groups never complete: their tiles wait for ever")
    for (d, h, c, p), a in fields.items():
        gx, gy = 1 << f["gx"], 1 << f["gy"]
        s, N = f["sfirst"] + c // gx + 8 // gx * (p // gy), gx * gy
        fs = (h * N if f["own"] else (2 * d + h) * N) + c % gx + gx * (p % gy)
        for r_ in range(128):
            T = token(f["own"], d, s, r_)
            u = f["xbase"] + line(T) * f["xstep"] + fs * f["xshare"]
            for w in range(0, beats, 4) if lay == 2 else (0,):
                x = u + w >> 2
                want = ((int(S.place(S.CHIP, x >> 4)) << 4 | x & 15, int(S.port(S.CHIP, x >> 4)), T >> 2 & 1), 0 if lay == 2 else (u & 3) >> lay)
                have = got.pop(((d, h, c, p), r_, w), [])
                if have != [want]: out.append(f"tile {(d, h, c, p)}, row {r_}, beat {w}: {len(have)} words instead of one" if len(have) != 1 else f"tile {(d, h, c, p)}, row {r_}, beat {w}: another line")
    if got: out.append(f"{len(got)} words for rows or beats that nobody needs")
    return out


def his(ref, die, f, d, h, c, p):
    """the requests of the reference for the operands of the same record and tile"""
    gx, gy = 1 << f["gx"], 1 << f["gy"]
    mi, s = c % gx + gx * (p % gy), f["sfirst"] + c // gx + 8 // gx * (p // gy)
    import numpy as np
    if s < 0 or s > f["slast"]: return None
    T = np.array([token(f["own"], d, s, r) for r in range(128)])
    o = NS(z=die, trace=True, at=(d, c + 1, TILE_Y[h][p]), tr=NS(ask=[]), m=NS(get=lambda *a: np.zeros(1, np.uint8)))
    o.ask = MethodType(ref.Play.ask, o)
    fs = (h if f["own"] else 2 * d + h) * gx * gy + mi
    ref.Play.ask_matrix(o, NS(d=d, x=c + 1, y=TILE_Y[h][p]), f, h, c, p, mi, fs, T)
    return [dict(port=q.port, word=q.word, words=q.words, place=q.place, members=q.members, gidx=q.gidx, xm=q.xm, ym=q.ym) for q in o.tr.ask if q.kind == "OPR"]


def record(own, gx, gy, beats, share, bank=0, slast=None, tag=1):
    step = 1 if beats == 1 else 2 if beats == 2 else -(-beats // 4) * 4
    n = 2 * (1 << gx + gy)
    line_ = step * (n if own else 2 * n) if share else step
    rects = 32 >> gx + gy                                               # one or two of them have a set to work on
    return dict(gx=gx, gy=gy, own=own, beats1=beats - 1, outs=32, sfirst=0, slast=min(rects - 1, 1 if beats < 20 and rects > 16 else 0) if slast is None else slast, xbase=64 * 1000 + (0 if step < 4 else 4 * 13), xstep=line_ if line_ < 4 or line_ % 4 == 0 else -(-line_ // 4) * 4,
                xshare=step if share else 0, bank=bank, base=64 * 9000, bstep=1, tag=tag, keep=0)


TILES = [(d, h, c, p) for d in (0, 1) for h in (0, 1) for c in range(8) for p in range(4)]


def planted():
    """faults in the requests that the ports have to show; -> how many they do not show"""
    bad = 0
    # the set of row 0 does harm only where rows r and r + 64 lie at one port, for example with 56 beats
    for wrong, beats in (("row code from the line", 3), ("set of row 0", 56), ("N members", 3), ("bank turned round", 3)):
        f = record(1, 0, 0, beats, 0)
        text = play(f, {t: a for t in TILES if (a := asks(f, *t, wrong))}, 3) if wrong != "bank turned round" else ["the place names the other bank"] * (asks(f, 0, 0, 0, 0, wrong)[0]["place"] >> 14 & 1 != f["bank"])
        both = play(f, {t: a for t in TILES if (a := asks(f, *t, wrong))}, 3)
        print(f"       planted, {wrong}: {'found, ' + text[0] if text else 'NOT FOUND'}")
        bad += not text
    return bad


def own():
    import soc_ref
    die = next(x for x in (soc_ref.U.Die(n) for n in ("chip",)))
    bad = n = 0
    for w in (1, 0):
        for gx, gy, some in ((0, 0, (1, 2, 3, 20)), (1, 0, (1, 5)), (2, 1, (2, 16)), (3, 2, (1, 4)), (0, 0, (128,) * w)):
            for beats in some:
                for share in (0, 1):
                    if share and beats < 3: continue                    # inputs of a share are whole words
                    f = record(w, gx, gy, beats, share)
                    mine = {t: a for t in TILES if (a := asks(f, *t))}
                    text = play(f, mine, 7 * beats + gx)
                    key = lambda a: sorted((tuple(q[k] for k in ("port", "word", "words", "place", "members", "gidx", "xm", "ym")) for q in a))
                    diff = [t for t in TILES if key(his(soc_ref, die, f, *t) or []) != key(mine.get(t, []))]
                    n += 1
                    bad += bool(text or diff)
                    name = f"own {w}, N {1 << gx + gy:2d}, {beats:3d} beats, {'own inputs' if share else 'group reads'}"
                    if not text and not diff: print(f"same   {name}: {sum(map(len, mine.values()))} requests of {len(mine)} tiles", flush=True)
                    if text: print(f"FAILS  {name}: written from the text: {len(text)} objections, first: {text[0]}", flush=True)
                    if diff:
                        t = diff[0]
                        a, b = key(his(soc_ref, die, f, *t) or []), key(mine.get(t, []))
                        other = [x for x in a if x not in b][:1]
                        play_his = play(f, {t: x for t in TILES if (x := his(soc_ref, die, f, *t))}, 5)
                        print(f"OTHER  {name}: requests of the reference differ in {len(diff)} of {len(mine)} tiles, first {t}: {other}; played: {play_his[0] if play_his else 'every row gets its line, only the numbers differ'}", flush=True)
    bad += planted()
    print(f"{'PASS' if not bad else 'FAIL'}: {n} shapes on two dies")
    return bad > 0


def before(t, z):
    """for every record the set of records (as bits) that have ended on all nodes before it can begin anywhere: those that its counters need"""
    adds, done = {}, []
    size = lambda e: bin(e["xm"]).count("1") * bin(e["ym"]).count("1") * (z.D if e["f"].get("add_far", 0) == 2 else 1)
    for i, e in enumerate(t.entries):
        need = 0
        for c, v in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
            left = e["f"].get(v, 0)
            if not e["f"].get(c, 0): continue
            for j, n in adds.get(e["f"][c], []):                        # in the order of the table; the sums stay far below 2^16 in the first layers
                if left <= 0: break
                left -= n
                need |= 1 << j | done[j]
        done.append(need)
        adds.setdefault(e["f"].get("add_cnt", 0), []).append((i, e["f"].get("add_val", 0) * size(e)))
    return done


def tables():
    import mkchip
    bad = 0
    for model, context in (("deepseek-v4.1-flash", 114400), ("minimax-m4", 94144)):
        for waves in map(int, os.environ.get("WAVES", "1,2").split(",")):
            t = mkchip.make(model, context, waves, int(os.environ.get("LAYERS", 0)) or None)
            last, hits, seen, looked, free, n = [], [], set(), 0, 0, 0
            ended = before(t, t.die)
            memo = {}
            for i, e in enumerate(t.entries):
                if not e["kind"].startswith("tile"): continue
                f = dict(dict.fromkeys(("sfirst", "xshare", "own", "keep", "bank"), 0), **e["f"])
                now = dict(f=f, i=i, n=n) if e["kind"] == "tile_mat" and not f["keep"] and f["xshare"] == 0 else {}
                for a in last:                                          # a tile has at most four records: three before this one may still be open at another tile
                    if not now or not a or a["f"]["bank"] != f["bank"]: continue
                    looked += 1
                    if ended[i] >> a["i"] & 1: continue                 # this record waits for the end of the other one
                    free += 1
                    g = a["f"]
                    shape = lambda f: tuple(f[k] for k in ("gx", "gy", "sfirst", "slast", "own", "beats1", "xstep"))
                    key = (shape(g), shape(f), g["xbase"] % 65536, f["xbase"] % 65536, a["f"]["tag"] - f["tag"] & 3)
                    if key not in seen:
                        seen.add(key)
                        one, two = {}, []
                        for d, h, c, p in TILES:
                            if d == 0:
                                for q in asks(g, d, h, c, p) or []: one.setdefault((q["port"], q["gidx"]), {})[h, c, p] = q["word"], q["words"]
                        for d, h, c, p in TILES:
                            if d == 0:
                                for q in asks(f, d, h, c, p) or []:
                                    x = one.get((q["port"], q["gidx"]), {})
                                    if x and (h, c, p) not in x and next(iter(x.values())) != (q["word"], q["words"]): two.append(((h, c, p), next(iter(x)), q["port"], q["gidx"], next(iter(x.values()))[0], q["word"]))
                        memo[key] = two
                    if memo[key]: hits.append((a["i"], i, *memo[key][0], len(memo[key])))
                last = (last + [now])[-3:]
                n += 1
            bad += bool(hits)
            print(f"{model}, {context} tokens, {waves} waves: {looked} pairs of matrix records with one bank at most three tile records apart, {free} of them without order, {len(seen)} different; in {len(hits)} pairs a group number at one port means two places", flush=True)
            for a, b, x, y, port, gidx, w, u, k in hits[:3]:
                fa, fb = t.entries[a]["f"], t.entries[b]["f"]
                show = lambda f: f"N {1 << f['gx'] + f['gy']}, sets {f.get('sfirst', 0)} to {f['slast']}, {f['beats1'] + 1} beats, bank {f.get('bank', 0)}, waits for {f['wait_val']} at {f['wait_cnt']}"
                print(f"   records {a} ({show(fa)}) and {b} ({show(fb)}), layer {t.entries[a]['layer']}: tile {x} asks at port {port} for word {u} with group {gidx:x}, tile {y} for word {w}; {k} such requests")
    print("PASS" if not bad else f"FAIL: {bad} tables")
    return bad > 0


if __name__ == "__main__": raise SystemExit({"own": own, "planted": planted, "tables": tables}[sys.argv[1] if len(sys.argv) > 1 else "own"]())
