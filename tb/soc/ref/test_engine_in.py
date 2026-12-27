"""What reaches the expert engines: every choice of every living token once, with the right expert and gate, and every activation once (soc.md 5.5 and 9; packets as decided on 26 December: choice 0 of every
CHO packet names the sender by its token, also in a packet with the mark alone; a packet holds whole tokens, two for up to four choices, one for five to eight).

  python tb/soc/ref/test_engine_in.py       env SEEDS (1), STEPS (2)

The right choices come from the plain model (plain.py), the packets from the play of the reference. Planted: seven faults in the packets, each must be seen."""
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import test_ref as R  # noqa: E402
from shares import DEMO  # noqa: E402

Z = DEMO
AT = dict(gate=(0, 16), expert=(16, 11), slot=(27, 5), token=(32, 11), noweight=(43, 1), last=(44, 1), valid=(45, 1))      # one choice, 64 bits
cut = lambda x, n: int(x) >> AT[n][0] & (1 << AT[n][1]) - 1
side = lambda T: (T >> Z.low + Z.half + Z.vt & (1 << Z.die) - 1, T >> Z.low + Z.half & (1 << Z.vt) - 1)      # die (no bit in a package with one) and vector tile of a token


def look(senders, want, k, lasts):
    """senders: {(die, vector tile, record): [packets of 64-bit words]}, want: {token: (experts, gates)} -> [texts]"""
    out, got, marks = [], {}, 0
    whole = 2 if k <= 4 else 1
    for (d, vt, no), packets in senders.items():
        ends = 0
        for n, p in enumerate(packets):
            if len(p) > 8: out.append(f"a packet with {len(p)} choices")
            if side(cut(p[0], "token")) != (d, vt): out.append(f"choice 0 names die and tile {side(cut(p[0], 'token'))}, the sender is {(d, vt)}")
            own = {}
            for j, x in enumerate(p):
                ends += cut(x, "last")
                if cut(x, "last") and (n, j) != (len(packets) - 1, len(p) - 1): out.append("the mark is not at the last choice of the sender")
                if not cut(x, "valid"): continue
                T = cut(x, "token")
                if side(T) != (d, vt): out.append(f"token {T} does not live at the sender")
                own.setdefault(T, []).append(cut(x, "slot"))
                got.setdefault((T, cut(x, "slot")), []).append((cut(x, "expert"), cut(x, "gate")))
            if len(own) > whole: out.append(f"{len(own)} tokens in a packet")
            for T, s in own.items():
                if s != list(range(k)): out.append(f"token {T} has the choices {s} in one packet, not all {k} in order")
        if ends != 1: out.append(f"sender {(d, vt, no)} sets {ends} marks")
        marks += ends
    if marks != lasts: out.append(f"{marks} marks, the engine waits for {lasts}")
    for T, (pick, gate) in want.items():
        for i in range(k):
            if got.pop((T, i), None) != [(int(pick[i]), int(gate[i]))]: out.append(f"token {T}, choice {i}: missing, twice, or another expert or gate")
    if got: out.append(f"{len(got)} choices of tokens that do not live")
    return out


def spoil(senders, what):
    s = {k: [list(p) for p in v] for k, v in senders.items()}
    k = next(k for k, v in s.items() if any(cut(x, "valid") for p in v for x in p))
    p = s[k][0]
    if what == "a choice twice": p[1] = p[0]
    elif what == "another expert": p[0] ^= 1 << 16
    elif what == "another gate": p[-1] ^= 1
    elif what == "no mark": s[k][-1][-1] &= ~(1 << 44)
    elif what == "a packet gone": s[k] = s[k][1:] or [[1 << 44 | (int(p[0]) >> 32 & 2047) << 32]]
    elif what == "sender not named": p[0] ^= 1 << 32 + Z.low + Z.half + Z.vt
    elif what == "a token cut": s[k][0], more = p[:-1], [p[-1]]; s[k].insert(1, more)
    return s


