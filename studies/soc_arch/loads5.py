"""Lines of the two planes with 64 tiles per die: share of the gap in which the busiest lines carry a packet (256 and 64 bytes per cycle at 1 GHz). Flows from the chains of play.py, settings of the base run (final.json).
Ways: reads column first, then the row of the target; writes along the column to the row of the near ports (5 or 7), along it, then out along the column; to the other die over rows 5, 6, 7 to the bridge at the east end."""
from play import *
B = json.loads((W0 / "final.json").read_text())["base"]
rows, mix = [], []
for m in load_models():
    for ctx in (8000, 114400):
        b = B.get(f"{m['file']}@{ctx}")
        if not b or "layer" not in b: continue
        h = {**H, "shares": (b["k"],)}
        p = Play(m, ctx, b["requests"], h)
        k, q = b["layer"], p.q
        W = next((w for w in (1, 2, 3, 4) if p.wave(w, q)[2] == b["waves"]), b["waves"])
        c = p.chain(k, W, q, True); f = {x: v * b["waves"] for x, v in c[6].items()}
        gap, layer = max(b["gap_us"], 1.0) * 1e3, b["us"] * 1e3         # ns
        half = {x: v / 2 for x, v in f.items()}                         # per die
        port = (half["blk"] + half["opr"] + half["vin"]) / 32 / 256 / gap
        vt = half["vin"] / 8 / 256 / gap
        far, own = half["vfar"], half["res"] + half["vout"]
        r6 = max(half["vin"] * e * (8 - e) / 64 + far * e / 8 for e in range(1, 9)) / 256 / gap
        come = half["vfar"] + half["rfar"]                              # as many words come from the other die as go there; they enter rows 5 and 7 at the east end and go west
        r5 = max(own / 2 * e * (8 - e) / 64 + come / 2 * e / 8 for e in range(1, 9)) / 256 / gap
        wr = (own + come) / 32 / gap                                    # GB/s written into a port, those of the other die too (without the sums and the ring)
        br = come / gap                                                 # GB/s over the bridge, one direction
        # second plane: activations of all tokens to both adapters of a die; sums of an adapter: half to the own die over the ports, half over row 6; requests: one field per 4 KiB block or chosen piece, acknowledgements: one per 256 bytes written
        act = c[2] * b["waves"] * 1e3 / layer
        sums = f["sums"] / 4 / layer                                    # GB/s of a stack
        fields = (half["blk"] + half["opr"] + half["vin"]) / 2 / 4096 / gap + half["pieces"] / 2 / gap           # per cycle and half
        fields = min(fields, 16 / 9 + 1)                                # the ports give no more random pieces than one per 9 ns
        acks = (own + come) / 2 / 256 / gap
        rows.append(dict(name=f"{m['file']} {ctx}", port=port, vector=vt, row6=r6, row5=r5, wr=wr, br=br, act=act, sums=sums, fields=fields, acks=acks, gap=gap / 1e3, layer=layer / 1e3))
def top(key, n=3): return ", ".join(f"{r['name']} {r[key]:.2f}" for r in sorted(rows, key=lambda r: -r[key])[:n])
for k, t in (("port", "words out of a port, average over the ports"), ("vector", "words into a vector tile"), ("row6", "busiest line of row 6"), ("row5", "busiest line of rows 5 and 7"), ("wr", "writes into a port, GB/s"), ("br", "words to the other die, GB/s of 236"), ("act", "activations on their way to the engines, share of the layer"),
             ("sums", "sums, GB/s of a stack"), ("fields", "requests, fields per cycle and half"), ("acks", "acknowledgements per cycle and half")):
    print(f"{t}: {top(k)}")
for r in rows:
    if r["name"].startswith(("minimax-m4", "deepseek-v4.1")): print({a: (round(v, 2) if isinstance(v, float) else v) for a, v in r.items()})
# a line of rows 0 and 5 of the second plane: half of the requests each; a packet with f fields for columns drawn at random crosses the middle with (4/8)(1 - (4/8)^f)
for f in (1, 2, 4):
    print(f"requests with {f} fields per packet: busiest line of a row", " ".join(f"{r / f / 2 * .5 * (1 - .5 ** f):.2f}" for r in (1.78, 2.78, 5.0)), "at 1.78, 2.78 and 5 fields per cycle and half; with 1.0 acknowledgement per cycle and half on the way back: +", round(1.0 / 2 * .25, 2))
