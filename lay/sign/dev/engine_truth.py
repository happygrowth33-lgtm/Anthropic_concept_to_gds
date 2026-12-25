#!/usr/bin/env python3
"""The engine same against the full truth: random networks of 12 inputs, rich in exclusive ors; the second one nests them in another order, multiplies some out and has a
fault now and then. Truth: all 4,096 input values. engine_truth.py <networks> <seed>"""
import random, subprocess, sys, tempfile
n, seed = int(sys.argv[1]), int(sys.argv[2]); rnd = random.Random(seed); tmp = tempfile.mkdtemp(); I = 12; FULL = (1 << (1 << I)) - 1; SAME = sys.argv[3]
TRUTH = [sum(((v >> i) & 1) << v for v in range(1 << I)) for i in range(I)]
OPS = {"xor": ("01 1\n10 1", lambda a, b: a ^ b), "xnor": ("00 1\n11 1", lambda a, b: a ^ b ^ FULL), "and": ("11 1", lambda a, b: a & b), "or": ("1- 1\n-1 1", lambda a, b: a | b), "nand": ("11 0", lambda a, b: a & b ^ FULL), "andn": ("10 1", lambda a, b: a & ~b & FULL)}


class Net:
    def __init__(s): s.t = [(f"i{k}", None, None, None) for k in range(I)]; s.v = list(TRUTH)
    def add(s, op, a, b): s.t.append((f"n{len(s.t)}", op, a, b)); s.v.append(OPS[op][1](s.v[a], s.v[b])); return len(s.t) - 1
    def write(s, f, outs):
        l = [".model m", ".inputs " + " ".join(f"i{k}" for k in range(I)), ".outputs " + " ".join(f"o{k}" for k in range(len(outs)))]
        for name, op, a, b in s.t[I:]: l += [f".names {s.t[a][0]} {s.t[b][0]} {name}", OPS[op][0]]
        for k, o in enumerate(outs): l += [f".names {s.t[o][0]} o{k}", "1 1"]
        open(f, "w").write("\n".join(l + [".end"]) + "\n")


def tree(net, leaves):                                                # exclusive or of many, nested at random
    w = list(leaves); rnd.shuffle(w)
    while len(w) > 1: a, b = w.pop(rnd.randrange(len(w))), w.pop(rnd.randrange(len(w))); w.append(net.add("xor", a, b))
    return w[0]


total = dict(same=0, differ=0, open=0); wrong = 0; ways = [0, 0, 0, 0]
for k in range(n):
    a, b, at = Net(), Net(), {i: i for i in range(I)}; big = rnd.choice((4, 9, 24, 40)); fault = rnd.random() < 0.6; pool = list(range(I)); where = rnd.randrange(1, 40)
    for step in range(40):
        what = rnd.random(); bad = fault and step == where
        if what < 0.45:                                               # a long exclusive or; in b nested differently, sometimes with one leaf more or less
            w = [rnd.choice(pool) for _ in range(rnd.randrange(2, big))]; x = tree(a, w); y = [at[i] for i in w]
            if bad: y.append(at[rnd.choice(pool)]) if rnd.random() < 0.5 or len(y) < 3 else y.pop()
            y = tree(b, y)
        elif what < 0.6:                                              # and over a sum: in b multiplied out
            s, w = rnd.choice(pool), [rnd.choice(pool) for _ in range(rnd.randrange(2, 5))]; x = a.add("and", s, tree(a, w)); y = tree(b, [b.add("and", at[s], at[i]) for i in w] + ([at[rnd.choice(pool)]] if bad else []))
        else:
            op = rnd.choice(("and", "or", "nand", "andn", "xnor")); i, j = rnd.choice(pool), rnd.choice(pool); x = a.add(op, i, j); y = b.add(rnd.choice(list(OPS)) if bad else op, at[i], at[j])
        at[x] = y; pool.append(x)
    outs = rnd.sample(pool[I:], 24); a.write(f"{tmp}/a.blif", outs); b.write(f"{tmp}/b.blif", [at[o] for o in outs])
    r = subprocess.run([SAME, f"{tmp}/a.blif", f"{tmp}/b.blif", f"{tmp}/r.txt", "20", "1"], capture_output=True, text=True); w = {l.split()[1]: l.split()[0] for l in open(f"{tmp}/r.txt") if l.split()[0] != "same"}
    for i, m in enumerate(__import__("re").search(r"\((\d+) the same place, (\d+) with exclusive ors in order, (\d+) and (\d+) by", r.stdout).groups()): ways[i] += int(m)
    for i, o in enumerate(outs):
        truth = a.v[o] == b.v[at[o]]; said = w.get(f"o{i}", "same"); total[said] += 1
        if said != "open" and (said == "same") != truth: wrong += 1; print("WRONG", k, i, said, truth)
print(f"{n} pairs of networks, {total}, proved by {ways} (same place, exclusive ors in order, two kinds of diagrams): {wrong} wrong")
