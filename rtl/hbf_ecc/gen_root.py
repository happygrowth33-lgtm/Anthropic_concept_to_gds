#!/usr/bin/env python3
"""Root search of bch_dec (stage 8) as plain XOR networks with short wires, written to bch_root.sv.

  python rtl/hbf_ecc/gen_root.py           write bch_root.sv
  python rtl/hbf_ecc/gen_root.py --check   exit 1 if bch_root.sv is not what this script writes
  (two minutes: the chains are planned by a local search)

Position k (0..571) is a root when Lambda(b^k) = 0, b = a^-1. The old search shared tables over
all 572 positions; every table net then ran over the whole block and the layout could not be
routed. Here every value is built from values at nearby positions.

The 10-bit value Lambda(b^k) is tested in the basis D15: coordinate j is c_j(y) = Tr(b^(15j) y),
j = 0..9 (b^15 has degree 10, so the c_j are independent and Lambda(b^k) = 0 exactly when all ten
coordinates are 0). In this basis

  c_j(Lambda(b^k)) = U_j(k) + w(k+3j) + v3(k+5j) + v6(2k+5j) + l0_j
    U(k)   = Lambda_1 b^k + Lambda_2 b^2k + Lambda_4 b^4k   (10 bits, its coordinates)
    w(m)   = Tr(Lambda_5 b^5m)        one bit per index, period 1023
    v3(m)  = Tr(Lambda_3 b^3m)        one bit per index, period 341
    v6(m)  = Tr(Lambda_6 b^3m)        one bit per index, period 341
    l0_j   = Tr(b^(15j) Lambda_0)

Every sequence obeys three-term rules s(k) = s(k+o1) + s(k+o2), from the trinomials 1 + x^a + x^b
that vanish at a (U: a, a^2, a^4), a^5 (w) and a^3 (v3, v6). A few start values per sequence are
XOR forms of the bits of Lambda, made with shared sums; every other value is one XOR of two values
nearby.

Lambda_0 would cost ten XOR at every position. Instead most of the values U(k) carry it already: a
start value may be U(k) + l0, and a step adds l0 to its result when exactly one of its two inputs has
it. The start values and the steps are chosen so that few positions are left without it.

The 572 positions are cut into four slices of 143 in the order of the pins (data bit i = position
60+i from left to right, then the check bits 0..59 at the right end). A slice is a module of its own
with its own start values and nothing in common with the others but Lambda: synthesis must not
merge values of different slices (v3 and v6 are equal 341 positions apart, and any sum may be found
again elsewhere), and the attribute keep_hierarchy stops it.

Every value is a linear form of the 70 bits of Lambda. The script computes each form directly and
checks every start value, every step and every coordinate against it before it writes a line.
"""
import heapq
import sys
from pathlib import Path

M, PRIM, Q = 10, 0b100_0000_1001, 1023
N, K, R = 572, 512, 60
NS = 4                                   # slices
DU, DS = 5, 5                            # depth limits of the U chains and of the bit chains
DSU, DSS = 5, 4                          # and of the sums that make their start values
L0_WAY = 60                              # a step may reach that much further (in positions) to pick up l0
OUT = Path(__file__).resolve().parent / "bch_root.sv"

EXP = [1]
for _ in range(Q - 1):
    a = EXP[-1] << 1
    EXP.append(a ^ PRIM if a >> M else a)
assert len(set(EXP)) == Q


def trace(e):
    """Tr(a^e) = sum of a^(e 2^i), i < 10: always 0 or 1."""
    t = 0
    for i in range(M):
        t ^= EXP[(e << i) % Q]
    assert t in (0, 1)
    return t


TR = [trace(e) for e in range(Q)]


def form(i, shift):
    """Mask over the 70 bits of Lambda (bit 10i+b is bit b of Lambda_i) of Tr(Lambda_i a^-shift)."""
    m = 0
    for b in range(M):
        if TR[(b - shift) % Q]:
            m |= 1 << (M * i + b)
    return m