def main():
    seeds, steps, bad, total = int(os.environ.get("SEEDS", 1)), int(os.environ.get("STEPS", 2)), 0, 0
    for name in ("demo_a", "demo_b"):
        for seed in range(1, seeds + 1):
            c = R.Case(name, seed, steps, 3)
            plain_play = c.ref.Play
            c.ref.Play = lambda t, mem, order=None: plain_play(t, mem, order, trace=True)      # the packets are only kept when asked for
            for waves in (1, 2):
                c.play(waves, look=False)
                t, log, k = c.table, c.log, c.M["choices"]
                Q, q = c.S["num"].shape
                T = R.token(R.DEMO, 0, 0, np.arange(Q * q))
                for step in range(steps):
                    for no, e in enumerate(t.entries):
                        if e["kind"] != "eng_layer": continue
                        l = e["layer"]
                        rows = [r for r in log.traffic if r.step == step and t.entries[r.no]["layer"] == l and r.cho]
                        senders = {(r.node[0], r.node[1] - 1, r.no): [[int(x) for x in p] for p in r.cho] for r in rows}
                        s = c.want[step]["layers"][l]
                        want = {int(T[i]): (s["pick"][i], s["gate"][i]) for i in range(len(T))}
                        out = look(senders, want, k, e["f"]["lasts"])
                        act = [a for r in log.traffic if r.step == step and t.entries[r.no]["layer"] == l for a in r.act]
                        n = sum(len(p) for p in senders.values())
                        total += n
                        words = [a.word for a in act]
                        if len(set(words)) != len(words): out.append("a word of the activation store comes twice")
                        # The demo transmits whole sets of eight tokens, even for
                        # the last partial set. Only live slots may reach the experts.
                        # tables.md section 3, soc.md sections 7 and 9 (stride 64).
                        assert c.M["D"] % 128 == 0 and e["f"]["abase"] == 0
                        lines = c.M["D"] // 128
                        scheduled = (len(T) + Z.rows - 1) // Z.rows * Z.rows
                        slots = R.token(Z, 0, 0, np.arange(scheduled))
                        addresses = lambda ids: {64 * int(x) + i for x in ids for i in range(lines)}
                        expected, required = addresses(slots), addresses(T)
                        reads = [a + i for st, rec, _, dest, a, size in log.act
                                 if st == step and rec == no and dest is None for i in range(size)]
                        def problems(sent, used):
                            faults = []
                            if len(sent) != len(expected) or set(sent) != expected:
                                faults.append("activation writes differ from scheduled words")
                            if len(used) != len(required) or set(used) != required:
                                faults.append("expert activation reads differ from live words")
                            return faults
                        out += problems(words, reads)
                        if step == 0 and l == 0 and seed == 1:
                            print(f"       {name} waves={waves} live={len(T)} scheduled={scheduled} "
                                  f"writes={len(words)} required={len(required)} padding={len(expected-required)} "
                                  f"expert_active_only={set(reads) == required}")
                            assert problems(words[1:], reads) and problems(words[:-1]+[words[0]], reads)
                            assert problems(words, reads[:-1])
                            if expected - required:
                                assert problems(words, reads[:-1] + [min(expected - required)])
                        bad += bool(out)
                        if out or step == 0 and seed == 1:
                            print(f"{'FAILS' if out else 'good'}  {name}, {waves} waves, seed {seed}, step {step}, layer {l}: {n} packets of choices from {len(senders)} programs, {len(words)} of activations" + (f"; {len(out)} objections, first: {out[0]}" if out else ""), flush=True)
                        if step == 0 and seed == 1 and l == 0:
                            for what in ("a choice twice", "another expert", "another gate", "no mark", "a packet gone", "sender not named", "a token cut"):
                                seen = look(spoil(senders, what), want, k, e["f"]["lasts"])
                                bad += not seen
                                print(f"       planted, {what}: {'found, ' + seen[0] if seen else 'NOT FOUND'}")
            c.ref.Play = plain_play
    print(f"{'PASS' if not bad else 'FAIL'}: {total} packets of choices")
    return bad > 0


if __name__ == "__main__": raise SystemExit(main())
