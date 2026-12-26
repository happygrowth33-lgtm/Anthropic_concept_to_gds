"""The written rules of the expert engine, held against what the bench has seen at the borders of the blocks (events.txt of tb_late.sv).

Nothing here comes from the way the circuit works: which lots a layer needs follows from its choices, which groups a part has from the shape of
the model, the order from the headers of expert_engine.sv, eng_announce.sv and eng_lots.sv:
  1  every expert that somebody wants gets ceil(tokens / ROWS) lots, all full but the last one, and the last one is marked;
  2  the parts stand in the stream as GU0 GU1 D0 GU2 D1 ... GU(n-1) D(n-2) D(n-1), layer after layer, and every channel passes each of them once, in this order;
  3  every channel computes every group of every lot once, with the tokens and the place of the inputs of this lot; the groups of a part that came before its tokens go
     through the ring to tile B while tile A takes the rest from the stream, so the order holds for each tile alone;
  4  a down part starts on no channel before every channel has started the last gate+up group of the lot: its inputs come from all of them;
  5  every channel gets for every flash part its lots in order, or one empty lot if nobody wants the part; nothing for a part twice;
  6  every lot is given back once, and the layer ends after the last of them;
  7  the bound (see tb_late.sv): no channel stores a part of the running layer while it is too far ahead of the slowest one, and none stands still without a reason.
"""
from collections import defaultdict

import numpy as np


def order(nf):
    """Position of (kind, expert) in the stream of a layer."""
    seq = [(0, 0)]
    for e in range(1, nf):
        seq += [(0, e), (1, e - 1)]
    seq.append((1, nf - 1))
    return {p: i for i, p in enumerate(seq)}


class Fault(AssertionError):
    pass


def need(ok, text):
    if not ok:
        raise Fault(text)