def u_form(k):
    return [form(1, 15 * j + k) ^ form(2, 15 * j + 2 * k) ^ form(4, 15 * j + 4 * k) for j in range(M)]


def w_form(m):
    return form(5, 5 * m)


def v3_form(m):
    return form(3, 3 * m)


def v6_form(m):
    return form(6, 3 * m)


def l0_form(j):
    return form(0, 15 * j)


def target(k, j):
    """c_j(Lambda(b^k)) computed directly."""
    return form(0, 15 * j) ^ form(1, 15 * j + k) ^ form(2, 15 * j + 2 * k) ^ form(3, 15 * j + 3 * k) ^ \
        form(4, 15 * j + 4 * k) ^ form(5, 15 * j + 5 * k) ^ form(6, 15 * j + 6 * k)


def rank(rows):
    rows, r = list(rows), 0
    for bit in range(80):
        piv = next((x for x in rows if x >> bit & 1), None)
        if piv is None:
            continue
        rows.remove(piv)
        rows = [x ^ piv if x >> bit & 1 else x for x in rows]
        r += 1
    return r


# c_j over the bits of y: Tr(b^15j a^b) for b = 0..9; independent, so the test is exact
assert rank([sum(TR[(b - 15 * j) % Q] << b for b in range(M)) for j in range(M)]) == M


def rules(s, period):
    """Offsets (o1, o2): x(m) = x(m+o1) + x(m+o2) for a sequence of class s, indices modulo period."""
    out = set()
    for b in range(2, Q):
        for a in range(1, b):
            if 1 ^ EXP[s * a % Q] ^ EXP[s * b % Q] == 0:
                for o in ((-a, -b), (a, a - b), (b, b - a)):
                    out.add((o[0] % period, o[1] % period))
    return sorted(out)


def phys(k):
    """Place of position k along the pins, in data bits: 60..571 left to right, then 0..59."""
    return k - R if k >= R else K + k


def plan(nodes, loc, seeds, offs, period, depth):
    """Each node not a seed gets two inputs (p, q) among the nodes with x = p + q, the chain at most
    `depth` deep, total distance as small as a local search finds. Returns {node: (p, q)}."""
    ns = set(nodes)
    opts = {}
    for n in nodes:
        if n in seeds:
            continue
        c = set()
        for o1, o2 in offs:
            p, q = (n + o1) % period, (n + o2) % period
            if p in ns and q in ns and p != n and q != n and p != q:
                c.add((abs(loc[n] - loc[p]) + abs(loc[n] - loc[q]), min(p, q), max(p, q)))
        opts[n] = sorted(c)
    lv = {n: 0 for n in seeds}
    how = {}
    lvl = 0
    while len(lv) < len(nodes):
        lvl += 1
        new = {}
        for n in nodes:
            if n in lv:
                continue
            for c, p, q in opts[n]:
                if lv.get(p, lvl) < lvl and lv.get(q, lvl) < lvl:
                    new[n] = (c, p, q)
                    break
        if not new:
            raise SystemExit(f"plan: {len(nodes) - len(lv)} nodes unreachable from {len(seeds)} seeds")
        for n, h in new.items():
            lv[n] = lvl
            how[n] = h
    if lvl > depth:
        return None

    def levels():
        L = {n: 0 for n in seeds}
        order = sorted(nodes, key=lambda n: lv[n])
        changed = True
        while changed:
            changed = False
            for n in order:
                if n in seeds:
                    continue
                _, p, q = how[n]
                if p in L and q in L:
                    v = 1 + max(L[p], L[q])
                    if L.get(n) != v:
                        L[n] = v
                        changed = True
        return L

    def users():
        u = {n: [] for n in nodes}
        for n, (_, p, q) in how.items():
            u[p].append(n)
            u[q].append(n)
        return u

    def heights(L, us):
        H = {}
        for n in sorted(nodes, key=lambda n: -L[n]):
            H[n] = 0 if not us[n] else 1 + max(H[x] for x in us[n])
        return H

    def depends(x, n):
        st, seen = [x], set()
        while st:
            y = st.pop()
            if y == n:
                return True
            if y in seen or y in seeds:
                continue
            seen.add(y)
            st += [how[y][1], how[y][2]]
        return False

    for _ in range(8):
        changed = 0
        for n in sorted(how, key=lambda n: -how[n][0]):
            L = levels()
            H = heights(L, users())
            lim = depth - H[n]
            for c, p, q in opts[n]:
                if c >= how[n][0]:
                    break
                if 1 + max(L[p], L[q]) <= lim and not depends(p, n) and not depends(q, n):
                    how[n] = (c, p, q)
                    changed += 1
                    break
        if not changed:
            break
    L = levels()
    assert max(L.values()) <= depth
    return {n: (p, q) for n, (c, p, q) in how.items()}, L


