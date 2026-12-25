"""Puts the parts in new/ together, fills in the numbers from final.json, fb5.json, mixed.txt and loads5.txt and writes soc_new.md.   python build_brief.py"""
import json, math, re, statistics as st, collections
from play import load_models, W0
import models5
N = W0 / "new"; R = lambda f: (N / f).read_text().rstrip("\n")
D = json.loads((W0 / "final.json").read_text()); B = D["base"]; FB = json.loads((W0 / "fb5.json").read_text())
fut = {m["file"] for m in load_models()} - {m["file"] for m in load_models(future=False)}
g = lambda n, c: 100 * (math.exp(st.mean(math.log(D[n][k]["tok_s"] / B[k]["tok_s"]) for k in D[n] if k.endswith(f"@{c}"))) - 1)
sg = lambda x: f"{x:+.1f}".replace("+0.0", "0.0").replace("-0.0", "0.0")
two = lambda n: f"{sg(g(n, 8000))} \\| {sg(g(n, 114400))} %"
CT = (8000, 114400, 294000)
real = {c: [B[k] for k in B if k.endswith(f"@{c}") and "layer" in B[k] and B[k]["file"] not in fut] for c in (8000, 32000, 114400, 294000)}
cnt = lambda lim: " \\| ".join(str(sum(x["use"] >= lim for x in real[c])) for c in CT)
use = lambda f, cs=CT: " \\| ".join(f"{B[f'{f}@{c}']['use']:.2f}" for c in cs)
FR = {"HBM": "HBM that takes no time", "attention tiles": "tiles that take no time", "vector tiles": "vector tiles that take no time", "bridge": "link that takes no time", "latency": "no latency"}
lim = collections.Counter()
for x in real[114400]:
    k = f"{x['file']}@114400"; q = {n: D[s][k]["tok_s"] / B[k]["tok_s"] - 1 for n, s in FR.items()}; b = max(q, key=q.get); lim[b if q[b] >= .02 else "nothing (the flash is the limit)"] += 1
