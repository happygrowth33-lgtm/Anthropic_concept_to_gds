#!/usr/bin/env python3
"""Two engines on the same pairs of networks: same (own) and cec of ABC. engines.py <a.blif> <b.blif> <changes> <seed> <result.json>
Each change flips one place of the second network: a literal, the polarity or the source of one input of one table. Verdicts must agree: equal, different."""
import json, random, re, subprocess, sys, time, tempfile
a, b, n, seed, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]; tmp = tempfile.mkdtemp(); rnd = random.Random(seed)
SAME = "/x/lay/sign/dev/same1"; ABC = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys-abc"


def ends(f):
    t = open(f).read().replace("\\\n", " "); return [set(w for l in re.findall(rf"^\.{k}s (.*)$", t, re.M) for w in l.split()) for k in ("input", "output")]


def level(a, b):                                                      # an input that nothing uses may be missing on one side
    (ai, ao), (bi, bo) = ends(a), ends(b); assert ao == bo, (sorted(ao ^ bo)[:5], len(ao ^ bo))
    for k, (f, more) in enumerate(((a, bi - ai), (b, ai - bi))):
        t = open(f).read(); i = t.index("\n.outputs"); open(f"{tmp}/{'ab'[k]}.blif", "w").write(t[:i] + (" \\\n" + " ".join(sorted(more)) if more else "") + t[i:])


def one(a, b):
    t = time.process_time(); s = subprocess.run([SAME, a, b, f"{tmp}/r.txt", "300", "4", f"{tmp}/na.blif", f"{tmp}/nb.blif"], capture_output=True, text=True); w = [l.split()[0] for l in open(f"{tmp}/r.txt")]
    mine = False if "differ" in w else None if "open" in w else True; r = subprocess.run([ABC, "-c", f"cec -T 300 {a} {b}"], capture_output=True, text=True).stdout
    return mine, True if "Networks are equivalent" in r else False if "NOT EQUIVALENT" in r else None, s.stdout.strip()


level(a, b); a, b = f"{tmp}/a.blif", f"{tmp}/b.blif"; first = one(a, b); print("as they are", first, flush=True); text = open(b).read().splitlines(); rows = [i for i, l in enumerate(text) if re.fullmatch(r"[01-]+ [01]", l)]; count = {}; wrong = []
nets = [l.split()[-1] for l in text if l.startswith(".names")]
for k in range(n):
    t = list(text); i = rnd.choice(rows); m, v = t[i].split(); j = rnd.randrange(len(m)); how = rnd.choice(("literal", "input"))
    if how == "literal": t[i] = m[:j] + rnd.choice([c for c in "01-" if c != m[j]]) + m[j + 1:] + " " + v
    else:
        h = max(x for x in range(i) if t[x].startswith(".names")); w = t[h].split(); w[1 + rnd.randrange(len(w) - 2)] = rnd.choice([x.split()[-1] for x in t[max(0, h - 400):h] if x.startswith(".names")] or nets[:1]); t[h] = " ".join(w)      # a net from before: mostly no loop
    open(f"{tmp}/c.blif", "w").write("\n".join(t) + "\n")
    try: mine, abc, _ = one(a, f"{tmp}/c.blif")
    except Exception as e: count["no verdict"] = count.get("no verdict", 0) + 1; continue
    key = f"same {mine}, abc {abc}"; count[key] = count.get(key, 0) + 1
    if mine is not None and abc is not None and mine != abc: wrong.append([k, how, i]); subprocess.run(["cp", f"{tmp}/c.blif", f"/x/lay/sign/engine/wrong_{k}.blif"])
json.dump(dict(a=sys.argv[1], first=first, changes=n, verdicts=count, disagree=wrong), open(out, "w"), indent=1); print(count, "disagree", wrong)