def best_plan(nodes, loc, offs, period, depth, sizes, centre):
    """Start values: one run of consecutive indices around the middle; the cheapest size wins."""
    best = None
    for b in sizes:
        order = sorted(nodes, key=lambda n: abs(loc[n] - centre))
        run = None
        for n in order:
            cand = [(n + i) % period for i in range(-(b // 2), b - b // 2)]
            if all(c in nodes for c in cand):
                run = cand
                break
        if run is None:
            continue
        try:
            r = plan(nodes, loc, set(run), offs, period, depth)
        except SystemExit:
            continue
        if r is None:
            continue
        how, L = r
        wire = sum(abs(loc[n] - loc[p]) + abs(loc[n] - loc[q]) for n, (p, q) in how.items())
        cost = 4 * b + len(how) + wire / 400
        if best is None or cost < best[0]:
            best = (cost, set(run), how, L, wire)
    assert best, "no plan within the depth limit"
    return best[1:]


def share(rows, nin, depth):
    """XOR2 network for many sums of the same inputs: rows are masks over nin inputs. The pair of signals that
    stands in most sums becomes a new signal, again and again (Paar's method), as long as no sum gets
    deeper than `depth` XOR2. Returns (nodes, outs): nodes[i] = (a, b) makes signal nin+i = a ^ b, outs[r] is
    the signal of row r."""
    d = [0] * nin
    at = [sum(1 << r for r, m in enumerate(rows) if m >> i & 1) for i in range(nin)]      # rows with signal i
    load = [bin(m).count("1") for m in rows]                                                # sum of 2^depth of a row
    assert max(load) <= 1 << depth
    nodes = []

    def fits(a, b):
        """Rows in which a and b may be replaced by their sum."""
        both, extra, out = at[a] & at[b], (2 << max(d[a], d[b])) - (1 << d[a]) - (1 << d[b]), 0
        while both:
            low = both & -both
            if load[low.bit_length() - 1] + extra <= 1 << depth:
                out |= low
            both ^= low
        return out, extra

    def key(a, b, c):
        return (-c, max(d[a], d[b]), d[a] + d[b], a, b)

    heap = [key(a, b, bin(at[a] & at[b]).count("1")) for a in range(nin) for b in range(a + 1, nin)]
    heapq.heapify(heap)
    while heap:
        c, _, _, a, b = heapq.heappop(heap)
        rs, extra = fits(a, b)                                  # counts only ever shrink: look again before use
        n = bin(rs).count("1")
        if n < 2:
            continue
        if n < -c:
            heapq.heappush(heap, key(a, b, n))
            continue
        new = len(d)
        nodes.append((a, b))
        d.append(max(d[a], d[b]) + 1)
        at[a] &= ~rs
        at[b] &= ~rs
        at.append(rs)
        for r in range(len(rows)):
            if rs >> r & 1:
                load[r] += extra
        for x in range(new):
            n = bin(at[x] & rs).count("1")
            if n >= 2:
                heapq.heappush(heap, key(x, new, n))
    outs = []
    for r in range(len(rows)):                                  # what is left is used once: shallowest first
        sig = [(d[i], i) for i in range(len(at)) if at[i] >> r & 1]
        heapq.heapify(sig)
        while len(sig) > 1:
            (x, a), (y, b) = heapq.heappop(sig), heapq.heappop(sig)
            nodes.append((a, b))
            d.append(max(x, y) + 1)
            heapq.heappush(sig, (d[-1], len(d) - 1))
        assert sig[0][0] <= depth
        outs.append(sig[0][1])
    val = [1 << i for i in range(nin)]
    for a, b in nodes:
        val.append(val[a] ^ val[b])
    assert all(val[o] == m for o, m in zip(outs, rows))
    return nodes, outs


def share_lines(name, src, nin, nodes):
    """Verilog of such a network; src(i) names input i. Returns the lines and the names of all signals."""
    names = [src(i) for i in range(nin)] + [f"{name}[{i}]" for i in range(len(nodes))]
    out = [f"    logic [{max(len(nodes), 1) - 1}:0] {name};"]
    out += [f"    assign {name}[{i}] = {names[a]} ^ {names[b]};" for i, (a, b) in enumerate(nodes)]
    return out, names


def pack(f, parts):
    """Mask over the 70 bits of Lambda -> mask over the listed coefficients, ten bits each."""
    assert f & ~sum(0x3ff << M * i for i in parts) == 0
    return sum((f >> M * i & 0x3ff) << M * n for n, i in enumerate(parts))


def carry_l0(nodes, seeds, how, lv, offs, loc, depth):
    """Which values U(k) carry l0. A value is the sum of start values: with set[k] the start values in it and v
    the start values that carry l0, U(k) has it when |set[k] & v| is odd. Best v of all 2^10; then the positions
    that no step uses take another pair of inputs, not much further away, if that gives them l0 as well."""
    order = sorted(nodes, key=lambda n: lv[n])
    sd = sorted(seeds)

    def sets():
        st = {n: 1 << i for i, n in enumerate(sd)}
        for n in order:
            if n not in seeds:
                st[n] = st[how[n][0]] ^ st[how[n][1]]
        return st

    st = sets()
    v = max(range(1 << len(sd)), key=lambda v: (sum(bin(st[n] & v).count("1") & 1 for n in nodes), -bin(v).count("1")))
    has = {n: bin(st[n] & v).count("1") & 1 for n in nodes}
    used = {x for h in how.values() for x in h}
    ns = set(nodes)
    dist = lambda n, p, q: abs(loc[n] - loc[p]) + abs(loc[n] - loc[q])
    for n in order:
        if has[n] or n in used or n in seeds:
            continue
        c = []
        for o1, o2 in offs:
            p, q = (n + o1) % Q, (n + o2) % Q
            if p in ns and q in ns and p != n and q != n and p != q and has[p] != has[q] and max(lv[p], lv[q]) < depth:
                c.append((dist(n, p, q), min(p, q), max(p, q)))
        if c and min(c)[0] <= dist(n, *how[n]) + L0_WAY:
            _, p, q = min(c)
            how[n] = (p, q)
            lv[n] = 1 + max(lv[p], lv[q])
            has[n] = 1
            used |= {p, q}
    return has


def slice_module(s, pos, log):
    np_ = len(pos)
    loc_k = {k: phys(k) for k in pos}
    centre = sum(loc_k.values()) / np_
    # U: nodes are the positions themselves
    seeds_u, how_u, lv_u, wire_u = best_plan(pos, loc_k, rules(1, Q), Q, DU, (10,), centre)
    seqs = {}
    for name, cls, period, idx, mk in (("w", 5, Q, lambda k, j: (k + 3 * j) % Q, w_form),
                                         ("v3", 3, 341, lambda k, j: (k + 5 * j) % 341, v3_form),
                                         ("v6", 3, 341, lambda k, j: (2 * k + 5 * j) % 341, v6_form)):
        us = {}
        for k in pos:
            for j in range(M):
                us.setdefault(idx(k, j), []).append(phys(k))
        nodes = sorted(us)
        loc = {n: sum(v) / len(v) for n, v in us.items()}
        seeds, how, lv, wire = best_plan(nodes, loc, rules(cls, period), period, DS, (12, 16, 24, 32), centre)
        seqs[name] = (nodes, seeds, how, lv, wire, idx, mk, period)

    has = carry_l0(pos, seeds_u, how_u, lv_u, rules(1, Q), loc_k, DU)
    wire_u = sum(abs(loc_k[n] - loc_k[p]) + abs(loc_k[n] - loc_k[q]) for n, (p, q) in how_u.items())
    val_u = {k: [f ^ (l0_form(j) if has[k] else 0) for j, f in enumerate(u_form(k))] for k in pos}

    ui = {k: i for i, k in enumerate(pos)}
    L = [f"// slice {s}: positions {pos[0]}..{pos[-1]} in the order of the pins ({np_} positions)", "(* keep_hierarchy *)",
         f"module bch_root_s{s} (", "    input  wire  [6:0][9:0]        lam,    // Lambda_0 .. Lambda_6",
         f"    output logic [{np_-1}:0]           root", ");",
         f"    logic [{np_-1}:0][9:0] x;            // value at each position, basis D15 (0: a root)",
         f"    logic [{np_-1}:0][9:0] u;            // U, or U + l0, at position i of the slice"]
    # start values of U and l0 itself: shared sums of the bits of Lambda_0, 1, 2, 4
    parts = (0, 1, 2, 4)
    want = [(f"u[{ui[k]}][{j}]", val_u[k][j]) for k in sorted(seeds_u, key=lambda k: loc_k[k]) for j in range(M)]
    if not all(has.values()):
        L.append("    logic [9:0] l0;")
        want += [(f"l0[{j}]", l0_form(j)) for j in range(M)]
    nodes_s, outs = share([pack(f, parts) for _, f in want], 4 * M, DSU)
    lines, names = share_lines("su", lambda i: f"lam[{parts[i // M]}][{i % M}]", 4 * M, nodes_s)
    L += lines + [f"    assign {n} = {names[o]};" for (n, _), o in zip(want, outs)]
    nx = len(nodes_s)
    log["u_seed_xor"] = log.get("u_seed_xor", 0) + len(nodes_s)
    for k in sorted(how_u, key=lambda k: (lv_u[k], loc_k[k])):
        p, q = how_u[k]
        assert all(val_u[k][j] == val_u[p][j] ^ val_u[q][j] for j in range(M)), (k, p, q)
        L.append(f"    assign u[{ui[k]}] = u[{ui[p]}] ^ u[{ui[q]}];    // k = {k}: {p}, {q}")
        nx += M
    log["u_steps"] = log.get("u_steps", 0) + len(how_u)
    log["u_depth"] = max(log.get("u_depth", 0), max(lv_u.values()))
    log["wire_u"] = log.get("wire_u", 0) + wire_u * M
    log["with_l0"] = log.get("with_l0", 0) + sum(has.values())
    for name, (nodes, seeds, how, lv, wire, idx, mk, period) in seqs.items():
        ni = {n: i for i, n in enumerate(nodes)}
        part = {"w": 5, "v3": 3, "v6": 6}[name]
        sd = sorted(seeds)
        nodes_s, outs = share([pack(mk(n), (part,)) for n in sd], M, DSS)
        lines, names = share_lines("s" + name, lambda i: f"lam[{part}][{i}]", M, nodes_s)
        L += [f"    logic [{len(nodes)-1}:0] {name};"] + lines
        L += [f"    assign {name}[{ni[n]}] = {names[o]};    // index {n}" for n, o in zip(sd, outs)]
        nx += len(nodes_s)
        log["seq_seed_xor"] = log.get("seq_seed_xor", 0) + len(nodes_s)
        for n in sorted(how, key=lambda n: (lv[n], n)):
            p, q = how[n]
            assert mk(n) == mk(p) ^ mk(q), (name, n, p, q)
            L.append(f"    assign {name}[{ni[n]}] = {name}[{ni[p]}] ^ {name}[{ni[q]}];    // {n}: {p}, {q}")
            nx += 1
        log["seq_steps"] = log.get("seq_steps", 0) + len(how)
        log[f"{name}_depth"] = max(log.get(f"{name}_depth", 0), max(lv.values()))
        log["wire_seq"] = log.get("wire_seq", 0) + wire
    # the value at every position: late U last
    wi, v3i, v6i = ({n: i for i, n in enumerate(seqs[x][0])} for x in ("w", "v3", "v6"))
    for k in pos:
        i = ui[k]
        for j in range(M):
            t = val_u[k][j] ^ w_form((k + 3 * j) % Q) ^ v3_form((k + 5 * j) % 341) ^ v6_form((2 * k + 5 * j) % 341)
            assert t ^ (0 if has[k] else l0_form(j)) == target(k, j), (k, j)
        cat = lambda nm, ix, f: "{" + ", ".join(f"{nm}[{ix[f(k, j)]}]" for j in reversed(range(M))) + "}"
        v6 = cat("v6", v6i, lambda k, j: (2 * k + 5 * j) % 341)
        L.append(f"    assign x[{i}] = ({cat('w', wi, lambda k, j: (k + 3 * j) % Q)} ^ {cat('v3', v3i, lambda k, j: (k + 5 * j) % 341)}) ^ "
                 + (v6 if has[k] else f"({v6} ^ l0)") + f" ^ u[{i}];    // k = {k}")
        nx += (3 if has[k] else 4) * M
    L.append("    for (genvar i = 0; i < %d; i++) begin : g_root" % np_)
    L.append("        assign root[i] = x[i] == 10'd0;")
    L.append("    end")
    L.append("endmodule")
    log["xor"] = log.get("xor", 0) + nx
    return L


def main():
    order = sorted(range(N), key=phys)
    per = (N + NS - 1) // NS
    slices = [order[s * per:(s + 1) * per] for s in range(NS)]
    log = {}
    body = []
    for s, pos in enumerate(slices):
        body += slice_module(s, pos, log)
        body.append("")
    head = ["// bch_root: root search of bch_dec, written by gen_root.py from the code of bch_code_pkg.sv.",
            "// Do not edit by hand; the reasons and the method are in gen_root.py.",
            f"// XOR2 before synthesis: {log['xor']}; U start values {log['u_seed_xor']} XOR, {log['u_steps']} U steps of 10 bits,",
            f"// bit chains {log['seq_steps']} steps + {log['seq_seed_xor']} XOR for their start values; {log['with_l0']} of {N} values U carry l0.",
            f"// depth after the start values: U {log['u_depth']}, w {log['w_depth']}, v3 {log['v3_depth']}, v6 {log['v6_depth']} steps;",
            f"// distance of all inputs of steps along the pins, in data bits: U {log['wire_u']} (10 wires each), bits {round(log['wire_seq'])}.",
            "`default_nettype none", ""]
    tail = ["// Lambda (stage 7) -> roots at all 572 positions, bit k for position k",
            "module bch_root (",
            "    input  wire  [6:0][9:0]   lam,",
            "    output logic [571:0]      root",
            ");"]
    for s, pos in enumerate(slices):
        tail.append(f"    logic [{len(pos)-1}:0] r{s};")
        tail.append(f"    bch_root_s{s} u_s{s} (.lam, .root(r{s}));")
    for s, pos in enumerate(slices):
        runs = []
        for i, k in enumerate(pos):
            if runs and k == runs[-1][1] + 1 and i == runs[-1][3] + 1:
                runs[-1][1], runs[-1][3] = k, i
            else:
                runs.append([k, k, i, i])
        for k0, k1, i0, i1 in runs:
            tail.append(f"    assign root[{k1}:{k0}] = r{s}[{i1}:{i0}];")
    tail += ["endmodule", "`default_nettype wire", ""]
    text = "\n".join(head + body + tail)
    if "--check" in sys.argv:
        ok = OUT.exists() and OUT.read_text() == text
        print("bch_root.sv is up to date" if ok else "bch_root.sv differs from what gen_root.py writes")
        sys.exit(0 if ok else 1)
    OUT.write_text(text)
    print(f"wrote {OUT}: {log}")


if __name__ == "__main__":
    main()