lin = [m["file"] for m in load_models(future=False) if any(L.get("attention", {}).get("kind") in ("delta", "mamba2") for L in m["layer"].values())]
assert len(lin) == 8, lin
sl = [1 - D["states on the vector tiles, BF16"][f"{f}@{c}"]["tok_s"] / B[f"{f}@{c}"]["tok_s"] for f in lin for c in (8000, 114400)]
s8 = [1 - D["states 8 times slower"][f"{f}@{c}"]["tok_s"] / B[f"{f}@{c}"]["tok_s"] for f in lin for c in (8000, 114400)]
mx = (W0 / "mixed.txt").read_text(); ld = (W0 / "loads5.txt").read_text()
pick = lambda t: re.search(re.escape(t) + r": \S+ \d+ ([\d.]+)", ld).group(1)
fb = [FB["2 bits"][str(c)]["tok_s"] / FB["4 bits"][str(c)]["tok_s"] - 1 for c in (8000, 114400)]
CTX = (8000, 32000, 114400, 294000); ar = [x["all_records"] for x in B.values() if "layer" in x]; bz = [300e-7 * x["all_records"] / (x["step_ms"] * 1e-3) for x in B.values() if "layer" in x]
V = {
 "STATES": f"{100 * min(sl):.0f} to {100 * max(sl):.0f} %", "S8": f"{100 * max(s8):.0f} %",
 "C90": cnt(.9), "C50": cnt(.5), "M4": use("minimax-m4") + "", "V41": use("deepseek-v4.1-flash"), "M4S": use("minimax-m4", CT[:2]), "V41S": use("deepseek-v4.1-flash", CT[:2]),
 "SCRATCH": two("16 MiB of scratch RAM"), "SCRATCHX": two("16 MiB of scratch RAM"), "ALLRAM": two("all regions between steps in RAM"), "ROW6": pick("busiest line of row 6"),
 "CL32": two("32 clusters"), "CL16": two("16 clusters"), "FOURLISTS": two("four lists per tile"), "ONELIST": two("one list per tile"), "X128": two("operands 128 bytes per cycle"),
 "OWNALL": two("all weights once per die"), "OWN0": two("all matrices from one copy"), "OWN0X": two("all matrices from one copy"), "T96": two("96 tiles"),
 "T96L": " \\| ".join(f"{100 - 100 / (1 + g('96 tiles', c) / 100):.0f}" for c in (8000, 114400)) + " %",
 "MIXED": f"{float(re.search(chr(116) + chr(97) + chr(107) + chr(101) + chr(115) + r' ([\d.]+) % longer', mx).group(1)):.0f} % more in the mean", "WR": f"{float(pick('writes into a port, GB/s')):.1f}", "SUMS": f"{float(pick('sums, GB/s of a stack')):.1f}", "SUMSX": pick("sums, GB/s of a stack"),
 "RINGFIRST": two("ring first"), "LOADSFIRST": two("loads first"), "BLOCKS": two("4 KiB pieces"), "WORDS": two("down results word by word"), "SLICES": two("no more slices than needed"), "WHOLE": two("whole lists only"),
 "LINK118": two("link 118 GB/s"), "LINKFREE": two("link that takes no time"), "WAVE1": two("one wave"), "WAVE2": two("up to 2 waves"),
 "LAT0": two("no latency"), "LAT2": two("latency 1.6 us"), "KV4": two("keys and values in 4 bits"),
 "LIMITS": ", ".join(f"{n} {c}" for n, c in lim.most_common()) + f" of {sum(lim.values())} models", "FREET": two("tiles that take no time"), "FREEH": two("HBM that takes no time"), "FREEV": two("vector tiles that take no time"), "FREEL": two("link that takes no time"),
 "FB": f"{100 * fb[0]:.0f} \\| {100 * fb[1]:.0f} %", "LOW": str(sum(x["use"] < .5 for x in real[114400])), "TABLE": "\n".join(models5.rows),
 "PORT": pick("words out of a port, average over the ports"), "ROW5": pick("busiest line of rows 5 and 7"), "VEC": pick("words into a vector tile"), "ACT": pick("activations on their way to the engines, share of the layer"), "BR": pick("words to the other die, GB/s of 236"),
 "ACKS": pick("acknowledgements per cycle and half"),
 "WRS": f"{float(pick('writes into a port, GB/s')) + float(pick('sums, GB/s of a stack')) / 16:.0f}", "ROW6C": " \\| ".join(f"{100 - 100 / (1 + g('row 6 without limit', c) / 100):.1f}" for c in (8000, 114400)) + " %",
 "PORTG": f"{256 * float(pick('words out of a port, average over the ports')):.0f}", "WR0": f"{float(pick('writes into a port, GB/s')):.0f}", "BR0": f"{float(pick('words to the other die, GB/s of 236')):.0f}", "ACK": f"{float(pick('acknowledgements per cycle and half')) / 8:.2f}",
 "RECL": f"{min(x['records'] for x in B.values() if 'layer' in x)} to {max(x['records'] for x in B.values() if 'layer' in x)}", "RECS": f"{min(ar):,} to {max(ar):,}", "RECMB": f"{min(ar) * 128e-6:.2f} to {max(ar) * 128e-6:.1f}",
 "BUSY": f"{min(bz):.1f} to {max(bz):.0f} %", "BUSYM4": "{:.1f} to {:.1f} %".format(*(f(300e-7 * B[f"minimax-m4@{c}"]["all_records"] / (B[f"minimax-m4@{c}"]["step_ms"] * 1e-3) for c in CTX) for f in (min, max))),
 "FOURX": f"{max(100 * (x['tok_s'] / B[k]['tok_s'] - 1) for k, x in D['four lists per tile'].items() if 'm3.1' in k):.0f} %",
 "W28": two("writes into a port at 28 GB/s"), "W256": two("writes into a port at 256 GB/s"),
 "KS": (lambda c: f"255 for {c[1.0]}, 128 for {c[.5]}, 0 for {c[0.0]} of {sum(c.values())} models, with the invented ones")(collections.Counter(B[k]["k"] for k in B if k.endswith("@114400") and "layer" in B[k])),
}
t = "\n".join([R("p1.md").replace("@@ANSWER@@", R("answer.md")).replace("@@LEFT@@", R("left.md")).replace("@@REQ@@", R("req.md")), R("p2.md"), R("p3.md"), R("p4.md").replace("@@MODELS@@", R("models.md")).replace("@@OBJ@@", R("obj.md"))]) + "\n"
used = set()
def fill(m):
    used.add(m.group(1)); return V[m.group(1)]
out = []
for l in t.split("\n"):
    n = re.sub(r"@@([A-Z0-9]+)@@", fill, l)
    if not l.startswith("|"): n = n.replace("\\|", "|") if n != l else n
    out.append(n)
# a paragraph stands on one line: lines that go on (two spaces, or ten inside the list of records) join the one before
rows, code = [], False
for l in out:
    if l.startswith("```"): code = not code
    if rows and ((not code and l.startswith("  ")) or (code and re.match(r"^ {10,}[a-z0-9]", l) and re.match(r"^(tile|vec|eng)_\w+: ", rows[-1]))): rows[-1] += " " + l.strip()
    else: rows.append(l)
t = "\n".join(rows)
assert "@@" not in t, re.findall(r"@@\w+@@", t)
(W0 / "soc_new.md").write_text(t)
print(len(t.splitlines()), "lines,", len(t.encode()), "bytes; values not used:", sorted(set(V) - used))
for k in sorted(V):
    if k != "TABLE": print(f"  {k}: {V[k]}")