class Layers:
    def __init__(self, path, nch, rows, nf, nr, grps, units, sa, qa, first=0):
        self.path, self.nch, self.rows, self.nf, self.nr, self.grps, self.units, self.sa, self.qa, self.first = path, nch, rows, nf, nr, grps, units, sa, qa, first
        self.at, self.layer, self.rest = 0, 0, []
        self.pos = order(nf)
        self.passed = np.zeros(nch, int)
        self.begun = set()                                  # channels that have had tokens

    def read(self):
        with open(self.path) as f:
            f.seek(self.at)
            text = f.read()
            self.at = f.tell()
        ev = self.rest + [ln.split() for ln in text.splitlines()]
        end = max((i for i, x in enumerate(ev) if x[0] == "L"), default=-1)
        self.rest = ev[end + 1:]
        return ev[:end + 1], ev

    def check(self, picks):
        """One layer, after its end. picks: (tokens, k) experts of the whole layer. Returns when things happened, in cycles."""
        ev, _ = self.read()
        need(ev and ev[-1][0] == "L", "no end of the layer")
        need(sum(x[0] == "L" for x in ev) == 1, "two ends of a layer")
        n = self.nf + self.nr
        load = np.bincount(picks.ravel(), minlength=self.first + n)[self.first:self.first + n]
        base, now = 2 * self.nf * self.layer, [None] * 8
        lots, per_e, free, parts, tokens = [], defaultdict(list), 0, [[] for _ in range(self.nch)], defaultdict(list)
        for x in ev:
            t, v = int(x[1]), [int(a) for a in x[2:]]
            if x[0] == "B":
                raise Fault(f"{t}: channel {v[0]} puts a group of part {v[2]} into the ring, {v[1]} parts ahead of the slowest channel")
            if x[0] == "N":
                # Before the first tokens the circuit's layer number is 3, and it has two bits: a part of the fourth layer looks like the layer in work and waits for the slowest channel.
                # That is written down (docs/design/late.md, section 4) and needs four layers among the parts that are known, so layers of less than 32 experts.
                if v[0] not in self.begun and v[1] // (2 * self.nf) % 4 == 3:
                    continue
                raise Fault(f"{t}: channel {v[0]} stands still before part {v[1]} without a reason (its tokens there: {v[2]})")
            if x[0] == "O":
                q, e, res, tok, last, row, p0, p1, s = v
                need(now[q] is None, f"{t}: lot {q} is opened and was not free")
                need((e >= self.nf) == bool(res), f"{t}: lot {q}: expert {e} of {self.nf} from flash, resident {res}")
                if not res:
                    need((p0, p1) == tuple((base + self.pos[k, e]) % 1024 for k in (0, 1)), f"{t}: expert {e} of layer {self.layer} has parts {p0}, {p1}")
                lot = dict(q=q, e=e, res=res, tok=tok, last=last, s=s, t=t, parts=(p0, p1), seen=[[[] for _ in range(2)] for _ in range(self.nch)], end=None)
                lots.append(lot)
                per_e[e].append(lot)
                now[q] = lot
            elif x[0] == "S":
                c, tile, tag, grp, units, xa, tok = v
                q, kind, job = tag & 7, tag >> 3 & 1, tag >> 4
                lot = now[q]
                need(lot is not None, f"{t}: channel {c} works for lot {q}, which is not open")
                seen = lot["seen"][c][kind]
                need(job == lot["res"], f"{t}: channel {c}, lot {q}: resident {job}")
                need(not (tile == 0 and job), f"{t}: a resident part in tile A")
                need(all(grp != g for _, _, g in seen), f"{t}: channel {c}, lot {q}, expert {lot['e']}, kind {kind}: group {grp} for the second time")
                need(all(grp > g for _, i, g in seen if i == tile), f"{t}: channel {c}, lot {q}, expert {lot['e']}, kind {kind}, tile {tile}: group {grp} after {[g for _, i, g in seen if i == tile]}")
                need(grp < self.grps[kind], f"{t}: channel {c}, lot {q}, kind {kind}: group {grp} of {self.grps[kind]}")
                need(tok == lot["tok"] and units == self.units[kind], f"{t}: channel {c}, lot {q}: {tok} tokens, {units} units")
                need(xa == 4 * (self.qa[q] if kind else self.sa[lot["s"]]), f"{t}: channel {c}, lot {q}, kind {kind}: activations from {xa}")
                if kind == 1:
                    need(all(len(o[0]) == self.grps[0] for o in lot["seen"]), f"{t}: channel {c} starts a down part of lot {q}, expert {lot['e']}; gate and up groups of the channels: {[len(o[0]) for o in lot['seen']]}")
                seen.append((t, tile, grp))
            elif x[0] == "F":
                q = v[0]
                lot = now[q]
                need(lot is not None, f"{t}: lot {q} is given back twice")
                need(all(len(o[k]) == self.grps[k] for o in lot["seen"] for k in range(2)), f"{t}: lot {q} of expert {lot['e']} ends with groups {[[len(k) for k in o] for o in lot['seen']]}")
                lot["end"], now[q] = t, None
                free += 1
            elif x[0] == "E":
                parts[v[0]].append(t)
            elif x[0] == "T":
                self.begun.add(v[0])
                tokens[v[0], v[1]].append((v[2], v[3], v[4], v[5]))
        need(all(q is None for q in now) and free == len(lots), "the layer ends with open lots")
        for e in range(n):
            want = [self.rows] * (load[e] // self.rows) + ([load[e] % self.rows] if load[e] % self.rows else [])
            got = [lot["tok"] for lot in per_e[e]]
            need(got == want, f"expert {e}: {load[e]} tokens, lots of {got}")
            need([lot["last"] for lot in per_e[e]] == [0] * (len(want) - 1) + [1] * bool(want), f"expert {e}: marks of the last lot {[lot['last'] for lot in per_e[e]]}")
        for c in range(self.nch):
            for (k, e), i in self.pos.items():
                p = (base + i) % 1024
                want = [(k, lot["q"], lot["tok"], lot["last"]) for lot in per_e[e]]
                got = tokens.pop((c, p), [])
                need([g[2:] for g in got] == [w[2:] for w in want] and [g[:2] for g in got] == [w[:2] for w in want] if want else len(got) == 1 and got[0][2:] == (0, 1),
                     f"channel {c}, part {p} (expert {e}, kind {k}): tokens {got} instead of {want}")
        need(not tokens, f"tokens for parts of another layer: {list(tokens)[:4]}")
        # Parts of the next layers are read ahead, so a channel is behind the last part of this layer that somebody wants. A layer may end before parts that nobody wants have come.
        self.passed += [len(p) for p in parts]
        last = base + 1 + max((i for (_, e), i in self.pos.items() if per_e[e]), default=-1)
        need((self.passed >= last).all(), f"parts passed by the channels: {self.passed}, needed {last}")
        self.layer += 1
        live = [sum(tile == 0 for lot in lots for k in range(2) for _, tile, _ in lot["seen"][c][k]) for c in range(self.nch)]
        first = next(int(x[1]) for x in ev if x[0] == "C")
        return dict(lots=len(lots), groups_live=live, groups=len(lots) * sum(self.grps), after_choice=int(ev[-1][1]) - first, first=first, end=int(ev[-1][1]), parts=parts)
